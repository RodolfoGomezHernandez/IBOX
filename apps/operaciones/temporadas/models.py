from django.conf import settings
from django.db import models

from apps.administracion_finanzas.personas.models import Temporada


class HistorialAperturaTemporada(models.Model):
    """
    Registro de trazabilidad de cada apertura o clonación de temporada ejecutada
    por la Gerencia de Operaciones. Documenta qué datos fueron heredados desde
    una campaña anterior (contratos indefinidos, faenas, cuadrillas).
    """

    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.CASCADE,
        related_name='historial_aperturas',
        verbose_name='Temporada Creada',
    )
    temporada_origen = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aperturas_derivadas',
        verbose_name='Temporada de Origen',
    )
    ejecutado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aperturas_temporada_ejecutadas',
        verbose_name='Ejecutado por',
    )
    colaboradores_heredados = models.PositiveIntegerField(default=0)
    faenas_clonadas = models.PositiveIntegerField(default=0)
    cuadrillas_clonadas = models.PositiveIntegerField(default=0)
    observaciones = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Historial de Apertura de Temporada'
        verbose_name_plural = 'Historial de Aperturas de Temporada'

    def __str__(self):
        origen = self.temporada_origen.nombre if self.temporada_origen else 'Desde cero'
        return f'Apertura {self.temporada.nombre} ({origen})'


__all__ = ['Temporada', 'HistorialAperturaTemporada']
