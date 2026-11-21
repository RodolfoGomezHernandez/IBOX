"""
Autenticación y segregación de roles de la API móvil Mi Aurora (APK y PWA).

La app recibe un token firmado al iniciar sesión y lo envía en cada petición
mediante la cabecera `Authorization: Bearer <token>`. El backend nunca confía
en identificadores enviados por el cliente (RUT, username) para resolver al
usuario: la identidad sale exclusivamente del token.

El token se firma con la SECRET_KEY de Django e incluye el hash de sesión del
usuario, por lo que queda invalidado al cambiar la contraseña.

Los perfiles replican la intranet: los módulos se habilitan con los mismos permisos
granulares (`core.permissions.tiene_permiso`, que respeta grupos y permisos
personalizados) y el chofer se reconoce igual que en el módulo Transporte.
"""
from functools import wraps

from django.contrib.auth.models import User
from django.core import signing
from django.http import JsonResponse
from django.utils.crypto import constant_time_compare

from core.permissions import tiene_permiso
from apps.administracion_finanzas.rrhh.rut import es_rut_valido, rut_variantes

SAL_TOKEN_MOVIL = 'core.api_movil.token'
VIGENCIA_TOKEN_SEGUNDOS = 60 * 60 * 24 * 30

GRUPO_CHOFER = 'Chofer'
GRUPO_GUARDIA = 'Guardias'
GRUPO_APP = 'APP'

# Capacidades que un endpoint puede exigir
CAPACIDAD_CHOFER = 'chofer'
CAPACIDAD_ACCESOS = 'accesos'
CAPACIDAD_GARITA = 'garita'
CAPACIDAD_DOTACION = 'dotacion'
CAPACIDAD_RECLUTAMIENTO = 'reclutamiento'

# Módulo de la app -> permiso de la intranet que lo habilita
PERMISO_POR_MODULO = {
    'dotacion': 'dotacion.ver',
    'asistencia': 'asistencia.ver',
    'transporte': 'transporte.ver',
    'accesos': 'accesos.ver',
    'casino': 'casino.ver',
    'reclutamiento': 'reclutamiento.ver',
}

# Permisos que identifican a un usuario de gestión (no los tiene un guardia ni un colaborador)
PERMISOS_GESTION = (
    'intranet.ver_gestion',
    'dotacion.ver',
    'asistencia.ver',
    'reclutamiento.ver',
    'casino.ver',
    'transporte.asignar_pasajeros',
)


def emitir_token_movil(user):
    """Genera el token firmado de sesión móvil para el usuario."""
    return signing.dumps(
        {'uid': user.pk, 'hash': user.get_session_auth_hash()},
        salt=SAL_TOKEN_MOVIL,
        compress=True,
    )


def usuario_desde_token(request):
    """Retorna el usuario activo asociado al token Bearer de la petición, o None."""
    cabecera = request.headers.get('Authorization', '')
    if not cabecera.startswith('Bearer '):
        return None
    token = cabecera[len('Bearer '):].strip()
    if not token:
        return None
    try:
        datos = signing.loads(token, salt=SAL_TOKEN_MOVIL, max_age=VIGENCIA_TOKEN_SEGUNDOS)
    except signing.BadSignature:
        return None

    user = User.objects.filter(pk=datos.get('uid'), is_active=True).first()
    if not user or not constant_time_compare(str(datos.get('hash', '')), user.get_session_auth_hash()):
        return None
    if acceso_movil_revocado(user):
        return None
    return user


def acceso_movil_revocado(user):
    """
    True si la ficha del colaborador ya no permite usar la app (finiquitado, bloqueado o
    con acceso deshabilitado). Se revisa directamente la ficha porque la desactivación de
    la cuenta puede quedar pendiente (p. ej. la carga masiva la sincroniza en segundo plano).
    Las cuentas staff/superusuario quedan fuera, igual que en la sincronización de cuentas.
    """
    if user.is_staff or user.is_superuser:
        return False
    from core.audience_utils import _get_linked_colaborador_for_user
    from apps.administracion_finanzas.rrhh.access_accounts import colaborador_habilitado_para_acceso
    colaborador = _get_linked_colaborador_for_user(user)
    if colaborador is None:
        return False
    return not colaborador_habilitado_para_acceso(colaborador)


def es_chofer(user):
    """
    Chofer = grupo 'Chofer' o Conductor activo registrado con su RUT en el módulo Transporte.
    Se revisan ambos porque un Conductor puede existir sin que su cuenta tenga el grupo.
    """
    if user.groups.filter(name=GRUPO_CHOFER).exists():
        return True
    rut = user.username
    if not es_rut_valido(rut):
        from core.audience_utils import _get_linked_colaborador_for_user
        colaborador = _get_linked_colaborador_for_user(user)
        rut = colaborador.rut if colaborador else ''
    if not es_rut_valido(rut):
        return False
    from transporte.models import Conductor
    return Conductor.objects.filter(activo=True, rut__in=rut_variantes(rut)).exists()


VERIFICADORES_CAPACIDAD = {
    CAPACIDAD_CHOFER: es_chofer,
    CAPACIDAD_ACCESOS: lambda user: tiene_permiso(user, 'accesos.ver'),
    CAPACIDAD_GARITA: lambda user: tiene_permiso(user, 'transporte.ver'),
    CAPACIDAD_DOTACION: lambda user: tiene_permiso(user, 'dotacion.ver'),
    CAPACIDAD_RECLUTAMIENTO: lambda user: tiene_permiso(user, 'reclutamiento.ver'),
}


def roles_movil(user):
    """
    Fuente única de verdad de los roles de la app móvil.
    La app consume estos valores tal cual; no los recalcula.
    """
    grupos = list(user.groups.values_list('name', flat=True))
    chofer = es_chofer(user)
    guardia = GRUPO_GUARDIA in grupos
    es_admin = bool(user.is_staff or user.is_superuser or any(tiene_permiso(user, p) for p in PERMISOS_GESTION))
    modulos = [modulo for modulo, permiso in PERMISO_POR_MODULO.items() if tiene_permiso(user, permiso)]

    # Contenido de intranet (minuta, noticias): grupo APP, gestión o colaborador sin rol operativo
    tiene_app = bool(GRUPO_APP in grupos or es_admin or (not chofer and not guardia))

    return {
        'grupos': grupos,
        'esAdministrativo': es_admin,
        'esChofer': chofer,
        'esGuardia': guardia,
        'tieneApp': tiene_app,
        'modulosDisponibles': modulos,
    }


def requiere_usuario_movil(*capacidades):
    """
    Exige token válido. Si se indican capacidades, basta con tener una de ellas.
    El usuario autenticado queda disponible en `request.usuario_movil`.
    """
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            user = usuario_desde_token(request)
            if not user:
                return JsonResponse({'success': False, 'error': 'Sesión no válida o expirada. Inicie sesión nuevamente.'}, status=401)
            if capacidades and not any(VERIFICADORES_CAPACIDAD[c](user) for c in capacidades):
                return JsonResponse({'success': False, 'error': 'Su perfil no tiene permisos para esta operación.'}, status=403)
            request.usuario_movil = user
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
