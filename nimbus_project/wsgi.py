"""
Configuración WSGI para el proyecto Nimbus.
"""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nimbus_project.settings.production')

application = get_wsgi_application()
