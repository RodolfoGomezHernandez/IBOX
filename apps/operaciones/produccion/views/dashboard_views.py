from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import render

from apps.operaciones.faenas.models import Faena
from apps.operaciones.produccion.forms import (
    LineaPackingForm,
    OrdenMantenimientoPackingForm,
    OrdenTrabajoPackingForm,
    PalletPackingForm,
    ParteDiarioPackingForm,
)
from apps.operaciones.produccion.models import (
    LineaPacking,
    OrdenMantenimientoPacking,
    OrdenTrabajoPacking,
    PalletPacking,
    ParteDiarioPacking,
)
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('produccion.ver')
def produccion_index_view(request):
    """Vista principal de Producción Packing: OTs, Partes Diarios, Pallets, Líneas y Mantenimiento."""
    tab = request.GET.get('tab', 'ots')
    faena_id = (request.GET.get('faena') or '').strip()
    estado_ot = (request.GET.get('estado_ot') or '').strip()
    q = (request.GET.get('q') or '').strip()

    ots_qs = OrdenTrabajoPacking.objects.select_related('faena', 'linea', 'turno', 'centro_costo', 'responsable').prefetch_related('partes_diarios')
    if faena_id.isdigit():
        ots_qs = ots_qs.filter(faena_id=int(faena_id))
    if estado_ot:
        ots_qs = ots_qs.filter(estado=estado_ot)
    if q:
        ots_qs = ots_qs.filter(Q(numero__icontains=q) | Q(especie__icontains=q) | Q(variedad__icontains=q) | Q(lote_productor__icontains=q))

    partes = ParteDiarioPacking.objects.select_related(
        'orden_trabajo', 'orden_trabajo__faena', 'cuadrilla', 'turno'
    ).prefetch_related('consumos_insumos__producto')[:60]
    pallets = PalletPacking.objects.select_related('orden_trabajo', 'faena')[:60]
    lineas = LineaPacking.objects.select_related('faena').order_by('faena__orden', 'codigo')
    mantenciones = OrdenMantenimientoPacking.objects.select_related('faena', 'linea', 'centro_costo', 'responsable')[:60]

    agregados = ParteDiarioPacking.objects.aggregate(
        total_cajas=Sum('cajas_producidas'),
        total_pallets=Sum('pallets_armados'),
        total_kilos_embalados=Sum('kilos_embalados'),
    )
    context = {
        'tab_activo': tab,
        'faena_id': faena_id,
        'estado_ot': estado_ot,
        'q': q,
        'faenas_disponibles': Faena.objects.filter(activo=True).order_by('nombre'),
        'estados_ot': OrdenTrabajoPacking.Estado.choices,
        'ots': ots_qs[:60],
        'partes': partes,
        'pallets': pallets,
        'lineas': lineas,
        'mantenciones': mantenciones,
        'total_cajas': agregados['total_cajas'] or 0,
        'total_pallets': agregados['total_pallets'] or 0,
        'total_kilos_embalados': agregados['total_kilos_embalados'] or 0,
        'form_linea': LineaPackingForm(),
        'form_ot': OrdenTrabajoPackingForm(),
        'form_parte': ParteDiarioPackingForm(),
        'form_pallet': PalletPackingForm(),
        'form_mantencion': OrdenMantenimientoPackingForm(),
    }
    return render(request, 'produccion/index.html', context)
