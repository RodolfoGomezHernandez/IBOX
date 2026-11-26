from django.apps import AppConfig


class InventarioConfig(AppConfig):
    """Sub-aplicación de Bodegas, Existencias, Kardex PMP y Control de EPP."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones.inventario'
    label = 'inventario'
    verbose_name = 'Operaciones - Inventario y Bodegas'
