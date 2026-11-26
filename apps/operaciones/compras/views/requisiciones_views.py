from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.operaciones.compras.forms import (
    ConvertirRequisicionOCForm,
    RequisicionItemForm,
    RequisicionRapidaForm,
)
from apps.operaciones.compras.models import RequisicionCompra, RequisicionItem
from apps.operaciones.compras.services.compras_service import (
    convertir_requisicion_a_oc,
    resolver_requisicion,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def crear_requisicion_view(request):
    """Crea una Requisición de Compra con su ítem inicial."""
    form = RequisicionRapidaForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        with transaction.atomic():
            req = RequisicionCompra.objects.create(
                solicitante=request.user,
                temporada=cd.get('temporada'),
                faena=cd.get('faena'),
                centro_costo=cd.get('centro_costo'),
                fecha_requerida=cd['fecha_requerida'],
                justificacion=cd.get('justificacion', ''),
                estado=RequisicionCompra.Estado.PENDIENTE_APROBACION,
            )
            RequisicionItem.objects.create(
                requisicion=req,
                producto=cd['producto'],
                cantidad_solicitada=cd['cantidad_solicitada'],
            )
            registrar_auditoria_operaciones(request.user, 'CREATE', 'RequisicionCompra', req.pk, req.codigo)
        messages.success(request, f"Requisición '{req.codigo}' enviada a aprobación.")
    else:
        messages.error(request, f"Error creando requisición: {form.errors.as_text()}")
    return redirect('/operaciones/compras/?tab=requisiciones')


@login_required
@permiso_requerido('compras.ver')
def detalle_requisicion_view(request, requisicion_id):
    """Detalle multi-ítem de una Requisición de Compra con opción de conversión a OC."""
    req = get_object_or_404(
        RequisicionCompra.objects.select_related('faena', 'centro_costo', 'temporada', 'solicitante', 'aprobado_por'),
        pk=requisicion_id,
    )
    items = req.items.select_related('producto').all()
    context = {
        'req': req,
        'items': items,
        'form_item': RequisicionItemForm(),
        'form_convertir': ConvertirRequisicionOCForm(),
    }
    return render(request, 'compras/detalle_requisicion.html', context)


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def agregar_item_requisicion_view(request, requisicion_id):
    """Agrega un ítem adicional a una Requisición editable."""
    req = get_object_or_404(RequisicionCompra, pk=requisicion_id)
    if req.estado not in (RequisicionCompra.Estado.BORRADOR, RequisicionCompra.Estado.PENDIENTE_APROBACION):
        messages.error(request, "Solo se pueden agregar ítems a requisiciones pendientes o en borrador.")
        return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)

    form = RequisicionItemForm(request.POST)
    if form.is_valid():
        item = form.save(commit=False)
        item.requisicion = req
        item.save()
        messages.success(request, f"Ítem '{item.producto.sku}' agregado a {req.codigo}.")
    else:
        messages.error(request, f"Error agregando ítem: {form.errors.as_text()}")
    return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)


@login_required
@permiso_requerido('compras.aprobar')
@require_POST
def resolver_requisicion_view(request, requisicion_id):
    """Aprueba o rechaza una Requisición de Compra."""
    req = get_object_or_404(RequisicionCompra, pk=requisicion_id)
    accion = request.POST.get('accion', 'aprobar')
    motivo = request.POST.get('motivo_rechazo', '')
    try:
        resolver_requisicion(req, aprobar=(accion == 'aprobar'), usuario=request.user, motivo_rechazo=motivo)
        messages.success(request, f"Requisición {req.codigo} marcada como {req.get_estado_display()}.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    if request.POST.get('desde_detalle') == '1':
        return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)
    return redirect('/operaciones/compras/?tab=requisiciones')


@login_required
@permiso_requerido('compras.gestionar')
@require_POST
def convertir_requisicion_oc_view(request, requisicion_id):
    """Convierte una Requisición Aprobada en Orden de Compra copiando todos sus ítems."""
    req = get_object_or_404(RequisicionCompra, pk=requisicion_id)
    form = ConvertirRequisicionOCForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        precios = {}
        for item in req.items.all():
            raw = request.POST.get(f'precio_{item.pk}', '').strip()
            if raw:
                try:
                    precios[item.pk] = Decimal(raw)
                except InvalidOperation:
                    messages.error(request, f"Precio inválido para {item.producto.sku}.")
                    return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)
        try:
            oc = convertir_requisicion_a_oc(
                requisicion=req,
                proveedor=cd['proveedor'],
                bodega_destino=cd['bodega_destino'],
                precios_por_item=precios,
                fecha_entrega_estimada=cd.get('fecha_entrega_estimada'),
                observacion=cd.get('observacion', ''),
                usuario=request.user,
            )
            messages.success(request, f"Orden de Compra {oc.numero} generada desde {req.codigo}.")
            return redirect('operaciones:operaciones_compras:detalle_oc', oc_id=oc.pk)
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        messages.error(request, f"Error convirtiendo a OC: {form.errors.as_text()}")
    return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)
