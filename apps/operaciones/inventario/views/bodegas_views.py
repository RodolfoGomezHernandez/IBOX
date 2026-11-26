from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.inventario.forms import BodegaForm
from apps.operaciones.inventario.models import Bodega
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def crear_bodega_view(request):
    """Crea una nueva Bodega o Pañol."""
    form = BodegaForm(request.POST)
    if form.is_valid():
        bodega = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'Bodega', bodega.pk, str(bodega))
        messages.success(request, f"Bodega '{bodega.nombre}' creada correctamente.")
    else:
        messages.error(request, f"Error al crear bodega: {form.errors.as_text()}")
    return redirect('/operaciones/inventario/?tab=bodegas')


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def toggle_bodega_view(request, bodega_id):
    """Activa o desactiva una Bodega operativa."""
    bodega = get_object_or_404(Bodega, pk=bodega_id)
    bodega.activo = not bodega.activo
    bodega.save(update_fields=['activo', 'updated_at'])
    registrar_auditoria_operaciones(request.user, 'UPDATE', 'Bodega', bodega.pk, f"{bodega.codigo} activo={bodega.activo}")
    messages.success(request, f"Bodega '{bodega.nombre}' {'activada' if bodega.activo else 'desactivada'}.")
    return redirect('/operaciones/inventario/?tab=bodegas')
