from django.urls import path

from .views import (
    agregar_consumo_parte_view,
    cambiar_estado_ot_packing_view,
    cambiar_estado_pallet_view,
    cerrar_mantencion_packing_view,
    crear_linea_packing_view,
    crear_mantencion_packing_view,
    crear_ot_packing_view,
    crear_pallet_packing_view,
    detalle_ot_packing_view,
    exportar_partes_excel_view,
    produccion_index_view,
    registrar_parte_packing_view,
)

app_name = 'operaciones_produccion'

urlpatterns = [
    path('', produccion_index_view, name='index'),
    path('lineas/crear/', crear_linea_packing_view, name='crear_linea'),
    path('mantenimiento/crear/', crear_mantencion_packing_view, name='crear_mantencion'),
    path('mantenimiento/<int:mantencion_id>/cerrar/', cerrar_mantencion_packing_view, name='cerrar_mantencion'),
    path('ot/crear/', crear_ot_packing_view, name='crear_ot'),
    path('ot/<int:ot_id>/', detalle_ot_packing_view, name='detalle_ot'),
    path('ot/<int:ot_id>/cerrar/', cambiar_estado_ot_packing_view, name='cerrar_ot'),
    path('ot/<int:ot_id>/estado/', cambiar_estado_ot_packing_view, name='cambiar_estado_ot'),
    path('partes/registrar/', registrar_parte_packing_view, name='registrar_parte'),
    path('partes/<int:parte_id>/consumo/', agregar_consumo_parte_view, name='agregar_consumo_parte'),
    path('exportar/partes/', exportar_partes_excel_view, name='exportar_partes'),
    path('pallets/crear/', crear_pallet_packing_view, name='crear_pallet'),
    path('pallets/<int:pallet_id>/estado/', cambiar_estado_pallet_view, name='cambiar_estado_pallet'),
]
