from django.core.management.base import BaseCommand

from apps.administracion_finanzas.personas.charlas import enviar_correos_citacion_pendientes, limite_correos_diario


class Command(BaseCommand):
    help = (
        'Reintenta los correos de confirmación de citación que no salieron por '
        'el tope diario o por un error SMTP, respetando el tope del día. '
        'Pensado para ejecutarse por cron cada mañana.'
    )

    def handle(self, *args, **options):
        enviados, restantes = enviar_correos_citacion_pendientes()
        self.stdout.write(
            f'Correos de citación reenviados: {enviados}. '
            f'Pendientes para otro día: {restantes}. Tope diario: {limite_correos_diario()}.'
        )
