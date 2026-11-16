from django.urls import path, re_path
from .views_pwa import pwa_serve_view

urlpatterns = [
    path('', pwa_serve_view, name='pwa_index'),
    re_path(r'^(?P<path>.*)$', pwa_serve_view, name='pwa_assets'),
]
