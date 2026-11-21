from django.db.models.signals import post_save, post_delete
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from core.models import LoginLog, ActivityLog
from core.thread_local import get_current_user, get_current_request

def get_client_ip(request):
    if not request:
        return None
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0]
    return request.META.get('REMOTE_ADDR')

def resolver_rut_y_nombre(user=None, username_attempted=None):
    """
    Resuelve el RUT y el Nombre Completo para un usuario o intento de login.
    Intenta relacionarlo con el modelo Colaborador de dotacion.
    """
    rut = None
    nombre = None

    if user and getattr(user, 'is_authenticated', False):
        full_name = user.get_full_name().strip()
        if full_name:
            nombre = full_name
        elif user.is_superuser:
            nombre = f"{user.username} (Superusuario)"

    try:
        from apps.administracion_finanzas.rrhh.models import Colaborador
        from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut

        candidatos = []
        if user:
            if getattr(user, 'username', None):
                candidatos.append(user.username)
            if getattr(user, 'email', None):
                candidatos.append(user.email)
        if username_attempted:
            candidatos.append(username_attempted)

        colaborador = None
        for cand in candidatos:
            cand_str = str(cand or '').strip()
            if not cand_str:
                continue
            rut_clean = limpiar_rut(cand_str)
            if rut_clean and len(rut_clean) >= 7:
                colaborador = Colaborador.objects.filter(rut__in=[rut_clean, formatear_rut(rut_clean)]).first()
                if colaborador:
                    break
            if '@' in cand_str:
                colaborador = Colaborador.objects.filter(email__iexact=cand_str).first()
                if colaborador:
                    break

        if colaborador:
            rut = colaborador.rut
            nombre = colaborador.nombre_completo or nombre
    except Exception:
        pass

    if not rut:
        if user and getattr(user, 'username', None):
            rut = user.username
        elif username_attempted:
            rut = username_attempted
        else:
            rut = "-"

    if not nombre:
        if user and getattr(user, 'is_authenticated', False):
            nombre = user.get_full_name().strip() or user.username
        elif username_attempted:
            nombre = username_attempted
        else:
            nombre = "Anónimo / No Autenticado"

    return rut, nombre


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    ip_address = get_client_ip(request)
    rut, nombre = resolver_rut_y_nombre(user=user)
    LoginLog.objects.create(
        user=user,
        username_attempted=user.username,
        user_rut=rut,
        user_nombre=nombre,
        ip_address=ip_address,
        is_success=True
    )
    # Limpiar estado de bloqueo/intentos tras un login exitoso
    if hasattr(user, 'security_profile'):
        profile = user.security_profile
        if profile.intentos_fallidos > 0 or profile.bloqueado_hasta is not None:
            profile.intentos_fallidos = 0
            profile.bloqueado_hasta = None
            profile.save(update_fields=['intentos_fallidos', 'bloqueado_hasta'])

@receiver(user_login_failed)
def log_user_login_failed(sender, credentials, request, **kwargs):
    ip_address = get_client_ip(request)
    username = credentials.get('username', 'Desconocido')
    rut, nombre = resolver_rut_y_nombre(username_attempted=username)
    LoginLog.objects.create(
        user=None,
        username_attempted=username,
        user_rut=rut,
        user_nombre=nombre,
        ip_address=ip_address,
        is_success=False
    )
    # Verificar si la cuenta de usuario debe ser bloqueada automáticamente
    from core.middleware import verificar_y_bloquear_cuenta
    verificar_y_bloquear_cuenta(username)



IGNORED_MODELS = [
    'LoginLog', 'ActivityLog', 'PageVisitLog', 'IPBloqueada',
    'Session', 'LogEntry', 'ContentType', 'Permission', 'Migration', 'Group'
]

@receiver(post_save)
def audit_post_save(sender, instance, created, **kwargs):
    if sender.__name__ in IGNORED_MODELS:
        return
    
    user = get_current_user()
    if not user or not hasattr(user, 'is_authenticated') or not user.is_authenticated:
        return

    action = ActivityLog.ActionChoices.CREATE if created else ActivityLog.ActionChoices.UPDATE
    rut, nombre = resolver_rut_y_nombre(user=user)
    try:
        ActivityLog.objects.create(
            user=user,
            user_rut=rut,
            user_nombre=nombre,
            action=action,
            model_name=sender.__name__,
            object_id=str(instance.pk),
            object_repr=str(instance)[:200]
        )
    except Exception:
        pass # Fallback in case of database errors or unsupported types

@receiver(post_delete)
def audit_post_delete(sender, instance, **kwargs):
    if sender.__name__ in IGNORED_MODELS:
        return
        
    user = get_current_user()
    if not user or not hasattr(user, 'is_authenticated') or not user.is_authenticated:
        return

    rut, nombre = resolver_rut_y_nombre(user=user)
    try:
        ActivityLog.objects.create(
            user=user,
            user_rut=rut,
            user_nombre=nombre,
            action=ActivityLog.ActionChoices.DELETE,
            model_name=sender.__name__,
            object_id=str(instance.pk),
            object_repr=str(instance)[:200]
        )
    except Exception:
        pass


from django.contrib.auth.models import User

@receiver(post_save, sender=User)
def create_user_security_profile(sender, instance, created, **kwargs):
    if kwargs.get('raw', False):
        return
    from core.models import UserSecurityProfile
    if created:
        es_su = bool(instance.is_superuser)
        defaults = {
            'force_password_change': not es_su,
            'nivel_jerarquico': UserSecurityProfile.NivelJerarquico.SUPERUSUARIO if es_su else UserSecurityProfile.NivelJerarquico.OPERATIVO,
            'puede_crear_usuarios': es_su,
        }
        UserSecurityProfile.objects.get_or_create(user=instance, defaults=defaults)
    elif instance.is_superuser:
        profile = getattr(instance, 'security_profile', None)
        if profile and (profile.nivel_jerarquico != UserSecurityProfile.NivelJerarquico.SUPERUSUARIO or not profile.puede_crear_usuarios):
            profile.nivel_jerarquico = UserSecurityProfile.NivelJerarquico.SUPERUSUARIO
            profile.puede_crear_usuarios = True
            profile.save(update_fields=['nivel_jerarquico', 'puede_crear_usuarios'])
