from django.apps import AppConfig


class FaenasConfig(AppConfig):
    """Sub-aplicación de Faenas, Plantas de Packing y Cuadrillas."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones.faenas'
    label = 'faenas'
    verbose_name = 'Operaciones - Faenas y Cuadrillas'
