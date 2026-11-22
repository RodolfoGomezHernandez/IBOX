from django.core.management.base import BaseCommand
from django.db import transaction
from apps.administracion_finanzas.personas.models import Candidato, OrigenInscripcionCatalogo, ParticipacionTemporada


class Command(BaseCommand):
    help = "Normaliza los canales y puntos de captación de postulantes según el modelo de negocio."

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta la normalización en modo simulación sin modificar la base de datos.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        self.stdout.write(self.style.MIGRATE_HEADING("=== NORMALIZACIÓN DE CANALES Y PUNTOS DE CAPTACIÓN ==="))
        if dry_run:
            self.stdout.write(self.style.WARNING("Modo SIMULACIÓN (--dry-run) activado. No se aplicarán cambios permanentes."))

        with transaction.atomic():
            # 0. Sanear referencias foráneas huérfanas en ParticipacionTemporada
            valid_catalogo_ids = set(OrigenInscripcionCatalogo.objects.values_list('id', flat=True))
            huerfanas = ParticipacionTemporada.objects.exclude(canal_origen_id__isnull=True).exclude(
                canal_origen_id__in=valid_catalogo_ids
            ).count()
            if huerfanas:
                ParticipacionTemporada.objects.exclude(canal_origen_id__isnull=True).exclude(
                    canal_origen_id__in=valid_catalogo_ids
                ).update(canal_origen=None)
                self.stdout.write(f"  • Saneadas {huerfanas} referencias huérfanas en ParticipacionTemporada.")

            # 1. Catálogo base
            control_acceso, _ = OrigenInscripcionCatalogo.objects.get_or_create(
                nombre='CONTROL DE ACCESO',
                defaults={'descripcion': 'Inscripción presencial en control de acceso / portería.', 'activo': True, 'orden': 1}
            )
            solicitud_ingreso, _ = OrigenInscripcionCatalogo.objects.get_or_create(
                nombre='SOLICITUD DE INGRESO',
                defaults={'descripcion': 'Postulación presencial mediante solicitud o ficha física de ingreso.', 'activo': True, 'orden': 2}
            )
            OrigenInscripcionCatalogo.objects.get_or_create(
                nombre='REFERIDO',
                defaults={'descripcion': 'Postulante recomendado o referido internamente.', 'activo': True, 'orden': 3}
            )
            OrigenInscripcionCatalogo.objects.get_or_create(
                nombre='LLAMADO TELEFONICO',
                defaults={'descripcion': 'Captación o postulación mediante llamado o contacto telefónico.', 'activo': True, 'orden': 4}
            )

            # 2. Reclasificar REFERIDO hacia SOLICITUD DE INGRESO
            c_ref = Candidato.objects.filter(canal_origen__nombre='REFERIDO').count()
            Candidato.objects.filter(canal_origen__nombre='REFERIDO').update(canal_origen=solicitud_ingreso)
            ParticipacionTemporada.objects.filter(canal_origen__nombre='REFERIDO').update(
                canal_origen=solicitud_ingreso,
                snapshot_canal_nombre=solicitud_ingreso.nombre
            )
            self.stdout.write(f"  • Reclasificados {c_ref} postulantes de REFERIDO -> SOLICITUD DE INGRESO.")

            # 3. Normalizar MANUAL hacia CONTROL DE ACCESO
            c_man = Candidato.objects.filter(origen_postulacion='MANUAL', canal_origen__isnull=True).count()
            Candidato.objects.filter(origen_postulacion='MANUAL', canal_origen__isnull=True).update(
                canal_origen=control_acceso
            )
            ParticipacionTemporada.objects.filter(origen_postulacion='MANUAL', canal_origen__isnull=True).update(
                canal_origen=control_acceso,
                snapshot_canal_nombre=control_acceso.nombre
            )
            self.stdout.write(f"  • Normalizados {c_man} postulantes de INGRESO MANUAL -> CONTROL DE ACCESO.")

            # 4. Normalizar MASIVA (Excel) hacia Ex Colaborador
            c_mas = Candidato.objects.filter(origen_postulacion='MASIVA', canal_origen__isnull=True).count()
            Candidato.objects.filter(origen_postulacion='MASIVA', canal_origen__isnull=True).update(
                origen_postulacion='FINIQUITADO',
                estado_ficha='FINIQUITADO'
            )
            ParticipacionTemporada.objects.filter(origen_postulacion='MASIVA', canal_origen__isnull=True).update(
                origen_postulacion='FINIQUITADO'
            )
            self.stdout.write(f"  • Normalizados {c_mas} postulantes de CARGA MASIVA EXCEL -> EX COLABORADOR.")

            # 5. Normalizar RUTS hacia Ex Colaborador
            c_rut = Candidato.objects.filter(origen_postulacion='RUTS', canal_origen__isnull=True).count()
            Candidato.objects.filter(origen_postulacion='RUTS', canal_origen__isnull=True).update(
                origen_postulacion='FINIQUITADO',
                estado_ficha='FINIQUITADO'
            )
            ParticipacionTemporada.objects.filter(origen_postulacion='RUTS', canal_origen__isnull=True).update(
                origen_postulacion='FINIQUITADO'
            )
            self.stdout.write(f"  • Normalizados {c_rut} postulantes de CARGA POR RUTS -> EX COLABORADOR.")

            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write(self.style.SUCCESS("\n[OK] Simulación finalizada. No se alteró ningún registro."))
            else:
                self.stdout.write(self.style.SUCCESS("\n[OK] Normalización aplicada exitosamente en base de datos."))
