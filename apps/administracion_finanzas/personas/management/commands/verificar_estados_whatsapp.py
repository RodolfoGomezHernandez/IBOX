from django.core.management.base import BaseCommand

from apps.administracion_finanzas.personas.models import Candidato
from apps.administracion_finanzas.personas.views import consultar_estado_twilio


class Command(BaseCommand):
    help = (
        "Consulta en Twilio el estado real de entrega de las citaciones ya enviadas "
        "y actualiza mensaje_recibido cuando el estado es DELIVERED o READ. "
        "Pensado para correr periódicamente (cron/Task Scheduler)."
    )

    def handle(self, *args, **options):
        candidatos = Candidato.objects.exclude(twilio_message_sid='').exclude(whatsapp_status='READ')
        total = candidatos.count()
        actualizados = 0
        sin_respuesta = 0
        fallidos = 0

        for candidato in candidatos:
            info = consultar_estado_twilio(candidato.twilio_message_sid)
            if not info:
                sin_respuesta += 1
                continue

            estado = (info.get('status') or '').upper()
            motivo = info.get('motivo') or ''
            recibido = estado in ('DELIVERED', 'READ')

            if estado in ('FAILED', 'UNDELIVERED'):
                fallidos += 1
                self.stdout.write(self.style.WARNING(
                    f"  #{candidato.id} {candidato.nombre_completo or candidato.rut}: {estado} {motivo}"
                ))

            if estado != candidato.whatsapp_status or recibido != candidato.mensaje_recibido:
                candidato.whatsapp_status = estado
                candidato.mensaje_recibido = recibido
                candidato.save(update_fields=['whatsapp_status', 'mensaje_recibido'])
                actualizados += 1
                self.stdout.write(f"  #{candidato.id} {candidato.nombre_completo or candidato.rut}: {estado}")

        self.stdout.write(self.style.SUCCESS(
            f"Revisados: {total} | Actualizados: {actualizados} | "
            f"No entregados: {fallidos} | Sin respuesta de Twilio: {sin_respuesta}"
        ))
