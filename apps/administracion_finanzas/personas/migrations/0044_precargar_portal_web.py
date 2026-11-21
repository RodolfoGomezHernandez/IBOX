# Generated manually for data migration

from django.db import migrations


def precargar_portal_web(apps, schema_editor):
    OrigenInscripcionCatalogo = apps.get_model('reclutamiento', 'OrigenInscripcionCatalogo')
    OrigenInscripcionCatalogo.objects.get_or_create(
        nombre='PORTAL WEB',
        defaults={
            'descripcion': 'Postulación directa a través del portal web de reclutamiento.',
            'orden': 0,
            'activo': True,
        }
    )


def revertir_portal_web(apps, schema_editor):
    OrigenInscripcionCatalogo = apps.get_model('reclutamiento', 'OrigenInscripcionCatalogo')
    OrigenInscripcionCatalogo.objects.filter(nombre='PORTAL WEB').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0043_participaciontemporada_snapshot_canal_nombre_and_more'),
    ]

    operations = [
        migrations.RunPython(precargar_portal_web, reverse_code=revertir_portal_web),
    ]
