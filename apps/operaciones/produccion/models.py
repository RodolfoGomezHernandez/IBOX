from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class LineaPacking(models.Model):
    """Línea de proceso o embalaje dentro de una Faena / Planta de Packing."""

    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.CASCADE,
        related_name='lineas_packing',
    )
    codigo = models.CharField(max_length=30)
    nombre = models.CharField(max_length=120)
    especie_principal = models.CharField(
        max_length=60,
        blank=True,
        default='',
        help_text='Ej: CEREZA, CIRUELA, UVA, ARANDANO, MANZANA.',
    )
    capacidad_cajas_hora = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.codigo = (self.codigo or '').strip().upper()
        self.nombre = (self.nombre or '').strip().upper()
        self.especie_principal = (self.especie_principal or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.codigo} - {self.nombre} ({self.faena.nombre})'

    class Meta:
        ordering = ['faena__orden', 'codigo', 'nombre']
        verbose_name = 'Línea de Packing'
        verbose_name_plural = 'Líneas de Packing'
        unique_together = ('faena', 'codigo')


class OrdenTrabajoPacking(models.Model):
    """Orden de Trabajo (OT) de embalaje / proceso en Planta de Packing."""

    class Estado(models.TextChoices):
        PROGRAMADA = 'PROGRAMADA', 'Programada'
        EN_PROCESO = 'EN_PROCESO', 'En Proceso'
        PAUSADA = 'PAUSADA', 'Pausada'
        CERRADA = 'CERRADA', 'Cerrada'
        ANULADA = 'ANULADA', 'Anulada'

    numero = models.CharField(max_length=30, unique=True, blank=True)
    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_packing',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.PROTECT,
        related_name='ordenes_packing',
    )
    linea = models.ForeignKey(
        LineaPacking,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_packing',
    )
    centro_costo = models.ForeignKey(
        'dotacion.CentroCosto',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_packing',
    )
    turno = models.ForeignKey(
        'dotacion.Turno',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_packing',
    )
    responsable = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_packing_responsable',
    )
    especie = models.CharField(max_length=60, help_text='Ej: CEREZA, CIRUELA, UVA.')
    variedad = models.CharField(max_length=80, blank=True, default='', help_text='Ej: SANTINA, LAPINS, REGINA.')
    formato_caja = models.CharField(max_length=80, help_text='Ej: CAJA 5 KG, CAJA 2.5 KG, CLAMSHELL 12X125G.')
    calibre_objetivo = models.CharField(max_length=40, blank=True, default='', help_text='Ej: J, XL, 2J, 3J.')
    lote_productor = models.CharField(max_length=80, blank=True, default='')
    meta_cajas = models.PositiveIntegerField(default=0)
    fecha_programada = models.DateField(default=date.today, db_index=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PROGRAMADA, db_index=True)
    observacion = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def total_cajas_producidas(self):
        return sum(p.cajas_producidas for p in self.partes_diarios.all())

    @property
    def porcentaje_avance(self):
        if not self.meta_cajas:
            return Decimal('0.0')
        return min(Decimal('999.9'), (Decimal(self.total_cajas_producidas) * Decimal('100') / Decimal(self.meta_cajas)).quantize(Decimal('0.1')))

    def save(self, *args, **kwargs):
        self.especie = (self.especie or '').strip().upper()
        self.variedad = (self.variedad or '').strip().upper()
        self.formato_caja = (self.formato_caja or '').strip().upper()
        self.calibre_objetivo = (self.calibre_objetivo or '').strip().upper()
        self.lote_productor = (self.lote_productor or '').strip().upper()
        super().save(*args, **kwargs)
        if not self.numero:
            self.numero = f'OT-{date.today().year}-{self.pk:04d}'
            OrdenTrabajoPacking.objects.filter(pk=self.pk).update(numero=self.numero)

    def __str__(self):
        return f'{self.numero or self.pk} | {self.especie} ({self.formato_caja})'

    class Meta:
        ordering = ['-fecha_programada', '-id']
        verbose_name = 'Orden de Trabajo Packing'
        verbose_name_plural = 'Órdenes de Trabajo Packing'


class ParteDiarioPacking(models.Model):
    """Parte diario de producción en packing: kilos vaciados, cajas embaladas, descarte y pallets."""

    orden_trabajo = models.ForeignKey(
        OrdenTrabajoPacking,
        on_delete=models.CASCADE,
        related_name='partes_diarios',
    )
    cuadrilla = models.ForeignKey(
        'faenas.Cuadrilla',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='partes_packing',
    )
    turno = models.ForeignKey(
        'dotacion.Turno',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='partes_packing',
    )
    fecha = models.DateField(default=date.today, db_index=True)
    dotacion_presente = models.PositiveIntegerField(default=0)
    horas_trabajadas = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal('8.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    kilos_ingresados = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    cajas_producidas = models.PositiveIntegerField(default=0)
    kilos_embalados = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    kilos_descarte = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    pallets_armados = models.PositiveIntegerField(default=0)
    observacion = models.CharField(max_length=255, blank=True, default='')
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='partes_packing_registrados',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def rendimiento_porcentaje(self):
        if not self.kilos_ingresados or self.kilos_ingresados <= 0:
            return Decimal('0.0')
        return ((self.kilos_embalados / self.kilos_ingresados) * Decimal('100')).quantize(Decimal('0.1'))

    @property
    def cajas_por_hh(self):
        hh_totales = Decimal(self.dotacion_presente or 0) * Decimal(self.horas_trabajadas or 0)
        if hh_totales <= 0:
            return Decimal('0.00')
        return (Decimal(self.cajas_producidas) / hh_totales).quantize(Decimal('0.01'))

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Parte Diario de Packing'
        verbose_name_plural = 'Partes Diarios de Packing'

    def __str__(self):
        return f'{self.orden_trabajo.numero} | {self.fecha} -> {self.cajas_producidas} cajas'


class ConsumoInsumoPacking(models.Model):
    """Consumo de materiales de embalaje/packing (cajas, bolsas, pallets) descontado de Inventario."""

    parte_diario = models.ForeignKey(
        ParteDiarioPacking,
        on_delete=models.CASCADE,
        related_name='consumos_insumos',
    )
    bodega = models.ForeignKey(
        'inventario.Bodega',
        on_delete=models.PROTECT,
        related_name='consumos_packing',
    )
    producto = models.ForeignKey(
        'inventario.Producto',
        on_delete=models.PROTECT,
        related_name='consumos_packing',
    )
    cantidad_consumida = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
    )
    movimiento = models.OneToOneField(
        'inventario.MovimientoInventario',
        on_delete=models.PROTECT,
        related_name='consumo_packing_detalle',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Consumo de Insumo Packing'
        verbose_name_plural = 'Consumos de Insumos Packing'

    def __str__(self):
        return f'{self.parte_diario.orden_trabajo.numero} | {self.producto.sku} x {self.cantidad_consumida}'


class PalletPacking(models.Model):
    """Unidad logística armada en línea de Packing con trazabilidad a OT, calibre y cámara de frío."""

    class Estado(models.TextChoices):
        ARMADO = 'ARMADO', 'Armado en Línea'
        EN_CAMARA_FRIO = 'EN_CAMARA_FRIO', 'En Cámara de Frío'
        DESPACHADO = 'DESPACHADO', 'Despachado'

    codigo_pallet = models.CharField(max_length=35, unique=True, blank=True)
    orden_trabajo = models.ForeignKey(
        OrdenTrabajoPacking,
        on_delete=models.CASCADE,
        related_name='pallets',
    )
    parte_diario = models.ForeignKey(
        ParteDiarioPacking,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pallets_generados',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.PROTECT,
        related_name='pallets_packing',
    )
    especie = models.CharField(max_length=60)
    variedad = models.CharField(max_length=80, blank=True, default='')
    calibre = models.CharField(max_length=40, blank=True, default='')
    formato_caja = models.CharField(max_length=80)
    cantidad_cajas = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    kilos_netos = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ARMADO, db_index=True)
    fecha_armado = models.DateField(default=date.today, db_index=True)
    observacion = models.CharField(max_length=255, blank=True, default='')
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pallets_packing_registrados',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.especie = (self.especie or '').strip().upper()
        self.variedad = (self.variedad or '').strip().upper()
        self.calibre = (self.calibre or '').strip().upper()
        self.formato_caja = (self.formato_caja or '').strip().upper()
        super().save(*args, **kwargs)
        if not self.codigo_pallet:
            self.codigo_pallet = f'PAL-{date.today().year}-{self.pk:05d}'
            PalletPacking.objects.filter(pk=self.pk).update(codigo_pallet=self.codigo_pallet)

    class Meta:
        ordering = ['-fecha_armado', '-id']
        verbose_name = 'Pallet de Packing'
        verbose_name_plural = 'Pallets de Packing'

    def __str__(self):
        return f'{self.codigo_pallet or self.pk} | {self.especie} ({self.cantidad_cajas} cajas)'


class OrdenMantenimientoPacking(models.Model):
    """Mantención preventiva o correctiva de líneas, calibradoras y equipos de Packing."""

    class TipoMantenimiento(models.TextChoices):
        PREVENTIVO = 'PREVENTIVO', 'Preventivo'
        CORRECTIVO = 'CORRECTIVO', 'Correctivo / Falla'

    class Prioridad(models.TextChoices):
        BAJA = 'BAJA', 'Baja'
        MEDIA = 'MEDIA', 'Media'
        ALTA = 'ALTA', 'Alta'
        CRITICA = 'CRITICA', 'Crítica (Detiene Línea)'

    class Estado(models.TextChoices):
        ABIERTA = 'ABIERTA', 'Abierta'
        EN_EJECUCION = 'EN_EJECUCION', 'En Ejecución'
        CERRADA = 'CERRADA', 'Cerrada'

    numero = models.CharField(max_length=30, unique=True, blank=True)
    faena = models.ForeignKey('faenas.Faena', on_delete=models.PROTECT, related_name='mantenciones_packing')
    linea = models.ForeignKey(LineaPacking, on_delete=models.SET_NULL, null=True, blank=True, related_name='mantenciones')
    centro_costo = models.ForeignKey('dotacion.CentroCosto', on_delete=models.SET_NULL, null=True, blank=True, related_name='mantenciones_packing')
    equipo = models.CharField(max_length=150, help_text='Ej: CALIBRADORA UNITEC, TUNEL FRIO 2, CINTA SELECCION.')
    tipo = models.CharField(max_length=20, choices=TipoMantenimiento.choices, default=TipoMantenimiento.PREVENTIVO)
    prioridad = models.CharField(max_length=15, choices=Prioridad.choices, default=Prioridad.MEDIA, db_index=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ABIERTA, db_index=True)
    descripcion_trabajo = models.TextField()
    responsable = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mantenciones_asignadas',
    )
    fecha_programada = models.DateField(default=date.today)
    fecha_cierre = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.equipo = (self.equipo or '').strip().upper()
        super().save(*args, **kwargs)
        if not self.numero:
            self.numero = f'MT-{date.today().year}-{self.pk:04d}'
            OrdenMantenimientoPacking.objects.filter(pk=self.pk).update(numero=self.numero)

    class Meta:
        ordering = ['-fecha_programada', '-id']
        verbose_name = 'Orden de Mantenimiento Packing'
        verbose_name_plural = 'Órdenes de Mantenimiento Packing'

    def __str__(self):
        return f'{self.numero or self.pk} | {self.equipo}'
