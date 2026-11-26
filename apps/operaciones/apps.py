from django.apps import AppConfig


class OperacionesConfig(AppConfig):
    """Macro-aplicación de la Gerencia de Operaciones y Cadena de Suministro."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones'
    label = 'operaciones'
    verbose_name = 'Gerencia de Operaciones'
