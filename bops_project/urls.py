from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.storage import staticfiles_storage
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path
from django.views.generic.base import RedirectView

import django.contrib.auth.views
import core.auth_views
from core.auth_views import (
    BopsLoginView,
    logout_view,
)

from core.media_views import servir_archivo_cifrado
from core.views import (
    cambiar_temporada_activa,
    centro_notificaciones_view,
    cerrar_todas_las_sesiones,
    dashboard,
    marcar_notificacion_leida_api,
    marcar_todas_leidas_api,
    notificaciones_resumen_api,
    notificaciones_stream,
    my_profile,
)

urlpatterns = [
    path(
        'favicon.ico',
        RedirectView.as_view(url=staticfiles_storage.url('core/img/favicon.ico'), permanent=True),
        name='favicon',
    ),
    path('admin/', admin.site.urls),

    # Autenticación y Cuentas
    path('accounts/login/', BopsLoginView.as_view(), name='login'),
    path('accounts/logout/', logout_view, name='logout'),
    path('accounts/password_change/', core.auth_views.BopsPasswordChangeView.as_view(), name='password_change'),
    path('accounts/password_change/done/', django.contrib.auth.views.PasswordChangeDoneView.as_view(template_name='registration/password_change_done.html'), name='password_change_done'),

    # Recuperación de contraseña
    path('accounts/password_reset/', core.auth_views.BopsPasswordResetView.as_view(), name='password_reset'),
    path('accounts/password_reset/done/', core.auth_views.BopsPasswordResetDoneView.as_view(), name='password_reset_done'),
    path('accounts/reset/<uidb64>/<token>/', core.auth_views.BopsPasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('accounts/reset/done/', core.auth_views.BopsPasswordResetCompleteView.as_view(), name='password_reset_complete'),

    # Dashboard principal y Perfil
    path('', dashboard, name='dashboard'),
    path('cambiar-temporada/', cambiar_temporada_activa, name='cambiar_temporada_activa'),
    path('mi-perfil/', my_profile, name='my_profile'),
    path('dashboard/auditoria/cerrar-sesiones/', cerrar_todas_las_sesiones, name='cerrar_todas_las_sesiones'),

    # Notificaciones del Sistema
    path('notificaciones/', centro_notificaciones_view, name='centro_notificaciones'),
    path('notificaciones/stream/', notificaciones_stream, name='notificaciones_stream'),
    path('notificaciones/api/resumen/', notificaciones_resumen_api, name='notificaciones_resumen_api'),
    path('notificaciones/api/<int:notificacion_id>/leer/', marcar_notificacion_leida_api, name='notificacion_leer_api'),
    path('notificaciones/api/leer-todas/', marcar_todas_leidas_api, name='notificaciones_leer_todas_api'),

    # Solicitudes de Tareas Inter-Áreas y Chat Corporativo
    path('solicitudes/', include('core.urls_solicitudes')),
    path('chat/', include('core.urls_chat')),

    # Archivos e imágenes sensibles cifradas (acceso autenticado)
    path('media-segura/<path:ruta>', servir_archivo_cifrado, name='servir_archivo_cifrado'),

    # Módulos del Sistema BOPS (Business Operations Platform Suite)
    path('configuracion/', include('core.urls_configuracion')),

    # Aplicación Principal: Administración y Finanzas
    path('administracion-finanzas/', include('apps.administracion_finanzas.urls')),

    # Gerencia de Operaciones y Cadena de Suministro
    path('operaciones/', include('apps.operaciones.urls')),

    # Sub-aplicaciones Canónicas y Alias Retrocompatibles
    path('personas/', include('apps.administracion_finanzas.personas.urls')),
    path('reclutamiento/', include('apps.administracion_finanzas.personas.urls')),
    path('rrhh/', include('apps.administracion_finanzas.rrhh.urls')),
    path('dotacion/', include('apps.administracion_finanzas.rrhh.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += staticfiles_urlpatterns()
