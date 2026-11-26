from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.administracion_finanzas.rrhh.asistencia.models import MarcajeAsistencia
from apps.operaciones.faenas.forms import AsignacionCuadrillaForm, CuadrillaForm, FaenaOperativaForm
from apps.operaciones.faenas.models import AsignacionCuadrilla, Cuadrilla, Faena
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from core.decorators import permiso_requerido


@login_required
@permiso_requerido('faenas.ver')
def faenas_index_view(request):
    """Vista principal de Faenas de Packing, Cuadrillas y Asignación de Dotación."""
    tab = request.GET.get('tab', 'faenas')
    faenas = Faena.objects.select_related('temporada', 'centro_costo', 'responsable').order_by('orden', 'nombre')
    cuadrillas = Cuadrilla.objects.select_related('faena', 'turno', 'supervisor').order_by('faena__orden', 'nombre')
    asignaciones = AsignacionCuadrilla.objects.select_related('cuadrilla', 'cuadrilla__faena', 'colaborador').filter(activo=True)

    context = {
        'tab_activo': tab,
        'faenas': faenas,
        'cuadrillas': cuadrillas,
        'asignaciones': asignaciones,
        'form_faena': FaenaOperativaForm(),
        'form_cuadrilla': CuadrillaForm(),
        'form_asignacion': AsignacionCuadrillaForm(),
    }
    return render(request, 'faenas/index.html', context)


@login_required
@permiso_requerido('faenas.ver')
def faena_detalle_view(request, faena_id):
    """Vista operativa consolidada de una Faena: cuadrillas, asistencia hoy, bodegas y OTs."""
    faena = get_object_or_404(Faena.objects.select_related('temporada', 'centro_costo', 'responsable'), pk=faena_id)
    cuadrillas = faena.cuadrillas.select_related('turno', 'supervisor').all()
    asignaciones = AsignacionCuadrilla.objects.filter(cuadrilla__faena=faena, activo=True).select_related('colaborador', 'cuadrilla')
    marcajes_hoy = MarcajeAsistencia.objects.filter(faena=faena, fecha=date.today()).select_related('colaborador')[:30]

    context = {
        'faena': faena,
        'cuadrillas': cuadrillas,
        'asignaciones': asignaciones,
        'marcajes_hoy': marcajes_hoy,
        'bodegas': faena.bodegas.filter(activo=True),
        'lineas': faena.lineas_packing.filter(activo=True),
        'ots': faena.ordenes_packing.order_by('-fecha_programada', '-id')[:15],
        'form_faena': FaenaOperativaForm(instance=faena),
    }
    return render(request, 'faenas/detalle.html', context)


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def crear_faena_view(request):
    """Crea una nueva Faena operativa exclusiva de Operaciones."""
    form = FaenaOperativaForm(request.POST)
    if form.is_valid():
        faena = form.save()
        registrar_auditoria_operaciones(request.user, 'CREATE', 'Faena', faena.pk, faena.nombre)
        messages.success(request, f"Faena '{faena.nombre}' registrada en Operaciones.")
    else:
        messages.error(request, f"No se pudo registrar la faena: {form.errors.as_text()}")
    return redirect('/operaciones/faenas/?tab=faenas')


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def editar_faena_view(request, faena_id):
    """Actualiza datos operativos de una Faena."""
    faena = get_object_or_404(Faena, pk=faena_id)
    form = FaenaOperativaForm(request.POST, instance=faena)
    if form.is_valid():
        faena = form.save()
        registrar_auditoria_operaciones(request.user, 'UPDATE', 'Faena', faena.pk, faena.nombre)
        messages.success(request, f"Faena '{faena.nombre}' actualizada correctamente.")
    else:
        messages.error(request, f"Error actualizando faena: {form.errors.as_text()}")
    return redirect('operaciones:operaciones_faenas:detalle_faena', faena_id=faena.pk)


@login_required
@permiso_requerido('faenas.gestionar')
@require_POST
def toggle_faena_operaciones_view(request, faena_id):
    """Activa o desactiva una Faena operativa."""
    faena = get_object_or_404(Faena, pk=faena_id)
    faena.activo = not faena.activo
    faena.save(update_fields=['activo', 'updated_at'])
    registrar_auditoria_operaciones(request.user, 'UPDATE', 'Faena', faena.pk, f"{faena.nombre} activo={faena.activo}")
    messages.success(request, f"Faena '{faena.nombre}' {'activada' if faena.activo else 'desactivada'}.")
    return redirect('/operaciones/faenas/?tab=faenas')
