from django.urls import include, path

from .views import operaciones_hub_view

app_name = 'operaciones'

urlpatterns = [
    path('', operaciones_hub_view, name='hub'),
    path('temporadas/', include('apps.operaciones.temporadas.urls')),
    path('faenas/', include('apps.operaciones.faenas.urls')),
    path('inventario/', include('apps.operaciones.inventario.urls')),
    path('compras/', include('apps.operaciones.compras.urls')),
    path('produccion/', include('apps.operaciones.produccion.urls')),
]
