import logging
from datetime import timedelta
from django.conf import settings
from django.http import HttpResponseForbidden
from django.utils import timezone
from .thread_local import _thread_locals
from django.urls import reverse
from django.shortcuts import redirect
from .signals import get_client_ip, resolver_rut_y_nombre

logger = logging.getLogger(__name__)

# ── Configuración de bloqueo automático ──
MAX_INTENTOS_ANTES_BLOQUEO = 5       # Intentos fallidos permitidos
VENTANA_INTENTOS_MINUTOS = 30        # Ventana de tiempo para contar intentos
DURACION_BLOQUEO_MINUTOS = 60        # Duración del bloqueo temporal (1 hora)
INTENTOS_BLOQUEO_PERMANENTE = 15     # Intentos para bloqueo permanente


class IPBlockMiddleware:
    """
    Middleware que bloquea IPs marcadas como bloqueadas.
    Debe ir ANTES de AuthenticationMiddleware en settings.MIDDLEWARE.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ip = get_client_ip(request)
        if ip and self._ip_esta_bloqueada(ip):
            return HttpResponseForbidden(
                '<html><body>'
                '<h1>403 — Acceso Denegado</h1>'
                '<p>Su dirección IP ha sido bloqueada por actividad sospechosa.</p>'
                '<p>Contacte al administrador del sistema si cree que es un error.</p>'
                '</body></html>',
                content_type='text/html'
            )
        return self.get_response(request)

    def _ip_esta_bloqueada(self, ip):
        from core.models import IPBloqueada
        try:
            bloqueo = IPBloqueada.objects.filter(ip_address=ip, activa=True).first()
            if not bloqueo:
                return False
            # Si es permanente, siempre bloqueada
            if bloqueo.es_permanente:
                return True
            # Si tiene expiración, verificar
            if bloqueo.expira_en and timezone.now() > bloqueo.expira_en:
                bloqueo.activa = False
                bloqueo.save(update_fields=['activa'])
                return False
            return True
        except Exception:
            return False


def verificar_y_bloquear_cuenta(username_attempted):
    """
    Llamado tras cada login fallido. Cuenta intentos recientes para la cuenta
    y la bloquea temporalmente si excede el límite (MAX_INTENTOS_ANTES_BLOQUEO).
    """
    from core.models import LoginLog, UserSecurityProfile
    from core.auth_views import _find_local_user_for_identifier

    if not username_attempted:
        return

    user = _find_local_user_for_identifier(username_attempted)
    if not user:
        return

    profile, _ = UserSecurityProfile.objects.get_or_create(user=user)

    ventana = timezone.now() - timedelta(minutes=VENTANA_INTENTOS_MINUTOS)
    
    # Contar intentos fallidos recientes para esta cuenta (por username o RUT)
    intentos_recientes = LoginLog.objects.filter(
        username_attempted__iexact=username_attempted,
        is_success=False,
        timestamp__gte=ventana
    ).count()

    profile.intentos_fallidos = intentos_recientes

    if intentos_recientes >= MAX_INTENTOS_ANTES_BLOQUEO:
        expiracion = timezone.now() + timedelta(minutes=DURACION_BLOQUEO_MINUTOS)
        profile.bloqueado_hasta = expiracion
        profile.save(update_fields=['intentos_fallidos', 'bloqueado_hasta'])
        logger.warning(f"[SEGURIDAD] Cuenta '{user.username}' BLOQUEADA TEMPORALMENTE por {DURACION_BLOQUEO_MINUTOS} min — {intentos_recientes} intentos fallidos")
    else:
        profile.save(update_fields=['intentos_fallidos'])


def verificar_y_bloquear_ip(ip_address):
    """
    Función heredada de bloqueo de IP. Mantenida por compatibilidad pero el bloqueo en login
    ahora se realiza por cuenta de usuario mediante verificar_y_bloquear_cuenta.
    """
    from core.models import LoginLog, IPBloqueada

    if not ip_address:
        return

    ventana = timezone.now() - timedelta(minutes=VENTANA_INTENTOS_MINUTOS)
    intentos_recientes = LoginLog.objects.filter(
        ip_address=ip_address,
        is_success=False,
        timestamp__gte=ventana
    ).count()

    if intentos_recientes >= INTENTOS_BLOQUEO_PERMANENTE:
        bloqueo, created = IPBloqueada.objects.update_or_create(
            ip_address=ip_address,
            defaults={
                'razon': f'Bloqueo PERMANENTE automático: {intentos_recientes} intentos fallidos de login en {VENTANA_INTENTOS_MINUTOS} min',
                'intentos_fallidos': intentos_recientes,
                'es_permanente': True,
                'activa': True,
                'expira_en': None,
            }
        )
        logger.warning(f"[SEGURIDAD] IP {ip_address} BLOQUEADA PERMANENTEMENTE — {intentos_recientes} intentos fallidos")



import sys

class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'TESTING', False) or 'test' in sys.argv:
            return self.get_response(request)

        if request.user.is_authenticated and hasattr(request.user, 'security_profile'):
            if request.user.security_profile.force_password_change:
                # Rutas permitidas mientras se requiere cambio de password
                allowed_paths = [
                    reverse('password_change'),
                    reverse('password_change_done'),
                    reverse('logout')
                ]
                path = request.path_info
                
                if path not in allowed_paths and not path.startswith('/static/') and not path.startswith('/media/'):
                    return redirect('password_change')
                    
        return self.get_response(request)

class ThreadLocalMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _thread_locals.request = request
        try:
            response = self.get_response(request)
        finally:
            if hasattr(_thread_locals, 'request'):
                del _thread_locals.request
        return response


class AuditPageNavigationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        
        try:
            self._log_page_visit(request, response)
        except Exception as e:
            logger.error(f"Error registrando navegación de auditoría: {e}", exc_info=True)

        return response

    def _log_page_visit(self, request, response):
        path = getattr(request, 'path', '') or ''
        
        # Ignorar archivos estáticos, media, favicon y admin jsi18n
        if path.startswith(('/static/', '/media/', '/favicon.ico', '/admin/jsi18n/')):
            return

        user = getattr(request, 'user', None)
        is_authenticated = user and getattr(user, 'is_authenticated', False)

        # Determinar módulo desde la ruta
        module = 'General'
        if path.startswith('/dotacion/'):
            module = 'Dotación'
        elif path.startswith('/asistencia/'):
            module = 'Asistencia'
        elif path.startswith('/reclutamiento/'):
            module = 'Reclutamiento'
        elif path.startswith('/transporte/'):
            module = 'Transporte'
        elif path.startswith('/accesos/'):
            module = 'Accesos'
        elif path.startswith('/intranet/'):
            module = 'Intranet'
        elif path.startswith('/gdo/'):
            module = 'GDO'
        elif path.startswith('/herramientas-colaborativas/'):
            module = 'Herramientas Colaborativas'
        elif path.startswith('/dashboard/'):
            module = 'Dashboard / Auditoría'
        elif path.startswith('/accounts/'):
            module = 'Autenticación'
        elif path == '/':
            module = 'Inicio'

        # Determinar tipo de acción (VISITA, EXPORTACION, CREACION, MODIFICACION, ELIMINACION, AUTENTICACION)
        from core.models import PageVisitLog
        action_type = PageVisitLog.ActionType.VISITA

        path_lower = path.lower()
        method = getattr(request, 'method', 'GET').upper()

        if 'exportar' in path_lower or 'descargar' in path_lower or 'plantilla' in path_lower:
            action_type = PageVisitLog.ActionType.EXPORTACION
        elif 'login' in path_lower or 'logout' in path_lower:
            action_type = PageVisitLog.ActionType.AUTENTICACION
        elif method == 'POST':
            if 'eliminar' in path_lower or 'delete' in path_lower or 'desbloquear' in path_lower:
                action_type = PageVisitLog.ActionType.ELIMINACION
            elif 'nuevo' in path_lower or 'crear' in path_lower:
                action_type = PageVisitLog.ActionType.CREACION
            else:
                action_type = PageVisitLog.ActionType.MODIFICACION

        # Mapa de Nombres de Página Amigables
        url_name = ''
        if hasattr(request, 'resolver_match') and request.resolver_match:
            url_name = request.resolver_match.url_name or ''

        PAGE_NAME_MAP = {
            'dotacion_index': 'Mantenedor Principal de Dotación',
            'dotacion_bloqueados': 'Registro de Prescindibles',
            'dotacion_exportar_bloqueados': 'Exportación XLSX Prescindibles',
            'dotacion_plantilla_bloqueados': 'Descarga Plantilla Prescindibles',
            'dotacion_carga_masiva_bloqueados': 'Carga Masiva Prescindibles',
            'dotacion_desbloquear': 'Habilitación de Prescindible',
            'dotacion_exportar': 'Exportación XLSX Dotación',
            'dotacion_plantilla': 'Descarga Plantilla Dotación',
            'dotacion_colaborador_crear': 'Creación de Colaborador',
            'dotacion_colaborador_editar': 'Edición de Colaborador',
            'dotacion_colaborador_eliminar': 'Eliminación de Colaborador',
            'dotacion_perfiles': 'Mantenedor Perfiles de Cargo',
            'dotacion_perfil_crear': 'Creación de Perfil de Cargo',
            'dotacion_perfil_editar': 'Edición de Perfil de Cargo',
            'dotacion_auditoria': 'Dashboard de Auditoría',
            'superuser_dashboard': 'Dashboard de Auditoría (SU)',
            'dashboard': 'Dashboard Principal',
            'intranet_home': 'Inicio Intranet',
            'my_profile': 'Mi Perfil',
        }

        if url_name in PAGE_NAME_MAP:
            page_name = PAGE_NAME_MAP[url_name]
        elif url_name:
            page_name = url_name.replace('_', ' ').title()
        else:
            page_name = path

        rut, nombre = resolver_rut_y_nombre(user=user)
        ip_address = get_client_ip(request)

        PageVisitLog.objects.create(
            user=user if is_authenticated else None,
            user_rut=rut,
            user_nombre=nombre,
            action_type=action_type,
            ip_address=ip_address,
            method=method,
            path=path[:500],
            module=module,
            page_name=page_name[:255]
        )


class ContractorIsolationMiddleware:
    """
    Filtra el acceso de los usuarios externos (grupo Contratistas).
    Solo les permite acceder a las rutas de su portal (/servicios-externos/).
    Cualquier intento de acceder a la intranet corporativa (/dashboard, etc.)
    los redirigirá a su portal de contratistas.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user and user.is_authenticated:
            if user.is_superuser or user.is_staff or user.groups.filter(name__in=['Administrador', 'GDO']).exists():
                return self.get_response(request)
            # Check if user is exclusively a contractor (or belongs to the group)
            # Since contractors are managed via the 'Contratistas' group:
            if request.user.groups.filter(name='Contratistas').exists():
                path = getattr(request, 'path_info', '')
                allowed_prefixes = (
                    '/servicios-externos/portal/',
                    '/servicios-externos/trabajadores/',
                    '/servicios-externos/plantilla-nomina/',
                    '/servicios-externos/login/',
                    '/servicios-externos/api/',
                    '/accounts/logout/',
                    '/static/',
                    '/media/',
                )
                es_accion_trabajador = path.startswith('/servicios-externos/empresas/') and (
                    '/trabajadores/crear/' in path or '/trabajadores/carga-masiva/' in path
                )
                if not (path.startswith(allowed_prefixes) or es_accion_trabajador):
                    return redirect('servicios_externos_portal')
        
        return self.get_response(request)


class AppOnlyUserIsolationMiddleware:
    """
    Bloquea a usuarios autenticados que pertenecen exclusivamente al grupo 'APP'
    (sin roles administrativos) si intentan navegar en la intranet web.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'TESTING', False) or 'test' in sys.argv:
            return self.get_response(request)

        if hasattr(request, 'user') and request.user.is_authenticated:
            if not request.user.is_superuser and not request.user.is_staff:
                path = getattr(request, 'path_info', '')
                # Permitir rutas de autenticación, logout y API
                if not (path.startswith('/accounts/logout/') or path.startswith('/accounts/login/') or path.startswith('/api/') or path.startswith('/static/') or path.startswith('/media/')):
                    user_groups = set(request.user.groups.values_list('name', flat=True))
                    grupos_admin = {'GDO', 'RRHH_Dotacion', 'RRHH_Asistencia', 'Transporte', 'Reclutamiento', 'Guardias', 'Administrador', 'Contratistas'}
                    if not user_groups.intersection(grupos_admin):
                        from django.contrib.auth import logout
                        logout(request)
                        messages.error(
                            request,
                            "Tu cuenta está habilitada exclusivamente para acceder desde la aplicación móvil Mi Aurora. Descarga la app para ingresar."
                        )
                        return redirect('/accounts/login/')

        return self.get_response(request)
