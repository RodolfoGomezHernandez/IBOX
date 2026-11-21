from django.db import migrations


def normalizar_estado_candidato(apps, schema_editor):
    """
    Devuelve a su clasificación real las fichas que quedaron con
    estado_ficha='CANDIDATO' al reincorporar a un descartado.

    Con ese valor, al cerrarse la solicitud la persona volvía a la Base
    General sin aparecer en Postulantes Nuevos ni en Ex Colaboradores.
    Mismo criterio que `Candidato.es_ex_colaborador`.
    """
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    for ficha in Candidato.objects.filter(estado_ficha__iexact='CANDIDATO').only(
        'id', 'cantidad_temporadas', 'origen_postulacion'
    ):
        es_ex = (ficha.cantidad_temporadas or 0) > 0 or ficha.origen_postulacion == 'FINIQUITADO'
        Candidato.objects.filter(pk=ficha.pk).update(
            estado_ficha='FINIQUITADO' if es_ex else 'POSTULANTE'
        )


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0068_agregar_banco_mercado_pago'),
    ]

    operations = [
        migrations.RunPython(normalizar_estado_candidato, migrations.RunPython.noop),
    ]
