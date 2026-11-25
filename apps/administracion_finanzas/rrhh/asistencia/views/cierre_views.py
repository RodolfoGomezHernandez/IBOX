import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from core.permissions import tiene_permiso

from ..models import CierreMensualAsistencia
from ..services import generar_cierre_mensual


@login_required
def asistencia_cierre_mensual(request):
    """Cálculo y cierre mensual de asistencia para alimentar remuneraciones."""
    if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.ver_reportes') or tiene_permiso(request.user, 'asistencia.ver')):
        messages.error(request, 'No tienes permiso para acceder al cierre mensual de asistencia.')
        return redirect('dashboard')

    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio') or request.POST.get('anio') or hoy.year)
        mes = int(request.GET.get('mes') or request.POST.get('mes') or hoy.month)
    except ValueError:
        anio, mes = hoy.year, hoy.month

    if request.method == 'POST':
        if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.permisos_gestionar')):
            messages.error(request, 'No tienes permiso para generar o cerrar el período.')
            return redirect('asistencia_cierre_mensual')

        cerrar_definitivo = request.POST.get('accion') == 'cerrar_definitivo'
        resultados = generar_cierre_mensual(anio, mes, usuario=request.user, cerrar_definitivo=cerrar_definitivo)
        if cerrar_definitivo:
            messages.success(request, f'Período {mes:02d}/{anio} cerrado definitivamente ({len(resultados)} colaboradores).')
        else:
            messages.success(request, f'Pre-cálculo generado para {mes:02d}/{anio} ({len(resultados)} colaboradores).')
        return redirect(f"{request.path}?anio={anio}&mes={mes}")

    cierres = (
        CierreMensualAsistencia.objects.select_related('colaborador', 'colaborador__faena')
        .filter(anio=anio, mes=mes)
        .order_by('colaborador__nombre_completo')
    )
    mes_cerrado = cierres.exists() and not cierres.filter(cerrado=False).exists()

    return render(
        request,
        'asistencia/cierre_mensual.html',
        {
            'anio': anio,
            'mes': mes,
            'cierres': cierres,
            'mes_cerrado': mes_cerrado,
            'meses_choices': [
                (1, 'Enero'), (2, 'Febrero'), (3, 'Marzo'), (4, 'Abril'),
                (5, 'Mayo'), (6, 'Junio'), (7, 'Julio'), (8, 'Agosto'),
                (9, 'Septiembre'), (10, 'Octubre'), (11, 'Noviembre'), (12, 'Diciembre'),
            ],
        },
    )


@login_required
def asistencia_cierre_exportar_csv(request):
    """Exporta el consolidado mensual de asistencia en formato CSV."""
    if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.exportar') or tiene_permiso(request.user, 'asistencia.ver')):
        messages.error(request, 'No tienes permiso para exportar el cierre mensual.')
        return redirect('asistencia_cierre_mensual')

    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio') or hoy.year)
        mes = int(request.GET.get('mes') or hoy.month)
    except ValueError:
        anio, mes = hoy.year, hoy.month

    cierres = CierreMensualAsistencia.objects.select_related('colaborador').filter(
        anio=anio, mes=mes
    ).order_by('colaborador__nombre_completo')

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="cierre_asistencia_{anio}_{mes:02d}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'RUT', 'Colaborador', 'Centro Costo', 'Días Trabajados',
        'Días Licencia', 'Días Vacaciones', 'Días Sin Goce',
        'Minutos Atraso', 'Horas Extra Aprobadas', 'Estado Cierre',
    ])
    for c in cierres:
        writer.writerow([
            c.colaborador.rut,
            c.colaborador.nombre_completo,
            c.colaborador.centro_costo or '',
            c.dias_trabajados,
            c.dias_licencia,
            c.dias_vacaciones,
            c.dias_ausencia_sin_goce,
            c.minutos_atraso_total,
            c.horas_extra_aprobadas,
            'CERRADO' if c.cerrado else 'BORRADOR',
        ])
    return response
