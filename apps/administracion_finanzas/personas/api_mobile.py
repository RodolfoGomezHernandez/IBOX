"""
API móvil de Reclutamiento: asistencia a inducción por reconocimiento facial o RUT.

La marca es la misma que el botón "Asistió" de la web (`Candidato.se_presento`), por lo
que se ve de inmediato en las listas de solicitudes, el mantenedor y los reportes.
"""
import json
import logging
import time

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from core.mobile_auth import CAPACIDAD_RECLUTAMIENTO, requiere_usuario_movil
from core.permissions import tiene_permiso
from apps.administracion_finanzas.rrhh.rut import es_rut_valido, rut_variantes

from . import asistencia_facial
from .models import Candidato

logger = logging.getLogger(__name__)

PERMISO_MARCAR_ASISTENCIA = 'reclutamiento.gestionar_etapas'


def _con_tiempos(datos, tiempos, inicio, status=200):
    """Agrega los tiempos por etapa (ms) en el JSON y en la cabecera Server-Timing."""
    tiempos['total'] = round((time.perf_counter() - inicio) * 1000)
    datos['tiempos_ms'] = tiempos
    logger.info('Asistencia reclutamiento: %s', ' '.join(f'{k}={v}ms' for k, v in tiempos.items()))
    respuesta = JsonResponse(datos, status=status)
    respuesta['Server-Timing'] = ', '.join(f'{k};dur={v}' for k, v in tiempos.items())
    return respuesta


def _leer_json(request):
    try:
        return json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None


def _url_absoluta(request, campo):
    if not campo:
        return None
    try:
        url = request.build_absolute_uri(campo.url)
    except ValueError:
        return None
    # HTTPS fuera de desarrollo, para evitar el bloqueo de tráfico en claro en Android
    if url.startswith('http://') and not any(h in url for h in ('127.0.0.1', 'localhost', '10.0.2.2')):
        url = url.replace('http://', 'https://', 1)
    return url


def _datos_candidato(request, candidato, asignacion=None):
    solicitud = candidato.solicitud_asociada
    return {
        'id': candidato.id,
        'rut': candidato.rut,
        'nombres': candidato.nombres or '',
        'apellido_paterno': candidato.primer_apellido or '',
        'apellido_materno': candidato.segundo_apellido or '',
        'nombre_completo': candidato.nombre_completo or '',
        'foto_url': _url_absoluta(request, candidato.foto_selfie or candidato.foto_reconocimiento_facial),
        'cargo': solicitud.cargo if solicitud else '',
        'area': solicitud.area if solicitud else '',
        'solicitud_id': solicitud.id if solicitud else None,
        'charla': asignacion.etiqueta if asignacion else '',
        'fecha_charla': asignacion.fecha.strftime('%d/%m/%Y') if asignacion else '',
        'se_presento': candidato.se_presento,
    }


def _buscar_por_rut(rut):
    return (
        Candidato.objects.filter(rut__in=rut_variantes(rut))
        .select_related('solicitud_asociada')
        .first()
    )


@require_http_methods(['GET'])
@requiere_usuario_movil(CAPACIDAD_RECLUTAMIENTO)
def mobile_asistencia_estado(request):
    """
    Resumen del día: citados a la inducción de hoy, cuántos asistieron y la lista para
    marcar a mano. También prepara el caché facial al abrir la pantalla.
    """
    hoy = timezone.localdate()
    try:
        enrolamiento = asistencia_facial.estado_enrolamiento()
    except FileNotFoundError:
        enrolamiento = None

    citados_hoy = (
        asistencia_facial.candidatos_citados()
        .filter(asignaciones_charla__fecha=hoy)
        .prefetch_related('asignaciones_charla')
        .distinct()
        .order_by('primer_apellido', 'segundo_apellido', 'nombres')
    )
    lista = []
    for c in citados_hoy:
        asignacion = next((a for a in c.asignaciones_charla.all() if a.fecha == hoy), None)
        lista.append(_datos_candidato(request, c, asignacion))

    asistieron = sum(1 for c in lista if c['se_presento'])
    return JsonResponse({
        'success': True,
        'fecha': hoy.strftime('%d/%m/%Y'),
        'citados_hoy': len(lista),
        'asistieron_hoy': asistieron,
        'pendientes_hoy': len(lista) - asistieron,
        'reconocimiento': enrolamiento,
        'puede_marcar': tiene_permiso(request.usuario_movil, PERMISO_MARCAR_ASISTENCIA),
        'citados': lista,
    })


@csrf_exempt
@require_http_methods(['POST'])
@requiere_usuario_movil(CAPACIDAD_RECLUTAMIENTO)
def mobile_asistencia_identificar(request):
    """Identifica al postulante por rostro (`imagen_facial` en base64) o por `rut`."""
    inicio = time.perf_counter()
    tiempos = {}
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'success': False, 'error': 'JSON_INVALIDO', 'mensaje': 'Formato JSON inválido.'}, status=400)

    imagen = str(datos.get('imagen_facial', '')).strip()
    rut = str(datos.get('rut', '')).strip()
    confianza = None

    if imagen:
        t = time.perf_counter()
        resultado = asistencia_facial.identificar_por_rostro(imagen)
        tiempos['facial'] = round((time.perf_counter() - t) * 1000)
        if not resultado['exito']:
            return _con_tiempos(
                {'success': False, 'error': resultado['error'], 'mensaje': resultado['mensaje']},
                tiempos, inicio, status=400,
            )
        if not resultado['encontrado']:
            return _con_tiempos({
                'success': False, 'error': 'ROSTRO_NO_IDENTIFICADO',
                'mensaje': resultado['mensaje'], 'confianza': resultado['confianza'],
            }, tiempos, inicio, status=404)
        candidato = resultado['candidato']
        confianza = resultado['confianza']
        metodo = 'FACIAL'
    elif rut:
        if not es_rut_valido(rut):
            return JsonResponse({'success': False, 'error': 'RUT_INVALIDO', 'mensaje': 'El RUT ingresado no es válido.'}, status=400)
        t = time.perf_counter()
        candidato = _buscar_por_rut(rut)
        tiempos['bd'] = round((time.perf_counter() - t) * 1000)
        if not candidato:
            return _con_tiempos({'success': False, 'error': 'NO_ENCONTRADO', 'mensaje': 'No existe un postulante con ese RUT.'}, tiempos, inicio, status=404)
        if not asistencia_facial.es_citado(candidato):
            return _con_tiempos({
                'success': False, 'error': 'SIN_CITACION',
                'mensaje': 'El postulante no tiene una citación confirmada en una solicitud abierta.',
            }, tiempos, inicio, status=409)
        metodo = 'RUT'
    else:
        return JsonResponse({
            'success': False, 'error': 'RUT_O_IMAGEN_REQUERIDO',
            'mensaje': 'Capture un rostro o ingrese un RUT.',
        }, status=400)

    t = time.perf_counter()
    respuesta = _datos_candidato(request, candidato, asistencia_facial.asignacion_vigente(candidato))
    tiempos['datos'] = round((time.perf_counter() - t) * 1000)
    respuesta.update({
        'success': True,
        'metodo': metodo,
        'confianza_facial': confianza,
        'puede_marcar': tiene_permiso(request.usuario_movil, PERMISO_MARCAR_ASISTENCIA),
        'tiempo_servidor_ms': round((time.perf_counter() - inicio) * 1000),
    })
    return _con_tiempos(respuesta, tiempos, inicio)


@csrf_exempt
@require_http_methods(['POST'])
@requiere_usuario_movil(CAPACIDAD_RECLUTAMIENTO)
def mobile_asistencia_marcar(request):
    """Marca la asistencia del postulante identificado (`rut`, `metodo`, `confianza_facial`)."""
    if not tiene_permiso(request.usuario_movil, PERMISO_MARCAR_ASISTENCIA):
        return JsonResponse({
            'success': False, 'error': 'SIN_PERMISO',
            'mensaje': 'Su perfil no tiene permiso para registrar asistencia.',
        }, status=403)

    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'success': False, 'error': 'JSON_INVALIDO', 'mensaje': 'Formato JSON inválido.'}, status=400)

    rut = str(datos.get('rut', '')).strip()
    metodo = 'FACIAL' if str(datos.get('metodo', '')).upper() == 'FACIAL' else 'RUT'
    confianza = datos.get('confianza_facial')
    if not isinstance(confianza, (int, float)):
        confianza = None

    if not rut or not es_rut_valido(rut):
        return JsonResponse({'success': False, 'error': 'RUT_INVALIDO', 'mensaje': 'RUT no válido.'}, status=400)
    candidato = _buscar_por_rut(rut)
    if not candidato:
        return JsonResponse({'success': False, 'error': 'NO_ENCONTRADO', 'mensaje': 'No existe un postulante con ese RUT.'}, status=404)
    if not asistencia_facial.es_citado(candidato):
        return JsonResponse({
            'success': False, 'error': 'SIN_CITACION',
            'mensaje': 'El postulante no tiene una citación confirmada en una solicitud abierta.',
        }, status=409)

    ok, codigo, mensaje = asistencia_facial.marcar_asistencia(candidato, request.usuario_movil, metodo, confianza)
    if not ok:
        return JsonResponse({'success': False, 'error': codigo, 'mensaje': mensaje}, status=409)

    logger.info('Asistencia de inducción %s: %s por %s (%s)', codigo, candidato.rut, request.usuario_movil.username, metodo)
    return JsonResponse({
        'success': True,
        'codigo': codigo,
        'mensaje': mensaje,
        'rut': candidato.rut,
        'nombre_completo': candidato.nombre_completo or '',
        'hora': timezone.localtime().strftime('%H:%M'),
    })
