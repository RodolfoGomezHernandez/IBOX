from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.shortcuts import render

from core.decorators import permiso_requerido
from apps.operaciones.compras.models import OrdenCompra, Proveedor, RequisicionCompra
from apps.operaciones.faenas.models import AsignacionCuadrilla, Cuadrilla, Faena
from apps.operaciones.inventario.models import Bodega, EntregaEPP, Producto
from apps.operaciones.produccion.models import LineaPacking, OrdenTrabajoPacking, ParteDiarioPacking


@login_required
@permiso_requerido('operaciones.ver')
def operaciones_hub_view(request):
    """Panel resumen de la Gerencia de Operaciones y Cadena de Suministro."""
    context = {
        'faenas_activas': Faena.objects.filter(activo=True).count(),
        'cuadrillas_activas': Cuadrilla.objects.filter(activo=True).count(),
        'colaboradores_asignados': AsignacionCuadrilla.objects.filter(activo=True).count(),
        'bodegas_activas': Bodega.objects.filter(activo=True).count(),
        'productos_activos': Producto.objects.filter(activo=True).count(),
        'productos_bajo_minimo': Producto.objects.filter(activo=True, stock_actual__lte=F('stock_minimo')).count(),
        'entregas_epp_total': EntregaEPP.objects.count(),
        'proveedores_activos': Proveedor.objects.filter(activo=True).count(),
        'requisiciones_pendientes': RequisicionCompra.objects.filter(estado=RequisicionCompra.Estado.PENDIENTE_APROBACION).count(),
        'ocs_abiertas': OrdenCompra.objects.filter(
            estado__in=[OrdenCompra.Estado.EMITIDA, OrdenCompra.Estado.RECEPCION_PARCIAL]
        ).count(),
        'lineas_packing': LineaPacking.objects.filter(activo=True).count(),
        'ots_activas': OrdenTrabajoPacking.objects.filter(
            estado__in=[OrdenTrabajoPacking.Estado.PROGRAMADA, OrdenTrabajoPacking.Estado.EN_PROCESO]
        ).count(),
        'cajas_embaladas_total': ParteDiarioPacking.objects.aggregate(total=Sum('cajas_producidas'))['total'] or 0,
        'ultimas_ots': OrdenTrabajoPacking.objects.select_related('faena', 'linea').order_by('-fecha_programada', '-id')[:5],
        'ultimas_entregas_epp': EntregaEPP.objects.select_related('colaborador', 'producto', 'bodega').order_by('-fecha_entrega', '-id')[:5],
    }
    return render(request, 'operaciones/hub.html', context)
