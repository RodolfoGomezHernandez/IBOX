"""
Enrutamiento WebSocket (ASGI) para los módulos transversales de BOPS ERP.
"""

from django.urls import re_path
from core.consumers import ChatSalaConsumer, NotificacionesConsumer

websocket_urlpatterns = [
    re_path(r'^ws/notificaciones/$', NotificacionesConsumer.as_asgi()),
    re_path(r'^ws/chat/sala/(?P<sala_id>\d+)/$', ChatSalaConsumer.as_asgi()),
]
