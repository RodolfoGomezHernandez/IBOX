from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.operaciones.faenas.forms import AsignacionCuadrillaForm, CuadrillaForm
from apps.operaciones.faenas.models import AsignacionCuadrilla
from apps.operaciones.faenas.services.faenas_service import (
    asignar_colaborador_a_cuadrilla,
    desasignar_colaborador_cuadrilla,
)
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def crear_cuadrilla_view(request):
    """Crea una cuadrilla o equipo de línea dentro de una Faena."""
    form = CuadrillaForm(request.POST)
    if form.is_valid():
        cuadrilla = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'Cuadrilla', cuadrilla.pk, str(cuadrilla))
        messages.success(request, f"Cuadrilla '{cuadrilla.nombre}' creada correctamente.")
    else:
        messages.error(request, f"Error al crear cuadrilla: {form.errors.as_text()}")
    return redirect('/operaciones/faenas/?tab=cuadrillas')


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def asignar_cuadrilla_view(request):
    """Asigna un colaborador de RRHH a una cuadrilla de Operaciones."""
    form = AsignacionCuadrillaForm(request.POST)
    if form.is_valid():
        cd = form.cleaned_data
        try:
            asig = asignar_colaborador_a_cuadrilla(
                cuadrilla=cd['cuadrilla'],
                colaborador=cd['colaborador'],
                rol_en_cuadrilla=cd['rol_en_cuadrilla'],
                fecha_inicio=cd['fecha_inicio'],
                usuario=request.user,
                observacion=cd.get('observacion', ''),
            )
            messages.success(request, f"{asig.colaborador.nombre_completo} asignado a {asig.cuadrilla.nombre}.")
        except ValidationError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, f"Error en asignación: {form.errors.as_text()}")
    return redirect('/operaciones/faenas/?tab=asignaciones')


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def desasignar_cuadrilla_view(request, asignacion_id):
    """Desactiva la asignación vigente de un colaborador en su cuadrilla."""
    asignacion = get_object_or_404(AsignacionCuadrilla, pk=asignacion_id, activo=True)
    desasignar_colaborador_cuadrilla(asignacion, fecha_fin=date.today(), usuario=request.user)
    messages.success(request, f"{asignacion.colaborador.nombre_completo} desasignado de {asignacion.cuadrilla.nombre}.")
    return redirect('/operaciones/faenas/?tab=asignaciones')
