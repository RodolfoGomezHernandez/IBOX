import base64
import io
import json
import logging
import os
import re
import urllib.parse
import uuid
import zipfile

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd
from django.conf import settings

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q, Count
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, ListView, UpdateView

from core.decorators import group_required
from core.permissions import tiene_permiso
from apps.administracion_finanzas.rrhh.models import Ciudad, Colaborador, Comuna, PersonaBloqueada, normalizar_texto_match, GerenciaArea, Seccion, Turno
from apps.operaciones.faenas.models import Faena
from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut, rut_variantes

from ..forms import (
    CandidatoMantenedorForm,
    CandidatoConfirmacionCitacionForm,
    CandidatoPublicoForm,
    CargaMasivaCandidatosForm,
    SolicitudSeccionForm,
    CargoEdicionForm,
    LineasCargoFormSet,
    construir_formularios_por_linea,
    datos_compartidos,
    validar_linea,
    ResponsableCharlaForm,
)
from ..models import Candidato, SolicitudDotacion, SolicitudSeccion, ResponsableCharla, OrigenInscripcionCatalogo, EventoCandidato, AdjuntoEventoCandidato, FotoSolicitud, Temporada
from ..servicios import (
    metricas_embudo,
    AmbitoNoEspecificado,
    expirar_enlaces_por_cupo,
    cerrar_solicitud_por_cupo,
    cerrar_solicitud_manual,
    reabrir_solicitud_manual,
    cerrar_seccion_manual,
    eliminar_solicitud_dotacion,
    eliminar_seccion,
    contratar_candidato,
    configuracion_incompleta,
    contar_confirmados,
    filtrar_candidatos,
    obtener_configuracion,
    obtener_configuracion_seccion,
    obtener_historial_laboral_completo,
    revisar_antecedentes,
    tiene_ficha_vigente_en_dotacion,
    CAMPOS_SEGUIMIENTO_LIMPIOS,
    obtener_temporada_activa,
    registrar_participacion_temporada,
)
from ..charlas import asignar_charla_y_silla, enviar_correo_citacion
from ..telefono import normalizar_telefono_chile
from ..validaciones import (
    limpiar_param_plantilla,
    normalizar_rut,
    normalizar_rut_silencioso,
    normalizar_texto_etl,
    obtener_nombre_saludo,
    partir_nombre,
)

logger = logging.getLogger(__name__)

MENSAJE_ERROR_GENERICO = 'Ocurrió un problema al procesar la solicitud. Intenta nuevamente.'

from .common import error_interno
from .portal_views import asegurar_link_vigente

@login_required
@group_required('Reclutamiento')
def api_generar_link_whatsapp(request, pk):
    candidato = get_object_or_404(Candidato, pk=pk)

    # Validar bloqueo universal de antecedentes
    bloqueado, motivo_bloq = revisar_antecedentes(candidato.rut)
    if bloqueado or not candidato.recomendable:
        return JsonResponse({
            'success': False,
            'error': f"Candidato BLOQUEADO / NO RECOMENDABLE ({motivo_bloq or candidato.motivo_bloqueo}). No es posible enviarle citaciones."
        })

    if not candidato.telefono:
        return JsonResponse({'success': False, 'error': 'El candidato no tiene teléfono registrado'})

    telefono_normalizado = normalizar_telefono_chile(candidato.telefono)
    if not telefono_normalizado:
        return JsonResponse({'success': False, 'error': f"Teléfono inválido para WhatsApp: '{candidato.telefono}'. Corrígelo en la ficha del candidato."})

    candidato.telefono = telefono_normalizado
    asegurar_link_vigente(candidato)
    candidato.save(update_fields=['telefono', 'link_token', 'link_usado'])
    
    url_subida = request.build_absolute_uri(str(reverse_lazy('subir_postulacion', kwargs={'token': str(candidato.link_token)})))

    # Cada solicitud tiene su propia citación.
    config = obtener_configuracion(candidato.solicitud_asociada)

    # Este es el envío MANUAL por WhatsApp Web: aquí sí se escribe el
    # mensaje completo, así que el texto base es obligatorio.
    error = configuracion_incompleta(config, exigir_mensaje_base=True)
    if error:
        return JsonResponse({'success': False, 'error': error})

    mensaje = config.construir_mensaje(candidato, url_subida)

    return JsonResponse({
        'success': True,
        'telefono': candidato.telefono,
        'mensaje': mensaje,
        'url_whatsapp': f"https://wa.me/{candidato.telefono}?text={urllib.parse.quote(mensaje)}"
    })


# Códigos de error de Twilio traducidos: son los que aparecen cuando una
# citación no llega y el reclutador necesita entender por qué. Cada texto
# sigue la definición oficial de Twilio (twilio.com/docs/api/errors/<código>):
# una traducción equivocada manda al reclutador a buscar la falla donde no
# está (63024 se mostraba como "parámetros inválidos" cuando en realidad es un
# número sin WhatsApp).
ERRORES_TWILIO_WHATSAPP = {
    # Problemas del destinatario: se resuelven con el candidato, no en el sistema.
    63024: ('El número no tiene una cuenta de WhatsApp activa (o el candidato no aceptó '
            'los términos de WhatsApp o usa una versión antigua de la app). '
            'Confirma el número con el candidato.'),
    63003: 'El destinatario no es un número de WhatsApp válido.',
    63032: 'WhatsApp no permite enviar mensajes a este número por una restricción de Meta.',
    21211: 'El número de destino tiene un formato inválido.',
    21610: 'El destinatario se dio de baja (respondió STOP).',
    # Problemas de la plantilla: afectan a todos los envíos por igual.
    63028: ('La cantidad de variables enviadas no coincide con la plantilla aprobada. '
            'Revisar con: python manage.py inspeccionar_plantilla_twilio'),
    63027: 'La plantilla no existe para el idioma configurado.',
    63030: 'La plantilla recibió un parámetro no soportado por WhatsApp.',
    63021: 'WhatsApp rechazó el contenido del mensaje por parámetros inválidos.',
    63005: 'WhatsApp rechazó el contenido del mensaje.',
    63016: 'Se envió como texto libre fuera de la ventana de 24 h. Debe ir con la plantilla aprobada.',
    63049: 'Meta decidió no entregar el mensaje porque la plantilla está categorizada como MARKETING.',
    # Problemas de la cuenta emisora.
    63007: 'El remitente no está habilitado como número de WhatsApp Business.',
    63018: ('Meta frenó el envío: se alcanzó el límite diario de conversaciones nuevas de la cuenta '
            'de WhatsApp, o se mandaron mensajes muy seguidos al mismo número. Reenvía más tarde. '
            'Diagnóstico: python manage.py diagnosticar_envios_whatsapp'),
    63051: 'La cuenta o el número emisor de WhatsApp está bloqueado por Meta.',
}


# Orden de las variables {{1}}..{{6}} de la plantilla de citación aprobada en
# Twilio. Twilio numera las variables de la plantilla, no las nombra, así que
# este orden TIENE que coincidir con el cuerpo aprobado. Para verificarlo:
#     python manage.py inspeccionar_plantilla_twilio
#
# OJO con `token`: en un botón de tipo URL, WhatsApp NO acepta un enlace
# completo como variable. La plantilla declara la URL base
# (.../reclutamiento/subir-postulacion/) y la variable aporta únicamente el
# SUFIJO que se pega detrás. Si aquí se manda la URL entera, el botón queda
# apuntando a la base concatenada con otra URL y el formulario no abre.
VARIABLES_PLANTILLA_CITACION = ('nombre', 'cargo', 'fecha', 'hora', 'lugar', 'token')


def describir_error_twilio(codigo, mensaje_original=''):
    """
    Texto legible de un error de Twilio: la traducción propia y, si Twilio
    mandó su propio mensaje, también ese. Varios códigos (63018 sobre todo)
    agrupan causas distintas y el texto original ayuda a separarlas.
    """
    try:
        traduccion = ERRORES_TWILIO_WHATSAPP.get(int(codigo)) if codigo else None
    except (TypeError, ValueError):
        traduccion = None
    original = (mensaje_original or '').strip()
    if traduccion and original and original.lower() not in traduccion.lower():
        return f"{traduccion} (Twilio: {original})"
    return traduccion or original or f"error_code={codigo}"


def construir_variables_plantilla(nombre, cargo, fecha, hora, lugar, token):
    """
    Arma el dict {'1': ..., '2': ...} que espera `content_variables` de Twilio,
    respetando el orden de VARIABLES_PLANTILLA_CITACION.

    `token` es el sufijo del botón, no una URL. Ver la nota de
    VARIABLES_PLANTILLA_CITACION.
    """
    valores = {
        'nombre': nombre,
        'cargo': cargo,
        'fecha': fecha,
        'hora': hora,
        'lugar': lugar,
        'token': token,
    }
    return {
        str(i + 1): limpiar_param_plantilla(valores.get(clave, ''))
        for i, clave in enumerate(VARIABLES_PLANTILLA_CITACION)
    }


def construir_sufijo_link(link_token):
    """
    Sufijo que va en el botón de la plantilla: el token y su barra final.

    La barra importa: la ruta de Django es 'subir-postulacion/<token>/'. Sin
    ella el enlace resuelve igual gracias a APPEND_SLASH, pero costando un
    redirect 301 de más en el celular del candidato.
    """
    return f"{link_token}/"


def enviar_plantilla_whatsapp(telefono, content_sid, variables):
    """
    Envía la plantilla de citación por WhatsApp con el cliente oficial de Twilio.
    Retorna (exito, detalle, message_sid, estado).

    WhatsApp es el único canal de envío del módulo, y siempre se despacha como
    PLANTILLA APROBADA. El texto libre (`body`) solo se entrega dentro de la
    ventana de 24 horas desde el último mensaje del destinatario; una citación
    a un candidato que nunca nos escribió cae siempre fuera de esa ventana:
    Twilio acepta la llamada y devuelve `queued`, y recién después marca el
    mensaje como `failed` con el error 63016 ("Failed to send freeform message
    ... use a Message Template"). O sea, la API responde "OK" y el mensaje
    jamás llega. Por eso aquí nunca se manda texto libre.
    """
    import json as _json
    from django.conf import settings

    telefono_limpio = normalizar_telefono_chile(telefono)
    if not telefono_limpio:
        return False, f"Teléfono inválido para WhatsApp: '{telefono}'", None, ''

    if not content_sid:
        return False, ('Falta TWILIO_CONTENT_SID: es el SID (HX...) de la plantilla '
                       'de citación aprobada en Twilio.'), None, ''

    # Una variable vacía hace que WhatsApp rechace la plantilla completa.
    variables = variables or {}
    faltantes = [clave for clave, valor in sorted(variables.items()) if not valor]
    if faltantes:
        return False, (
            f"Faltan datos de la plantilla: variable(s) {faltantes} sin valor. "
            "WhatsApp rechazaría el mensaje completo."
        ), None, ''

    account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')

    if not account_sid or not auth_token:
        print(f"SIMULACIÓN WHATSAPP -> Teléfono: +{telefono_limpio} | Plantilla: {content_sid}")
        return True, "Simulado (credenciales Twilio no configuradas en .env)", None, 'SIMULADO'

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)

        from_number = getattr(settings, 'TWILIO_WHATSAPP_NUMBER', '')
        if from_number and not from_number.startswith('whatsapp:'):
            from_number = f"whatsapp:{from_number}"

        servicio_sid = getattr(settings, 'TWILIO_MESSAGING_SERVICE_SID', '')
        if not from_number and not servicio_sid:
            return False, "Falta configurar TWILIO_WHATSAPP_NUMBER en el .env.", None, ''

        parametros = {
            'to': f"whatsapp:+{telefono_limpio}",
            'content_sid': content_sid,
            'content_variables': _json.dumps(variables, ensure_ascii=False),
        }
        if servicio_sid:
            parametros['messaging_service_sid'] = servicio_sid
        else:
            parametros['from_'] = from_number

        msg = client.messages.create(**parametros)
        estado = (msg.status or '').upper()
        print(f"[TWILIO WHATSAPP] SID={msg.sid} status={msg.status} to=+{telefono_limpio}")

        # Twilio puede rechazar el mensaje de inmediato (número inválido,
        # saldo, plantilla inexistente). Eso no se cuenta como enviado.
        if estado in ('FAILED', 'UNDELIVERED'):
            codigo = getattr(msg, 'error_code', None)
            detalle_error = describir_error_twilio(codigo, getattr(msg, 'error_message', None))
            return False, f"Twilio rechazó el mensaje ({estado}): {detalle_error}", msg.sid, estado

        return True, f"Enviado por WhatsApp ({estado})", msg.sid, estado
    except Exception as e:
        print(f"[TWILIO ERROR] {e}")
        return False, f"Error Twilio: {str(e)}", None, ''


def consultar_estado_twilio(message_sid):
    """
    Consulta en Twilio el estado real de un mensaje ya enviado.
    Retorna {'status': 'DELIVERED', 'motivo': '...'} o None si no se pudo.
    """
    from django.conf import settings

    if not message_sid:
        return None

    account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    if not account_sid or not auth_token:
        return None

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        msg = client.messages(message_sid).fetch()

        codigo = getattr(msg, 'error_code', None)
        motivo = ''
        if codigo:
            motivo = f"[{codigo}] {describir_error_twilio(codigo, getattr(msg, 'error_message', None))}"

        return {'status': (msg.status or '').upper(), 'motivo': motivo}
    except Exception as e:
        print(f"[TWILIO STATUS] Error consultando {message_sid}: {e}")
        return None


@login_required
@group_required('Reclutamiento')
@require_POST
def api_enviar_citacion_whatsapp(request):
    try:
        import json
        data = json.loads(request.body)
        candidatos_ids = data.get('ids', [])
        
        if not candidatos_ids:
            return JsonResponse({'status': 'error', 'message': 'No se enviaron IDs de candidatos'})
            
        import time
        # Deduplicar IDs para garantizar que no haya envíos repetidos hacia el mismo candidato
        candidatos_ids_unicos = list(dict.fromkeys(candidatos_ids))
        candidatos = list(Candidato.objects.filter(id__in=candidatos_ids_unicos))
        logger.info('[ENVIO MASIVO WHATSAPP] IDs recibidos: %s (únicos: %s) -> candidatos encontrados: %s',
                    len(candidatos_ids), len(candidatos_ids_unicos), len(candidatos))

        # Sin la plantilla aprobada el mensaje se encola en Twilio y muere
        # con error 63016 sin avisar. Es preferible frenar aquí y decirlo.
        content_sid = getattr(settings, 'TWILIO_CONTENT_SID', '')
        credenciales_twilio = getattr(settings, 'TWILIO_ACCOUNT_SID', '') and getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        if credenciales_twilio and not content_sid:
            return JsonResponse({
                'status': 'error',
                'message': ('Falta TWILIO_CONTENT_SID en el .env: es el SID (HX...) de la plantilla '
                            'de citación aprobada. Sin ella WhatsApp no entrega el mensaje.')
            })

        # WhatsApp frena (error 63018) los mensajes seguidos al mismo número.
        # Hay candidatos que comparten teléfono (familiares, fichas
        # duplicadas): en un mismo envío masivo solo el primero recibe la
        # citación y al resto se le informa para reenviar después. El
        # navegador manda en `telefonos_excluidos` los números ya contactados
        # en los lotes anteriores del mismo envío.
        telefonos_contactados = {
            normalizar_telefono_chile(t) for t in (data.get('telefonos_excluidos') or [])
        }
        telefonos_contactados.discard('')
        contactado_por = {}

        enviados = 0
        errores = []
        # Además del texto plano (errores), se devuelve cada fallo
        # estructurado para mostrarlo por candidato en pantalla: antes solo
        # quedaba en la consola del navegador y el reclutador no se enteraba.
        fallidos = []

        def registrar_fallo(cand, motivo):
            nombre = cand.nombre_completo or cand.rut
            errores.append(f"{nombre}: {motivo}")
            fallidos.append({'nombre': nombre, 'telefono': cand.telefono or '', 'motivo': motivo})

        for candidato in candidatos:
            try:
                # 0. Validar antecedentes de bloqueo universal
                bloqueado, motivo_bloq = revisar_antecedentes(candidato.rut)
                if bloqueado or not candidato.recomendable:
                    registrar_fallo(candidato, f"Bloqueado / No recomendable ({motivo_bloq or candidato.motivo_bloqueo})")
                    continue

                if not candidato.telefono:
                    registrar_fallo(candidato, "Sin teléfono")
                    continue

                # La citación es la de SU solicitud.
                config = obtener_configuracion(candidato.solicitud_asociada)

                error_config = configuracion_incompleta(config)
                if error_config:
                    registrar_fallo(candidato, error_config)
                    continue

                nombre_candidato = obtener_nombre_saludo(candidato)
                if not nombre_candidato:
                    registrar_fallo(candidato, "Sin nombre registrado.")
                    continue

                cargo_citacion = (
                    (candidato.solicitud_asociada.cargo if candidato.solicitud_asociada else '')
                    or candidato.cargo
                    or ''
                ).strip()
                if not cargo_citacion:
                    registrar_fallo(candidato, "Sin cargo registrado en la solicitud asociada.")
                    continue

                telefono_destino = normalizar_telefono_chile(candidato.telefono)
                if telefono_destino and telefono_destino in telefonos_contactados:
                    otro = contactado_por.get(telefono_destino)
                    previo = (f"Mismo teléfono que {otro}, que ya recibió la citación en este envío. "
                              if otro else
                              "Este teléfono ya recibió la citación en este envío (lo comparte otro candidato). ")
                    registrar_fallo(candidato, previo + (
                        "WhatsApp bloquea mensajes seguidos al mismo número: "
                        "corrige el teléfono o reenvía más tarde."
                    ))
                    continue

                # Reutiliza el enlace vigente: uno nuevo invalidaría el que el
                # candidato ya recibió por el envío manual o uno anterior.
                asegurar_link_vigente(candidato)

                url_subida = request.build_absolute_uri(str(reverse_lazy('subir_postulacion', kwargs={'token': str(candidato.link_token)})))

                # WhatsApp solo entrega texto libre dentro de la ventana de
                # 24 h; una citación siempre va fuera de ella, así que se
                # despacha con la plantilla aprobada (content_sid). El botón
                # recibe solo el sufijo: la URL base vive en la plantilla.
                variables = construir_variables_plantilla(
                    nombre=nombre_candidato,
                    cargo=cargo_citacion,
                    fecha=config.fecha_citacion,
                    hora=config.hora_citacion,
                    lugar=config.lugar_citacion,
                    token=construir_sufijo_link(candidato.link_token),
                )

                logger.info('[ENVIO MASIVO WHATSAPP] Candidato %s -> tel %s (plantilla %s) enlace %s',
                            candidato.id, candidato.telefono, content_sid, url_subida)

                exito, detalle, message_sid, estado = enviar_plantilla_whatsapp(
                    telefono=candidato.telefono,
                    content_sid=content_sid,
                    variables=variables,
                )

                # Si la petición llegó a Twilio, ese número ya cuenta para el
                # límite por destinatario aunque el resultado haya sido error.
                if telefono_destino and (exito or message_sid):
                    telefonos_contactados.add(telefono_destino)
                    contactado_por[telefono_destino] = candidato.nombre_completo or candidato.rut

                # Throttling controlado: pausa de 350 ms entre mensajes para respetar los límites
                # de tasa de ráfaga (burst rate limit) de la API de WhatsApp de Meta y evitar error 63018
                time.sleep(0.35)

                if exito:
                    candidato.telefono = normalizar_telefono_chile(candidato.telefono) or candidato.telefono
                    candidato.fue_llamado = True
                    candidato.mensaje_recibido = False
                    candidato.twilio_message_sid = message_sid or ''
                    candidato.whatsapp_status = estado
                    candidato.save(update_fields=['telefono', 'link_token', 'link_usado', 'fue_llamado', 'mensaje_recibido', 'twilio_message_sid', 'whatsapp_status'])
                    enviados += 1
                else:
                    registrar_fallo(candidato, detalle)
            except Exception as e:
                logger.exception('[ENVIO MASIVO] Falló el candidato %s: %s', candidato.id, e)
                registrar_fallo(candidato, "Error inesperado, revisa el log.")
                continue

        return JsonResponse({
            'status': 'success',
            'enviados': enviados,
            'total': len(candidatos_ids),
            'errores': errores,
            'fallidos': fallidos,
            'telefonos_contactados': sorted(telefonos_contactados),
        })
    except Exception as e:
        return error_interno('api_enviar_citacion_whatsapp', e)
    finally:
        # Los rechazos por límite llegan después del envío: el próximo aviso
        # previo tiene que consultar Twilio de nuevo y no usar el caché.
        from ..limite_whatsapp import olvidar_estado_limite
        olvidar_estado_limite()


@login_required
@group_required('Reclutamiento')
@require_GET
def api_estado_limite_whatsapp(request):
    """
    Aviso previo al envío masivo: indica si la cuenta de WhatsApp agotó su
    límite diario de conversaciones nuevas (rechazos 63018 recientes). No
    bloquea el envío: los postulantes que escribieron a la empresa en las
    últimas 24 h igual reciben la citación.
    """
    from ..limite_whatsapp import estado_limite_whatsapp
    return JsonResponse({'status': 'success', **estado_limite_whatsapp()})


@login_required
@group_required('Reclutamiento')
@require_POST
def api_verificar_estado_whatsapp(request):
    """
    Consulta el estado real de entrega de los candidatos indicados y lo
    devuelve para mostrarlo en pantalla. Marca mensaje_recibido=True cuando el
    estado es DELIVERED o READ (confirma que entró al WhatsApp del candidato,
    independiente de si lo abrió o respondió).

    """
    try:
        import json
        data = json.loads(request.body)
        candidatos_ids = data.get('ids', [])
        if not candidatos_ids:
            return JsonResponse({'status': 'error', 'message': 'No se enviaron IDs'})

        # Se traen TODOS los seleccionados: los que no tienen envío registrado
        # también hay que reportarlos, si no el reclutador nunca se entera de
        # que a esa persona no se le mandó nada.
        candidatos = list(Candidato.objects.filter(id__in=candidatos_ids))

        verificados = 0
        actualizados = 0
        sin_uuid = []
        errores = []
        detalle = []

        for candidato in candidatos:
            nombre = candidato.nombre_completo or candidato.rut

            if not candidato.twilio_message_sid:
                sin_uuid.append(nombre)
                continue

            try:
                info = consultar_estado_twilio(candidato.twilio_message_sid)
                if not info:
                    errores.append(f"{nombre}: No se pudo consultar el estado en Twilio")
                    continue

                verificados += 1
                estado = (info.get('status') or '').upper()
                motivo = info.get('motivo') or ''
                recibido = estado in ('DELIVERED', 'READ', 'ENTREGADO', 'LEÍDO', 'LEIDO')

                detalle.append({'nombre': nombre, 'telefono': candidato.telefono or '', 'estado': estado, 'motivo': motivo})

                if estado != candidato.whatsapp_status or recibido != candidato.mensaje_recibido:
                    candidato.whatsapp_status = estado
                    candidato.mensaje_recibido = recibido
                    candidato.save(update_fields=['whatsapp_status', 'mensaje_recibido'])
                    actualizados += 1
            except Exception as e:
                errores.append(f"{nombre}: Error inesperado - {str(e)}")
                continue

        return JsonResponse({
            'status': 'success',
            'verificados': verificados,
            'actualizados': actualizados,
            'sin_uuid': sin_uuid,
            'errores': errores,
            'detalle': detalle,
        })
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})


