from django.db import migrations, models


def recuperar_fecha_finiquito_previo(apps, schema_editor):
    """
    Las recontrataciones ya registradas perdieron la fecha del finiquito que
    cerraron. Se recupera desde la participacion de temporada del candidato,
    que si conserva su fecha de termino: se toma la ultima anterior o igual al
    dia de la recontratacion. Si no hay una fecha real, se deja vacia (no se
    inventa una fecha que pueda inflar los finiquitos de algun mes).
    """
    from apps.administracion_finanzas.rrhh.rut import rut_variantes

    HistorialEstado = apps.get_model('dotacion', 'HistorialEstado')
    ParticipacionTemporada = apps.get_model('reclutamiento', 'ParticipacionTemporada')

    recontrataciones = HistorialEstado.objects.filter(
        estado_anterior='FINIQUITADO',
        estado_nuevo='VIGENTE',
        motivo__startswith='Recontrataci',
        fecha_termino_previa__isnull=True,
    ).order_by('colaborador_id', 'fecha')
    # Un mismo finiquito no puede cerrar dos recontrataciones: si la fecha ya
    # se uso para esa persona, la recontratacion siguiente queda sin fecha.
    usadas = set()
    for registro in recontrataciones.iterator():
        fecha = (
            ParticipacionTemporada.objects.filter(
                candidato__rut__in=list(rut_variantes(registro.colaborador_id)),
                fecha_termino__isnull=False,
                fecha_termino__lte=registro.fecha.date(),
            )
            .order_by('-fecha_termino')
            .values_list('fecha_termino', flat=True)
            .first()
        )
        if fecha and (registro.colaborador_id, fecha) not in usadas:
            usadas.add((registro.colaborador_id, fecha))
            HistorialEstado.objects.filter(pk=registro.pk).update(fecha_termino_previa=fecha)


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0047_alter_colaborador_isapre'),
        ('reclutamiento', '0072_requerido_real_solicitud'),
    ]

    operations = [
        migrations.AddField(
            model_name='historialestado',
            name='fecha_termino_previa',
            field=models.DateField(blank=True, help_text='Solo en recontrataciones: fecha de termino del contrato anterior.', null=True, verbose_name='Fecha del finiquito previo'),
        ),
        migrations.RunPython(recuperar_fecha_finiquito_previo, migrations.RunPython.noop),
    ]
