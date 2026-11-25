import calendar
import csv
import hashlib
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.administracion_finanzas.rrhh.models import Colaborador, Turno

from .models import (
    CierreMensualAsistencia,
    IncidenciaAsistencia,
    MarcajeAsistencia,
    PerfilBiometricoColaborador,
    ReglaAsistencia,
)


def calcular_minutos_atraso(hora_marcaje, regla_turno):
    """Calcula los minutos de atraso respecto a la entrada teórica y holgura."""
    if not regla_turno:
        return 0
    dt_marcaje = datetime.combine(date.today(), hora_marcaje)
    dt_teorica = datetime.combine(date.today(), regla_turno.entrada_teorica)
    limite = dt_teorica + timedelta(minutes=regla_turno.holgura_atraso or 0)
    if dt_marcaje <= limite:
        return 0
    return int((dt_marcaje - dt_teorica).total_seconds() // 60)


def resolver_regla_turno_colaborador(colaborador):
    """Obtiene la ReglaAsistencia asociada al turno del colaborador si existe."""
    nombre = (getattr(colaborador, 'turno', None) or '').strip().upper()
    if not nombre:
        return None
    regla = ReglaAsistencia.objects.filter(nombre_turno=nombre, activo=True).first()
    if regla:
        return regla
    turno = Turno.objects.filter(nombre_turno=nombre, activo=True).first()
    if turno:
        regla, _ = ReglaAsistencia.objects.get_or_create(
            nombre_turno=turno.nombre_turno,
            defaults={
                'entrada_teorica': turno.entrada_teorica,
                'salida_teorica': turno.salida_teorica,
                'minutos_colacion': turno.minutos_colacion,
                'holgura_atraso': turno.holgura_atraso,
            },
        )
        return regla
    return None


def generar_hash_biometrico_local(colaborador, codigo_reloj, modo='HUELLA'):
    """Genera un hash SHA-256 determinístico para pruebas locales de enrolamiento biométrico."""
    semilla = f'NIMBUS-BIO-{colaborador.rut}-{codigo_reloj}-{modo}'
    return hashlib.sha256(semilla.encode('utf-8')).hexdigest()


def registrar_marcaje_biometrico_local(
    *,
    codigo_reloj,
    tipo=MarcajeAsistencia.TipoMarcaje.ENTRADA,
    fecha=None,
    hora=None,
    registrado_por=None,
    observacion='',
):
    """Registra una marcación validando el perfil biométrico local por código de reloj."""
    perfil = PerfilBiometricoColaborador.objects.select_related('colaborador', 'colaborador__faena').filter(
        codigo_reloj=(codigo_reloj or '').strip()
    ).first()
    if not perfil:
        raise ValueError(f'No existe un perfil biométrico activo con el código "{codigo_reloj}".')
    if perfil.estado != PerfilBiometricoColaborador.Estado.ACTIVO:
        raise ValueError('El perfil biométrico del colaborador se encuentra suspendido.')
    if perfil.colaborador.bloqueado:
        raise ValueError('El colaborador se encuentra bloqueado en dotación.')

    ahora = timezone.localtime()
    fecha_marcaje = fecha or ahora.date()
    hora_marcaje = hora or ahora.time().replace(microsecond=0)
    regla = resolver_regla_turno_colaborador(perfil.colaborador)
    minutos_atraso = (
        calcular_minutos_atraso(hora_marcaje, regla)
        if tipo == MarcajeAsistencia.TipoMarcaje.ENTRADA
        else 0
    )

    return MarcajeAsistencia.objects.create(
        colaborador=perfil.colaborador,
        fecha=fecha_marcaje,
        hora=hora_marcaje,
        tipo=tipo,
        origen=MarcajeAsistencia.OrigenMarcaje.BIOMETRICO_LOCAL,
        regla_turno=regla,
        faena=perfil.colaborador.faena,
        minutos_atraso=minutos_atraso,
        observacion=observacion or f'Marcaje biométrico local ({perfil.codigo_reloj})',
        registrado_por=registrado_por,
    )


def importar_marcajes_csv(archivo_csv, registrado_por=None):
    """Importa marcajes desde CSV con columnas: rut,fecha,hora,tipo."""
    contenido = archivo_csv.read().decode('utf-8-sig', errors='replace')
    reader = csv.DictReader(io.StringIO(contenido))
    creados = 0
    errores = []

    for idx, row in enumerate(reader, start=2):
        rut = (row.get('rut') or '').strip()
        fecha_str = (row.get('fecha') or '').strip()
        hora_str = (row.get('hora') or '').strip()
        tipo = (row.get('tipo') or MarcajeAsistencia.TipoMarcaje.ENTRADA).strip().upper()
        if tipo not in MarcajeAsistencia.TipoMarcaje.values:
            tipo = MarcajeAsistencia.TipoMarcaje.ENTRADA

        colaborador = Colaborador.objects.filter(rut=rut).first()
        if not colaborador:
            errores.append(f'Fila {idx}: RUT "{rut}" no encontrado.')
            continue
        try:
            fecha_val = date.fromisoformat(fecha_str)
            hora_val = datetime.strptime(hora_str[:5], '%H:%M').time()
        except ValueError:
            errores.append(f'Fila {idx}: formato inválido de fecha/hora ({fecha_str} {hora_str}).')
            continue

        regla = resolver_regla_turno_colaborador(colaborador)
        atraso = calcular_minutos_atraso(hora_val, regla) if tipo == MarcajeAsistencia.TipoMarcaje.ENTRADA else 0
        MarcajeAsistencia.objects.create(
            colaborador=colaborador,
            fecha=fecha_val,
            hora=hora_val,
            tipo=tipo,
            origen=MarcajeAsistencia.OrigenMarcaje.IMPORTACION_CSV,
            regla_turno=regla,
            faena=colaborador.faena,
            minutos_atraso=atraso,
            registrado_por=registrado_por,
        )
        creados += 1

    return creados, errores


def _dias_traslape_mes(fecha_inicio, fecha_fin, primer_dia_mes, ultimo_dia_mes):
    inicio = max(fecha_inicio, primer_dia_mes)
    fin = min(fecha_fin, ultimo_dia_mes)
    if fin < inicio:
        return 0
    return (fin - inicio).days + 1


@transaction.atomic
def generar_cierre_mensual(anio, mes, usuario=None, cerrar_definitivo=False):
    """Calcula y guarda el consolidado mensual de asistencia para colaboradores vigentes."""
    ultimo_dia_num = calendar.monthrange(anio, mes)[1]
    primer_dia = date(anio, mes, 1)
    ultimo_dia = date(anio, mes, ultimo_dia_num)

    colaboradores = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE, bloqueado=False)
    resultados = []

    for colab in colaboradores:
        incidencias = IncidenciaAsistencia.objects.filter(
            colaborador=colab,
            estado=IncidenciaAsistencia.EstadoIncidencia.APROBADA,
            fecha_inicio__lte=ultimo_dia,
            fecha_fin__gte=primer_dia,
        )

        dias_licencia = 0
        dias_vacaciones = 0
        dias_sin_goce = 0
        horas_extra = Decimal('0.00')

        for inc in incidencias:
            dias = _dias_traslape_mes(inc.fecha_inicio, inc.fecha_fin, primer_dia, ultimo_dia)
            if inc.tipo == IncidenciaAsistencia.TipoIncidencia.LICENCIA_MEDICA:
                dias_licencia += dias
            elif inc.tipo == IncidenciaAsistencia.TipoIncidencia.VACACIONES:
                dias_vacaciones += dias
            elif inc.tipo in (
                IncidenciaAsistencia.TipoIncidencia.PERMISO_SIN_GOCE,
                IncidenciaAsistencia.TipoIncidencia.AUSENCIA,
            ):
                dias_sin_goce += dias
            elif inc.tipo == IncidenciaAsistencia.TipoIncidencia.HORAS_EXTRA:
                horas_extra += inc.horas_extra or Decimal('0.00')

        minutos_atraso = (
            MarcajeAsistencia.objects.filter(
                colaborador=colab,
                fecha__gte=primer_dia,
                fecha__lte=ultimo_dia,
            ).aggregate(total=Sum('minutos_atraso'))['total']
            or 0
        )

        dias_descuento = min(30, dias_licencia + dias_sin_goce)
        dias_trabajados = max(0, 30 - dias_descuento)

        defaults = {
            'dias_trabajados': dias_trabajados,
            'dias_licencia': dias_licencia,
            'dias_vacaciones': dias_vacaciones,
            'dias_ausencia_sin_goce': dias_sin_goce,
            'minutos_atraso_total': minutos_atraso,
            'horas_extra_aprobadas': horas_extra,
        }
        if cerrar_definitivo:
            defaults['cerrado'] = True
            defaults['cerrado_por'] = usuario
            defaults['cerrado_en'] = timezone.now()

        cierre_existente = CierreMensualAsistencia.objects.filter(
            anio=anio, mes=mes, colaborador=colab
        ).first()
        if cierre_existente and cierre_existente.cerrado:
            resultados.append(cierre_existente)
            continue

        obj, _ = CierreMensualAsistencia.objects.update_or_create(
            anio=anio,
            mes=mes,
            colaborador=colab,
            defaults=defaults,
        )
        resultados.append(obj)

    return resultados
