"""
Servicio de dominio para Solicitudes de Tareas Inter-Áreas en BOPS ERP.

Gestiona creación, asignación, transiciones de estado, comentarios, adjuntos seguros,
permisos anti-IDOR y notificaciones en tiempo real.
"""

from typing import Iterable, List, Optional
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.urls import reverse
from django.utils import timezone

from core.models import (
    Notificacion,
    SolicitudAdjunto,
    SolicitudComentario,
    SolicitudTarea,
    UserSecurityProfile,
)
from core.permissions import tiene_permiso
from core.services.adjuntos import validar_adjunto_seguro
from core.services.notificaciones import crear_notificacion


TRANSICIONES_VALIDAS = {
    SolicitudTarea.Estado.PENDIENTE: {
        SolicitudTarea.Estado.EN_PROCESO,
        SolicitudTarea.Estado.COMPLETADA,
        SolicitudTarea.Estado.RECHAZADA,
        SolicitudTarea.Estado.CANCELADA,
    },
    SolicitudTarea.Estado.EN_PROCESO: {
        SolicitudTarea.Estado.COMPLETADA,
        SolicitudTarea.Estado.RECHAZADA,
        SolicitudTarea.Estado.CANCELADA,
        SolicitudTarea.Estado.PENDIENTE,
    },
    SolicitudTarea.Estado.RECHAZADA: {
        SolicitudTarea.Estado.PENDIENTE,
    },
    SolicitudTarea.Estado.COMPLETADA: set(),
    SolicitudTarea.Estado.CANCELADA: set(),
}


def _perfil_seguridad(usuario: User) -> Optional[UserSecurityProfile]:
    if not usuario or not usuario.is_authenticated:
        return None
    try:
        return usuario.security_profile
    except UserSecurityProfile.DoesNotExist:
        return None


def _pertenece_a_destino_area(usuario: User, solicitud: SolicitudTarea) -> bool:
    perfil = _perfil_seguridad(usuario)
    if not perfil:
        return False
    if solicitud.destinatario_seccion_id and perfil.seccion_asignada_id == solicitud.destinatario_seccion_id:
        return True
    if solicitud.destinatario_gerencia_id and perfil.gerencia_asignada_id == solicitud.destinatario_gerencia_id:
        return True
    return False


def usuario_puede_ver_solicitud(usuario: User, solicitud: SolicitudTarea) -> bool:
    """Control estricto anti-IDOR para lectura de solicitudes."""
    if not usuario or not usuario.is_authenticated:
        return False
    if usuario.is_superuser or tiene_permiso(usuario, 'solicitudes.administrar_todas'):
        return True
    if usuario.pk in {
        solicitud.solicitante_id,
        solicitud.destinatario_usuario_id,
        solicitud.responsable_actual_id,
    }:
        return True
    return _pertenece_a_destino_area(usuario, solicitud)


def usuario_puede_gestionar_solicitud(usuario: User, solicitud: SolicitudTarea) -> bool:
    """Determina si el usuario puede cambiar estado o reasignar la solicitud."""
    if not usuario or not usuario.is_authenticated:
        return False
    if usuario.is_superuser or tiene_permiso(usuario, 'solicitudes.administrar_todas'):
        return True
    if usuario.pk in {solicitud.destinatario_usuario_id, solicitud.responsable_actual_id}:
        return True
    if _pertenece_a_destino_area(usuario, solicitud):
        if tiene_permiso(usuario, 'solicitudes.gestionar_area') or solicitud.responsable_actual_id is None:
            return True
    return False


def usuario_puede_cancelar_solicitud(usuario: User, solicitud: SolicitudTarea) -> bool:
    if not usuario or not usuario.is_authenticated:
        return False
    if usuario.is_superuser or tiene_permiso(usuario, 'solicitudes.administrar_todas'):
        return True
    return usuario.pk == solicitud.solicitante_id


def queryset_solicitudes_visibles(usuario: User) -> QuerySet:
    """Retorna el queryset base de solicitudes visibles para el usuario (anti-IDOR)."""
    qs = SolicitudTarea.objects.select_related(
        'solicitante',
        'destinatario_usuario',
        'destinatario_gerencia',
        'destinatario_seccion',
        'responsable_actual',
    )
    if usuario.is_superuser or tiene_permiso(usuario, 'solicitudes.administrar_todas'):
        return qs

    filtro = (
        Q(solicitante=usuario)
        | Q(destinatario_usuario=usuario)
        | Q(responsable_actual=usuario)
    )
    perfil = _perfil_seguridad(usuario)
    if perfil:
        if perfil.gerencia_asignada_id:
            filtro |= Q(destinatario_gerencia_id=perfil.gerencia_asignada_id)
        if perfil.seccion_asignada_id:
            filtro |= Q(destinatario_seccion_id=perfil.seccion_asignada_id)
    return qs.filter(filtro).distinct()


def _generar_codigo_solicitud() -> str:
    ultimo = SolicitudTarea.objects.order_by('-id').values_list('id', flat=True).first() or 0
    siguiente = ultimo + 1
    while True:
        codigo = f'SOL-{siguiente:04d}'
        if not SolicitudTarea.objects.filter(codigo=codigo).exists():
            return codigo
        siguiente += 1


def _destinatarios_notificacion_solicitud(solicitud: SolicitudTarea, excluir_id: Optional[int] = None) -> List[User]:
    usuarios_ids = set()
    if solicitud.solicitante_id:
        usuarios_ids.add(solicitud.solicitante_id)
    if solicitud.destinatario_usuario_id:
        usuarios_ids.add(solicitud.destinatario_usuario_id)
    if solicitud.responsable_actual_id:
        usuarios_ids.add(solicitud.responsable_actual_id)

    if solicitud.destinatario_seccion_id:
        ids_sec = UserSecurityProfile.objects.filter(
            seccion_asignada_id=solicitud.destinatario_seccion_id,
            user__is_active=True,
        ).values_list('user_id', flat=True)
        usuarios_ids.update(ids_sec)
    elif solicitud.destinatario_gerencia_id:
        ids_ger = UserSecurityProfile.objects.filter(
            gerencia_asignada_id=solicitud.destinatario_gerencia_id,
            user__is_active=True,
        ).values_list('user_id', flat=True)
        usuarios_ids.update(ids_ger)

    if excluir_id:
        usuarios_ids.discard(excluir_id)

    if not usuarios_ids:
        return []
    return list(User.objects.filter(pk__in=usuarios_ids, is_active=True))


def _url_detalle_solicitud(solicitud: SolicitudTarea) -> str:
    try:
        return reverse('solicitud_detalle', kwargs={'solicitud_id': solicitud.pk})
    except Exception:
        return f'/solicitudes/{solicitud.pk}/'


@transaction.atomic
def crear_solicitud(
    *,
    solicitante: User,
    titulo: str,
    descripcion: str,
    prioridad: str = SolicitudTarea.Prioridad.MEDIA,
    fecha_limite=None,
    destinatario_usuario: Optional[User] = None,
    destinatario_gerencia=None,
    destinatario_seccion=None,
    archivos: Optional[Iterable] = None,
) -> SolicitudTarea:
    titulo = (titulo or '').strip()
    descripcion = (descripcion or '').strip()
    if not titulo:
        raise ValidationError('El título de la solicitud es obligatorio.')
    if not descripcion:
        raise ValidationError('La descripción de la solicitud es obligatoria.')
    if not (destinatario_usuario or destinatario_gerencia or destinatario_seccion):
        raise ValidationError('Debes indicar una cuenta destinataria o un Área / Gerencia / Sección.')

    archivos_validados = []
    for archivo in (archivos or []):
        if archivo:
            nombre, mime, tamano = validar_adjunto_seguro(archivo)
            archivos_validados.append((archivo, nombre, mime, tamano))

    solicitud = SolicitudTarea.objects.create(
        codigo=_generar_codigo_solicitud(),
        titulo=titulo,
        descripcion=descripcion,
        solicitante=solicitante,
        destinatario_usuario=destinatario_usuario,
        destinatario_gerencia=destinatario_gerencia,
        destinatario_seccion=destinatario_seccion,
        responsable_actual=destinatario_usuario,
        prioridad=prioridad if prioridad in dict(SolicitudTarea.Prioridad.choices) else SolicitudTarea.Prioridad.MEDIA,
        fecha_limite=fecha_limite or None,
    )

    for archivo, nombre, mime, tamano in archivos_validados:
        SolicitudAdjunto.objects.create(
            solicitud=solicitud,
            subido_por=solicitante,
            archivo=archivo,
            nombre_original=nombre,
            mime_type=mime,
            tamano_bytes=tamano,
        )

    SolicitudComentario.objects.create(
        solicitud=solicitud,
        autor=solicitante,
        contenido=f'Solicitud creada y dirigida a {solicitud.destino_legible}.',
        es_evento_sistema=True,
    )

    enlace = _url_detalle_solicitud(solicitud)
    nivel = (
        Notificacion.Nivel.ALERTA
        if solicitud.prioridad in {SolicitudTarea.Prioridad.ALTA, SolicitudTarea.Prioridad.URGENTE}
        else Notificacion.Nivel.INFO
    )
    for destino in _destinatarios_notificacion_solicitud(solicitud, excluir_id=solicitante.pk):
        crear_notificacion(
            usuario_destino=destino,
            emisor=solicitante,
            modulo=Notificacion.Modulo.SOLICITUDES,
            nivel=nivel,
            titulo=f'Nueva solicitud {solicitud.codigo}: {solicitud.titulo}',
            mensaje=f'Prioridad {solicitud.get_prioridad_display()} · Destino: {solicitud.destino_legible}',
            enlace=enlace,
        )

    return solicitud


@transaction.atomic
def cambiar_estado_solicitud(
    *,
    solicitud: SolicitudTarea,
    actor: User,
    nuevo_estado: str,
    motivo: str = '',
) -> SolicitudTarea:
    if nuevo_estado == SolicitudTarea.Estado.CANCELADA:
        if not (usuario_puede_cancelar_solicitud(actor, solicitud) or usuario_puede_gestionar_solicitud(actor, solicitud)):
            raise PermissionDenied('No tienes permiso para cancelar esta solicitud.')
    elif not usuario_puede_gestionar_solicitud(actor, solicitud):
        raise PermissionDenied('No tienes permiso para actualizar el estado de esta solicitud.')

    if nuevo_estado not in dict(SolicitudTarea.Estado.choices):
        raise ValidationError('Estado de solicitud no válido.')

    if nuevo_estado == solicitud.estado:
        return solicitud

    permitidos = TRANSICIONES_VALIDAS.get(solicitud.estado, set())
    if nuevo_estado not in permitidos:
        raise ValidationError(
            f'No es posible pasar de {solicitud.get_estado_display()} a {dict(SolicitudTarea.Estado.choices)[nuevo_estado]}.'
        )

    estado_anterior = solicitud.get_estado_display()
    solicitud.estado = nuevo_estado
    if nuevo_estado == SolicitudTarea.Estado.EN_PROCESO and not solicitud.responsable_actual_id:
        solicitud.responsable_actual = actor
    if nuevo_estado in {
        SolicitudTarea.Estado.COMPLETADA,
        SolicitudTarea.Estado.RECHAZADA,
        SolicitudTarea.Estado.CANCELADA,
    }:
        solicitud.fecha_cierre = timezone.now()
        if motivo:
            solicitud.motivo_cierre = motivo.strip()
    else:
        solicitud.fecha_cierre = None

    solicitud.save()

    texto_evento = f'Estado actualizado de {estado_anterior} a {solicitud.get_estado_display()}.'
    if motivo.strip():
        texto_evento += f' Motivo: {motivo.strip()}'

    SolicitudComentario.objects.create(
        solicitud=solicitud,
        autor=actor,
        contenido=texto_evento,
        es_evento_sistema=True,
    )

    enlace = _url_detalle_solicitud(solicitud)
    nivel = Notificacion.Nivel.INFO
    if nuevo_estado == SolicitudTarea.Estado.COMPLETADA:
        nivel = Notificacion.Nivel.EXITO
    elif nuevo_estado in {SolicitudTarea.Estado.RECHAZADA, SolicitudTarea.Estado.CANCELADA}:
        nivel = Notificacion.Nivel.ALERTA

    for destino in _destinatarios_notificacion_solicitud(solicitud, excluir_id=actor.pk):
        crear_notificacion(
            usuario_destino=destino,
            emisor=actor,
            modulo=Notificacion.Modulo.SOLICITUDES,
            nivel=nivel,
            titulo=f'{solicitud.codigo} ahora está {solicitud.get_estado_display()}',
            mensaje=texto_evento,
            enlace=enlace,
        )

    return solicitud


@transaction.atomic
def asignar_responsable_solicitud(
    *,
    solicitud: SolicitudTarea,
    actor: User,
    nuevo_responsable: User,
) -> SolicitudTarea:
    if not usuario_puede_gestionar_solicitud(actor, solicitud):
        raise PermissionDenied('No tienes permiso para asignar esta solicitud.')

    if not nuevo_responsable or not nuevo_responsable.is_active:
        raise ValidationError('El responsable seleccionado no está activo.')

    solicitud.responsable_actual = nuevo_responsable
    if solicitud.estado == SolicitudTarea.Estado.PENDIENTE:
        solicitud.estado = SolicitudTarea.Estado.EN_PROCESO
    solicitud.save(update_fields=['responsable_actual', 'estado', 'fecha_actualizacion'])

    from core.templatetags.auth_extras import user_display_name
    nombre_resp = user_display_name(nuevo_responsable)

    SolicitudComentario.objects.create(
        solicitud=solicitud,
        autor=actor,
        contenido=f'Solicitud asignada a {nombre_resp}.',
        es_evento_sistema=True,
    )

    enlace = _url_detalle_solicitud(solicitud)
    for destino in _destinatarios_notificacion_solicitud(solicitud, excluir_id=actor.pk):
        crear_notificacion(
            usuario_destino=destino,
            emisor=actor,
            modulo=Notificacion.Modulo.SOLICITUDES,
            nivel=Notificacion.Nivel.INFO,
            titulo=f'{solicitud.codigo} asignada a {nombre_resp}',
            mensaje=f'La solicitud "{solicitud.titulo}" fue asignada a {nombre_resp}.',
            enlace=enlace,
        )

    return solicitud


@transaction.atomic
def agregar_comentario_solicitud(
    *,
    solicitud: SolicitudTarea,
    autor: User,
    contenido: str,
    archivos: Optional[Iterable] = None,
) -> SolicitudComentario:
    if not usuario_puede_ver_solicitud(autor, solicitud):
        raise PermissionDenied('No tienes acceso a esta solicitud.')

    contenido = (contenido or '').strip()
    archivos_validados = []
    for archivo in (archivos or []):
        if archivo:
            nombre, mime, tamano = validar_adjunto_seguro(archivo)
            archivos_validados.append((archivo, nombre, mime, tamano))

    if not contenido and not archivos_validados:
        raise ValidationError('Debes escribir un comentario o adjuntar al menos un archivo.')

    comentario = SolicitudComentario.objects.create(
        solicitud=solicitud,
        autor=autor,
        contenido=contenido or 'Se adjuntó documentación.',
        es_evento_sistema=False,
    )

    for archivo, nombre, mime, tamano in archivos_validados:
        SolicitudAdjunto.objects.create(
            solicitud=solicitud,
            comentario=comentario,
            subido_por=autor,
            archivo=archivo,
            nombre_original=nombre,
            mime_type=mime,
            tamano_bytes=tamano,
        )

    enlace = _url_detalle_solicitud(solicitud)
    for destino in _destinatarios_notificacion_solicitud(solicitud, excluir_id=autor.pk):
        crear_notificacion(
            usuario_destino=destino,
            emisor=autor,
            modulo=Notificacion.Modulo.SOLICITUDES,
            nivel=Notificacion.Nivel.INFO,
            titulo=f'Nuevo comentario en {solicitud.codigo}',
            mensaje=comentario.contenido[:160],
            enlace=enlace,
        )

    return comentario


def obtener_conteo_solicitudes_pendientes(usuario: User) -> int:
    if not usuario or not usuario.is_authenticated:
        return 0
    qs = queryset_solicitudes_visibles(usuario).filter(
        estado__in=[SolicitudTarea.Estado.PENDIENTE, SolicitudTarea.Estado.EN_PROCESO]
    ).exclude(solicitante=usuario)
    return qs.count()
