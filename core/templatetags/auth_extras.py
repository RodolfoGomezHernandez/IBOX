from django import template
from core.decorators import user_has_group_access
from core.permissions import tiene_permiso as verificar_tiene_permiso

register = template.Library()


@register.filter(name='has_group')
def has_group(user, group_name):
    """
    Pregunta si el usuario pertenece a un grupo o a un alias habilitado.
    Uso en HTML: {% if request.user|has_group:"NombreGrupo" %}
    """
    return user_has_group_access(user, group_name)


@register.filter(name='tiene_permiso')
def tiene_permiso(user, codename):
    """
    Pregunta si el usuario cuenta con un permiso específico (sea por rol estándar o granular).
    Uso en HTML: {% if request.user|tiene_permiso:"dotacion.exportar" %}
    """
    return verificar_tiene_permiso(user, codename)


@register.filter(name='user_photo_url')
def user_photo_url(user):
    """
    Retorna la URL de la foto de perfil del colaborador asociado al usuario.
    """
    if not user or not user.is_authenticated:
        return None

    from apps.administracion_finanzas.rrhh.models import Colaborador

    email_candidates = []
    for raw_candidate in (getattr(user, 'email', None), getattr(user, 'username', None)):
        candidate = str(raw_candidate or '').strip().lower()
        if not candidate or '@' not in candidate or candidate in email_candidates:
            continue
        email_candidates.append(candidate)

    colaborador = None
    if email_candidates:
        colaborador = Colaborador.objects.filter(email__in=email_candidates).first()

    if not colaborador:
        username_clean = str(getattr(user, 'username', '') or '').strip().upper()
        if username_clean:
            colaborador = Colaborador.objects.filter(rut=username_clean).first()

    if colaborador and colaborador.foto:
        try:
            return colaborador.foto.url
        except Exception:
            return None
    return None


@register.filter(name='user_display_name')
def user_display_name(user):
    """
    Retorna el Nombre y Apellido del usuario para la cabecera, resolviéndolo
    desde el colaborador vinculado si el usuario de Django no tiene nombres.
    """
    if not user or not user.is_authenticated:
        return ""
    from core.views import _resolve_user_display_name
    display = _resolve_user_display_name(user)
    return display.title() if display else user.username


@register.filter(name='user_initials')
def user_initials(user):
    """
    Retorna las iniciales (monograma) del usuario para usar de avatar alternativo.
    """
    if not user:
        return "??"
    from core.views import _resolve_user_display_name
    nombre = _resolve_user_display_name(user) if hasattr(user, 'is_authenticated') and user.is_authenticated else (user.get_full_name() or user.username)
    tokens = [t for t in (nombre or '').split() if t]
    if not tokens:
        return "??"
    if len(tokens) == 1:
        return tokens[0][:2].upper()
    return f"{tokens[0][0]}{tokens[-1][0]}".upper()

