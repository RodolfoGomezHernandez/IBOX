from django.apps import AppConfig


class ComprasConfig(AppConfig):
    """Sub-aplicación de Compras, Proveedores, Requisiciones y Recepción en Bodega."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones.compras'
    label = 'compras'
    verbose_name = 'Operaciones - Compras y Abastecimiento'
