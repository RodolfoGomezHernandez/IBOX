# Generated manually for data normalization

from django.db import migrations


def normalizar_canales_captacion(apps, schema_editor):
    OrigenInscripcionCatalogo = apps.get_model('reclutamiento', 'OrigenInscripcionCatalogo')
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    ParticipacionTemporada = apps.get_model('reclutamiento', 'ParticipacionTemporada')

    # 0. Sanear referencias foráneas huérfanas en ParticipacionTemporada
    valid_catalogo_ids = set(OrigenInscripcionCatalogo.objects.values_list('id', flat=True))
    ParticipacionTemporada.objects.exclude(canal_origen_id__isnull=True).exclude(
        canal_origen_id__in=valid_catalogo_ids
    ).update(canal_origen=None)

    # 1. Asegurar catálogo de orígenes respetando los existentes y agregando LLAMADO TELEFONICO
    control_acceso, _ = OrigenInscripcionCatalogo.objects.get_or_create(
        nombre='CONTROL DE ACCESO',
        defaults={
            'descripcion': 'Inscripción presencial en control de acceso / portería.',
            'activo': True,
            'orden': 1,
        }
    )
    solicitud_ingreso, _ = OrigenInscripcionCatalogo.objects.get_or_create(
        nombre='SOLICITUD DE INGRESO',
        defaults={
            'descripcion': 'Postulación presencial mediante solicitud o ficha física de ingreso.',
            'activo': True,
            'orden': 2,
        }
    )
    # Se respeta y asegura REFERIDO en el catálogo
    OrigenInscripcionCatalogo.objects.get_or_create(
        nombre='REFERIDO',
        defaults={
            'descripcion': 'Postulante recomendado o referido internamente.',
            'activo': True,
            'orden': 3,
        }
    )
    # Nuevo canal solicitado: LLAMADO TELEFONICO
    OrigenInscripcionCatalogo.objects.get_or_create(
        nombre='LLAMADO TELEFONICO',
        defaults={
            'descripcion': 'Captación o postulación mediante llamado o contacto telefónico.',
            'activo': True,
            'orden': 4,
        }
    )

    # 2. Reclasificar postulantes que estaban en REFERIDO hacia SOLICITUD DE INGRESO
    Candidato.objects.filter(canal_origen__nombre='REFERIDO').update(
        canal_origen=solicitud_ingreso
    )
    ParticipacionTemporada.objects.filter(canal_origen__nombre='REFERIDO').update(
        canal_origen=solicitud_ingreso,
        snapshot_canal_nombre=solicitud_ingreso.nombre
    )

    # 3. Normalizar ingresos manuales sin canal hacia CONTROL DE ACCESO
    Candidato.objects.filter(
        origen_postulacion='MANUAL',
        canal_origen__isnull=True
    ).update(
        canal_origen=control_acceso
    )
    ParticipacionTemporada.objects.filter(
        origen_postulacion='MANUAL',
        canal_origen__isnull=True
    ).update(
        canal_origen=control_acceso,
        snapshot_canal_nombre=control_acceso.nombre
    )

    # 4. Normalizar cargas masivas (Excel) hacia Ex Colaborador (FINIQUITADO)
    Candidato.objects.filter(
        origen_postulacion='MASIVA',
        canal_origen__isnull=True
    ).update(
        origen_postulacion='FINIQUITADO',
        estado_ficha='FINIQUITADO'
    )
    ParticipacionTemporada.objects.filter(
        origen_postulacion='MASIVA',
        canal_origen__isnull=True
    ).update(
        origen_postulacion='FINIQUITADO'
    )

    # 5. Normalizar cargas por RUTs hacia Ex Colaborador (FINIQUITADO)
    Candidato.objects.filter(
        origen_postulacion='RUTS',
        canal_origen__isnull=True
    ).update(
        origen_postulacion='FINIQUITADO',
        estado_ficha='FINIQUITADO'
    )
    ParticipacionTemporada.objects.filter(
        origen_postulacion='RUTS',
        canal_origen__isnull=True
    ).update(
        origen_postulacion='FINIQUITADO'
    )


def revertir_normalizacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0045_imagenfondoportal_alter_candidato_estado_ficha'),
    ]

    operations = [
        migrations.RunPython(normalizar_canales_captacion, reverse_code=revertir_normalizacion),
    ]
