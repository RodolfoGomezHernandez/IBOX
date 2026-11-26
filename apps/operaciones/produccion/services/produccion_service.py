from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.operaciones.inventario.models import MovimientoInventario
from apps.operaciones.inventario.services.inventario_service import registrar_movimiento
from apps.operaciones.produccion.models import (
    ConsumoInsumoPacking,
    OrdenMantenimientoPacking,
    OrdenTrabajoPacking,
    PalletPacking,
    ParteDiarioPacking,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones


@transaction.atomic
def registrar_parte_diario_y_consumos(
    *,
    orden_trabajo: OrdenTrabajoPacking,
    cuadrilla=None,
    turno=None,
    fecha=None,
    dotacion_presente: int = 0,
    horas_trabajadas: Decimal = Decimal('8.00'),
    kilos_ingresados: Decimal = Decimal('0.00'),
    cajas_producidas: int = 0,
    kilos_embalados: Decimal = Decimal('0.00'),
    kilos_descarte: Decimal = Decimal('0.00'),
    pallets_armados: int = 0,
    observacion: str = '',
    consumos: list[dict] | None = None,
    usuario=None,
) -> ParteDiarioPacking:
    """
    Registra un Parte Diario de Packing y opcionalmente descuenta los insumos de embalaje
    consumidos desde Inventario imputándolos a la Faena y Centro de Costo de la OT.
    """
    from datetime import date as date_cls

    if orden_trabajo.estado in (OrdenTrabajoPacking.Estado.CERRADA, OrdenTrabajoPacking.Estado.ANULADA):
        raise ValidationError(f"La OT {orden_trabajo.numero} está '{orden_trabajo.get_estado_display()}' y no admite nuevos partes.")

    parte = ParteDiarioPacking.objects.create(
        orden_trabajo=orden_trabajo,
        cuadrilla=cuadrilla,
        turno=turno or orden_trabajo.turno,
        fecha=fecha or date_cls.today(),
        dotacion_presente=dotacion_presente,
        horas_trabajadas=horas_trabajadas,
        kilos_ingresados=kilos_ingresados,
        cajas_producidas=cajas_producidas,
        kilos_embalados=kilos_embalados,
        kilos_descarte=kilos_descarte,
        pallets_armados=pallets_armados,
        observacion=observacion or '',
        registrado_por=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
    )

    if orden_trabajo.estado == OrdenTrabajoPacking.Estado.PROGRAMADA:
        orden_trabajo.estado = OrdenTrabajoPacking.Estado.EN_PROCESO
        orden_trabajo.save(update_fields=['estado', 'updated_at'])

    for item in (consumos or []):
        producto = item['producto']
        bodega = item['bodega']
        cantidad = Decimal(item['cantidad'])
        if cantidad <= 0:
            continue
        mov = registrar_movimiento(
            tipo=MovimientoInventario.TipoMovimiento.SALIDA_FAENA,
            producto=producto,
            cantidad=cantidad,
            bodega_origen=bodega,
            faena=orden_trabajo.faena,
            centro_costo=orden_trabajo.centro_costo or getattr(orden_trabajo.faena, 'centro_costo', None),
            usuario=usuario,
            observacion=f"Consumo Packing {orden_trabajo.numero} (Parte #{parte.pk})",
        )
        ConsumoInsumoPacking.objects.create(
            parte_diario=parte,
            bodega=bodega,
            producto=producto,
            cantidad_consumida=cantidad,
            movimiento=mov,
        )

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='ParteDiarioPacking',
        object_id=parte.pk,
        object_repr=f'{orden_trabajo.numero}: {cajas_producidas} cajas / {pallets_armados} pallets',
    )
    return parte


@transaction.atomic
def registrar_consumo_adicional_parte(
    *,
    parte_diario: ParteDiarioPacking,
    bodega,
    producto,
    cantidad: Decimal,
    usuario=None,
) -> ConsumoInsumoPacking:
    """Agrega un consumo de material de packing a un Parte Diario existente y descuenta inventario."""
    ot = parte_diario.orden_trabajo
    mov = registrar_movimiento(
        tipo=MovimientoInventario.TipoMovimiento.SALIDA_FAENA,
        producto=producto,
        cantidad=Decimal(cantidad),
        bodega_origen=bodega,
        faena=ot.faena,
        centro_costo=ot.centro_costo or getattr(ot.faena, 'centro_costo', None),
        usuario=usuario,
        observacion=f"Consumo Packing {ot.numero} (Parte #{parte_diario.pk})",
    )
    return ConsumoInsumoPacking.objects.create(
        parte_diario=parte_diario,
        bodega=bodega,
        producto=producto,
        cantidad_consumida=Decimal(cantidad),
        movimiento=mov,
    )


@transaction.atomic
def registrar_pallet_packing(
    *,
    orden_trabajo: OrdenTrabajoPacking,
    cantidad_cajas: int,
    kilos_netos: Decimal,
    calibre: str = '',
    parte_diario=None,
    observacion: str = '',
    usuario=None,
) -> PalletPacking:
    """Registra un pallet armado en línea heredando especie, formato y faena de la OT."""
    pallet = PalletPacking.objects.create(
        orden_trabajo=orden_trabajo,
        parte_diario=parte_diario,
        faena=orden_trabajo.faena,
        especie=orden_trabajo.especie,
        variedad=orden_trabajo.variedad,
        calibre=calibre or orden_trabajo.calibre_objetivo,
        formato_caja=orden_trabajo.formato_caja,
        cantidad_cajas=cantidad_cajas,
        kilos_netos=kilos_netos,
        observacion=observacion or '',
        registrado_por=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
    )
    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='PalletPacking',
        object_id=pallet.pk,
        object_repr=f'{pallet.codigo_pallet} ({cantidad_cajas} cajas) -> {orden_trabajo.numero}',
    )
    return pallet


def exportar_partes_packing_xlsx(partes_qs):
    """Exporta partes diarios de Packing y rendimiento a Excel."""
    from apps.operaciones.services_excel import generar_excel_operaciones

    columnas = ['Fecha', 'OT', 'Faena', 'Línea', 'Especie', 'Cuadrilla', 'Dotación', 'Horas', 'Kg Ingresados', 'Cajas', 'Kg Embalados', 'Kg Descarte', 'Pallets', '% Rend.', 'Cajas/HH']
    filas = [
        [
            p.fecha.strftime('%d/%m/%Y'),
            p.orden_trabajo.numero,
            p.orden_trabajo.faena.nombre,
            p.orden_trabajo.linea.codigo if p.orden_trabajo.linea else '-',
            p.orden_trabajo.especie,
            p.cuadrilla.nombre if p.cuadrilla else '-',
            p.dotacion_presente,
            float(p.horas_trabajadas),
            float(p.kilos_ingresados),
            p.cajas_producidas,
            float(p.kilos_embalados),
            float(p.kilos_descarte),
            p.pallets_armados,
            float(p.rendimiento_porcentaje),
            float(p.cajas_por_hh),
        ]
        for p in partes_qs
    ]
    return generar_excel_operaciones('partes_packing_nimbus.xlsx', 'Produccion Packing', columnas, filas)
