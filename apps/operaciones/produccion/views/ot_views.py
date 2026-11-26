from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.operaciones.produccion.forms import (
    ConsumoInsumoParteForm,
    OrdenTrabajoPackingForm,
    PalletPackingForm,
    ParteDiarioPackingForm,
)
from apps.operaciones.produccion.models import OrdenTrabajoPacking
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def crear_ot_packing_view(request):
    """Crea una Orden de Trabajo de Packing."""
    form = OrdenTrabajoPackingForm(request.POST)
    if form.is_valid():
        ot = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'OrdenTrabajoPacking', ot.pk, str(ot))
        messages.success(request, f"OT '{ot.numero}' programada correctamente.")
    else:
        messages.error(request, f"Error creando OT de packing: {form.errors.as_text()}")
    return redirect('/operaciones/produccion/?tab=ots')


@login_required
@permiso_requerido('produccion.ver')
def detalle_ot_packing_view(request, ot_id):
    """Vista de detalle operativa de una OT de Packing: partes, consumos, pallets y cambio de estado."""
    ot = get_object_or_404(
        OrdenTrabajoPacking.objects.select_related('temporada', 'faena', 'linea', 'centro_costo', 'turno', 'responsable'),
        pk=ot_id,
    )
    partes = ot.partes_diarios.select_related('cuadrilla', 'turno', 'registrado_por').prefetch_related('consumos_insumos__producto', 'consumos_insumos__bodega')
    pallets = ot.pallets.all()

    context = {
        'ot': ot,
        'partes': partes,
        'pallets': pallets,
        'estados_ot': OrdenTrabajoPacking.Estado.choices,
        'form_parte': ParteDiarioPackingForm(initial={'orden_trabajo': ot, 'turno': ot.turno}),
        'form_pallet': PalletPackingForm(initial={'orden_trabajo': ot}),
        'form_consumo': ConsumoInsumoParteForm(),
    }
    return render(request, 'produccion/detalle_ot.html', context)


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def cambiar_estado_ot_packing_view(request, ot_id):
    """Actualiza el estado de una Orden de Trabajo de Packing."""
    ot = get_object_or_404(OrdenTrabajoPacking, pk=ot_id)
    nuevo_estado = (request.POST.get('estado') or OrdenTrabajoPacking.Estado.CERRADA).strip()
    validos = {choice[0] for choice in OrdenTrabajoPacking.Estado.choices}
    if nuevo_estado not in validos:
        messages.error(request, "Estado de OT inválido.")
    else:
        ot.estado = nuevo_estado
        ot.save(update_fields=['estado', 'updated_at'])
        registrar_auditoria_operaciones(request.user, 'UPDATE', 'OrdenTrabajoPacking', ot.pk, f"{ot.numero} -> {nuevo_estado}")
        messages.success(request, f"OT {ot.numero} actualizada a '{ot.get_estado_display()}'.")
    if request.POST.get('desde_detalle') == '1':
        return redirect('operaciones:operaciones_produccion:detalle_ot', ot_id=ot.pk)
    return redirect('/operaciones/produccion/?tab=ots')
