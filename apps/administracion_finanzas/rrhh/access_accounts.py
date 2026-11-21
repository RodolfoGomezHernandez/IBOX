import logging
import re
import unicodedata

from django.contrib.auth.models import Group, User
from django.db import IntegrityError

from .models import Colaborador

BASIC_COLLABORATIVE_GROUP = 'APP'
NAME_TOKEN_RE = r"[A-Za-z\u00C1\u00C9\u00CD\u00D3\u00DA\u00DC\u00D1\u00E1\u00E9\u00ED\u00F3\u00FA\u00FC\u00F1]+"
USERNAME_MAX_LENGTH = User._meta.get_field('username').max_length or 150
EMAIL_MAX_LENGTH = User._meta.get_field('email').max_length or 254

logger = logging.getLogger(__name__)


def normalizar_identificador_login(raw_identifier):
    text = str(raw_identifier or '').strip().lower()
    if not text:
        return ''
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'\s+', '', text)
    return text


def _limitar_largo(valor, max_length):
    text = str(valor or '')
    if max_length and len(text) > max_length:
        return text[:max_length]
    return text


def _normalizar_email_usuario(raw_email):
    return _limitar_largo(normalizar_identificador_login(raw_email), EMAIL_MAX_LENGTH)


def _tokenizar_nombre(nombre_completo):
    return re.findall(NAME_TOKEN_RE, str(nombre_completo or '').strip())


def _normalizar_fragmento_usuario(valor):
    normalized = unicodedata.normalize('NFKD', str(valor or '').strip())
    normalized = normalized.encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^A-Za-z0-9]+', '', normalized).lower()


def _extraer_primer_nombre(nombre_completo):
    tokens = _tokenizar_nombre(nombre_completo)
    if not tokens:
        return 'Usuario'
    return tokens[0]


def _extraer_apellido(nombre_completo):
    tokens = _tokenizar_nombre(nombre_completo)
    if not tokens:
        return 'Aurora'
    if len(tokens) == 1:
        return tokens[0]
    if len(tokens) == 2:
        return tokens[-1]
    return tokens[-2]


def build_access_username_base(nombre_completo, rut=None):
    if rut:
        from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut
        r_clean = limpiar_rut(rut)
        if r_clean:
            return formatear_rut(r_clean)
    from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut
    r_clean = limpiar_rut(nombre_completo)
    if r_clean and len(r_clean) >= 7:
        return formatear_rut(r_clean)
    primer_nombre = _extraer_primer_nombre(nombre_completo)
    apellido = _extraer_apellido(nombre_completo)
    inicial = _normalizar_fragmento_usuario(primer_nombre)[:1]
    apellido_normalizado = _normalizar_fragmento_usuario(apellido)
    username = _limitar_largo(f'{inicial}{apellido_normalizado}', USERNAME_MAX_LENGTH)
    return username or 'usuario'


def _username_cumple_formato(username, username_base):
    normalized_username = normalizar_identificador_login(username)
    normalized_base = normalizar_identificador_login(username_base)
    if not normalized_username or not normalized_base:
        return False
    if normalized_username == normalized_base:
        return True
    try:
        from apps.administracion_finanzas.rrhh.rut import limpiar_rut
        r1 = limpiar_rut(username)
        r2 = limpiar_rut(username_base)
        if r1 and r2 and r1 == r2:
            return True
    except Exception:
        pass
    if normalized_username.startswith(normalized_base):
        return normalized_username[len(normalized_base):].isdigit()
    return False


def _generar_username_unico(username_base, nombre_completo, exclude_user_id=None, rut=None):
    from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut
    if rut:
        clean_rut = limpiar_rut(rut)
        if clean_rut:
            return formatear_rut(clean_rut)
    base = username_base or build_access_username_base(nombre_completo, rut=rut)
    base = _limitar_largo(base, USERNAME_MAX_LENGTH) or 'u'
    candidate = base
    suffix = 2
    while True:
        queryset = User.objects.filter(username__iexact=candidate)
        if exclude_user_id is not None:
            queryset = queryset.exclude(pk=exclude_user_id)
        if not queryset.exists():
            return candidate
        suffix_text = str(suffix)
        if len(suffix_text) >= USERNAME_MAX_LENGTH:
            candidate = suffix_text[-USERNAME_MAX_LENGTH:]
        else:
            candidate = f'{base[:USERNAME_MAX_LENGTH - len(suffix_text)]}{suffix_text}'
        suffix += 1


def _formatear_password(apellido, rut=None):
    if rut:
        try:
            from apps.administracion_finanzas.rrhh.rut import limpiar_rut
            clean = limpiar_rut(rut)
            if clean and len(clean) >= 4:
                return clean[:4]
        except Exception:
            pass
    normalized = unicodedata.normalize('NFKD', str(apellido or '').strip())
    normalized = normalized.encode('ascii', 'ignore').decode('ascii')
    normalized = re.sub(r'[^A-Za-z0-9]+', '', normalized)
    normalized = normalized or 'Aurora'
    return f'{normalized[:1].upper()}{normalized[1:].lower()}2026'


def _get_basic_collaborative_group():
    group, _ = Group.objects.get_or_create(name=BASIC_COLLABORATIVE_GROUP)
    return group


def _buscar_usuario_por_identificador(email, username_base, rut=None):
    if rut:
        try:
            from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut
            r_clean = limpiar_rut(rut)
            if r_clean:
                r_cands = {rut, r_clean, formatear_rut(r_clean), f"{r_clean[:-1]}-{r_clean[-1]}"}
                for r_cand in r_cands:
                    user = User.objects.filter(username__iexact=r_cand).order_by('id').first()
                    if user is not None:
                        return user
        except Exception:
            pass

    if email:
        user = User.objects.filter(email__iexact=email).order_by('id').first()
        if user is not None:
            return user
        user = User.objects.filter(username__iexact=email).order_by('id').first()
        if user is not None:
            return user

    if username_base:
        user = User.objects.filter(username__iexact=username_base).order_by('id').first()
        if user is not None:
            return user

        normalized_target = normalizar_identificador_login(username_base)
        if normalized_target:
            for candidate in User.objects.only('id', 'username').iterator():
                if normalizar_identificador_login(candidate.username) == normalized_target:
                    return candidate
    return None


def colaborador_habilitado_para_acceso(colaborador):
    """Regla unica de acceso: ficha VIGENTE, sin bloqueo y con acceso habilitado."""
    if not isinstance(colaborador, Colaborador):
        return False
    if colaborador.estado != Colaborador.Estado.VIGENTE:
        return False
    # El bloqueo dejo de vivir dentro de `estado`, asi que ya no alcanza con
    # mirarlo: sin esta linea un bloqueado conservaria su login de intranet.
    if colaborador.esta_bloqueado:
        return False
    if not getattr(colaborador, 'acceso_intranet_habilitado', True):
        return False
    return True


def _can_auto_create_access(colaborador, username_base):
    if not colaborador_habilitado_para_acceso(colaborador):
        return False
    if not username_base:
        return False
    return True


def desactivar_acceso_por_rut(rut):
    """
    Desactiva la cuenta de intranet asociada a un RUT, buscandola solo por RUT
    (no por correo, para no tocar la cuenta de otra persona). Las cuentas de
    administradores y staff nunca se modifican. Devuelve True si desactivo una.
    """
    user = _buscar_usuario_por_identificador(None, None, rut=rut)
    if user is None or user.is_superuser or user.is_staff or not user.is_active:
        return False
    user.is_active = False
    user.save(update_fields=['is_active'])
    return True


def sync_access_user_for_colaborador(colaborador, include_status=False):
    email = _normalizar_email_usuario(getattr(colaborador, 'email', ''))
    rut = getattr(colaborador, 'rut', None)
    
    from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut
    rut_clean = limpiar_rut(rut) if rut else None
    username_rut = formatear_rut(rut_clean) if rut_clean else None
    username_base = username_rut or build_access_username_base(getattr(colaborador, 'nombre_completo', ''), rut=rut)
    
    user = _buscar_usuario_por_identificador(email, username_base, rut=rut)
    status = 'skipped'

    if user and (user.is_superuser or user.is_staff):
        # Jamás desactivar ni modificar cuentas de administradores o superusuarios
        return (user, 'skipped') if include_status else user

    if not _can_auto_create_access(colaborador, username_base):
        if user and user.is_active:
            user.is_active = False
            user.save(update_fields=['is_active'])
        status = 'deactivated'
        result = (user, status)
        return result if include_status else user

    if user is None:
        username = username_rut or _generar_username_unico(username_base, getattr(colaborador, 'nombre_completo', ''), rut=rut)
        password = _formatear_password(_extraer_apellido(colaborador.nombre_completo), rut=rut)
        created_now = True
        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
            )
        except IntegrityError:
            user = _buscar_usuario_por_identificador(email, username_base, rut=rut)
            if user is None:
                raise
            created_now = False
        status = 'created' if created_now else 'updated'
    else:
        update_fields = []
        if email and (user.email or '').lower() != email:
            user.email = email
            update_fields.append('email')
        
        # Si el usuario tiene username tipo inicial+apellido y tenemos su RUT, migrarlo a RUT
        if username_rut and user.username != username_rut and not User.objects.filter(username__iexact=username_rut).exclude(pk=user.pk).exists():
            user.username = username_rut
            update_fields.append('username')

        if not user.is_active:
            user.is_active = True
            update_fields.append('is_active')
        if update_fields:
            user.save(update_fields=update_fields)
            status = 'updated'
        else:
            status = 'unchanged'

    group = _get_basic_collaborative_group()
    had_group = user.groups.filter(pk=group.pk).exists()
    user.groups.add(group)
    if status == 'unchanged' and not had_group:
        status = 'updated'

    result = (user, status)
    return result if include_status else user


def sync_access_users_for_colaboradores(colaboradores=None):
    queryset = colaboradores if colaboradores is not None else Colaborador.objects.all()
    iterable = queryset.iterator() if hasattr(queryset, 'iterator') else queryset

    resumen = {
        'total': 0,
        'created': 0,
        'updated': 0,
        'deactivated': 0,
        'unchanged': 0,
        'skipped': 0,
        'errors': 0,
    }

    for colaborador in iterable:
        resumen['total'] += 1
        try:
            _, status = sync_access_user_for_colaborador(colaborador, include_status=True)
        except Exception:
            logger.exception(
                'No se pudo sincronizar acceso de intranet para colaborador rut=%s',
                getattr(colaborador, 'rut', '(sin-rut)'),
            )
            resumen['errors'] += 1
            resumen['skipped'] += 1
            continue
        if status not in resumen:
            status = 'skipped'
        resumen[status] += 1

    return resumen
