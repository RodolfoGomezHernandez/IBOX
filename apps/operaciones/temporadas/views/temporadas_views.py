from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.administracion_finanzas.personas.models import Temporada
from apps.operaciones.temporadas.forms import AperturaTemporadaForm
from apps.operaciones.temporadas.models import HistorialAperturaTemporada
from apps.operaciones.temporadas.services import (
    abrir_nueva_temporada,
    cerrar_temporada,
    obtener_colaboradores_heredables,
    obtener_metricas_caja_temporada,
)
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('temporadas.ver')
def temporadas_index_view(request):
    """
    Panel principal de Temporadas de la Gerencia de Operaciones.
    Centraliza apertura con herencia, cierre histórico y comparativo entre campañas.
    """
    temporadas = list(Temporada.objects.all().order_by('-fecha_inicio', 'nombre'))
    resumenes = [obtener_metricas_caja_temporada(t) for t in temporadas]

    temp_a_id = request.GET.get('temp_a', '').strip()
    temp_b_id = request.GET.get('temp_b', '').strip()
    comp_a = None
    comp_b = None

    if temp_a_id.isdigit():
        t_a = next((t for t in temporadas if t.id == int(temp_a_id)), None)
        if t_a:
            comp_a = obtener_metricas_caja_temporada(t_a)
    elif len(temporadas) >= 1:
        comp_a = resumenes[0]

    if temp_b_id.isdigit():
        t_b = next((t for t in temporadas if t.id == int(temp_b_id)), None)
        if t_b:
            comp_b = obtener_metricas_caja_temporada(t_b)
    elif len(temporadas) >= 2:
        comp_b = resumenes[1]

    origen_default = next((t for t in temporadas if t.es_vigente_defecto or t.estado == 'EN_CURSO'), None)
    if not origen_default and temporadas:
        origen_default = temporadas[0]

    form_apertura = AperturaTemporadaForm(initial={
        'temporada_origen': origen_default.id if origen_default else None,
        'estado': 'EN_CURSO',
        'heredar_indefinidos': True,
        'clonar_faenas': True,
    })

    indefinidos_preview = len(obtener_colaboradores_heredables(temporada_origen=origen_default))
    historial_aperturas = (
        HistorialAperturaTemporada.objects.select_related('temporada', 'temporada_origen', 'ejecutado_por')[:10]
    )

    context = {
        'temporadas': temporadas,
        'resumenes': resumenes,
        'form_apertura': form_apertura,
        'indefinidos_preview': indefinidos_preview,
        'historial_aperturas': historial_aperturas,
        'comp_a': comp_a,
        'comp_b': comp_b,
        'tab_activa': request.GET.get('tab', 'campanas'),
    }
    return render(request, 'operaciones_temporadas/index.html', context)


@login_required
@permiso_requerido('temporadas.gestionar')
@require_POST
def abrir_temporada_view(request):
    form = AperturaTemporadaForm(request.POST)
    if not form.is_valid():
        for campo, errores in form.errors.items():
            messages.error(request, f'{campo}: {", ".join(errores)}')
        return redirect('operaciones:operaciones_temporadas:index')

    cd = form.cleaned_data
    nueva, historial = abrir_nueva_temporada(
        nombre=cd['nombre'],
        fruta=cd.get('fruta', ''),
        fecha_inicio=cd['fecha_inicio'],
        fecha_fin=cd.get('fecha_fin'),
        estado=cd.get('estado', 'PLANIFICADA'),
        es_vigente_defecto=cd.get('es_vigente_defecto', False),
        descripcion=cd.get('descripcion', ''),
        temporada_origen=cd.get('temporada_origen'),
        heredar_indefinidos=cd.get('heredar_indefinidos', True),
        clonar_faenas=cd.get('clonar_faenas', True),
        clonar_cuadrillas=cd.get('clonar_cuadrillas', False),
        usuario=request.user,
    )

    # Si se marcó como vigente por defecto, actualizar también el contexto de sesión actual
    if nueva.es_vigente_defecto:
        request.session['temporada_activa_id'] = nueva.id

    messages.success(
        request,
        f'Temporada "{nueva.nombre}" creada. '
        f'Se heredaron {historial.colaboradores_heredados} contratos permanentes y '
        f'se clonaron {historial.faenas_clonadas} faenas.',
    )
    return redirect('operaciones:operaciones_temporadas:index')


@login_required
@permiso_requerido('temporadas.gestionar')
@require_POST
def cambiar_estado_temporada_view(request, temporada_id: int):
    temporada = get_object_or_404(Temporada, pk=temporada_id)
    accion = request.POST.get('accion', '').strip()

    if accion == 'cerrar':
        cerrar_temporada(temporada, usuario=request.user)
        messages.success(request, f'Temporada "{temporada.nombre}" cerrada y congelada para consulta histórica.')
    elif accion == 'activar':
        temporada.estado = 'EN_CURSO'
        temporada.es_vigente_defecto = True
        temporada.save()
        request.session['temporada_activa_id'] = temporada.id
        messages.success(request, f'Temporada "{temporada.nombre}" marcada como En Curso y Vigente por Defecto.')
    elif accion == 'reabrir':
        temporada.estado = 'EN_CURSO'
        temporada.save(update_fields=['estado', 'fecha_actualizacion'])
        messages.info(request, f'Temporada "{temporada.nombre}" reabierta a estado En Curso.')
    else:
        messages.error(request, 'Acción de estado no reconocida.')

    return redirect('operaciones:operaciones_temporadas:index')
