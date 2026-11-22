"""
Charla y silla de inducción de los candidatos citados, su aviso por correo
y la función de reorganización de cupos.

La numeración de charlas y sillas se realiza de forma independiente por cada
combinación de FECHA y HORARIO de citación (definido en la configuración de
WhatsApp del cargo). Cada horario parte en Charla 1, Silla 1, y las charlas se
llenan en orden según el cupo configurado (sillas_por_charla).
"""
import logging
import os

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import (
    AsignacionCharla,
    Candidato,
    ConfiguracionGeneralReclutamiento,
    ContadorCharlaDiaria,
    RegistroCorreo,
    SolicitudDotacion,
)
from .validaciones import normalizar_hora_citacion

logger = logging.getLogger(__name__)

LIMITE_CORREOS_POR_DEFECTO = 200


def obtener_hora_solicitud(solicitud):
    """Devuelve la hora de citación normalizada (HH:MM) de la solicitud."""
    if not solicitud:
        return ''
    from .servicios import obtener_configuracion
    config = obtener_configuracion(solicitud)
    return normalizar_hora_citacion(config.hora_citacion if config else '')


def asignar_charla_y_silla(candidato, solicitud=None, fecha=None, hora=None):
    """
    Asigna (o devuelve la ya asignada) charla y silla del candidato para la
    fecha de requerimiento y horario de citación de la solicitud.

    Cada horario de citación es completamente independiente: inicia en Charla 1,
    Silla 1 hasta completar el cupo configurado por charla.

    Es idempotente: confirmar de nuevo para el mismo día y horario no altera la
    asignación. Si el candidato es movido a otro horario en el mismo día, se le
    reasigna un nuevo cupo en el horario correspondiente.
    """
    if fecha is None:
        if solicitud and solicitud.fecha_necesidad:
            fecha = solicitud.fecha_necesidad
        else:
            fecha = timezone.localdate()

    if hora is None:
        hora = obtener_hora_solicitud(solicitud) if solicitud else ''

    existente = AsignacionCharla.objects.filter(candidato=candidato, fecha=fecha).first()
    if existente:
        # Mismo horario (o sin hora especificada): mantener asignación existente
        if not hora or existente.hora == hora:
            if solicitud and not existente.solicitud:
                existente.solicitud = solicitud
                existente.save(update_fields=['solicitud'])
            return existente
        # Si tenía hora vacía (migración previa), actualizarla a la hora actual
        if not existente.hora and hora:
            existente.hora = hora
            if solicitud and not existente.solicitud:
                existente.solicitud = solicitud
                existente.save(update_fields=['hora', 'solicitud'])
            else:
                existente.save(update_fields=['hora'])
            return existente
        # Cambio de horario en el mismo día: liberar la silla previa
        existente.delete()

    cupo = max(1, ConfiguracionGeneralReclutamiento.get_solo().sillas_por_charla or 1)
    with transaction.atomic():
        ContadorCharlaDiaria.objects.get_or_create(fecha=fecha, hora=hora)
        contador = ContadorCharlaDiaria.objects.select_for_update().get(fecha=fecha, hora=hora)

        existente = AsignacionCharla.objects.filter(candidato=candidato, fecha=fecha).first()
        if existente:
            if not hora or existente.hora == hora:
                if solicitud and not existente.solicitud:
                    existente.solicitud = solicitud
                    existente.save(update_fields=['solicitud'])
                return existente
            existente.delete()

        contador.ultimo_correlativo += 1
        contador.save(update_fields=['ultimo_correlativo'])
        correlativo = contador.ultimo_correlativo
        return AsignacionCharla.objects.create(
            candidato=candidato,
            solicitud=solicitud,
            fecha=fecha,
            hora=hora,
            correlativo=correlativo,
            numero_charla=(correlativo - 1) // cupo + 1,
            numero_silla=(correlativo - 1) % cupo + 1,
        )


def asignacion_vigente(candidato, solicitud=None):
    """Asignación del candidato para la fecha de su solicitud (o la más reciente)."""
    solicitud = solicitud or candidato.solicitud_asociada
    qs = AsignacionCharla.objects.filter(candidato=candidato)
    if solicitud is not None and solicitud.fecha_necesidad:
        hora = obtener_hora_solicitud(solicitud)
        asig = qs.filter(fecha=solicitud.fecha_necesidad, hora=hora).first()
        if asig:
            return asig
        return qs.filter(fecha=solicitud.fecha_necesidad).first()
    return qs.order_by('-fecha', '-creada_en').first()


# ==========================================
# Correo de confirmación y reorganización
# ==========================================

def limite_correos_diario():
    """Tope diario de correos de reclutamiento (variable de entorno)."""
    valor = os.environ.get('RECLUTAMIENTO_LIMITE_CORREOS_DIARIO', '')
    return int(valor) if valor.isdigit() else LIMITE_CORREOS_POR_DEFECTO


def correos_enviados_hoy():
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return RegistroCorreo.objects.filter(estado='ENVIADO', fecha__gte=inicio).count()


def enviar_correo_citacion(asignacion, config=None, forzar=False):
    """
    Envía al candidato su confirmación de citación con charla y silla.
    Devuelve el estado registrado ('ENVIADO', 'OMITIDO_TOPE', 'ERROR'), o None si no tiene correo.
    """
    candidato = asignacion.candidato
    destinatario = (candidato.email or '').strip()
    if not destinatario:
        return None

    def registrar(estado, detalle=''):
        RegistroCorreo.objects.create(
            destinatario=destinatario, tipo='CITACION', estado=estado,
            candidato=candidato, asignacion=asignacion, detalle=detalle[:255],
        )
        return estado

    if correos_enviados_hoy() >= limite_correos_diario():
        return registrar('OMITIDO_TOPE', 'Se alcanzó el tope diario de correos')

    if config is None and asignacion.solicitud_id:
        from .servicios import obtener_configuracion
        config = obtener_configuracion(asignacion.solicitud)

    from .validaciones import obtener_nombre_saludo
    contexto = {
        'nombre': obtener_nombre_saludo(candidato),
        'asignacion': asignacion,
        'solicitud': asignacion.solicitud,
        'config': config,
        'anio': timezone.localdate().year,
    }
    asunto = f'Confirmación de citación: Charla {asignacion.numero_charla}, silla {asignacion.numero_silla}'
    cuerpo_texto = render_to_string('reclutamiento/correo_citacion.txt', contexto)
    cuerpo_html = render_to_string('reclutamiento/correo_citacion.html', contexto)

    responder_a = os.environ.get('RECLUTAMIENTO_CORREO_RESPUESTA', '').strip()
    mensaje = EmailMultiAlternatives(
        subject=asunto,
        body=cuerpo_texto,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[destinatario],
        reply_to=[responder_a] if responder_a else None,
    )
    mensaje.attach_alternative(cuerpo_html, 'text/html')
    try:
        mensaje.send(fail_silently=False)
    except Exception as e:
        logger.warning('[reclutamiento] No se pudo enviar el correo de citación (asignación %s): %s',
                       asignacion.pk, type(e).__name__)
        return registrar('ERROR', f'{type(e).__name__}: {str(e)[:200]}')

    AsignacionCharla.objects.filter(pk=asignacion.pk).update(correo_enviado_en=timezone.now())
    return registrar('ENVIADO', 'Correo de citación entregado al servidor SMTP')


MESES_ES = {
    1: 'enero', 2: 'febrero', 3: 'marzo', 4: 'abril',
    5: 'mayo', 6: 'junio', 7: 'julio', 8: 'agosto',
    9: 'septiembre', 10: 'octubre', 11: 'noviembre', 12: 'diciembre'
}
DIAS_ES = {
    0: 'Lunes', 1: 'Martes', 2: 'Miércoles', 3: 'Jueves',
    4: 'Viernes', 5: 'Sábado', 6: 'Domingo'
}


def formatear_fecha_es(f):
    """
    Formatea una fecha como 'Miércoles 05 de noviembre de 2026 (05/11/2026)'
    para máxima claridad en correos y notificaciones.
    """
    if not f:
        return ''
    if hasattr(f, 'day'):
        dia_sem = DIAS_ES.get(f.weekday(), '')
        mes = MESES_ES.get(f.month, '')
        return f"{dia_sem} {f.day:02d} de {mes} de {f.year} ({f.strftime('%d/%m/%Y')})"
    return str(f)


def enviar_correo_reorganizacion(asignacion, config=None, anterior=None):
    """
    Notifica al candidato que su puesto ha sido actualizado con su nueva charla y silla,
    explicitando con total claridad si hubo reprogramación de fecha, horario o puesto.
    Devuelve (estado, detalle), donde estado es 'ENVIADO', 'OMITIDO_TOPE', 'ERROR' o 'SIN_CORREO'.
    """
    candidato = asignacion.candidato
    destinatario = (candidato.email or '').strip()
    if not destinatario:
        return 'SIN_CORREO', 'Candidato sin correo electrónico registrado'

    def registrar(estado, detalle=''):
        RegistroCorreo.objects.create(
            destinatario=destinatario, tipo='REORGANIZACION', estado=estado,
            candidato=candidato, asignacion=asignacion, detalle=detalle[:255],
        )
        return estado, detalle

    if correos_enviados_hoy() >= limite_correos_diario():
        return registrar('OMITIDO_TOPE', 'Se alcanzó el tope diario de correos del sistema')

    if config is None and asignacion.solicitud_id:
        from .servicios import obtener_configuracion
        config = obtener_configuracion(asignacion.solicitud)

    # Identificar cambios específicos
    ant_fecha = anterior.get('fecha') if anterior else None
    ant_hora = (anterior.get('hora') or '').strip() if anterior else ''
    ant_charla = anterior.get('numero_charla') if anterior else None
    ant_silla = anterior.get('numero_silla') if anterior else None

    cambio_fecha = bool(ant_fecha and ant_fecha != asignacion.fecha)
    cambio_hora = bool(ant_hora and asignacion.hora and ant_hora != asignacion.hora)
    cambio_puesto = bool(ant_charla and (ant_charla != asignacion.numero_charla or ant_silla != asignacion.numero_silla))

    fecha_nueva_formateada = formatear_fecha_es(asignacion.fecha)
    fecha_anterior_formateada = formatear_fecha_es(ant_fecha) if ant_fecha else ''
    puesto_anterior_texto = f'Charla {ant_charla} · Silla {ant_silla}' if ant_charla else ''

    fecha_corta = asignacion.fecha.strftime('%d/%m/%Y') if hasattr(asignacion.fecha, 'strftime') else str(asignacion.fecha)

    # Asunto específico según el cambio principal
    if cambio_fecha:
        asunto = f'Reprogramación de citación: Tu ingreso fue cambiado al {fecha_corta} (Charla {asignacion.numero_charla}, Silla {asignacion.numero_silla})'
    elif cambio_hora:
        asunto = f'Cambio de horario de citación: Ahora a las {asignacion.hora} hrs (Charla {asignacion.numero_charla}, Silla {asignacion.numero_silla})'
    else:
        asunto = f'Actualización de citación: Charla {asignacion.numero_charla}, silla {asignacion.numero_silla}'

    from .validaciones import obtener_nombre_saludo
    contexto = {
        'nombre': obtener_nombre_saludo(candidato),
        'asignacion': asignacion,
        'solicitud': asignacion.solicitud,
        'config': config,
        'anterior': anterior,
        'cambio_fecha': cambio_fecha,
        'fecha_nueva_formateada': fecha_nueva_formateada,
        'fecha_anterior_formateada': fecha_anterior_formateada,
        'cambio_hora': cambio_hora,
        'hora_anterior': ant_hora,
        'cambio_puesto': cambio_puesto,
        'puesto_anterior_texto': puesto_anterior_texto,
        'anio': timezone.localdate().year,
    }
    cuerpo_texto = render_to_string('reclutamiento/correo_reorganizacion.txt', contexto)
    cuerpo_html = render_to_string('reclutamiento/correo_reorganizacion.html', contexto)

    responder_a = os.environ.get('RECLUTAMIENTO_CORREO_RESPUESTA', '').strip()
    mensaje = EmailMultiAlternatives(
        subject=asunto,
        body=cuerpo_texto,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[destinatario],
        reply_to=[responder_a] if responder_a else None,
    )
    mensaje.attach_alternative(cuerpo_html, 'text/html')
    try:
        mensaje.send(fail_silently=False)
    except Exception as e:
        logger.warning('[reclutamiento] Error al enviar correo de reorganización (asignación %s): %s',
                       asignacion.pk, e)
        return registrar('ERROR', f'{type(e).__name__}: {str(e)[:200]}')

    AsignacionCharla.objects.filter(pk=asignacion.pk).update(correo_enviado_en=timezone.now())
    return registrar('ENVIADO', 'Correo de actualización entregado con éxito al servidor SMTP')


# ==========================================
# Función Universal de Reorganización
# ==========================================

def reorganizar_charlas_y_sillas(solicitudes_ids, enviar_notificaciones=True):
    """
    Reorganiza y renumera las charlas y sillas de los postulantes confirmados
    de las solicitudes indicadas, agrupándolos estrictamente por (FECHA, HORARIO).

    - Cada bloque horario parte desde Charla 1, Silla 1.
    - Se compactan las sillas continuas del 1 al cupo (sillas_por_charla).
    - Notifica a cada persona a su correo electrónico indicando su nuevo puesto.
    - Genera un reporte exhaustivo con el estado de entrega y corroboración de envío.

    Devuelve un diccionario con 'resumen' y 'detalles'.
    """
    if isinstance(solicitudes_ids, (int, str)):
        solicitudes_ids = [solicitudes_ids]

    solicitudes = list(SolicitudDotacion.objects.filter(id__in=solicitudes_ids).select_related('solicitud_seccion'))
    if not solicitudes:
        return {
            'resumen': {
                'total_candidatos': 0,
                'total_actualizados': 0,
                'total_sin_cambio': 0,
                'correos_enviados': 0,
                'correos_errores': 0,
                'sin_correo': 0,
                'omitidos_tope': 0,
            },
            'detalles': [],
            'mensaje': 'No se encontraron solicitudes para reorganizar.'
        }

    from .servicios import obtener_configuracion
    cupo = max(1, ConfiguracionGeneralReclutamiento.get_solo().sillas_por_charla or 1)

    # 1. Agrupar solicitudes por (fecha, hora)
    grupos_horario = {}  # (fecha, hora) -> [solicitud, ...]
    config_por_solicitud = {}

    for s in solicitudes:
        if not s.fecha_necesidad:
            continue
        cfg = obtener_configuracion(s)
        config_por_solicitud[s.id] = cfg
        hora = normalizar_hora_citacion(cfg.hora_citacion if cfg else '')
        clave = (s.fecha_necesidad, hora)
        grupos_horario.setdefault(clave, []).append(s)

    detalles_reporte = []
    totales = {
        'total_candidatos': 0,
        'total_actualizados': 0,
        'total_sin_cambio': 0,
        'correos_enviados': 0,
        'correos_errores': 0,
        'sin_correo': 0,
        'omitidos_tope': 0,
    }

    # 2. Procesar cada grupo de fecha y horario de forma atómica e independiente
    for (fecha, hora), sols in grupos_horario.items():
        with transaction.atomic():
            # Bloquear o crear el contador para este día y horario
            ContadorCharlaDiaria.objects.get_or_create(fecha=fecha, hora=hora)
            contador = ContadorCharlaDiaria.objects.select_for_update().get(fecha=fecha, hora=hora)

            # Obtener candidatos confirmados válidos asociados a estos cargos
            candidatos_qs = Candidato.objects.filter(
                solicitud_asociada__in=sols,
                confirmo_asistencia=True,
            ).exclude(estado='DESCARTADO').exclude(recomendable=False).select_related('solicitud_asociada')

            # Mapear asignaciones existentes en esta fecha o previamente asociadas a estas solicitudes
            from django.db.models import Q
            asigs_existentes = {
                a.candidato_id: a
                for a in AsignacionCharla.objects.filter(
                    candidato__in=candidatos_qs
                ).filter(Q(fecha=fecha) | Q(solicitud__in=sols)).order_by('id')
            }

            # Orden de prioridad: conservar prioridad de correlativo previo si existía,
            # luego fecha de confirmación o ID
            def clave_orden(c):
                a = asigs_existentes.get(c.id)
                corr = a.correlativo if a else 999999
                return (corr, c.id)

            # 1. Eliminar asignaciones de candidatos que ya no están confirmados en estas solicitudes
            ids_confirmados = [c.id for c in candidatos_qs]
            AsignacionCharla.objects.filter(
                solicitud__in=sols
            ).exclude(candidato_id__in=ids_confirmados).delete()

            # 2. Desplazar temporalmente los correlativos existentes para evitar colisión de UNIQUE constraint al reenumerar
            from django.db.models import F
            AsignacionCharla.objects.filter(fecha=fecha, hora=hora).update(correlativo=F('correlativo') + 1000000)

            candidatos_ordenados = sorted(list(candidatos_qs), key=clave_orden)

            for idx, c in enumerate(candidatos_ordenados, start=1):
                nuevo_correlativo = idx
                nueva_charla = (nuevo_correlativo - 1) // cupo + 1
                nueva_silla = (nuevo_correlativo - 1) % cupo + 1

                asig_ant = asigs_existentes.get(c.id)
                ant_charla = asig_ant.numero_charla if asig_ant else None
                ant_silla = asig_ant.numero_silla if asig_ant else None
                ant_hora = asig_ant.hora if asig_ant else ''
                ant_fecha = asig_ant.fecha if asig_ant else None

                cambio_ubicacion = (
                    asig_ant is None or
                    ant_fecha != fecha or
                    ant_charla != nueva_charla or
                    ant_silla != nueva_silla or
                    ant_hora != hora
                )

                # Actualizar o crear asignación
                if asig_ant:
                    asig_ant.fecha = fecha
                    asig_ant.solicitud = c.solicitud_asociada
                    asig_ant.hora = hora
                    asig_ant.correlativo = nuevo_correlativo
                    asig_ant.numero_charla = nueva_charla
                    asig_ant.numero_silla = nueva_silla
                    asig_ant.save(update_fields=['fecha', 'solicitud', 'hora', 'correlativo', 'numero_charla', 'numero_silla'])
                    asig_actual = asig_ant
                else:
                    asig_actual = AsignacionCharla.objects.create(
                        candidato=c,
                        solicitud=c.solicitud_asociada,
                        fecha=fecha,
                        hora=hora,
                        correlativo=nuevo_correlativo,
                        numero_charla=nueva_charla,
                        numero_silla=nueva_silla,
                    )

                totales['total_candidatos'] += 1
                if cambio_ubicacion:
                    totales['total_actualizados'] += 1
                else:
                    totales['total_sin_cambio'] += 1

                # Envío de correo de notificación
                estado_envio = 'NO_NOTIFICADO'
                detalle_envio = 'Sin notificación solicitada'

                if enviar_notificaciones:
                    cfg_sol = config_por_solicitud.get(c.solicitud_asociada_id)
                    anterior_dict = {
                        'fecha': ant_fecha,
                        'numero_charla': ant_charla,
                        'numero_silla': ant_silla,
                        'hora': ant_hora
                    } if asig_ant else None

                    estado_envio, detalle_envio = enviar_correo_reorganizacion(
                        asig_actual, config=cfg_sol, anterior=anterior_dict
                    )

                    if estado_envio == 'ENVIADO':
                        totales['correos_enviados'] += 1
                    elif estado_envio == 'ERROR':
                        totales['correos_errores'] += 1
                    elif estado_envio == 'SIN_CORREO':
                        totales['sin_correo'] += 1
                    elif estado_envio == 'OMITIDO_TOPE':
                        totales['omitidos_tope'] += 1

                cambio_fecha = bool(ant_fecha and ant_fecha != fecha)
                cambio_hora = bool(ant_hora and hora and ant_hora != hora)
                cambio_puesto = bool(ant_charla and (ant_charla != nueva_charla or ant_silla != nueva_silla))

                detalles_reporte.append({
                    'candidato_id': c.id,
                    'rut': c.rut or '',
                    'anterior_fecha': ant_fecha.strftime('%d/%m/%Y') if ant_fecha else '',
                    'anterior_hora': ant_hora or '',
                    'cambio_fecha': cambio_fecha,
                    'cambio_hora': cambio_hora,
                    'cambio_puesto': cambio_puesto,
                    'nombre': c.nombre_completo or f'{c.nombres or ""} {c.primer_apellido or ""}'.strip(),
                    'cargo': c.solicitud_asociada.cargo if c.solicitud_asociada else '-',
                    'solicitud_id': c.solicitud_asociada_id,
                    'fecha': fecha.strftime('%d/%m/%Y'),
                    'hora': hora or 'Sin hora especificada',
                    'anterior_charla': ant_charla,
                    'anterior_silla': ant_silla,
                    'anterior_texto': f'Charla {ant_charla} · Silla {ant_silla}' if ant_charla else 'Sin asignar',
                    'nueva_charla': nueva_charla,
                    'nueva_silla': nueva_silla,
                    'nueva_texto': f'Charla {nueva_charla} · Silla {nueva_silla}',
                    'cambio': cambio_ubicacion,
                    'email': (c.email or '').strip(),
                    'estado_envio': estado_envio,
                    'detalle_envio': detalle_envio,
                })

            # Limpiar cualquier asignación previa de estas solicitudes que haya quedado desfasada en otras fechas
            AsignacionCharla.objects.filter(
                solicitud__in=sols
            ).exclude(fecha=fecha).delete()

            # Ajustar el contador final para este día y hora
            contador.ultimo_correlativo = len(candidatos_ordenados)
            contador.save(update_fields=['ultimo_correlativo'])

    return {
        'resumen': totales,
        'detalles': detalles_reporte,
        'mensaje': f'Reorganización finalizada: {totales["total_candidatos"]} candidatos procesados, '
                   f'{totales["total_actualizados"]} puestos actualizados, '
                   f'{totales["correos_enviados"]} correos enviados exitosamente.'
    }


def enviar_correos_citacion_pendientes():
    """
    Reintenta los correos de citación que no salieron (tope u error), solo
    para charlas que aún no ocurren. Se detiene al alcanzar el tope del día.

    Devuelve (enviados, pendientes).
    """
    hoy = timezone.localdate()
    pendientes = (
        AsignacionCharla.objects
        .filter(correo_enviado_en__isnull=True, fecha__gte=hoy, correos__estado__in=['OMITIDO_TOPE', 'ERROR'])
        .exclude(candidato__email__isnull=True).exclude(candidato__email='')
        .select_related('candidato', 'solicitud')
        .distinct()
        .order_by('fecha', 'hora', 'correlativo')
    )
    enviados = 0
    restantes = 0
    for asignacion in pendientes:
        if correos_enviados_hoy() >= limite_correos_diario():
            restantes += 1
            continue
        if enviar_correo_citacion(asignacion) == 'ENVIADO':
            enviados += 1
        else:
            restantes += 1
    return enviados, restantes
