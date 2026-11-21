import re
import unicodedata

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def _normalizar_identificador_login(raw_identifier):
    """
    Normaliza el identificador de login eliminando espacios, tildes y pasando a minusculas.
    """
    text = str(raw_identifier or '').strip().lower()
    if not text:
        return ''
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'\s+', '', text)
    return text


def resolver_usuario_por_identificador(raw_identifier, user_model=None):
    """
    Resuelve una instancia de User a partir de un identificador de login (RUT, username o email).

    Flujo de resolucion:
    1. Busqueda directa en User (Usuarios directos/externos como GGSS, contratistas, superusuarios/admins):
       - Busca por username exacto del identificador y de sus variantes de RUT (limpio, formateado, con guion).
       - Busca por email exacto.
    2. Busqueda a traves de Colaborador (Colaboradores internos):
       - Si el identificador es un RUT (o email), busca en la ficha de Colaborador.
       - Si existe el colaborador, obtiene el User correspondiente buscando por:
         a) username con variantes de RUT del colaborador
         b) email personal o correo institucional del colaborador
         c) username_base generado a partir de su nombre (build_access_username_base)
         d) busqueda por helper _buscar_usuario_por_identificador de access_accounts
    3. Fallback con normalizacion exhaustiva insensible a mayusculas, espacios y tildes.
    """
    raw_str = str(raw_identifier or '').strip()
    if not raw_str:
        return None

    if user_model is None:
        user_model = get_user_model()

    candidatos_directos = [raw_str]
    candidatos_rut = []

    # 1. Resolver variantes de RUT si parece ser uno
    try:
        from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut
        rut_limpio = limpiar_rut(raw_str)
        if rut_limpio and len(rut_limpio) >= 7:
            rut_formateado = formatear_rut(rut_limpio)
            rut_con_guion = f"{rut_limpio[:-1]}-{rut_limpio[-1]}"
            for cand in [rut_formateado, rut_limpio, rut_con_guion, raw_str.upper(), raw_str.lower()]:
                if cand and cand not in candidatos_rut:
                    candidatos_rut.append(cand)
                    if cand not in candidatos_directos:
                        candidatos_directos.append(cand)
    except Exception:
        pass

    # 2. Busqueda directa en User (Usuarios directos/externos/GGSS/Admins)
    for cand in candidatos_directos:
        user = user_model._default_manager.filter(username__iexact=cand).order_by('id').first()
        if user is not None:
            return user
        user = user_model._default_manager.filter(email__iexact=cand).order_by('id').first()
        if user is not None:
            return user

    # 3. Busqueda a traves del modelo Colaborador (Colaboradores internos)
    try:
        from apps.administracion_finanzas.rrhh.models import Colaborador
        from apps.administracion_finanzas.rrhh.access_accounts import build_access_username_base, _buscar_usuario_por_identificador
        from django.db.models import Q

        colaborador = None
        if candidatos_rut:
            colaborador = Colaborador.objects.filter(rut__in=candidatos_rut).first()

        if not colaborador and '@' in raw_str:
            colaborador = Colaborador.objects.filter(
                Q(email__iexact=raw_str) | Q(correo_institucional__iexact=raw_str)
            ).first()

        if colaborador:
            # 3.1. Intentar por email personal o institucional del colaborador
            if colaborador.email:
                user = user_model._default_manager.filter(email__iexact=colaborador.email).order_by('id').first()
                if user is not None:
                    return user
            if getattr(colaborador, 'correo_institucional', None):
                user = user_model._default_manager.filter(email__iexact=colaborador.correo_institucional).order_by('id').first()
                if user is not None:
                    return user

            # 3.2. Intentar por RUT en username del User
            if colaborador.rut:
                from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut
                c_limpio = limpiar_rut(colaborador.rut)
                c_cands = {colaborador.rut, c_limpio, formatear_rut(c_limpio), f"{c_limpio[:-1]}-{c_limpio[-1]}"}
                for c_cand in c_cands:
                    if c_cand:
                        user = user_model._default_manager.filter(username__iexact=c_cand).order_by('id').first()
                        if user is not None:
                            return user

            # 3.3. Intentar por username_base generado del nombre (ej. jperez)
            username_base = build_access_username_base(colaborador.nombre_completo)
            if username_base:
                user = _buscar_usuario_por_identificador(colaborador.email, username_base, rut=colaborador.rut)
                if user is not None:
                    return user
                user = user_model._default_manager.filter(username__iexact=username_base).order_by('id').first()
                if user is not None:
                    return user
    except Exception:
        pass

    # 4. Busqueda de respaldo normalizada (sin tildes, sin espacios)
    norm_id = _normalizar_identificador_login(raw_str)
    if norm_id:
        for candidate in user_model._default_manager.only('id', 'username', 'email').iterator():
            if _normalizar_identificador_login(candidate.username) == norm_id:
                return candidate
            if candidate.email and _normalizar_identificador_login(candidate.email) == norm_id:
                return candidate

    return None


class NormalizedUsernameModelBackend(ModelBackend):
    """
    Permite autenticar cuentas locales tanto por RUT (formateado o limpio)
    como por nombre de usuario o email, soportando colaboradores y usuarios externos (GGSS, etc.).
    """

    def _find_user_for_identifier(self, identifier, user_model):
        return resolver_usuario_por_identificador(identifier, user_model=user_model)

    def authenticate(self, request, username=None, password=None, **kwargs):
        user_model = get_user_model()
        if username is None:
            username = kwargs.get(user_model.USERNAME_FIELD)
        if username is None or password is None:
            return None

        user = self._find_user_for_identifier(username, user_model)
        if user is None:
            # Mitiga filtraciones por tiempo como hace ModelBackend.
            user_model().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
