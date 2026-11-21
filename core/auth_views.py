import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

logger = logging.getLogger(__name__)

from core.auth_backends import resolver_usuario_por_identificador, _normalizar_identificador_login

def _normalize_login_identifier(raw_identifier):
    return _normalizar_identificador_login(raw_identifier)

def _find_local_user_for_identifier(raw_identifier):
    return resolver_usuario_por_identificador(raw_identifier)


def _auto_provision_local_user_for_login(raw_identifier):
    raw_str = str(raw_identifier or '').strip()
    if not raw_str:
        return

    if _find_local_user_for_identifier(raw_str):
        return

    try:
        from apps.administracion_finanzas.rrhh.access_accounts import (
            build_access_username_base,
            normalizar_identificador_login,
            sync_access_user_for_colaborador,
        )
        from apps.administracion_finanzas.rrhh.models import Colaborador
        from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut
        from django.db.models import Q
    except Exception:
        logger.exception('No se pudo importar la logica de sincronizacion de accesos.')
        return

    colaborador = None
    rut_clean = limpiar_rut(raw_str)
    if rut_clean and len(rut_clean) >= 7:
        rut_formateado = formatear_rut(rut_clean)
        colaborador = Colaborador.objects.filter(
            Q(rut__iexact=raw_str) | Q(rut__iexact=rut_clean) | Q(rut__iexact=rut_formateado)
        ).first()

    if not colaborador and '@' in raw_str:
        colaborador = Colaborador.objects.filter(
            Q(email__iexact=raw_str) | Q(correo_institucional__iexact=raw_str)
        ).first()

    if not colaborador:
        identifier = normalizar_identificador_login(raw_str)
        for candidate in Colaborador.objects.only('rut', 'nombre_completo').order_by('created_at').iterator():
            if normalizar_identificador_login(build_access_username_base(candidate.nombre_completo)) == identifier:
                colaborador = candidate
                break

    if not colaborador:
        return

    try:
        sync_access_user_for_colaborador(colaborador)
    except Exception:
        logger.exception('No se pudo autoaprovisionar acceso local para %s', raw_str)

from django.contrib import messages
from core.middleware import MAX_INTENTOS_ANTES_BLOQUEO, VENTANA_INTENTOS_MINUTOS

class NimbusLoginView(LoginView):
    template_name = 'registration/login.html'
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        username = request.POST.get('username')
        _auto_provision_local_user_for_login(username)

        # Verificar si la cuenta ya está bloqueada antes de intentar procesar
        if username:
            user = _find_local_user_for_identifier(username)
            if user and hasattr(user, 'security_profile') and user.security_profile.esta_bloqueado():
                mins = user.security_profile.minutos_restantes_bloqueo()
                messages.error(
                    request, 
                    f"Su cuenta se encuentra bloqueada temporalmente por exceso de intentos fallidos. "
                    f"Intente nuevamente en {mins} {'minuto' if mins == 1 else 'minutos'} o contacte al administrador."
                )
                form = self.get_form()
                return self.render_to_response(self.get_context_data(form=form))

        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        username = (self.request.POST.get('username') or '').strip()
        if username:
            from core.models import LoginLog, UserSecurityProfile
            from django.utils import timezone
            from datetime import timedelta
            from django.db.models import Q
            from apps.administracion_finanzas.rrhh.rut import rut_variantes

            ventana = timezone.now() - timedelta(minutes=VENTANA_INTENTOS_MINUTOS)
            user = _find_local_user_for_identifier(username)

            filtros_log = Q()
            variantes = set(rut_variantes(username))
            variantes.add(username)
            if user:
                variantes.add(user.username)
                variantes.update(rut_variantes(user.username))
                if user.email:
                    variantes.add(user.email.strip())
                filtros_log |= Q(user=user)

            filtros_log |= Q(username_attempted__in=variantes) | Q(user_rut__in=variantes)

            intentos_fallidos_recientes = LoginLog.objects.filter(
                filtros_log,
                is_success=False,
                timestamp__gte=ventana,
            ).count()

            intentos_restantes = max(0, MAX_INTENTOS_ANTES_BLOQUEO - intentos_fallidos_recientes)

            if intentos_restantes > 0:
                messages.warning(
                    self.request,
                    f"Usuario o contraseña incorrectos. Le queda{'n' if intentos_restantes > 1 else ''} "
                    f"{intentos_restantes} {'intento' if intentos_restantes == 1 else 'intentos'} antes de que su cuenta sea bloqueada."
                )
            else:
                mins = 60
                if user:
                    profile, _ = UserSecurityProfile.objects.get_or_create(user=user)
                    mins = profile.minutos_restantes_bloqueo() or 60
                messages.error(
                    self.request,
                    f"Ha superado el límite de 5 intentos fallidos. Su cuenta ha sido bloqueada temporalmente por {mins} minutos."
                )
        return super().form_invalid(form)

    def form_valid(self, form):
        user = form.get_user()
        # Restricción: Si el usuario pertenece exclusivamente al grupo 'APP' (o no tiene grupos administrativos y no es staff/superuser)
        # se le bloquea el acceso web invitándolo a usar la app móvil Mi Aurora.
        if not user.is_superuser and not user.is_staff:
            user_groups = set(user.groups.values_list('name', flat=True))
            grupos_admin = {'GDO', 'RRHH_Dotacion', 'RRHH_Asistencia', 'Transporte', 'Reclutamiento', 'Guardias', 'Administrador', 'Contratistas'}
            if not user_groups.intersection(grupos_admin):
                from django.contrib.auth import logout
                logout(self.request)
                messages.error(
                    self.request,
                    "Tu cuenta está habilitada exclusivamente para acceder desde la aplicación móvil Mi Aurora. Descarga la app para ingresar."
                )
                form.add_error(None, "Acceso exclusivo para la app móvil Mi Aurora.")
                return self.render_to_response(self.get_context_data(form=form))

        response = super().form_valid(form)
        self.request.session['show_pending_evaluations_modal'] = True
        return response


from django.contrib.auth.views import (
    PasswordChangeView,
    PasswordResetView,
    PasswordResetDoneView,
    PasswordResetConfirmView,
    PasswordResetCompleteView,
)
from django.urls import reverse_lazy
from core.forms import AuroraPasswordChangeForm, AuroraPasswordResetForm, AuroraSetPasswordForm

class AuroraPasswordChangeView(PasswordChangeView):
    form_class = AuroraPasswordChangeForm
    success_url = reverse_lazy('password_change_done')
    template_name = 'registration/password_change_form.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        # Quitar la bandera de forzar cambio de contraseña
        user = self.request.user
        if hasattr(user, 'security_profile'):
            user.security_profile.force_password_change = False
            user.security_profile.save(update_fields=['force_password_change'])
        return response


class AuroraPasswordResetView(PasswordResetView):
    form_class = AuroraPasswordResetForm
    template_name = 'registration/password_reset_form.html'
    email_template_name = 'registration/password_reset_email.html'
    subject_template_name = 'registration/password_reset_subject.txt'
    html_email_template_name = 'registration/password_reset_email.html'
    success_url = reverse_lazy('password_reset_done')


class AuroraPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'registration/password_reset_done.html'


class AuroraPasswordResetConfirmView(PasswordResetConfirmView):
    form_class = AuroraSetPasswordForm
    template_name = 'registration/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

    def form_valid(self, form):
        response = super().form_valid(form)
        user = getattr(form, 'user', None)
        if user and hasattr(user, 'security_profile'):
            user.security_profile.force_password_change = False
            user.security_profile.save(update_fields=['force_password_change'])
        return response


class AuroraPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'registration/password_reset_complete.html'


@never_cache
@require_http_methods(['GET', 'POST'])
def logout_view(request):
    auth_logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


# Aliases oficiales Nimbus ERP
AuroraLoginView = NimbusLoginView
NimbusPasswordChangeView = AuroraPasswordChangeView
NimbusPasswordResetView = AuroraPasswordResetView
NimbusPasswordResetDoneView = AuroraPasswordResetDoneView
NimbusPasswordResetConfirmView = AuroraPasswordResetConfirmView
NimbusPasswordResetCompleteView = AuroraPasswordResetCompleteView

