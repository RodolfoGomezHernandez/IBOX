from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0010_colaborador_foto'),
    ]

    operations = [
        migrations.AddField(
            model_name='perfilcargo',
            name='origen',
            field=models.CharField(
                choices=[('MANUAL', 'Manual'), ('CARGA_MASIVA', 'Carga masiva')],
                db_index=True,
                default='MANUAL',
                max_length=20,
            ),
        ),
    ]
