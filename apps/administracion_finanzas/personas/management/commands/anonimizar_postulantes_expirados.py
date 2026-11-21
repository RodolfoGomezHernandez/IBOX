import logging
from django.core.management.base import BaseCommand
from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.personas.servicios import anonimizar_postulantes_no_contratados

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Cumplimiento Ley N° 21.719 (Protección de Datos Personales): "
        "Anonimiza y disocia de forma irreversible a los postulantes no contratados "
        "cuyo plazo legal de conservación ha expirado, preservando intactos los KPIs y "
        "métricas estadísticas históricas."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dias',
            type=int,
            default=None,
            help='Sobreescribir los días de retención legal (por defecto usa el valor configurado en el sistema).'
        )
        parser.add_argument(
            '--temporada-id',
            type=int,
            default=None,
            help='Acotar la anonimización a postulantes de una temporada específica.'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecutar en modo simulación: muestra la cantidad de fichas y fotos a purgar sin alterar datos.'
        )

    def handle(self, *args, **options):
        dias = options.get('dias')
        temporada_id = options.get('temporada_id')
        dry_run = options.get('dry_run', False)

        temporada = None
        if temporada_id:
            try:
                temporada = Temporada.objects.get(id=temporada_id)
                self.stdout.write(f"Filtrando por temporada: {temporada.nombre}")
            except Temporada.DoesNotExist:
                self.stderr.write(self.style.ERROR(f"No existe la temporada con ID {temporada_id}"))
                return

        modo_str = "[MODO SIMULACIÓN / DRY-RUN]" if dry_run else "[EJECUCIÓN REAL]"
        self.stdout.write(self.style.NOTICE(f"{modo_str} Iniciando proceso de anonimización legal Ley N° 21.719..."))

        resultado = anonimizar_postulantes_no_contratados(
            dias_antiguedad=dias,
            temporada=temporada,
            dry_run=dry_run,
        )

        if dry_run:
            self.stdout.write(self.style.WARNING(
                f"Simulación completada con éxito:\n"
                f"- Postulantes no contratados identificados para purga: {resultado['total_elegibles']}\n"
                f"- Días de retención aplicados: {resultado['dias_retencion']} días\n"
                f"- Fecha límite de corte: {resultado['fecha_limite']}\n"
                f"- No se realizaron modificaciones en la base de datos ni en el disco."
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Proceso finalizado correctamente:\n"
                f"- Fichas anonimizadas y disociadas: {resultado['total_anonimizados']}\n"
                f"- Archivos de imágenes/cédulas eliminados del servidor: {resultado['archivos_eliminados']}\n"
                f"- Días de retención aplicados: {resultado['dias_retencion']} días\n"
                f"- Los KPIs históricos y dashboards de temporadas se mantienen 100% íntegros."
            ))
