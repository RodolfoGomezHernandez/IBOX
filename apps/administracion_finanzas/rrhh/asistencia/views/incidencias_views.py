from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from core.permissions import tiene_permiso

from ..forms import IncidenciaAsistenciaForm
from ..models import IncidenciaAsistencia


@login_required
def asistencia_incidencias(request):
    """Gestión de licencias médicas, vacaciones, permisos, ausencias y horas extra."""
    if not (
        request.user.is_superuser
        or tiene_permiso(request.user, 'asistencia.permisos_ver')
        or tiene_permiso(request.user, 'asistencia.ver')
    ):
        messages.error(request, 'No tienes permiso para ver incidencias de asistencia.')
        return redirect('dashboard')

    form = IncidenciaAsistenciaForm()

    if request.method == 'POST':
        if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.permisos_gestionar')):
            messages.error(request, 'No tienes permiso para gestionar incidencias.')
            return redirect('asistencia_incidencias')

        accion = request.POST.get('accion', 'crear')
        if accion == 'crear':
            form = IncidenciaAsistenciaForm(request.POST)
            if form.is_valid():
                inc = form.save(commit=False)
                inc.created_by = request.user
                if inc.estado == IncidenciaAsistencia.EstadoIncidencia.APROBADA:
                    inc.aprobado_por = request.user
                inc.save()
                messages.success(request, f'Incidencia registrada para {inc.colaborador.nombre_completo}.')
                return redirect('asistencia_incidencias')
        elif accion in ('aprobar', 'rechazar'):
            inc_id = request.POST.get('incidencia_id')
            inc = get_object_or_404(IncidenciaAsistencia, pk=inc_id)
            inc.estado = (
                IncidenciaAsistencia.EstadoIncidencia.APROBADA
                if accion == 'aprobar'
                else IncidenciaAsistencia.EstadoIncidencia.RECHAZADA
            )
            inc.aprobado_por = request.user
            inc.save(update_fields=['estado', 'aprobado_por', 'updated_at'])
            messages.success(request, f'Incidencia actualizada a {inc.get_estado_display()}.')
            return redirect('asistencia_incidencias')

    incidencias = IncidenciaAsistencia.objects.select_related('colaborador', 'aprobado_por').order_by(
        '-fecha_inicio', '-id'
    )[:100]

    return render(
        request,
        'asistencia/incidencias.html',
        {
            'form': form,
            'incidencias': incidencias,
        },
    )
