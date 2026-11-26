from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.operaciones.compras.models import (
    OrdenCompra,
    OrdenCompraItem,
    RecepcionCompra,
    RequisicionCompra,
)
from apps.operaciones.inventario.models import MovimientoInventario
from apps.operaciones.inventario.services.inventario_service import registrar_movimiento
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones


@transaction.atomic
def resolver_requisicion(requisicion: RequisicionCompra, aprobar: bool, usuario, motivo_rechazo: str = '') -> RequisicionCompra:
    """Aprueba o rechaza una requisición de compra pendiente."""
    if requisicion.estado not in (RequisicionCompra.Estado.BORRADOR, RequisicionCompra.Estado.PENDIENTE_APROBACION):
        raise ValidationError("La requisición ya fue resuelta anteriormente.")

    requisicion.aprobado_por = usuario if usuario and getattr(usuario, 'is_authenticated', False) else None
    requisicion.fecha_aprobacion = timezone.now()
    if aprobar:
        requisicion.estado = RequisicionCompra.Estado.APROBADA
        requisicion.motivo_rechazo = ''
    else:
        requisicion.estado = RequisicionCompra.Estado.RECHAZADA
        requisicion.motivo_rechazo = (motivo_rechazo or 'Rechazada por jefatura').strip()[:255]
    requisicion.save(update_fields=['estado', 'aprobado_por', 'fecha_aprobacion', 'motivo_rechazo', 'updated_at'])

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='UPDATE',
        model_name='RequisicionCompra',
        object_id=requisicion.pk,
        object_repr=f'{requisicion.codigo} -> {requisicion.get_estado_display()}',
    )
    return requisicion


@transaction.atomic
def registrar_recepcion_orden_compra(
    *,
    orden_compra: OrdenCompra,
    numero_documento: str,
    cantidades_por_item: dict[int, Decimal],
    bodega=None,
    usuario=None,
    observacion: str = '',
) -> RecepcionCompra:
    """
    Registra recepción física de una Orden de Compra, actualiza saldos pendientes,
    cambia el estado de la OC e ingresa el stock valorizado (PMP) en Inventario.
    """
    oc_locked = OrdenCompra.objects.select_for_update().get(pk=orden_compra.pk)
    if oc_locked.estado in (OrdenCompra.Estado.ANULADA, OrdenCompra.Estado.RECIBIDA):
        raise ValidationError(f"La Orden de Compra {oc_locked.numero} no admite nuevas recepciones ({oc_locked.get_estado_display()}).")

    bodega_destino = bodega or oc_locked.bodega_destino
    if not cantidades_por_item:
        raise ValidationError("Debe indicar al menos un ítem con cantidad recibida mayor a cero.")

    recepcion = RecepcionCompra.objects.create(
        orden_compra=oc_locked,
        numero_documento=(numero_documento or '').strip().upper(),
        bodega=bodega_destino,
        recibido_por=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
        observacion=observacion or '',
    )

    total_recibido_en_acta = Decimal('0.000')
    for item in oc_locked.items.select_for_update().select_related('producto'):
        cant_recibir = Decimal(cantidades_por_item.get(item.pk, Decimal('0.000')))
        if cant_recibir <= 0:
            continue
        if cant_recibir > item.cantidad_pendiente:
            raise ValidationError(
                f"La cantidad a recibir para '{item.producto.nombre}' ({cant_recibir}) "
                f"supera el saldo pendiente ({item.cantidad_pendiente})."
            )
        item.cantidad_recibida += cant_recibir
        item.save(update_fields=['cantidad_recibida'])
        total_recibido_en_acta += cant_recibir

        registrar_movimiento(
            tipo=MovimientoInventario.TipoMovimiento.INGRESO_COMPRA,
            producto=item.producto,
            cantidad=cant_recibir,
            bodega_destino=bodega_destino,
            costo_unitario=item.precio_unitario_neto,
            faena=oc_locked.faena,
            centro_costo=oc_locked.centro_costo,
            orden_compra=oc_locked,
            usuario=usuario,
            observacion=f"Recepción {oc_locked.numero} Doc {recepcion.numero_documento}",
        )

    if total_recibido_en_acta <= 0:
        raise ValidationError("No se registró ninguna cantidad positiva para recepcionar.")

    todos_completos = all(it.cantidad_recibida >= it.cantidad_pedida for it in oc_locked.items.all())
    oc_locked.estado = OrdenCompra.Estado.RECIBIDA if todos_completos else OrdenCompra.Estado.RECEPCION_PARCIAL
    oc_locked.save(update_fields=['estado', 'updated_at'])

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='RecepcionCompra',
        object_id=recepcion.pk,
        object_repr=f'Recepción {oc_locked.numero} (Doc {recepcion.numero_documento}) -> {oc_locked.get_estado_display()}',
    )
    return recepcion


@transaction.atomic
def convertir_requisicion_a_oc(
    *,
    requisicion: RequisicionCompra,
    proveedor,
    bodega_destino,
    precios_por_item: dict[int, Decimal] | None = None,
    fecha_entrega_estimada=None,
    observacion: str = '',
    usuario=None,
) -> OrdenCompra:
    """Genera una Orden de Compra completa copiando los ítems de una Requisición Aprobada."""
    req_locked = RequisicionCompra.objects.select_for_update().get(pk=requisicion.pk)
    if req_locked.estado != RequisicionCompra.Estado.APROBADA:
        raise ValidationError("Solo se pueden convertir a Orden de Compra las requisiciones en estado APROBADA.")

    items_req = list(req_locked.items.select_related('producto'))
    if not items_req:
        raise ValidationError("La requisición no posee ítems para generar una Orden de Compra.")

    oc = OrdenCompra.objects.create(
        proveedor=proveedor,
        requisicion=req_locked,
        faena=req_locked.faena,
        centro_costo=req_locked.centro_costo,
        bodega_destino=bodega_destino,
        fecha_entrega_estimada=fecha_entrega_estimada,
        observacion=observacion or f"Generada desde {req_locked.codigo}",
        estado=OrdenCompra.Estado.EMITIDA,
        creado_por=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
    )
    precios = precios_por_item or {}
    for item_req in items_req:
        precio = Decimal(precios.get(item_req.pk, item_req.producto.costo_promedio or Decimal('0.00')))
        OrdenCompraItem.objects.create(
            orden_compra=oc,
            producto=item_req.producto,
            cantidad_pedida=item_req.cantidad_solicitada,
            precio_unitario_neto=precio,
        )
    oc.recalcular_total()

    req_locked.estado = RequisicionCompra.Estado.CONVERTIDA_OC
    req_locked.save(update_fields=['estado', 'updated_at'])

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='OrdenCompra',
        object_id=oc.pk,
        object_repr=f'{oc.numero} generada desde {req_locked.codigo}',
    )
    return oc


@transaction.atomic
def anular_orden_compra(orden_compra: OrdenCompra, usuario=None) -> OrdenCompra:
    """Anula una Orden de Compra siempre que no registre recepciones físicas."""
    oc_locked = OrdenCompra.objects.select_for_update().get(pk=orden_compra.pk)
    if oc_locked.recepciones.exists() or oc_locked.estado in (OrdenCompra.Estado.RECEPCION_PARCIAL, OrdenCompra.Estado.RECIBIDA):
        raise ValidationError("No es posible anular una Orden de Compra que ya posee recepciones.")
    oc_locked.estado = OrdenCompra.Estado.ANULADA
    oc_locked.save(update_fields=['estado', 'updated_at'])
    registrar_auditoria_operaciones(
        usuario=usuario,
        action='UPDATE',
        model_name='OrdenCompra',
        object_id=oc_locked.pk,
        object_repr=f'{oc_locked.numero} anulada',
    )
    return oc_locked


def exportar_ocs_xlsx(ocs_qs):
    """Exporta Órdenes de Compra a formato Excel."""
    from apps.operaciones.services_excel import generar_excel_operaciones

    columnas = ['Número OC', 'Fecha Emisión', 'Proveedor', 'RUT Proveedor', 'Faena', 'Bodega Destino', 'Estado', 'Total Neto']
    filas = [
        [
            oc.numero,
            oc.fecha_emision.strftime('%d/%m/%Y'),
            oc.proveedor.razon_social,
            oc.proveedor.rut,
            oc.faena.nombre if oc.faena else '-',
            oc.bodega_destino.nombre,
            oc.get_estado_display(),
            float(oc.total_neto),
        ]
        for oc in ocs_qs
    ]
    return generar_excel_operaciones('ordenes_compra_nimbus.xlsx', 'Ordenes de Compra', columnas, filas)
