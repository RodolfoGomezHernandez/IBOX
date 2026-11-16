from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect

GDO_UMBRELLA_GROUP = 'GDO'
GROUP_ALIASES = {
    'RRHH_Dotacion': {GDO_UMBRELLA_GROUP, 'Configuración'},
    'RRHH_Asistencia': {GDO_UMBRELLA_GROUP},
    'Reclutamiento': {GDO_UMBRELLA_GROUP},
    'Guardias': {GDO_UMBRELLA_GROUP},
    'Transporte': {GDO_UMBRELLA_GROUP},
    'Casino': {GDO_UMBRELLA_GROUP},
    'RRHH_Casino': {GDO_UMBRELLA_GROUP},
}

# Mapeo de grupo a permiso de visualización principal
GRUPO_A_PERMISO_VER = {
    'RRHH_Dotacion': 'dotacion.ver',
    'RRHH_Asistencia': 'asistencia.ver',
    'Reclutamiento': 'reclutamiento.ver',
    'RRHH_Reclutamiento': 'reclutamiento.ver',
    'Guardias': 'accesos.ver',
    'Transporte': 'transporte.ver',
    'RRHH_Transporte': 'transporte.ver',
    'Casino': 'casino.ver',
    'RRHH_Casino': 'casino.ver',
    'Ver_Lista_Bloqueados': 'dotacion.ver_bloqueados',
    'GDO': 'evaluaciones.ver',
    'Configuración': 'configuracion.ver',
}


def user_has_group_access(user, group_name):
    """
    Verifica si el usuario tiene acceso a un grupo o alias,
    respetando permisos personalizados si están activos en su perfil.
    """
    if not user or not user.is_authenticated:
        return False

    if getattr(user, 'is_superuser', False):
        if group_name == 'Contratistas':
            return False
        return True

    # Si tiene permisos personalizados activos, consultar el permiso equivalente
    perfil = getattr(user, 'security_profile', None)
    if perfil and getattr(perfil, 'usar_permisos_personalizados', False):
        from core.permissions import tiene_permiso
        perm_codename = GRUPO_A_PERMISO_VER.get(group_name)
        if perm_codename:
            return tiene_permiso(user, perm_codename)

    if user.groups.filter(name=group_name).exists():
        return True

    alias_groups = GROUP_ALIASES.get(group_name, set())
    if alias_groups and user.groups.filter(name__in=alias_groups).exists():
        return True

    return False


def group_required(*group_names):
    """
    Decorador para restringir el acceso a vistas basado en grupos y aliases.
    """
    def in_groups(user):
        if not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        return any(user_has_group_access(user, group_name) for group_name in group_names)

    return user_passes_test(in_groups, login_url='login')


def permiso_requerido(codename: str, mensaje_error: str = "No tienes los permisos necesarios para realizar esta acción."):
    """
    Decorador que exige un permiso granular específico ('VER' o 'HACER').
    Si es una petición AJAX o JSON, responde HTTP 403 con payload JSON.
    Si es una petición HTML tradicional, genera un mensaje flash y redirige.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')

            from core.permissions import tiene_permiso
            if tiene_permiso(request.user, codename):
                return view_func(request, *args, **kwargs)

            # Si es AJAX o solicitud JSON
            is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('accept', '')
            if is_ajax:
                return JsonResponse({
                    'status': 'error',
                    'error': mensaje_error,
                    'permiso_requerido': codename
                }, status=403)

            messages.error(request, mensaje_error)
            # Redirigir a página previa si existe, o al dashboard
            referer = request.META.get('HTTP_REFERER')
            if referer:
                return redirect(referer)
            return redirect('dashboard')

        return _wrapped_view
    return decorator
