import logging
from datetime import timedelta
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.models import LoginLog, ActivityLog, PageVisitLog
from core.management.commands.limpiar_logs_auditoria import ejecutar_limpieza_logs

logger = logging.getLogger(__name__)


def verificar_autolimpieza_diaria():
    """
    Ejecuta la purga de logs antiguos (> 60 días) como máximo una vez cada 24 horas.
    """
    try:
        cache_key = 'aurora_audit_last_cleanup'
        if not cache.get(cache_key):
            ejecutar_limpieza_logs(dias=60)
            # Guardar en cache por 24 horas (86400 segundos)
            cache.set(cache_key, timezone.now().isoformat(), timeout=86400)
    except Exception as e:
        logger.debug(f"Error en autolimpieza de auditoría: {e}")


def obtener_contexto_auditoria(request):
    """
    Construye el contexto completo de auditoría para las vistas con filtros por
    RUT, Nombre, Módulo, Tipo de registro y Fechas.
    """
    verificar_autolimpieza_diaria()

    now = timezone.now()
    last_24h = now - timedelta(days=1)

    # Parámetros del request GET
    q_rut = (request.GET.get('q_rut') or '').strip()
    q_nombre = (request.GET.get('q_nombre') or '').strip()
    modulo = (request.GET.get('modulo') or '').strip()
    q_action = (request.GET.get('q_action') or '').strip()
    tipo_log = (request.GET.get('tipo_log') or 'TODOS').strip().upper()
    fecha_inicio_raw = (request.GET.get('fecha_inicio') or '').strip()
    fecha_fin_raw = (request.GET.get('fecha_fin') or '').strip()
    page_number = request.GET.get('page', 1)

    # Métricas 24h
    logins_24h = LoginLog.objects.filter(timestamp__gte=last_24h, is_success=True).count()
    failed_logins_24h = LoginLog.objects.filter(timestamp__gte=last_24h, is_success=False).count()
    navigation_24h = PageVisitLog.objects.filter(timestamp__gte=last_24h).count()
    activity_24h = ActivityLog.objects.filter(timestamp__gte=last_24h).count()

    # Construcción de Filtros
    # 1. LoginLog
    login_qs = LoginLog.objects.all()
    if q_rut:
        login_qs = login_qs.filter(Q(user_rut__icontains=q_rut) | Q(username_attempted__icontains=q_rut))
    if q_nombre:
        login_qs = login_qs.filter(Q(user_nombre__icontains=q_nombre) | Q(username_attempted__icontains=q_nombre))
    if fecha_inicio_raw:
        dt_ini = parse_date(fecha_inicio_raw)
        if dt_ini:
            login_qs = login_qs.filter(timestamp__date__gte=dt_ini)
    if fecha_fin_raw:
        dt_fin = parse_date(fecha_fin_raw)
        if dt_fin:
            login_qs = login_qs.filter(timestamp__date__lte=dt_fin)

    # 2. PageVisitLog
    page_qs = PageVisitLog.objects.all()
    if q_rut:
        page_qs = page_qs.filter(Q(user_rut__icontains=q_rut) | Q(user_nombre__icontains=q_rut))
    if q_nombre:
        page_qs = page_qs.filter(user_nombre__icontains=q_nombre)
    if modulo:
        page_qs = page_qs.filter(module__iexact=modulo)
    if q_action:
        page_qs = page_qs.filter(action_type=q_action)
    if fecha_inicio_raw:
        dt_ini = parse_date(fecha_inicio_raw)
        if dt_ini:
            page_qs = page_qs.filter(timestamp__date__gte=dt_ini)
    if fecha_fin_raw:
        dt_fin = parse_date(fecha_fin_raw)
        if dt_fin:
            page_qs = page_qs.filter(timestamp__date__lte=dt_fin)

    # 3. ActivityLog
    activity_qs = ActivityLog.objects.all()
    if q_rut:
        activity_qs = activity_qs.filter(Q(user_rut__icontains=q_rut) | Q(user_nombre__icontains=q_rut))
    if q_nombre:
        activity_qs = activity_qs.filter(user_nombre__icontains=q_nombre)
    if fecha_inicio_raw:
        dt_ini = parse_date(fecha_inicio_raw)
        if dt_ini:
            activity_qs = activity_qs.filter(timestamp__date__gte=dt_ini)
    if fecha_fin_raw:
        dt_fin = parse_date(fecha_fin_raw)
        if dt_fin:
            activity_qs = activity_qs.filter(timestamp__date__lte=dt_fin)

    # Paginación individual por tipo o timeline unificado
    paginator_logins = Paginator(login_qs, 50)
    paginator_pages = Paginator(page_qs, 50)
    paginator_activity = Paginator(activity_qs, 50)

    page_logins = paginator_logins.get_page(page_number)
    page_pages = paginator_pages.get_page(page_number)
    page_activity = paginator_activity.get_page(page_number)

    # Módulos disponibles para el filtro
    modulos_disponibles = [
        'Dotación', 'Asistencia', 'Reclutamiento', 'Transporte', 
        'Accesos', 'Intranet', 'GDO', 'Herramientas Colaborativas', 
        'Dashboard / Auditoría', 'Autenticación', 'Inicio'
    ]

    acciones_disponibles = PageVisitLog.ActionType.choices

    # 4. Gestión de Usuarios y Permisos Granulares
    from django.contrib.auth.models import User, Group
    from core.permissions import CATALOGO_PERMISOS, obtener_matriz_permisos_organizada, obtener_permisos_usuario
    from apps.administracion_finanzas.rrhh.models import Colaborador

    q_usuario_rut = (request.GET.get('q_usuario_rut') or '').strip()
    q_usuario_nombre = (request.GET.get('q_usuario_nombre') or '').strip()
    # Compatibilidad hacia atrás si llegase q_usuario
    q_usuario_legacy = (request.GET.get('q_usuario') or '').strip()
    if q_usuario_legacy and not q_usuario_rut and not q_usuario_nombre:
        q_usuario_nombre = q_usuario_legacy

    filtro_rol = (request.GET.get('filtro_rol') or '').strip()
    filtro_modo = (request.GET.get('filtro_modo') or '').strip()
    page_usuario_num = request.GET.get('page_usuario', 1)

    users_qs = User.objects.all().select_related('security_profile').prefetch_related('groups').order_by('-is_superuser', 'username')

    # Filtro específico por RUT
    if q_usuario_rut:
        rut_limpio = q_usuario_rut.replace('.', '').replace('-', '').strip().upper()
        colabs_con_rut = set(Colaborador.objects.filter(
            Q(rut__icontains=rut_limpio) | Q(rut__icontains=q_usuario_rut)
        ).values_list('rut', flat=True))

        users_qs = users_qs.filter(
            Q(username__icontains=rut_limpio) |
            Q(username__icontains=q_usuario_rut) |
            Q(username__in=colabs_con_rut)
        )

    # Filtro específico por Nombre / Usuario
    if q_usuario_nombre:
        colabs_con_nombre = set(Colaborador.objects.filter(
            Q(nombres__icontains=q_usuario_nombre) |
            Q(primer_apellido__icontains=q_usuario_nombre) |
            Q(segundo_apellido__icontains=q_usuario_nombre) |
            Q(nombre_completo__icontains=q_usuario_nombre)
        ).values_list('rut', flat=True))

        users_qs = users_qs.filter(
            Q(first_name__icontains=q_usuario_nombre) |
            Q(last_name__icontains=q_usuario_nombre) |
            Q(username__icontains=q_usuario_nombre) |
            Q(email__icontains=q_usuario_nombre) |
            Q(username__in=colabs_con_nombre)
        )

    if filtro_rol:
        if filtro_rol == '__SUPERUSUARIO__':
            users_qs = users_qs.filter(is_superuser=True)
        else:
            users_qs = users_qs.filter(groups__name=filtro_rol)

    if filtro_modo == 'PERSONALIZADO':
        users_qs = users_qs.filter(security_profile__usar_permisos_personalizados=True)
    elif filtro_modo == 'ESTANDAR':
        users_qs = users_qs.filter(Q(security_profile__isnull=True) | Q(security_profile__usar_permisos_personalizados=False))

    total_usuarios_count = User.objects.count()

    paginator_usuarios = Paginator(users_qs, 25)
    page_usuarios = paginator_usuarios.get_page(page_usuario_num)

    # Construir mapa rápido de colaboradores por RUT / Email
    colab_ruts = set()
    colab_emails = set()
    for u in page_usuarios:
        if u.username:
            colab_ruts.add(u.username.strip().upper())
        if u.email:
            colab_emails.add(u.email.strip().lower())

    colaboradores_dict = {}
    colabs = Colaborador.objects.filter(Q(rut__in=colab_ruts) | Q(email__in=colab_emails))
    for c in colabs:
        if c.rut:
            colaboradores_dict[c.rut.strip().upper()] = c
        if c.email:
            colaboradores_dict[c.email.strip().lower()] = c

    # Anotar datos visuales por usuario
    lista_usuarios_procesada = []
    total_catalogo = len(CATALOGO_PERMISOS)

    for u in page_usuarios:
        perfil = getattr(u, 'security_profile', None)
        es_personalizado = bool(perfil and getattr(perfil, 'usar_permisos_personalizados', False))
        
        # Buscar colaborador asociado
        colab = colaboradores_dict.get(str(u.username or '').strip().upper())
        if not colab and u.email:
            colab = colaboradores_dict.get(str(u.email or '').strip().lower())

        # Conteo de permisos activos
        if u.is_superuser:
            permisos_activos_cnt = total_catalogo
        elif es_personalizado:
            p_dict = getattr(perfil, 'permisos_personalizados', {}) or {}
            permisos_activos_cnt = sum(1 for v in p_dict.values() if v)
        else:
            p_map = obtener_permisos_usuario(u)
            permisos_activos_cnt = sum(1 for item in p_map.values() if item.get('activo'))

        grupos_nombres = list(u.groups.values_list('name', flat=True))

        foto_url = None
        if colab and getattr(colab, 'foto', None):
            try:
                foto_url = colab.foto.url if colab.foto else None
            except Exception:
                foto_url = None

        lista_usuarios_procesada.append({
            'user': u,
            'colaborador': colab,
            'nombre_completo': colab.nombre_completo if colab else (u.get_full_name() or u.username),
            'rut_identificador': colab.rut if colab else u.username,
            'cargo': colab.cargo if colab else '',
            'foto_url': foto_url,
            'es_personalizado': es_personalizado,
            'permisos_activos_cnt': permisos_activos_cnt,
            'total_catalogo': total_catalogo,
            'porcentaje_permisos': int((permisos_activos_cnt / total_catalogo) * 100) if total_catalogo else 0,
            'grupos': grupos_nombres,
        })

    grupos_disponibles = list(Group.objects.values_list('name', flat=True).order_by('name'))
    matriz_permisos_catalogo = obtener_matriz_permisos_organizada()

    return {
        'logins_24h': logins_24h,
        'failed_logins_24h': failed_logins_24h,
        'navigation_24h': navigation_24h,
        'activity_24h': activity_24h,
        'login_logs': page_logins,
        'page_logs': page_pages,
        'activity_logs': page_activity,
        'usuarios_logs': page_usuarios,
        'lista_usuarios': lista_usuarios_procesada,
        'total_usuarios': total_usuarios_count,
        'grupos_disponibles': grupos_disponibles,
        'matriz_permisos_catalogo': matriz_permisos_catalogo,
        'total_permisos_catalogo': total_catalogo,
        'q_usuario_rut': q_usuario_rut,
        'q_usuario_nombre': q_usuario_nombre,
        'q_usuario': q_usuario_legacy,
        'filtro_rol': filtro_rol,
        'filtro_modo': filtro_modo,
        'q_rut': q_rut,
        'q_nombre': q_nombre,
        'q_action': q_action,
        'modulo_seleccionado': modulo,
        'tipo_log_seleccionado': tipo_log,
        'fecha_inicio': fecha_inicio_raw,
        'fecha_fin': fecha_fin_raw,
        'modulos_disponibles': modulos_disponibles,
        'acciones_disponibles': acciones_disponibles,
    }

