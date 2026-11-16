"""
Configuración ASGI para el proyecto Nimbus.
"""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nimbus_project.settings.production')

application = get_asgi_application()
