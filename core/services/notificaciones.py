"""
Servicio centralizado de Notificaciones en Tiempo Real para BOPS ERP.

Gestiona la creación, lectura, consulta y difusión WebSocket (Django Channels)
de notificaciones para los usuarios del sistema.
"""

import logging
from typing import Optional, List, Dict, Any
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth.models import User
from django.utils import timezone
from core.models import Notificacion

logger = logging.getLogger(__name__)


def _emitir_evento_usuario(usuario_id: int, evento: Dict[str, Any]) -> None:
    """
    Emite un evento al grupo WebSocket personal del usuario (`user_<id>`).
    Falla silenciosamente si el Channel Layer no está disponible para no interrumpir transacciones.
    """
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            return
        async_to_sync(channel_layer.group_send)(f'user_{usuario_id}', evento)
    except Exception as exc:
        logger.debug('No se pudo emitir evento WebSocket a user_%s: %s', usuario_id, exc)


def serializar_notificacion(notif: Notificacion) -> Dict[str, Any]:
    """
    Serializa una notificación en un diccionario limpio para JSON y WebSockets.
    """
    emisor_nombre = 'Sistema'
    emisor_iniciales = 'SYS'
    emisor_foto = None

    if notif.emisor:
        from core.templatetags.auth_extras import user_display_name, user_initials, user_photo_url
        emisor_nombre = user_display_name(notif.emisor)
        emisor_iniciales = user_initials(notif.emisor)
        try:
            emisor_foto = user_photo_url(notif.emisor)
        except Exception:
            emisor_foto = None

    ahora = timezone.now()
    delta = ahora - notif.fecha_creacion
    segundos = max(0, int(delta.total_seconds()))

    if segundos < 60:
        tiempo_relativo = 'Hace un momento'
    elif segundos < 3600:
        minutos = segundos // 60
        tiempo_relativo = f'Hace {minutos} min' if minutos > 1 else 'Hace 1 min'
    elif segundos < 86400:
        horas = segundos // 3600
        tiempo_relativo = f'Hace {horas} h' if horas > 1 else 'Hace 1 h'
    else:
        dias = segundos // 86400
        tiempo_relativo = f'Hace {dias} d' if dias > 1 else 'Hace 1 día'

    return {
        'id': notif.id,
        'titulo': notif.titulo,
        'mensaje': notif.mensaje,
        'enlace': notif.enlace,
        'modulo': notif.modulo,
        'modulo_display': notif.get_modulo_display(),
        'nivel': notif.nivel,
        'leida': notif.leida,
        'fecha_creacion': notif.fecha_creacion.isoformat(),
        'fecha_creacion_legible': timezone.localtime(notif.fecha_creacion).strftime('%d/%m/%Y %H:%M'),
        'tiempo_relativo': tiempo_relativo,
        'emisor': {
            'id': notif.emisor.id if notif.emisor else None,
            'nombre': emisor_nombre,
            'iniciales': emisor_iniciales,
            'foto': emisor_foto,
        },
    }


def crear_notificacion(
    usuario_destino: User,
    titulo: str,
    mensaje: str,
    enlace: str = '',
    modulo: str = Notificacion.Modulo.SISTEMA,
    nivel: str = Notificacion.Nivel.INFO,
    emisor: Optional[User] = None,
) -> Optional[Notificacion]:
    """
    Crea y persiste una nueva notificación y la emite en tiempo real por WebSocket.
    """
    if not usuario_destino or not usuario_destino.pk:
        return None

    if emisor and emisor.pk == usuario_destino.pk:
        return None

    notificacion = Notificacion.objects.create(
        usuario_destino=usuario_destino,
        emisor=emisor,
        modulo=modulo,
        nivel=nivel,
        titulo=titulo.strip(),
        mensaje=mensaje.strip(),
        enlace=enlace.strip(),
    )

    payload = serializar_notificacion(notificacion)
    conteo = obtener_conteo_no_leidas(usuario_destino)
    _emitir_evento_usuario(usuario_destino.pk, {
        'type': 'notificacion_nueva',
        'notificacion': payload,
        'unread_count': conteo,
    })

    return notificacion


def marcar_como_leida(notificacion_id: int, usuario: User) -> bool:
    """
    Marca una notificación específica como leída para el usuario indicado.
    """
    try:
        notif = Notificacion.objects.get(id=notificacion_id, usuario_destino=usuario)
        notif.marcar_como_leida()
        conteo = obtener_conteo_no_leidas(usuario)
        _emitir_evento_usuario(usuario.pk, {
            'type': 'notificacion_conteo',
            'unread_count': conteo,
        })
        return True
    except Notificacion.DoesNotExist:
        return False


def marcar_todas_como_leidas(usuario: User) -> int:
    """
    Marca todas las notificaciones pendientes de un usuario como leídas.
    """
    ahora = timezone.now()
    actualizadas = Notificacion.objects.filter(
        usuario_destino=usuario,
        leida=False,
    ).update(leida=True, fecha_leida=ahora)
    _emitir_evento_usuario(usuario.pk, {
        'type': 'notificacion_conteo',
        'unread_count': 0,
    })
    return actualizadas


def obtener_conteo_no_leidas(usuario: User) -> int:
    """
    Obtiene el número de notificaciones no leídas para un usuario.
    """
    if not usuario or not usuario.is_authenticated:
        return 0
    return Notificacion.objects.filter(usuario_destino=usuario, leida=False).count()


def listar_notificaciones_recientes(usuario: User, limite: int = 10) -> List[Dict[str, Any]]:
    """
    Retorna las notificaciones más recientes serializadas para el desplegable del header.
    """
    if not usuario or not usuario.is_authenticated:
        return []

    qs = Notificacion.objects.filter(
        usuario_destino=usuario
    ).select_related('emisor').order_by('-fecha_creacion')[:limite]

    return [serializar_notificacion(n) for n in qs]
