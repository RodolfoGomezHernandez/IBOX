"""
Consumers WebSocket (Django Channels) para Notificaciones, Presencia y Chat Corporativo.
"""

import json
from collections import defaultdict
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer


# Conteo ligero de conexiones activas por usuario para presencia básica en vivo
_CONEXIONES_ACTIVAS = defaultdict(int)


def obtener_usuarios_conectados_ids():
    return [uid for uid, count in _CONEXIONES_ACTIVAS.items() if count > 0]


class NotificacionesConsumer(AsyncWebsocketConsumer):
    """
    Canal personal del usuario (`user_<id>`) para recibir notificaciones en tiempo real,
    actualizaciones de badges de chat y cambios de presencia básica.
    """

    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        self.user = user
        self.user_group = f'user_{user.pk}'
        self.presencia_group = 'bops_presencia'

        await self.channel_layer.group_add(self.user_group, self.channel_name)
        await self.channel_layer.group_add(self.presencia_group, self.channel_name)
        await self.accept()

        estaba_offline = _CONEXIONES_ACTIVAS[user.pk] == 0
        _CONEXIONES_ACTIVAS[user.pk] += 1

        # Enviar estado inicial de badges + usuarios conectados
        estado = await self._obtener_estado_inicial(user)
        await self.send(text_data=json.dumps({
            'event': 'estado_inicial',
            'unread_notifications': estado['unread_notifications'],
            'unread_chat': estado['unread_chat'],
            'online_users': obtener_usuarios_conectados_ids(),
        }))

        if estaba_offline:
            await self.channel_layer.group_send(self.presencia_group, {
                'type': 'presencia_cambio',
                'usuario_id': user.pk,
                'online': True,
            })

    async def disconnect(self, close_code):
        user = getattr(self, 'user', None)
        if not user or not user.is_authenticated:
            return

        await self.channel_layer.group_discard(self.user_group, self.channel_name)
        await self.channel_layer.group_discard(self.presencia_group, self.channel_name)

        _CONEXIONES_ACTIVAS[user.pk] = max(0, _CONEXIONES_ACTIVAS[user.pk] - 1)
        if _CONEXIONES_ACTIVAS[user.pk] == 0:
            _CONEXIONES_ACTIVAS.pop(user.pk, None)
            await self.channel_layer.group_send(self.presencia_group, {
                'type': 'presencia_cambio',
                'usuario_id': user.pk,
                'online': False,
            })

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            data = json.loads(text_data)
        except (ValueError, TypeError):
            return
        if data.get('action') == 'ping':
            await self.send(text_data=json.dumps({'event': 'pong'}))

    async def notificacion_nueva(self, event):
        await self.send(text_data=json.dumps({
            'event': 'notificacion_nueva',
            'notificacion': event['notificacion'],
            'unread_count': event['unread_count'],
        }))

    async def notificacion_conteo(self, event):
        await self.send(text_data=json.dumps({
            'event': 'notificacion_conteo',
            'unread_count': event['unread_count'],
        }))

    async def chat_alerta(self, event):
        await self.send(text_data=json.dumps({
            'event': 'chat_alerta',
            'sala_id': event['sala_id'],
            'sala_nombre': event['sala_nombre'],
            'mensaje': event['mensaje'],
            'chat_unread_count': event['chat_unread_count'],
        }))

    async def chat_conteo(self, event):
        await self.send(text_data=json.dumps({
            'event': 'chat_conteo',
            'chat_unread_count': event['chat_unread_count'],
        }))

    async def presencia_cambio(self, event):
        await self.send(text_data=json.dumps({
            'event': 'presencia_cambio',
            'usuario_id': event['usuario_id'],
            'online': event['online'],
        }))

    @database_sync_to_async
    def _obtener_estado_inicial(self, user):
        from core.services.notificaciones import obtener_conteo_no_leidas
        from core.services.chat import obtener_total_mensajes_no_leidos
        return {
            'unread_notifications': obtener_conteo_no_leidas(user),
            'unread_chat': obtener_total_mensajes_no_leidos(user),
        }


class ChatSalaConsumer(AsyncWebsocketConsumer):
    """
    Canal en tiempo real para una sala de Chat Corporativo (`chat_sala_<id>`).
    Valida pertenencia estricta a la sala al conectar (anti-IDOR).
    """

    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        try:
            self.sala_id = int(self.scope['url_route']['kwargs']['sala_id'])
        except (KeyError, ValueError, TypeError):
            await self.close(code=4400)
            return

        es_miembro = await self._verificar_participante(user, self.sala_id)
        if not es_miembro:
            await self.close(code=4403)
            return

        self.user = user
        self.room_group = f'chat_sala_{self.sala_id}'
        await self.channel_layer.group_add(self.room_group, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        room_group = getattr(self, 'room_group', None)
        if room_group:
            await self.channel_layer.group_discard(room_group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            data = json.loads(text_data)
        except (ValueError, TypeError):
            return

        action = data.get('action')
        if action == 'typing':
            nombre = await self._obtener_nombre_usuario(self.user)
            await self.channel_layer.group_send(self.room_group, {
                'type': 'chat_typing',
                'usuario_id': self.user.pk,
                'nombre': nombre,
                'escribiendo': bool(data.get('escribiendo', False)),
            })
        elif action == 'leer':
            await self._marcar_leida(self.user, self.sala_id)
        elif action == 'mensaje':
            contenido = (data.get('contenido') or '').strip()
            if contenido:
                await self._enviar_mensaje(self.user, self.sala_id, contenido)

    async def chat_mensaje(self, event):
        msg = dict(event['mensaje'])
        msg['es_propio'] = (msg.get('emisor', {}).get('id') == self.user.pk)
        await self.send(text_data=json.dumps({
            'event': 'chat_mensaje',
            'mensaje': msg,
        }))

    async def chat_typing(self, event):
        if event['usuario_id'] == self.user.pk:
            return
        await self.send(text_data=json.dumps({
            'event': 'chat_typing',
            'usuario_id': event['usuario_id'],
            'nombre': event['nombre'],
            'escribiendo': event['escribiendo'],
        }))

    async def chat_leido(self, event):
        await self.send(text_data=json.dumps({
            'event': 'chat_leido',
            'usuario_id': event['usuario_id'],
            'nombre': event.get('nombre', ''),
            'leido_en': event['leido_en'],
        }))

    @database_sync_to_async
    def _verificar_participante(self, user, sala_id):
        from core.services.chat import usuario_es_participante
        return usuario_es_participante(user, sala_id)

    @database_sync_to_async
    def _obtener_nombre_usuario(self, user):
        from core.templatetags.auth_extras import user_display_name
        return user_display_name(user)

    @database_sync_to_async
    def _marcar_leida(self, user, sala_id):
        from core.services.chat import marcar_sala_leida
        return marcar_sala_leida(user, sala_id)

    @database_sync_to_async
    def _enviar_mensaje(self, user, sala_id, contenido):
        from core.services.chat import enviar_mensaje_chat
        return enviar_mensaje_chat(usuario=user, sala_id=sala_id, contenido=contenido)
