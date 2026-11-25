from django.contrib import admin

from .models import (
    CierreMensualAsistencia,
    IncidenciaAsistencia,
    MarcajeAsistencia,
    PerfilBiometricoColaborador,
    ReglaAsistencia,
)


@admin.register(ReglaAsistencia)
class ReglaAsistenciaAdmin(admin.ModelAdmin):
    list_display = ('nombre_turno', 'entrada_teorica', 'salida_teorica', 'holgura_atraso', 'activo')
    list_filter = ('activo',)
    search_fields = ('nombre_turno',)


@admin.register(PerfilBiometricoColaborador)
class PerfilBiometricoColaboradorAdmin(admin.ModelAdmin):
    list_display = ('colaborador', 'codigo_reloj', 'enrolado_huella', 'enrolado_facial', 'estado')
    list_filter = ('estado', 'enrolado_huella', 'enrolado_facial')
    search_fields = ('colaborador__nombre_completo', 'colaborador__rut', 'codigo_reloj')


@admin.register(MarcajeAsistencia)
class MarcajeAsistenciaAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'hora', 'colaborador', 'tipo', 'origen', 'minutos_atraso')
    list_filter = ('fecha', 'tipo', 'origen')
    search_fields = ('colaborador__nombre_completo', 'colaborador__rut')
    readonly_fields = ('hash_integridad', 'created_at')


@admin.register(IncidenciaAsistencia)
class IncidenciaAsistenciaAdmin(admin.ModelAdmin):
    list_display = ('colaborador', 'tipo', 'fecha_inicio', 'fecha_fin', 'horas_extra', 'estado')
    list_filter = ('tipo', 'estado')
    search_fields = ('colaborador__nombre_completo', 'colaborador__rut')


@admin.register(CierreMensualAsistencia)
class CierreMensualAsistenciaAdmin(admin.ModelAdmin):
    list_display = ('anio', 'mes', 'colaborador', 'dias_trabajados', 'horas_extra_aprobadas', 'cerrado')
    list_filter = ('anio', 'mes', 'cerrado')
    search_fields = ('colaborador__nombre_completo', 'colaborador__rut')
