from django.db import migrations


class Migration(migrations.Migration):
    """
    `estado_ficha` era texto libre copiado de la columna 'Estado Ficha' del
    Excel. Nadie decidia nada con el: el ETL lo lee para derivar `estado` y
    `bloqueado`, y despues quedaba como un segundo estado que podia contradecir
    al real en pantalla. La trazabilidad que aportaba vive en HistorialEstado.

    La columna del Excel se sigue aceptando en la carga; solo deja de
    persistirse.
    """

    dependencies = [
        ('dotacion', '0021_eliminar_es_recomendable'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='colaborador',
            name='estado_ficha',
        ),
    ]
