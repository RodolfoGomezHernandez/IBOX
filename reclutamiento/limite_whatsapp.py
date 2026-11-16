"""
Detección del límite diario de conversaciones de WhatsApp (error 63018).

Meta limita cuántas conversaciones nuevas puede iniciar la empresa con
personas distintas en una ventana móvil de 24 horas. Al llegar al tope, todo
envío a alguien que no haya escrito antes vuelve como UNDELIVERED con 63018,
sin importar el número. Twilio acepta el mensaje (queda QUEUED) y el rechazo
llega después, así que la única forma de saberlo antes de un envío masivo es
mirar cómo terminaron los envíos recientes.

Los mensajes a quienes escribieron a la empresa en las últimas 24 horas no
cuentan para el límite: esos sí se entregan aunque el tope esté agotado.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

CODIGO_LIMITE = 63018

# Ventana en la que se buscan rechazos recientes antes de un envío masivo.
MINUTOS_REVISION = 60

# Rechazos 63018 a números distintos dentro de la ventana para considerar que
# el tope está agotado. Uno solo puede venir de mensajes seguidos a un mismo
# número y no justifica la alerta.
MINIMO_RECHAZOS_DISTINTOS = 2

# Estados que indican que el mensaje salió hacia el destinatario.
ESTADOS_SALIDOS = {'sent', 'delivered', 'read'}

CLAVE_CACHE = 'reclutamiento:estado_limite_whatsapp'
SEGUNDOS_CACHE = 120


def remitente_whatsapp():
    remitente = getattr(settings, 'TWILIO_WHATSAPP_NUMBER', '')
    if remitente and not remitente.startswith('whatsapp:'):
        remitente = f"whatsapp:{remitente}"
    return remitente


def numero_destino(msg):
    return str(msg.to or '').replace('whatsapp:', '').lstrip('+')


def es_rechazo_por_limite(msg):
    try:
        return int(msg.error_code or 0) == CODIGO_LIMITE
    except (TypeError, ValueError):
        return False


def leer_mensajes_salientes(cliente, desde, maximo=2000):
    """
    Mensajes de WhatsApp salientes creados desde `desde`, del más antiguo al
    más nuevo. Se filtra por fecha de creación y no de envío: los mensajes
    frenados por Meta pueden no tener fecha de envío.
    """
    filtros = {'page_size': 200}
    remitente = remitente_whatsapp()
    if remitente:
        filtros['from_'] = remitente

    mensajes = []
    for msg in cliente.messages.stream(**filtros):
        creado = msg.date_created
        if creado and creado < desde:
            break
        if not str(msg.from_ or '').startswith('whatsapp:'):
            continue
        if not str(msg.direction or '').startswith('outbound'):
            continue
        mensajes.append(msg)
        if len(mensajes) >= maximo:
            break

    mensajes.sort(key=lambda m: m.date_created)
    return mensajes


def _hora(fecha):
    return timezone.localtime(fecha).strftime('%H:%M') if fecha else ''


def analizar_limite(mensajes, ahora=None):
    """
    Decide, a partir de los mensajes salientes de las últimas 24 h, si el tope
    diario está agotado. Separado de la consulta a Twilio para poder probarlo.
    """
    ahora = ahora or timezone.now()
    inicio_revision = ahora - timedelta(minutes=MINUTOS_REVISION)

    rechazos = [m for m in mensajes if es_rechazo_por_limite(m) and m.date_created >= inicio_revision]
    numeros_rechazados = {numero_destino(m) for m in rechazos}
    alcanzado = len(numeros_rechazados) >= MINIMO_RECHAZOS_DISTINTOS

    estado = {
        'disponible': True,
        'limite_alcanzado': alcanzado,
        'rechazos_recientes': len(rechazos),
        'numeros_rechazados': len(numeros_rechazados),
        'ultimo_rechazo': _hora(rechazos[-1].date_created) if rechazos else '',
        'libera_desde': '',
    }

    if alcanzado:
        # Cada conversación ocupa su cupo durante 24 h desde que salió: el
        # primer cupo se libera 24 h después de la conversación más antigua
        # que todavía está dentro de la ventana. Es una estimación.
        salidos = [m for m in mensajes if (m.status or '') in ESTADOS_SALIDOS]
        if salidos:
            estado['libera_desde'] = _hora(salidos[0].date_created + timedelta(hours=24))

    return estado


def estado_limite_whatsapp(usar_cache=True):
    """
    Estado del límite diario para mostrarlo antes de un envío masivo.
    Nunca lanza excepción: si Twilio no responde, devuelve disponible=False y
    el envío sigue como siempre.
    """
    if usar_cache:
        en_cache = cache.get(CLAVE_CACHE)
        if en_cache is not None:
            return en_cache

    cuenta = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    if not cuenta or not token:
        return {'disponible': False, 'limite_alcanzado': False}

    try:
        from twilio.rest import Client
        cliente = Client(cuenta, token)
        ahora = timezone.now()
        mensajes = leer_mensajes_salientes(cliente, ahora - timedelta(hours=24))
        estado = analizar_limite(mensajes, ahora=ahora)
    except Exception as e:
        logger.warning('[LIMITE WHATSAPP] No se pudo consultar Twilio: %s', e)
        return {'disponible': False, 'limite_alcanzado': False}

    cache.set(CLAVE_CACHE, estado, SEGUNDOS_CACHE)
    return estado


def olvidar_estado_limite():
    """Tras un envío masivo el estado cambia: la próxima consulta va a Twilio."""
    cache.delete(CLAVE_CACHE)
