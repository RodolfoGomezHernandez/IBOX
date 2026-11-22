from django.apps import AppConfig


class PersonasConfig(AppConfig):
    """
    Sub-aplicación Personas (Reclutamiento, Selección y Captación de Candidatos).
    Integra la lógica de reclutamiento bajo la aplicación principal Administración y Finanzas.
    """
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.administracion_finanzas.personas'
    label = 'reclutamiento'  # Preserva compatibilidad con tablas de BD, migraciones históricas y permisos
    verbose_name = 'Personas (Reclutamiento)'

    def ready(self):
        try:
            import apps.administracion_finanzas.personas.signals  # noqa: F401
        except ImportError:
            pass


# Alias para retrocompatibilidad
ReclutamientoConfig = PersonasConfig
