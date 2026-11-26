from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from apps.operaciones.compras.forms import (
    OrdenCompraRapidaForm,
    ProveedorForm,
    RequisicionRapidaForm,
)
from apps.operaciones.compras.models import OrdenCompra, Proveedor, RecepcionCompra, RequisicionCompra
from apps.operaciones.compras.services.compras_service import exportar_ocs_xlsx
from apps.operaciones.faenas.models import Faena
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('compras.ver')
def compras_index_view(request):
    """Vista principal de Requisiciones, Órdenes de Compra, Recepciones y Proveedores."""
    tab = request.GET.get('tab', 'ocs')
    estado_oc = (request.GET.get('estado_oc') or '').strip()
    faena_id = (request.GET.get('faena') or '').strip()
    q = (request.GET.get('q') or '').strip()

    ocs_qs = OrdenCompra.objects.select_related('proveedor', 'faena', 'bodega_destino').prefetch_related('items__producto')
    if estado_oc:
        ocs_qs = ocs_qs.filter(estado=estado_oc)
    if faena_id.isdigit():
        ocs_qs = ocs_qs.filter(faena_id=int(faena_id))
    if q:
        ocs_qs = ocs_qs.filter(Q(numero__icontains=q) | Q(proveedor__razon_social__icontains=q))

    requisiciones = RequisicionCompra.objects.select_related('faena', 'centro_costo', 'solicitante').prefetch_related('items__producto')[:60]
    recepciones = RecepcionCompra.objects.select_related('orden_compra', 'bodega', 'recibido_por')[:50]
    proveedores = Proveedor.objects.order_by('razon_social')

    context = {
        'tab_activo': tab,
        'estado_oc': estado_oc,
        'faena_id': faena_id,
        'q': q,
        'estados_oc': OrdenCompra.Estado.choices,
        'faenas_disponibles': Faena.objects.filter(activo=True).order_by('nombre'),
        'requisiciones': requisiciones,
        'ordenes_compra': ocs_qs[:60],
        'recepciones': recepciones,
        'proveedores': proveedores,
        'form_proveedor': ProveedorForm(),
        'form_requisicion': RequisicionRapidaForm(),
        'form_oc': OrdenCompraRapidaForm(),
    }
    return render(request, 'compras/index.html', context)


@login_required
@permiso_requerido('compras.ver')
def exportar_ocs_excel_view(request):
    """Descarga el listado de Órdenes de Compra en Excel."""
    ocs = OrdenCompra.objects.select_related('proveedor', 'faena', 'bodega_destino').order_by('-fecha_emision', '-id')
    return exportar_ocs_xlsx(ocs)
