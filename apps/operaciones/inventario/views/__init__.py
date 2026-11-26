from .bodegas_views import crear_bodega_view, toggle_bodega_view
from .epp_views import api_colaborador_tallas_view, entregar_epp_view, ficha_epp_colaborador_view
from .stock_views import (
    crear_producto_view,
    editar_producto_view,
    exportar_kardex_excel_view,
    exportar_stock_excel_view,
    generar_requisicion_reposicion_view,
    inventario_index_view,
    registrar_movimiento_view,
)

__all__ = [
    'inventario_index_view',
    'crear_bodega_view',
    'toggle_bodega_view',
    'crear_producto_view',
    'editar_producto_view',
    'registrar_movimiento_view',
    'generar_requisicion_reposicion_view',
    'exportar_stock_excel_view',
    'exportar_kardex_excel_view',
    'entregar_epp_view',
    'ficha_epp_colaborador_view',
    'api_colaborador_tallas_view',
]
