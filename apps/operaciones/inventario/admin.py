from django.contrib import admin

from .models import Bodega, CategoriaProducto, EntregaEPP, MovimientoInventario, Producto, StockBodega


@admin.register(Bodega)
class BodegaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'tipo', 'faena', 'activo')
    list_filter = ('tipo', 'activo')
    search_fields = ('codigo', 'nombre')


@admin.register(CategoriaProducto)
class CategoriaProductoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'es_epp', 'activo')
    list_filter = ('es_epp', 'activo')


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('sku', 'nombre', 'categoria', 'unidad_medida', 'talla', 'stock_actual', 'stock_minimo', 'costo_promedio', 'activo')
    list_filter = ('categoria', 'unidad_medida', 'activo')
    search_fields = ('sku', 'nombre', 'talla')


@admin.register(StockBodega)
class StockBodegaAdmin(admin.ModelAdmin):
    list_display = ('bodega', 'producto', 'cantidad', 'updated_at')
    list_filter = ('bodega',)


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = ('fecha_movimiento', 'tipo', 'producto', 'cantidad', 'bodega_origen', 'bodega_destino', 'faena')
    list_filter = ('tipo', 'faena')
    search_fields = ('producto__sku', 'producto__nombre', 'observacion')


@admin.register(EntregaEPP)
class EntregaEPPAdmin(admin.ModelAdmin):
    list_display = ('fecha_entrega', 'colaborador', 'producto', 'talla_entregada', 'cantidad', 'motivo', 'bodega')
    list_filter = ('motivo', 'bodega', 'faena')
    search_fields = ('colaborador__rut', 'colaborador__nombre_completo', 'producto__sku')
