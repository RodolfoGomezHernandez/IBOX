from django.contrib import admin

from .models import OrdenCompra, OrdenCompraItem, Proveedor, RecepcionCompra, RequisicionCompra, RequisicionItem


class RequisicionItemInline(admin.TabularInline):
    model = RequisicionItem
    extra = 0


class OrdenCompraItemInline(admin.TabularInline):
    model = OrdenCompraItem
    extra = 0


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('rut', 'razon_social', 'rubro', 'condicion_pago', 'activo')
    list_filter = ('rubro', 'condicion_pago', 'activo')
    search_fields = ('rut', 'razon_social', 'nombre_fantasia')


@admin.register(RequisicionCompra)
class RequisicionCompraAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'faena', 'centro_costo', 'fecha_requerida', 'estado', 'solicitante')
    list_filter = ('estado', 'faena')
    inlines = (RequisicionItemInline,)


@admin.register(OrdenCompra)
class OrdenCompraAdmin(admin.ModelAdmin):
    list_display = ('numero', 'proveedor', 'bodega_destino', 'fecha_emision', 'estado', 'total_neto')
    list_filter = ('estado', 'bodega_destino')
    inlines = (OrdenCompraItemInline,)


@admin.register(RecepcionCompra)
class RecepcionCompraAdmin(admin.ModelAdmin):
    list_display = ('orden_compra', 'numero_documento', 'bodega', 'fecha_recepcion', 'recibido_por')
