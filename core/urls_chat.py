from django.urls import path
from core.views_chat import (
    chat_corporativo_view,
    chat_crear_grupo_api,
    chat_descargar_adjunto_view,
    chat_iniciar_directo_api,
    chat_marcar_leida_api,
    chat_mensajes_api,
    chat_salas_api,
    chat_usuarios_api,
)

urlpatterns = [
    path('', chat_corporativo_view, name='chat_corporativo'),
    path('api/salas/', chat_salas_api, name='chat_salas_api'),
    path('api/usuarios/', chat_usuarios_api, name='chat_usuarios_api'),
    path('api/directo/', chat_iniciar_directo_api, name='chat_iniciar_directo_api'),
    path('api/grupos/', chat_crear_grupo_api, name='chat_crear_grupo_api'),
    path('api/salas/<int:sala_id>/mensajes/', chat_mensajes_api, name='chat_mensajes_api'),
    path('api/salas/<int:sala_id>/leer/', chat_marcar_leida_api, name='chat_marcar_leida_api'),
    path('adjunto/<int:adjunto_id>/descargar/', chat_descargar_adjunto_view, name='chat_descargar_adjunto'),
]
