from django.urls import path

from .views import (
    abrir_temporada_view,
    cambiar_estado_temporada_view,
    temporadas_index_view,
)

app_name = 'operaciones_temporadas'

urlpatterns = [
    path('', temporadas_index_view, name='index'),
    path('abrir/', abrir_temporada_view, name='abrir'),
    path('<int:temporada_id>/estado/', cambiar_estado_temporada_view, name='cambiar_estado'),
]
