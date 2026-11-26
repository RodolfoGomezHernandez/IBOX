from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Proveedor(models.Model):
    """Maestro de proveedores para abastecimiento operativo y materiales de packing."""

    class Rubro(models.TextChoices):
        MATERIALES_PACKING = 'MATERIALES_PACKING', 'Materiales de Packing y Embalaje'
        EPP_SEGURIDAD = 'EPP_SEGURIDAD', 'EPP y Seguridad Industrial'
        INSUMOS_AGRICOLAS = 'INSUMOS_AGRICOLAS', 'Insumos Agrícolas / Proceso'
        REPUESTOS = 'REPUESTOS', 'Repuestos y Mantenimiento'
        SERVICIOS = 'SERVICIOS', 'Servicios Operativos / Logística'

    class CondicionPago(models.TextChoices):
        CONTADO = 'CONTADO', 'Contado'
        CREDITO_15 = 'CREDITO_15', 'Crédito 15 Días'
        CREDITO_30 = 'CREDITO_30', 'Crédito 30 Días'
        CREDITO_60 = 'CREDITO_60', 'Crédito 60 Días'

    rut = models.CharField(max_length=20, unique=True, db_index=True)
    razon_social = models.CharField(max_length=180)
    nombre_fantasia = models.CharField(max_length=150, blank=True, default='')
    rubro = models.CharField(max_length=30, choices=Rubro.choices, default=Rubro.MATERIALES_PACKING)
    condicion_pago = models.CharField(max_length=20, choices=CondicionPago.choices, default=CondicionPago.CREDITO_30)
    contacto_nombre = models.CharField(max_length=120, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    telefono = models.CharField(max_length=50, blank=True, default='')
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.rut = (self.rut or '').strip().upper()
        self.razon_social = (self.razon_social or '').strip().upper()
        self.nombre_fantasia = (self.nombre_fantasia or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.rut} - {self.razon_social}'

    class Meta:
        ordering = ['razon_social']
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'


class RequisicionCompra(models.Model):
    """Solicitud interna de materiales o insumos desde Faena / Packing."""

    class Estado(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        PENDIENTE_APROBACION = 'PENDIENTE_APROBACION', 'Pendiente de Aprobación'
        APROBADA = 'APROBADA', 'Aprobada'
        RECHAZADA = 'RECHAZADA', 'Rechazada'
        CONVERTIDA_OC = 'CONVERTIDA_OC', 'Convertida a Orden de Compra'

    codigo = models.CharField(max_length=30, unique=True, blank=True)
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requisiciones_compra',
    )
    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requisiciones_compra',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requisiciones_compra',
    )
    centro_costo = models.ForeignKey(
        'dotacion.CentroCosto',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requisiciones_compra',
    )
    fecha_requerida = models.DateField(default=date.today)
    justificacion = models.TextField(blank=True, default='')
    estado = models.CharField(max_length=25, choices=Estado.choices, default=Estado.PENDIENTE_APROBACION, db_index=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requisiciones_aprobadas',
    )
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    motivo_rechazo = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.codigo:
            self.codigo = f'REQ-{date.today().year}-{self.pk:04d}'
            RequisicionCompra.objects.filter(pk=self.pk).update(codigo=self.codigo)

    def __str__(self):
        return f'{self.codigo or self.pk} ({self.get_estado_display()})'

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Requisición de Compra'
        verbose_name_plural = 'Requisiciones de Compra'


class RequisicionItem(models.Model):
    """Detalle de productos solicitados en una requisición."""

    requisicion = models.ForeignKey(RequisicionCompra, on_delete=models.CASCADE, related_name='items')
    producto = models.ForeignKey('inventario.Producto', on_delete=models.PROTECT, related_name='items_requisicion')
    cantidad_solicitada = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
    )
    especificacion = models.CharField(max_length=200, blank=True, default='')

    def __str__(self):
        return f'{self.requisicion.codigo} - {self.producto.sku} ({self.cantidad_solicitada})'


class OrdenCompra(models.Model):
    """Orden de Compra emitida a Proveedor con recepción directa a Bodega."""

    class Estado(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        EMITIDA = 'EMITIDA', 'Emitida'
        RECEPCION_PARCIAL = 'RECEPCION_PARCIAL', 'Recepción Parcial'
        RECIBIDA = 'RECIBIDA', 'Recibida Completa'
        ANULADA = 'ANULADA', 'Anulada'

    numero = models.CharField(max_length=30, unique=True, blank=True)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='ordenes_compra')
    requisicion = models.ForeignKey(
        RequisicionCompra,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_compra',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_compra',
    )
    centro_costo = models.ForeignKey(
        'dotacion.CentroCosto',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_compra',
    )
    bodega_destino = models.ForeignKey(
        'inventario.Bodega',
        on_delete=models.PROTECT,
        related_name='ordenes_compra',
    )
    fecha_emision = models.DateField(default=date.today, db_index=True)
    fecha_entrega_estimada = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.EMITIDA, db_index=True)
    total_neto = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))
    observacion = models.TextField(blank=True, default='')
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ordenes_compra_creadas',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def recalcular_total(self):
        total = sum((item.subtotal_neto for item in self.items.all()), Decimal('0.00'))
        self.total_neto = total.quantize(Decimal('0.01'))
        OrdenCompra.objects.filter(pk=self.pk).update(total_neto=self.total_neto)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.numero:
            self.numero = f'OC-{date.today().year}-{self.pk:04d}'
            OrdenCompra.objects.filter(pk=self.pk).update(numero=self.numero)

    def __str__(self):
        return f'{self.numero or self.pk} - {self.proveedor.razon_social}'

    class Meta:
        ordering = ['-fecha_emision', '-id']
        verbose_name = 'Orden de Compra'
        verbose_name_plural = 'Órdenes de Compra'


class OrdenCompraItem(models.Model):
    """Línea de ítem de una Orden de Compra con seguimiento de cantidad recibida."""

    orden_compra = models.ForeignKey(OrdenCompra, on_delete=models.CASCADE, related_name='items')
    producto = models.ForeignKey('inventario.Producto', on_delete=models.PROTECT, related_name='items_oc')
    cantidad_pedida = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
    )
    cantidad_recibida = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    precio_unitario_neto = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    subtotal_neto = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))

    @property
    def cantidad_pendiente(self):
        return max(Decimal('0.000'), self.cantidad_pedida - self.cantidad_recibida)

    def save(self, *args, **kwargs):
        self.subtotal_neto = (Decimal(self.cantidad_pedida) * Decimal(self.precio_unitario_neto)).quantize(Decimal('0.01'))
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.orden_compra.numero} | {self.producto.sku} x {self.cantidad_pedida}'


class RecepcionCompra(models.Model):
    """Comprobante de recepción física de mercadería contra una Orden de Compra."""

    orden_compra = models.ForeignKey(OrdenCompra, on_delete=models.CASCADE, related_name='recepciones')
    numero_documento = models.CharField(max_length=60, help_text='Número de Guía de Despacho o Factura.')
    bodega = models.ForeignKey('inventario.Bodega', on_delete=models.PROTECT, related_name='recepciones_compra')
    fecha_recepcion = models.DateField(default=date.today)
    recibido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recepciones_compra',
    )
    observacion = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_recepcion', '-id']
        verbose_name = 'Recepción de Compra'
        verbose_name_plural = 'Recepciones de Compras'

    def __str__(self):
        return f'{self.orden_compra.numero} - Doc {self.numero_documento}'
