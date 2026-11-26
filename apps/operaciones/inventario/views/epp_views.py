from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.operaciones.inventario.forms import EntregaEPPForm
from apps.operaciones.inventario.services.inventario_service import (
    obtener_resumen_epp_colaborador,
    registrar_entrega_epp,
)
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('inventario.entregar_epp')
@require_POST
def entregar_epp_view(request):
    """Entrega EPP o vestuario a un Colaborador descontando stock de Bodega."""
    form = EntregaEPPForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        try:
            entrega = registrar_entrega_epp(
                colaborador=cd['colaborador'],
                producto=cd['producto'],
                bodega=cd['bodega'],
                cantidad=cd['cantidad'],
                talla_entregada=cd.get('talla_entregada', ''),
                motivo=cd['motivo'],
                faena=cd.get('faena'),
                observacion=cd.get('observacion', ''),
                usuario=request.user,
            )
            messages.success(
                request,
                f"EPP entregado a {entrega.colaborador.nombre_completo} ({entrega.producto.nombre}, Talla {entrega.talla_entregada or '-'}).",
            )
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        messages.error(request, f"Error en entrega de EPP: {form.errors.as_text()}")
    return redirect('/operaciones/inventario/?tab=epp')


@login_required
@permiso_requerido('inventario.ver')
def ficha_epp_colaborador_view(request, rut):
    """Ficha nominal de EPP y vestuario entregado a un Colaborador de RRHH."""
    colaborador = get_object_or_404(Colaborador.objects.select_related('faena'), rut=rut)
    resumen = obtener_resumen_epp_colaborador(colaborador)
    resumen['form_epp'] = EntregaEPPForm(initial={'colaborador': colaborador, 'faena': colaborador.faena})
    return render(request, 'inventario/ficha_epp_colaborador.html', resumen)


@login_required
@permiso_requerido('inventario.ver')
@require_GET
def api_colaborador_tallas_view(request, rut):
    """API JSON para autocompletar tallas y faena desde RRHH al entregar EPP."""
    colaborador = get_object_or_404(Colaborador.objects.select_related('faena'), rut=rut)
    return JsonResponse({
        'rut': colaborador.rut,
        'nombre_completo': colaborador.nombre_completo,
        'talla_ropa': colaborador.talla_ropa or '',
        'numero_calzado': colaborador.numero_calzado or '',
        'faena_id': colaborador.faena_id,
        'faena_nombre': colaborador.faena.nombre if colaborador.faena else '',
    })
