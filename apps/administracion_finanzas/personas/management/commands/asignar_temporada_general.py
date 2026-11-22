"""
Comando de gestión Django para vincular masivamente solicitudes, colaboradores
y postulantes sin temporada a una temporada específica del ERP.

Uso:
    python manage.py asignar_temporada_general
    python manage.py asignar_temporada_general --temporada-id=9
    python manage.py asignar_temporada_general --temporada-nombre="TEMP. CEREZA"
    python manage.py asignar_temporada_general --dry-run
    python manage.py asignar_temporada_general --excluir-indefinidos
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.administracion_finanzas.personas.models import Temporada, SolicitudDotacion, Candidato, ParticipacionTemporada
from apps.administracion_finanzas.rrhh.models import Colaborador


class Command(BaseCommand):
    help = (
        'Asigna a una temporada objetivo todas las solicitudes de dotación, '
        'colaboradores y candidatos que actualmente carecen de temporada asociada.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--temporada-id',
            type=int,
            default=None,
            help='ID numérico de la temporada destino.'
        )
        parser.add_argument(
            '--temporada-nombre',
            type=str,
            default=None,
            help='Nombre o fragmento del nombre de la temporada destino.'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simula la ejecución sin realizar escrituras ni modificaciones en la base de datos.'
        )
        parser.add_argument(
            '--excluir-indefinidos',
            action='store_true',
            help='Omite la asignación de temporada a colaboradores con contrato INDEFINIDO.'
        )
        parser.add_argument(
            '--forzar-todos',
            action='store_true',
            help='Reasigna incluso registros que ya poseían una temporada previa (por defecto solo los no asignados).'
        )

    def handle(self, *args, **options):
        temporada_id = options.get('temporada_id')
        temporada_nombre = options.get('temporada_nombre')
        dry_run = options.get('dry_run', False)
        excluir_indefinidos = options.get('excluir_indefinidos', False)
        forzar_todos = options.get('forzar_todos', False)

        # 1. Determinar la temporada destino
        temporada = None
        if temporada_id:
            temporada = Temporada.objects.filter(id=temporada_id).first()
            if not temporada:
                raise CommandError(f'No se encontró ninguna temporada con ID {temporada_id}.')
        elif temporada_nombre:
            temporada = Temporada.objects.filter(nombre__icontains=temporada_nombre.strip()).first()
            if not temporada:
                raise CommandError(f'No se encontró ninguna temporada con nombre que contenga "{temporada_nombre}".')
        else:
            # Prioridad 1: Vigente por defecto
            temporada = Temporada.objects.filter(es_vigente_defecto=True).first()
            # Prioridad 2: En curso
            if not temporada:
                temporada = Temporada.objects.filter(estado='EN_CURSO').first()
            # Prioridad 3: Más reciente
            if not temporada:
                temporada = Temporada.objects.order_by('-fecha_inicio').first()

        if not temporada:
            raise CommandError('No existen temporadas registradas en el sistema. Cree una antes de ejecutar este comando.')

        self.stdout.write(self.style.MIGRATE_HEADING(
            f'=== ASIGNACIÓN MASIVA DE TEMPORADA: {temporada.nombre} (ID: {temporada.id}) ==='
        ))
        self.stdout.write(f'Estado: {temporada.estado} | Período: {temporada.fecha_inicio} al {temporada.fecha_fin}')
        if dry_run:
            self.stdout.write(self.style.WARNING('>>> MODO SIMULACIÓN ACTIVO (--dry-run). No se persistirán cambios.\n'))

        with transaction.atomic():
            # 1.5 Faenas operativas
            from apps.administracion_finanzas.rrhh.models import Faena
            faenas_qs = Faena.objects.all() if forzar_todos else Faena.objects.filter(temporada__isnull=True)
            total_faenas = faenas_qs.count()
            if not dry_run and total_faenas > 0:
                faenas_qs.update(temporada=temporada)
            self.stdout.write(
                f'• Faenas operativas vinculadas a la temporada: {total_faenas}'
            )

            # 2. Solicitudes de Dotación
            solicitudes_qs = SolicitudDotacion.objects.all() if forzar_todos else SolicitudDotacion.objects.filter(temporada__isnull=True)
            total_solicitudes = solicitudes_qs.count()

            if not dry_run and total_solicitudes > 0:
                solicitudes_qs.update(temporada=temporada)

            self.stdout.write(
                f'• Solicitudes de dotación vinculadas: {total_solicitudes}'
            )

            # 3. Colaboradores de Dotación
            colaboradores_qs = Colaborador.objects.all() if forzar_todos else Colaborador.objects.filter(temporada__isnull=True)
            if excluir_indefinidos:
                colaboradores_qs = colaboradores_qs.exclude(tipo_contrato__icontains='INDEFINIDO')

            total_colaboradores = colaboradores_qs.count()
            obra_faena_count = colaboradores_qs.filter(tipo_contrato__icontains='OBRA').count()
            indefinidos_count = colaboradores_qs.filter(tipo_contrato__icontains='INDEFINIDO').count()
            otros_count = total_colaboradores - (obra_faena_count + indefinidos_count)

            if not dry_run and total_colaboradores > 0:
                colaboradores_qs.update(temporada=temporada)

            self.stdout.write(
                f'• Colaboradores vinculados: {total_colaboradores} '
                f'(Obra o Faena: {obra_faena_count}, Indefinidos: {indefinidos_count}, Otros: {otros_count})'
            )

            # 4. Candidatos y Participaciones en Temporada
            # Seleccionar candidatos que no tengan participación en esta temporada
            candidatos_qs = Candidato.objects.exclude(
                participaciones_temporada__temporada=temporada
            ).select_related('canal_origen', 'solicitud_asociada')

            total_candidatos = candidatos_qs.count()
            participaciones_creadas = 0

            if not dry_run and total_candidatos > 0:
                lote_participaciones = []
                for candidato in candidatos_qs.iterator(chunk_size=1000):
                    # Determinar estado de proceso en la temporada
                    if candidato.estado in ['CONTRATADO', 'VIGENTE']:
                        estado_proc = 'CONTRATADO'
                    elif candidato.estado == 'FINIQUITADO':
                        estado_proc = 'FINIQUITADO'
                    else:
                        estado_proc = 'POSTULANTE'

                    canal_nombre = ''
                    if candidato.canal_origen:
                        canal_nombre = candidato.canal_origen.nombre
                    elif candidato.origen_postulacion:
                        canal_nombre = candidato.get_origen_postulacion_display() or candidato.origen_postulacion

                    solicitud_ref = candidato.solicitud_asociada

                    edad_val = None
                    if candidato.edad is not None and 0 <= candidato.edad <= 120:
                        edad_val = candidato.edad

                    lote_participaciones.append(ParticipacionTemporada(
                        candidato=candidato,
                        temporada=temporada,
                        solicitud=solicitud_ref,
                        origen_postulacion=candidato.origen_postulacion or 'WEB',
                        canal_origen=candidato.canal_origen,
                        estado_proceso=estado_proc,
                        fue_llamado=bool(candidato.fue_llamado),
                        confirmo_asistencia=bool(candidato.confirmo_asistencia),
                        se_presento=bool(candidato.se_presento),
                        snapshot_comuna=(candidato.comuna or '')[:100],
                        snapshot_sexo=(candidato.sexo or '')[:20],
                        snapshot_edad_al_postular=edad_val,
                        snapshot_canal_nombre=(canal_nombre or '')[:100],
                    ))

                    if len(lote_participaciones) >= 500:
                        creados = ParticipacionTemporada.objects.bulk_create(
                            lote_participaciones,
                            batch_size=500,
                            ignore_conflicts=True
                        )
                        participaciones_creadas += len(creados)
                        lote_participaciones = []

                if lote_participaciones:
                    creados = ParticipacionTemporada.objects.bulk_create(
                        lote_participaciones,
                        batch_size=500,
                        ignore_conflicts=True
                    )
                    participaciones_creadas += len(creados)
            else:
                participaciones_creadas = total_candidatos

            self.stdout.write(
                f'• Participaciones de candidatos registradas en la temporada: {participaciones_creadas}'
            )

            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write(self.style.SUCCESS(
                    '\n[SIMULACIÓN FINALIZADA CON ÉXITO] No se realizaron escrituras permanentes.'
                ))
            else:
                self.stdout.write(self.style.SUCCESS(
                    f'\n[OPERACIÓN COMPLETADA] Todos los registros fueron vinculados exitosamente a "{temporada.nombre}".'
                ))
