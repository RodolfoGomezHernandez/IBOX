"""
Lógica de negocio compartida por las vistas de Reclutamiento.

Centraliza tres cosas que antes estaban duplicadas (y divergían entre sí):
el filtrado de candidatos, la resolución de la configuración de citación y
la revisión de antecedentes de una persona.
"""

import logging
import re

from django.apps import apps
from django.db.models import Q, Count, Value
from django.db.models.functions import Coalesce, Replace, Upper
from django.utils import timezone

logger = logging.getLogger(__name__)

from apps.administracion_finanzas.rrhh.models import Colaborador, PersonaBloqueada
from apps.administracion_finanzas.rrhh.rut import es_rut_valido, limpiar_rut, rut_variantes

from .models import Candidato, ConfiguracionReclutamiento, Temporada, ParticipacionTemporada, SolicitudDotacion
from .validaciones import normalizar_texto_etl



# ==========================================
# Filtrado de candidatos y Temporada Activa
# ==========================================

def obtener_temporada_activa(request=None):
    """
    Retorna la Temporada activa según la sesión del usuario o la temporada por defecto.
    Si el modo de la sesión es 'todas', retorna None.
    """
    if request:
        session_val = request.session.get('temporada_activa_id')
        if session_val == 'todas':
            return None
        if session_val:
            try:
                temp = Temporada.objects.filter(id=int(session_val)).first()
                if temp:
                    return temp
            except (ValueError, TypeError):
                pass

    # Fallback por defecto: vigente por defecto -> en curso -> más reciente
    return (
        Temporada.objects.filter(es_vigente_defecto=True).first()
        or Temporada.objects.filter(estado='EN_CURSO').order_by('-fecha_inicio').first()
        or Temporada.objects.order_by('-fecha_inicio').first()
    )


# =========================================================================
# Sincronización y Recuperación de Datos de Colaborador hacia Candidato
# =========================================================================

def normalizar_banco_para_candidato(banco_raw):
    """
    Normaliza el nombre de la entidad bancaria según Candidato.BANCO_OPCIONES.
    Retorna '' si el banco no corresponde a ninguna opción del catálogo.
    """
    if not banco_raw:
        return ''
    b_up = str(banco_raw).strip().upper()
    if 'ESTADO' in b_up:
        return 'BANCO_ESTADO'
    if 'CHILE' in b_up or 'EDWARDS' in b_up:
        return 'BANCO_CHILE'
    if 'BCI' in b_up or 'MACH' in b_up:
        return 'BCI'
    if 'SANTANDER' in b_up:
        return 'SANTANDER'
    if 'SCOTIABANK' in b_up:
        return 'SCOTIABANK'
    if 'ITAU' in b_up or 'ITAÚ' in b_up:
        return 'ITAU'
    if 'FALABELLA' in b_up:
        return 'FALABELLA'
    if 'RIPLEY' in b_up:
        return 'RIPLEY'
    if 'SECURITY' in b_up:
        return 'SECURITY'
    if 'BICE' in b_up:
        return 'BICE'
    if 'CONSORCIO' in b_up:
        return 'CONSORCIO'
    if 'TENPO' in b_up:
        return 'TENPO'
    if 'MERCADO' in b_up and 'PAGO' in b_up:
        return 'MERCADO_PAGO'
    if 'SERVIPAG' in b_up.replace(' ', ''):
        return 'SERVIPAG'
    # Sin opción "Otro banco": un banco no reconocido queda vacío para que se elija uno válido
    return ''


def normalizar_tipo_cuenta_para_candidato(tc_raw):
    """
    Normaliza el tipo de cuenta según Candidato.TIPO_CUENTA_OPCIONES.
    """
    if not tc_raw:
        return ''
    tc_up = str(tc_raw).strip().upper()
    if 'RUT' in tc_up:
        return 'RUT'
    if 'VISTA' in tc_up:
        return 'VISTA'
    if 'CORRIENTE' in tc_up:
        return 'CORRIENTE'
    if 'AHORRO' in tc_up:
        return 'AHORRO'
    return 'VISTA'


def normalizar_afp_para_candidato(afp_raw):
    """
    Normaliza la AFP según Candidato.AFP_OPCIONES.
    """
    if not afp_raw:
        return ''
    afp_up = str(afp_raw).strip().upper()
    for opt in ['CUPRUM', 'HABITAT', 'MODELO', 'PLANVITAL', 'PROVIDA', 'UNO', 'CAPITAL']:
        if opt in afp_up:
            return opt
    if 'PLAN VITAL' in afp_up:
        return 'PLANVITAL'
    return ''


def normalizar_escolaridad_para_candidato(esc_raw):
    """
    Normaliza la escolaridad según Candidato.ESCOLARIDAD_OPCIONES.
    """
    if not esc_raw:
        return ''
    esc_up = str(esc_raw).strip().upper()
    if 'BASICA_INCOMPLETA' in esc_up or 'BASICA INCOMPLETA' in esc_up:
        return 'BASICA_INCOMPLETA'
    if 'BASICA_COMPLETA' in esc_up or 'BASICA COMPLETA' in esc_up:
        return 'BASICA_COMPLETA'
    if 'MEDIA_INCOMPLETA' in esc_up or 'MEDIA INCOMPLETA' in esc_up:
        return 'MEDIA_INCOMPLETA'
    if 'MEDIA_COMPLETA' in esc_up or 'MEDIA COMPLETA' in esc_up:
        return 'MEDIA_COMPLETA'
    if 'TECNICO' in esc_up:
        return 'TECNICO_SUPERIOR'
    if 'SUPERIOR' in esc_up or 'PROFESIONAL' in esc_up:
        return 'PROFESIONAL_LICENCIADO'
    if 'MAGISTER' in esc_up:
        return 'MAGISTER'
    if 'DOCTORADO' in esc_up:
        return 'DOCTORADO'
    return 'OTRO'


def normalizar_sexo_para_candidato(sexo_raw):
    """
    Normaliza el sexo según Candidato.SEXO_OPCIONES ('MASCULINO', 'FEMENINO', 'OTRO').
    """
    if not sexo_raw:
        return ''
    s_up = str(sexo_raw).strip().upper()
    if s_up in ('M', 'MASCULINO', 'HOMBRE', 'VARON'):
        return 'MASCULINO'
    if s_up in ('F', 'FEMENINO', 'MUJER'):
        return 'FEMENINO'
    if s_up in ('OTRO', 'O'):
        return 'OTRO'
    return 'OTRO' if s_up else ''


def normalizar_estado_civil_para_candidato(ec_raw):
    """
    Normaliza el estado civil según Candidato.ESTADO_CIVIL_OPCIONES.
    """
    if not ec_raw:
        return ''
    ec_up = str(ec_raw).strip().upper()
    if 'SOLTER' in ec_up:
        return 'SOLTERO'
    if 'CASAD' in ec_up:
        return 'CASADO'
    if 'VIUD' in ec_up:
        return 'VIUDO'
    if 'DIVORCI' in ec_up or 'SEPARAD' in ec_up:
        return 'DIVORCIADO'
    if 'CONVIVIENTE' in ec_up or 'UNION_CIVIL' in ec_up or 'UNION CIVIL' in ec_up:
        return 'CONVIVIENTE_CIVIL'
    return ''


def normalizar_datos_colaborador_dict(colaborador, rut_limpio=''):
    """
    Retorna un diccionario completo y normalizado con todos los datos que
    tenemos del colaborador en Dotación, listo para ser consumido tanto por
    la sincronización interna como por endpoints JSON del frontend.
    """
    if not colaborador:
        return {}

    banco_norm = normalizar_banco_para_candidato(colaborador.banco)
    tipo_cuenta_norm = normalizar_tipo_cuenta_para_candidato(colaborador.tipo_cuenta)
    from apps.administracion_finanzas.rrhh.cuenta_bancaria import limpiar_numero_cuenta
    numero_cuenta_norm = limpiar_numero_cuenta(colaborador.numero_cuenta) or ''
    if tipo_cuenta_norm in ('RUT', 'VISTA_RUT'):
        from apps.administracion_finanzas.rrhh.rut import extraer_cuerpo_rut
        rut_ref = rut_limpio or getattr(colaborador, 'rut', '')
        if rut_ref:
            numero_cuenta_norm = extraer_cuerpo_rut(rut_ref)
        elif numero_cuenta_norm:
            numero_cuenta_norm = extraer_cuerpo_rut(numero_cuenta_norm)
        if not banco_norm:
            banco_norm = 'BANCO_ESTADO' 

    prevision_salud = ''
    if colaborador.sistema_salud:
        sis_up = str(colaborador.sistema_salud).upper()
        if 'ISAPRE' in sis_up:
            prevision_salud = 'ISAPRE'
        elif 'FONASA' in sis_up:
            prevision_salud = 'FONASA'

    calzado = colaborador.numero_calzado or ''
    if str(calzado).strip() in ('0', '0.0', 'None'):
        calzado = ''

    return {
        'nombres': colaborador.nombres or '',
        'primer_apellido': colaborador.primer_apellido or '',
        'segundo_apellido': colaborador.segundo_apellido or '',
        'fecha_nacimiento': colaborador.fecha_nacimiento.strftime('%Y-%m-%d') if colaborador.fecha_nacimiento else '',
        'sexo': normalizar_sexo_para_candidato(colaborador.sexo),
        'estado_civil': normalizar_estado_civil_para_candidato(colaborador.estado_civil),
        'nacionalidad': colaborador.nacionalidad or '',
        'telefono': colaborador.telefono or '',
        'email': colaborador.email or colaborador.correo_institucional or '',
        'direccion': colaborador.direccion or '',
        'ciudad': colaborador.ciudad or '',
        'comuna': colaborador.comuna or '',
        'sector': colaborador.sector or '',
        'escolaridad': normalizar_escolaridad_para_candidato(colaborador.escolaridad),
        'titulo_profesional': colaborador.titulo_profesional or '',
        'talla_ropa': colaborador.talla_ropa or '',
        'numero_calzado': calzado,
        'contacto_emergencia_nombre': colaborador.contacto_emergencia_nombre or '',
        'contacto_emergencia_parentesco': colaborador.contacto_emergencia_parentesco or '',
        'contacto_emergencia_telefono': colaborador.contacto_emergencia_telefono or '',
        'afp': normalizar_afp_para_candidato(colaborador.afp),
        'prevision_salud': prevision_salud,
        'isapre': colaborador.isapre or '',
        'es_pensionado': bool(colaborador.es_pensionado),
        'tipo_pension': colaborador.tipo_pension or 'NO',
        'tiene_discapacidad': bool(colaborador.tiene_discapacidad),
        'tipo_discapacidad': colaborador.tipo_discapacidad or 'NO',
        'banco': banco_norm,
        'tipo_cuenta': tipo_cuenta_norm,
        'numero_cuenta': numero_cuenta_norm,
    }


def sincronizar_datos_colaborador_en_candidato(candidato, colaborador=None, guardar=True):
    """
    Busca los antecedentes que ya tenemos del colaborador en Dotación y los
    traslada a la ficha del candidato (ya sea que se encuentre como postulante
    en la Base General o como candidato asignado a una solicitud activa).
    
    Solo sobrescribe campos vacíos o por defecto en Candidato, garantizando que
    no se pierdan datos ya digitados explícitamente en Reclutamiento.
    """
    if not candidato or not candidato.rut:
        return False

    if not colaborador:
        colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()

    if not colaborador:
        return False

    rut_limpio = limpiar_rut(candidato.rut) or ''
    datos = normalizar_datos_colaborador_dict(colaborador, rut_limpio=rut_limpio)
    campos_a_actualizar = []

    # 1. Datos personales y contacto
    for campo in [
        'nombres', 'primer_apellido', 'segundo_apellido', 'telefono', 'email',
        'direccion', 'ciudad', 'comuna', 'sector', 'escolaridad',
        'titulo_profesional', 'talla_ropa', 'contacto_emergencia_nombre',
        'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
        'afp', 'prevision_salud', 'isapre', 'banco', 'tipo_cuenta', 'numero_cuenta'
    ]:
        val_actual = getattr(candidato, campo, None)
        val_nuevo = datos.get(campo)
        if (val_actual is None or str(val_actual).strip() == '') and val_nuevo:
            setattr(candidato, campo, val_nuevo)
            campos_a_actualizar.append(campo)

    # 2. Número de calzado (filtrar ceros)
    if not candidato.numero_calzado or str(candidato.numero_calzado).strip() in ('0', '0.0'):
        if datos.get('numero_calzado'):
            candidato.numero_calzado = datos['numero_calzado']
            campos_a_actualizar.append('numero_calzado')

    # 3. Fecha de nacimiento
    if not candidato.fecha_nacimiento and colaborador.fecha_nacimiento:
        candidato.fecha_nacimiento = colaborador.fecha_nacimiento
        campos_a_actualizar.append('fecha_nacimiento')

    # 4. Sexo y Estado Civil
    if not candidato.sexo and datos.get('sexo'):
        candidato.sexo = datos['sexo']
        campos_a_actualizar.append('sexo')
    if not candidato.estado_civil and datos.get('estado_civil'):
        candidato.estado_civil = datos['estado_civil']
        campos_a_actualizar.append('estado_civil')
    if not candidato.nacionalidad and colaborador.nacionalidad:
        candidato.nacionalidad = colaborador.nacionalidad
        campos_a_actualizar.append('nacionalidad')

    # 5. Pensiones y discapacidad
    if not candidato.es_pensionado and colaborador.es_pensionado:
        candidato.es_pensionado = True
        candidato.tipo_pension = datos.get('tipo_pension') or 'NO'
        campos_a_actualizar.extend(['es_pensionado', 'tipo_pension'])

    if not candidato.tiene_discapacidad and colaborador.tiene_discapacidad:
        candidato.tiene_discapacidad = True
        candidato.tipo_discapacidad = datos.get('tipo_discapacidad') or 'NO'
        campos_a_actualizar.extend(['tiene_discapacidad', 'tipo_discapacidad'])

    # 6. Fotografía de perfil si candidato no tiene foto_selfie
    if colaborador.foto and colaborador.foto.name and not (candidato.foto_selfie and candidato.foto_selfie.name):
        try:
            import os
            from django.core.files.base import ContentFile
            nombre_archivo = os.path.basename(colaborador.foto.name)
            with colaborador.foto.open('rb') as f:
                candidato.foto_selfie.save(nombre_archivo, ContentFile(f.read()), save=False)
                campos_a_actualizar.append('foto_selfie')
        except Exception:
            pass

    if campos_a_actualizar and guardar:
        try:
            candidato.save(update_fields=list(set(campos_a_actualizar)))
            return True
        except Exception:
            return False

    return bool(campos_a_actualizar)


def filtrar_por_rut(qs, texto):
    """
    Filtra por RUT sin depender de cómo lo escribió el usuario ni de cómo
    quedó guardado: '12345678-5', '12.345.678-5' y '123456785' son el mismo.
    Un RUT completo y válido se busca exacto por sus variantes; un fragmento
    se compara contra el RUT sin puntos ni guión.
    """
    rut_limpio = limpiar_rut(texto)
    if not rut_limpio:
        return qs.none()
    if es_rut_valido(rut_limpio):
        return qs.filter(rut__in=rut_variantes(rut_limpio))
    rut_sin_formato = Replace(Replace(Upper('rut'), Value('.'), Value('')), Value('-'), Value(''))
    return qs.annotate(rut_sin_formato=rut_sin_formato).filter(rut_sin_formato__contains=rut_limpio)


def filtrar_por_nombre(qs, texto):
    """
    Filtra por nombre tolerando tildes, mayúsculas y el orden de las palabras
    ('Pérez Juan' encuentra a 'JUAN PEREZ SOTO'). Cada palabra debe aparecer
    en el nombre completo o en alguno de sus componentes.
    """
    for palabra in normalizar_texto_etl(texto).split():
        qs = qs.filter(
            Q(nombre_completo__icontains=palabra) |
            Q(nombres__icontains=palabra) |
            Q(primer_apellido__icontains=palabra) |
            Q(segundo_apellido__icontains=palabra)
        )
    return qs


# Mismo criterio que `Candidato.es_ex_colaborador`. Dentro de una solicitud
# el filtro "Estado de Ficha" distingue ex colaboradores de postulantes nuevos
# con él; en la Base General se mantiene el criterio de sus pestañas y conteos.
Q_EX_COLABORADOR = (
    Q(estado_ficha__iexact='FINIQUITADO') | Q(origen_postulacion='FINIQUITADO') | Q(cantidad_temporadas__gt=0)
)


class AmbitoNoEspecificado(Exception):
    """
    Se pidió una operación masiva sin acotar a qué candidatos aplica.

    Existe para que una descarga o exportación nunca caiga por defecto en
    "toda la base": estas vistas exponen cédulas y selfies.
    """


def filtrar_candidatos(datos, usuario, base_qs=None, exigir_ambito=False, request=None):
    """
    Aplica los filtros del mantenedor sobre el queryset de candidatos.

    `datos` es un QueryDict (request.GET o request.POST). Con
    exigir_ambito=True la operación falla si no se acotó por selección
    explícita, por solicitud o por base general.
    """
    qs = base_qs if base_qs is not None else Candidato.objects.exclude(estado='DESCARTADO')

    ids_raw = datos.get('ids', '')
    q = datos.get('q', '').strip()
    solicitud_id = datos.get('solicitud', '')
    base_general = datos.get('base_general', '')
    if not base_general and datos.get('tipo') == 'base_general':
        base_general = '1'
    origen = datos.get('origen', '')
    seguimiento = datos.get('seguimiento', '')
    asignado = datos.get('asignado', '')
    estado_filtro = datos.get('estado', '').strip().upper()

    ids = [int(i) for i in str(ids_raw).split(',') if i.strip().isdigit()] if ids_raw else []

    if exigir_ambito and not ids and not solicitud_id and base_general != '1':
        raise AmbitoNoEspecificado(
            'Debes seleccionar candidatos o situarte en una solicitud o en la Base General.'
        )

    if ids:
        qs = qs.filter(id__in=ids)

    q_rut = datos.get('q_rut', '').strip()
    q_nombre = datos.get('q_nombre', '').strip()
    if q_rut:
        qs = filtrar_por_rut(qs, q_rut)
    if q_nombre:
        qs = filtrar_por_nombre(qs, q_nombre)
    if q and not q_rut and not q_nombre:
        qs = qs.filter(Q(pk__in=filtrar_por_nombre(qs, q).values('pk')) | Q(pk__in=filtrar_por_rut(qs, q).values('pk')))

    # La Base General y una solicitud concreta son ámbitos excluyentes,
    # salvo cuando se busca puntualmente por RUT (q_rut), en cuyo caso se
    # debe localizar a la persona para saber si está como postulante o como candidato.
    if not q_rut:
        if base_general == '1':
            qs = qs.filter(solicitud_asociada__isnull=True)
            # La Base General representa el banco de postulantes disponibles para selección:
            # por defecto se excluye a quienes ya están contratados y activos en Dotación.
            if estado_filtro not in ('CONTRATADO', 'VIGENTE'):
                qs = qs.exclude(estado='CONTRATADO')
        elif solicitud_id:
            qs = qs.filter(solicitud_asociada_id=solicitud_id)


    if origen:
        origen_str = str(origen).strip()
        if origen_str.startswith('CANAL_'):
            canal_id = origen_str.replace('CANAL_', '')
            if canal_id.isdigit():
                from .models import OrigenInscripcionCatalogo
                canal_obj = OrigenInscripcionCatalogo.objects.filter(id=int(canal_id)).first()
                if canal_obj and 'SOLICITUD DE INGRESO' in canal_obj.nombre.upper():
                    qs = qs.filter(Q(canal_origen_id=int(canal_id)) | Q(origen_postulacion='MASIVA'))
                else:
                    qs = qs.filter(canal_origen_id=int(canal_id))
        elif origen_str.isdigit():
            from .models import OrigenInscripcionCatalogo
            canal_obj = OrigenInscripcionCatalogo.objects.filter(id=int(origen_str)).first()
            if canal_obj and 'SOLICITUD DE INGRESO' in canal_obj.nombre.upper():
                qs = qs.filter(Q(canal_origen_id=int(origen_str)) | Q(origen_postulacion='MASIVA'))
            else:
                qs = qs.filter(canal_origen_id=int(origen_str))
        else:
            from .models import OrigenInscripcionCatalogo
            punto = OrigenInscripcionCatalogo.objects.filter(nombre__iexact=origen_str).first()
            if punto:
                if 'SOLICITUD DE INGRESO' in punto.nombre.upper():
                    qs = qs.filter(Q(canal_origen=punto) | Q(origen_postulacion='MASIVA'))
                else:
                    qs = qs.filter(canal_origen=punto)
            elif origen_str == 'WEB':
                qs = qs.filter(Q(origen_postulacion='WEB') | (Q(canal_origen__isnull=True) & Q(origen_postulacion__in=['WEB', 'MANUAL'])))
            elif origen_str == 'FINIQUITADO':
                qs = qs.filter(origen_postulacion='FINIQUITADO')
            elif origen_str == 'MASIVA':
                punto_ingreso = OrigenInscripcionCatalogo.objects.filter(nombre__iexact='SOLICITUD DE INGRESO').first()
                if punto_ingreso:
                    qs = qs.filter(Q(canal_origen=punto_ingreso) | Q(origen_postulacion='MASIVA'))
                else:
                    qs = qs.filter(origen_postulacion='MASIVA')
            else:
                qs = qs.filter(origen_postulacion=origen_str)

    temporada_id = datos.get('temporada', '').strip()
    # Dentro de una solicitud la temporada ya está dada por la solicitud
    # misma: acotar por la temporada activa (o una elegida en la Base General)
    # vaciaba la nómina de una solicitud de otra campaña.
    if solicitud_id and not q_rut:
        temporada_id = ''
    # Buscar por RUT es ubicar a una persona puntual: no debe esconderla la
    # temporada activa implícita. Solo se acota si el usuario eligió una.
    elif not temporada_id and request and not q_rut:
        temp_activa = obtener_temporada_activa(request)
        if temp_activa:
            temporada_id = str(temp_activa.id)

    if temporada_id and temporada_id != 'todas' and str(temporada_id).isdigit():
        if base_general == '1':
            qs = qs.filter(participaciones_temporada__temporada_id=int(temporada_id))
        elif solicitud_id:
            qs = qs.filter(solicitud_asociada__temporada_id=int(temporada_id))
        else:
            qs = qs.filter(
                Q(participaciones_temporada__temporada_id=int(temporada_id)) |
                Q(solicitud_asociada__temporada_id=int(temporada_id))
            ).distinct()

    temporada_previa = datos.get('temporada_previa', '').strip()
    if temporada_previa:
        qs = qs.filter(
            participaciones_temporada__temporada_id=temporada_previa,
            participaciones_temporada__estado_proceso__in=['CONTRATADO', 'FINIQUITADO']
        ).distinct()


    if asignado == 'me':
        qs = qs.filter(asignado_a=usuario)
    elif asignado == 'unassigned':
        qs = qs.filter(asignado_a__isnull=True)
    elif asignado:
        qs = qs.filter(asignado_a_id=asignado)

    if seguimiento == 'fue_llamado':
        qs = qs.filter(fue_llamado=True, confirmo_asistencia=False, se_presento=False)
    elif seguimiento == 'confirmo_asistencia':
        qs = qs.filter(confirmo_asistencia=True, se_presento=False)
    elif seguimiento == 'se_presento':
        qs = qs.filter(se_presento=True)
    elif seguimiento == 'pendiente':
        qs = qs.filter(fue_llamado=False, confirmo_asistencia=False, se_presento=False)

    experiencia_id = datos.get('experiencia', '').strip()
    if experiencia_id.isdigit():
        qs = qs.filter(experiencias__id=int(experiencia_id))

    sexo_filtro = datos.get('sexo', '').strip().upper()
    if sexo_filtro in ('MASCULINO', 'FEMENINO'):
        qs = qs.filter(sexo=sexo_filtro)

    estado_filtro = datos.get('estado', '').strip().upper()
    if estado_filtro in ('CONTRATADO', 'VIGENTE'):
        qs = qs.filter(estado='CONTRATADO')
    elif estado_filtro == 'POSTULANTE' and solicitud_id and not q_rut:
        qs = qs.filter(recomendable=True).exclude(Q_EX_COLABORADOR).exclude(estado='CONTRATADO')
    elif estado_filtro == 'FINIQUITADO' and solicitud_id and not q_rut:
        qs = qs.filter(Q_EX_COLABORADOR, recomendable=True).exclude(estado='CONTRATADO')
    elif estado_filtro == 'POSTULANTE':
        qs = qs.filter(
            solicitud_asociada__isnull=True,
            recomendable=True,
        ).filter(
            Q(estado_ficha__iexact='POSTULANTE') | (Q(estado_ficha__isnull=True) & ~Q(origen_postulacion='FINIQUITADO'))
        ).exclude(estado='CONTRATADO')
    elif estado_filtro == 'FINIQUITADO':
        qs = qs.filter(
            solicitud_asociada__isnull=True,
            recomendable=True,
        ).filter(
            Q(estado_ficha__iexact='FINIQUITADO') | (Q(estado_ficha__isnull=True) & Q(origen_postulacion='FINIQUITADO'))
        ).exclude(estado='CONTRATADO')
    elif estado_filtro == 'CANDIDATO':
        qs = qs.filter(solicitud_asociada__isnull=False, recomendable=True).exclude(estado='CONTRATADO')
    elif estado_filtro == 'BLOQUEADO':
        qs = qs.filter(recomendable=False)
    elif estado_filtro == 'NUEVO':
        qs = qs.filter(estado='NUEVO')
    elif estado_filtro == 'DESCARTADO':
        qs = qs.filter(estado='DESCARTADO')

    return qs.distinct()


def obtener_historial_laboral_completo(rut, candidato=None):
    """
    Consulta exhaustiva del historial de una persona en la empresa a partir de su RUT:
    - Ficha en Dotación (Colaborador)
    - Registros y temporadas de Asistencia (RegistroAsistencia)
    - Procesos y solicitudes de Reclutamiento previos
    - Evaluaciones de desempeño históricas si existen
    - Eventos manuales y observaciones registradas
    """
    if not rut and candidato:
        rut = getattr(candidato, 'rut', None)

    if not rut:
        return {
            'veces_trabajadas': 0,
            'es_ex_colaborador': False,
            'colaborador': None,
            'ultimo_cargo': '',
            'ultima_area': '',
            'estado_dotacion': 'NUEVO',
            'solicitudes_previas': [],
            'asistencias_resumen': [],
            'evaluaciones': [],
            'eventos_flujo': [],
            'eventos_manuales': [],
            'observaciones_candidato': [],
        }

    variantes = rut_variantes(rut)
    colaborador = Colaborador.objects.filter(rut__in=variantes).first()

    solicitudes_previas = list(
        Candidato.objects.filter(rut__in=variantes)
        .select_related('solicitud_asociada')
        .order_by('-fecha_postulacion')
    )

    asistencias_resumen = []
    veces_trabajadas = 0
    es_ex_colaborador = False
    estado_dotacion = 'NUEVO'
    ultimo_cargo = ''
    ultima_area = ''

    if colaborador:
        es_ex_colaborador = True
        estado_dotacion = colaborador.estado or 'REGISTRADO'
        ultimo_cargo = colaborador.cargo or (colaborador.cargo_estandar.nombre if colaborador.cargo_estandar else '')
        ultima_area = colaborador.area or ''
        
        try:
            from asistencia.models import RegistroAsistencia
            anios_asistencia = list(
                RegistroAsistencia.objects.filter(colaborador=colaborador)
                .dates('fecha', 'year')
            )
            asistencias_resumen = [d.year for d in anios_asistencia]
            veces_trabajadas = max(1, len(asistencias_resumen))
        except Exception:
            veces_trabajadas = 1
    else:
        contrataciones_previas = sum(1 for c in solicitudes_previas if c.estado == 'CONTRATADO')
        if contrataciones_previas > 0:
            veces_trabajadas = contrataciones_previas
            es_ex_colaborador = True
            estado_dotacion = 'FINIQUITADO'

    evaluaciones = []
    try:
        from evaluaciones.models import EvaluacionDesempeno
        evaluaciones = list(
            EvaluacionDesempeno.objects.filter(rut__in=variantes).order_by('-fecha_evaluacion')
        )
    except Exception:
        pass

    eventos_flujo = []

    def _asegurar_dt_aware(valor):
        if not valor:
            return None
        from datetime import datetime as dt_cls, date as d_cls, time as t_cls
        if isinstance(valor, dt_cls):
            return timezone.make_aware(valor) if timezone.is_naive(valor) else valor
        if isinstance(valor, d_cls):
            return timezone.make_aware(dt_cls.combine(valor, t_cls.min))
        return None

    # 1. Eventos desde Fichas / Procesos de Candidato
    for c in solicitudes_previas:
        cargo_info = c.solicitud_asociada.cargo if c.solicitud_asociada else "Base General"
        area_info = c.solicitud_asociada.area if c.solicitud_asociada else (c.area or "")
        det_solicitud = f"{cargo_info} ({area_info})" if area_info else cargo_info
        fecha_cand = _asegurar_dt_aware(c.fecha_postulacion)
        fecha_act = _asegurar_dt_aware(c.fecha_actualizacion) or fecha_cand

        # Postulación
        if fecha_cand:
            eventos_flujo.append({
                'fecha': fecha_cand,
                'tipo': 'POSTULACION',
                'titulo': f'Postulación / Registro ({c.get_origen_postulacion_display()})',
                'descripcion': f'Registrado para {det_solicitud}. Preferencia de turno: {c.get_preferencia_turno_display() if hasattr(c, "get_preferencia_turno_display") else c.preferencia_turno}.',
                'icono': 'fa-solid fa-file-pen',
                'color': 'sky',
            })

        # Llamado / Citación enviada
        if c.fue_llamado:
            status_text = f" (Estado WhatsApp: {c.whatsapp_status})" if c.whatsapp_status else ""
            eventos_flujo.append({
                'fecha': fecha_act or fecha_cand,
                'tipo': 'CITACION',
                'titulo': 'Citación / Mensaje WhatsApp Enviado',
                'descripcion': f'Se generó y despachó citación para {det_solicitud}{status_text}.',
                'icono': 'fa-brands fa-whatsapp',
                'color': 'emerald',
            })

        # Confirmación de asistencia
        if c.confirmo_asistencia:
            eventos_flujo.append({
                'fecha': fecha_act or fecha_cand,
                'tipo': 'CONFIRMACION',
                'titulo': 'Asistencia Confirmada por Postulante',
                'descripcion': f'El candidato confirmó su asistencia para la citación de {det_solicitud}.',
                'icono': 'fa-solid fa-calendar-check',
                'color': 'indigo',
            })

        # Asistió presencialmente
        if c.se_presento:
            eventos_flujo.append({
                'fecha': fecha_act or fecha_cand,
                'tipo': 'ASISTENCIA',
                'titulo': 'Presentación Presencial / Entrevista',
                'descripcion': f'El postulante se presentó a la citación para {det_solicitud}.',
                'icono': 'fa-solid fa-user-check',
                'color': 'purple',
            })

        # Contratación
        if c.estado == 'CONTRATADO':
            eventos_flujo.append({
                'fecha': fecha_act or fecha_cand,
                'tipo': 'CONTRATACION',
                'titulo': 'Contratación Aprobada',
                'descripcion': f'Candidato seleccionado y contratado para el cargo {cargo_info}. Ficha enviada a Dotación.',
                'icono': 'fa-solid fa-award',
                'color': 'teal',
            })
        elif c.estado == 'DESCARTADO':
            eventos_flujo.append({
                'fecha': fecha_act or fecha_cand,
                'tipo': 'DESCARTE',
                'titulo': 'Postulación Descartada / Liberada',
                'descripcion': f'Candidato no continuó en el proceso de {det_solicitud}.',
                'icono': 'fa-solid fa-user-xmark',
                'color': 'slate',
            })

    # 2. Eventos desde Dotación (Historial de Estados)
    if colaborador:
        try:
            for hist in colaborador.historial_estados.all().select_related('cambiado_por'):
                usuario_str = f" por {hist.cambiado_por.get_full_name() or hist.cambiado_por.username}" if hist.cambiado_por else ""
                eventos_flujo.append({
                    'fecha': _asegurar_dt_aware(hist.fecha),
                    'tipo': 'ESTADO_DOTACION',
                    'titulo': f'Cambio de Estado en Dotación: {hist.estado_anterior} → {hist.estado_nuevo}',
                    'descripcion': f'{hist.motivo}{usuario_str}',
                    'icono': 'fa-solid fa-arrows-rotate',
                    'color': 'amber' if hist.estado_nuevo != 'BLOQUEADO' else 'rose',
                })
        except Exception:
            pass

        if colaborador.fecha_ingreso:
            eventos_flujo.append({
                'fecha': _asegurar_dt_aware(colaborador.fecha_ingreso),
                'tipo': 'INGRESO_DOTACION',
                'titulo': f'Ingreso a Dotación Activa ({colaborador.cargo or "Colaborador"})',
                'descripcion': f'Área: {colaborador.area or "-"} | Turno: {colaborador.turno or "-"} | Tipo Contrato: {colaborador.tipo_contrato or "-"}',
                'icono': 'fa-solid fa-building-user',
                'color': 'blue',
            })

        try:
            for mod in colaborador.modificaciones_laborales.all().select_related('modificado_por'):
                usuario_str = f" por {mod.modificado_por.get_full_name() or mod.modificado_por.username}" if mod.modificado_por else ""
                tipo_titulo = "Anexo de Contrato" if mod.genera_anexo else "Modificación Laboral"
                eventos_flujo.append({
                    'fecha': _asegurar_dt_aware(mod.fecha_aplicacion) or _asegurar_dt_aware(mod.created_at),
                    'tipo': 'MODIFICACION_LABORAL',
                    'titulo': f'{tipo_titulo}: {mod.get_concepto_display()}',
                    'descripcion': f'{mod.resumen_cambio}. Motivo: {mod.motivo or "Sin observación"}{usuario_str}',
                    'icono': 'fa-solid fa-file-signature',
                    'color': 'indigo',
                })
        except Exception:
            pass

    # 3. Bloqueos en Lista Negra
    try:
        from apps.administracion_finanzas.rrhh.models import PersonaBloqueada
        for pb in PersonaBloqueada.objects.filter(rut__in=variantes):
            estado_pb = "Bloqueo Activo" if pb.activo else "Desbloqueado Histórico"
            eventos_flujo.append({
                'fecha': _asegurar_dt_aware(pb.fecha_bloqueo),
                'tipo': 'BLOQUEO',
                'titulo': f'Registro en Lista de Bloqueados ({estado_pb})',
                'descripcion': f'Motivo: {pb.motivo}',
                'icono': 'fa-solid fa-ban',
                'color': 'rose' if pb.activo else 'slate',
            })
    except Exception:
        pass

    # 4. Evaluaciones
    for ev in evaluaciones:
        dt_eval = getattr(ev, 'fecha_evaluacion', None) or getattr(ev, 'created_at', None)
        eventos_flujo.append({
            'fecha': _asegurar_dt_aware(dt_eval),
            'tipo': 'EVALUACION',
            'titulo': 'Evaluación de Desempeño',
            'descripcion': f'Puntaje / Resultado: {getattr(ev, "resultado", "-")}',
            'icono': 'fa-solid fa-chart-line',
            'color': 'violet',
            'badge': 'Evaluación',
        })

    # 5. Eventos manuales y observaciones registradas en la ficha
    eventos_manuales_lista = []
    try:
        from .models import EventoCandidato
        filtro_eventos = Q(rut__in=variantes) | Q(candidato__rut__in=variantes)
        if candidato and getattr(candidato, 'pk', None):
            filtro_eventos |= Q(candidato=candidato)
        eventos_manuales_qs = EventoCandidato.objects.filter(
            filtro_eventos
        ).select_related('creado_por').prefetch_related('adjuntos').order_by('-fecha_evento', '-fecha_creacion')

        ESTILOS_EVENTOS = {
            'LLAMADO': {'icono': 'fa-solid fa-phone', 'color': 'emerald', 'badge': 'Llamado'},
            'SIN_RESPUESTA': {'icono': 'fa-solid fa-phone-slash', 'color': 'amber', 'badge': 'Sin Respuesta'},
            'CITADO_ENTREVISTA': {'icono': 'fa-solid fa-calendar-check', 'color': 'indigo', 'badge': 'Citado a Entrevista'},
            'RECHAZA_OFERTA': {'icono': 'fa-solid fa-user-xmark', 'color': 'rose', 'badge': 'Rechaza Oferta'},
            'CONFIRMACION': {'icono': 'fa-solid fa-circle-check', 'color': 'teal', 'badge': 'Confirmó Asistencia'},
            'ASISTENCIA': {'icono': 'fa-solid fa-user-check', 'color': 'purple', 'badge': 'Se Presentó'},
            'CONTACTO_WHATSAPP': {'icono': 'fa-brands fa-whatsapp', 'color': 'emerald', 'badge': 'WhatsApp'},
            'OBSERVACION': {'icono': 'fa-solid fa-comment-dots', 'color': 'sky', 'badge': 'Observación'},
            'DESCARTE': {'icono': 'fa-solid fa-ban', 'color': 'slate', 'badge': 'Descarte'},
            'BLOQUEO': {'icono': 'fa-solid fa-user-slash', 'color': 'rose', 'badge': 'Bloqueo / No Recomendable'},
            'DESBLOQUEO': {'icono': 'fa-solid fa-lock-open', 'color': 'emerald', 'badge': 'Desbloqueo / Rehabilitación'},
            'OTRO': {'icono': 'fa-solid fa-bookmark', 'color': 'slate', 'badge': 'Otro Evento'},
        }

        vistos_reg_llamada = set()
        vistos_eventos_clave = set()
        for ev in eventos_manuales_qs:
            # Deduplicación estricta para llamadas de Softphone: mostrar solo 1 evento definitivo por llamada
            desc_ev_str = str(ev.descripcion or '').strip()
            match_reg = re.search(r'reg(?:[- ](?:comunicacion[- ])?| #?)(\d+)', desc_ev_str, re.IGNORECASE)
            if match_reg:
                reg_num = match_reg.group(1)
                if reg_num in vistos_reg_llamada:
                    continue
                vistos_reg_llamada.add(reg_num)

            # Deduplicación de seguridad para eventos manuales duplicados idénticos en el mismo minuto
            dt_key = ev.fecha_evento.strftime('%Y%m%d%H%M') if getattr(ev, 'fecha_evento', None) else ''
            clave_ev = (ev.tipo_evento, desc_ev_str, dt_key)
            if desc_ev_str and clave_ev in vistos_eventos_clave:
                continue
            vistos_eventos_clave.add(clave_ev)

            eventos_manuales_lista.append(ev)
            conf = ESTILOS_EVENTOS.get(
                ev.tipo_evento,
                {'icono': 'fa-solid fa-circle-info', 'color': 'sky', 'badge': ev.get_tipo_evento_display()}
            )
            usuario_str = f" por {ev.creado_por.get_full_name() or ev.creado_por.username}" if ev.creado_por else ""
            img_url = ev.imagen_url
            lista_imgs = ev.lista_imagenes

            eventos_flujo.append({
                'id': ev.id,
                'fecha': _asegurar_dt_aware(ev.fecha_evento) or _asegurar_dt_aware(ev.fecha_creacion),
                'tipo': ev.tipo_evento,
                'titulo': f'{ev.get_tipo_evento_display()}{usuario_str}',
                'descripcion': ev.descripcion,
                'icono': conf['icono'],
                'color': conf['color'],
                'badge': conf['badge'],
                'imagen_url': img_url,
                'imagenes': lista_imgs,
                'creado_por': ev.creado_por.get_full_name() or ev.creado_por.username if ev.creado_por else 'Sistema',
                'es_manual': True,
            })
    except Exception:
        pass

    # 6. Comunicaciones omnicanal históricas (Llamadas, SMS, Correos)
    try:
        if apps.is_installed('comunicaciones'):
            RegistroComunicacion = apps.get_model('comunicaciones', 'RegistroComunicacion')
            comms = RegistroComunicacion.objects.filter(
                destinatario_rut__in=variantes
            ).select_related('agente').order_by('-creado_en')
            for com in comms:
                tag_reg = f"[Reg #{com.id}]"
                # Si ya está reflejada en EventoCandidato, evitar duplicar en el flujo
                if any(tag_reg in str(getattr(ev, 'descripcion', '')) for ev in eventos_manuales_lista):
                    continue
                tipo_desc = com.get_canal_display()
                dur_txt = f" ({com.duracion_minutos_texto})" if com.canal == 'LLAMADA' and com.duracion_segundos > 0 else ""
                agente_nom = com.agente.get_full_name() or com.agente.username if com.agente else "Sistema"
                icono_com = 'fa-solid fa-phone' if com.canal == 'LLAMADA' else ('fa-solid fa-comment-sms' if com.canal == 'SMS' else 'fa-solid fa-envelope')
                color_com = 'emerald' if com.estado in ['CONTESTADA', 'ENTREGADO', 'ENVIADO'] else ('amber' if com.estado == 'PENDIENTE' else 'rose')
                eventos_flujo.append({
                    'id': f"com_{com.id}",
                    'fecha': _asegurar_dt_aware(com.creado_en),
                    'tipo': f"COMUNICACION_{com.canal}",
                    'titulo': f"{tipo_desc}{dur_txt} por {agente_nom}",
                    'descripcion': f"Estado: {com.get_estado_display()} | Destino: {com.destinatario_contacto}" + (f"\nNotas: {com.notas}" if com.notas else ""),
                    'icono': icono_com,
                    'color': color_com,
                    'badge': com.get_canal_display(),
                    'es_manual': False,
                })
    except Exception as e_comm:
        logger.warning(f"[reclutamiento] Error vinculando comunicaciones a historial: {e_comm}")

    # Ordenar cronológicamente descendente de forma segura
    now_aware = timezone.now()
    eventos_flujo.sort(key=lambda x: x['fecha'] if x['fecha'] is not None else now_aware, reverse=True)

    return {
        'veces_trabajadas': veces_trabajadas,
        'es_ex_colaborador': es_ex_colaborador,
        'colaborador': colaborador,
        'ultimo_cargo': ultimo_cargo,
        'ultima_area': ultima_area,
        'estado_dotacion': estado_dotacion,
        'solicitudes_previas': solicitudes_previas,
        'asistencias_resumen': asistencias_resumen,
        'evaluaciones': evaluaciones,
        'eventos_flujo': eventos_flujo,
        'eventos_manuales': eventos_manuales_lista,
        'observaciones_candidato': eventos_manuales_lista,
    }



# ==========================================
# Configuración de citación
# ==========================================

def obtener_configuracion(solicitud):
    """
    Configuración de WhatsApp de un cargo (SolicitudDotacion).

    La citación se configura a nivel de cada cargo de forma independiente.
    Devuelve None si el candidato no pertenece a ninguna solicitud (cargo).
    """
    if not solicitud:
        return None
    config, _ = ConfiguracionReclutamiento.objects.get_or_create(solicitud=solicitud)
    return config


def obtener_configuracion_seccion(solicitud_seccion):
    """
    Obtiene la configuración del primer cargo de la sección si existe.
    (Mantenido por retrocompatibilidad).
    """
    if not solicitud_seccion:
        return None
    primer_cargo = solicitud_seccion.cargos.first()
    if primer_cargo:
        return obtener_configuracion(primer_cargo)
    return None


def configuracion_incompleta(config, exigir_mensaje_base=False):
    """
    Mensaje de error si a la configuración le faltan datos de citación.

    El envío MASIVO usa la plantilla aprobada en Twilio y solo necesita
    fecha, hora y lugar (van como variables; si alguna va vacía WhatsApp
    rechaza el mensaje completo). El texto de `mensaje_whatsapp` solo se
    usa en el envío MANUAL por WhatsApp Web, así que no se exige aquí.
    """
    if config is None:
        return ('El candidato no pertenece a ninguna solicitud, '
                'por lo que no tiene una citación configurada.')

    requeridos = [
        ('fecha', config.fecha_citacion),
        ('hora', config.hora_citacion),
        ('lugar', config.lugar_citacion),
    ]
    if exigir_mensaje_base:
        requeridos.insert(0, ('mensaje base', config.mensaje_whatsapp))

    faltantes = [etiqueta for etiqueta, valor in requeridos if not str(valor or '').strip()]
    if faltantes:
        return (f"Falta configurar la citación de esta solicitud: "
                f"{', '.join(faltantes)}.")
    return None


# ==========================================
# Antecedentes de la persona
# ==========================================

def revisar_antecedentes(rut):
    """
    Busca impedimentos para contratar a una persona.

    Devuelve (bloqueado: bool, motivo: str). El motivo es información
    INTERNA: nunca debe mostrarse al postulante en el portal público.
    """
    variantes = rut_variantes(rut)
    if not variantes:
        return False, ''

    bloqueada = PersonaBloqueada.objects.filter(rut__in=variantes, activo=True).first()
    if bloqueada:
        return True, f'Lista negra: {bloqueada.motivo or "sin motivo registrado"}'

    colaborador = Colaborador.objects.filter(rut__in=variantes).first()
    if colaborador and colaborador.esta_bloqueado:
        # esta_bloqueado es la fuente única de verdad: cubre tanto la bandera
        # de la ficha como la lista negra. Antes había que preguntar por
        # `estado` y por `es_recomendable` por separado.
        return True, colaborador.motivo_bloqueo or 'Bloqueado en Dotación'

    no_recomendable = Candidato.objects.filter(rut__in=variantes, recomendable=False).first()
    if no_recomendable:
        return True, no_recomendable.motivo_bloqueo or 'Marcado como no recomendable en Reclutamiento'

    return False, ''


def tiene_ficha_vigente_en_dotacion(rut):
    """True si la persona ya está trabajando actualmente en la empresa."""
    variantes = rut_variantes(rut)
    if not variantes:
        return False
    return Colaborador.objects.filter(
        rut__in=variantes, estado=Colaborador.Estado.VIGENTE
    ).exists()


# ==========================================
# Cupo y cierre de solicitudes
# ==========================================

def contar_confirmados(solicitud):
    return Candidato.objects.filter(
        solicitud_asociada=solicitud, confirmo_asistencia=True
    ).count()


def fotografiar_solicitud(solicitud):
    """
    Congela el paso de cada persona por esta solicitud en `FotoSolicitud`.

    Es lo que permite que las fichas dejen de duplicarse: el histórico de la
    solicitud deja de depender de que la persona siga apuntando a ella. Se
    llama al cerrar, antes de liberar a nadie.

    Es idempotente: volver a cerrar una solicitud actualiza la foto en vez de
    duplicarla.

    Devuelve la cantidad de personas fotografiadas.
    """
    from .models import FotoSolicitud

    candidatos = Candidato.objects.filter(solicitud_asociada=solicitud)
    fotografiados = 0

    for candidato in candidatos:
        if candidato.estado == 'CONTRATADO':
            estado_final = 'CONTRATADO'
        elif candidato.estado == 'DESCARTADO':
            estado_final = 'DESCARTADO'
        else:
            estado_final = 'NO_CONTRATADO'

        FotoSolicitud.objects.update_or_create(
            solicitud=solicitud,
            rut=candidato.rut,
            defaults={
                'nombre_completo': candidato.nombre_completo or '',
                'telefono': candidato.telefono or '',
                'origen_postulacion': candidato.origen_postulacion or '',
                'fue_llamado': candidato.fue_llamado,
                'confirmo_asistencia': candidato.confirmo_asistencia,
                'se_presento': candidato.se_presento,
                'estado_final': estado_final,
            },
        )
        if solicitud.temporada:
            part, _ = ParticipacionTemporada.objects.get_or_create(
                candidato=candidato,
                temporada=solicitud.temporada,
                defaults={
                    'solicitud': solicitud,
                    'origen_postulacion': candidato.origen_postulacion or 'WEB',
                    'canal_origen': candidato.canal_origen,
                    'snapshot_comuna': candidato.comuna or '',
                    'snapshot_sexo': candidato.sexo or '',
                    'snapshot_edad_al_postular': candidato.edad,
                }
            )
            part.solicitud = solicitud
            part.fue_llamado = candidato.fue_llamado
            part.confirmo_asistencia = candidato.confirmo_asistencia
            part.se_presento = candidato.se_presento
            part.estado_proceso = estado_final
            part.save()

        fotografiados += 1

    return fotografiados


def metricas_embudo(registros, cantidad_solicitada, contratado_si):
    """
    Calcula el embudo de una solicitud. Sirve tanto para fichas vivas como
    para las fotos de una solicitud ya cerrada, para que el reporte diga lo
    mismo en ambos casos.

    `contratado_si` decide, para cada registro, si cuenta como contratado.
    """
    registros = list(registros)
    total = len(registros)
    llamados = sum(1 for r in registros if r.fue_llamado)
    confirmados = sum(1 for r in registros if r.confirmo_asistencia)
    asistentes = sum(1 for r in registros if r.se_presento)
    contratados = sum(1 for r in registros if contratado_si(r))
    descartados = sum(1 for r in registros if getattr(r, 'estado', None) == 'DESCARTADO'
                      or getattr(r, 'estado_final', None) == 'DESCARTADO')

    return {
        'total_postulantes': total,
        'llamados': llamados,
        'confirmados': confirmados,
        'asistentes': asistentes,
        'contratados': contratados,
        'descartados': descartados,
        'pct_contactados': round((llamados / total * 100)) if total else 0,
        'pct_confirmados': round((confirmados / llamados * 100)) if llamados else 0,
        'pct_asistencia': round((asistentes / confirmados * 100)) if confirmados else 0,
        'pct_contratados': round((contratados / asistentes * 100)) if asistentes else 0,
        'pct_cumplimiento': round((contratados / cantidad_solicitada * 100)) if cantidad_solicitada else 0,
    }


def liberar_a_base_general(solicitud):
    """
    Saca a toda la gente de una solicitud cerrada y la deja en la Base General.

    Se libera a TODOS, contratados incluidos: la solicitud ya cumplió su
    objetivo y su registro vive en la foto, así que nadie tiene por qué seguir
    colgando de ella. Dejar a los contratados apuntando a la solicitud era
    justamente lo que hacía que una persona finiquitada no apareciera en la
    Base General para volver a convocarla.

    `estado` no se toca en los contratados: la persona está contratada de
    verdad, y será su finiquito el que la devuelva a NUEVO. El resto sí vuelve
    a NUEVO porque su participación en este proceso terminó.

    Devuelve la cantidad de personas liberadas.
    """
    liberados = 0
    for candidato in Candidato.objects.filter(solicitud_asociada=solicitud):
        candidato.solicitud_asociada = None
        if candidato.estado not in ('CONTRATADO', 'DESCARTADO'):
            candidato.estado = 'NUEVO'
        for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
            setattr(candidato, campo, valor)
        candidato.save()
        liberados += 1
    return liberados


def expirar_enlaces_por_cupo(solicitud):
    """
    Expira los enlaces que siguen activos cuando se completó el cupo de confirmados
    para que no entren más candidatos, pero NO cambia el estado de la solicitud a CERRADA:
    la solicitud permanece activa/abierta para que los reclutadores puedan seguir
    registrando asistencia (se_presento) y contratando a los candidatos.

    Devuelve la cantidad de enlaces expirados.
    """
    return Candidato.objects.filter(
        solicitud_asociada=solicitud, link_usado=False
    ).update(link_usado=True)


# Alias de retrocompatibilidad
cerrar_solicitud_por_cupo = expirar_enlaces_por_cupo


CAMPOS_SEGUIMIENTO_LIMPIOS = {
    'fue_llamado': False,
    'mensaje_recibido': False,
    'confirmo_asistencia': False,
    'se_presento': False,
    'twilio_message_sid': '',
    'whatsapp_status': '',
    'link_usado': True,
}


def cerrar_solicitud_manual(solicitud, usuario, motivo='COMPLETA', observaciones='', liberar_no_contratados=True):
    """
    Cierra manualmente una solicitud de dotación en cualquier estado (completa,
    parcial o cancelada), registrando auditoría histórica, expirando enlaces de
    citación y liberando opcionalmente a los candidatos no contratados a la Base General.
    """
    from django.utils import timezone
    from django.db import transaction

    with transaction.atomic():
        solicitud.estado = 'CERRADA'
        solicitud.fecha_cierre = timezone.now()
        solicitud.cerrado_por = usuario

        # Validar consistencia de motivo_cierre respecto a las contrataciones reales
        contratados = solicitud.contratados_count
        # El cierre se juzga contra lo que de verdad se necesitaba, no contra
        # el cupo de citación inflado para cubrir inasistencias.
        cantidad_vacantes = solicitud.requeridos
        if (motivo == 'COMPLETA' or not motivo) and contratados == 0 and cantidad_vacantes > 0:
            solicitud.motivo_cierre = 'CANCELADA'
        elif (motivo == 'COMPLETA' or not motivo) and 0 < contratados < cantidad_vacantes:
            solicitud.motivo_cierre = 'PARCIAL'
        else:
            solicitud.motivo_cierre = motivo or 'COMPLETA'

        solicitud.observaciones_cierre = (observaciones or '').strip()
        solicitud.save(update_fields=['estado', 'fecha_cierre', 'cerrado_por', 'motivo_cierre', 'observaciones_cierre'])

        # La foto se saca ANTES de liberar a nadie: es el registro que le
        # queda al área, y desde acá el histórico ya no depende de que las
        # fichas sigan apuntando a esta solicitud.
        fotografiar_solicitud(solicitud)

        # Expirar enlaces pendientes
        Candidato.objects.filter(solicitud_asociada=solicitud, link_usado=False).update(link_usado=True)

        liberados_count = 0
        if liberar_no_contratados:
            liberados_count = liberar_a_base_general(solicitud)

        # Al cerrar el último cargo abierto, la sección mandante se cierra sola.
        solicitud.solicitud_seccion.actualizar_estado_por_cargos(usuario)

    return {
        'solicitud_id': solicitud.id,
        'estado': solicitud.estado,
        'motivo': solicitud.motivo_cierre,
        'liberados_count': liberados_count,
    }


def reabrir_solicitud_manual(solicitud, usuario=None):
    """
    Reabre una solicitud de dotación cerrada, reversando el cierre:
    - Recupera las personas registradas en FotoSolicitud.
    - Las personas contratadas mantienen su estado de contratadas y se mantienen asociadas a la solicitud.
    - Las personas no contratadas que fueron liberadas a la Base General son reincorporadas
      a la solicitud (solicitud_asociada = solicitud), restaurando sus flags de embudo
      (fue_llamado, confirmo_asistencia, se_presento) y su estado de avance.
    - Se eliminan las fotos de FotoSolicitud para que el embudo y los contadores vuelvan
      a operar en vivo sobre los candidatos vinculados.
    - La solicitud pasa a estado 'ABIERTA', limpiando datos de cierre.
    - Si la sección mandante estaba 'CERRADA', se reactiva a 'ABIERTA'.
    """
    from django.db import transaction
    from .models import ParticipacionTemporada

    with transaction.atomic():
        if solicitud.estado != 'CERRADA':
            return {
                'solicitud_id': solicitud.id,
                'estado': solicitud.estado,
                'reincorporados_count': 0,
                'mensaje': 'La solicitud no se encuentra cerrada.'
            }

        fotos = list(solicitud.fotos.all())
        reincorporados = 0

        for foto in fotos:
            candidato = Candidato.objects.filter(rut=foto.rut).first()
            if not candidato:
                candidato = Candidato.objects.filter(rut__in=rut_variantes(foto.rut)).first()

            if candidato:
                candidato.solicitud_asociada = solicitud
                candidato.fue_llamado = foto.fue_llamado
                candidato.confirmo_asistencia = foto.confirmo_asistencia
                candidato.se_presento = foto.se_presento

                if foto.estado_final == 'CONTRATADO':
                    candidato.estado = 'CONTRATADO'
                elif foto.estado_final == 'DESCARTADO':
                    candidato.estado = 'DESCARTADO'
                else:
                    if foto.se_presento or foto.confirmo_asistencia or foto.fue_llamado:
                        candidato.estado = 'APTO'
                    else:
                        candidato.estado = 'NUEVO'

                candidato.save()

                if solicitud.temporada:
                    part = ParticipacionTemporada.objects.filter(
                        candidato=candidato,
                        temporada=solicitud.temporada,
                    ).first()
                    if part:
                        part.solicitud = solicitud
                        part.fue_llamado = foto.fue_llamado
                        part.confirmo_asistencia = foto.confirmo_asistencia
                        part.se_presento = foto.se_presento
                        if foto.estado_final == 'CONTRATADO':
                            part.estado_proceso = 'CONTRATADO'
                        elif foto.estado_final == 'DESCARTADO':
                            part.estado_proceso = 'DESCARTADO'
                        elif foto.se_presento:
                            part.estado_proceso = 'ASISTIO'
                        elif foto.confirmo_asistencia:
                            part.estado_proceso = 'CONFIRMADO'
                        elif foto.fue_llamado:
                            part.estado_proceso = 'CITADO'
                        else:
                            part.estado_proceso = 'POSTULANTE'
                        part.save()

                reincorporados += 1

        # Limpiar las fotos congeladas para que el modelo vuelva a computar métricas y contadores en vivo
        solicitud.fotos.all().delete()

        # Actualizar solicitud a ABIERTA
        solicitud.estado = 'ABIERTA'
        solicitud.fecha_cierre = None
        solicitud.cerrado_por = None
        solicitud.motivo_cierre = ''
        solicitud.observaciones_cierre = ''
        solicitud.save(update_fields=['estado', 'fecha_cierre', 'cerrado_por', 'motivo_cierre', 'observaciones_cierre'])

        # Reactivar sección mandante si estaba cerrada
        seccion = solicitud.solicitud_seccion
        if seccion and seccion.estado == 'CERRADA':
            seccion.estado = 'ABIERTA'
            seccion.fecha_cierre = None
            seccion.cerrado_por = None
            seccion.motivo_cierre = ''
            seccion.observaciones_cierre = ''
            seccion.save(update_fields=['estado', 'fecha_cierre', 'cerrado_por', 'motivo_cierre', 'observaciones_cierre'])

    return {
        'solicitud_id': solicitud.id,
        'estado': solicitud.estado,
        'reincorporados_count': reincorporados,
    }


def cerrar_seccion_manual(solicitud_seccion, usuario, motivo='', observaciones='', liberar_no_contratados=True):
    """
    Cierra una sección completa: cada cargo abierto se cierra con
    `cerrar_solicitud_manual` (foto, enlaces y liberación incluidos) y luego
    se registra el cierre de la sección.

    Sin motivo explícito, cada cargo lo deduce de su propia cobertura.
    """
    from django.utils import timezone
    from django.db import transaction

    with transaction.atomic():
        cargos_abiertos = list(solicitud_seccion.cargos.filter(estado__in=['ABIERTA', 'PENDIENTE']).order_by('id'))
        for cargo in cargos_abiertos:
            cerrar_solicitud_manual(
                solicitud=cargo,
                usuario=usuario,
                motivo=motivo,
                observaciones=observaciones,
                liberar_no_contratados=liberar_no_contratados,
            )

        solicitud_seccion.refresh_from_db()
        solicitud_seccion.estado = 'CERRADA'
        solicitud_seccion.fecha_cierre = solicitud_seccion.fecha_cierre or timezone.now()
        solicitud_seccion.cerrado_por = usuario
        solicitud_seccion.motivo_cierre = motivo or ''
        solicitud_seccion.observaciones_cierre = (observaciones or '').strip()
        solicitud_seccion.save()

    return {'seccion_id': solicitud_seccion.id, 'cargos_cerrados': len(cargos_abiertos)}


def eliminar_solicitud_dotacion(solicitud, usuario=None):
    """
    Elimina una solicitud de dotación devolviendo sus candidatos a la Base
    General. Como hay una sola ficha por persona, no quedan copias que borrar:
    la ficha se desvincula y sigue existiendo.

    Si era el último cargo de su sección, la sección también se elimina; si
    los que quedan ya están cerrados, la sección se cierra.
    """
    from django.db import transaction

    with transaction.atomic():
        for cand in Candidato.objects.filter(solicitud_asociada=solicitud):
            cand.solicitud_asociada = None
            if cand.estado != 'CONTRATADO':
                cand.estado = 'NUEVO'
                for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
                    setattr(cand, campo, valor)
            cand.save()

        solicitud_id = solicitud.id
        seccion = solicitud.solicitud_seccion
        solicitud.delete()

        if not seccion.cargos.exists():
            seccion.delete()
        else:
            seccion.actualizar_estado_por_cargos(usuario)
        return solicitud_id


def eliminar_seccion(solicitud_seccion, usuario=None):
    """Elimina una sección y todos sus cargos, devolviendo su gente a la Base General."""
    from django.db import transaction

    with transaction.atomic():
        cargos = list(solicitud_seccion.cargos.all())
        for cargo in cargos:
            eliminar_solicitud_dotacion(cargo, usuario)
        # El último cargo ya se llevó la sección; si no tenía cargos, se borra aquí.
        type(solicitud_seccion).objects.filter(pk=solicitud_seccion.pk).delete()
        return len(cargos)

def contratar_candidato(candidato, usuario=None, solicitud=None, commit=True, fecha_contratacion=None):
    """
    Contrata a un candidato de reclutamiento y sincroniza su ficha completa con Dotación (Colaborador).
    Traspasa datos personales, previsión, salud, EPP, bancarios, cargo, área, sección, turno y fotografía.
    Permite fijar explícitamente la fecha de contratación / ingreso.
    """
    from datetime import date
    from django.db import transaction
    from apps.administracion_finanzas.rrhh.models import Colaborador
    from apps.administracion_finanzas.rrhh.rut import formatear_rut, rut_variantes

    # Bloqueo universal de personas no recomendables
    bloqueado, motivo = revisar_antecedentes(candidato.rut)
    if bloqueado or not candidato.recomendable:
        raise ValueError(f"No se puede contratar a una persona bloqueada o no recomendable ({motivo or candidato.motivo_bloqueo}).")

    with transaction.atomic():
        candidato.estado = 'CONTRATADO'
        candidato.estado_ficha = 'VIGENTE'
        if commit:
            candidato.save()

        rut_limpio = formatear_rut(candidato.rut) or candidato.rut

        # Buscar si ya existe en dotación por variantes de RUT
        colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
        if not colaborador:
            colaborador = Colaborador(
                rut=rut_limpio,
                nombre_completo=candidato.nombre_completo or f"{candidato.nombres or ''} {candidato.primer_apellido or ''}".strip(),
                estado=Colaborador.Estado.VIGENTE,
            )
            colaborador._skip_sync = True
            estado_previo = None
            fecha_termino_previa = None
        else:
            # Recontratación: la persona ya tuvo ficha. Se distingue de un
            # simple resincronizado porque venía en un estado distinto de
            # VIGENTE, y eso define si corresponde una nueva fecha de ingreso.
            estado_previo = colaborador.estado
            # Se guarda antes de limpiarla: el finiquito anterior sigue
            # contando en su mes aunque la ficha vuelva a quedar vigente.
            fecha_termino_previa = colaborador.fecha_termino_contrato
            if estado_previo == Colaborador.Estado.VIGENTE:
                sol_info = f" a la solicitud #{solicitud.id}" if solicitud else ""
                raise ValueError(
                    f"El colaborador {colaborador.nombre_completo} ({colaborador.rut}) mantiene un contrato VIGENTE "
                    f"activo en Dotación. Debe registrarse previamente su finiquito antes de contratarlo{sol_info}."
                )
            colaborador.estado = Colaborador.Estado.VIGENTE
            colaborador.fecha_termino_contrato = None
            colaborador.bloqueado = False
            colaborador._skip_sync = True

        es_recontratacion = bool(estado_previo) and estado_previo != Colaborador.Estado.VIGENTE

        if candidato.nombre_completo:
            colaborador.nombre_completo = candidato.nombre_completo

        # Traspasar datos personales y de contacto
        if candidato.nombres: colaborador.nombres = candidato.nombres
        if candidato.primer_apellido: colaborador.primer_apellido = candidato.primer_apellido
        if candidato.segundo_apellido: colaborador.segundo_apellido = candidato.segundo_apellido
        if candidato.sexo: colaborador.sexo = candidato.sexo
        if candidato.fecha_nacimiento: colaborador.fecha_nacimiento = candidato.fecha_nacimiento
        if candidato.telefono: colaborador.telefono = candidato.telefono
        if candidato.email: colaborador.email = candidato.email
        if candidato.ciudad: colaborador.ciudad = candidato.ciudad
        if candidato.comuna: colaborador.comuna = candidato.comuna
        if candidato.direccion:
            colaborador.direccion = f"{candidato.direccion} {candidato.numero or ''}".strip()
        if candidato.estado_civil: colaborador.estado_civil = candidato.estado_civil
        if candidato.nacionalidad: colaborador.nacionalidad = candidato.nacionalidad
        if candidato.escolaridad: colaborador.escolaridad = candidato.escolaridad
        if candidato.titulo_profesional: colaborador.titulo_profesional = candidato.titulo_profesional

        # Previsión, Salud, Pensiones y Discapacidad
        if candidato.afp: colaborador.afp = candidato.afp
        if candidato.prevision_salud: colaborador.sistema_salud = candidato.prevision_salud
        if candidato.isapre: colaborador.isapre = candidato.isapre
        colaborador.es_pensionado = candidato.es_pensionado
        if candidato.tipo_pension: colaborador.tipo_pension = candidato.tipo_pension
        colaborador.tiene_discapacidad = candidato.tiene_discapacidad
        if candidato.tipo_discapacidad: colaborador.tipo_discapacidad = candidato.tipo_discapacidad

        # EPP y Tallas
        if candidato.talla_ropa: colaborador.talla_ropa = candidato.talla_ropa
        if candidato.numero_calzado: colaborador.numero_calzado = candidato.numero_calzado

        # Contacto de Emergencia
        if candidato.contacto_emergencia_nombre: colaborador.contacto_emergencia_nombre = candidato.contacto_emergencia_nombre
        if candidato.contacto_emergencia_parentesco: colaborador.contacto_emergencia_parentesco = candidato.contacto_emergencia_parentesco
        if candidato.contacto_emergencia_telefono: colaborador.contacto_emergencia_telefono = candidato.contacto_emergencia_telefono

        # Datos Bancarios
        if candidato.banco: colaborador.banco = candidato.banco
        if candidato.tipo_cuenta: colaborador.tipo_cuenta = candidato.tipo_cuenta
        if candidato.numero_cuenta: colaborador.numero_cuenta = candidato.numero_cuenta
        from apps.administracion_finanzas.rrhh.cuenta_bancaria import BANCOS_SIN_CUENTA
        if candidato.banco in BANCOS_SIN_CUENTA:
            # Servipag no lleva cuenta: no conservar la cuenta de una temporada anterior
            colaborador.tipo_cuenta = None
            colaborador.numero_cuenta = None

        # Solicitud / Datos Organizacionales
        sol_ref = solicitud or candidato.solicitud_asociada
        if sol_ref:
            if sol_ref.cargo: colaborador.cargo = sol_ref.cargo
            if sol_ref.area: colaborador.area = sol_ref.area
            if sol_ref.seccion: colaborador.seccion = sol_ref.seccion
            if sol_ref.turno: colaborador.turno = sol_ref.turno
            # Tipo de contrato y centro de costo se traspasan siempre que la
            # solicitud los traiga. Antes no se copiaban y la ficha nacia sin
            # ellos, quedando fuera de los KPI de dotacion (obra o faena /
            # indefinido) hasta la siguiente carga masiva de fichas.
            if sol_ref.tipo_contrato: colaborador.tipo_contrato = sol_ref.tipo_contrato
            if sol_ref.centro_costo: colaborador.centro_costo = sol_ref.centro_costo
        if not colaborador.cargo and hasattr(candidato, 'experiencias') and candidato.experiencias.exists():
            colaborador.cargo = candidato.experiencias.first().nombre

        # Fijación de fecha de ingreso / contratación:
        # Si se especificó fecha_contratacion, se fija como fecha_ingreso.
        # En una recontratación o alta nueva sin fecha explícita, se toma la fecha
        # de necesidad o la fecha de hoy.
        if fecha_contratacion:
            if isinstance(fecha_contratacion, str):
                from datetime import datetime
                try:
                    colaborador.fecha_ingreso = datetime.strptime(fecha_contratacion.strip(), '%Y-%m-%d').date()
                except ValueError:
                    colaborador.fecha_ingreso = date.today()
            else:
                colaborador.fecha_ingreso = fecha_contratacion
        elif not colaborador.fecha_ingreso or es_recontratacion:
            if sol_ref and sol_ref.fecha_necesidad:
                colaborador.fecha_ingreso = sol_ref.fecha_necesidad
            else:
                colaborador.fecha_ingreso = date.today()

        # Determinar temporada efectiva de contratación
        sol_efectiva = solicitud or candidato.solicitud_asociada
        temp_efectiva = sol_efectiva.temporada if (sol_efectiva and sol_efectiva.temporada) else Temporada.objects.filter(es_vigente_defecto=True).first()
        colaborador.temporada = temp_efectiva

        foto_candidato = candidato.foto_selfie or candidato.foto_reconocimiento_facial or candidato.foto_cedula_frente
        if foto_candidato and getattr(foto_candidato, 'name', None):
            colaborador.foto = foto_candidato

        colaborador._skip_sync = True
        if commit:
            colaborador.save()

            # El finiquito deja constancia de su transición; la recontratación
            # tambien debe hacerlo, o el historial muestra una salida sin el
            # reingreso que la sigue.
            if es_recontratacion:
                colaborador.registrar_transicion_estado(
                    estado_previo,
                    f'Recontratación desde Reclutamiento ({temp_efectiva.nombre if temp_efectiva else "Temporada Activa"})',
                    usuario=usuario,
                    fecha_termino_previa=fecha_termino_previa if estado_previo == Colaborador.Estado.FINIQUITADO else None,
                )

        # Enriquecer cualquier campo pendiente adicional (región, sector, cargo estándar, etc.)
        from apps.administracion_finanzas.rrhh.services import enriquecer_colaborador_desde_candidato
        enriquecer_colaborador_desde_candidato(colaborador, guardar=commit)

        # Sincronizar ParticipacionTemporada en la campaña activa o de la solicitud
        if temp_efectiva:
            canal_ref = candidato.canal_origen
            canal_nom = canal_ref.nombre if canal_ref else (candidato.get_origen_postulacion_display() or candidato.origen_postulacion or '')
            part, _ = ParticipacionTemporada.objects.get_or_create(
                candidato=candidato,
                temporada=temp_efectiva,
                defaults={
                    'solicitud': sol_efectiva,
                    'origen_postulacion': candidato.origen_postulacion or 'WEB',
                    'canal_origen': candidato.canal_origen,
                    'snapshot_comuna': candidato.comuna or '',
                    'snapshot_sexo': candidato.sexo or '',
                    'snapshot_edad_al_postular': candidato.edad,
                    'snapshot_canal_nombre': canal_nom,
                }
            )
            part.solicitud = sol_efectiva
            part.estado_proceso = 'CONTRATADO'
            part.fecha_contratacion = getattr(colaborador, 'fecha_ingreso', None) or date.today()
            part.es_recontratacion = es_recontratacion or ParticipacionTemporada.objects.filter(candidato=candidato).exclude(temporada=temp_efectiva).exists()
            if not part.snapshot_canal_nombre:
                part.snapshot_canal_nombre = canal_nom
            part.save()

    return colaborador


# Relaciones de la ficha que delatan que la persona efectivamente trabajo o
# tiene historia laboral. Si alguna tiene registros, la contratacion no se
# anula: corresponde un finiquito.
_RELACIONES_QUE_IMPIDEN_ANULAR = {
    'historial_estados': 'historial de estados (finiquitos o recontrataciones previas)',
    'modificaciones_laborales': 'modificaciones laborales',
    'registros_asistencia': 'registros de asistencia',
    'marcajes': 'marcajes',
    'permisos_salida': 'permisos de salida',
    'anomalias': 'anomalias de asistencia',
    'detalles_casino': 'consumos de casino',
    'perfiles_como_jefatura': 'jefaturas asignadas',
    'announcement_evaluation_submissions': 'evaluaciones',
    'evaluation_task_submissions': 'evaluaciones',
}


def validar_anulacion_contratacion(colaborador):
    """
    Revisa si la contratacion de una ficha puede anularse y devuelve el
    candidato de Reclutamiento que la origino.

    Solo se anula una contratacion que nunca se concreto: ficha VIGENTE, creada
    desde Reclutamiento, sin rol privado y sin ningun registro que muestre que la
    persona trabajo o tuvo una ficha anterior. Lanza ValueError con el motivo
    si no corresponde.
    """
    if colaborador.rol_privado:
        raise ValueError('Es rol privado: no se modifica.')
    if colaborador.estado != Colaborador.Estado.VIGENTE:
        raise ValueError(f'La ficha está {colaborador.estado}: solo se anula una contratación vigente.')

    impedimentos = []
    for accesor, descripcion in _RELACIONES_QUE_IMPIDEN_ANULAR.items():
        relacion = getattr(colaborador, accesor, None)
        if relacion is not None and relacion.exists() and descripcion not in impedimentos:
            impedimentos.append(descripcion)
    if impedimentos:
        raise ValueError('Tiene ' + ', '.join(impedimentos) + ': corresponde finiquitar, no anular.')

    candidato = (
        Candidato.objects.filter(rut__in=rut_variantes(colaborador.rut), estado='CONTRATADO')
        .order_by('-id')
        .first()
    )
    if candidato is None:
        raise ValueError('No tiene una contratación registrada en Reclutamiento.')

    otras_contrataciones = ParticipacionTemporada.objects.filter(
        candidato=candidato, estado_proceso__in=('CONTRATADO', 'FINIQUITADO')
    )
    if colaborador.temporada_id:
        otras_contrataciones = otras_contrataciones.exclude(temporada_id=colaborador.temporada_id)
    if otras_contrataciones.exists() or ParticipacionTemporada.objects.filter(candidato=candidato, es_recontratacion=True).exists():
        raise ValueError('Es una recontratación: tiene historia laboral previa y corresponde finiquitar.')

    return candidato


def anular_contratacion(colaborador, usuario=None, motivo=''):
    """
    Revierte una contratacion que nunca se concreto (la persona no se presento
    o no llego a firmar), dejando todo como si no se hubiera contratado:

    - La ficha de Dotacion se elimina: fue creada por esta contratacion y no
      tiene historia (lo garantiza `validar_anulacion_contratacion`).
    - El candidato vuelve a postulante y su participacion en la temporada queda
      como NO_CONTRATADO, por lo que deja de contar en contrataciones y en
      finiquitos.
    - Si la solicitud ya estaba cerrada, su foto pasa a NO_CONTRATADO.
    - Se desactiva la cuenta de intranet asociada al RUT.
    - Queda una observacion en el historial del candidato.
    """
    from django.db import transaction
    from apps.administracion_finanzas.rrhh.access_accounts import desactivar_acceso_por_rut
    from .models import EventoCandidato, FotoSolicitud

    candidato = validar_anulacion_contratacion(colaborador)
    motivo = (motivo or '').strip() or 'Contratación anulada: la persona no se concretó como trabajador.'
    variantes = list(rut_variantes(colaborador.rut))
    rut = colaborador.rut
    fecha_ingreso = colaborador.fecha_ingreso

    with transaction.atomic():
        participaciones = ParticipacionTemporada.objects.filter(
            candidato=candidato, estado_proceso__in=('CONTRATADO', 'FINIQUITADO')
        )
        if colaborador.temporada_id:
            participaciones = participaciones.filter(temporada_id=colaborador.temporada_id)
        solicitudes_ids = set()
        for part in participaciones:
            if part.solicitud_id:
                solicitudes_ids.add(part.solicitud_id)
            part.estado_proceso = 'NO_CONTRATADO'
            part.fecha_contratacion = None
            part.fecha_termino = None
            part.motivo_termino = 'Contratación anulada'
            part.save(update_fields=['estado_proceso', 'fecha_contratacion', 'fecha_termino', 'motivo_termino', 'fecha_actualizacion'])
        if candidato.solicitud_asociada_id:
            solicitudes_ids.add(candidato.solicitud_asociada_id)

        FotoSolicitud.objects.filter(
            solicitud_id__in=solicitudes_ids, rut__in=variantes, estado_final='CONTRATADO'
        ).update(estado_final='NO_CONTRATADO')

        candidato.estado = 'NUEVO'
        candidato.estado_ficha = 'POSTULANTE'
        candidato.save(update_fields=['estado', 'estado_ficha'])

        EventoCandidato.objects.create(
            candidato=candidato,
            rut=candidato.rut or '',
            tipo_evento='OBSERVACION',
            titulo='Contratación anulada',
            descripcion=(
                f'{motivo} Ingreso registrado: '
                f'{fecha_ingreso.strftime("%d-%m-%Y") if fecha_ingreso else "sin fecha"}. '
                'Se eliminó la ficha de Dotación y la persona vuelve a postulante.'
            ),
            creado_por=usuario,
        )

        colaborador.delete()
        desactivar_acceso_por_rut(rut)

    return candidato


def obtener_metricas_base_general(temporada_id=None):
    """
    Entrega el conteo detallado de fichas que conviven en la Base General
    diferenciando postulantes activos, ex colaboradores, no recomendables y descartados,
    acotado a la campaña o temporada activa correspondiente.
    """
    base = Candidato.objects.filter(solicitud_asociada__isnull=True).exclude(estado='CONTRATADO')
    if temporada_id and str(temporada_id) != 'todas' and str(temporada_id).isdigit():
        base = base.filter(participaciones_temporada__temporada_id=int(temporada_id))

    # Base activa (excluyendo descartados) para Todos en Base
    base_activa = base.exclude(estado='DESCARTADO')
    total = base_activa.count()

    postulantes = base_activa.filter(
        recomendable=True
    ).filter(
        Q(estado_ficha__iexact='POSTULANTE') | (Q(estado_ficha__isnull=True) & ~Q(origen_postulacion='FINIQUITADO'))
    ).count()

    finiquitados = base_activa.filter(
        recomendable=True
    ).filter(
        Q(estado_ficha__iexact='FINIQUITADO') | (Q(estado_ficha__isnull=True) & Q(origen_postulacion='FINIQUITADO'))
    ).count()

    bloqueados = base_activa.filter(recomendable=False).count()
    descartados = base.filter(estado='DESCARTADO').count()

    return {
        'total': total,
        'postulantes': postulantes,
        'finiquitados': finiquitados,
        'ex_colaboradores': finiquitados,
        'bloqueados': bloqueados,
        'descartados': descartados,
    }


def obtener_kpis_captura(fecha_desde=None, fecha_hasta=None, canal_id=None, experiencia_id=None, temporada_id=None):
    """
    Genera el conjunto completo de métricas y datos analíticos para los gráficos
    de captación de postulantes:
    - Resumen general / KPIs clave (total captados, canal líder, comuna líder, oficio más demandado)
    - Captación por canal y punto de inscripción (OrigenInscripcionCatalogo + Vías generales)
    - Serie temporal de captación (inscripciones por día / semana con eje continuo)
    - Ranking de oficios / experiencias laborales declaradas
    - Distribución geográfica (comunas)
    - Preferencia de turno (mañana, tarde/noche, indiferente)
    - Distribución demográfica (rango etario, género)
    - Distribución por estado de ficha
    """
    from datetime import datetime, date, timedelta
    from django.db.models import Count, Q

    qs = Candidato.objects.all()

    # Filtro por temporada
    if temporada_id:
        qs = qs.filter(
            Q(participaciones_temporada__temporada_id=temporada_id)
            | Q(solicitud_asociada__temporada_id=temporada_id)
        ).distinct()

    # Filtro por rango de fechas
    if fecha_desde:
        if isinstance(fecha_desde, str):
            try:
                fecha_desde = datetime.strptime(fecha_desde.strip(), '%Y-%m-%d').date()
            except ValueError:
                fecha_desde = None
        if fecha_desde:
            qs = qs.filter(fecha_postulacion__date__gte=fecha_desde)

    if fecha_hasta:
        if isinstance(fecha_hasta, str):
            try:
                fecha_hasta = datetime.strptime(fecha_hasta.strip(), '%Y-%m-%d').date()
            except ValueError:
                fecha_hasta = None
        if fecha_hasta:
            qs = qs.filter(fecha_postulacion__date__lte=fecha_hasta)

    # Filtro por canal o punto de captación
    if canal_id:
        canal_id_str = str(canal_id).strip()
        if canal_id_str.startswith('CANAL_'):
            qs = qs.filter(canal_origen_id=canal_id_str[6:])
        elif canal_id_str.isdigit():
            qs = qs.filter(canal_origen_id=canal_id_str)
        elif canal_id_str in dict(Candidato.ORIGEN_OPCIONES):
            qs = qs.filter(origen_postulacion=canal_id_str)

    # Filtro por oficio o experiencia
    if experiencia_id:
        qs = qs.filter(experiencias__id=experiencia_id)

    total_captados = qs.count()

    # 1. Canales y Puntos de Captación
    # Combina puntos de captación presencial/manual con vías generales
    # Mantiene el volumen real/bruto captado por canal y calcula el desglose de estado actual
    cond_contratado = Q(estado='CONTRATADO')
    cond_en_proceso = Q(solicitud_asociada__isnull=False, recomendable=True) & ~Q(estado='CONTRATADO')
    cond_disponible = Q(solicitud_asociada__isnull=True, recomendable=True) & ~Q(estado='CONTRATADO')
    cond_bloqueado = Q(recomendable=False)

    canales_metricas = {}
    puntos_qs = qs.filter(canal_origen__isnull=False).values('canal_origen__nombre').annotate(
        total=Count('id'),
        contratados=Count('id', filter=cond_contratado),
        en_proceso=Count('id', filter=cond_en_proceso),
        disponibles=Count('id', filter=cond_disponible),
        bloqueados=Count('id', filter=cond_bloqueado),
    ).order_by('-total')
    for p in puntos_qs:
        nom = (p['canal_origen__nombre'] or 'Punto sin nombre').strip().upper()
        if nom not in canales_metricas:
            canales_metricas[nom] = {'total': 0, 'contratados': 0, 'en_proceso': 0, 'disponibles': 0, 'bloqueados': 0}
        canales_metricas[nom]['total'] += p['total']
        canales_metricas[nom]['contratados'] += p['contratados']
        canales_metricas[nom]['en_proceso'] += p['en_proceso']
        canales_metricas[nom]['disponibles'] += p['disponibles']
        canales_metricas[nom]['bloqueados'] += p['bloqueados']

    vias_qs = qs.filter(canal_origen__isnull=True).values('origen_postulacion').annotate(
        total=Count('id'),
        contratados=Count('id', filter=cond_contratado),
        en_proceso=Count('id', filter=cond_en_proceso),
        disponibles=Count('id', filter=cond_disponible),
        bloqueados=Count('id', filter=cond_bloqueado),
    ).order_by('-total')
    origenes_dict = {
        'WEB': 'PORTAL WEB',
        'FINIQUITADO': 'EX COLABORADOR',
        'BOT': 'BOT WHATSAPP',
        'TELEFONO': 'LLAMADO TELEFÓNICO',
        'MANUAL': 'CONTROL DE ACCESO',
        'MASIVA': 'SOLICITUD DE INGRESO',
        'RUTS': 'SOLICITUD DE INGRESO',
    }
    for v in vias_qs:
        nom = origenes_dict.get(v['origen_postulacion']) or dict(Candidato.ORIGEN_OPCIONES).get(v['origen_postulacion'], v['origen_postulacion'])
        nom = str(nom or 'DIRECTO / NO ESPECIFICADO').strip().upper()
        if nom not in canales_metricas:
            canales_metricas[nom] = {'total': 0, 'contratados': 0, 'en_proceso': 0, 'disponibles': 0, 'bloqueados': 0}
        canales_metricas[nom]['total'] += v['total']
        canales_metricas[nom]['contratados'] += v['contratados']
        canales_metricas[nom]['en_proceso'] += v['en_proceso']
        canales_metricas[nom]['disponibles'] += v['disponibles']
        canales_metricas[nom]['bloqueados'] += v['bloqueados']

    # Ordenar canales por volumen descendente
    canales_ordenados = sorted(canales_metricas.items(), key=lambda x: x[1]['total'], reverse=True)
    canales_labels = [c[0] for c in canales_ordenados]
    canales_values = [c[1]['total'] for c in canales_ordenados]

    conversion_contratados = [c[1]['contratados'] for c in canales_ordenados]
    conversion_en_proceso = [c[1]['en_proceso'] for c in canales_ordenados]
    conversion_disponibles = [c[1]['disponibles'] for c in canales_ordenados]
    conversion_bloqueados = [c[1]['bloqueados'] for c in canales_ordenados]
    conversion_tasas = [
        round((c[1]['contratados'] / c[1]['total'] * 100), 1) if c[1]['total'] > 0 else 0
        for c in canales_ordenados
    ]

    canal_lider = canales_labels[0] if canales_labels else 'Sin datos'
    canal_lider_pct = round((canales_values[0] / total_captados * 100)) if total_captados > 0 and canales_values else 0

    # 2. Evolución Temporal de Inscripciones (con eje temporal continuo sin saltos)
    fechas_dict = {}
    for f in qs.filter(fecha_postulacion__isnull=False).values_list('fecha_postulacion__date', flat=True):
        if not f:
            continue
        if isinstance(f, str):
            try:
                f = datetime.strptime(f[:10], '%Y-%m-%d').date()
            except Exception:
                continue
        elif isinstance(f, datetime):
            f = f.date()
        fechas_dict[f] = fechas_dict.get(f, 0) + 1

    if fechas_dict:
        f_min = min(fechas_dict.keys())
        f_max = max(fechas_dict.keys())
        dias_rango = (f_max - f_min).days

        if dias_rango <= 120:
            tendencia_labels = []
            tendencia_values = []
            curr = f_min
            while curr <= f_max:
                tendencia_labels.append(curr.strftime('%d/%m/%Y'))
                tendencia_values.append(fechas_dict.get(curr, 0))
                curr += timedelta(days=1)
        else:
            semanas_dict = {}
            for d, cant in fechas_dict.items():
                semana_ini = d - timedelta(days=d.weekday())
                semanas_dict[semana_ini] = semanas_dict.get(semana_ini, 0) + cant
            tendencia_labels = [s.strftime('%d/%m/%Y') for s in sorted(semanas_dict.keys())]
            tendencia_values = [semanas_dict[s] for s in sorted(semanas_dict.keys())]
    else:
        tendencia_labels = []
        tendencia_values = []

    # 3. Top Oficios y Habilidades
    oficios_qs = qs.filter(experiencias__isnull=False).values('experiencias__nombre').annotate(total=Count('id')).order_by('-total')[:10]
    oficios_labels = [str(o['experiencias__nombre'] or '').strip() for o in oficios_qs]
    oficios_values = [o['total'] for o in oficios_qs]
    oficio_lider = oficios_labels[0] if oficios_labels else 'Sin datos'
    oficio_lider_count = oficios_values[0] if oficios_values else 0

    # 4. Distribución Geográfica (Comunas)
    comunas_qs = qs.exclude(comuna__isnull=True).exclude(comuna='').values('comuna').annotate(total=Count('id')).order_by('-total')[:10]
    comunas_labels = [str(c['comuna'] or '').strip().title() for c in comunas_qs]
    comunas_values = [c['total'] for c in comunas_qs]
    comuna_lider = comunas_labels[0] if comunas_labels else 'Sin datos'
    comuna_lider_pct = round((comunas_values[0] / total_captados * 100)) if total_captados > 0 and comunas_values else 0

    # 5. Preferencia de Turno
    turnos_dict = {
        'MANANA': 'Mañana',
        'TARDE_NOCHE': 'Tarde / Noche',
        'INDIFERENTE': 'Indiferente',
    }
    turnos_qs = qs.values('preferencia_turno').annotate(total=Count('id')).order_by('-total')
    turnos_labels = []
    turnos_values = []
    for t in turnos_qs:
        cod = t['preferencia_turno'] or 'INDIFERENTE'
        turnos_labels.append(turnos_dict.get(cod, cod))
        turnos_values.append(t['total'])

    # 6. Distribución por Estado Global de Ficha
    # Postulante, Finiquitado, Candidato, Vigente, Bloqueado
    base_estado = qs
    total_bloqueados = base_estado.filter(recomendable=False).count()
    total_vigentes = base_estado.filter(estado='CONTRATADO').count()
    total_candidatos = base_estado.filter(solicitud_asociada__isnull=False, recomendable=True).exclude(estado='CONTRATADO').count()
    total_finiquitados = base_estado.filter(
        solicitud_asociada__isnull=True,
        recomendable=True,
    ).filter(
        Q(estado_ficha__iexact='FINIQUITADO') | (Q(estado_ficha__isnull=True) & Q(origen_postulacion='FINIQUITADO'))
    ).exclude(estado='CONTRATADO').count()

    total_postulantes = base_estado.filter(
        solicitud_asociada__isnull=True,
        recomendable=True,
    ).filter(
        Q(estado_ficha__iexact='POSTULANTE') | (Q(estado_ficha__isnull=True) & ~Q(origen_postulacion='FINIQUITADO'))
    ).exclude(estado='CONTRATADO').count()

    estados_labels = ['Postulantes Disponibles', 'Ex Colaboradores Finiquitados', 'Candidatos en Solicitud', 'Fichas Vigentes', 'No Recomendables']
    estados_values = [total_postulantes, total_finiquitados, total_candidatos, total_vigentes, total_bloqueados]

    return {
        'total_captados': total_captados,
        'canal_lider': canal_lider,
        'canal_lider_pct': canal_lider_pct,
        'comuna_lider': comuna_lider,
        'comuna_lider_pct': comuna_lider_pct,
        'oficio_lider': oficio_lider,
        'oficio_lider_count': oficio_lider_count,
        'total_postulantes': total_postulantes,
        'total_finiquitados': total_finiquitados,
        'total_bloqueados': total_bloqueados,
        'total_base_general': total_postulantes + total_finiquitados + total_bloqueados,
        'total_vigentes': total_vigentes,
        'total_candidatos': total_candidatos,
        'tasa_conversion_global': round((total_vigentes / total_captados * 100), 1) if total_captados > 0 else 0,
        'canales': {
            'labels': canales_labels,
            'values': canales_values,
        },
        'conversion_canales': {
            'labels': canales_labels,
            'contratados': conversion_contratados,
            'en_proceso': conversion_en_proceso,
            'disponibles': conversion_disponibles,
            'bloqueados': conversion_bloqueados,
            'tasas': conversion_tasas,
        },
        'tendencia': {
            'labels': tendencia_labels,
            'values': tendencia_values,
        },
        'oficios': {
            'labels': oficios_labels,
            'values': oficios_values,
        },
        'comunas': {
            'labels': comunas_labels,
            'values': comunas_values,
        },
        'turnos': {
            'labels': turnos_labels,
            'values': turnos_values,
        },
        'estados': {
            'labels': estados_labels,
            'values': estados_values,
        },
    }


# ==========================================
# Gestión de Temporadas, Participación y Anonimización Legal
# ==========================================

def registrar_participacion_temporada(candidato, temporada=None, solicitud=None, origen='WEB', canal=None, estado_proceso='POSTULANTE', fue_llamado=None, confirmo_asistencia=None, se_presento=None):
    """
    Crea o actualiza el registro de participación de un candidato en una temporada específica.
    Calcula automáticamente si la persona es recontratación / participante recurrente
    y preserva un snapshot demográfico para garantizar que los KPIs sobrevivan
    incluso si la persona es anonimizada posteriormente conforme a la Ley N° 21.719.
    """
    if not temporada:
        if solicitud and solicitud.temporada:
            temporada = solicitud.temporada
        else:
            temporada = Temporada.objects.filter(es_vigente_defecto=True).first()

    if not temporada:
        return None

    es_recurrente = ParticipacionTemporada.objects.filter(candidato=candidato).exclude(temporada=temporada).exists()
    if not es_recurrente:
        # Verificar si en Dotación ya fue colaborador previo
        variantes = rut_variantes(candidato.rut)
        es_recurrente = Colaborador.objects.filter(rut__in=variantes).exists()

    defaults_data = {
        'solicitud': solicitud,
        'origen_postulacion': origen or 'WEB',
        'canal_origen': canal or candidato.canal_origen,
        'estado_proceso': estado_proceso,
        'es_recontratacion': es_recurrente,
        'snapshot_comuna': candidato.comuna or '',
        'snapshot_sexo': candidato.sexo or '',
        'snapshot_edad_al_postular': candidato.edad,
        'snapshot_canal_nombre': (canal.nombre if canal else (candidato.canal_origen.nombre if candidato.canal_origen else (candidato.get_origen_postulacion_display() or origen or ''))),
    }
    if fue_llamado is not None:
        defaults_data['fue_llamado'] = fue_llamado
    elif candidato.fue_llamado:
        defaults_data['fue_llamado'] = True

    if confirmo_asistencia is not None:
        defaults_data['confirmo_asistencia'] = confirmo_asistencia
    elif candidato.confirmo_asistencia:
        defaults_data['confirmo_asistencia'] = True

    if se_presento is not None:
        defaults_data['se_presento'] = se_presento
    elif candidato.se_presento:
        defaults_data['se_presento'] = True

    part, created = ParticipacionTemporada.objects.get_or_create(
        candidato=candidato,
        temporada=temporada,
        defaults=defaults_data
    )
    if not created:
        if solicitud and not part.solicitud:
            part.solicitud = solicitud
        if canal and not part.canal_origen:
            part.canal_origen = canal
        if estado_proceso and estado_proceso != 'POSTULANTE':
            part.estado_proceso = estado_proceso
        if fue_llamado is not None:
            part.fue_llamado = fue_llamado
        if confirmo_asistencia is not None:
            part.confirmo_asistencia = confirmo_asistencia
        if se_presento is not None:
            part.se_presento = se_presento
        if not part.snapshot_comuna and candidato.comuna:
            part.snapshot_comuna = candidato.comuna
        if not part.snapshot_sexo and candidato.sexo:
            part.snapshot_sexo = candidato.sexo
        if not part.snapshot_edad_al_postular and candidato.edad:
            part.snapshot_edad_al_postular = candidato.edad
        if not part.snapshot_canal_nombre:
            canal_ref = canal or part.canal_origen or candidato.canal_origen
            if canal_ref:
                part.snapshot_canal_nombre = canal_ref.nombre
            elif part.origen_postulacion:
                part.snapshot_canal_nombre = part.get_origen_postulacion_display() or ''
        part.save()

    return part


def anonimizar_postulantes_no_contratados(dias_antiguedad=None, temporada=None, dry_run=False):
    """
    Cumplimiento estricto de la Ley N° 21.719 de Protección de Datos Personales.
    Anonimiza y disocia de forma irreversible los datos identificatorios (PII) de aquellos
    postulantes que nunca fueron contratados y cuyo plazo de conservación ha vencido,
    preservando intactas todas las variables estadísticas, demográficas y de embudo
    para que los dashboards históricos y KPIs de temporadas no sufran ninguna alteración.
    """
    import os
    from datetime import date, timedelta
    from django.db import transaction
    from .models import ConfiguracionGeneralReclutamiento

    config = ConfiguracionGeneralReclutamiento.get_solo()
    dias = dias_antiguedad if dias_antiguedad is not None else config.dias_retencion_postulantes
    fecha_limite = date.today() - timedelta(days=dias)

    # Identificar candidatos elegibles para anonimización:
    # 1. No deben estar vigentes ni haber sido contratados nunca en Dotación (Colaborador)
    # 2. No deben tener participaciones con estado_proceso == 'CONTRATADO'
    # 3. No deben estar ya anonimizados
    # 4. Deben haber postulado antes de la fecha límite (o pertenecer a una temporada finalizada)
    qs = Candidato.objects.exclude(estado_ficha__in=['VIGENTE', 'ANONIMIZADO']).exclude(estado='CONTRATADO')
    # Excluir a cualquiera que figure en Dotación como Colaborador
    ruts_contratados = set(Colaborador.objects.values_list('rut', flat=True))

    if temporada:
        qs_base = Candidato.objects.filter(participaciones_temporada__temporada=temporada).distinct()
    else:
        qs_base = Candidato.objects.filter(fecha_postulacion__date__lte=fecha_limite).distinct()

    total_evaluados = qs_base.count()
    candidatos_a_anonimizar = []
    ignorados_por_contrato = 0

    for cand in qs_base:
        if cand.estado_ficha == 'ANONIMIZADO':
            continue
        if cand.estado_ficha == 'VIGENTE' or cand.estado == 'CONTRATADO':
            ignorados_por_contrato += 1
            continue
        variantes = rut_variantes(cand.rut)
        if any(v in ruts_contratados for v in variantes):
            ignorados_por_contrato += 1
            continue
        if cand.participaciones_temporada.filter(estado_proceso='CONTRATADO').exists():
            ignorados_por_contrato += 1
            continue
        candidatos_a_anonimizar.append(cand)

    if dry_run:
        return {
            'total_candidatos_evaluados': total_evaluados,
            'total_anonimizados': len(candidatos_a_anonimizar),
            'total_elegibles': len(candidatos_a_anonimizar),
            'ignorados_por_contrato': ignorados_por_contrato,
            'fotos_eliminadas': 0,
            'dias_retencion': dias,
            'fecha_limite': fecha_limite.strftime('%Y-%m-%d'),
            'dry_run': True,
        }

    anonimizados_count = 0
    archivos_eliminados = 0

    with transaction.atomic():
        for cand in candidatos_a_anonimizar:
            # 1. Guardar snapshots estadísticos en sus participaciones antes de disociar
            edad = cand.edad
            for part in cand.participaciones_temporada.all():
                if not part.snapshot_comuna:
                    part.snapshot_comuna = cand.comuna or ''
                if not part.snapshot_sexo:
                    part.snapshot_sexo = cand.sexo or ''
                if not part.snapshot_edad_al_postular and edad:
                    part.snapshot_edad_al_postular = edad
                if not part.snapshot_canal_nombre:
                    if part.canal_origen:
                        part.snapshot_canal_nombre = part.canal_origen.nombre
                    elif part.origen_postulacion:
                        part.snapshot_canal_nombre = part.get_origen_postulacion_display() or ''
                part.es_anonimizado = True
                part.save()

            # 2. Borrar físicamente archivos multimedia
            for campo_foto in ['foto_cedula_frente', 'foto_cedula_dorso', 'foto_selfie', 'foto_reconocimiento_facial']:
                archivo = getattr(cand, campo_foto, None)
                if archivo and getattr(archivo, 'name', None):
                    try:
                        if os.path.isfile(archivo.path):
                            os.remove(archivo.path)
                            archivos_eliminados += 1
                    except Exception:
                        pass
                    setattr(cand, campo_foto, None)

            # 3. Disociar PII (manteniendo comuna, sexo, fecha_nacimiento para demografía agregada)
            rut_token = f"ANON-{cand.id:06X}"[:12]
            cand.rut = rut_token
            cand.nombres = "[ANONIMIZADO]"
            cand.primer_apellido = "[ANONIMIZADO]"
            cand.segundo_apellido = "[ANONIMIZADO]"
            cand.nombre_completo = "[ANONIMIZADO]"
            cand.telefono = ""
            cand.email = ""
            cand.direccion = ""
            cand.numero = ""
            cand.sector = ""
            cand.contacto_emergencia_nombre = ""
            cand.contacto_emergencia_parentesco = ""
            cand.contacto_emergencia_telefono = ""
            cand.numero_cuenta = ""
            cand.banco = None
            cand.tipo_cuenta = None
            cand.solicitud_asociada = None
            cand.estado_ficha = 'ANONIMIZADO'
            cand.save()
            anonimizados_count += 1

    return {
        'total_candidatos_evaluados': total_evaluados,
        'total_anonimizados': anonimizados_count,
        'ignorados_por_contrato': ignorados_por_contrato,
        'fotos_eliminadas': archivos_eliminados,
        'dias_retencion': dias,
        'dry_run': False,
    }


def obtener_kpis_temporada(temporada_id=None):
    """
    Calcula el conjunto completo de KPIs analíticos y ejecutivos para una temporada específica:
    - Resumen numérico: Total postulantes, citados, confirmados, asistentes, contratados, tasa de conversión
    - Cumplimiento de dotación: Cupos solicitados vs contratados
    - Tasa de recontratación / fidelización: colaboradores recurrentes de temporadas previas vs nuevos
    - Efectividad de canales de captación (orígenes)
    - Demografía de la temporada: comunas de procedencia, rangos etarios, género
    - Embudo de conversión (Funnel): Postulantes -> Citados -> Confirmados -> Asistentes -> Contratados
    - Tendencia temporal de captación y contratación
    """
    from datetime import date
    from django.db.models import Sum

    if not temporada_id:
        temp = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.order_by('-fecha_inicio').first()
        if not temp:
            return None
        temporada_id = temp.id
    else:
        temp = Temporada.objects.filter(id=temporada_id).first()
        if not temp:
            return None

    participaciones = ParticipacionTemporada.objects.filter(temporada=temp).select_related('candidato', 'canal_origen', 'solicitud')
    solicitudes = SolicitudDotacion.objects.filter(temporada=temp)

    # Garantizar que todos los candidatos asignados a solicitudes de esta temporada tengan su participación
    ids_existentes = set(participaciones.values_list('candidato_id', flat=True))
    candidatos_faltantes = Candidato.objects.filter(
        solicitud_asociada__temporada=temp
    ).exclude(id__in=ids_existentes).select_related('solicitud_asociada')

    if candidatos_faltantes.exists():
        for cand in candidatos_faltantes:
            registrar_participacion_temporada(
                candidato=cand,
                temporada=temp,
                solicitud=cand.solicitud_asociada,
                origen='RECONVOCATORIA_INTERNA',
                estado_proceso='CONTRATADO' if cand.estado == 'CONTRATADO' else 'POSTULANTE',
                fue_llamado=cand.fue_llamado,
                confirmo_asistencia=cand.confirmo_asistencia,
                se_presento=cand.se_presento,
            )
        participaciones = ParticipacionTemporada.objects.filter(temporada=temp).select_related('candidato', 'canal_origen', 'solicitud')

    cond_contratado = Q(estado_proceso__in=['CONTRATADO', 'FINIQUITADO']) | Q(fecha_contratacion__isnull=False)

    total_postulantes = participaciones.count()
    total_llamados = participaciones.filter(
        Q(fue_llamado=True)
        | Q(candidato__fue_llamado=True)
        | Q(estado_proceso__in=['CITADO', 'CONFIRMADO', 'ASISTIO', 'CONTRATADO', 'FINIQUITADO'])
        | Q(fecha_contratacion__isnull=False)
    ).count()
    total_confirmados = participaciones.filter(
        Q(confirmo_asistencia=True)
        | Q(candidato__confirmo_asistencia=True)
        | Q(estado_proceso__in=['CONFIRMADO', 'ASISTIO', 'CONTRATADO', 'FINIQUITADO'])
        | Q(fecha_contratacion__isnull=False)
    ).count()
    total_asistentes = participaciones.filter(
        Q(se_presento=True)
        | Q(candidato__se_presento=True)
        | Q(estado_proceso__in=['ASISTIO', 'CONTRATADO', 'FINIQUITADO'])
        | Q(fecha_contratacion__isnull=False)
    ).count()
    total_contratados = participaciones.filter(cond_contratado).count()
    total_descartados = participaciones.filter(estado_proceso__in=['DESCARTADO', 'NO_CONTRATADO']).count()

    # Meta real: el requerido real de cada cargo o, si no se informó, su cupo.
    cupos_solicitados = solicitudes.aggregate(
        total=Sum(Coalesce('cantidad_requerida', 'cantidad'))
    )['total'] or 0
    pct_cumplimiento = min(100, round((total_contratados / cupos_solicitados * 100))) if cupos_solicitados > 0 else 0

    recontratados = participaciones.filter(cond_contratado, es_recontratacion=True).count()
    nuevos_contratados = max(0, total_contratados - recontratados)
    tasa_recontratacion = round((recontratados / total_contratados * 100)) if total_contratados > 0 else 0

    pct_contactados = round((total_llamados / total_postulantes * 100)) if total_postulantes else 0
    pct_confirmados = round((total_confirmados / total_llamados * 100)) if total_llamados else 0
    pct_asistencia = round((total_asistentes / total_confirmados * 100)) if total_confirmados else 0
    pct_contratados = round((total_contratados / total_asistentes * 100)) if total_asistentes else 0

    # 1. Efectividad de Canales
    canales_agrupados = {}
    for p in participaciones:
        if p.snapshot_canal_nombre:
            nom = p.snapshot_canal_nombre.strip().upper()
        elif p.canal_origen:
            nom = p.canal_origen.nombre.strip().upper()
        else:
            nom = p.get_origen_postulacion_display().upper()
        if nom not in canales_agrupados:
            canales_agrupados[nom] = {'postulantes': 0, 'contratados': 0}
        canales_agrupados[nom]['postulantes'] += 1
        es_contratado = (p.estado_proceso in ['CONTRATADO', 'FINIQUITADO'] or p.fecha_contratacion is not None)
        if es_contratado:
            canales_agrupados[nom]['contratados'] += 1

    canales_ordenados = sorted(canales_agrupados.items(), key=lambda x: x[1]['postulantes'], reverse=True)
    canales_labels = [c[0] for c in canales_ordenados]
    canales_postulantes = [c[1]['postulantes'] for c in canales_ordenados]
    canales_contratados = [c[1]['contratados'] for c in canales_ordenados]
    canales_lista_chart = [{'canal': c[0], 'total': c[1]['postulantes']} for c in canales_ordenados]

    # 2. Distribución Comunas (usando snapshot_comuna o candidato.comuna)
    comunas_agrupadas = {}
    for p in participaciones:
        comuna = p.snapshot_comuna or (p.candidato.comuna if p.candidato else '') or 'NO INFORMADA'
        comuna = comuna.strip().upper()
        comunas_agrupadas[comuna] = comunas_agrupadas.get(comuna, 0) + 1

    comunas_ordenadas = sorted(comunas_agrupadas.items(), key=lambda x: x[1], reverse=True)[:8]
    comunas_labels = [c[0] for c in comunas_ordenadas]
    comunas_values = [c[1] for c in comunas_ordenadas]
    comunas_lista_chart = [{'comuna': c[0], 'total': c[1]} for c in comunas_ordenadas]

    # 3. Demografía (Género y Rango Etario)
    generos = {'MASCULINO': 0, 'FEMENINO': 0, 'OTRO': 0}
    rangos_edad = {'18-25': 0, '26-35': 0, '36-45': 0, '46-55': 0, '56+': 0}

    for p in participaciones:
        sexo = p.snapshot_sexo or (p.candidato.sexo if p.candidato else '')
        if sexo in generos:
            generos[sexo] += 1
        elif sexo:
            generos['OTRO'] += 1

        edad = p.snapshot_edad_al_postular or (p.candidato.edad if p.candidato else None)
        if edad is not None:
            if 18 <= edad <= 25:
                rangos_edad['18-25'] += 1
            elif 26 <= edad <= 35:
                rangos_edad['26-35'] += 1
            elif 36 <= edad <= 45:
                rangos_edad['36-45'] += 1
            elif 46 <= edad <= 55:
                rangos_edad['46-55'] += 1
            elif edad >= 56:
                rangos_edad['56+'] += 1

    # 4. Desglose por Faenas
    faenas_agrupadas = {}
    for f_obj in temp.faenas.filter(activo=True).order_by('orden', 'nombre'):
        faenas_agrupadas[f_obj.nombre] = {'nombre': f_obj.nombre, 'postulantes': 0, 'contratados': 0}

    for p in participaciones:
        faena_nom = 'PACKING CENTRAL'
        if p.solicitud and p.solicitud.faena:
            faena_nom = p.solicitud.faena.nombre.strip().upper()
        if faena_nom not in faenas_agrupadas:
            faenas_agrupadas[faena_nom] = {'nombre': faena_nom, 'postulantes': 0, 'contratados': 0}
        faenas_agrupadas[faena_nom]['postulantes'] += 1
        es_contratado = (p.estado_proceso in ['CONTRATADO', 'FINIQUITADO'] or p.fecha_contratacion is not None)
        if es_contratado:
            faenas_agrupadas[faena_nom]['contratados'] += 1
    faenas_list = list(faenas_agrupadas.values())

    # 5. Detalle de Candidatos por Solicitud
    detalle_solicitudes = []
    for sol in solicitudes.select_related('faena'):
        parts_sol = participaciones.filter(solicitud=sol)
        c_count = parts_sol.count()
        hired_count = parts_sol.filter(cond_contratado).count()
        detalle_solicitudes.append({
            'id': sol.id,
            'cargo': sol.cargo,
            'area': sol.area,
            'seccion': sol.seccion or '',
            'faena': sol.faena.nombre if sol.faena else 'Packing',
            'solicitados': sol.requeridos,
            'cupo_citacion': sol.cantidad,
            'candidatos': c_count,
            'contratados': hired_count,
            'cumplimiento': min(100, round((hired_count / sol.requeridos * 100))) if sol.requeridos else 0,
            'estado': sol.get_estado_display(),
        })

    # 6. Tendencia temporal de captación (con eje continuo)
    from datetime import timedelta
    fechas_map = {}
    for p in participaciones:
        f_date = p.fecha_postulacion.date() if hasattr(p.fecha_postulacion, 'date') else p.fecha_postulacion
        fechas_map[f_date] = fechas_map.get(f_date, 0) + 1

    if fechas_map:
        f_min = min(fechas_map.keys())
        f_max = max(fechas_map.keys())
        dias_rango = (f_max - f_min).days

        if dias_rango <= 120:
            tendencia_labels = []
            tendencia_values = []
            curr = f_min
            while curr <= f_max:
                tendencia_labels.append(curr.strftime('%d/%m/%Y'))
                tendencia_values.append(fechas_map.get(curr, 0))
                curr += timedelta(days=1)
        else:
            fechas_ordenadas = sorted(fechas_map.items(), key=lambda x: x[0])
            tendencia_labels = [f[0].strftime('%d/%m/%Y') for f in fechas_ordenadas]
            tendencia_values = [f[1] for f in fechas_ordenadas]
    else:
        tendencia_labels = []
        tendencia_values = []

    tasa_conversion_global = round((total_contratados / total_postulantes * 100)) if total_postulantes else 0
    tasa_seleccion = round((total_asistentes / total_postulantes * 100)) if total_postulantes else 0
    tasa_descarte = round(((total_postulantes - total_contratados) / total_postulantes * 100)) if total_postulantes else 0

    return {
        'temporada': {
            'id': temp.id,
            'nombre': temp.nombre,
            'fruta': temp.fruta,
            'fecha_inicio': temp.fecha_inicio.strftime('%d/%m/%Y'),
            'fecha_fin': temp.fecha_fin.strftime('%d/%m/%Y') if temp.fecha_fin else 'En desarrollo',
            'estado': temp.get_estado_display(),
            'es_vigente_defecto': temp.es_vigente_defecto,
            'slug': temp.slug,
        },
        'resumen': {
            'total_participantes': total_postulantes,
            'total_seleccionados': total_asistentes,
            'tasa_seleccion': tasa_seleccion,
            'total_contratados': total_contratados,
            'tasa_conversion_global': tasa_conversion_global,
            'total_fidelizados': recontratados,
            'tasa_fidelizacion': tasa_recontratacion,
        },
        'totales': {
            'postulantes': total_postulantes,
            'llamados': total_llamados,
            'confirmados': total_confirmados,
            'asistentes': total_asistentes,
            'contratados': total_contratados,
            'descartados': total_descartados,
            'cupos_solicitados': cupos_solicitados,
            'pct_cumplimiento': pct_cumplimiento,
            'recontratados': recontratados,
            'nuevos_contratados': nuevos_contratados,
            'tasa_recontratacion': tasa_recontratacion,
            'pct_contactados': pct_contactados,
            'pct_confirmados': pct_confirmados,
            'pct_asistencia': pct_asistencia,
            'pct_contratados': pct_contratados,
        },
        'embudo': {
            'postulados': total_postulantes,
            'filtro_telefonico': total_llamados,
            'pct_filtro': pct_contactados,
            'citados': total_confirmados,
            'pct_citados': pct_confirmados,
            'seleccionados': total_asistentes,
            'pct_seleccionados': pct_asistencia,
            'contratados': total_contratados,
            'pct_contratados': pct_contratados,
            'tasa_descarte_total': tasa_descarte,
            'labels': ['Inscritos', 'Contactados', 'Confirmados', 'Presentados', 'Contratados'],
            'values': [total_postulantes, total_llamados, total_confirmados, total_asistentes, total_contratados],
        },
        'faenas': faenas_list,
        'canales': canales_lista_chart,
        'canales_detalle': {
            'labels': canales_labels,
            'postulantes': canales_postulantes,
            'contratados': canales_contratados,
        },
        'comunas': {
            'labels': comunas_labels,
            'values': comunas_values,
        },
        'demografia': {
            'comunas': comunas_lista_chart,
            'edades': rangos_edad,
            'genero': generos,
            'rangos_edad': rangos_edad,
        },
        'fidelizacion': {
            'recontratados': recontratados,
            'nuevos': nuevos_contratados,
            'tasa_recontratacion': tasa_recontratacion,
        },
        'postulantes_vs_candidatos': {
            'postulantes_libres': participaciones.filter(solicitud__isnull=True).count(),
            'candidatos_en_solicitud': participaciones.filter(solicitud__isnull=False).count(),
        },
        'solicitudes_detalle': detalle_solicitudes,
        'tendencia': {
            'labels': tendencia_labels,
            'values': tendencia_values,
        },
    }


def comparar_kpis_temporadas(temp_a_id, temp_b_id):
    """Genera la comparativa ejecutiva lado a lado entre dos temporadas de fruta."""
    datos_a = obtener_kpis_temporada(temp_a_id)
    datos_b = obtener_kpis_temporada(temp_b_id)
    return {
        'temporada_a': datos_a,
        'temporada_b': datos_b,
    }



