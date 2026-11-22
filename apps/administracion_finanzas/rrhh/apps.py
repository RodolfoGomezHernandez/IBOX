from django.apps import AppConfig


class RRHHConfig(AppConfig):
    """
    Sub-aplicación RRHH (Dotación, Colaboradores y Estructura Organizacional).
    Integra la gestión de personas activas y contratos bajo Administración y Finanzas.
    """
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.administracion_finanzas.rrhh'
    label = 'dotacion'  # Preserva compatibilidad con tablas de BD, migraciones históricas y permisos
    verbose_name = 'Recursos Humanos (Dotación)'

    def ready(self):
        try:
            import apps.administracion_finanzas.rrhh.receivers  # noqa: F401
        except ImportError:
            try:
                import apps.administracion_finanzas.rrhh.receivers  # noqa: F401
            except ImportError:
                pass


# Alias para retrocompatibilidad
DotacionConfig = RRHHConfig
