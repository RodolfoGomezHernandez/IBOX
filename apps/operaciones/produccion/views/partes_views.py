from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.produccion.forms import ConsumoInsumoParteForm, ParteDiarioPackingForm
from apps.operaciones.produccion.models import ParteDiarioPacking
from apps.operaciones.produccion.services.produccion_service import (
    exportar_partes_packing_xlsx,
    registrar_consumo_adicional_parte,
    registrar_parte_diario_y_consumos,
)
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def registrar_parte_packing_view(request):
    """Registra un Parte Diario de Packing con consumo opcional de insumos desde Inventario."""
    form = ParteDiarioPackingForm(request.POST)
    desde_ot = request.POST.get('desde_detalle_ot')
    if form.is_valid():
        cd = form.cleaned_data
        consumos = []
        if cd.get('bodega_insumo') and cd.get('producto_insumo') and cd.get('cantidad_insumo'):
            consumos.append({
                'bodega': cd['bodega_insumo'],
                'producto': cd['producto_insumo'],
                'cantidad': cd['cantidad_insumo'],
            })
        try:
            parte = registrar_parte_diario_y_consumos(
                orden_trabajo=cd['orden_trabajo'],
                cuadrilla=cd.get('cuadrilla'),
                turno=cd.get('turno'),
                fecha=cd['fecha'],
                dotacion_presente=cd['dotacion_presente'],
                horas_trabajadas=cd['horas_trabajadas'],
                kilos_ingresados=cd['kilos_ingresados'],
                cajas_producidas=cd['cajas_producidas'],
                kilos_embalados=cd['kilos_embalados'],
                kilos_descarte=cd['kilos_descarte'],
                pallets_armados=cd['pallets_armados'],
                observacion=cd.get('observacion', ''),
                consumos=consumos,
                usuario=request.user,
            )
            messages.success(request, f"Parte diario registrado para {parte.orden_trabajo.numero} ({parte.cajas_producidas} cajas).")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        messages.error(request, f"Error en parte diario: {form.errors.as_text()}")
    if desde_ot and str(desde_ot).isdigit():
        return redirect('operaciones:operaciones_produccion:detalle_ot', ot_id=int(desde_ot))
    return redirect('/operaciones/produccion/?tab=partes')


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def agregar_consumo_parte_view(request, parte_id):
    """Agrega un consumo adicional de material de embalaje a un Parte Diario ya registrado."""
    parte = get_object_or_404(ParteDiarioPacking, pk=parte_id)
    form = ConsumoInsumoParteForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        try:
            consumo = registrar_consumo_adicional_parte(
                parte_diario=parte,
                bodega=cd['bodega'],
                producto=cd['producto'],
                cantidad=cd['cantidad'],
                usuario=request.user,
            )
            messages.success(request, f"Consumo {consumo.producto.sku} x {consumo.cantidad_consumida} descontado de {consumo.bodega.codigo}.")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        messages.error(request, f"Error agregando consumo: {form.errors.as_text()}")
    return redirect('operaciones:operaciones_produccion:detalle_ot', ot_id=parte.orden_trabajo_id)


@login_required
@permiso_requerido('produccion.ver')
def exportar_partes_excel_view(request):
    """Descarga los partes diarios de Packing en formato Excel."""
    partes = ParteDiarioPacking.objects.select_related(
        'orden_trabajo', 'orden_trabajo__faena', 'orden_trabajo__linea', 'cuadrilla'
    ).order_by('-fecha', '-id')
    return exportar_partes_packing_xlsx(partes)
