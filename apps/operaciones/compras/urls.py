from django.urls import path

from .views import (
    agregar_item_oc_view,
    agregar_item_requisicion_view,
    anular_oc_view,
    compras_index_view,
    convertir_requisicion_oc_view,
    crear_oc_view,
    crear_proveedor_view,
    crear_requisicion_view,
    detalle_oc_view,
    detalle_requisicion_view,
    exportar_ocs_excel_view,
    recepcionar_oc_view,
    resolver_requisicion_view,
    toggle_proveedor_view,
)

app_name = 'operaciones_compras'

urlpatterns = [
    path('', compras_index_view, name='index'),
    path('exportar/oc/', exportar_ocs_excel_view, name='exportar_ocs'),
    path('proveedores/crear/', crear_proveedor_view, name='crear_proveedor'),
    path('proveedores/<int:proveedor_id>/toggle/', toggle_proveedor_view, name='toggle_proveedor'),
    path('requisiciones/crear/', crear_requisicion_view, name='crear_requisicion'),
    path('requisiciones/<int:requisicion_id>/', detalle_requisicion_view, name='detalle_requisicion'),
    path('requisiciones/<int:requisicion_id>/agregar-item/', agregar_item_requisicion_view, name='agregar_item_requisicion'),
    path('requisiciones/<int:requisicion_id>/resolver/', resolver_requisicion_view, name='resolver_requisicion'),
    path('requisiciones/<int:requisicion_id>/convertir-oc/', convertir_requisicion_oc_view, name='convertir_requisicion_oc'),
    path('oc/crear/', crear_oc_view, name='crear_oc'),
    path('oc/<int:oc_id>/', detalle_oc_view, name='detalle_oc'),
    path('oc/<int:oc_id>/agregar-item/', agregar_item_oc_view, name='agregar_item_oc'),
    path('oc/<int:oc_id>/recepcionar/', recepcionar_oc_view, name='recepcionar_oc'),
    path('oc/<int:oc_id>/anular/', anular_oc_view, name='anular_oc'),
]
