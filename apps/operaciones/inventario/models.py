from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Bodega(models.Model):
    """Bodega o pañol operativo vinculado opcionalmente a una Faena de Packing."""

    class TipoBodega(models.TextChoices):
        CENTRAL = 'CENTRAL', 'Bodega Central'
        PACKING = 'PACKING', 'Bodega Materiales de Packing'
        EPP = 'EPP', 'Pañol de EPP y Vestuario'
        FAENA = 'FAENA', 'Bodega de Faena / Terreno'

    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=20, choices=TipoBodega.choices, default=TipoBodega.PACKING)
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bodegas',
    )
    responsable = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bodegas_a_cargo',
    )
    ubicacion = models.CharField(max_length=200, blank=True, default='')
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.codigo = (self.codigo or '').strip().upper()
        self.nombre = (self.nombre or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.codigo} - {self.nombre}'

    class Meta:
        ordering = ['codigo', 'nombre']
        verbose_name = 'Bodega'
        verbose_name_plural = 'Bodegas'


class CategoriaProducto(models.Model):
    """Clasificación de insumos, materiales de packing y artículos EPP/ropa."""

    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=100, unique=True)
    es_epp = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Indica si corresponde a EPP o vestuario controlable contra RUT de colaborador.',
    )
    activo = models.BooleanField(default=True)

    def save(self, *args, **kwargs):
        self.codigo = (self.codigo or '').strip().upper()
        self.nombre = (self.nombre or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Categoría de Producto'
        verbose_name_plural = 'Categorías de Productos'


class Producto(models.Model):
    """Ítem maestro de inventario (material packing, insumo operacional, repuesto o EPP)."""

    class UnidadMedida(models.TextChoices):
        UN = 'UN', 'Unidad'
        CAJA = 'CAJA', 'Caja'
        KG = 'KG', 'Kilogramo'
        LT = 'LT', 'Litro'
        PAR = 'PAR', 'Par'
        ROLLO = 'ROLLO', 'Rollo'
        SET = 'SET', 'Set / Kit'

    sku = models.CharField(max_length=50, unique=True, db_index=True)
    nombre = models.CharField(max_length=180)
    categoria = models.ForeignKey(
        CategoriaProducto,
        on_delete=models.PROTECT,
        related_name='productos',
    )
    unidad_medida = models.CharField(max_length=10, choices=UnidadMedida.choices, default=UnidadMedida.UN)
    talla = models.CharField(
        max_length=20,
        blank=True,
        default='',
        help_text='Talla o número asociado si corresponde a EPP / calzado / ropa (ej. M, L, XL, 42).',
    )
    stock_actual = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    stock_minimo = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    costo_promedio = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text='Precio Medio Ponderado (PMP) neto en pesos.',
    )
    descripcion = models.TextField(blank=True, default='')
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def bajo_stock_minimo(self):
        return self.stock_actual <= self.stock_minimo

    @property
    def valor_inventario(self):
        return (self.stock_actual * self.costo_promedio).quantize(Decimal('0.01'))

    def save(self, *args, **kwargs):
        self.sku = (self.sku or '').strip().upper()
        self.nombre = (self.nombre or '').strip().upper()
        self.talla = (self.talla or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        talla_str = f' [{self.talla}]' if self.talla else ''
        return f'{self.sku} - {self.nombre}{talla_str}'

    class Meta:
        ordering = ['nombre', 'talla']
        verbose_name = 'Producto / Insumo'
        verbose_name_plural = 'Productos e Insumos'


class StockBodega(models.Model):
    """Existencia desagregada por Bodega y Producto."""

    bodega = models.ForeignKey(Bodega, on_delete=models.CASCADE, related_name='existencias')
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='existencias_bodega')
    cantidad = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('bodega', 'producto')
        verbose_name = 'Stock por Bodega'
        verbose_name_plural = 'Stock por Bodega'

    def __str__(self):
        return f'{self.bodega.codigo} | {self.producto.sku}: {self.cantidad}'


class MovimientoInventario(models.Model):
    """Kardex valorizado de entradas, salidas a faena, traspasos y entregas de EPP."""

    class TipoMovimiento(models.TextChoices):
        INGRESO_COMPRA = 'INGRESO_COMPRA', 'Ingreso por Compra'
        SALIDA_FAENA = 'SALIDA_FAENA', 'Consumo / Salida a Faena'
        ENTREGA_EPP = 'ENTREGA_EPP', 'Entrega EPP / Vestuario a Colaborador'
        TRASPASO = 'TRASPASO', 'Traspaso entre Bodegas'
        AJUSTE_POSITIVO = 'AJUSTE_POSITIVO', 'Ajuste Positivo'
        AJUSTE_NEGATIVO = 'AJUSTE_NEGATIVO', 'Ajuste Negativo / Merma'

    tipo = models.CharField(max_length=25, choices=TipoMovimiento.choices, db_index=True)
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='movimientos')
    bodega_origen = models.ForeignKey(
        Bodega,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='movimientos_salida',
    )
    bodega_destino = models.ForeignKey(
        Bodega,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='movimientos_entrada',
    )
    cantidad = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
    )
    costo_unitario = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    costo_total = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))
    saldo_resultante = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario',
    )
    centro_costo = models.ForeignKey(
        'dotacion.CentroCosto',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario',
    )
    orden_compra = models.ForeignKey(
        'compras.OrdenCompra',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario',
    )
    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_epp',
    )
    observacion = models.CharField(max_length=255, blank=True, default='')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario_registrados',
    )
    fecha_movimiento = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-fecha_movimiento', '-id']
        verbose_name = 'Movimiento de Inventario'
        verbose_name_plural = 'Kardex de Inventario'

    def __str__(self):
        return f'{self.get_tipo_display()} | {self.producto.sku} ({self.cantidad})'


class EntregaEPP(models.Model):
    """Control nominal de entrega de EPP y vestuario contra RUT de Colaborador (RRHH)."""

    class MotivoEntrega(models.TextChoices):
        INGRESO = 'INGRESO', 'Dotación Inicial / Ingreso'
        REPOSICION = 'REPOSICION', 'Reposición Periódica'
        DESGASTE = 'DESGASTE', 'Cambio por Desgaste'
        EXTRAVIO = 'EXTRAVIO', 'Reposición por Extravío'

    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.PROTECT,
        related_name='entregas_epp',
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name='entregas_epp',
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.PROTECT,
        related_name='entregas_epp',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='entregas_epp',
    )
    cantidad = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('1.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    talla_entregada = models.CharField(max_length=20, blank=True, default='')
    motivo = models.CharField(max_length=20, choices=MotivoEntrega.choices, default=MotivoEntrega.INGRESO)
    fecha_entrega = models.DateField(default=date.today, db_index=True)
    movimiento = models.OneToOneField(
        MovimientoInventario,
        on_delete=models.PROTECT,
        related_name='entrega_epp_detalle',
    )
    entregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='epp_entregados',
    )
    observacion = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_entrega', '-id']
        verbose_name = 'Entrega de EPP / Vestuario'
        verbose_name_plural = 'Entregas de EPP y Vestuario'

    def __str__(self):
        return f'{self.colaborador.rut} - {self.producto.nombre} ({self.cantidad})'
