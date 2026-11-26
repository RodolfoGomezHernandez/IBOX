from datetime import date
from django.db import models

from apps.administracion_finanzas.rrhh.models import normalizar_texto_match


class Faena(models.Model):
    """Faena operativa, planta de packing o centro de trabajo propio de Operaciones."""

    class TipoFaena(models.TextChoices):
        PLANTA_PACKING = 'PLANTA_PACKING', 'Planta de Packing'
        PLANTA_PROCESO = 'PLANTA_PROCESO', 'Planta de Proceso'
        CAMPO = 'CAMPO', 'Faena Agrícola / Campo'
        TALLER = 'TALLER', 'Mantenimiento y Talleres'
        BODEGA = 'BODEGA', 'Centro Logístico / Bodega'

    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.CASCADE,
        related_name='faenas',
        verbose_name='Temporada / Campaña',
    )
    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, db_index=True)
    codigo = models.CharField(max_length=30, blank=True, null=True)
    tipo = models.CharField(
        max_length=20,
        choices=TipoFaena.choices,
        default=TipoFaena.PLANTA_PACKING,
        db_index=True,
    )
    centro_costo = models.ForeignKey(
        'dotacion.CentroCosto',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='faenas_operativas',
        verbose_name='Centro de Costo por defecto',
    )
    responsable = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='faenas_responsable',
        verbose_name='Jefe de Faena / Planta',
    )
    ubicacion = models.CharField(max_length=200, blank=True, default='')
    capacidad_diaria_cajas = models.PositiveIntegerField(
        default=0,
        help_text='Capacidad operativa estimada de cajas por jornada (orientado a packing).',
    )
    descripcion = models.CharField(max_length=255, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    orden = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.temporada_id:
            from apps.administracion_finanzas.personas.models import Temporada
            temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
            if not temp_def:
                temp_def = Temporada.objects.create(
                    nombre='TEMPORADA BASE',
                    fecha_inicio=date.today(),
                    estado='EN_CURSO',
                    es_vigente_defecto=True,
                )
            self.temporada = temp_def
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        if self.codigo:
            self.codigo = self.codigo.strip().upper()
        super().save(*args, **kwargs)
        from apps.operaciones.faenas.services.faenas_service import resolver_faena_estandar
        resolver_faena_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        from apps.operaciones.faenas.services.faenas_service import resolver_faena_estandar
        resolver_faena_estandar.cache_clear()

    def __str__(self):
        return f'{self.codigo} - {self.nombre}' if self.codigo else self.nombre

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Faena'
        verbose_name_plural = 'Faenas'
        constraints = [
            models.UniqueConstraint(fields=['temporada', 'nombre'], name='oper_faena_unica_por_temporada'),
            models.UniqueConstraint(fields=['temporada', 'nombre_normalizado'], name='oper_faena_norm_unica_por_temporada'),
        ]


class Cuadrilla(models.Model):
    """Equipo o línea de trabajo operativo dentro de una Faena (ej. Línea de Embalaje)."""

    faena = models.ForeignKey(
        Faena,
        on_delete=models.CASCADE,
        related_name='cuadrillas',
    )
    nombre = models.CharField(max_length=120)
    codigo = models.CharField(max_length=30, blank=True, default='')
    linea_packing = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text='Línea o área de packing asociada (ej. Selección, Calibradora, Embalaje, Paletizado).',
    )
    turno = models.ForeignKey(
        'dotacion.Turno',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cuadrillas_operativas',
    )
    supervisor = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cuadrillas_supervisadas',
    )
    dotacion_objetivo = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.codigo = (self.codigo or '').strip().upper()
        self.linea_packing = (self.linea_packing or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nombre} ({self.faena.nombre})'

    class Meta:
        ordering = ['faena__orden', 'nombre']
        verbose_name = 'Cuadrilla'
        verbose_name_plural = 'Cuadrillas'
        unique_together = ('faena', 'nombre')


class AsignacionCuadrilla(models.Model):
    """Asignación operativa de un Colaborador (RRHH) a una Cuadrilla de Operaciones."""

    class RolCuadrilla(models.TextChoices):
        JEFE_LINEA = 'JEFE_LINEA', 'Jefe de Línea'
        SELECCIONADOR = 'SELECCIONADOR', 'Seleccionador(a)'
        EMBALADOR = 'EMBALADOR', 'Embalador(a)'
        PALETIZADOR = 'PALETIZADOR', 'Paletizador / Frío'
        CONTROL_CALIDAD = 'CONTROL_CALIDAD', 'Control de Calidad'
        OPERADOR = 'OPERADOR', 'Operador Maquinaria / Grúa'
        APOYO = 'APOYO', 'Apoyo Logístico / Abastecimiento'

    cuadrilla = models.ForeignKey(
        Cuadrilla,
        on_delete=models.CASCADE,
        related_name='asignaciones',
    )
    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='asignaciones_cuadrilla',
    )
    rol_en_cuadrilla = models.CharField(
        max_length=30,
        choices=RolCuadrilla.choices,
        default=RolCuadrilla.EMBALADOR,
    )
    fecha_inicio = models.DateField(default=date.today)
    fecha_fin = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True, db_index=True)
    observacion = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.colaborador.nombre_completo} -> {self.cuadrilla.nombre}'

    class Meta:
        ordering = ['-activo', '-fecha_inicio', 'colaborador__nombre_completo']
        verbose_name = 'Asignación a Cuadrilla'
        verbose_name_plural = 'Asignaciones a Cuadrillas'
