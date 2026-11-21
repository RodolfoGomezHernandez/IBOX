import unicodedata
from django.db.models import Q


def _get_linked_colaborador_for_user(user):
    """
    Obtiene el registro de Colaborador vinculado a un usuario de Django.
    Resuelve prioritariamente por RUT (mediante username) y secundariamente por email.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return None

    from apps.administracion_finanzas.rrhh.models import Colaborador
    username_raw = str(getattr(user, 'username', '') or '').strip()
    if username_raw:
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
        ruts = rut_variantes(username_raw)
        colaborador = Colaborador.objects.filter(rut__in=ruts).first()
        if colaborador:
            return colaborador

    email_candidates = []
    for raw_candidate in (getattr(user, 'email', None), username_raw):
        candidate = str(raw_candidate or '').strip().lower()
        if not candidate or '@' not in candidate or candidate in email_candidates:
            continue
        email_candidates.append(candidate)

    if not email_candidates:
        return None

    email_query = Q()
    for candidate in email_candidates:
        email_query |= Q(email__iexact=candidate)

    vigentes = (
        Colaborador.objects.vigentes().filter(email_query)
        .only('rut', 'nombre_completo', 'email', 'telefono', 'cargo', 'area', 'seccion', 'tipo_contrato')
        .order_by('nombre_completo', 'rut')
    )
    colaborador = vigentes.first()
    if colaborador is not None:
        return colaborador

    return (
        Colaborador.objects.filter(email_query)
        .only('rut', 'nombre_completo', 'email', 'telefono', 'cargo', 'area', 'seccion', 'tipo_contrato')
        .order_by('nombre_completo', 'rut')
        .first()
    )


def build_audience_choice_map():
    """
    Recopila las opciones disponibles de gerencias/áreas, secciones, cargos y colaboradores vigentes
    para poblar los selectores de segmentación de noticias.
    """
    from apps.administracion_finanzas.rrhh.models import (
        Colaborador,
        normalizar_gerencia_oficial,
        normalizar_seccion_estandar,
    )

    colaboradores = (
        Colaborador.objects.vigentes()
        .exclude(nombre_completo='')
        .only('rut', 'nombre_completo', 'cargo', 'area', 'seccion')
        .order_by('nombre_completo')
    )

    gerencias = set()
    secciones = set()
    cargos = set()
    personas = []

    for colaborador in colaboradores:
        gerencia = normalizar_gerencia_oficial(colaborador.area)
        seccion = normalizar_seccion_estandar(colaborador.seccion)
        cargo = (colaborador.cargo or '').strip().upper()

        if gerencia:
            gerencias.add(gerencia)
        if seccion:
            secciones.add(seccion)
        if cargo:
            cargos.add(cargo)

        persona_label = colaborador.nombre_completo
        if cargo:
            persona_label = f"{persona_label} ({cargo})"
        personas.append((colaborador.rut, f"{persona_label} - {colaborador.rut}"))

    return {
        'gerencias': [(g, g) for g in sorted(gerencias)],
        'secciones': [(s, s) for s in sorted(secciones)],
        'cargos': [(c, c) for c in sorted(cargos)],
        'personas': sorted(personas, key=lambda item: item[1]),
    }


def matches_announcement_audience(colaborador, audience_filters):
    """
    Evalúa si un colaborador coincide con los filtros de segmentación de una noticia.
    Regla: Coincidencia por unión (OR) entre los criterios configurados.
    Si el RUT está en personas, o el área está en gerencias, o la sección en secciones, o el cargo en cargos.
    """
    if not colaborador or not isinstance(audience_filters, dict):
        return False

    gerencias = set(audience_filters.get('gerencias') or [])
    secciones = set(audience_filters.get('secciones') or [])
    cargos = set(audience_filters.get('cargos') or [])
    personas = set(audience_filters.get('personas') or [])

    # Si no se configuró ningún filtro específico, no hay restricción
    if not (gerencias or secciones or cargos or personas):
        return True

    # 1. Coincidencia directa por RUT de persona
    if personas:
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
        for p in personas:
            if colaborador.rut in rut_variantes(str(p)):
                return True

    # 2. Coincidencia por Gerencia / Área
    from apps.administracion_finanzas.rrhh.models import normalizar_gerencia_oficial
    colaborador_gerencia = normalizar_gerencia_oficial(colaborador.area)
    if gerencias:
        gerencias_norm = {normalizar_gerencia_oficial(g) for g in gerencias if g}
        if colaborador_gerencia in gerencias_norm or (colaborador.area and colaborador.area in gerencias):
            return True

    # 3. Coincidencia por Sección
    from apps.administracion_finanzas.rrhh.models import normalizar_seccion_estandar
    colaborador_seccion = normalizar_seccion_estandar(colaborador.seccion)
    if secciones:
        secciones_norm = {normalizar_seccion_estandar(s) for s in secciones if s}
        if colaborador_seccion in secciones_norm or (colaborador.seccion and colaborador.seccion in secciones):
            return True

    # 4. Coincidencia por Cargo
    colaborador_cargo = (colaborador.cargo or '').strip().upper()
    if cargos and any(colaborador_cargo == c.strip().upper() for c in cargos if c):
        return True

    return False


def user_can_view_announcement(user, announcement):
    """
    Determina si un usuario (autenticado o anónimo) tiene permiso para visualizar un comunicado.
    """
    if not announcement.is_published:
        if not user or not user.is_authenticated:
            return False
        return bool(user.is_superuser or user.groups.filter(name__in=['Administrador', 'RRHH', 'Comunicaciones']).exists())

    # Noticias dirigidas a todos son públicas para cualquier visitante
    if announcement.audience_type == announcement.AudienceType.TODOS:
        return True

    # Si es segmentado y el usuario no está autenticado, no tiene acceso
    if not user or not user.is_authenticated:
        return False

    # Administradores y editores de contenido tienen visibilidad total
    if user.is_superuser or user.groups.filter(name__in=['Administrador', 'RRHH', 'Comunicaciones']).exists():
        return True

    colaborador = _get_linked_colaborador_for_user(user)
    if not colaborador:
        return False

    return matches_announcement_audience(colaborador, announcement.audience_filters)


def get_target_users_for_announcement(announcement):
    """
    Retorna la lista de usuarios (User) que forman parte de la audiencia objetivo de un comunicado.
    Si la audiencia es TODOS, retorna todos los usuarios activos.
    Si es SEGMENTADO, evalúa qué colaboradores vigentes coinciden con los filtros
    y recupera sus cuentas de usuario de Django.
    """
    from django.contrib.auth import get_user_model
    User = get_user_model()

    if announcement.audience_type == announcement.AudienceType.TODOS:
        return list(User.objects.filter(is_active=True))

    filters = announcement.audience_filters if isinstance(announcement.audience_filters, dict) else {}
    from apps.administracion_finanzas.rrhh.models import Colaborador
    from apps.administracion_finanzas.rrhh.rut import rut_variantes

    colaboradores_vigentes = Colaborador.objects.vigentes().only('rut', 'nombre_completo', 'cargo', 'area', 'seccion', 'email')
    colabs_coincidentes = [c for c in colaboradores_vigentes if matches_announcement_audience(c, filters)]

    variantes_rut = set()
    emails = set()
    for c in colabs_coincidentes:
        variantes_rut.update(rut_variantes(c.rut))
        variantes_rut.add(c.rut.replace('.', '').replace('-', '').upper())
        if c.email:
            emails.add(c.email.strip().lower())

    personas_filtro = filters.get('personas') or []
    for p in personas_filtro:
        variantes_rut.update(rut_variantes(str(p)))
        variantes_rut.add(str(p).replace('.', '').replace('-', '').upper())

    q_user = Q(username__in=variantes_rut)
    if emails:
        q_user |= Q(email__in=emails)

    target_users = list(User.objects.filter(is_active=True).filter(q_user).distinct())
    return target_users


def notificar_audiencia_comunicado(announcement, emisor=None):
    """
    Crea notificaciones en el sistema para todos los usuarios pertenecientes
    a la audiencia objetivo de una noticia o encuesta.
    """
    from core.models import Notificacion
    from datetime import timedelta
    from django.utils import timezone

    target_users = get_target_users_for_announcement(announcement)
    if not target_users:
        return 0

    if announcement.evaluation_enabled and announcement.evaluation_questions:
        modulo = Notificacion.Modulo.EVALUACIONES
        nivel = Notificacion.Nivel.ALERTA
        titulo = f"Encuesta: {announcement.evaluation_title or 'Evalúa esta actividad'}"
        mensaje = f"Se ha habilitado la evaluación para '{announcement.title}'. ¡Tu opinión es muy importante, responde desde la app o web!"
        enlace = f"/intranet/noticias/{announcement.id}/evaluar/"
    else:
        modulo = Notificacion.Modulo.SISTEMA
        nivel = Notificacion.Nivel.INFO
        titulo = f"Comunicado: {announcement.title}"
        mensaje = announcement.summary or announcement.title
        enlace = f"/intranet/#comunicado-{announcement.id}"

    hace_12h = timezone.now() - timedelta(hours=12)

    usuarios_ya_notificados = set(
        Notificacion.objects.filter(
            modulo=modulo,
            titulo=titulo,
            fecha_creacion__gte=hace_12h
        ).values_list('usuario_destino_id', flat=True)
    )

    notificaciones_a_crear = []
    for user in target_users:
        if user.id in usuarios_ya_notificados:
            continue
        if emisor and user.id == emisor.id:
            continue
        notificaciones_a_crear.append(
            Notificacion(
                usuario_destino=user,
                emisor=emisor,
                modulo=modulo,
                nivel=nivel,
                titulo=titulo,
                mensaje=mensaje,
                enlace=enlace,
            )
        )

    count = 0
    if notificaciones_a_crear:
        Notificacion.objects.bulk_create(notificaciones_a_crear)
        count = len(notificaciones_a_crear)

    return count
