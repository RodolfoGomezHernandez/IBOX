"""
Configuración ASGI para el proyecto BOPS.
"""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bops_project.settings.production')

application = get_asgi_application()
