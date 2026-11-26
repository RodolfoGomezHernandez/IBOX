from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.operaciones.inventario.models import (
    EntregaEPP,
    MovimientoInventario,
    Producto,
    StockBodega,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones


@transaction.atomic
def registrar_movimiento(
    *,
    tipo: str,
    producto: Producto,
    cantidad: Decimal,
    usuario=None,
    bodega_origen=None,
    bodega_destino=None,
    costo_unitario: Decimal | None = None,
    faena=None,
    centro_costo=None,
    orden_compra=None,
    colaborador=None,
    observacion: str = '',
) -> MovimientoInventario:
    """
    Ejecuta atómicamente un movimiento de inventario, validando existencias por bodega
    y recalculando el Precio Medio Ponderado (PMP) en ingresos valorizados.
    """
    cantidad = Decimal(cantidad)
    if cantidad <= 0:
        raise ValidationError("La cantidad del movimiento debe ser mayor a cero.")

    producto_locked = Producto.objects.select_for_update().get(pk=producto.pk)
    es_entrada = tipo in (
        MovimientoInventario.TipoMovimiento.INGRESO_COMPRA,
        MovimientoInventario.TipoMovimiento.AJUSTE_POSITIVO,
    )
    es_salida = tipo in (
        MovimientoInventario.TipoMovimiento.SALIDA_FAENA,
        MovimientoInventario.TipoMovimiento.ENTREGA_EPP,
        MovimientoInventario.TipoMovimiento.AJUSTE_NEGATIVO,
    )

    if es_entrada:
        if not bodega_destino:
            raise ValidationError("Los ingresos requieren especificar la bodega de destino.")
        unit_cost = Decimal(costo_unitario) if costo_unitario is not None else producto_locked.costo_promedio
        if unit_cost < 0:
            raise ValidationError("El costo unitario no puede ser negativo.")

        stock_bodega, _ = StockBodega.objects.select_for_update().get_or_create(
            bodega=bodega_destino,
            producto=producto_locked,
            defaults={'cantidad': Decimal('0.000')},
        )
        stock_anterior_total = producto_locked.stock_actual
        valor_anterior = stock_anterior_total * producto_locked.costo_promedio
        valor_ingreso = cantidad * unit_cost
        nuevo_stock_total = stock_anterior_total + cantidad
        if nuevo_stock_total > 0:
            producto_locked.costo_promedio = ((valor_anterior + valor_ingreso) / nuevo_stock_total).quantize(Decimal('0.01'))
        producto_locked.stock_actual = nuevo_stock_total
        producto_locked.save(update_fields=['stock_actual', 'costo_promedio', 'updated_at'])

        stock_bodega.cantidad += cantidad
        stock_bodega.save(update_fields=['cantidad', 'updated_at'])

    elif es_salida:
        if not bodega_origen:
            raise ValidationError("Las salidas requieren especificar la bodega de origen.")
        stock_bodega = StockBodega.objects.select_for_update().filter(
            bodega=bodega_origen,
            producto=producto_locked,
        ).first()
        disponible = stock_bodega.cantidad if stock_bodega else Decimal('0.000')
        if disponible < cantidad:
            raise ValidationError(
                f"Stock insuficiente en '{bodega_origen.nombre}' para '{producto_locked.nombre}'. "
                f"Disponible: {disponible}, solicitado: {cantidad}."
            )
        unit_cost = producto_locked.costo_promedio
        stock_bodega.cantidad -= cantidad
        stock_bodega.save(update_fields=['cantidad', 'updated_at'])

        producto_locked.stock_actual = max(Decimal('0.000'), producto_locked.stock_actual - cantidad)
        producto_locked.save(update_fields=['stock_actual', 'updated_at'])

    elif tipo == MovimientoInventario.TipoMovimiento.TRASPASO:
        if not bodega_origen or not bodega_destino:
            raise ValidationError("El traspaso requiere bodega de origen y bodega de destino.")
        if bodega_origen.pk == bodega_destino.pk:
            raise ValidationError("La bodega de origen y destino no pueden ser la misma.")
        sb_origen = StockBodega.objects.select_for_update().filter(
            bodega=bodega_origen,
            producto=producto_locked,
        ).first()
        disponible = sb_origen.cantidad if sb_origen else Decimal('0.000')
        if disponible < cantidad:
            raise ValidationError(
                f"Stock insuficiente en '{bodega_origen.nombre}' para traspasar '{producto_locked.nombre}'. "
                f"Disponible: {disponible}, solicitado: {cantidad}."
            )
        sb_destino, _ = StockBodega.objects.select_for_update().get_or_create(
            bodega=bodega_destino,
            producto=producto_locked,
            defaults={'cantidad': Decimal('0.000')},
        )
        sb_origen.cantidad -= cantidad
        sb_destino.cantidad += cantidad
        sb_origen.save(update_fields=['cantidad', 'updated_at'])
        sb_destino.save(update_fields=['cantidad', 'updated_at'])
        unit_cost = producto_locked.costo_promedio
    else:
        raise ValidationError(f"Tipo de movimiento no soportado: {tipo}")

    costo_total = (cantidad * unit_cost).quantize(Decimal('0.01'))
    mov = MovimientoInventario.objects.create(
        tipo=tipo,
        producto=producto_locked,
        bodega_origen=bodega_origen,
        bodega_destino=bodega_destino,
        cantidad=cantidad,
        costo_unitario=unit_cost,
        costo_total=costo_total,
        saldo_resultante=producto_locked.stock_actual,
        faena=faena,
        centro_costo=centro_costo,
        orden_compra=orden_compra,
        colaborador=colaborador,
        observacion=observacion or '',
        usuario=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
    )

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='MovimientoInventario',
        object_id=mov.pk,
        object_repr=f'{mov.get_tipo_display()}: {producto_locked.sku} x {cantidad}',
    )
    return mov


@transaction.atomic
def registrar_entrega_epp(
    *,
    colaborador,
    producto: Producto,
    bodega,
    cantidad: Decimal,
    motivo: str = EntregaEPP.MotivoEntrega.INGRESO,
    talla_entregada: str = '',
    faena=None,
    fecha_entrega=None,
    usuario=None,
    observacion: str = '',
) -> EntregaEPP:
    """
    Entrega EPP o vestuario a un Colaborador descontando de bodega y registrando trazabilidad
    contra su RUT, talla registrada en RRHH y faena asignada.
    """
    from datetime import date as date_cls

    faena_efectiva = faena or getattr(colaborador, 'faena', None)
    talla_final = (talla_entregada or producto.talla or '').strip().upper()
    if not talla_final:
        nombre_up = (producto.nombre or '').upper()
        if any(k in nombre_up for k in ('ZAPATO', 'BOTA', 'CALZADO', 'BOTIN')):
            talla_final = (colaborador.numero_calzado or '').strip().upper()
        else:
            talla_final = (colaborador.talla_ropa or '').strip().upper()

    obs_completa = f"Entrega EPP a {colaborador.rut} ({colaborador.nombre_completo})"
    if talla_final:
        obs_completa += f" Talla {talla_final}"
    if observacion:
        obs_completa += f" - {observacion}"

    mov = registrar_movimiento(
        tipo=MovimientoInventario.TipoMovimiento.ENTREGA_EPP,
        producto=producto,
        cantidad=Decimal(cantidad),
        bodega_origen=bodega,
        faena=faena_efectiva,
        colaborador=colaborador,
        usuario=usuario,
        observacion=obs_completa[:255],
    )

    entrega = EntregaEPP.objects.create(
        colaborador=colaborador,
        producto=producto,
        bodega=bodega,
        faena=faena_efectiva,
        cantidad=Decimal(cantidad),
        talla_entregada=talla_final,
        motivo=motivo,
        fecha_entrega=fecha_entrega or date_cls.today(),
        movimiento=mov,
        entregado_por=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
        observacion=observacion or '',
    )

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='EntregaEPP',
        object_id=entrega.pk,
        object_repr=f'EPP {producto.sku} x {cantidad} -> {colaborador.rut}',
    )
    return entrega


def obtener_resumen_epp_colaborador(colaborador):
    """Retorna el historial nominal de entregas de EPP/vestuario y métricas del colaborador."""
    entregas = list(
        EntregaEPP.objects.filter(colaborador=colaborador)
        .select_related('producto', 'producto__categoria', 'bodega', 'faena', 'entregado_por')
        .order_by('-fecha_entrega', '-id')
    )
    total_unidades = sum((e.cantidad for e in entregas), Decimal('0.00'))
    return {
        'colaborador': colaborador,
        'entregas': entregas,
        'total_entregas': len(entregas),
        'total_unidades': total_unidades,
    }


def exportar_stock_xlsx(productos_qs):
    """Exporta maestro de productos valorizado a Excel."""
    from apps.operaciones.services_excel import generar_excel_operaciones

    columnas = ['SKU', 'Producto', 'Categoría', 'Es EPP', 'Unidad', 'Talla', 'Stock Actual', 'Stock Mínimo', 'PMP Neto', 'Valor Total']
    filas = [
        [
            p.sku,
            p.nombre,
            p.categoria.nombre,
            'SI' if p.categoria.es_epp else 'NO',
            p.unidad_medida,
            p.talla or '-',
            float(p.stock_actual),
            float(p.stock_minimo),
            float(p.costo_promedio),
            float(p.valor_inventario),
        ]
        for p in productos_qs
    ]
    return generar_excel_operaciones('inventario_stock_nimbus.xlsx', 'Stock Valorizado', columnas, filas)


def exportar_kardex_xlsx(movimientos_qs):
    """Exporta movimientos del Kardex valorizado a Excel."""
    from apps.operaciones.services_excel import generar_excel_operaciones

    columnas = ['Fecha', 'Tipo', 'SKU', 'Producto', 'Bodega Origen', 'Bodega Destino', 'Cantidad', 'Costo Unit.', 'Costo Total', 'Saldo', 'Faena', 'Colaborador', 'Observación']
    filas = [
        [
            m.fecha_movimiento.strftime('%d/%m/%Y %H:%M'),
            m.get_tipo_display(),
            m.producto.sku,
            m.producto.nombre,
            m.bodega_origen.codigo if m.bodega_origen else '-',
            m.bodega_destino.codigo if m.bodega_destino else '-',
            float(m.cantidad),
            float(m.costo_unitario),
            float(m.costo_total),
            float(m.saldo_resultante),
            m.faena.nombre if m.faena else '-',
            m.colaborador.rut if m.colaborador else '-',
            m.observacion,
        ]
        for m in movimientos_qs
    ]
    return generar_excel_operaciones('kardex_inventario_nimbus.xlsx', 'Kardex', columnas, filas)
