import django.db.models.deletion
from django.db import migrations, models


def migrar_citaciones_a_cargos(apps, schema_editor):
    ConfiguracionReclutamiento = apps.get_model('reclutamiento', 'ConfiguracionReclutamiento')
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')

    for cfg in ConfiguracionReclutamiento.objects.filter(solicitud_seccion__isnull=False):
        cargos = list(SolicitudDotacion.objects.filter(solicitud_seccion_id=cfg.solicitud_seccion_id).order_by('id'))
        if not cargos:
            continue
        primer_cargo = cargos[0]
        cfg.solicitud = primer_cargo
        cfg.save()

        for cargo in cargos[1:]:
            if not ConfiguracionReclutamiento.objects.filter(solicitud=cargo).exists():
                ConfiguracionReclutamiento.objects.create(
                    solicitud=cargo,
                    mensaje_whatsapp=cfg.mensaje_whatsapp,
                    fecha_citacion=cfg.fecha_citacion,
                    hora_citacion=cfg.hora_citacion,
                    lugar_citacion=cfg.lugar_citacion,
                    archivo_recorrido=cfg.archivo_recorrido.name if cfg.archivo_recorrido else None,
                )


def revertir_citaciones_a_seccion(apps, schema_editor):
    ConfiguracionReclutamiento = apps.get_model('reclutamiento', 'ConfiguracionReclutamiento')
    for cfg in ConfiguracionReclutamiento.objects.filter(solicitud__isnull=False):
        if cfg.solicitud and cfg.solicitud.solicitud_seccion_id:
            cfg.solicitud_seccion_id = cfg.solicitud.solicitud_seccion_id
            cfg.save()


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0056_migrar_vista_rut_a_rut_o_vista'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracionreclutamiento',
            name='solicitud',
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='configuracion_whatsapp',
                to='reclutamiento.solicituddotacion',
                verbose_name='Cargo / Solicitud de Dotación',
            ),
        ),
        migrations.RunPython(migrar_citaciones_a_cargos, revertir_citaciones_a_seccion),
        migrations.RemoveField(
            model_name='configuracionreclutamiento',
            name='solicitud_seccion',
        ),
    ]
