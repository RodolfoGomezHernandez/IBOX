"""
Validación segura de archivos adjuntos para Solicitudes de Tareas y Chat Corporativo.

Verifica tamaño máximo (10 MB), extensión permitida y firma de bytes mágicos reales
(incluyendo inspección interna de paquetes OOXML para DOCX y XLSX) para prevenir
carga de ejecutables, scripts o archivos falsificados.
"""

import io
import os
import zipfile
from typing import Tuple
from django.core.exceptions import ValidationError

MAX_TAMANO_ADJUNTO_BYTES = 10 * 1024 * 1024  # 10 MB

EXTENSIONES_PERMITIDAS = {
    '.pdf': 'application/pdf',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
}


def _sanitizar_nombre_archivo(nombre: str) -> str:
    base = os.path.basename((nombre or '').replace('\\', '/')).strip()
    if not base:
        return 'archivo'
    # Eliminar caracteres de control o separadores peligrosos
    limpio = ''.join(ch for ch in base if ch.isprintable() and ch not in {'/', '\\', '\x00'})
    return limpio[:255] or 'archivo'


def _validar_ooxml(contenido_bytes: bytes, extension: str) -> bool:
    """Verifica que un archivo .docx o .xlsx sea un paquete OOXML válido y no un ZIP arbitrario."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenido_bytes)) as zf:
            nombres = set(zf.namelist())
            if '[Content_Types].xml' not in nombres:
                return False
            if extension == '.docx':
                return any(n.startswith('word/') for n in nombres)
            if extension == '.xlsx':
                return any(n.startswith('xl/') for n in nombres)
            return False
    except (zipfile.BadZipFile, OSError, ValueError):
        return False


def _validar_magic_bytes(cabecera: bytes, extension: str, archivo) -> bool:
    if extension == '.pdf':
        return cabecera.startswith(b'%PDF-')
    if extension == '.png':
        return cabecera.startswith(b'\x89PNG\r\n\x1a\n')
    if extension in {'.jpg', '.jpeg'}:
        return cabecera.startswith(b'\xff\xd8\xff')
    if extension == '.webp':
        return len(cabecera) >= 12 and cabecera[:4] == b'RIFF' and cabecera[8:12] == b'WEBP'
    if extension in {'.docx', '.xlsx'}:
        if not cabecera.startswith(b'PK\x03\x04'):
            return False
        pos = archivo.tell() if hasattr(archivo, 'tell') else 0
        try:
            archivo.seek(0)
            contenido = archivo.read()
        finally:
            archivo.seek(pos)
        return _validar_ooxml(contenido, extension)
    return False


def validar_adjunto_seguro(archivo) -> Tuple[str, str, int]:
    """
    Valida un UploadedFile y retorna (nombre_original_sanitizado, mime_type_seguro, tamano_bytes).
    Lanza django.core.exceptions.ValidationError si no cumple la política de seguridad.
    """
    if not archivo:
        raise ValidationError('No se recibió ningún archivo.')

    nombre_limpio = _sanitizar_nombre_archivo(getattr(archivo, 'name', ''))
    ext = os.path.splitext(nombre_limpio)[1].lower()

    if ext not in EXTENSIONES_PERMITIDAS:
        permitidos = ', '.join(sorted(EXTENSIONES_PERMITIDAS.keys()))
        raise ValidationError(
            f'Formato de archivo no permitido ({ext or "sin extensión"}). Formatos aceptados: {permitidos}.'
        )

    tamano = getattr(archivo, 'size', None)
    if tamano is None:
        pos = archivo.tell() if hasattr(archivo, 'tell') else 0
        archivo.seek(0, os.SEEK_END)
        tamano = archivo.tell()
        archivo.seek(pos)

    if tamano <= 0:
        raise ValidationError('El archivo adjunto está vacío.')

    if tamano > MAX_TAMANO_ADJUNTO_BYTES:
        raise ValidationError('El archivo excede el tamaño máximo permitido de 10 MB.')

    pos_actual = archivo.tell() if hasattr(archivo, 'tell') else 0
    try:
        archivo.seek(0)
        cabecera = archivo.read(32)
    finally:
        archivo.seek(pos_actual)

    if not _validar_magic_bytes(cabecera, ext, archivo):
        raise ValidationError(
            'El contenido real del archivo no coincide con su extensión o está dañado.'
        )

    return nombre_limpio, EXTENSIONES_PERMITIDAS[ext], int(tamano)
