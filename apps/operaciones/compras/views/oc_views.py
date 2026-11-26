from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.operaciones.compras.forms import OrdenCompraItemForm, OrdenCompraRapidaForm
from apps.operaciones.compras.models import OrdenCompra, OrdenCompraItem, RequisicionCompra
from apps.operaciones.compras.services.compras_service import (
    anular_orden_compra,
    registrar_recepcion_orden_compra,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def crear_oc_view(request):
    """Crea una Orden de Compra emitida a Proveedor."""
    form = OrdenCompraRapidaForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        with transaction.atomic():
            oc = OrdenCompra.objects.create(
                proveedor=cd['proveedor'],
                requisicion=cd.get('requisicion'),
                faena=cd.get('faena'),
                centro_costo=cd.get('centro_costo'),
                bodega_destino=cd['bodega_destino'],
                fecha_entrega_estimada=cd.get('fecha_entrega_estimada'),
                observacion=cd.get('observacion', ''),
                estado=OrdenCompra.Estado.EMITIDA,
                creado_por=request.user,
            )
            OrdenCompraItem.objects.create(
                orden_compra=oc,
                producto=cd['producto'],
                cantidad_pedida=cd['cantidad_pedida'],
                precio_unitario_neto=cd['precio_unitario_neto'],
            )
            oc.recalcular_total()
            if oc.requisicion_id:
                RequisicionCompra.objects.filter(pk=oc.requisicion_id).update(
                    estado=RequisicionCompra.Estado.CONVERTIDA_OC
                )
            registrar_auditoria_operaciones(request.user, 'CREATE', 'OrdenCompra', oc.pk, oc.numero)
        messages.success(request, f"Orden de Compra '{oc.numero}' emitida correctamente.")
    else:
        messages.error(request, f"Error emitiendo OC: {form.errors.as_text()}")
    return redirect('/operaciones/compras/?tab=ocs')


@login_required
@permiso_requerido('compras.ver')
def detalle_oc_view(request, oc_id):
    """Vista de detalle multi-ítem de Orden de Compra con recepción línea a línea."""
    oc = get_object_or_404(
        OrdenCompra.objects.select_related('proveedor', 'requisicion', 'faena', 'centro_costo', 'bodega_destino', 'creado_por'),
        pk=oc_id,
    )
    items = oc.items.select_related('producto').all()
    recepciones = oc.recepciones.select_related('bodega', 'recibido_por').all()
    context = {
        'oc': oc,
        'items': items,
        'recepciones': recepciones,
        'form_item': OrdenCompraItemForm(),
    }
    return render(request, 'compras/detalle_oc.html', context)


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def agregar_item_oc_view(request, oc_id):
    """Agrega un ítem adicional a una Orden de Compra antes de su recepción total."""
    oc = get_object_or_404(OrdenCompra, pk=oc_id)
    if oc.estado in (OrdenCompra.Estado.RECIBIDA, OrdenCompra.Estado.ANULADA):
        messages.error(request, "No se pueden agregar ítems a una OC recibida o anulada.")
        return redirect('operaciones:operaciones_compras:detalle_oc', oc_id=oc.pk)

    form = OrdenCompraItemForm(request.POST)
    if form.is_valid():
        item = form.save(commit=False)
        item.orden_compra = oc
        item.save()
        oc.recalcular_total()
        messages.success(request, f"Ítem '{item.producto.sku}' agregado a {oc.numero}.")
    else:
        messages.error(request, f"Error agregando ítem: {form.errors.as_text()}")
    return redirect('operaciones:operaciones_compras:detalle_oc', oc_id=oc.pk)


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def recepcionar_oc_view(request, oc_id):
    """Registra la recepción física completa o parcial línea a línea de una OC."""
    oc = get_object_or_404(OrdenCompra, pk=oc_id)
    numero_doc = (request.POST.get('numero_documento') or '').strip()
    desde_detalle = request.POST.get('desde_detalle') == '1'
    destino_redirect = (
        redirect('operaciones:operaciones_compras:detalle_oc', oc_id=oc.pk)
        if desde_detalle
        else redirect('/operaciones/compras/?tab=ocs')
    )
    if not numero_doc:
        messages.error(request, "Debe indicar el número de Guía o Factura de recepción.")
        return destino_redirect

    cantidades = {}
    for item in oc.items.all():
        raw_val = request.POST.get(f'item_{item.pk}', '').strip()
        if raw_val:
            try:
                val = Decimal(raw_val)
                if val > 0:
                    cantidades[item.pk] = val
            except InvalidOperation:
                messages.error(request, f"Cantidad inválida para {item.producto.sku}.")
                return destino_redirect
        elif item.cantidad_pendiente > 0 and request.POST.get('recepcion_completa') == '1':
            cantidades[item.pk] = item.cantidad_pendiente

    try:
        rec = registrar_recepcion_orden_compra(
            orden_compra=oc,
            numero_documento=numero_doc,
            cantidades_por_item=cantidades,
            usuario=request.user,
            observacion=request.POST.get('observacion', ''),
        )
        messages.success(request, f"Recepción {rec.numero_documento} registrada e ingresada a Bodega {rec.bodega.nombre}.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    return destino_redirect


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def anular_oc_view(request, oc_id):
    """Anula una Orden de Compra sin recepciones."""
    oc = get_object_or_404(OrdenCompra, pk=oc_id)
    try:
        anular_orden_compra(oc, usuario=request.user)
        messages.success(request, f"Orden de Compra {oc.numero} anulada.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    return redirect('operaciones:operaciones_compras:detalle_oc', oc_id=oc.pk)
