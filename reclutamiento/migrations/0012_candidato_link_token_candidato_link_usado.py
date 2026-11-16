import uuid
from django.db import migrations, models


def gen_uuid(apps, schema_editor):
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    for row in Candidato.objects.all():
        row.link_token = uuid.uuid4()
        row.save(update_fields=['link_token'])


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0011_candidato_asignado_a'),
    ]

    operations = [
        # Step 1: Add field WITHOUT unique constraint
        migrations.AddField(
            model_name='candidato',
            name='link_token',
            field=models.UUIDField(default=uuid.uuid4, editable=False, help_text='Token único para el enlace de subida de fotos'),
        ),
        # Step 2: Populate existing rows with unique UUIDs
        migrations.RunPython(gen_uuid, migrations.RunPython.noop),
        # Step 3: Now add the unique constraint
        migrations.AlterField(
            model_name='candidato',
            name='link_token',
            field=models.UUIDField(default=uuid.uuid4, editable=False, help_text='Token único para el enlace de subida de fotos', unique=True),
        ),
        # Step 4: Add link_usado field
        migrations.AddField(
            model_name='candidato',
            name='link_usado',
            field=models.BooleanField(default=False, help_text='Se marca True cuando el candidato ya usó su enlace'),
        ),
    ]
