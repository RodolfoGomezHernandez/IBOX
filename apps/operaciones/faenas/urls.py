from django.urls import path

from .views import (
    asignar_cuadrilla_view,
    crear_cuadrilla_view,
    crear_faena_view,
    desasignar_cuadrilla_view,
    editar_faena_view,
    faena_detalle_view,
    faenas_index_view,
    toggle_faena_operaciones_view,
)

app_name = 'operaciones_faenas'

urlpatterns = [
    path('', faenas_index_view, name='index'),
    path('crear/', crear_faena_view, name='crear_faena'),
    path('<int:faena_id>/', faena_detalle_view, name='detalle_faena'),
    path('<int:faena_id>/editar/', editar_faena_view, name='editar_faena'),
    path('<int:faena_id>/toggle/', toggle_faena_operaciones_view, name='toggle_faena'),
    path('cuadrillas/crear/', crear_cuadrilla_view, name='crear_cuadrilla'),
    path('asignaciones/crear/', asignar_cuadrilla_view, name='asignar_cuadrilla'),
    path('asignaciones/<int:asignacion_id>/desasignar/', desasignar_cuadrilla_view, name='desasignar_cuadrilla'),
]
