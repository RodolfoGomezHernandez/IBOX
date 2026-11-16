"""
Agrupa las solicitudes existentes (una por cargo) bajo su sección mandante.

Cada grupo (temporada, faena, área, sección, activa/cerrada) se convierte en
una `SolicitudSeccion`. La faena forma parte de la llave porque la sección le
impone su faena a todos sus cargos al editarse: juntar cargos de faenas
distintas haría que una edición posterior los reescribiera.

Los cargos conservan sus propios datos tal cual; la migración no propaga nada
desde la sección, solo los enlaza.
"""
from django.db import migrations

ACTIVOS = ('ABIERTA', 'PENDIENTE')
CAMPOS_CITACION = ('fecha_citacion', 'hora_citacion', 'lugar_citacion')


def poblar_secciones(apps, schema_editor):
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    SolicitudSeccion = apps.get_model('reclutamiento', 'SolicitudSeccion')
    ConfiguracionReclutamiento = apps.get_model('reclutamiento', 'ConfiguracionReclutamiento')
    Candidato = apps.get_model('reclutamiento', 'Candidato')

    grupos = {}
    for cargo in SolicitudDotacion.objects.filter(solicitud_seccion__isnull=True).order_by('fecha_creacion', 'id'):
        llave = (
            cargo.temporada_id,
            cargo.faena_id,
            (cargo.area or '').strip(),
            (cargo.seccion or '').strip() or None,
            cargo.estado in ACTIVOS,
        )
        grupos.setdefault(llave, []).append(cargo)

    for (temporada_id, faena_id, area, seccion, activa), cargos in grupos.items():
        reciente = cargos[-1]
        if activa:
            estado = 'ABIERTA' if any(c.estado == 'ABIERTA' for c in cargos) else 'PENDIENTE'
        else:
            estado = 'RECHAZADA' if all(c.estado == 'RECHAZADA' for c in cargos) else 'CERRADA'

        cerrados = [c for c in cargos if c.fecha_cierre]
        ultimo_cierre = max(cerrados, key=lambda c: c.fecha_cierre) if cerrados else None

        seccion_obj = SolicitudSeccion.objects.create(
            solicitante=reciente.solicitante or '',
            temporada_id=temporada_id,
            faena_id=faena_id,
            area=area,
            seccion=seccion,
            fecha_necesidad=min(c.fecha_necesidad for c in cargos),
            motivo=reciente.motivo or '',
            responsable_charla_id=reciente.responsable_charla_id,
            estado=estado,
            fecha_cierre=ultimo_cierre.fecha_cierre if (ultimo_cierre and not activa) else None,
            cerrado_por_id=ultimo_cierre.cerrado_por_id if (ultimo_cierre and not activa) else None,
        )
        # auto_now_add no deja fijar la fecha al crear: la sección nace cuando
        # nació su primer cargo, no el día de la migración.
        SolicitudSeccion.objects.filter(pk=seccion_obj.pk).update(
            fecha_creacion=min(c.fecha_creacion for c in cargos)
        )
        SolicitudDotacion.objects.filter(pk__in=[c.pk for c in cargos]).update(solicitud_seccion=seccion_obj)

        # El reclutador pasa a ser de la sección: solo se hereda cuando todos
        # sus postulantes actuales ya tenían el mismo. Si había varios, la
        # sección queda sin reclutador y cada ficha conserva el suyo.
        reclutadores = set(
            Candidato.objects.filter(solicitud_asociada_id__in=[c.pk for c in cargos], asignado_a__isnull=False)
            .values_list('asignado_a_id', flat=True)
        )
        if len(reclutadores) == 1:
            SolicitudSeccion.objects.filter(pk=seccion_obj.pk).update(reclutador_id=reclutadores.pop())

        # La citación pasa a ser de la sección: se toma la configuración
        # completa más reciente entre sus cargos. Las de los cargos se
        # conservan como respaldo.
        configs = (
            ConfiguracionReclutamiento.objects
            .filter(solicitud_id__in=[c.pk for c in cargos])
            .order_by('-id')
        )
        origen = next((cfg for cfg in configs if all(getattr(cfg, campo) for campo in CAMPOS_CITACION)), None)
        if origen is not None:
            ConfiguracionReclutamiento.objects.create(
                solicitud_seccion=seccion_obj,
                mensaje_whatsapp=origen.mensaje_whatsapp,
                fecha_citacion=origen.fecha_citacion,
                hora_citacion=origen.hora_citacion,
                lugar_citacion=origen.lugar_citacion,
                archivo_recorrido=origen.archivo_recorrido.name if origen.archivo_recorrido else None,
            )


def deshacer_secciones(apps, schema_editor):
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    SolicitudSeccion = apps.get_model('reclutamiento', 'SolicitudSeccion')
    ConfiguracionReclutamiento = apps.get_model('reclutamiento', 'ConfiguracionReclutamiento')

    SolicitudDotacion.objects.update(solicitud_seccion=None)
    ConfiguracionReclutamiento.objects.filter(solicitud_seccion__isnull=False).delete()
    SolicitudSeccion.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0050_solicitud_seccion'),
    ]

    operations = [
        migrations.RunPython(poblar_secciones, deshacer_secciones),
    ]
