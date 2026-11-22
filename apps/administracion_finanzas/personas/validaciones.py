"""
Validación y normalización de los datos que entran a Reclutamiento.

Todas las puertas de entrada (portal público, mantenedor, carga masiva de
Excel, carga por RUTs) deben pasar por aquí. Reclutamiento y Dotación
comparten personas, así que el RUT se guarda con el mismo formato canónico
que usa Dotación (``dotacion.rut.formatear_rut``) para que ambas apps
puedan cruzarse sin adivinar variantes.
"""

import re
import unicodedata

from django.core.exceptions import ValidationError

from apps.administracion_finanzas.rrhh.rut import es_rut_valido, formatear_rut

# Se conservan letras, dígitos, espacios y la Ñ. Todo lo demás se elimina.
CARACTERES_NO_PERMITIDOS = re.compile(r'[^A-Z0-9Ñ ]')
CARACTERES_NO_PERMITIDOS_EXTENDIDO = re.compile(r'[^A-Z0-9Ñ \.\-]')


def normalizar_texto_etl(texto, permitir_guion_punto=False):
    """
    Deja un texto en el formato estándar de la base: MAYÚSCULAS, sin tildes
    ni caracteres especiales, conservando la Ñ y los espacios simples.
    Si permitir_guion_punto=True, conserva además puntos y guiones (útil para períodos como 2026-2027 o abreviaturas).

    Ej: 'Avenida Único #123' -> 'AVENIDA UNICO 123'
    """
    if not texto:
        return ''

    texto = str(texto).upper()

    # Separa los acentos de su letra base para poder descartarlos, pero
    # protege la Ñ (que en NFD se descompone en N + tilde).
    texto = texto.replace('Ñ', '\x00')
    texto = ''.join(
        c for c in unicodedata.normalize('NFD', texto)
        if unicodedata.category(c) != 'Mn'
    )
    texto = texto.replace('\x00', 'Ñ')

    rx = CARACTERES_NO_PERMITIDOS_EXTENDIDO if permitir_guion_punto else CARACTERES_NO_PERMITIDOS
    texto = rx.sub(' ', texto)
    return ' '.join(texto.split())


def normalizar_rut(rut_raw, obligatorio=True):
    """
    Valida el dígito verificador y devuelve el RUT en formato canónico
    ('12.345.678-5'), el mismo que usa Dotación.

    Lanza ValidationError si el RUT no es real. Con obligatorio=False, un
    valor vacío devuelve '' en lugar de fallar.
    """
    if not rut_raw or not str(rut_raw).strip():
        if obligatorio:
            raise ValidationError('El RUT es obligatorio.')
        return ''

    if not es_rut_valido(rut_raw):
        raise ValidationError(
            f"El RUT '{rut_raw}' no es válido: el dígito verificador no corresponde."
        )

    return formatear_rut(rut_raw)


def normalizar_rut_silencioso(rut_raw):
    """
    Versión para procesos masivos: devuelve el RUT canónico o '' si es
    inválido, sin lanzar excepción. Quien la usa debe reportar el descarte.
    """
    try:
        return normalizar_rut(rut_raw)
    except ValidationError:
        return ''


def limpiar_param_plantilla(valor):
    """
    Deja un parámetro de plantilla en el formato que acepta WhatsApp.

    WhatsApp no admite saltos de línea, tabulaciones ni más de 4 espacios
    seguidos dentro de un parámetro, y rechaza la plantilla COMPLETA con
    "Required parameter is missing" si alguno llega vacío.
    """
    return ' '.join(str(valor or '').split())


def obtener_nombre_saludo(candidato):
    """
    Nombre a usar en el saludo del mensaje.

    Usa 'nombres' y, si viene vacío, cae al primer nombre de
    'nombre_completo': los candidatos cargados por RUT o por el bot suelen
    tener solo ese campo, y un saludo vacío hace fallar todo el envío.
    """
    if candidato.nombres:
        return limpiar_param_plantilla(candidato.nombres)

    partes = limpiar_param_plantilla(candidato.nombre_completo).split()
    return partes[0] if partes else ''


def validar_orden_seguimiento(fue_llamado, confirmo_asistencia, se_presento):
    """
    El seguimiento es una escalera: no se puede confirmar asistencia sin
    haber llamado, ni registrar que se presentó sin confirmación previa.

    Devuelve un mensaje de error, o None si la combinación es coherente.
    """
    if se_presento and not confirmo_asistencia:
        return 'No se puede marcar "Se presentó" sin haber confirmado la asistencia.'
    if confirmo_asistencia and not fue_llamado:
        return 'No se puede marcar "Confirmó asistencia" sin haber marcado "Llamado".'
    return None


def partir_nombre(nombre_completo):
    """
    Divide un nombre completo en (nombres, primer_apellido, segundo_apellido).
    Si tiene más de 2 palabras, asume que las dos últimas son los apellidos.
    Si tiene 2 palabras, asume que son nombre y primer apellido.
    Si tiene 1 palabra, asume que es el nombre.
    """
    partes = (nombre_completo or '').strip().split()
    if len(partes) > 2:
        return ' '.join(partes[:-2]), partes[-2], partes[-1]
    if len(partes) == 2:
        return partes[0], partes[1], ''
    return (partes[0] if partes else ''), '', ''



def normalizar_hora_citacion(texto):
    """
    Normaliza el horario de citación a formato estándar 24 horas HH:MM (ej: 08:00, 14:30).
    Acepta formatos variados como: '07AM', '07:0 AM', '07:00 horas', '08.00 AM',
    '8:00', '14:30 PM', etc.
    Devuelve '' si el valor es vacío o nulo.
    """
    if not texto:
        return ''
    raw = str(texto).strip().upper()
    if not raw:
        return ''

    import re

    # 1. Coincidencia exacta HH:MM estándar
    m_simple = re.match(r'^(\d{1,2}):(\d{2})$', raw)
    if m_simple:
        h, mn = int(m_simple.group(1)), int(m_simple.group(2))
        if 0 <= h <= 23 and 0 <= mn <= 59:
            return f'{h:02d}:{mn:02d}'

    # 2. Búsqueda con expresión regular flexible
    m = re.search(r'(\d{1,2})(?:[:.](\d{1,2}))?\s*(AM|PM|HRS|HORAS)?', raw)
    if not m:
        return raw

    try:
        h = int(m.group(1))
        min_str = m.group(2)
        if not min_str:
            mins = 0
        elif len(min_str) == 1:
            mins = int(min_str) * 10
        else:
            mins = int(min_str)

        meridiano = (m.group(3) or '').upper()
        if meridiano == 'PM' and h < 12:
            h += 12
        elif meridiano == 'AM' and h == 12:
            h = 0

        if 0 <= h <= 23 and 0 <= mins <= 59:
            return f'{h:02d}:{mins:02d}'
    except (ValueError, TypeError):
        pass

    return raw


EDAD_MINIMA_POSTULACION = 18


def cumple_mayoria_edad_por_mes(fecha_nacimiento, hoy=None):
    """
    Indica si la persona alcanza la mayoría de edad según la regla por mes:
    puede postular desde el primer día del mes en que cumple 18 años, sin
    esperar el día exacto (ej: quien nace el 25/11/2008 puede postular desde
    el 01/11/2026). Sin fecha de nacimiento no se bloquea.
    """
    if not fecha_nacimiento:
        return True
    if hoy is None:
        from django.utils import timezone
        hoy = timezone.localdate()
    meses = (hoy.year - fecha_nacimiento.year) * 12 + (hoy.month - fecha_nacimiento.month)
    return meses >= EDAD_MINIMA_POSTULACION * 12
