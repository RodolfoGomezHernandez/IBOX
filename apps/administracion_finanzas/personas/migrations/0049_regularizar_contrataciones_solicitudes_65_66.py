from datetime import date
from django.db import migrations


def regularizar_contrataciones_65_66(apps, schema_editor):
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    ParticipacionTemporada = apps.get_model('reclutamiento', 'ParticipacionTemporada')
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    Temporada = apps.get_model('reclutamiento', 'Temporada')

    sol_65 = SolicitudDotacion.objects.filter(id=65).first()
    sol_66 = SolicitudDotacion.objects.filter(id=66).first()

    def resolver_temporada(sol):
        if sol and getattr(sol, 'temporada', None):
            return sol.temporada
        return (
            Temporada.objects.filter(es_vigente_defecto=True).first()
            or Temporada.objects.filter(estado='EN_CURSO').first()
            or Temporada.objects.filter(nombre__icontains='CEREZA').first()
            or Temporada.objects.first()
        )

    temp_65 = resolver_temporada(sol_65)
    temp_66 = resolver_temporada(sol_66)

    # 1. Regularizar Colaborador Jaime Alarcón (Solicitud #65 - Operario Recepción, ingresó 22/09/2026)
    Colaborador.objects.filter(rut='7.447.130-7').update(fecha_ingreso=date(2026, 9, 22))

    # 2. Sincronizar ParticipacionTemporada para Jaime Alarcón (Solicitud #65)
    cand_65 = Candidato.objects.filter(rut='7.447.130-7').first()
    if cand_65:
        part_65 = ParticipacionTemporada.objects.filter(candidato=cand_65).order_by('-id').first()
        if part_65:
            part_65.solicitud = sol_65 or part_65.solicitud
            part_65.estado_proceso = 'CONTRATADO'
            part_65.fecha_contratacion = date(2026, 9, 22)
            if not part_65.temporada_id and temp_65:
                part_65.temporada = temp_65
            part_65.save()
        elif temp_65:
            ParticipacionTemporada.objects.create(
                candidato=cand_65,
                temporada=temp_65,
                solicitud=sol_65,
                estado_proceso='CONTRATADO',
                fecha_contratacion=date(2026, 9, 22),
            )

    # 3. Sincronizar ParticipacionTemporada para Renato Cruz (Solicitud #66 - Agrónomo Terreno, ingresó 23/09/2026)
    cand_66 = Candidato.objects.filter(rut='21.035.293-7').first()
    if cand_66:
        part_66 = ParticipacionTemporada.objects.filter(candidato=cand_66).order_by('-id').first()
        if part_66:
            part_66.solicitud = sol_66 or part_66.solicitud
            part_66.estado_proceso = 'CONTRATADO'
            part_66.fecha_contratacion = date(2026, 9, 23)
            if not part_66.temporada_id and temp_66:
                part_66.temporada = temp_66
            part_66.save()
        elif temp_66:
            ParticipacionTemporada.objects.create(
                candidato=cand_66,
                temporada=temp_66,
                solicitud=sol_66,
                estado_proceso='CONTRATADO',
                fecha_contratacion=date(2026, 9, 23),
            )


def revertir_regularizacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0048_alter_candidato_origen_postulacion_and_more'),
        ('dotacion', '0037_colaborador_temporada'),
    ]

    operations = [
        migrations.RunPython(
            regularizar_contrataciones_65_66,
            reverse_code=revertir_regularizacion,
        ),
    ]
