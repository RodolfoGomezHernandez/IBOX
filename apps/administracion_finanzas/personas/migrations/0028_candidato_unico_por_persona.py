"""
Aplica la restricción de una ficha por persona, ya con los duplicados fuera.

Va separada de 0027 a propósito. En PostgreSQL, las eliminaciones que hace la
consolidación dejan verificaciones de llave foránea diferidas pendientes sobre
`reclutamiento_candidato`, y mientras existan la base rechaza cualquier
ALTER TABLE sobre ella:

    cannot ALTER TABLE "reclutamiento_candidato" because it has pending trigger events

Esas verificaciones se descargan al cerrar la transacción. Como Django le da su
propia transacción a cada migración, basta con que la restricción se aplique en
la siguiente para que el ALTER encuentre la tabla limpia.

No juntar estas dos migraciones: en SQLite el problema no se manifiesta, así
que la suite de tests no lo detecta y solo aparece al desplegar.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0027_foto_solicitud_y_ficha_unica'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='candidato',
            constraint=models.UniqueConstraint(
                fields=('rut',), name='candidato_unico_por_persona'
            ),
        ),
    ]
