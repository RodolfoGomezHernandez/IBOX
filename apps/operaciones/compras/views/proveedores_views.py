from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.compras.forms import ProveedorForm
from apps.operaciones.compras.models import Proveedor
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def crear_proveedor_view(request):
    """Crea un Proveedor de materiales/servicios operativos."""
    form = ProveedorForm(request.POST)
    if form.is_valid():
        prov = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'Proveedor', prov.pk, str(prov))
        messages.success(request, f"Proveedor '{prov.razon_social}' registrado.")
    else:
        messages.error(request, f"Error registrando proveedor: {form.errors.as_text()}")
    return redirect('/operaciones/compras/?tab=proveedores')


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def toggle_proveedor_view(request, proveedor_id):
    """Activa o desactiva un Proveedor."""
    prov = get_object_or_404(Proveedor, pk=proveedor_id)
    prov.activo = not prov.activo
    prov.save(update_fields=['activo', 'updated_at'])
    registrar_auditoria_operaciones(request.user, 'UPDATE', 'Proveedor', prov.pk, f"{prov.rut} activo={prov.activo}")
    messages.success(request, f"Proveedor '{prov.razon_social}' {'activado' if prov.activo else 'desactivado'}.")
    return redirect('/operaciones/compras/?tab=proveedores')
