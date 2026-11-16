"""
La sección es el mandante de toda solicitud.

- Todo cargo queda obligatoriamente enlazado a su sección (la 0051 ya enlazó
  los existentes y `SolicitudDotacion.save()` la crea si falta).
- La citación de WhatsApp vive solo en la sección: la configuración por cargo
  queda obsoleta (la 0051 copió a cada sección la más reciente completa).
"""

import django.db.models.deletion
from django.db import migrations, models


def verificar_cargos_enlazados(apps, schema_editor):
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    sueltos = SolicitudDotacion.objects.filter(solicitud_seccion__isnull=True).count()
    if sueltos:
        raise RuntimeError(
            f'Hay {sueltos} cargo(s) sin sección. Ejecuta la 0051 antes de hacer obligatoria la sección.'
        )


def borrar_citaciones_por_cargo(apps, schema_editor):
    ConfiguracionReclutamiento = apps.get_model('reclutamiento', 'ConfiguracionReclutamiento')
    ConfiguracionReclutamiento.objects.filter(solicitud_seccion__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0052_quitar_token_postulacion_solicitud'),
    ]

    operations = [
        migrations.RunPython(verificar_cargos_enlazados, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='solicituddotacion',
            name='solicitud_seccion',
            field=models.ForeignKey(blank=True, on_delete=django.db.models.deletion.PROTECT, related_name='cargos', to='reclutamiento.solicitudseccion', verbose_name='Solicitud de Sección'),
        ),
        migrations.RunPython(borrar_citaciones_por_cargo, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='configuracionreclutamiento',
            name='solicitud',
        ),
    ]
