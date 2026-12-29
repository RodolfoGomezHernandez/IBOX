"""
Servicio de dominio para el Chat Corporativo en Tiempo Real de BOPS ERP.

Soporta salas directas (1 a 1), canales grupales, adjuntos seguros,
estado de lectura/no leídos y difusión vía Django Channels.
"""

import logging
from typing import Any, Dict, Iterable, List, Optional
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from core.models import (
    ChatAdjunto,
    ChatMensaje,
    ChatParticipante,
    ChatSala,
    Notificacion,
)
from core.permissions import tiene_permiso
from core.services.adjuntos import validar_adjunto_seguro
from core.services.notificaciones import _emitir_evento_usuario, crear_notificacion

logger = logging.getLogger(__name__)


def _emitir_a_sala(sala_id: int, evento: Dict[str, Any]) -> None:
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            return
        async_to_sync(channel_layer.group_send)(f'chat_sala_{sala_id}', evento)
    except Exception as exc:
        logger.debug('No se pudo emitir evento WebSocket a chat_sala_%s: %s', sala_id, exc)


def _clave_directa(uid_a: int, uid_b: int) -> str:
    return f'{min(uid_a, uid_b)}:{max(uid_a, uid_b)}'


def usuario_es_participante(usuario: User, sala_id: int) -> bool:
    if not usuario or not usuario.is_authenticated:
        return False
    return ChatParticipante.objects.filter(sala_id=sala_id, usuario=usuario, sala__activa=True).exists()


def _info_usuario(usuario: Optional[User]) -> Dict[str, Any]:
    if not usuario:
        return {'id': None, 'username': '', 'nombre': 'Sistema', 'iniciales': 'SYS', 'foto': None}
    from core.templatetags.auth_extras import user_display_name, user_initials, user_photo_url
    try:
        foto = user_photo_url(usuario)
    except Exception:
        foto = None
    return {
        'id': usuario.pk,
        'username': usuario.username,
        'nombre': user_display_name(usuario),
        'iniciales': user_initials(usuario),
        'foto': foto,
    }


def serializar_adjunto_chat(adj: ChatAdjunto) -> Dict[str, Any]:
    mime = (adj.mime_type or '').lower()
    es_imagen = mime.startswith('image/')
    es_pdf = mime == 'application/pdf' or (adj.nombre_original or '').lower().endswith('.pdf')
    try:
        url = reverse('chat_descargar_adjunto', kwargs={'adjunto_id': adj.pk})
    except Exception:
        url = adj.archivo.url if adj.archivo else ''
    return {
        'id': adj.pk,
        'nombre': adj.nombre_original,
        'mime_type': adj.mime_type,
        'tamano_bytes': adj.tamano_bytes,
        'es_imagen': es_imagen,
        'es_pdf': es_pdf,
        'url': url,
        'url_preview': f'{url}?inline=1' if (url and (es_imagen or es_pdf)) else '',
        'url_descarga': f'{url}?download=1' if url else '',
    }


def obtener_lecturas_sala(sala_id: int) -> List[Dict[str, Any]]:
    from core.templatetags.auth_extras import user_display_name
    participantes = (
        ChatParticipante.objects.filter(sala_id=sala_id)
        .select_related('usuario')
        .order_by('fecha_union')
    )
    return [
        {
            'usuario_id': p.usuario_id,
            'nombre': user_display_name(p.usuario),
            'ultimo_leido_en': p.ultimo_leido_en,
        }
        for p in participantes
    ]


def serializar_mensaje_chat(
    msg: ChatMensaje,
    usuario_actual_id: Optional[int] = None,
    lecturas_participantes: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    adjuntos = [serializar_adjunto_chat(a) for a in msg.adjuntos.all()]
    fecha_local = timezone.localtime(msg.fecha_envio)

    visto_por = []
    total_destinatarios = 0
    if lecturas_participantes:
        for p in lecturas_participantes:
            if p['usuario_id'] == msg.emisor_id:
                continue
            total_destinatarios += 1
            leido_en = p.get('ultimo_leido_en')
            if leido_en and leido_en >= msg.fecha_envio:
                visto_por.append(p['nombre'])

    vistos_count = len(visto_por)
    visto = vistos_count > 0
    visto_por_todos = total_destinatarios > 0 and vistos_count >= total_destinatarios

    return {
        'id': msg.pk,
        'sala_id': msg.sala_id,
        'contenido': '' if msg.eliminado else msg.contenido,
        'eliminado': msg.eliminado,
        'fecha_envio': msg.fecha_envio.isoformat(),
        'hora': fecha_local.strftime('%H:%M'),
        'fecha_corta': fecha_local.strftime('%d/%m/%Y %H:%M'),
        'es_propio': bool(usuario_actual_id and msg.emisor_id == usuario_actual_id),
        'emisor': _info_usuario(msg.emisor),
        'adjuntos': adjuntos,
        'visto': visto,
        'visto_por_todos': visto_por_todos,
        'vistos_count': vistos_count,
        'total_destinatarios': total_destinatarios,
        'visto_por': visto_por,
    }


def contar_no_leidos_sala(participante: ChatParticipante) -> int:
    qs = ChatMensaje.objects.filter(sala_id=participante.sala_id, eliminado=False).exclude(
        emisor_id=participante.usuario_id
    )
    if participante.ultimo_leido_en:
        qs = qs.filter(fecha_envio__gt=participante.ultimo_leido_en)
    return qs.count()


def obtener_total_mensajes_no_leidos(usuario: User) -> int:
    if not usuario or not usuario.is_authenticated:
        return 0
    participaciones = ChatParticipante.objects.filter(
        usuario=usuario,
        sala__activa=True,
    ).only('sala_id', 'usuario_id', 'ultimo_leido_en')
    total = 0
    for p in participaciones:
        total += contar_no_leidos_sala(p)
    return total


def serializar_sala_para_usuario(sala: ChatSala, usuario: User, participante: Optional[ChatParticipante] = None) -> Dict[str, Any]:
    if participante is None:
        participante = ChatParticipante.objects.filter(sala=sala, usuario=usuario).first()

    participantes = list(
        ChatParticipante.objects.filter(sala=sala).select_related('usuario').order_by('fecha_union')
    )
    titulo = sala.nombre
    iniciales = 'CH'
    foto = None
    otro_usuario = None

    if sala.tipo == ChatSala.Tipo.DIRECTO:
        otros = [p.usuario for p in participantes if p.usuario_id != usuario.pk]
        target = otros[0] if otros else usuario
        info = _info_usuario(target)
        titulo = info['nombre']
        iniciales = info['iniciales']
        foto = info['foto']
        otro_usuario = info
    else:
        palabras = [w for w in (titulo or 'Canal').split() if w]
        iniciales = ''.join(w[0].upper() for w in palabras[:2]) or 'GR'

    ultimo_msg = (
        ChatMensaje.objects.filter(sala=sala, eliminado=False)
        .select_related('emisor')
        .prefetch_related('adjuntos')
        .order_by('-fecha_envio')
        .first()
    )
    preview = ''
    ultimo_hora = ''
    ultimo_es_propio = False
    ultimo_visto = False
    if ultimo_msg:
        if ultimo_msg.contenido:
            preview = ultimo_msg.contenido[:90]
        elif ultimo_msg.adjuntos.exists():
            preview = 'Archivo adjunto'
        ultimo_hora = timezone.localtime(ultimo_msg.fecha_envio).strftime('%H:%M')
        if ultimo_msg.emisor_id == usuario.pk:
            ultimo_es_propio = True
            ultimo_visto = any(
                p.usuario_id != usuario.pk and p.ultimo_leido_en and p.ultimo_leido_en >= ultimo_msg.fecha_envio
                for p in participantes
            )

    no_leidos = contar_no_leidos_sala(participante) if participante else 0

    return {
        'id': sala.pk,
        'tipo': sala.tipo,
        'nombre': titulo,
        'descripcion': sala.descripcion,
        'iniciales': iniciales,
        'foto': foto,
        'otro_usuario': otro_usuario,
        'total_participantes': len(participantes),
        'participantes': [_info_usuario(p.usuario) for p in participantes],
        'no_leidos': no_leidos,
        'ultimo_mensaje': preview,
        'ultimo_hora': ultimo_hora,
        'ultimo_es_propio': ultimo_es_propio,
        'ultimo_visto': ultimo_visto,
        'ultimo_mensaje_en': sala.ultimo_mensaje_en.isoformat() if sala.ultimo_mensaje_en else None,
        'es_admin': bool(participante and participante.es_admin),
    }


def listar_salas_usuario(usuario: User) -> List[Dict[str, Any]]:
    if not usuario or not usuario.is_authenticated:
        return []
    participaciones = (
        ChatParticipante.objects.filter(usuario=usuario, sala__activa=True)
        .select_related('sala', 'sala__gerencia')
        .order_by('-sala__ultimo_mensaje_en', '-sala__fecha_creacion')
    )
    return [serializar_sala_para_usuario(p.sala, usuario, participante=p) for p in participaciones]


@transaction.atomic
def obtener_o_crear_sala_directa(usuario_a: User, usuario_b: User) -> ChatSala:
    if not usuario_a or not usuario_b or not usuario_b.is_active:
        raise ValidationError('El destinatario no es válido o está inactivo.')
    if usuario_a.pk == usuario_b.pk:
        raise ValidationError('No puedes iniciar un chat directo contigo mismo.')

    clave = _clave_directa(usuario_a.pk, usuario_b.pk)
    sala, creada = ChatSala.objects.get_or_create(
        clave_directa=clave,
        defaults={
            'tipo': ChatSala.Tipo.DIRECTO,
            'creado_por': usuario_a,
            'activa': True,
        },
    )
    ahora = timezone.now()
    ChatParticipante.objects.get_or_create(
        sala=sala,
        usuario=usuario_a,
        defaults={'ultimo_leido_en': ahora},
    )
    ChatParticipante.objects.get_or_create(
        sala=sala,
        usuario=usuario_b,
        defaults={'ultimo_leido_en': ahora},
    )
    return sala


@transaction.atomic
def crear_sala_grupal(
    *,
    creador: User,
    nombre: str,
    participantes_ids: Iterable[int],
    descripcion: str = '',
    gerencia=None,
) -> ChatSala:
    if not (creador.is_superuser or tiene_permiso(creador, 'chat.crear_grupos')):
        raise PermissionDenied('No tienes permiso para crear canales grupales.')

    nombre = (nombre or '').strip()
    if not nombre:
        raise ValidationError('El nombre del canal grupal es obligatorio.')

    ids_limpios = {int(uid) for uid in (participantes_ids or []) if str(uid).isdigit()}
    ids_limpios.add(creador.pk)

    usuarios = list(User.objects.filter(pk__in=ids_limpios, is_active=True))
    if len(usuarios) < 2:
        raise ValidationError('Un canal grupal requiere al menos 2 participantes activos.')

    sala = ChatSala.objects.create(
        tipo=ChatSala.Tipo.GRUPO,
        nombre=nombre[:140],
        descripcion=(descripcion or '').strip()[:300],
        gerencia=gerencia,
        creado_por=creador,
        activa=True,
    )

    ahora = timezone.now()
    for u in usuarios:
        ChatParticipante.objects.create(
            sala=sala,
            usuario=u,
            es_admin=(u.pk == creador.pk),
            ultimo_leido_en=ahora,
        )

    enlace = reverse('chat_corporativo') + f'?sala={sala.pk}'
    for u in usuarios:
        if u.pk != creador.pk:
            crear_notificacion(
                usuario_destino=u,
                emisor=creador,
                modulo=Notificacion.Modulo.CHAT,
                nivel=Notificacion.Nivel.INFO,
                titulo=f'Te agregaron al canal "{sala.nombre}"',
                mensaje=f'Ya puedes participar en el canal grupal {sala.nombre}.',
                enlace=enlace,
            )

    return sala


def obtener_mensajes_sala(
    usuario: User,
    sala_id: int,
    limite: int = 50,
    antes_de_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    if not usuario_es_participante(usuario, sala_id):
        raise PermissionDenied('No tienes acceso a esta sala de chat.')

    limite = min(max(int(limite), 1), 100)
    qs = (
        ChatMensaje.objects.filter(sala_id=sala_id)
        .select_related('emisor')
        .prefetch_related('adjuntos')
        .order_by('-fecha_envio')
    )
    if antes_de_id:
        qs = qs.filter(pk__lt=antes_de_id)

    mensajes = list(qs[:limite])
    mensajes.reverse()
    lecturas = obtener_lecturas_sala(sala_id)
    return [
        serializar_mensaje_chat(m, usuario_actual_id=usuario.pk, lecturas_participantes=lecturas)
        for m in mensajes
    ]


@transaction.atomic
def enviar_mensaje_chat(
    *,
    usuario: User,
    sala_id: int,
    contenido: str = '',
    archivos: Optional[Iterable] = None,
) -> ChatMensaje:
    if not usuario_es_participante(usuario, sala_id):
        raise PermissionDenied('No eres participante de esta sala de chat.')

    contenido = (contenido or '').strip()
    archivos_validados = []
    for archivo in (archivos or []):
        if archivo:
            nombre, mime, tamano = validar_adjunto_seguro(archivo)
            archivos_validados.append((archivo, nombre, mime, tamano))

    if not contenido and not archivos_validados:
        raise ValidationError('Escribe un mensaje o adjunta un archivo para enviar.')

    sala = ChatSala.objects.select_for_update().get(pk=sala_id, activa=True)
    mensaje = ChatMensaje.objects.create(
        sala=sala,
        emisor=usuario,
        contenido=contenido,
    )

    for archivo, nombre, mime, tamano in archivos_validados:
        ChatAdjunto.objects.create(
            mensaje=mensaje,
            archivo=archivo,
            nombre_original=nombre,
            mime_type=mime,
            tamano_bytes=tamano,
        )

    ahora = timezone.now()
    sala.ultimo_mensaje_en = ahora
    sala.save(update_fields=['ultimo_mensaje_en'])

    ChatParticipante.objects.filter(sala=sala, usuario=usuario).update(ultimo_leido_en=ahora)

    mensaje_full = ChatMensaje.objects.select_related('emisor').prefetch_related('adjuntos').get(pk=mensaje.pk)
    payload_msg = serializar_mensaje_chat(mensaje_full)

    # 1. Difundir mensaje en tiempo real a la sala
    _emitir_a_sala(sala.pk, {
        'type': 'chat_mensaje',
        'mensaje': payload_msg,
    })

    # 2. Actualizar badge de chat en vivo para cada participante conectado
    participantes = list(
        ChatParticipante.objects.filter(sala=sala).select_related('usuario')
    )
    for part in participantes:
        if part.usuario_id == usuario.pk:
            continue
        total_no_leidos = obtener_total_mensajes_no_leidos(part.usuario)
        _emitir_evento_usuario(part.usuario_id, {
            'type': 'chat_alerta',
            'sala_id': sala.pk,
            'sala_nombre': sala.nombre if sala.tipo == ChatSala.Tipo.GRUPO else payload_msg['emisor']['nombre'],
            'mensaje': payload_msg,
            'chat_unread_count': total_no_leidos,
        })

    return mensaje_full


def marcar_sala_leida(usuario: User, sala_id: int) -> int:
    if not usuario_es_participante(usuario, sala_id):
        raise PermissionDenied('No tienes acceso a esta sala.')
    from core.templatetags.auth_extras import user_display_name
    ahora = timezone.now()
    ChatParticipante.objects.filter(sala_id=sala_id, usuario=usuario).update(ultimo_leido_en=ahora)
    total = obtener_total_mensajes_no_leidos(usuario)
    _emitir_evento_usuario(usuario.pk, {
        'type': 'chat_conteo',
        'chat_unread_count': total,
    })
    _emitir_a_sala(sala_id, {
        'type': 'chat_leido',
        'usuario_id': usuario.pk,
        'nombre': user_display_name(usuario),
        'leido_en': ahora.isoformat(),
    })
    return total
