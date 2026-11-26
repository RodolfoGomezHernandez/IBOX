from .oc_views import (
    agregar_item_oc_view,
    anular_oc_view,
    crear_oc_view,
    detalle_oc_view,
    recepcionar_oc_view,
)
from .panel_views import compras_index_view, exportar_ocs_excel_view
from .proveedores_views import crear_proveedor_view, toggle_proveedor_view
from .requisiciones_views import (
    agregar_item_requisicion_view,
    convertir_requisicion_oc_view,
    crear_requisicion_view,
    detalle_requisicion_view,
    resolver_requisicion_view,
)

__all__ = [
    'compras_index_view',
    'exportar_ocs_excel_view',
    'crear_proveedor_view',
    'toggle_proveedor_view',
    'crear_requisicion_view',
    'detalle_requisicion_view',
    'agregar_item_requisicion_view',
    'resolver_requisicion_view',
    'convertir_requisicion_oc_view',
    'crear_oc_view',
    'detalle_oc_view',
    'agregar_item_oc_view',
    'recepcionar_oc_view',
    'anular_oc_view',
]
