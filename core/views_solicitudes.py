"""
Vistas y controladores para el módulo de Solicitudes de Tareas Inter-Áreas (BOPS ERP).
"""

import os
from datetime import datetime
from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import SolicitudAdjunto, SolicitudTarea
from core.permissions import tiene_permiso
from core.services.solicitudes import (
    agregar_comentario_solicitud,
    asignar_responsable_solicitud,
    cambiar_estado_solicitud,
    crear_solicitud,
    queryset_solicitudes_visibles,
    usuario_puede_cancelar_solicitud,
    usuario_puede_gestionar_solicitud,
    usuario_puede_ver_solicitud,
)


def _obtener_catalogos_destino():
    GerenciaArea = apps.get_model('dotacion', 'GerenciaArea')
    Seccion = apps.get_model('dotacion', 'Seccion')
    usuarios = User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username')
    gerencias = GerenciaArea.objects.all().order_by('nombre')
    secciones = Seccion.objects.select_related('gerencia').all().order_by('nombre')
    return usuarios, gerencias, secciones


@login_required
def solicitudes_index_view(request):
    usuario = request.user
    bandeja = request.GET.get('bandeja', 'recibidas')
    estado = request.GET.get('estado', '')
    prioridad = request.GET.get('prioridad', '')
    query = request.GET.get('q', '').strip()

    qs_base = queryset_solicitudes_visibles(usuario)

    # Conteos para pestañas y KPIs
    qs_recibidas = qs_base.filter(
        Q(destinatario_usuario=usuario) | Q(responsable_actual=usuario)
    ).exclude(solicitante=usuario)
    qs_enviadas = qs_base.filter(solicitante=usuario)

    perfil = getattr(usuario, 'security_profile', None)
    filtro_area = Q(pk__in=[])
    if perfil:
        if perfil.gerencia_asignada_id:
            filtro_area |= Q(destinatario_gerencia_id=perfil.gerencia_asignada_id)
        if perfil.seccion_asignada_id:
            filtro_area |= Q(destinatario_seccion_id=perfil.seccion_asignada_id)
    qs_area = qs_base.filter(filtro_area)

    if bandeja == 'enviadas':
        qs = qs_enviadas
    elif bandeja == 'area':
        qs = qs_area
    elif bandeja == 'todas':
        qs = qs_base
    else:
        bandeja = 'recibidas'
        qs = qs_recibidas | qs_area

    qs = qs.distinct()

    if estado and estado in dict(SolicitudTarea.Estado.choices):
        qs = qs.filter(estado=estado)
    if prioridad and prioridad in dict(SolicitudTarea.Prioridad.choices):
        qs = qs.filter(prioridad=prioridad)
    if query:
        qs = qs.filter(
            Q(codigo__icontains=query)
            | Q(titulo__icontains=query)
            | Q(descripcion__icontains=query)
        )

    qs = qs.order_by('-fecha_creacion')
    paginator = Paginator(qs, 20)
    pagina = paginator.get_page(request.GET.get('pagina', 1))

    hoy = timezone.localdate()
    activos = [SolicitudTarea.Estado.PENDIENTE, SolicitudTarea.Estado.EN_PROCESO]
    kpis = {
        'pendientes': qs_base.filter(estado=SolicitudTarea.Estado.PENDIENTE).count(),
        'en_proceso': qs_base.filter(estado=SolicitudTarea.Estado.EN_PROCESO).count(),
        'vencidas': qs_base.filter(estado__in=activos, fecha_limite__lt=hoy).count(),
        'completadas': qs_base.filter(estado=SolicitudTarea.Estado.COMPLETADA).count(),
    }

    usuarios, gerencias, secciones = _obtener_catalogos_destino()

    context = {
        'pagina_solicitudes': pagina,
        'bandeja': bandeja,
        'estado_filtro': estado,
        'prioridad_filtro': prioridad,
        'query': query,
        'estados_choices': SolicitudTarea.Estado.choices,
        'prioridades_choices': SolicitudTarea.Prioridad.choices,
        'kpis': kpis,
        'usuarios_catalogo': usuarios,
        'gerencias_catalogo': gerencias,
        'secciones_catalogo': secciones,
        'puede_ver_todas': usuario.is_superuser or tiene_permiso(usuario, 'solicitudes.administrar_todas'),
    }
    return render(request, 'core/solicitudes/index.html', context)


@login_required
@require_POST
def solicitud_crear_view(request):
    titulo = request.POST.get('titulo', '')
    descripcion = request.POST.get('descripcion', '')
    prioridad = request.POST.get('prioridad', SolicitudTarea.Prioridad.MEDIA)
    fecha_limite_str = (request.POST.get('fecha_limite') or '').strip()
    tipo_destino = request.POST.get('tipo_destino', 'usuario')

    fecha_limite = None
    if fecha_limite_str:
        try:
            fecha_limite = datetime.strptime(fecha_limite_str, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, 'Formato de fecha límite inválido.')
            return redirect('solicitudes_index')

    destinatario_usuario = None
    destinatario_gerencia = None
    destinatario_seccion = None

    if tipo_destino == 'usuario':
        uid = request.POST.get('destinatario_usuario_id')
        if uid and str(uid).isdigit():
            destinatario_usuario = User.objects.filter(pk=int(uid), is_active=True).first()
    else:
        GerenciaArea = apps.get_model('dotacion', 'GerenciaArea')
        Seccion = apps.get_model('dotacion', 'Seccion')
        gid = request.POST.get('destinatario_gerencia_id')
        sid = request.POST.get('destinatario_seccion_id')
        if gid and str(gid).isdigit():
            destinatario_gerencia = GerenciaArea.objects.filter(pk=int(gid)).first()
        if sid and str(sid).isdigit():
            destinatario_seccion = Seccion.objects.filter(pk=int(sid)).first()
            if destinatario_seccion and not destinatario_gerencia:
                destinatario_gerencia = destinatario_seccion.gerencia

    archivos = request.FILES.getlist('adjuntos')

    try:
        solicitud = crear_solicitud(
            solicitante=request.user,
            titulo=titulo,
            descripcion=descripcion,
            prioridad=prioridad,
            fecha_limite=fecha_limite,
            destinatario_usuario=destinatario_usuario,
            destinatario_gerencia=destinatario_gerencia,
            destinatario_seccion=destinatario_seccion,
            archivos=archivos,
        )
        messages.success(request, f'Solicitud {solicitud.codigo} creada y notificada correctamente.')
        return redirect('solicitud_detalle', solicitud_id=solicitud.pk)
    except ValidationError as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        messages.error(request, msg)
        return redirect('solicitudes_index')


@login_required
def solicitud_detalle_view(request, solicitud_id):
    solicitud = get_object_or_404(
        SolicitudTarea.objects.select_related(
            'solicitante',
            'destinatario_usuario',
            'destinatario_gerencia',
            'destinatario_seccion',
            'responsable_actual',
        ),
        pk=solicitud_id,
    )
    if not usuario_puede_ver_solicitud(request.user, solicitud):
        raise PermissionDenied('No tienes permiso para ver esta solicitud.')

    comentarios = solicitud.comentarios.select_related('autor').prefetch_related('adjuntos').all()
    adjuntos = solicitud.adjuntos.select_related('subido_por').all()
    puede_gestionar = usuario_puede_gestionar_solicitud(request.user, solicitud)
    puede_cancelar = usuario_puede_cancelar_solicitud(request.user, solicitud)
    usuarios_activos = User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username')

    context = {
        'solicitud': solicitud,
        'comentarios': comentarios,
        'adjuntos': adjuntos,
        'puede_gestionar': puede_gestionar,
        'puede_cancelar': puede_cancelar,
        'usuarios_activos': usuarios_activos,
        'estados_choices': SolicitudTarea.Estado.choices,
    }
    return render(request, 'core/solicitudes/detalle.html', context)


@login_required
@require_POST
def solicitud_cambiar_estado_view(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudTarea, pk=solicitud_id)
    nuevo_estado = request.POST.get('estado', '')
    motivo = request.POST.get('motivo', '')

    try:
        cambiar_estado_solicitud(
            solicitud=solicitud,
            actor=request.user,
            nuevo_estado=nuevo_estado,
            motivo=motivo,
        )
        messages.success(request, f'Estado actualizado a {solicitud.get_estado_display()}.')
    except (ValidationError, PermissionDenied) as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        messages.error(request, msg)

    return redirect('solicitud_detalle', solicitud_id=solicitud.pk)


@login_required
@require_POST
def solicitud_asignar_view(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudTarea, pk=solicitud_id)
    responsable_id = request.POST.get('responsable_id')
    if responsable_id == 'yo':
        nuevo_responsable = request.user
    elif responsable_id and str(responsable_id).isdigit():
        nuevo_responsable = get_object_or_404(User, pk=int(responsable_id), is_active=True)
    else:
        messages.error(request, 'Debes seleccionar un responsable válido.')
        return redirect('solicitud_detalle', solicitud_id=solicitud.pk)

    try:
        asignar_responsable_solicitud(
            solicitud=solicitud,
            actor=request.user,
            nuevo_responsable=nuevo_responsable,
        )
        messages.success(request, 'Responsable actualizado correctamente.')
    except (ValidationError, PermissionDenied) as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        messages.error(request, msg)

    return redirect('solicitud_detalle', solicitud_id=solicitud.pk)


@login_required
@require_POST
def solicitud_comentar_view(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudTarea, pk=solicitud_id)
    contenido = request.POST.get('contenido', '')
    archivos = request.FILES.getlist('adjuntos')

    try:
        agregar_comentario_solicitud(
            solicitud=solicitud,
            autor=request.user,
            contenido=contenido,
            archivos=archivos,
        )
        messages.success(request, 'Comentario publicado.')
    except (ValidationError, PermissionDenied) as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        messages.error(request, msg)

    return redirect('solicitud_detalle', solicitud_id=solicitud.pk)


@login_required
def solicitud_descargar_adjunto_view(request, adjunto_id):
    adjunto = get_object_or_404(SolicitudAdjunto.objects.select_related('solicitud'), pk=adjunto_id)
    if not usuario_puede_ver_solicitud(request.user, adjunto.solicitud):
        raise PermissionDenied('No tienes permiso para descargar este adjunto.')

    if not adjunto.archivo or not os.path.exists(adjunto.archivo.path):
        raise Http404('Archivo no encontrado.')

    return FileResponse(
        open(adjunto.archivo.path, 'rb'),
        as_attachment=True,
        filename=adjunto.nombre_original,
        content_type=adjunto.mime_type or 'application/octet-stream',
    )
