from datetime import date, datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from core.permissions import tiene_permiso

from ..forms import MarcajeManualForm, PerfilBiometricoForm
from ..models import MarcajeAsistencia, PerfilBiometricoColaborador, ReglaAsistencia
from ..services import (
    calcular_minutos_atraso,
    generar_hash_biometrico_local,
    importar_marcajes_csv,
    registrar_marcaje_biometrico_local,
    resolver_regla_turno_colaborador,
)


@login_required
def asistencia_index(request):
    """Panel diario de marcaciones de asistencia, registro manual e importación CSV."""
    if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.ver')):
        messages.error(request, 'No tienes permiso para acceder al módulo de asistencia.')
        return redirect('dashboard')

    fecha_str = request.GET.get('fecha')
    try:
        fecha_filtro = date.fromisoformat(fecha_str) if fecha_str else timezone.localdate()
    except ValueError:
        fecha_filtro = timezone.localdate()

    form_manual = MarcajeManualForm(initial={'fecha': fecha_filtro, 'hora': timezone.localtime().strftime('%H:%M')})

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'marcaje_manual':
            if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.cargar')):
                messages.error(request, 'No tienes permiso para registrar marcajes.')
                return redirect('asistencia_index')
            form_manual = MarcajeManualForm(request.POST)
            if form_manual.is_valid():
                marcaje = form_manual.save(commit=False)
                marcaje.origen = MarcajeAsistencia.OrigenMarcaje.MANUAL
                marcaje.faena = marcaje.colaborador.faena
                regla = resolver_regla_turno_colaborador(marcaje.colaborador)
                marcaje.regla_turno = regla
                if marcaje.tipo == MarcajeAsistencia.TipoMarcaje.ENTRADA:
                    marcaje.minutos_atraso = calcular_minutos_atraso(marcaje.hora, regla)
                marcaje.registrado_por = request.user
                marcaje.save()
                messages.success(request, f'Marcaje registrado para {marcaje.colaborador.nombre_completo}.')
                return redirect(f"{request.path}?fecha={marcaje.fecha.isoformat()}")
        elif accion == 'importar_csv':
            if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.cargar')):
                messages.error(request, 'No tienes permiso para importar marcajes.')
                return redirect('asistencia_index')
            archivo = request.FILES.get('archivo_csv')
            if not archivo:
                messages.error(request, 'Debes seleccionar un archivo CSV.')
            else:
                creados, errores = importar_marcajes_csv(archivo, registrado_por=request.user)
                messages.success(request, f'Se importaron {creados} marcajes correctamente.')
                if errores:
                    messages.warning(request, f'Omitidos ({len(errores)}): {" | ".join(errores[:3])}')
            return redirect(f"{request.path}?fecha={fecha_filtro.isoformat()}")

    marcajes = (
        MarcajeAsistencia.objects.select_related('colaborador', 'faena', 'regla_turno')
        .filter(fecha=fecha_filtro)
        .order_by('-hora', '-id')
    )
    total_atrasos = sum(1 for m in marcajes if m.minutos_atraso > 0)
    total_biometricos = sum(1 for m in marcajes if m.origen == MarcajeAsistencia.OrigenMarcaje.BIOMETRICO_LOCAL)

    return render(
        request,
        'asistencia/index.html',
        {
            'fecha_filtro': fecha_filtro,
            'marcajes': marcajes,
            'form_manual': form_manual,
            'total_marcajes': marcajes.count(),
            'total_atrasos': total_atrasos,
            'total_biometricos': total_biometricos,
            'reglas_count': ReglaAsistencia.objects.filter(activo=True).count(),
        },
    )


@login_required
def asistencia_biometria_local(request):
    """Enrolamiento biométrico y terminal local de pruebas de marcaje."""
    if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.ver')):
        messages.error(request, 'No tienes permiso para acceder a biometría de asistencia.')
        return redirect('dashboard')

    form_enrolamiento = PerfilBiometricoForm()

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if not (request.user.is_superuser or tiene_permiso(request.user, 'asistencia.cargar')):
            messages.error(request, 'No tienes permiso para operar el terminal biométrico.')
            return redirect('asistencia_biometria_local')

        if accion == 'enrolar':
            form_enrolamiento = PerfilBiometricoForm(request.POST)
            if form_enrolamiento.is_valid():
                perfil = form_enrolamiento.save(commit=False)
                modo = 'FACIAL' if perfil.enrolado_facial else 'HUELLA'
                perfil.template_hash = generar_hash_biometrico_local(
                    perfil.colaborador, perfil.codigo_reloj, modo=modo
                )
                perfil.ultimo_enrolamiento = timezone.now()
                perfil.save()
                messages.success(
                    request,
                    f'Perfil biométrico enrolado para {perfil.colaborador.nombre_completo} ({perfil.codigo_reloj}).',
                )
                return redirect('asistencia_biometria_local')
        elif accion == 'simular_marcaje':
            codigo_reloj = request.POST.get('codigo_reloj', '').strip()
            tipo = request.POST.get('tipo', MarcajeAsistencia.TipoMarcaje.ENTRADA)
            hora_str = request.POST.get('hora', '').strip()
            hora_val = None
            if hora_str:
                try:
                    hora_val = datetime.strptime(hora_str[:5], '%H:%M').time()
                except ValueError:
                    hora_val = None
            try:
                marcaje = registrar_marcaje_biometrico_local(
                    codigo_reloj=codigo_reloj,
                    tipo=tipo,
                    hora=hora_val,
                    registrado_por=request.user,
                )
                messages.success(
                    request,
                    f'Marcaje biométrico OK: {marcaje.colaborador.nombre_completo} ({marcaje.get_tipo_display()} {marcaje.hora.strftime("%H:%M")}).',
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            return redirect('asistencia_biometria_local')

    perfiles = PerfilBiometricoColaborador.objects.select_related('colaborador', 'colaborador__faena').order_by(
        'colaborador__nombre_completo'
    )
    ultimos_biometricos = (
        MarcajeAsistencia.objects.select_related('colaborador', 'faena')
        .filter(origen=MarcajeAsistencia.OrigenMarcaje.BIOMETRICO_LOCAL)
        .order_by('-fecha', '-hora', '-id')[:15]
    )

    return render(
        request,
        'asistencia/biometria_local.html',
        {
            'form_enrolamiento': form_enrolamiento,
            'perfiles': perfiles,
            'ultimos_biometricos': ultimos_biometricos,
            'tipos_marcaje': MarcajeAsistencia.TipoMarcaje.choices,
            'hora_actual': timezone.localtime().strftime('%H:%M'),
        },
    )
