from django.contrib import admin

from .models import (
    ConsumoInsumoPacking,
    LineaPacking,
    OrdenMantenimientoPacking,
    OrdenTrabajoPacking,
    PalletPacking,
    ParteDiarioPacking,
)


@admin.register(LineaPacking)
class LineaPackingAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'faena', 'especie_principal', 'capacidad_cajas_hora', 'activo')
    list_filter = ('activo', 'faena')


@admin.register(OrdenTrabajoPacking)
class OrdenTrabajoPackingAdmin(admin.ModelAdmin):
    list_display = ('numero', 'faena', 'linea', 'especie', 'formato_caja', 'meta_cajas', 'fecha_programada', 'estado')
    list_filter = ('estado', 'faena', 'especie')


@admin.register(ParteDiarioPacking)
class ParteDiarioPackingAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'orden_trabajo', 'cuadrilla', 'dotacion_presente', 'cajas_producidas', 'pallets_armados')
    list_filter = ('fecha', 'orden_trabajo__faena')


@admin.register(ConsumoInsumoPacking)
class ConsumoInsumoPackingAdmin(admin.ModelAdmin):
    list_display = ('parte_diario', 'bodega', 'producto', 'cantidad_consumida')


@admin.register(PalletPacking)
class PalletPackingAdmin(admin.ModelAdmin):
    list_display = ('codigo_pallet', 'orden_trabajo', 'especie', 'calibre', 'cantidad_cajas', 'estado', 'fecha_armado')
    list_filter = ('estado', 'faena', 'especie')


@admin.register(OrdenMantenimientoPacking)
class OrdenMantenimientoPackingAdmin(admin.ModelAdmin):
    list_display = ('numero', 'faena', 'equipo', 'tipo', 'prioridad', 'estado', 'fecha_programada')
    list_filter = ('estado', 'prioridad', 'tipo', 'faena')
