from django.core.management.base import BaseCommand
from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.rrhh.services import enriquecer_colaborador_desde_candidato


class Command(BaseCommand):
    help = 'Sincroniza y enriquece las fichas de Colaborador con datos existentes en Reclutamiento (Candidato).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--rut',
            type=str,
            help='Sincronizar solo un RUT específico.',
        )

    def handle(self, *args, **options):
        rut_especifico = options.get('rut')

        if rut_especifico:
            colaboradores = Colaborador.objects.filter(rut=rut_especifico)
        else:
            colaboradores = Colaborador.objects.all().order_by('created_at')

        total = colaboradores.count()
        self.stdout.write(self.style.NOTICE(f'Iniciando sincronización de {total} colaboradores...'))

        actualizados = 0
        sin_cambios = 0

        for colab in colaboradores.iterator():
            modificado = enriquecer_colaborador_desde_candidato(colab, guardar=True)
            if modificado:
                actualizados += 1
                self.stdout.write(self.style.SUCCESS(f'[ACTUALIZADO] {colab.rut} - {colab.nombre_completo}'))
            else:
                sin_cambios += 1

        self.stdout.write(self.style.SUCCESS(
            f'Sincronización completada exitosamente. Total: {total}, Actualizados/Enriquecidos: {actualizados}, Sin cambios: {sin_cambios}.'
        ))
