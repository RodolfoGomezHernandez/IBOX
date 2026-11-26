from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.produccion.forms import LineaPackingForm, OrdenMantenimientoPackingForm
from apps.operaciones.produccion.models import OrdenMantenimientoPacking
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def crear_linea_packing_view(request):
    """Crea una línea de packing asociada a una Faena."""
    form = LineaPackingForm(request.POST)
    if form.is_valid():
        linea = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'LineaPacking', linea.pk, str(linea))
        messages.success(request, f"Línea '{linea.nombre}' registrada correctamente.")
    else:
        messages.error(request, f"Error creando línea de packing: {form.errors.as_text()}")
    return redirect('/operaciones/produccion/?tab=lineas')


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def crear_mantencion_packing_view(request):
    """Crea una Orden de Mantenimiento preventivo o correctivo para equipos de Packing."""
    form = OrdenMantenimientoPackingForm(request.POST)
    if form.is_valid():
        mt = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'OrdenMantenimientoPacking', mt.pk, str(mt))
        messages.success(request, f"Orden de Mantenimiento '{mt.numero}' registrada.")
    else:
        messages.error(request, f"Error registrando mantención: {form.errors.as_text()}")
    return redirect('/operaciones/produccion/?tab=mantenimiento')


@login_required
@permiso_requerido('produccion.gestionar')
@require_POST
def cerrar_mantencion_packing_view(request, mantencion_id):
    """Cierra una Orden de Mantenimiento."""
    mt = get_object_or_404(OrdenMantenimientoPacking, pk=mantencion_id)
    mt.estado = OrdenMantenimientoPacking.Estado.CERRADA
    mt.fecha_cierre = date.today()
    mt.save(update_fields=['estado', 'fecha_cierre', 'updated_at'])
    registrar_auditoria_operaciones(request.user, 'UPDATE', 'OrdenMantenimientoPacking', mt.pk, f"{mt.numero} cerrada")
    messages.success(request, f"Mantención {mt.numero} cerrada.")
    return redirect('/operaciones/produccion/?tab=mantenimiento')
