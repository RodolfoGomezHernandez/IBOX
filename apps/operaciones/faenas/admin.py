from django.contrib import admin

from .models import AsignacionCuadrilla, Cuadrilla, Faena


@admin.register(Faena)
class FaenaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'tipo', 'temporada', 'centro_costo', 'activo', 'orden')
    list_filter = ('activo', 'tipo', 'temporada')
    search_fields = ('nombre', 'codigo')


@admin.register(Cuadrilla)
class CuadrillaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'faena', 'linea_packing', 'turno', 'dotacion_objetivo', 'activo')
    list_filter = ('activo', 'faena')
    search_fields = ('nombre', 'codigo', 'linea_packing')


@admin.register(AsignacionCuadrilla)
class AsignacionCuadrillaAdmin(admin.ModelAdmin):
    list_display = ('colaborador', 'cuadrilla', 'rol_en_cuadrilla', 'fecha_inicio', 'activo')
    list_filter = ('activo', 'rol_en_cuadrilla', 'cuadrilla__faena')
    search_fields = ('colaborador__rut', 'colaborador__nombre_completo', 'cuadrilla__nombre')
