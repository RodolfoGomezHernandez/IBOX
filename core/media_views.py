"""
Vista autenticada para servir archivos e imágenes sensibles cifradas en disco (`MEDIA_ROOT`).

Impide el acceso anónimo y bloquea intentos de Path Traversal restringiendo
exclusivamente a los directorios sensibles autorizados.
"""

import mimetypes
import posixpath

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404

from core.crypto import encrypted_media_storage

PREFIJOS_SENSIBLES_PERMITIDOS = (
    'candidatos/',
    'colaboradores/',
    'bloqueados/',
)


def _detectar_content_type(contenido_bytes, nombre_archivo):
    if contenido_bytes.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if contenido_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if contenido_bytes.startswith(b'RIFF') and contenido_bytes[8:12] == b'WEBP':
        return 'image/webp'
    if contenido_bytes.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if contenido_bytes.startswith(b'%PDF-'):
        return 'application/pdf'
    guessed, _ = mimetypes.guess_type(nombre_archivo)
    return guessed or 'application/octet-stream'


@login_required
def servir_archivo_cifrado(request, ruta):
    """Descifra al vuelo y sirve una imagen/archivo sensible solo a usuarios autenticados."""
    if not ruta or '\x00' in ruta:
        raise Http404('Archivo no encontrado.')

    ruta_norm = posixpath.normpath(str(ruta).replace('\\', '/')).lstrip('/')
    if (
        not ruta_norm
        or ruta_norm.startswith('..')
        or '/..' in ruta_norm
        or not ruta_norm.startswith(PREFIJOS_SENSIBLES_PERMITIDOS)
    ):
        raise Http404('Archivo no autorizado.')

    if not encrypted_media_storage.exists(ruta_norm):
        raise Http404('Archivo no encontrado.')

    try:
        archivo = encrypted_media_storage.open(ruta_norm, 'rb')
        cabecera = archivo.read(16)
        archivo.seek(0)
    except Exception:
        raise Http404('No se pudo leer el archivo.')

    content_type = _detectar_content_type(cabecera, ruta_norm)
    response = FileResponse(archivo, as_attachment=False, content_type=content_type)
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
