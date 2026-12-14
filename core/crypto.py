"""
Módulo transversal de cifrado simétrico autenticado a nivel de campo para Nimbus ERP.

Usa Fernet / MultiFernet (AES-128-CBC + HMAC-SHA256) de la librería `cryptography`.
- Las llaves se leen exclusivamente desde `settings.FIELD_ENCRYPTION_KEYS` (variable de entorno).
- Soporta rotación de llaves sin pérdida de datos: la primera llave cifra; todas descifran.
- Compatible con SQLite (desarrollo local) y PostgreSQL (producción).
- Valores vacíos (`None` y `""`) no se cifran para preservar filtros `isnull` y cadenas vacías.
- Valores en texto plano existentes se leen de forma transparente hasta ejecutar el comando
  `python manage.py encriptar_datos_sensibles`.
"""

from datetime import date, datetime
from functools import lru_cache
import hashlib
import hmac
import re

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django import forms
from django.conf import settings
from django.core import validators
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.utils.deconstruct import deconstructible

ENC_PREFIX = 'enc::v1::'
FILE_ENC_MAGIC = b'NMBENC1\x00'


@lru_cache(maxsize=8)
def _build_multifernet(keys_tuple):
    fernets = []
    for raw_key in keys_tuple:
        key_str = str(raw_key).strip()
        if not key_str:
            continue
        try:
            fernets.append(Fernet(key_str.encode('utf-8')))
        except Exception as exc:
            raise ImproperlyConfigured(
                'Una de las llaves en FIELD_ENCRYPTION_KEYS no tiene formato Fernet válido.'
            ) from exc
    if not fernets:
        raise ImproperlyConfigured(
            'FIELD_ENCRYPTION_KEYS no está configurado. Defina al menos una llave Fernet '
            'en las variables de entorno (.env).'
        )
    return MultiFernet(fernets)


def get_fernet():
    """Retorna la instancia MultiFernet configurada desde settings.FIELD_ENCRYPTION_KEYS."""
    keys = getattr(settings, 'FIELD_ENCRYPTION_KEYS', None)
    if not keys:
        raise ImproperlyConfigured(
            'FIELD_ENCRYPTION_KEYS no está configurado en settings. '
            'Genere una llave Fernet y agréguela en el archivo .env.'
        )
    if isinstance(keys, str):
        keys = [k.strip() for k in keys.split(',') if k.strip()]
    return _build_multifernet(tuple(keys))


def is_encrypted(value):
    """Indica si el valor ya posee el prefijo de texto cifrado de Nimbus ERP."""
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def encrypt_value(value):
    """Cifra un string no vacío usando la llave primaria vigente."""
    if value is None or value == '':
        return value
    text = str(value)
    if text.startswith(ENC_PREFIX):
        return text
    token = get_fernet().encrypt(text.encode('utf-8')).decode('ascii')
    return f'{ENC_PREFIX}{token}'


def decrypt_value(value):
    """Descifra un valor cifrado; si está en texto plano (pre-migración), lo retorna intacto."""
    if value is None or value == '':
        return value
    if not isinstance(value, str):
        return value
    if not value.startswith(ENC_PREFIX):
        return value
    token = value[len(ENC_PREFIX):]
    try:
        return get_fernet().decrypt(token.encode('ascii')).decode('utf-8')
    except InvalidToken as exc:
        raise ValueError(
            'No se pudo descifrar un dato sensible en la base de datos. '
            'Verifique que FIELD_ENCRYPTION_KEYS contenga la llave correcta.'
        ) from exc


def rotate_value(value):
    """Re-cifra un valor usando la llave primaria actual (soporte de rotación MultiFernet)."""
    if value is None or value == '':
        return value
    text = str(value)
    if not text.startswith(ENC_PREFIX):
        return encrypt_value(text)
    token = text[len(ENC_PREFIX):]
    rotated = get_fernet().rotate(token.encode('ascii')).decode('ascii')
    return f'{ENC_PREFIX}{rotated}'


def _get_blind_index_key():
    """Retorna la llave HMAC para índices ciegos (dedicada o derivada de la llave primaria)."""
    explicit = getattr(settings, 'BLIND_INDEX_KEY', None)
    if explicit:
        return str(explicit).strip().encode('utf-8')
    keys = getattr(settings, 'FIELD_ENCRYPTION_KEYS', None)
    if isinstance(keys, str):
        keys = [k.strip() for k in keys.split(',') if k.strip()]
    if not keys:
        raise ImproperlyConfigured('FIELD_ENCRYPTION_KEYS no está configurado en settings.')
    # Derivación determinista separada del propósito de cifrado Fernet
    return hashlib.sha256(f'nimbus-blind-index::{keys[0]}'.encode('utf-8')).digest()


def blind_index_telefono(telefono_raw):
    """
    Calcula un índice ciego HMAC-SHA256 sobre los últimos 9 dígitos del teléfono chileno.
    Permite detectar duplicados exactos sin almacenar el número en texto plano.
    """
    if not telefono_raw:
        return ''
    digitos = re.sub(r'\D', '', str(telefono_raw))
    if len(digitos) < 8:
        return ''
    ultimos_9 = digitos[-9:] if len(digitos) >= 9 else f'9{digitos[-8:]}'
    return hmac.new(_get_blind_index_key(), ultimos_9.encode('utf-8'), hashlib.sha256).hexdigest()


class _EncryptedFieldMixin:
    """Mixin base para campos Django cifrados en reposo en la base de datos."""

    def from_db_value(self, value, expression, connection):
        return decrypt_value(value)

    def to_python(self, value):
        if value is None:
            return value
        if is_encrypted(value):
            return decrypt_value(value)
        return super().to_python(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or value == '':
            return value
        return encrypt_value(value)


class EncryptedCharField(_EncryptedFieldMixin, models.TextField):
    """
    Campo de texto corto cifrado en base de datos.

    Se almacena como columna TEXT en SQL para no truncar el token cifrado,
    pero se comporta como CharField en formularios Django (TextInput o Select si tiene choices).
    """

    description = 'Texto corto cifrado (Fernet AES+HMAC)'

    def get_internal_type(self):
        return 'TextField'

    def formfield(self, **kwargs):
        defaults = {'form_class': forms.CharField}
        if not self.choices:
            defaults['widget'] = forms.TextInput
        defaults.update(kwargs)
        return super().formfield(**defaults)


class EncryptedTextField(_EncryptedFieldMixin, models.TextField):
    """Campo de texto largo cifrado en base de datos (Textarea en formularios)."""

    description = 'Texto largo cifrado (Fernet AES+HMAC)'

    def get_internal_type(self):
        return 'TextField'


class EncryptedEmailField(EncryptedCharField):
    """Campo de correo electrónico cifrado en base de datos con validación de email."""

    default_validators = [validators.validate_email]
    description = 'Correo electrónico cifrado (Fernet AES+HMAC)'

    def formfield(self, **kwargs):
        defaults = {'form_class': forms.EmailField}
        defaults.update(kwargs)
        return super().formfield(**defaults)


class EncryptedDateField(models.TextField):
    """
    Campo de fecha (YYYY-MM-DD) cifrado en base de datos como columna TEXT.
    Retorna objetos `datetime.date` en Python y usa `forms.DateField` en formularios.
    """

    description = 'Fecha cifrada (Fernet AES+HMAC)'

    def get_internal_type(self):
        return 'TextField'

    def from_db_value(self, value, expression, connection):
        if value is None or value == '':
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        raw = decrypt_value(value)
        if not raw:
            return None
        parsed = parse_date(str(raw).strip()[:10])
        return parsed

    def to_python(self, value):
        if value is None or value == '':
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        text = decrypt_value(value) if is_encrypted(value) else str(value).strip()
        if not text:
            return None
        parsed = parse_date(text[:10])
        if parsed is None:
            raise ValidationError(
                'Ingrese una fecha válida en formato AAAA-MM-DD.',
                code='invalid_date',
            )
        return parsed

    def get_prep_value(self, value):
        if value is None or value == '':
            return None
        if isinstance(value, datetime):
            value = value.date()
        if isinstance(value, date):
            iso = value.isoformat()
        else:
            text = str(value).strip()
            if is_encrypted(text):
                return text
            parsed = parse_date(text[:10])
            iso = parsed.isoformat() if parsed else text
        return encrypt_value(iso)

    def value_to_string(self, obj):
        val = self.value_from_object(obj)
        return '' if val is None else val.isoformat()

    def formfield(self, **kwargs):
        defaults = {'form_class': forms.DateField}
        defaults.update(kwargs)
        return models.Field.formfield(self, **defaults)


# ── Cifrado de archivos e imágenes en disco ──────────────────────────────────


def is_encrypted_bytes(data):
    """Indica si un buffer binario ya posee la cabecera de archivo cifrado Nimbus ERP."""
    return isinstance(data, (bytes, bytearray)) and bytes(data).startswith(FILE_ENC_MAGIC)


def encrypt_bytes(data):
    """Cifra bytes con Fernet anteponiendo FILE_ENC_MAGIC (idempotente)."""
    if not data:
        return data
    raw = bytes(data)
    if raw.startswith(FILE_ENC_MAGIC):
        return raw
    token = get_fernet().encrypt(raw)
    return FILE_ENC_MAGIC + token


def decrypt_bytes(data):
    """Descifra bytes con cabecera FILE_ENC_MAGIC; si están en claro (pre-migración), los retorna intactos."""
    if not data:
        return data
    raw = bytes(data)
    if not raw.startswith(FILE_ENC_MAGIC):
        return raw
    token = raw[len(FILE_ENC_MAGIC):]
    try:
        return get_fernet().decrypt(token)
    except InvalidToken as exc:
        raise ValueError(
            'No se pudo descifrar un archivo sensible en media/. '
            'Verifique FIELD_ENCRYPTION_KEYS.'
        ) from exc


def rotate_bytes(data):
    """Re-cifra un archivo binario usando la llave primaria vigente."""
    if not data:
        return data
    raw = bytes(data)
    if not raw.startswith(FILE_ENC_MAGIC):
        return encrypt_bytes(raw)
    token = raw[len(FILE_ENC_MAGIC):]
    rotated = get_fernet().rotate(token)
    return FILE_ENC_MAGIC + rotated


@deconstructible
class EncryptedFileSystemStorage(FileSystemStorage):
    """
    Almacenamiento en disco con cifrado transparente Fernet / MultiFernet.

    - Cifra los bytes antes de escribirlos en MEDIA_ROOT.
    - Descifra al vuelo en `_open()`, manteniendo compatibilidad con archivos legacy en claro.
    - Expone las URLs a través de `/media-segura/<ruta>` (vista autenticada) en lugar de `/media/`.
    """

    def _save(self, name, content):
        if hasattr(content, 'seek'):
            try:
                content.seek(0)
            except Exception:
                pass
        raw = content.read()
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        cifrado = encrypt_bytes(raw)
        return super()._save(name, ContentFile(cifrado))

    def _open(self, name, mode='rb'):
        with super()._open(name, 'rb') as f:
            raw = f.read()
        plano = decrypt_bytes(raw)
        return ContentFile(plano, name=name)

    def url(self, name):
        ruta = str(name or '').replace('\\', '/').lstrip('/')
        if not ruta:
            return ''
        try:
            return reverse('servir_archivo_cifrado', kwargs={'ruta': ruta})
        except Exception:
            return f'/media-segura/{ruta}'


encrypted_media_storage = EncryptedFileSystemStorage()
