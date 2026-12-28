from django.urls import path
from core.views_solicitudes import (
    solicitud_asignar_view,
    solicitud_cambiar_estado_view,
    solicitud_comentar_view,
    solicitud_crear_view,
    solicitud_descargar_adjunto_view,
    solicitud_detalle_view,
    solicitudes_index_view,
)

urlpatterns = [
    path('', solicitudes_index_view, name='solicitudes_index'),
    path('crear/', solicitud_crear_view, name='solicitud_crear'),
    path('<int:solicitud_id>/', solicitud_detalle_view, name='solicitud_detalle'),
    path('<int:solicitud_id>/estado/', solicitud_cambiar_estado_view, name='solicitud_cambiar_estado'),
    path('<int:solicitud_id>/asignar/', solicitud_asignar_view, name='solicitud_asignar'),
    path('<int:solicitud_id>/comentar/', solicitud_comentar_view, name='solicitud_comentar'),
    path('adjunto/<int:adjunto_id>/descargar/', solicitud_descargar_adjunto_view, name='solicitud_descargar_adjunto'),
]
