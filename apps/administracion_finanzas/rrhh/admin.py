from django.contrib import admin

from .models import (
    Faena,
    ModificacionLaboral,
    CargoEstandar,
    CargoPendienteHomologacion,
    Colaborador,
    PerfilCargo,
    PerfilCargoCompetencia,
    PerfilCargoFuncionPrincipal,
    PerfilCargoObjetivoEspecifico,
    PerfilCargoRelacion,
    PerfilCargoSistemaGestionItem,
    RotacionMensual,
    Region,
    Ciudad,
    Comuna,
    Sector,
)


class PerfilCargoObjetivoInline(admin.TabularInline):
    model = PerfilCargoObjetivoEspecifico
    extra = 0


class PerfilCargoFuncionInline(admin.TabularInline):
    model = PerfilCargoFuncionPrincipal
    extra = 0


class PerfilCargoRelacionInline(admin.TabularInline):
    model = PerfilCargoRelacion
    extra = 0


class PerfilCargoSistemaGestionInline(admin.TabularInline):
    model = PerfilCargoSistemaGestionItem
    extra = 0


class PerfilCargoCompetenciaInline(admin.TabularInline):
    model = PerfilCargoCompetencia
    extra = 0


@admin.register(Colaborador)
class ColaboradorAdmin(admin.ModelAdmin):
    list_display = (
        'rut',
        'nombre_completo',
        'cargo',
        'cargo_estandar',
        'faena',
        'faena',
        'perfil_cargo',
        'modo_asignacion_perfil',
        'centro_costo',
        'nacionalidad',
        'sexo',
        'edad',
        'bloqueado',
        'rol_privado',
        'estado',
    )
    search_fields = ('rut', 'nombre_completo', 'email', 'cargo', 'cargo_estandar__nombre', 'perfil_cargo__nombre_cargo')
    list_filter = (
        'estado',
        'modo_asignacion_perfil',
        'perfil_cargo',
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
    autocomplete_fields = ('perfil_cargo', 'cargo_estandar')

    def edad(self, obj):
        return obj.edad

    edad.short_description = 'Edad'


@admin.register(PerfilCargo)
class PerfilCargoAdmin(admin.ModelAdmin):
    list_display = (
        'nombre_cargo',
        'cargo_estandar',
        'gerencia',
        'area',
        'jefatura_colaborador',
        'depende_de',
        'ocupantes',
        'activo',
    )
    search_fields = ('nombre_cargo', 'cargo_estandar__nombre', 'gerencia', 'area', 'depende_de', 'jefatura_colaborador__nombre_completo')
    list_filter = ('activo', 'gerencia')
    autocomplete_fields = ('jefatura_colaborador', 'cargo_estandar')
    filter_horizontal = ('colaboradores_a_cargo',)
    inlines = (
        PerfilCargoObjetivoInline,
        PerfilCargoFuncionInline,
        PerfilCargoRelacionInline,
        PerfilCargoSistemaGestionInline,
        PerfilCargoCompetenciaInline,
    )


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




@admin.register(Faena)
class FaenaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'temporada', 'activo', 'orden')
    list_filter = ('activo', 'temporada')
    search_fields = ('nombre', 'codigo')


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
