from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.operaciones.compras.models import RequisicionCompra, RequisicionItem
from apps.operaciones.inventario.forms import MovimientoInventarioForm, ProductoForm
from apps.operaciones.inventario.models import (
    Bodega,
    CategoriaProducto,
    EntregaEPP,
    MovimientoInventario,
    Producto,
    StockBodega,
)
from apps.operaciones.inventario.services.inventario_service import (
    exportar_kardex_xlsx,
    exportar_stock_xlsx,
    registrar_movimiento,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


def _asegurar_categorias_inventario_base():
    """Siembra categorías iniciales orientadas a Packing y EPP si el catálogo está vacío."""
    if CategoriaProducto.objects.exists():
        return
    base = [
        ('PACK-CAJ', 'CAJAS Y ENVASES PACKING', False),
        ('PACK-EMB', 'MATERIAL DE EMBALAJE Y PALETIZADO', False),
        ('EPP-SEG', 'EPP Y SEGURIDAD INDUSTRIAL', True),
        ('EPP-VES', 'VESTUARIO Y CALZADO DE TRABAJO', True),
        ('INS-OPE', 'INSUMOS OPERACIONALES Y ASEO', False),
    ]
    for cod, nom, es_epp in base:
        CategoriaProducto.objects.get_or_create(codigo=cod, defaults={'nombre': nom, 'es_epp': es_epp})


@login_required
@permiso_requerido('inventario.ver')
def inventario_index_view(request):
    """Vista principal de Bodegas, Existencias, Kardex PMP y Control de EPP."""
    from apps.operaciones.inventario.forms import BodegaForm, EntregaEPPForm

    _asegurar_categorias_inventario_base()
    tab = request.GET.get('tab', 'stock')
    q = (request.GET.get('q') or '').strip()
    cat_id = (request.GET.get('categoria') or '').strip()
    solo_bajo_minimo = request.GET.get('bajo_minimo') == '1'

    productos_qs = Producto.objects.select_related('categoria').order_by('nombre', 'talla')
    if q:
        productos_qs = productos_qs.filter(Q(sku__icontains=q) | Q(nombre__icontains=q) | Q(talla__icontains=q))
    if cat_id.isdigit():
        productos_qs = productos_qs.filter(categoria_id=int(cat_id))
    if solo_bajo_minimo:
        productos_qs = productos_qs.filter(activo=True, stock_actual__lte=F('stock_minimo'))

    bodegas = Bodega.objects.select_related('faena', 'responsable').order_by('codigo')
    existencias = StockBodega.objects.select_related('bodega', 'producto', 'producto__categoria').filter(cantidad__gt=0)
    movimientos = MovimientoInventario.objects.select_related(
        'producto', 'bodega_origen', 'bodega_destino', 'faena', 'colaborador', 'usuario'
    )[:80]
    entregas_epp = EntregaEPP.objects.select_related('colaborador', 'producto', 'bodega', 'faena')[:80]

    context = {
        'tab_activo': tab,
        'q': q,
        'cat_id': cat_id,
        'solo_bajo_minimo': solo_bajo_minimo,
        'categorias': CategoriaProducto.objects.filter(activo=True).order_by('nombre'),
        'productos': productos_qs,
        'bodegas': bodegas,
        'existencias': existencias,
        'movimientos': movimientos,
        'entregas_epp': entregas_epp,
        'alertas_stock': Producto.objects.filter(activo=True, stock_actual__lte=F('stock_minimo')).count(),
        'form_bodega': BodegaForm(),
        'form_producto': ProductoForm(),
        'form_movimiento': MovimientoInventarioForm(),
        'form_epp': EntregaEPPForm(),
    }
    return render(request, 'inventario/index.html', context)


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def crear_producto_view(request):
    """Registra un nuevo Producto, Material de Packing o artículo EPP."""
    form = ProductoForm(request.POST)
    if form.is_valid():
        producto = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'Producto', producto.pk, str(producto))
        messages.success(request, f"Producto '{producto.sku} - {producto.nombre}' registrado.")
    else:
        messages.error(request, f"Error al registrar producto: {form.errors.as_text()}")
    return redirect('/operaciones/inventario/?tab=stock')


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def editar_producto_view(request, producto_id):
    """Actualiza datos maestros de un Producto (nombre, stock mínimo, categoría, talla)."""
    producto = get_object_or_404(Producto, pk=producto_id)
    form = ProductoForm(request.POST, instance=producto)
    if form.is_valid():
        producto = form.save()
        registrar_auditoria_operaciones(request.user, 'UPDATE', 'Producto', producto.pk, str(producto))
        messages.success(request, f"Producto '{producto.sku}' actualizado.")
    else:
        messages.error(request, f"Error actualizando producto: {form.errors.as_text()}")
    return redirect('/operaciones/inventario/?tab=stock')


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def registrar_movimiento_view(request):
    """Registra un movimiento manual de inventario (ajuste, salida a faena o traspaso)."""
    form = MovimientoInventarioForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        try:
            mov = registrar_movimiento(
                tipo=cd['tipo'],
                producto=cd['producto'],
                cantidad=cd['cantidad'],
                bodega_origen=cd.get('bodega_origen'),
                bodega_destino=cd.get('bodega_destino'),
                costo_unitario=cd.get('costo_unitario'),
                faena=cd.get('faena'),
                centro_costo=cd.get('centro_costo'),
                observacion=cd.get('observacion', ''),
                usuario=request.user,
            )
            messages.success(request, f"Movimiento registrado: {mov.get_tipo_display()} ({mov.producto.sku} x {mov.cantidad}).")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        messages.error(request, f"Datos inválidos en movimiento: {form.errors.as_text()}")
    return redirect('/operaciones/inventario/?tab=kardex')


@login_required
@permiso_requerido('inventario.gestionar')
@require_POST
def generar_requisicion_reposicion_view(request, producto_id):
    """Conecta Inventario con Compras: genera una Requisición por stock bajo mínimo."""
    producto = get_object_or_404(Producto, pk=producto_id)
    faltante = max(Decimal('1.000'), (producto.stock_minimo - producto.stock_actual) + producto.stock_minimo)
    with transaction.atomic():
        req = RequisicionCompra.objects.create(
            solicitante=request.user,
            fecha_requerida=date.today(),
            justificacion=f"Reposición automática por alerta de stock mínimo ({producto.sku}: stock {producto.stock_actual} / mín {producto.stock_minimo}).",
            estado=RequisicionCompra.Estado.PENDIENTE_APROBACION,
        )
        RequisicionItem.objects.create(
            requisicion=req,
            producto=producto,
            cantidad_solicitada=faltante,
        )
        registrar_auditoria_operaciones(request.user, 'CREATE', 'RequisicionCompra', req.pk, f"{req.codigo} desde alerta {producto.sku}")
    messages.success(request, f"Requisición {req.codigo} generada en Compras por {faltante} {producto.unidad_medida} de {producto.sku}.")
    return redirect('operaciones:operaciones_compras:detalle_requisicion', requisicion_id=req.pk)


@login_required
@permiso_requerido('inventario.ver')
def exportar_stock_excel_view(request):
    """Descarga maestro de stock valorizado en Excel."""
    productos = Producto.objects.select_related('categoria').order_by('nombre', 'talla')
    return exportar_stock_xlsx(productos)


@login_required
@permiso_requerido('inventario.ver')
def exportar_kardex_excel_view(request):
    """Descarga Kardex valorizado en Excel."""
    movs = MovimientoInventario.objects.select_related(
        'producto', 'bodega_origen', 'bodega_destino', 'faena', 'colaborador'
    ).order_by('-fecha_movimiento', '-id')[:500]
    return exportar_kardex_xlsx(movs)
