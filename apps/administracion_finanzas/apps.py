from django.apps import AppConfig


class AdministracionFinanzasConfig(AppConfig):
    """
    Configuración de la aplicación principal Administración y Finanzas.
    """
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.administracion_finanzas'
    verbose_name = 'Administración y Finanzas'
