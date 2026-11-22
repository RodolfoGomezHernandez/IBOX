# Generated manually for data migration

from django.db import migrations


def precargar_origenes(apps, schema_editor):
    OrigenInscripcionCatalogo = apps.get_model('reclutamiento', 'OrigenInscripcionCatalogo')
    
    origenes_iniciales = [
        {'nombre': 'FERIA LABORAL', 'descripcion': 'Captación presencial en ferias laborales y eventos de empleo.', 'orden': 1},
        {'nombre': 'CONTROL DE ACCESO', 'descripcion': 'Inscripción presencial en control de acceso / portería.', 'orden': 2},
        {'nombre': 'REFERIDO', 'descripcion': 'Postulante recomendado o referido internamente.', 'orden': 3},
    ]
    
    for item in origenes_iniciales:
        OrigenInscripcionCatalogo.objects.get_or_create(
            nombre=item['nombre'],
            defaults={
                'descripcion': item['descripcion'],
                'orden': item['orden'],
                'activo': True,
            }
        )


def revertir_origenes(apps, schema_editor):
    OrigenInscripcionCatalogo = apps.get_model('reclutamiento', 'OrigenInscripcionCatalogo')
    OrigenInscripcionCatalogo.objects.filter(
        nombre__in=['FERIA LABORAL', 'CONTROL DE ACCESO', 'REFERIDO']
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0036_origeninscripcioncatalogo_candidato_canal_origen'),
    ]

    operations = [
        migrations.RunPython(precargar_origenes, reverse_code=revertir_origenes),
    ]
