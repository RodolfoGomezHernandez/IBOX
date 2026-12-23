from django.contrib import admin

from .models import HistorialAperturaTemporada


@admin.register(HistorialAperturaTemporada)
class HistorialAperturaTemporadaAdmin(admin.ModelAdmin):
    list_display = (
        'temporada',
        'temporada_origen',
        'colaboradores_heredados',
        'faenas_clonadas',
        'cuadrillas_clonadas',
        'ejecutado_por',
        'created_at',
    )
    list_filter = ('temporada', 'temporada_origen')
    search_fields = ('temporada__nombre', 'temporada_origen__nombre', 'observaciones')
