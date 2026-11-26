from .dashboard_views import produccion_index_view
from .lineas_mantenimiento_views import (
    cerrar_mantencion_packing_view,
    crear_linea_packing_view,
    crear_mantencion_packing_view,
)
from .ot_views import (
    cambiar_estado_ot_packing_view,
    crear_ot_packing_view,
    detalle_ot_packing_view,
)
from .pallets_views import cambiar_estado_pallet_view, crear_pallet_packing_view
from .partes_views import (
    agregar_consumo_parte_view,
    exportar_partes_excel_view,
    registrar_parte_packing_view,
)

__all__ = [
    'produccion_index_view',
    'crear_linea_packing_view',
    'crear_mantencion_packing_view',
    'cerrar_mantencion_packing_view',
    'crear_ot_packing_view',
    'detalle_ot_packing_view',
    'cambiar_estado_ot_packing_view',
    'registrar_parte_packing_view',
    'agregar_consumo_parte_view',
    'exportar_partes_excel_view',
    'crear_pallet_packing_view',
    'cambiar_estado_pallet_view',
]
