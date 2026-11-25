from django.urls import path

from . import views

urlpatterns = [
    path('', views.asistencia_index, name='asistencia_index'),
    path('biometria/', views.asistencia_biometria_local, name='asistencia_biometria_local'),
    path('incidencias/', views.asistencia_incidencias, name='asistencia_incidencias'),
    path('cierre-mensual/', views.asistencia_cierre_mensual, name='asistencia_cierre_mensual'),
    path('cierre-mensual/exportar/', views.asistencia_cierre_exportar_csv, name='asistencia_cierre_exportar_csv'),
]
