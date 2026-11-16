from django.urls import path
from core import views_configuracion

urlpatterns = [
    path('auditoria/', views_configuracion.configuracion_auditoria_view, name='configuracion_auditoria'),
    path('permisos/', views_configuracion.configuracion_permisos_view, name='configuracion_permisos'),
    path('permisos/api/crear-usuario/', views_configuracion.api_crear_usuario_rapido, name='configuracion_api_crear_usuario_rapido'),
    path('permisos/api/buscar-colaborador/', views_configuracion.api_buscar_colaborador_usuario, name='configuracion_api_buscar_colaborador'),
    path('organizacion/', views_configuracion.configuracion_organizacion_view, name='configuracion_organizacion'),
    path('temporadas/', views_configuracion.configuracion_temporadas_view, name='configuracion_temporadas'),
    path('temporadas/api/kpis/', views_configuracion.api_datos_kpis_temporada, name='configuracion_api_datos_kpis_temporada'),
    path('temporadas/api/anonimizar/', views_configuracion.api_anonimizar_postulantes_legal, name='configuracion_api_anonimizar_postulantes_legal'),
    path('ornamentacion/', views_configuracion.configuracion_ornamentacion_view, name='configuracion_ornamentacion'),
]
