from django.apps import AppConfig


class ProduccionConfig(AppConfig):
    """Sub-aplicación de Producción y Partes Diarios orientada a Planta de Packing."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones.produccion'
    label = 'produccion'
    verbose_name = 'Operaciones - Producción Packing'
