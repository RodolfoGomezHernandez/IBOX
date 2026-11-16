# Generated manually for closed requests sanitation and test data cleanup

from django.db import migrations


def sanear_solicitudes_cerradas(apps, schema_editor):
    from datetime import datetime, timezone as dt_timezone
    from django.utils import timezone

    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    FotoSolicitud = apps.get_model('reclutamiento', 'FotoSolicitud')
    ParticipacionTemporada = apps.get_model('reclutamiento', 'ParticipacionTemporada')

    # 1. Regularizar Solicitud #45 (ASIST. SERVICE DESK / SOPORTE TI)
    s45 = SolicitudDotacion.objects.filter(id=45).first()
    if s45:
        # RUTs de los 6 colaboradores que ingresaron a TI
        ruts_ti = [
            '19.611.164-6',
            '18.253.727-6',
            '20.536.871-K',
            '16.858.625-6',
            '20.662.818-9',
            '21.488.975-7',
        ]
        
        # Fecha real de inicio de funciones
        fecha_ingreso_ti = datetime(2026, 9, 1, 12, 0, 0, tzinfo=dt_timezone.utc)
        
        for rut in ruts_ti:
            cand = Candidato.objects.filter(rut=rut).first()
            if cand:
                cand.estado = 'CONTRATADO'
                cand.stage = 'CONTRATADO'
                cand.fue_llamado = True
                cand.confirmo_asistencia = True
                cand.se_presento = True
                cand.save(update_fields=['estado', 'stage', 'fue_llamado', 'confirmo_asistencia', 'se_presento'])

                # Congelar en FotoSolicitud
                FotoSolicitud.objects.update_or_create(
                    solicitud=s45,
                    rut=cand.rut,
                    defaults={
                        'nombre_completo': cand.nombre_completo or '',
                        'telefono': cand.telefono or '',
                        'origen_postulacion': cand.origen_postulacion or 'WEB',
                        'fue_llamado': True,
                        'confirmo_asistencia': True,
                        'se_presento': True,
                        'estado_final': 'CONTRATADO',
                    }
                )

                # Sincronizar en ParticipacionTemporada si tiene temporada
                if s45.temporada_id:
                    part, _ = ParticipacionTemporada.objects.get_or_create(
                        candidato=cand,
                        temporada=s45.temporada,
                        defaults={
                            'solicitud': s45,
                            'origen_postulacion': cand.origen_postulacion or 'WEB',
                            'canal_origen': cand.canal_origen,
                            'snapshot_comuna': cand.comuna or '',
                            'snapshot_sexo': cand.sexo or '',
                            'snapshot_canal_nombre': cand.canal_origen.nombre if cand.canal_origen else '',
                        }
                    )
                    part.solicitud = s45
                    part.fue_llamado = True
                    part.confirmo_asistencia = True
                    part.se_presento = True
                    part.estado_proceso = 'CONTRATADO'
                    part.fecha_contratacion = fecha_ingreso_ti.date()
                    part.save()

                # Liberar ficha viva a Base General
                cand.solicitud_asociada = None
                cand.save(update_fields=['solicitud_asociada'])

        # Actualizar solicitud #45
        s45.cantidad = 6
        s45.estado = 'CERRADA'
        s45.motivo_cierre = 'COMPLETA'
        s45.fecha_cierre = fecha_ingreso_ti
        s45.observaciones_cierre = 'Regularización histórica: Contratación completa de 6 asistentes de soporte TI.'
        s45.save(update_fields=['cantidad', 'estado', 'motivo_cierre', 'fecha_cierre', 'observaciones_cierre'])

        # Sincronizar en Dotación (Colaborador) para Vicente Cornejo y el equipo de TI
        Colaborador = apps.get_model('dotacion', 'Colaborador')
        CargoEstandar = apps.get_model('dotacion', 'CargoEstandar')
        cargo_ti = CargoEstandar.objects.filter(id=855).first() or CargoEstandar.objects.filter(nombre__icontains='SERVICE DESK').first()

        for rut in ruts_ti:
            colab = Colaborador.objects.filter(rut=rut).first()
            if colab and colab.cargo != 'ASIST.SERVICE DESK/SOPORTE TI':
                colab.cargo = 'ASIST.SERVICE DESK/SOPORTE TI'
                colab.area = 'Gerencia Administracion y Finanzas'
                colab.seccion = 'TI'
                colab.centro_costo = '02-01-12'
                if cargo_ti:
                    colab.cargo_estandar = cargo_ti
                colab.fecha_ingreso = fecha_ingreso_ti.date()
                colab.tipo_contrato = 'OBRA O FAENA'
                colab.estado = 'VIGENTE'
                colab.save()

    # 2. Eliminar solicitudes de prueba iniciales no reales
    pruebas_ids = [11, 12, 15, 19, 21, 22, 23, 24, 25, 28, 38, 39, 41]

    # Desvincular cualquier candidato que pudiera apuntar a ellas
    Candidato.objects.filter(solicitud_asociada_id__in=pruebas_ids).update(solicitud_asociada=None)

    # Eliminar fotos de prueba
    FotoSolicitud.objects.filter(solicitud_id__in=pruebas_ids).delete()

    # Eliminar participaciones de temporada asociadas a pruebas
    ParticipacionTemporada.objects.filter(solicitud_id__in=pruebas_ids).delete()

    # Eliminar las solicitudes de dotación de prueba
    SolicitudDotacion.objects.filter(id__in=pruebas_ids).delete()

    # 3. Blindar fechas de cierre para cualquier solicitud cerrada restante que no tenga fecha
    for sol in SolicitudDotacion.objects.filter(estado='CERRADA', fecha_cierre__isnull=True):
        sol.fecha_cierre = sol.fecha_creacion or timezone.now()
        sol.save(update_fields=['fecha_cierre'])


def revertir_saneamiento(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0046_normalizar_canales_captacion'),
    ]

    operations = [
        migrations.RunPython(sanear_solicitudes_cerradas, revertir_saneamiento),
    ]
