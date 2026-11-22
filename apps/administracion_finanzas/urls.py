from django.urls import include, path

app_name = 'administracion_finanzas'

urlpatterns = [
    # Sub-aplicación Personas (Reclutamiento y Selección)
    path('personas/', include('apps.administracion_finanzas.personas.urls')),
    
    # Sub-aplicación RRHH (Dotación y Colaboradores)
    path('rrhh/', include('apps.administracion_finanzas.rrhh.urls')),
]
