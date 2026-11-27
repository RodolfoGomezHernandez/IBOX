from django.contrib import admin

from .models import (
    ModificacionLaboral,
    CargoEstandar,
    CargoPendienteHomologacion,
    Colaborador,
    RotacionMensual,
    Region,
    Ciudad,
    Comuna,
    Sector,
)


@admin.register(Colaborador)
class ColaboradorAdmin(admin.ModelAdmin):
    list_display = (
        'rut',
        'nombre_completo',
        'cargo',
        'cargo_estandar',
        'faena',
        'centro_costo',
        'nacionalidad',
        'sexo',
        'edad',
        'bloqueado',
        'rol_privado',
        'estado',
    )
    search_fields = ('rut', 'nombre_completo', 'email', 'cargo', 'cargo_estandar__nombre')
    list_filter = (
        'estado',
        'cargo_estandar',
        'sexo',
        'nacionalidad',
        'comuna',
        'escolaridad',
        'bloqueado',
        'rol_privado',
        'centro_costo',
        'fecha_ingreso',
    )
    autocomplete_fields = ('cargo_estandar',)

    def edad(self, obj):
        return obj.edad

    edad.short_description = 'Edad'


@admin.register(RotacionMensual)
class RotacionMensualAdmin(admin.ModelAdmin):
    list_display = ('anio', 'mes_nombre', 'porcentaje', 'updated_at')
    list_filter = ('anio', 'mes')
    ordering = ('-anio', '-mes')
    search_fields = ('anio',)


@admin.register(CargoEstandar)
class CargoEstandarAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'nombre_normalizado', 'activo', 'updated_at')
    search_fields = ('nombre', 'nombre_normalizado', 'aliases')
    list_filter = ('activo',)


@admin.register(CargoPendienteHomologacion)
class CargoPendienteHomologacionAdmin(admin.ModelAdmin):
    list_display = ('nombre_original', 'veces_visto', 'ultimo_origen', 'last_seen_at')
    search_fields = ('nombre_original', 'nombre_normalizado', 'ultimo_origen')


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ('orden', 'nombre', 'codigo', 'activo', 'updated_at')
    search_fields = ('nombre', 'codigo')
    list_filter = ('activo',)
    ordering = ('orden', 'nombre')


@admin.register(Ciudad)
class CiudadAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'region', 'activo', 'updated_at')
    search_fields = ('nombre', 'region__nombre')
    list_filter = ('activo', 'region')


@admin.register(Comuna)
class ComunaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'ciudad', 'codigo', 'activo', 'updated_at')
    search_fields = ('nombre', 'ciudad__nombre', 'codigo')
    list_filter = ('activo', 'ciudad')


@admin.register(Sector)
class SectorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'comuna', 'codigo', 'activo', 'updated_at')
    search_fields = ('nombre', 'comuna__nombre', 'codigo')
    list_filter = ('activo', 'comuna')




@admin.register(ModificacionLaboral)
class ModificacionLaboralAdmin(admin.ModelAdmin):
    list_display = (
        'colaborador',
        'concepto',
        'resumen_cambio',
        'fecha_aplicacion',
        'genera_anexo',
        'modificado_por',
        'created_at',
    )
    list_filter = ('concepto', 'genera_anexo', 'fecha_aplicacion')
    search_fields = ('colaborador__rut', 'colaborador__nombre_completo', 'motivo')
    readonly_fields = ('created_at', 'lote_id')
