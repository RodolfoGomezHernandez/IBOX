"""
Vistas y APIs JSON para el Chat Corporativo en Tiempo Real (BOPS ERP).
"""

import json
import os
from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from core.consumers import obtener_usuarios_conectados_ids
from core.models import ChatAdjunto
from core.permissions import tiene_permiso
from core.services.chat import (
    crear_sala_grupal,
    enviar_mensaje_chat,
    listar_salas_usuario,
    marcar_sala_leida,
    obtener_lecturas_sala,
    obtener_mensajes_sala,
    obtener_o_crear_sala_directa,
    obtener_total_mensajes_no_leidos,
    serializar_mensaje_chat,
    serializar_sala_para_usuario,
    usuario_es_participante,
)


@login_required
def chat_corporativo_view(request):
    """Vista dedicada completa del Chat Corporativo BOPS."""
    puede_crear_grupos = request.user.is_superuser or tiene_permiso(request.user, 'chat.crear_grupos')
    GerenciaArea = apps.get_model('dotacion', 'GerenciaArea')
    gerencias = GerenciaArea.objects.all().order_by('nombre')
    sala_inicial_id = request.GET.get('sala', '')

    return render(request, 'core/chat/index.html', {
        'puede_crear_grupos': puede_crear_grupos,
        'gerencias_catalogo': gerencias,
        'sala_inicial_id': sala_inicial_id if str(sala_inicial_id).isdigit() else '',
    })


@login_required
@require_GET
def chat_salas_api(request):
    salas = listar_salas_usuario(request.user)
    total_no_leidos = sum(s['no_leidos'] for s in salas)
    return JsonResponse({
        'ok': True,
        'salas': salas,
        'total_no_leidos': total_no_leidos,
        'online_users': obtener_usuarios_conectados_ids(),
        'puede_crear_grupos': request.user.is_superuser or tiene_permiso(request.user, 'chat.crear_grupos'),
    })


@login_required
@require_GET
def chat_usuarios_api(request):
    q = (request.GET.get('q') or '').strip()
    qs = User.objects.filter(is_active=True).exclude(pk=request.user.pk).select_related(
        'security_profile__gerencia_asignada'
    )
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
        )
    qs = qs.order_by('first_name', 'last_name', 'username')[:60]

    online_set = set(obtener_usuarios_conectados_ids())
    from core.templatetags.auth_extras import user_display_name, user_initials, user_photo_url

    resultados = []
    for u in qs:
        gerencia_nombre = ''
        perfil = getattr(u, 'security_profile', None)
        if perfil and perfil.gerencia_asignada:
            gerencia_nombre = perfil.gerencia_asignada.nombre
        try:
            foto = user_photo_url(u)
        except Exception:
            foto = None
        resultados.append({
            'id': u.pk,
            'username': u.username,
            'nombre': user_display_name(u),
            'iniciales': user_initials(u),
            'foto': foto,
            'gerencia': gerencia_nombre,
            'online': u.pk in online_set,
        })

    return JsonResponse({'ok': True, 'usuarios': resultados})


@login_required
@require_POST
def chat_iniciar_directo_api(request):
    try:
        data = json.loads(request.body.decode('utf-8')) if request.content_type == 'application/json' else request.POST
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'Payload inválido.'}, status=400)

    uid = data.get('usuario_id')
    if not uid or not str(uid).isdigit():
        return JsonResponse({'ok': False, 'error': 'Debes seleccionar un usuario.'}, status=400)

    destino = get_object_or_404(User, pk=int(uid), is_active=True)
    try:
        sala = obtener_o_crear_sala_directa(request.user, destino)
        return JsonResponse({
            'ok': True,
            'sala': serializar_sala_para_usuario(sala, request.user),
        })
    except ValidationError as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        return JsonResponse({'ok': False, 'error': msg}, status=400)


@login_required
@require_POST
def chat_crear_grupo_api(request):
    try:
        data = json.loads(request.body.decode('utf-8')) if request.content_type == 'application/json' else request.POST
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'Payload inválido.'}, status=400)

    nombre = data.get('nombre', '')
    descripcion = data.get('descripcion', '')
    participantes_ids = data.get('participantes_ids', [])
    if isinstance(participantes_ids, str):
        participantes_ids = [x for x in participantes_ids.split(',') if x.strip()]

    gerencia = None
    gid = data.get('gerencia_id')
    if gid and str(gid).isdigit():
        GerenciaArea = apps.get_model('dotacion', 'GerenciaArea')
        gerencia = GerenciaArea.objects.filter(pk=int(gid)).first()

    try:
        sala = crear_sala_grupal(
            creador=request.user,
            nombre=nombre,
            participantes_ids=participantes_ids,
            descripcion=descripcion,
            gerencia=gerencia,
        )
        return JsonResponse({
            'ok': True,
            'sala': serializar_sala_para_usuario(sala, request.user),
        })
    except PermissionDenied as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=403)
    except ValidationError as exc:
        msg = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
        return JsonResponse({'ok': False, 'error': msg}, status=400)


@login_required
def chat_mensajes_api(request, sala_id):
    if request.method == 'GET':
        try:
            limite = int(request.GET.get('limite', 50))
        except (ValueError, TypeError):
            limite = 50
        antes_de = request.GET.get('antes_de')
        antes_de_id = int(antes_de) if antes_de and str(antes_de).isdigit() else None

        try:
            mensajes = obtener_mensajes_sala(
                request.user,
                sala_id,
                limite=limite,
                antes_de_id=antes_de_id,
            )
            if request.GET.get('marcar_leido') == '1':
                marcar_sala_leida(request.user, sala_id)
            lecturas = [
                {
                    'usuario_id': p['usuario_id'],
                    'nombre': p['nombre'],
                    'ultimo_leido_en': p['ultimo_leido_en'].isoformat() if p['ultimo_leido_en'] else None,
                }
                for p in obtener_lecturas_sala(sala_id)
            ]
            return JsonResponse({
                'ok': True,
                'mensajes': mensajes,
                'lecturas': lecturas,
                'total_no_leidos': obtener_total_mensajes_no_leidos(request.user),
            })
        except PermissionDenied as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=403)

    if request.method == 'POST':
        if request.content_type and 'application/json' in request.content_type:
            try:
                data = json.loads(request.body.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({'ok': False, 'error': 'Payload inválido.'}, status=400)
            contenido = data.get('contenido', '')
            archivos = []
        else:
            contenido = request.POST.get('contenido', '')
            archivos = request.FILES.getlist('adjuntos')

        try:
            msg = enviar_mensaje_chat(
                usuario=request.user,
                sala_id=sala_id,
                contenido=contenido,
                archivos=archivos,
            )
            return JsonResponse({
                'ok': True,
                'mensaje': serializar_mensaje_chat(msg, usuario_actual_id=request.user.pk),
            })
        except PermissionDenied as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=403)
        except ValidationError as exc:
            msg_err = exc.messages[0] if hasattr(exc, 'messages') and exc.messages else str(exc)
            return JsonResponse({'ok': False, 'error': msg_err}, status=400)

    return JsonResponse({'ok': False, 'error': 'Método no permitido.'}, status=405)


@login_required
@require_POST
def chat_marcar_leida_api(request, sala_id):
    try:
        total = marcar_sala_leida(request.user, sala_id)
        return JsonResponse({'ok': True, 'total_no_leidos': total})
    except PermissionDenied as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=403)


@login_required
@xframe_options_sameorigin
def chat_descargar_adjunto_view(request, adjunto_id):
    adjunto = get_object_or_404(ChatAdjunto.objects.select_related('mensaje'), pk=adjunto_id)
    if not usuario_es_participante(request.user, adjunto.mensaje.sala_id):
        raise PermissionDenied('No tienes acceso a este archivo adjunto.')

    if not adjunto.archivo or not os.path.exists(adjunto.archivo.path):
        raise Http404('Archivo no encontrado.')

    mime = (adjunto.mime_type or '').lower()
    es_imagen = mime.startswith('image/')
    es_pdf = mime == 'application/pdf' or (adjunto.nombre_original or '').lower().endswith('.pdf')

    forzar_descarga = request.GET.get('download') == '1'
    forzar_inline = request.GET.get('inline') == '1' and (es_imagen or es_pdf)

    if forzar_descarga:
        as_attachment = True
    elif forzar_inline or es_imagen:
        as_attachment = False
    else:
        as_attachment = True

    return FileResponse(
        open(adjunto.archivo.path, 'rb'),
        as_attachment=as_attachment,
        filename=adjunto.nombre_original,
        content_type=adjunto.mime_type or 'application/octet-stream',
    )
