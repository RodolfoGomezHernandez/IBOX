"""
Deja las fichas de solicitudes ya cerradas en la Base General, alineadas con Dotación.

Despues de consolidar en 0027, la ficha que sobrevivio de una persona podia
quedar apuntando a una solicitud cerrada y con estado CONTRATADO, aunque en
Dotacion esa persona ya estuviera finiquitada. Con eso no aparecia en la Base
General y no se la podia volver a convocar: exactamente lo contrario del
principio de que el estado de una persona es uno solo en todo el sistema.

Hace dos cosas:

1. Libera a la Base General a quien siga colgando de una solicitud cerrada. El
   registro de ese proceso ya vive en su foto, asi que nadie necesita seguir
   apuntando a ella. Si alguna solicitud cerrada no tuviera foto, se le saca
   antes de liberar.
2. Alinea el estado de la ficha con el de Dotacion: quien esta finiquitado
   vuelve a ser convocable, y quien esta vigente figura como contratado.

No toca a los DESCARTADO: eso es una decision de reclutamiento, no un reflejo
de Dotacion.
"""

import logging
import re

from django.db import migrations

logger = logging.getLogger(__name__)


def clave_rut(rut_raw):
    """RUT reducido a digitos y K, para cruzar Reclutamiento con Dotacion."""
    if rut_raw is None:
        return ''
    texto = str(rut_raw).strip().upper()
    if texto.endswith('.0'):
        texto = texto[:-2]
    return re.sub(r'[^0-9K]', '', texto)


def liberar_y_alinear(apps, schema_editor):
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    FotoSolicitud = apps.get_model('reclutamiento', 'FotoSolicitud')
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
    Colaborador = apps.get_model('dotacion', 'Colaborador')

    # 1. Ninguna solicitud cerrada puede quedarse sin su registro.
    fotos_nuevas = 0
    for solicitud in SolicitudDotacion.objects.filter(estado='CERRADA'):
        if FotoSolicitud.objects.filter(solicitud=solicitud).exists():
            continue
        for candidato in Candidato.objects.filter(solicitud_asociada=solicitud):
            if candidato.estado == 'CONTRATADO':
                estado_final = 'CONTRATADO'
            elif candidato.estado == 'DESCARTADO':
                estado_final = 'DESCARTADO'
            else:
                estado_final = 'NO_CONTRATADO'
            FotoSolicitud.objects.create(
                solicitud=solicitud,
                rut=candidato.rut,
                nombre_completo=candidato.nombre_completo or '',
                telefono=candidato.telefono or '',
                origen_postulacion=candidato.origen_postulacion or '',
                fue_llamado=candidato.fue_llamado,
                confirmo_asistencia=candidato.confirmo_asistencia,
                se_presento=candidato.se_presento,
                estado_final=estado_final,
            )
            fotos_nuevas += 1

    # 2. Estado real de cada persona segun Dotacion.
    estado_en_dotacion = {}
    for colaborador in Colaborador.objects.all():
        clave = clave_rut(colaborador.rut)
        if clave:
            estado_en_dotacion[clave] = (colaborador.estado, colaborador.bloqueado)

    liberadas = 0
    convocables = 0
    contratadas = 0

    for ficha in Candidato.objects.select_related('solicitud_asociada'):
        cambios = []

        if ficha.solicitud_asociada is not None and ficha.solicitud_asociada.estado == 'CERRADA':
            ficha.solicitud_asociada = None
            ficha.fue_llamado = False
            ficha.confirmo_asistencia = False
            ficha.se_presento = False
            ficha.mensaje_recibido = False
            ficha.whatsapp_status = ''
            ficha.twilio_message_sid = ''
            ficha.link_usado = True
            cambios.append('liberada')
            liberadas += 1

        if ficha.estado != 'DESCARTADO':
            estado_dotacion = estado_en_dotacion.get(clave_rut(ficha.rut))
            if estado_dotacion:
                estado_colaborador, bloqueado = estado_dotacion
                if estado_colaborador == 'FINIQUITADO' and not bloqueado and ficha.estado != 'NUEVO':
                    ficha.estado = 'NUEVO'
                    cambios.append('convocable')
                    convocables += 1
                elif estado_colaborador == 'VIGENTE' and ficha.estado != 'CONTRATADO':
                    ficha.estado = 'CONTRATADO'
                    cambios.append('contratada')
                    contratadas += 1

        if cambios:
            ficha.save()

    logger.info(
        '[BASE GENERAL] Fotos creadas: %s | fichas liberadas de solicitudes cerradas: %s | '
        'marcadas convocables por finiquito: %s | marcadas contratadas por vigencia: %s',
        fotos_nuevas, liberadas, convocables, contratadas,
    )


def sin_reversa(apps, schema_editor):
    """
    No se puede reconstruir a que solicitud cerrada apuntaba cada ficha: esa
    informacion queda en la foto, que es donde corresponde.
    """
    return


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0028_candidato_unico_por_persona'),
        ('dotacion', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(liberar_y_alinear, sin_reversa),
    ]
