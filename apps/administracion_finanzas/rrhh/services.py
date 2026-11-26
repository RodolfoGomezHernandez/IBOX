"""
Servicios de importacion para el modulo de dotacion.
"""

import calendar
import csv
import logging
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl
from openpyxl.utils.datetime import from_excel
from django.db import transaction

logger = logging.getLogger(__name__)

import uuid
from apps.operaciones.faenas.models import Faena
from apps.operaciones.faenas.services.faenas_service import resolver_faena_estandar
from .models import (
    ModificacionLaboral,
    resolver_perfil_cargo_activo,
    Colaborador,
    HistorialEstado,
    PersonaBloqueada,
    RotacionMensual,
    CargoEstandar,
    GerenciaArea,
    Seccion,
    Turno,
    CentroCosto,
    Region,
    Ciudad,
    Comuna,
    Sector,
    registrar_cargo_pendiente,
    resolver_cargo_estandar,
    resolver_gerencia_area,
    resolver_seccion_estandar,
    resolver_turno_estandar,
    resolver_centro_costo_estandar,
    asegurar_configuraciones_base,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
)
from .rut import formatear_rut, rut_variantes
from .cuenta_bancaria import limpiar_numero_cuenta


def _parse_bool(val, default=False):
    if val is None:
        return default
    v = str(val).strip().upper()
    if v in ('SI', 'SÍ', 'TRUE', '1', 'YES', 'Y', 'T', 'VERDADERO'):
        return True
    if v in ('NO', 'FALSE', '0', 'N', 'F', 'FALSO'):
        return False
    return default


def enriquecer_colaborador_desde_candidato(colaborador, guardar=True):
    """
    Sincroniza y completa campos vacíos de un Colaborador a partir de fichas de Candidato
    con el mismo RUT en Reclutamiento.
    """
    from apps.administracion_finanzas.personas.models import Candidato
    from apps.administracion_finanzas.rrhh.rut import rut_variantes

    if not colaborador or not colaborador.rut:
        return False

    candidatos = list(
        Candidato.objects.filter(rut__in=rut_variantes(colaborador.rut))
        .order_by('-fecha_postulacion', '-id')
    )
    if not candidatos:
        return False

    modificado = False

    for c in candidatos:
        # Nombres
        if not colaborador.nombres and c.nombres:
            colaborador.nombres = c.nombres
            modificado = True
        if not colaborador.primer_apellido and c.primer_apellido:
            colaborador.primer_apellido = c.primer_apellido
            modificado = True
        if not colaborador.segundo_apellido and c.segundo_apellido:
            colaborador.segundo_apellido = c.segundo_apellido
            modificado = True
        if not colaborador.nombre_completo and c.nombre_completo:
            colaborador.nombre_completo = c.nombre_completo
            modificado = True

        # Demográficos
        if not colaborador.sexo and c.sexo:
            colaborador.sexo = c.sexo
            modificado = True
        if not colaborador.fecha_nacimiento and c.fecha_nacimiento:
            colaborador.fecha_nacimiento = c.fecha_nacimiento
            modificado = True
        if not colaborador.estado_civil and c.estado_civil:
            colaborador.estado_civil = c.estado_civil
            modificado = True
        if (not colaborador.nacionalidad or colaborador.nacionalidad == 'CHILENA') and c.nacionalidad and c.nacionalidad != 'CHILENA':
            colaborador.nacionalidad = c.nacionalidad
            modificado = True
        if not colaborador.escolaridad and c.escolaridad:
            colaborador.escolaridad = c.escolaridad
            modificado = True
        if not colaborador.titulo_profesional and c.titulo_profesional:
            colaborador.titulo_profesional = c.titulo_profesional
            modificado = True

        # Tallas / EPP
        if not colaborador.talla_ropa and c.talla_ropa:
            colaborador.talla_ropa = c.talla_ropa
            modificado = True
        if not colaborador.numero_calzado and c.numero_calzado:
            colaborador.numero_calzado = c.numero_calzado
            modificado = True

        # Contacto y Residencia
        if not colaborador.telefono and c.telefono:
            colaborador.telefono = c.telefono
            modificado = True
        if not colaborador.email and c.email:
            colaborador.email = c.email
            modificado = True
        if not colaborador.direccion and c.direccion:
            dir_completa = f"{c.direccion} {c.numero or ''}".strip()
            colaborador.direccion = dir_completa
            modificado = True
        if not colaborador.ciudad and c.ciudad:
            colaborador.ciudad = c.ciudad
            modificado = True
        if not colaborador.comuna and c.comuna:
            colaborador.comuna = c.comuna
            modificado = True

        # Contacto de Emergencia
        if not colaborador.contacto_emergencia_nombre and c.contacto_emergencia_nombre:
            colaborador.contacto_emergencia_nombre = c.contacto_emergencia_nombre
            modificado = True
        if not colaborador.contacto_emergencia_parentesco and c.contacto_emergencia_parentesco:
            colaborador.contacto_emergencia_parentesco = c.contacto_emergencia_parentesco
            modificado = True
        if not colaborador.contacto_emergencia_telefono and c.contacto_emergencia_telefono:
            colaborador.contacto_emergencia_telefono = c.contacto_emergencia_telefono
            modificado = True

        # Previsión, Salud y Discapacidad
        if not colaborador.afp and c.afp:
            colaborador.afp = c.afp
            modificado = True
        if not colaborador.sistema_salud and c.prevision_salud:
            colaborador.sistema_salud = c.prevision_salud
            modificado = True
        if not colaborador.isapre and c.isapre:
            colaborador.isapre = c.isapre
            modificado = True
        if not colaborador.es_pensionado and c.es_pensionado:
            colaborador.es_pensionado = c.es_pensionado
            colaborador.tipo_pension = c.tipo_pension or 'NO'
            modificado = True
        elif (not colaborador.tipo_pension or colaborador.tipo_pension == 'NO') and c.tipo_pension and c.tipo_pension != 'NO':
            colaborador.tipo_pension = c.tipo_pension
            colaborador.es_pensionado = True
            modificado = True
        if not colaborador.tiene_discapacidad and c.tiene_discapacidad:
            colaborador.tiene_discapacidad = c.tiene_discapacidad
            colaborador.tipo_discapacidad = c.tipo_discapacidad or 'NO'
            modificado = True
        elif (not colaborador.tipo_discapacidad or colaborador.tipo_discapacidad == 'NO') and c.tipo_discapacidad and c.tipo_discapacidad != 'NO':
            colaborador.tipo_discapacidad = c.tipo_discapacidad
            colaborador.tiene_discapacidad = True
            modificado = True

        # Datos Bancarios
        if not colaborador.banco and c.banco:
            colaborador.banco = c.banco
            modificado = True
        if not colaborador.tipo_cuenta and c.tipo_cuenta:
            colaborador.tipo_cuenta = c.tipo_cuenta
            modificado = True
        if not colaborador.numero_cuenta and c.numero_cuenta:
            colaborador.numero_cuenta = c.numero_cuenta
            modificado = True

        # Fotos
        if not colaborador.foto or not getattr(colaborador.foto, 'name', None):
            foto_origen = c.foto_selfie or c.foto_reconocimiento_facial or c.foto_cedula_frente
            if foto_origen and getattr(foto_origen, 'name', None):
                colaborador.foto = foto_origen
                modificado = True

        # Cargo / Área si no tenía
        if not colaborador.cargo and c.solicitud_asociada and c.solicitud_asociada.cargo:
            colaborador.cargo = c.solicitud_asociada.cargo
            modificado = True
        if not colaborador.area and c.solicitud_asociada and c.solicitud_asociada.area:
            colaborador.area = c.solicitud_asociada.area
            modificado = True
        if not colaborador.seccion and c.solicitud_asociada and c.solicitud_asociada.seccion:
            colaborador.seccion = c.solicitud_asociada.seccion
            modificado = True
        if not colaborador.turno and c.solicitud_asociada and c.solicitud_asociada.turno:
            colaborador.turno = c.solicitud_asociada.turno
            modificado = True

    # Inferencia de Región y Cargo Estándar si aún faltan
    if not colaborador.region and (colaborador.ciudad or colaborador.comuna):
        from apps.administracion_finanzas.rrhh.models import normalizar_texto_match as normalizar
        if colaborador.comuna:
            com_obj = Comuna.objects.filter(nombre_normalizado=normalizar(colaborador.comuna)).first()
            if com_obj and com_obj.ciudad and com_obj.ciudad.region:
                colaborador.region = com_obj.ciudad.region.nombre
                modificado = True
        if not colaborador.region and colaborador.ciudad:
            ciu_obj = Ciudad.objects.filter(nombre_normalizado=normalizar(colaborador.ciudad)).first()
            if ciu_obj and ciu_obj.region:
                colaborador.region = ciu_obj.region.nombre
                modificado = True

    if not colaborador.cargo_estandar and colaborador.cargo:
        from apps.administracion_finanzas.rrhh.models import normalizar_texto_match as normalizar
        cargo_est = CargoEstandar.objects.filter(nombre_normalizado=normalizar(colaborador.cargo), activo=True).first()
        if cargo_est:
            colaborador.cargo_estandar = cargo_est
            modificado = True

    if modificado and guardar:
        colaborador.save()

    return modificado


HEADER_ROW = 10
DATA_START = 11
MESES = {
    1: 'Enero',
    2: 'Febrero',
    3: 'Marzo',
    4: 'Abril',
    5: 'Mayo',
    6: 'Junio',
    7: 'Julio',
    8: 'Agosto',
    9: 'Septiembre',
    10: 'Octubre',
    11: 'Noviembre',
    12: 'Diciembre',
}
MESES_CORTOS = {
    1: 'Ene',
    2: 'Feb',
    3: 'Mar',
    4: 'Abr',
    5: 'May',
    6: 'Jun',
    7: 'Jul',
    8: 'Ago',
    9: 'Sep',
    10: 'Oct',
    11: 'Nov',
    12: 'Dic',
}
MESES_ALIAS = {
    'ene': 1,
    'enero': 1,
    'jan': 1,
    'january': 1,
    'feb': 2,
    'febrero': 2,
    'february': 2,
    'mar': 3,
    'marzo': 3,
    'march': 3,
    'abr': 4,
    'abril': 4,
    'apr': 4,
    'april': 4,
    'may': 5,
    'mayo': 5,
    'jun': 6,
    'junio': 6,
    'june': 6,
    'jul': 7,
    'julio': 7,
    'july': 7,
    'ago': 8,
    'agosto': 8,
    'aug': 8,
    'august': 8,
    'sep': 9,
    'sept': 9,
    'septiembre': 9,
    'september': 9,
    'oct': 10,
    'octubre': 10,
    'october': 10,
    'nov': 11,
    'noviembre': 11,
    'november': 11,
    'dic': 12,
    'diciembre': 12,
    'dec': 12,
    'december': 12,
}


def _limpiar_str(valor):
    if valor is None:
        return ''
    return str(valor).strip()


def _limpiar_str_upper(valor):
    texto = _limpiar_str(valor)
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip().upper()


def _normalizar_cargo(valor):
    """
    Estandarizacion de cargo para carga masiva:
    - convierte a MAYUSCULAS
    - elimina numeros
    - elimina simbolos repetidos y espacios extra
    """
    texto = _limpiar_str_upper(valor)
    if not texto:
        return ''

    # Quita digitos (ej: "OPERARIO 1" -> "OPERARIO")
    texto = re.sub(r'\d+', ' ', texto)
    # Mantiene letras (incluye acentos), slash y guion para cargos compuestos.
    texto = re.sub(r'[^A-ZÁÉÍÓÚÜÑ/\- ]+', ' ', texto)
    texto = re.sub(r'\s+', ' ', texto).strip(' /-')
    return texto.strip()


def _limpiar_rut(rut_raw):
    rut_formateado = formatear_rut(rut_raw, validar=True)
    if rut_formateado:
        return rut_formateado
        
    from .rut import limpiar_rut, calcular_dv
    cleaned = limpiar_rut(rut_raw)
    if cleaned and len(cleaned) >= 7:
        cuerpo = cleaned[:-1]
        dv = calcular_dv(cuerpo)
        if dv:
            return formatear_rut(f"{cuerpo}-{dv}", validar=True)
            
    return None


def _rut_variantes(rut):
    return rut_variantes(rut)


def _buscar_colaborador_por_rut(rut):
    variantes = _rut_variantes(rut)
    if not variantes:
        return None, None

    candidatos = list(Colaborador.objects.filter(rut__in=variantes).order_by('created_at'))
    if not candidatos:
        return None, None
    if len(candidatos) == 1:
        return candidatos[0], None

    for rut_preferido in (rut, rut.replace('-', '')):
        for candidato in candidatos:
            if candidato.rut == rut_preferido:
                return (
                    candidato,
                    f'Se encontraron multiples registros para el RUT {rut}. '
                    f'Se actualizo {rut_preferido}.',
                )

    return (
        candidatos[0],
        f'Se encontraron multiples registros para el RUT {rut}. '
        f'Se actualizo {candidatos[0].rut}.',
    )


def _resolver_estado(estado_ficha, estado_actual=None, bloqueado=False):
    """
    Estado laboral segun la columna 'Estado Ficha' del Excel.

    El bloqueo manda sobre la planilla: si la fila viene NO RECOMENDABLE, la
    persona queda FINIQUITADA aunque el Excel la declare vigente. Bloquear es
    una desvinculacion, y la carga no puede resucitar a alguien bloqueado. El
    resumen de la carga avisa cada RUT en esa situacion para que no pase
    inadvertido.
    """
    if bloqueado:
        return 'FINIQUITADO'
    estado_normalizado = _normalizar_header(estado_ficha)
    if 'vigente' in estado_normalizado:
        return 'VIGENTE'
    if 'finiqui' in estado_normalizado:
        return 'FINIQUITADO'
    if estado_actual in {'VIGENTE', 'FINIQUITADO'}:
        return estado_actual
    return 'FINIQUITADO'


def _resolver_bloqueo(estado_ficha, estado_recomendable, bloqueado_previo=False):
    """
    El Excel marca el bloqueo por dos columnas distintas: 'Estado Ficha' con
    'Bloqueado', o 'Estado Recomendable' con 'NO RECOMENDABLE'.
    Si ya venia bloqueado previamente, se conserva el bloqueo.
    """
    if 'bloque' in _normalizar_header(estado_ficha):
        return True
    if _limpiar_str_upper(estado_recomendable) == 'NO RECOMENDABLE':
        return True
    return bloqueado_previo


def _registrar_cambio_estado(colaborador, estado_anterior, estado_nuevo, motivo):
    if not colaborador or not estado_anterior or estado_anterior == estado_nuevo:
        return
    HistorialEstado.objects.create(
        colaborador=colaborador,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        motivo=motivo,
    )


def _parse_fecha_desde_texto(texto):
    partes = re.split(r'[\/\-.]', texto)
    if len(partes) == 3 and all(parte.isdigit() for parte in partes):
        a, b, c = partes
        anio = int(c)
        if anio < 100:
            anio += 2000 if anio < 70 else 1900

        primero = int(a)
        segundo = int(b)

        # Estandar Chile: dd/mm/aaaa. Si viene mm/dd/aaaa con segundo>12, se corrige.
        if primero > 12:
            dia, mes = primero, segundo
        elif segundo > 12:
            dia, mes = segundo, primero
        else:
            dia, mes = primero, segundo

        try:
            return date(anio, mes, dia)
        except ValueError:
            return None
    return None


def _parse_fecha(valor):
    if not valor:
        return None
    if isinstance(valor, (date, datetime)):
        return valor.date() if isinstance(valor, datetime) else valor
    if isinstance(valor, (int, float, Decimal)):
        try:
            excel_value = float(valor)
            fecha_excel = from_excel(excel_value)
            if isinstance(fecha_excel, datetime):
                return fecha_excel.date()
            if isinstance(fecha_excel, date):
                return fecha_excel
        except Exception:
            pass

    texto = str(valor).strip()
    if texto in ('', '00-00-0000', '00/00/0000', 'None', 'nan'):
        return None

    fecha_texto = _parse_fecha_desde_texto(texto)
    if fecha_texto:
        return fecha_texto

    for fmt in ('%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%Y-%m-%d', '%Y/%m/%d', '%m/%d/%Y', '%m-%d-%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _normalizar_texto(valor):
    texto = _limpiar_str(valor)
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip()


def _normalizar_header(valor):
    texto = _normalizar_texto(valor).lower()
    texto = texto.replace('%', ' porcentaje ')
    texto = re.sub(r'[^a-z0-9 ]+', ' ', texto)
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip()


def _parse_anio(valor):
    if isinstance(valor, datetime):
        return valor.year
    if isinstance(valor, date):
        return valor.year
    if isinstance(valor, (int, float, Decimal)):
        entero = int(valor)
        if 1900 <= entero <= 2100:
            return entero
        return None

    texto = _normalizar_texto(valor)
    match = re.search(r'(19|20)\d{2}', texto)
    if match:
        return int(match.group(0))
    return None


def _parse_mes(valor):
    if isinstance(valor, datetime):
        return valor.month
    if isinstance(valor, date):
        return valor.month
    if isinstance(valor, (int, float, Decimal)):
        entero = int(valor)
        if 1 <= entero <= 12:
            return entero
        return None

    texto = _normalizar_header(valor)
    if not texto:
        return None
    if texto.isdigit():
        entero = int(texto)
        if 1 <= entero <= 12:
            return entero
    for token in texto.split():
        if token in MESES_ALIAS:
            return MESES_ALIAS[token]
    return None


def _parse_decimal_texto(texto):
    if not texto:
        return None

    texto = texto.strip()
    negativo = texto.startswith('(') and texto.endswith(')')
    texto = texto.strip('()').replace(' ', '')

    if ',' in texto and '.' in texto:
        if texto.rfind(',') > texto.rfind('.'):
            texto = texto.replace('.', '').replace(',', '.')
        else:
            texto = texto.replace(',', '')
    elif ',' in texto:
        partes = texto.split(',')
        if len(partes) == 2 and len(partes[1]) <= 2:
            texto = texto.replace(',', '.')
        else:
            texto = texto.replace(',', '')
    elif texto.count('.') > 1:
        partes = texto.split('.')
        texto = ''.join(partes[:-1]) + '.' + partes[-1]

    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None

    return -valor if negativo else valor


def _parse_porcentaje(valor):
    if valor in (None, ''):
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor)).quantize(Decimal('0.01'))

    texto = _normalizar_texto(valor)
    if not texto:
        return None

    numero = _parse_decimal_texto(texto.replace('%', ''))
    if numero is None:
        return None
    return numero.quantize(Decimal('0.01'))


def _segmentar_linea(linea, delimitador):
    if delimitador:
        return next(csv.reader([linea], delimiter=delimitador))
    if linea.startswith('|') and linea.endswith('|'):
        return [parte.strip() for parte in linea.strip('|').split('|')]
    return [parte.strip() for parte in re.split(r'\s{2,}', linea) if parte.strip()]


def _buscar_mapeo_headers_rotacion(headers):
    mapping = {}
    for idx, valor in enumerate(headers):
        header = _normalizar_header(valor)
        if not header:
            continue
        if 'anio' not in mapping and header in {'anio', 'ano', 'year'}:
            mapping['anio'] = idx
            continue
        if 'mes' not in mapping and (header == 'mes' or header.startswith('mes ')):
            mapping['mes'] = idx
            continue
        if 'rotacion' not in mapping and 'rotacion' in header:
            mapping['rotacion'] = idx
    if {'anio', 'mes', 'rotacion'} <= set(mapping.keys()):
        return mapping
    return None


def _extraer_rotacion_desde_tabla(texto):
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        raise ValueError('La tabla de rotacion esta vacia.')

    delimitador = None
    muestra = '\n'.join(lineas[:5])
    if '\t' in muestra:
        delimitador = '\t'
    elif ';' in muestra:
        delimitador = ';'
    elif ',' in muestra:
        delimitador = ','

    filas = [_segmentar_linea(linea, delimitador) for linea in lineas]
    filas = [fila for fila in filas if fila]

    mapping = None
    start_index = None
    for idx, fila in enumerate(filas[:10]):
        mapping = _buscar_mapeo_headers_rotacion(fila)
        if mapping:
            start_index = idx + 1
            break

    if mapping is None:
        raise ValueError('La tabla debe incluir las columnas Ano, Mes y % de Rotacion.')

    registros = []
    errores = []
    for row_num, fila in enumerate(filas[start_index:], start=start_index + 1):
        if all(not _limpiar_str(valor) for valor in fila):
            continue
        if set(fila) <= {'-', '--', '---'}:
            continue

        anio_valor = fila[mapping['anio']] if mapping['anio'] < len(fila) else None
        mes_valor = fila[mapping['mes']] if mapping['mes'] < len(fila) else None
        rotacion_valor = fila[mapping['rotacion']] if mapping['rotacion'] < len(fila) else None

        anio = _parse_anio(anio_valor)
        mes = _parse_mes(mes_valor)
        porcentaje = _parse_porcentaje(rotacion_valor)

        if anio is None or mes is None or porcentaje is None:
            errores.append(f'Fila {row_num}: no se pudo interpretar Ano, Mes o % de Rotacion.')
            continue

        registros.append(
            {
                'anio': anio,
                'mes': mes,
                'porcentaje': porcentaje,
            }
        )

    return registros, errores


def calcular_rotacion_mensual_periodo(year, month):
    """
    Calcula la tasa de rotacion mensual para un mes y anio especificos segun la
    formula recomendada de Nimbus ERP:
        Tasa (%) = (Bajas del Mes / Dotacion Promedio del Mes) * 100
    Donde:
        Dotacion Inicio   = Colaboradores vigentes al dia 1 del mes (ingreso < inicio_mes y termino >= inicio_mes).
        Dotacion Fin      = Colaboradores vigentes al ultimo dia del mes (ingreso <= fin_mes y termino > fin_mes).
        Dotacion Promedio = (Dotacion Inicio + Dotacion Fin) / 2.0
        Bajas             = Colaboradores desvinculados (fecha_termino_contrato) dentro del mes.
        Ingresos          = Colaboradores incorporados (fecha_ingreso) dentro del mes.
    """
    _, ultimo_dia = calendar.monthrange(year, month)
    inicio_mes = date(year, month, 1)
    fin_mes = date(year, month, ultimo_dia)

    # 1. Dotacion a inicio de mes
    dot_inicio = Colaborador.objects.filter(
        fecha_ingreso__lt=inicio_mes
    ).exclude(
        fecha_termino_contrato__lt=inicio_mes
    ).count()

    # 2. Dotacion a fin de mes
    dot_fin = Colaborador.objects.filter(
        fecha_ingreso__lte=fin_mes
    ).exclude(
        fecha_termino_contrato__lte=fin_mes
    ).count()

    # 3. Bajas / Finiquitos desvinculados durante el mes
    bajas = Colaborador.objects.filter(
        fecha_termino_contrato__gte=inicio_mes,
        fecha_termino_contrato__lte=fin_mes
    ).count()

    # 4. Nuevas contrataciones / ingresos durante el mes
    ingresos = Colaborador.objects.filter(
        fecha_ingreso__gte=inicio_mes,
        fecha_ingreso__lte=fin_mes
    ).count()

    promedio = (dot_inicio + dot_fin) / 2.0
    if promedio > 0:
        porcentaje = round((bajas / promedio) * 100, 2)
    else:
        porcentaje = 0.0

    return {
        'anio': year,
        'mes': MESES.get(month, str(month)),
        'mes_num': month,
        'porcentaje': porcentaje,
        'dot_inicio': dot_inicio,
        'ingresos': ingresos,
        'bajas': bajas,
        'dot_fin': dot_fin,
        'promedio': round(promedio, 1),
    }


def obtener_kpi_rotacion(anio_seleccionado=None):
    hoy = date.today()
    anio_actual = hoy.year

    # Anios disponibles en la dotacion real
    anios_colaboradores = set()
    anios_ingreso = Colaborador.objects.filter(
        fecha_ingreso__isnull=False
    ).values_list('fecha_ingreso__year', flat=True).distinct()
    anios_termino = Colaborador.objects.filter(
        fecha_termino_contrato__isnull=False
    ).values_list('fecha_termino_contrato__year', flat=True).distinct()

    anios_colaboradores.update(anios_ingreso)
    anios_colaboradores.update(anios_termino)

    anios_manuales = set(RotacionMensual.objects.values_list('anio', flat=True).distinct())

    todos_anios = sorted({*anios_colaboradores, *anios_manuales, anio_actual}, reverse=True)
    anios_disponibles = [a for a in todos_anios if a and a >= 2020]

    if anio_seleccionado is None:
        anio_seleccionado = anio_actual

    if anio_seleccionado not in anios_disponibles:
        anios_disponibles = sorted({*anios_disponibles, anio_seleccionado}, reverse=True)

    # Si hay colaboradores en la base de datos, realizamos el calculo automatico deduciendo
    # a partir de la dotacion y los finiquitos reales.
    hay_colaboradores = Colaborador.objects.exists()

    if hay_colaboradores:
        # Meses a evaluar segun el anio
        if anio_seleccionado == anio_actual:
            max_mes = hoy.month
        elif anio_seleccionado < anio_actual:
            max_mes = 12
        else:
            max_mes = 12

        tabla = [
            calcular_rotacion_mensual_periodo(anio_seleccionado, m)
            for m in range(1, max_mes + 1)
        ]

        tiene_datos = any(r['dot_fin'] > 0 or r['bajas'] > 0 for r in tabla)

        return {
            'anio': anio_seleccionado,
            'anios_disponibles': anios_disponibles or [anio_actual],
            'tabla': tabla,
            'grafico': {
                'labels': [MESES_CORTOS.get(r['mes_num'], r['mes']) for r in tabla],
                'values': [r['porcentaje'] for r in tabla],
            },
            'tiene_datos': tiene_datos,
            'mensaje': (
                f'Calculo automatico de rotacion mensual para {anio_seleccionado} (Bajas / Dotacion Promedio).'
                if tiene_datos
                else f'Sin registros de dotacion para {anio_seleccionado}.'
            ),
        }

    # Fallback para pruebas unitarias aisladas donde solo se pre-cargan registros en RotacionMensual
    registros = list(RotacionMensual.objects.filter(anio=anio_seleccionado).order_by('mes'))
    tabla = [
        {
            'anio': registro.anio,
            'mes': registro.mes_nombre,
            'mes_num': registro.mes,
            'porcentaje': round(float(registro.porcentaje), 2),
        }
        for registro in registros
    ]

    return {
        'anio': anio_seleccionado,
        'anios_disponibles': anios_disponibles or [anio_actual],
        'tabla': tabla,
        'grafico': {
            'labels': [MESES_CORTOS.get(registro.mes, registro.mes_nombre) for registro in registros],
            'values': [round(float(registro.porcentaje), 2) for registro in registros],
        },
        'tiene_datos': bool(registros),
        'mensaje': (
            f'Sin registros para {anio_seleccionado}.'
            if not registros
            else f'Consulta de rotacion para {anio_seleccionado}.'
        ),
    }


def obtener_contexto_evaluacion_colaborador(rut=None, colaborador=None):
    if colaborador is None:
        if not rut:
            raise ValueError('Debes indicar un rut o una instancia de colaborador.')
        colaborador = (
            Colaborador.objects.select_related('perfil_cargo')
            .filter(rut__in=rut_variantes(rut))
            .first()
        )

    if colaborador is None:
        return None

    if colaborador.perfil_cargo_id:
        colaborador = (
            Colaborador.objects.select_related('perfil_cargo')
            .filter(pk=colaborador.pk)
            .first()
            or colaborador
        )

    perfil = colaborador.perfil_cargo
    if not perfil:
        return {
            'colaborador': {
                'rut': colaborador.rut_formateado,
                'nombre_completo': colaborador.nombre_completo,
                'cargo': colaborador.cargo or '',
                'area': colaborador.area or '',
                'modo_asignacion_perfil': colaborador.modo_asignacion_perfil,
            },
            'perfil': None,
            'dependencia_directa': '',
            'personas_a_cargo': [],
            'subrogantes': [],
            'competencias_esperadas': [],
        }
    dependencia_directa = ''
    if perfil.jefatura_colaborador_id:
        dependencia_directa = perfil.jefatura_colaborador.nombre_completo
    elif perfil.depende_de:
        dependencia_directa = perfil.depende_de

    return {
        'colaborador': {
            'rut': colaborador.rut_formateado,
            'nombre_completo': colaborador.nombre_completo,
            'cargo': colaborador.cargo or '',
            'area': colaborador.area or '',
            'modo_asignacion_perfil': colaborador.modo_asignacion_perfil,
        },
        'perfil': {
            'id': perfil.pk,
            'nombre_cargo': perfil.nombre_cargo,
            'area': perfil.gerencia,
            'seccion': perfil.area,
            'depende_de': dependencia_directa,
            'objetivo_cargo': perfil.objetivo_cargo,
            'activo': perfil.activo,
        },
        'dependencia_directa': dependencia_directa,
        'personas_a_cargo': [
            {
                'rut': persona.rut_formateado,
                'nombre_completo': persona.nombre_completo,
                'cargo': persona.cargo or '',
                'area': persona.area or '',
                'seccion': persona.seccion or '',
                'foto': None,
            }
            for persona in perfil.colaboradores_a_cargo.all().order_by('nombre_completo')
        ],
        'subrogantes': [
            relacion.nombre_cargo
            for relacion in perfil.relaciones.filter(tipo='SUBROGANTE').order_by('orden', 'id')
        ],
        'competencias_esperadas': [
            {
                'categoria': competencia.categoria,
                'criterio': competencia.criterio,
                'nivel_esperado': competencia.nivel_esperado,
                'descripcion_nivel': competencia.descripcion_nivel,
                'orden': competencia.orden,
            }
            for competencia in perfil.competencias.all().order_by('orden', 'id')
        ],
    }


def procesar_fichas(archivo_file):
    """
    Lee el Reporte de Fichas y hace upsert en Colaborador validando estrictamente
    contra las configuraciones organizacionales admitidas.

    Returns:
        dict con claves: creados, actualizados, omitidos, omitidos_rol_privado,
        auto_finiquitados, pendientes_cargo, no_recomendables, rechazados_incompatibles, errores
    """
    asegurar_configuraciones_base()

    wb = openpyxl.load_workbook(archivo_file, read_only=True, data_only=True)
    ws = wb.active

    headers = {}
    for col_idx, cell in enumerate(ws[HEADER_ROW], start=1):
        valor = _normalizar_header(cell.value)
        if valor:
            headers[valor] = col_idx

    for campo in ['rut', 'nombres', 'primer apellido']:
        if campo not in headers:
            raise ValueError(
                f"El archivo no tiene la columna obligatoria '{campo}'. "
                "Verifica que sea el Reporte de Fichas correcto."
            )

    def col(row, nombre):
        idx = headers.get(nombre)
        if idx is None:
            alias_map = {
                'fecha ingreso': ['fecha de ingreso', 'f ingreso'],
                'fecha termino contrato': ['fecha de termino contrato', 'fecha termino de contrato', 'f termino contrato'],
                'fecha nacimiento': ['fecha de nacimiento', 'f nacimiento'],
                'codigo ficha': ['codigo de ficha'],
                'estado ficha': ['estado de ficha'],
                'tipo contrato': ['tipo de contrato'],
                'centro costo': ['centro de costo'],
                'primer apellido': ['apellido paterno'],
                'segundo apellido': ['apellido materno'],
            }
            for alias in alias_map.get(nombre, []):
                idx = headers.get(alias)
                if idx is not None:
                    break
        if idx is None:
            return None
        return row[idx - 1].value

    creados = 0
    actualizados = 0
    omitidos = 0
    omitidos_rol_privado = 0
    auto_finiquitados = 0
    pendientes_cargo = 0
    errores = []
    no_recomendables = []
    rechazados_incompatibles = []
    ruts_presentes = set()
    fecha_carga = date.today()

    cargos_pendientes_registrados = set()
    colaboradores_db = list(Colaborador.objects.all().order_by('created_at'))
    cache_ruts = {}
    for c in colaboradores_db:
        for variante in _rut_variantes(c.rut):
            cache_ruts.setdefault(variante, []).append(c)

    def _buscar_col_local(rut_val):
        variantes = _rut_variantes(rut_val)
        candidatos = []
        for v in variantes:
            candidatos.extend(cache_ruts.get(v, []))
        if not candidatos:
            return None, None

        seen = set()
        candidatos_uniq = []
        for c in candidatos:
            if c.rut not in seen:
                seen.add(c.rut)
                candidatos_uniq.append(c)

        if len(candidatos_uniq) == 1:
            return candidatos_uniq[0], None

        for rut_preferido in (rut_val, rut_val.replace('-', '')):
            for candidato in candidatos_uniq:
                if candidato.rut == rut_preferido:
                    return (
                        candidato,
                        f'Se encontraron multiples registros para el RUT {rut_val}. Se actualizo {rut_preferido}.',
                    )

        return (
            candidatos_uniq[0],
            f'Se encontraron multiples registros para el RUT {rut_val}. Se actualizo {candidatos_uniq[0].rut}.',
        )

    # Catálogos existentes para verificación estricta
    tiene_catalogo_cargos = CargoEstandar.objects.filter(activo=True).exists()
    tiene_catalogo_gerencias = GerenciaArea.objects.filter(activo=True).exists()
    tiene_catalogo_secciones = Seccion.objects.filter(activo=True).exists()
    tiene_catalogo_turnos = Turno.objects.filter(activo=True).exists()
    tiene_catalogo_cc = CentroCosto.objects.filter(activo=True).exists()

    # 1. Leer todas las filas no vacías del Excel
    filas_leidas = []
    for row_num, row in enumerate(
        ws.iter_rows(min_row=DATA_START, values_only=False),
        start=DATA_START,
    ):
        if all(cell.value is None or str(cell.value).strip() == '' for cell in row):
            continue
        filas_leidas.append((row_num, row))

    # 2. Si un RUT viene repetido en el archivo (ej. historial finiquitado + contrato vigente),
    # priorizar la fila VIGENTE y con fecha de ingreso más reciente.
    filas_por_rut = {}
    filas_a_procesar = []

    for row_num, row in filas_leidas:
        rut_raw = row[headers['rut'] - 1].value
        rut = _limpiar_rut(rut_raw)
        if not rut:
            filas_a_procesar.append((row_num, row))
            continue

        estado_ficha_raw = _limpiar_str_upper(col(row, 'estado ficha'))
        es_vigente = 'VIGENTE' in _normalizar_header(estado_ficha_raw)
        fecha_ing = _parse_fecha(col(row, 'fecha ingreso'))
        # Ponderación: vigente (1/0), fecha_ingreso más reciente, número de fila
        score = (1 if es_vigente else 0, fecha_ing or date.min, row_num)

        if rut not in filas_por_rut:
            filas_por_rut[rut] = (score, row_num, row)
        else:
            prev_score, _, _ = filas_por_rut[rut]
            if score > prev_score:
                filas_por_rut[rut] = (score, row_num, row)

    for score, row_num, row in filas_por_rut.values():
        filas_a_procesar.append((row_num, row))

    filas_a_procesar.sort(key=lambda x: x[0])

    with transaction.atomic():
        for row_num, row in filas_a_procesar:
            rut_raw = row[headers['rut'] - 1].value
            rut = _limpiar_rut(rut_raw)


            nombres = _limpiar_str_upper(col(row, 'nombres'))
            paterno = _limpiar_str_upper(col(row, 'primer apellido'))
            materno = _limpiar_str_upper(col(row, 'segundo apellido'))

            if not nombres and col(row, 'nombre'):
                nombres = _limpiar_str_upper(col(row, 'nombre'))

            if not paterno and nombres:
                partes = nombres.split()
                if len(partes) >= 2:
                    nombres = partes[0]
                    paterno = partes[1]
                    if len(partes) >= 3 and not materno:
                        materno = " ".join(partes[2:])

            nombre_completo = f"{nombres} {paterno} {materno}".strip()
            if not nombre_completo:
                nombre_completo = _limpiar_str_upper(col(row, 'nombre')) or ''

            if not rut:
                omitidos += 1
                motivo = f"RUT '{rut_raw}' no es un RUT chileno valido."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': str(rut_raw or 'SIN RUT'),
                    'nombre': nombre_completo or 'SIN NOMBRE',
                    'campo': 'RUT',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num}: {motivo}")
                continue

            colaborador_existente, warning = _buscar_col_local(rut)
            if warning:
                errores.append(f'Fila {row_num}: {warning}')
            if colaborador_existente and colaborador_existente.rol_privado:
                omitidos_rol_privado += 1
                continue

            if not nombres and not paterno and not nombre_completo:
                omitidos += 1
                motivo = "Faltan nombres o apellido paterno obligatorios."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo or 'SIN NOMBRE',
                    'campo': 'NOMBRES / APELLIDOS',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut}): {motivo}")
                continue

            # 1. Validación de Cargo
            cargo_limpio = _normalizar_cargo(col(row, 'cargo')) or None
            faena_raw = _limpiar_str_upper(col(row, 'faena'))
            faena_obj = resolver_faena_estandar(faena_raw) if faena_raw else None
            cargo_estandar = resolver_cargo_estandar(cargo_limpio) if cargo_limpio else None
            if cargo_limpio and not cargo_estandar and tiene_catalogo_cargos:
                omitidos += 1
                motivo = f"Cargo '{cargo_limpio}' no esta configurado en el catalogo de cargos admitidos."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo,
                    'campo': 'CARGO',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut} - {nombre_completo}): {motivo}")
                registrar_cargo_pendiente(cargo_limpio, origen='carga_fichas')
                pendientes_cargo += 1
                continue

            # 2. Validación de Gerencia / Área
            area_raw = _limpiar_str_upper(col(row, 'area'))
            gerencia_obj = resolver_gerencia_area(area_raw) if area_raw else None
            if area_raw and not gerencia_obj and tiene_catalogo_gerencias:
                omitidos += 1
                motivo = f"Gerencia/Area '{area_raw}' no existe en el catalogo de areas admitidas."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo,
                    'campo': 'AREA',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut} - {nombre_completo}): {motivo}")
                continue

            # 3. Validación de Sección
            seccion_raw = _limpiar_str_upper(col(row, 'seccion'))
            seccion_obj = resolver_seccion_estandar(seccion_raw, gerencia=gerencia_obj) if seccion_raw else None
            if seccion_raw and not seccion_obj and tiene_catalogo_secciones:
                omitidos += 1
                motivo = f"Seccion '{seccion_raw}' no existe en el catalogo de secciones admitidas."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo,
                    'campo': 'SECCION',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut} - {nombre_completo}): {motivo}")
                continue

            # 4. Validación de Turno
            turno_raw = _limpiar_str_upper(col(row, 'turno'))
            turno_obj = resolver_turno_estandar(turno_raw) if turno_raw else None
            if turno_raw and not turno_obj and tiene_catalogo_turnos:
                omitidos += 1
                motivo = f"Turno '{turno_raw}' no existe en el catalogo de turnos configurados."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo,
                    'campo': 'TURNO',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut} - {nombre_completo}): {motivo}")
                continue

            # 5. Validación de Centro de Costo
            cc_raw = _limpiar_str_upper(col(row, 'centro costo'))
            cc_obj = resolver_centro_costo_estandar(cc_raw) if cc_raw else None
            if cc_raw and not cc_obj and tiene_catalogo_cc:
                omitidos += 1
                motivo = f"Centro de Costo '{cc_raw}' no existe en el catalogo de centros de costo admitidos."
                rechazados_incompatibles.append({
                    'fila': row_num,
                    'rut': rut,
                    'nombre': nombre_completo,
                    'campo': 'CENTRO COSTO',
                    'motivo': motivo,
                })
                errores.append(f"Fila {row_num} (RUT {rut} - {nombre_completo}): {motivo}")
                continue

            estado_ficha = _limpiar_str_upper(col(row, 'estado ficha'))
            estado_actual = colaborador_existente.estado if colaborador_existente else None

            # El bloqueo se resuelve primero porque manda sobre lo que declare
            # la planilla: NO RECOMENDABLE implica finiquito.
            bloqueado_previo = bool(colaborador_existente and colaborador_existente.esta_bloqueado)
            bloqueado = _resolver_bloqueo(estado_ficha, col(row, 'estado recomendable'), bloqueado_previo=bloqueado_previo)
            estado = _resolver_estado(estado_ficha, estado_actual=estado_actual, bloqueado=bloqueado)

            if bloqueado:
                no_recomendables.append(
                    {
                        'rut': rut,
                        'nombre': nombre_completo,
                        'venia_vigente': 'vigente' in _normalizar_header(estado_ficha),
                    }
                )
                motivo_bloqueo = (
                    (colaborador_existente.motivo_bloqueo if colaborador_existente else '')
                    or 'Marcado NO RECOMENDABLE en la carga de fichas.'
                )
                fecha_bloqueo = (
                    colaborador_existente.fecha_bloqueo
                    if colaborador_existente and colaborador_existente.fecha_bloqueo
                    else fecha_carga
                )
            else:
                motivo_bloqueo = ''
                fecha_bloqueo = None

            fecha_termino = _parse_fecha(col(row, 'fecha termino contrato'))
            if estado == 'FINIQUITADO' and fecha_termino is None:
                fecha_termino = (
                    colaborador_existente.fecha_termino_contrato
                    if colaborador_existente and colaborador_existente.fecha_termino_contrato
                    else fecha_carga
                )

            try:
                area_guardar = gerencia_obj.nombre if gerencia_obj else (normalizar_gerencia_oficial(area_raw) or None)
                seccion_guardar = seccion_obj.nombre if seccion_obj else (normalizar_seccion_estandar(seccion_raw) or None)
                turno_guardar = turno_obj.nombre_turno if turno_obj else turno_raw
                cc_guardar = cc_obj.codigo if cc_obj else cc_raw

                defaults = {
                    'nombres': nombres,
                    'primer_apellido': paterno,
                    'segundo_apellido': materno,
                    'nombre_completo': nombre_completo,
                    'codigo_ficha': _limpiar_str_upper(col(row, 'codigo ficha')) or None,
                    'cargo': cargo_estandar.nombre if cargo_estandar else cargo_limpio,
                    'cargo_estandar': cargo_estandar,
                    'faena': faena_obj if faena_obj else (colaborador_existente.faena if colaborador_existente else None),
                    'centro_costo': cc_guardar,
                    'area': area_guardar,
                    'seccion': seccion_guardar,
                    'turno': turno_guardar,
                    'tipo_contrato': _limpiar_str_upper(col(row, 'tipo contrato')) or None,
                    'estado_civil': _limpiar_str_upper(col(row, 'estado civil')) or None,
                    'fecha_ingreso': _parse_fecha(col(row, 'fecha ingreso')),
                    'fecha_termino_contrato': fecha_termino,
                    'fecha_nacimiento': _parse_fecha(col(row, 'fecha nacimiento')),
                    'sexo': _limpiar_str_upper(col(row, 'sexo')) or None,
                    'nacionalidad': _limpiar_str_upper(col(row, 'nacionalidad')) or None,
                    'region': _limpiar_str_upper(col(row, 'region')) or None,
                    'ciudad': _limpiar_str_upper(col(row, 'ciudad')) or None,
                    'comuna': _limpiar_str_upper(col(row, 'comuna')) or None,
                    'sector': _limpiar_str_upper(col(row, 'sector')) or None,
                    'direccion': _limpiar_str_upper(col(row, 'direccion')) or None,
                    'escolaridad': _limpiar_str_upper(col(row, 'escolaridad')) or None,
                    'titulo_profesional': _limpiar_str_upper(col(row, 'titulo profesional')) or None,
                    'talla_ropa': _limpiar_str_upper(col(row, 'talla ropa')) or None,
                    'numero_calzado': _limpiar_str_upper(col(row, 'numero calzado')) or None,
                    'email': _limpiar_str_upper(col(row, 'email')) or None,
                    'correo_institucional': _limpiar_str_upper(col(row, 'correo institucional')) or None,
                    'telefono': _limpiar_str_upper(col(row, 'telefono')) or None,
                    'contacto_emergencia_nombre': _limpiar_str_upper(col(row, 'contacto emergencia nombre')) or None,
                    'contacto_emergencia_parentesco': _limpiar_str_upper(col(row, 'contacto emergencia parentesco')) or None,
                    'contacto_emergencia_telefono': _limpiar_str_upper(col(row, 'contacto emergencia telefono')) or None,
                    'afp': _limpiar_str_upper(col(row, 'afp')) or None,
                    'sistema_salud': _limpiar_str_upper(col(row, 'sistema salud')) or None,
                    'isapre': _limpiar_str_upper(col(row, 'isapre')) or None,
                    'es_pensionado': _parse_bool(col(row, 'es pensionado')),
                    'tipo_pension': _limpiar_str_upper(col(row, 'tipo pension')) or 'NO',
                    'tiene_discapacidad': _parse_bool(col(row, 'tiene discapacidad')),
                    'tipo_discapacidad': _limpiar_str_upper(col(row, 'tipo discapacidad')) or 'NO',
                    'seguro_cesantia': _parse_bool(col(row, 'seguro cesantia'), default=True),
                    'trabajo_pesado': _parse_bool(col(row, 'trabajo pesado'), default=False),
                    'banco': _limpiar_str_upper(col(row, 'banco')) or None,
                    'tipo_cuenta': _limpiar_str_upper(col(row, 'tipo cuenta')) or None,
                    'numero_cuenta': limpiar_numero_cuenta(_limpiar_str_upper(col(row, 'numero cuenta'))) or None,
                    'forma_pago': _limpiar_str_upper(col(row, 'forma pago')) or None,
                    'sindicato': _parse_bool(col(row, 'sindicato'), default=False),
                    'tiene_fuero': _parse_bool(col(row, 'tiene fuero'), default=False),
                    'motivo_fuero': _limpiar_str_upper(col(row, 'motivo fuero')) or None,
                    'inicio_fuero': _parse_fecha(col(row, 'inicio fuero')),
                    'termino_fuero': _parse_fecha(col(row, 'termino fuero')),
                    'fecha_renovacion_contrato': _parse_fecha(col(row, 'fecha renovacion contrato')),
                    'supervisor_rut': _limpiar_rut(col(row, 'rut supervisor')),
                    'supervisor_nombre': _limpiar_str_upper(col(row, 'nombre supervisor')) or None,
                    'numero_casillero': _limpiar_str_upper(col(row, 'numero casillero')) or None,
                    'numero_tarjeta': _limpiar_str_upper(col(row, 'numero tarjeta')) or None,
                    'bloqueado': bloqueado,
                    'motivo_bloqueo': motivo_bloqueo,
                    'fecha_bloqueo': fecha_bloqueo,
                    'estado': estado,
                }

                # Limpiar None en campos booleanos o de valor default
                defaults = {k: v for k, v in defaults.items() if v is not None or k in ('fecha_termino_contrato', 'fecha_bloqueo', 'cargo_estandar')}

                with transaction.atomic():
                    if colaborador_existente:
                        estado_anterior = colaborador_existente.estado
                        for field, value in defaults.items():
                            setattr(colaborador_existente, field, value)
                        colaborador_existente._skip_sync = True
                        colaborador_existente.save()
                        created = False
                        colaborador = colaborador_existente
                        _registrar_cambio_estado(
                            colaborador,
                            estado_anterior,
                            estado,
                            'Actualizado desde Reporte de Fichas.',
                        )
                    else:
                        colaborador = Colaborador(rut=rut, **defaults)
                        colaborador._skip_sync = True
                        colaborador.save()
                        created = True

                    # Enriquecer automáticamente datos faltantes desde la base de reclutamiento (candidatos)
                    enriquecer_colaborador_desde_candidato(colaborador, guardar=True)

                    if bloqueado:
                        persona_b = PersonaBloqueada.objects.filter(rut__in=_rut_variantes(rut)).first()
                        if persona_b:
                            persona_b.activo = True
                            persona_b.nombre_completo = nombre_completo
                            persona_b.motivo = motivo_bloqueo
                            if not persona_b.fecha_bloqueo:
                                persona_b.fecha_bloqueo = fecha_bloqueo or fecha_carga
                            persona_b.save(update_fields=['activo', 'nombre_completo', 'motivo', 'fecha_bloqueo'])
                        else:
                            PersonaBloqueada.objects.create(
                                rut=rut,
                                nombre_completo=nombre_completo,
                                motivo=motivo_bloqueo,
                                fecha_bloqueo=fecha_bloqueo or fecha_carga,
                                activo=True,
                            )

                if created:
                    for variante in _rut_variantes(colaborador.rut):
                        cache_ruts.setdefault(variante, []).append(colaborador)

                ruts_presentes.add(colaborador.rut)
                if created:
                    creados += 1
                else:
                    actualizados += 1
            except Exception as exc:
                errores.append(f"Fila {row_num}: {rut} -> {exc}")

        ausentes_ruts = []
        if ruts_presentes:
            ausentes = (
                Colaborador.objects
                .filter(estado='VIGENTE', rol_privado=False)
                .exclude(rut__in=ruts_presentes)
            )
            ausentes_ruts = list(ausentes.values_list('rut', flat=True))
            for colaborador in ausentes:
                estado_anterior = colaborador.estado
                colaborador.estado = 'FINIQUITADO'
                if colaborador.fecha_termino_contrato is None:
                    colaborador.fecha_termino_contrato = fecha_carga
                colaborador._skip_sync = True
                colaborador.save()
                _registrar_cambio_estado(
                    colaborador,
                    estado_anterior,
                    colaborador.estado,
                    'No presente en la ultima carga de fichas.',
                )
                auto_finiquitados += 1

    wb.close()

    if omitidos > 0:
        errores.append(f"Se omitieron/rechazaron {omitidos} filas que no cumplian con las configuraciones admitidas o RUT valido.")
    if auto_finiquitados > 0:
        errores.append(f"Se auto-finiquitaron {auto_finiquitados} trabajadores de cargas anteriores que no venian en este archivo.")
    if pendientes_cargo > 0:
        errores.append(f"Se encontraron {pendientes_cargo} cargos nuevos o no reconocidos. Revisa 'Cargos Pendientes'.")

    # Sincronización en segundo plano:
    # 1. Los presentes en el Excel se crean o mantienen activos con username = RUT.
    # 2. Los ausentes (no presentes en el Excel) se desactivan.
    # 3. Cuentas de administradores/superusuarios son inmunes y jamás se tocan.
    if ruts_presentes:
        import threading
        from .access_accounts import sync_access_users_for_colaboradores
        from django.db import connection

        def background_sync(ruts, ruts_desactivar):
            try:
                from apps.administracion_finanzas.rrhh.models import Colaborador
                colaboradores_activos = Colaborador.objects.filter(rut__in=ruts)
                sync_access_users_for_colaboradores(colaboradores_activos)

                if ruts_desactivar:
                    colaboradores_inactivos = Colaborador.objects.filter(rut__in=ruts_desactivar)
                    sync_access_users_for_colaboradores(colaboradores_inactivos)
            except Exception as exc:
                logger.warning("Error en sincronizacion de usuarios en segundo plano: %s", exc)
            finally:
                connection.close()

        t = threading.Thread(target=background_sync, args=(list(ruts_presentes), ausentes_ruts))
        t.daemon = True
        t.start()

    return {
        'creados': creados,
        'actualizados': actualizados,
        'omitidos': omitidos,
        'omitidos_rol_privado': omitidos_rol_privado,
        'auto_finiquitados': auto_finiquitados,
        'pendientes_cargo': pendientes_cargo,
        'no_recomendables': no_recomendables,
        'rechazados_incompatibles': rechazados_incompatibles,
        'errores': errores,
    }


def procesar_rotacion_mensual(tabla_texto):
    registros, errores = _extraer_rotacion_desde_tabla(tabla_texto)

    if not registros:
        raise ValueError('No se encontraron registros validos de rotacion mensual.')

    consolidados = {}
    for registro in registros:
        consolidados[(registro['anio'], registro['mes'])] = registro

    creados = 0
    actualizados = 0

    with transaction.atomic():
        for key in sorted(consolidados.keys()):
            registro = consolidados[key]
            _, created = RotacionMensual.objects.update_or_create(
                anio=registro['anio'],
                mes=registro['mes'],
                defaults={'porcentaje': registro['porcentaje']},
            )
            if created:
                creados += 1
            else:
                actualizados += 1

    return {
        'creados': creados,
        'actualizados': actualizados,
        'procesados': len(consolidados),
        'errores': errores,
        'anios_actualizados': sorted({registro['anio'] for registro in consolidados.values()}, reverse=True),
    }



def aplicar_modificacion_masiva_colaboradores(
    ruts,
    datos_modificacion,
    usuario=None,
    fecha_aplicacion=None,
    motivo='',
    genera_anexo=True,
):
    """
    Aplica modificaciones de condiciones laborales y contractuales a uno o mas colaboradores
    de forma masiva o individual, registrando la trazabilidad en ModificacionLaboral para
    respaldo legal y generacion de Anexos de Contrato sin requerir finiquito y recontratacion.
    """
    if not ruts:
        return {
            'success': False,
            'procesados': 0,
            'cambios_totales': 0,
            'lote_id': None,
            'mensaje': 'No se indicaron colaboradores para modificar.',
        }

    # Resolver cada RUT pedido a su ficha (tolera formatos con o sin puntos),
    # para poder informar uno por uno los que no existen.
    detalle = []
    colaboradores = []
    vistos = set()
    for rut_pedido in ruts:
        colab_encontrado = (
            Colaborador.objects.filter(rut__in=rut_variantes(rut_pedido) or [rut_pedido])
            .select_related('faena', 'cargo_estandar', 'temporada')
            .order_by('created_at')
            .first()
        )
        if colab_encontrado is None:
            detalle.append({
                'rut': rut_pedido, 'nombres': '', 'apellido_paterno': '', 'apellido_materno': '',
                'nombre_completo': '', 'antes': '', 'despues': '', 'resultado': 'NO ENCONTRADO',
                'detalle': 'No existe una ficha con este RUT.',
            })
        elif colab_encontrado.pk not in vistos:
            vistos.add(colab_encontrado.pk)
            colaboradores.append(colab_encontrado)

    if not colaboradores:
        return {
            'success': False,
            'procesados': 0,
            'cambios_totales': 0,
            'lote_id': None,
            'mensaje': 'No se encontraron colaboradores coincidentes con los RUTs proporcionados.',
            'detalle': detalle,
            'resumen': {'ok': 0, 'sin_cambios': 0, 'no_encontrados': len(detalle), 'errores': 0, 'total': len(detalle)},
        }

    lote_id = uuid.uuid4()
    hoy = date.today()

    # Resolver fecha de aplicacion
    if isinstance(fecha_aplicacion, str) and fecha_aplicacion.strip():
        try:
            fecha_app = datetime.strptime(fecha_aplicacion.strip(), '%Y-%m-%d').date()
        except ValueError:
            fecha_app = hoy
    elif isinstance(fecha_aplicacion, date):
        fecha_app = fecha_aplicacion
    else:
        fecha_app = hoy

    motivo_limpio = (motivo or '').strip()

    # Pre-resolver entidades compartidas para optimizar consultas
    faena_obj = None
    cambiar_faena = False
    nueva_faena_nombre = (datos_modificacion.get('nueva_faena_nombre') or '').strip().upper()
    faena_id_val = datos_modificacion.get('faena_id')

    if nueva_faena_nombre:
        cambiar_faena = True
        from apps.administracion_finanzas.personas.models import Temporada
        temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
        faena_obj, _ = Faena.objects.get_or_create(
            nombre=nueva_faena_nombre,
            defaults={'activo': True, 'temporada': temp_def}
        )
    elif faena_id_val is not None and str(faena_id_val).strip() != '':
        cambiar_faena = True
        val_str = str(faena_id_val).strip()
        if val_str and val_str.isdigit():
            faena_obj = Faena.objects.filter(pk=int(val_str)).first()
        elif val_str.upper() in ('NINGUNA', 'NULL', 'CLEAR'):
            faena_obj = None

    # Datos a cambiar
    cambiar_turno = 'turno' in datos_modificacion
    nuevo_turno = str(datos_modificacion.get('turno') or '').strip() if cambiar_turno else None

    cambiar_area = 'area' in datos_modificacion
    nueva_area = normalizar_gerencia_oficial(datos_modificacion.get('area')) if cambiar_area else None

    cambiar_seccion = 'seccion' in datos_modificacion
    nueva_seccion = normalizar_seccion_estandar(datos_modificacion.get('seccion')) if cambiar_seccion else None

    cambiar_centro_costo = 'centro_costo' in datos_modificacion
    nuevo_cc = str(datos_modificacion.get('centro_costo') or '').strip() if cambiar_centro_costo else None

    cambiar_cargo = 'cargo' in datos_modificacion
    nuevo_cargo = str(datos_modificacion.get('cargo') or '').strip() if cambiar_cargo else None

    cambiar_supervisor = 'supervisor_nombre' in datos_modificacion or 'supervisor_rut' in datos_modificacion
    nuevo_sup_nombre = str(datos_modificacion.get('supervisor_nombre') or '').strip() if cambiar_supervisor else None
    nuevo_sup_rut = str(datos_modificacion.get('supervisor_rut') or '').strip() if cambiar_supervisor else None
    if nuevo_sup_rut:
        nuevo_sup_rut = formatear_rut(nuevo_sup_rut) or nuevo_sup_rut

    cambiar_tipo_contrato = 'tipo_contrato' in datos_modificacion
    nuevo_tc = str(datos_modificacion.get('tipo_contrato') or '').strip().upper() if cambiar_tipo_contrato else None

    cambiar_fecha_termino = 'fecha_termino_contrato' in datos_modificacion
    nueva_fecha_termino = None
    if cambiar_fecha_termino:
        raw_ft = datos_modificacion.get('fecha_termino_contrato')
        if raw_ft:
            nueva_fecha_termino = datetime.strptime(str(raw_ft).strip(), '%Y-%m-%d').date() if isinstance(raw_ft, str) else raw_ft

    cambiar_fecha_renovacion = 'fecha_renovacion_contrato' in datos_modificacion
    nueva_fecha_renovacion = None
    if cambiar_fecha_renovacion:
        raw_fr = datos_modificacion.get('fecha_renovacion_contrato')
        if raw_fr:
            nueva_fecha_renovacion = datetime.strptime(str(raw_fr).strip(), '%Y-%m-%d').date() if isinstance(raw_fr, str) else raw_fr

    cambiar_temporada = 'temporada_id' in datos_modificacion
    nueva_temporada = None
    if cambiar_temporada:
        raw_temp = str(datos_modificacion.get('temporada_id') or '').strip()
        if raw_temp and raw_temp.isdigit():
            from apps.administracion_finanzas.personas.models import Temporada
            nueva_temporada = Temporada.objects.filter(pk=int(raw_temp)).first()

    procesados = 0
    cambios_totales = 0
    from .access_accounts import sync_access_user_for_colaborador

    for colab in colaboradores:
        cambios_colab = []
        fields_to_update = ['updated_at']

        # 1. Faena
        if cambiar_faena:
            anterior_faena_id = colab.faena_id
            nuevo_faena_id = faena_obj.id if faena_obj else None
            if anterior_faena_id != nuevo_faena_id:
                de_str = str(colab.faena) if colab.faena else 'Sin Faena'
                a_str = str(faena_obj) if faena_obj else 'Sin Faena'
                colab.faena = faena_obj
                fields_to_update.append('faena')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.FAENA,
                        campo_modificado='faena',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 2. Turno
        if cambiar_turno and nuevo_turno is not None:
            if (colab.turno or '') != nuevo_turno:
                de_str = colab.turno or 'Sin Turno'
                a_str = nuevo_turno or 'Sin Turno'
                colab.turno = nuevo_turno
                fields_to_update.append('turno')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.TURNO,
                        campo_modificado='turno',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 3. Area y Seccion
        if (cambiar_area and nueva_area is not None) or (cambiar_seccion and nueva_seccion is not None):
            area_cambio = cambiar_area and (colab.area or '') != nueva_area
            sec_cambio = cambiar_seccion and (colab.seccion or '') != nueva_seccion
            if area_cambio or sec_cambio:
                de_str = f"Área: {colab.area or '-'} | Sección: {colab.seccion or '-'}"
                if area_cambio:
                    colab.area = nueva_area
                    fields_to_update.append('area')
                if sec_cambio:
                    colab.seccion = nueva_seccion
                    fields_to_update.append('seccion')
                a_str = f"Área: {colab.area or '-'} | Sección: {colab.seccion or '-'}"
                # Reasignar perfil si esta en automatico
                if colab.modo_asignacion_perfil == Colaborador.ModoAsignacionPerfil.AUTO:
                    nuevo_perfil = resolver_perfil_cargo_activo(colab.cargo, colab.area, colab.seccion)
                    if colab.perfil_cargo_id != getattr(nuevo_perfil, 'id', None):
                        colab.perfil_cargo = nuevo_perfil
                        fields_to_update.append('perfil_cargo')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.AREA_SECCION,
                        campo_modificado='area_seccion',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 4. Centro de Costo
        if cambiar_centro_costo and nuevo_cc is not None:
            if (colab.centro_costo or '') != nuevo_cc:
                de_str = colab.centro_costo or 'Sin CC'
                a_str = nuevo_cc or 'Sin CC'
                colab.centro_costo = nuevo_cc
                fields_to_update.append('centro_costo')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.CENTRO_COSTO,
                        campo_modificado='centro_costo',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 5. Cargo
        if cambiar_cargo and nuevo_cargo is not None:
            if (colab.cargo or '') != nuevo_cargo:
                de_str = colab.cargo or 'Sin Cargo'
                a_str = nuevo_cargo or 'Sin Cargo'
                colab.cargo = nuevo_cargo
                fields_to_update.append('cargo')
                cargo_std = resolver_cargo_estandar(nuevo_cargo)
                if cargo_std:
                    colab.cargo_estandar = cargo_std
                    fields_to_update.append('cargo_estandar')
                if colab.modo_asignacion_perfil == Colaborador.ModoAsignacionPerfil.AUTO:
                    nuevo_perfil = resolver_perfil_cargo_activo(colab.cargo, colab.area, colab.seccion)
                    if colab.perfil_cargo_id != getattr(nuevo_perfil, 'id', None):
                        colab.perfil_cargo = nuevo_perfil
                        fields_to_update.append('perfil_cargo')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.CARGO,
                        campo_modificado='cargo',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 6. Supervisor
        if cambiar_supervisor:
            sup_nombre_cambio = (colab.supervisor_nombre or '') != (nuevo_sup_nombre or '')
            sup_rut_cambio = (colab.supervisor_rut or '') != (nuevo_sup_rut or '')
            if sup_nombre_cambio or sup_rut_cambio:
                de_str = f"{colab.supervisor_nombre or 'Sin Supervisor'} ({colab.supervisor_rut or '-'})"
                colab.supervisor_nombre = nuevo_sup_nombre
                colab.supervisor_rut = nuevo_sup_rut
                fields_to_update.extend(['supervisor_nombre', 'supervisor_rut'])
                a_str = f"{nuevo_sup_nombre or 'Sin Supervisor'} ({nuevo_sup_rut or '-'})"
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.SUPERVISOR,
                        campo_modificado='supervisor',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 7. Tipo de Contrato
        if cambiar_tipo_contrato and nuevo_tc is not None:
            if (colab.tipo_contrato or '').upper() != nuevo_tc:
                de_str = colab.tipo_contrato or 'Sin tipo'
                a_str = nuevo_tc or 'Sin tipo'
                colab.tipo_contrato = nuevo_tc
                fields_to_update.append('tipo_contrato')
                cambios_colab.append(
                    ModificacionLaboral(
                        colaborador=colab,
                        lote_id=lote_id,
                        concepto=ModificacionLaboral.Concepto.TIPO_CONTRATO,
                        campo_modificado='tipo_contrato',
                        valor_anterior=de_str,
                        valor_nuevo=a_str,
                        fecha_aplicacion=fecha_app,
                        motivo=motivo_limpio,
                        genera_anexo=genera_anexo,
                        modificado_por=usuario,
                    )
                )

        # 8. Fechas de Contrato
        if cambiar_fecha_termino and colab.fecha_termino_contrato != nueva_fecha_termino:
            de_str = colab.fecha_termino_contrato.strftime('%d/%m/%Y') if colab.fecha_termino_contrato else 'Indefinido / Sin fecha'
            a_str = nueva_fecha_termino.strftime('%d/%m/%Y') if nueva_fecha_termino else 'Indefinido / Sin fecha'
            colab.fecha_termino_contrato = nueva_fecha_termino
            fields_to_update.append('fecha_termino_contrato')
            cambios_colab.append(
                ModificacionLaboral(
                    colaborador=colab,
                    lote_id=lote_id,
                    concepto=ModificacionLaboral.Concepto.FECHA_TERMINO,
                    campo_modificado='fecha_termino_contrato',
                    valor_anterior=de_str,
                    valor_nuevo=a_str,
                    fecha_aplicacion=fecha_app,
                    motivo=motivo_limpio,
                    genera_anexo=genera_anexo,
                    modificado_por=usuario,
                )
            )

        if cambiar_fecha_renovacion and colab.fecha_renovacion_contrato != nueva_fecha_renovacion:
            de_str = colab.fecha_renovacion_contrato.strftime('%d/%m/%Y') if colab.fecha_renovacion_contrato else 'Sin renovación'
            a_str = nueva_fecha_renovacion.strftime('%d/%m/%Y') if nueva_fecha_renovacion else 'Sin renovación'
            colab.fecha_renovacion_contrato = nueva_fecha_renovacion
            fields_to_update.append('fecha_renovacion_contrato')
            cambios_colab.append(
                ModificacionLaboral(
                    colaborador=colab,
                    lote_id=lote_id,
                    concepto=ModificacionLaboral.Concepto.FECHA_RENOVACION,
                    campo_modificado='fecha_renovacion_contrato',
                    valor_anterior=de_str,
                    valor_nuevo=a_str,
                    fecha_aplicacion=fecha_app,
                    motivo=motivo_limpio,
                    genera_anexo=genera_anexo,
                    modificado_por=usuario,
                )
            )

        # 9. Temporada
        if cambiar_temporada and colab.temporada_id != getattr(nueva_temporada, 'id', None):
            de_str = str(colab.temporada) if colab.temporada else 'Sin Temporada'
            a_str = str(nueva_temporada) if nueva_temporada else 'Sin Temporada'
            colab.temporada = nueva_temporada
            fields_to_update.append('temporada')
            cambios_colab.append(
                ModificacionLaboral(
                    colaborador=colab,
                    lote_id=lote_id,
                    concepto=ModificacionLaboral.Concepto.TEMPORADA,
                    campo_modificado='temporada',
                    valor_anterior=de_str,
                    valor_nuevo=a_str,
                    fecha_aplicacion=fecha_app,
                    motivo=motivo_limpio,
                    genera_anexo=genera_anexo,
                    modificado_por=usuario,
                )
            )

        fila = {
            'rut': colab.rut,
            'nombres': colab.nombres or '',
            'apellido_paterno': colab.primer_apellido or '',
            'apellido_materno': colab.segundo_apellido or '',
            'nombre_completo': colab.nombre_completo or '',
            'antes': ' | '.join(f'{m.get_concepto_display()}: {m.valor_anterior}' for m in cambios_colab),
            'despues': ' | '.join(f'{m.get_concepto_display()}: {m.valor_nuevo}' for m in cambios_colab),
            'resultado': 'SIN CAMBIOS',
            'detalle': '',
        }

        # Guardar si hubo cambios en esta ficha
        if not cambios_colab:
            fila['detalle'] = 'Ya tenía los valores indicados.'
            detalle.append(fila)
            continue
        try:
            campos_guardar = list(set(fields_to_update))
            with transaction.atomic():
                colab.save(update_fields=campos_guardar)
                ModificacionLaboral.objects.bulk_create(cambios_colab)
            sync_access_user_for_colaborador(colab)
            # Verificacion: se relee la ficha y se compara campo por campo.
            guardado = Colaborador.objects.get(pk=colab.pk)
            no_aplicados = []
            for campo in campos_guardar:
                if campo == 'updated_at':
                    continue
                atributo = Colaborador._meta.get_field(campo).attname
                if getattr(guardado, atributo) != getattr(colab, atributo):
                    no_aplicados.append(campo)
            if no_aplicados:
                fila['resultado'] = 'ERROR'
                fila['detalle'] = 'No quedaron guardados: ' + ', '.join(no_aplicados)
            else:
                fila['resultado'] = 'OK'
                procesados += 1
                cambios_totales += len(cambios_colab)
        except Exception as exc:
            logger.warning('Modificacion masiva fallo para RUT %s: %s', colab.rut, exc)
            fila['resultado'] = 'ERROR'
            fila['detalle'] = str(exc)
        detalle.append(fila)

    anexo_txt = "con registro de Anexo de Contrato" if genera_anexo else "sin anexo contractual"
    msg = (
        f"Se modificaron exitosamente {procesados} colaborador(es) ({cambios_totales} conceptos actualizados) "
        f"{anexo_txt} con vigencia desde {fecha_app.strftime('%d/%m/%Y')}."
    )

    resumen = {'ok': 0, 'sin_cambios': 0, 'no_encontrados': 0, 'errores': 0}
    claves = {'OK': 'ok', 'SIN CAMBIOS': 'sin_cambios', 'NO ENCONTRADO': 'no_encontrados', 'ERROR': 'errores'}
    for fila_det in detalle:
        resumen[claves[fila_det['resultado']]] += 1
    resumen['total'] = len(detalle)

    return {
        'success': True,
        'procesados': procesados,
        'cambios_totales': cambios_totales,
        'lote_id': str(lote_id),
        'mensaje': msg,
        'resumen': resumen,
        'detalle': detalle,
    }


def contar_finiquitos_mes(anio, mes, temporada_id=None):
    """
    Cuenta los finiquitos (eventos) con fecha de termino en un mes, no las
    personas finiquitadas.

    Una persona finiquitada y recontratada dentro del mismo periodo hoy esta
    vigente, por lo que no aparece entre las fichas finiquitadas; aun asi su
    finiquito ocurrio y GREX lo cuenta. Por eso se suman:

    - personas: fichas que hoy estan FINIQUITADAS con termino en el mes.
    - recontratados: finiquitos del mes que despues se cerraron con una
      recontratacion (guardados en HistorialEstado.fecha_termino_previa).

    `temporada_id` aplica el mismo filtro de temporada que el resto de los KPI
    (los indefinidos no dependen de la temporada).
    """
    from django.db.models import Q

    personas = Colaborador.objects.filter(
        estado=Colaborador.Estado.FINIQUITADO,
        fecha_termino_contrato__year=anio,
        fecha_termino_contrato__month=mes,
    )
    recontratados = HistorialEstado.objects.filter(
        estado_anterior=Colaborador.Estado.FINIQUITADO,
        estado_nuevo=Colaborador.Estado.VIGENTE,
        fecha_termino_previa__year=anio,
        fecha_termino_previa__month=mes,
    )
    if temporada_id:
        personas = personas.filter(Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=temporada_id))
        recontratados = recontratados.filter(
            Q(colaborador__tipo_contrato__icontains='INDEFINIDO') | Q(colaborador__temporada_id=temporada_id)
        )
    total_personas = personas.count()
    total_recontratados = recontratados.count()
    return {
        'personas': total_personas,
        'recontratados': total_recontratados,
        'total': total_personas + total_recontratados,
    }
