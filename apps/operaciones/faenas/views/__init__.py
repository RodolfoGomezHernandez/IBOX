from .cuadrillas_views import (
    asignar_cuadrilla_view,
    crear_cuadrilla_view,
    desasignar_cuadrilla_view,
)
from .faenas_views import (
    crear_faena_view,
    editar_faena_view,
    faena_detalle_view,
    faenas_index_view,
    toggle_faena_operaciones_view,
)

__all__ = [
    'faenas_index_view',
    'faena_detalle_view',
    'crear_faena_view',
    'editar_faena_view',
    'toggle_faena_operaciones_view',
    'crear_cuadrilla_view',
    'asignar_cuadrilla_view',
    'desasignar_cuadrilla_view',
]
