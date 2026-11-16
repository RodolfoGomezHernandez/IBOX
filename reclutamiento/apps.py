from django.apps import AppConfig


class ReclutamientoConfig(AppConfig):
    name = 'reclutamiento'

    def ready(self):
        import reclutamiento.signals
