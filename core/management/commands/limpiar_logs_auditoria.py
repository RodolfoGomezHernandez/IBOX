from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from core.models import LoginLog, ActivityLog, PageVisitLog


def ejecutar_limpieza_logs(dias=60):
    """
    Elimina registros de auditoría más antiguos de la cantidad de días indicada.
    Retorna un diccionario con los conteos de registros purgados.
    """
    cutoff = timezone.now() - timedelta(days=dias)
    login_deleted, _ = LoginLog.objects.filter(timestamp__lt=cutoff).delete()
    activity_deleted, _ = ActivityLog.objects.filter(timestamp__lt=cutoff).delete()
    page_deleted, _ = PageVisitLog.objects.filter(timestamp__lt=cutoff).delete()
    return {
        'login': login_deleted,
        'activity': activity_deleted,
        'page': page_deleted,
        'total': login_deleted + activity_deleted + page_deleted,
        'cutoff': cutoff
    }


class Command(BaseCommand):
    help = 'Elimina registros de auditoría (logins, navegación y actividad) más antiguos de 60 días (o los días especificados).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dias',
            type=int,
            default=60,
            help='Número de días de retención (por defecto 60 días / 2 meses)'
        )

    def handle(self, *args, **options):
        dias = options['dias']
        resultado = ejecutar_limpieza_logs(dias=dias)
        self.stdout.write(
            self.style.SUCCESS(
                f"Limpieza completada: Se eliminaron {resultado['total']} registros anteriores a {resultado['cutoff'].strftime('%d/%m/%Y %H:%M')}.\n"
                f"- Conexiones: {resultado['login']}\n"
                f"- Actividades BD: {resultado['activity']}\n"
                f"- Navegación: {resultado['page']}"
            )
        )
