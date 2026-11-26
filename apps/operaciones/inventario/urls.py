from django.urls import path

from .views import (
    api_colaborador_tallas_view,
    crear_bodega_view,
    crear_producto_view,
    editar_producto_view,
    entregar_epp_view,
    exportar_kardex_excel_view,
    exportar_stock_excel_view,
    ficha_epp_colaborador_view,
    generar_requisicion_reposicion_view,
    inventario_index_view,
    registrar_movimiento_view,
    toggle_bodega_view,
)

app_name = 'operaciones_inventario'

urlpatterns = [
    path('', inventario_index_view, name='index'),
    path('bodegas/crear/', crear_bodega_view, name='crear_bodega'),
    path('bodegas/<int:bodega_id>/toggle/', toggle_bodega_view, name='toggle_bodega'),
    path('productos/crear/', crear_producto_view, name='crear_producto'),
    path('productos/<int:producto_id>/editar/', editar_producto_view, name='editar_producto'),
    path('productos/<int:producto_id>/reponer/', generar_requisicion_reposicion_view, name='reponer_producto'),
    path('movimientos/registrar/', registrar_movimiento_view, name='registrar_movimiento'),
    path('exportar/stock/', exportar_stock_excel_view, name='exportar_stock'),
    path('exportar/kardex/', exportar_kardex_excel_view, name='exportar_kardex'),
    path('epp/entregar/', entregar_epp_view, name='entregar_epp'),
    path('epp/colaborador/<str:rut>/', ficha_epp_colaborador_view, name='ficha_epp_colaborador'),
    path('api/colaborador/<str:rut>/tallas/', api_colaborador_tallas_view, name='api_colaborador_tallas'),
]
