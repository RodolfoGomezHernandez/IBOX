from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.produccion.forms import PalletPackingForm
from apps.operaciones.produccion.models import PalletPacking
from apps.operaciones.produccion.services.produccion_service import registrar_pallet_packing
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def crear_pallet_packing_view(request):
    """Registra un Pallet armado en línea de Packing."""
    form = PalletPackingForm(request.POST)
    desde_ot = request.POST.get('desde_detalle_ot')
    if form.is_valid():
        cd = form.cleaned_data
        pallet = registrar_pallet_packing(
            orden_trabajo=cd['orden_trabajo'],
            cantidad_cajas=cd['cantidad_cajas'],
            kilos_netos=cd['kilos_netos'],
            calibre=cd.get('calibre', ''),
            observacion=cd.get('observacion', ''),
            usuario=request.user,
        )
        messages.success(request, f"Pallet {pallet.codigo_pallet} registrado ({pallet.cantidad_cajas} cajas).")
    else:
        messages.error(request, f"Error registrando pallet: {form.errors.as_text()}")
    if desde_ot and str(desde_ot).isdigit():
        return redirect('operaciones:operaciones_produccion:detalle_ot', ot_id=int(desde_ot))
    return redirect('/operaciones/produccion/?tab=pallets')


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def cambiar_estado_pallet_view(request, pallet_id):
    """Mueve un Pallet entre ARMADO -> EN_CAMARA_FRIO -> DESPACHADO."""
    pallet = get_object_or_404(PalletPacking, pk=pallet_id)
    nuevo_estado = (request.POST.get('estado') or '').strip()
    validos = {c[0] for c in PalletPacking.Estado.choices}
    if nuevo_estado in validos:
        pallet.estado = nuevo_estado
        pallet.save(update_fields=['estado', 'updated_at'])
        registrar_auditoria_operaciones(request.user, 'UPDATE', 'PalletPacking', pallet.pk, f"{pallet.codigo_pallet} -> {nuevo_estado}")
        messages.success(request, f"Pallet {pallet.codigo_pallet} actualizado a '{pallet.get_estado_display()}'.")
    else:
        messages.error(request, "Estado de pallet no válido.")
    if request.POST.get('desde_detalle_ot') == '1':
        return redirect('operaciones:operaciones_produccion:detalle_ot', ot_id=pallet.orden_trabajo_id)
    return redirect('/operaciones/produccion/?tab=pallets')
