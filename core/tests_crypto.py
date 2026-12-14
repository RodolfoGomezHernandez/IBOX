from datetime import date
import io
from pathlib import Path
import tempfile

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from PIL import Image

from apps.administracion_finanzas.personas.models import Candidato, EventoCandidato
from apps.administracion_finanzas.personas.telefono import buscar_duplicado_telefono
from apps.administracion_finanzas.rrhh.models import Colaborador, PersonaBloqueada
from core.crypto import (
    ENC_PREFIX,
    FILE_ENC_MAGIC,
    EncryptedFileSystemStorage,
    blind_index_telefono,
    decrypt_value,
    encrypt_value,
    is_encrypted,
    is_encrypted_bytes,
    rotate_value,
)


class CryptoCoreTests(TestCase):
    def setUp(self):
        self.key1 = Fernet.generate_key().decode('ascii')
        self.key2 = Fernet.generate_key().decode('ascii')

    def test_encrypt_decrypt_roundtrip_and_idempotency(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            cifrado = encrypt_value('1234567890')
            self.assertTrue(is_encrypted(cifrado))
            self.assertTrue(cifrado.startswith(ENC_PREFIX))
            self.assertNotIn('1234567890', cifrado)
            self.assertEqual(decrypt_value(cifrado), '1234567890')
            # No cifra doblemente
            self.assertEqual(encrypt_value(cifrado), cifrado)

    def test_empty_and_none_values_are_not_encrypted(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            self.assertIsNone(encrypt_value(None))
            self.assertEqual(encrypt_value(''), '')
            self.assertIsNone(decrypt_value(None))
            self.assertEqual(decrypt_value(''), '')

    def test_plaintext_fallback_and_missing_key_error(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            self.assertEqual(decrypt_value('TEXTO_PLANO_LEGADO'), 'TEXTO_PLANO_LEGADO')

        with override_settings(FIELD_ENCRYPTION_KEYS=[]):
            with self.assertRaises(ImproperlyConfigured):
                encrypt_value('secreto')

    def test_model_fields_stored_encrypted_in_raw_sql_and_readable_via_orm(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            colab = Colaborador.objects.create(
                rut='11.111.111-1',
                nombre_completo='JUAN PEREZ TEST',
                banco='BANCO_ESTADO',
                tipo_cuenta='RUT',
                numero_cuenta='11111111',
                sistema_salud='ISAPRE',
                isapre='COLMENA',
                sindicato='SINDICATO CENTRAL',
                motivo_fuero='FUERO SINDICAL',
                motivo_bloqueo='MOTIVO RESERVADO',
            )
            cand = Candidato.objects.create(
                rut='22.222.222-2',
                nombres='MARIA',
                primer_apellido='LOPEZ',
                telefono='+56912345678',
                banco='SANTANDER',
                numero_cuenta='987654321',
                tipo_discapacidad='SI_RND',
                motivo_bloqueo='DETALLE INTERNO',
            )
            evento = EventoCandidato.objects.create(
                candidato=cand,
                tipo_evento='OBSERVACION',
                descripcion='OBSERVACION CONFIDENCIAL',
            )
            bloqueado = PersonaBloqueada.objects.create(
                rut='33.333.333-3',
                nombre_completo='PEDRO BLOQUEADO',
                motivo='INCIDENTE INTERNO GRAVE',
            )

            # Verificar en SQL crudo que los valores NO están en texto plano
            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT numero_cuenta, sindicato, motivo_fuero, isapre FROM dotacion_colaborador WHERE rut = %s',
                    [colab.rut],
                )
                row_col = cursor.fetchone()
                for raw_val in row_col:
                    self.assertTrue(is_encrypted(raw_val))
                self.assertNotIn('11111111', row_col[0])
                self.assertNotIn('SINDICATO', row_col[1])

                cursor.execute(
                    'SELECT numero_cuenta, tipo_discapacidad FROM reclutamiento_candidato WHERE id = %s',
                    [cand.id],
                )
                row_cand = cursor.fetchone()
                self.assertTrue(is_encrypted(row_cand[0]))
                self.assertTrue(is_encrypted(row_cand[1]))

                cursor.execute(
                    'SELECT descripcion FROM reclutamiento_eventocandidato WHERE id = %s',
                    [evento.id],
                )
                self.assertTrue(is_encrypted(cursor.fetchone()[0]))

                cursor.execute(
                    'SELECT motivo FROM dotacion_personabloqueada WHERE id = %s',
                    [bloqueado.id],
                )
                self.assertTrue(is_encrypted(cursor.fetchone()[0]))

            # Verificar lectura transparente por ORM y choices display
            colab_db = Colaborador.objects.get(pk=colab.rut)
            self.assertEqual(colab_db.numero_cuenta, '11111111')
            self.assertEqual(colab_db.sindicato, 'SINDICATO CENTRAL')
            self.assertEqual(colab_db.get_isapre_display(), 'Colmena')
            self.assertEqual(colab_db.get_banco_display(), 'BancoEstado')

            cand_db = Candidato.objects.get(pk=cand.id)
            self.assertEqual(cand_db.numero_cuenta, '987654321')
            self.assertEqual(cand_db.get_tipo_discapacidad_display(), 'Sí, con credencial RND / COMPIN')

    def test_key_rotation_command(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            colab = Colaborador.objects.create(
                rut='44.444.444-4',
                nombre_completo='ROTACION TEST',
                numero_cuenta='555666777',
            )
            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT numero_cuenta FROM dotacion_colaborador WHERE rut = %s',
                    [colab.rut],
                )
                token_anterior = cursor.fetchone()[0]

        # Rotar: key2 nueva (primaria), key1 anterior (respaldo de descifrado)
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key2, self.key1]):
            call_command('encriptar_datos_sensibles', rotar_llaves=True)

            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT numero_cuenta FROM dotacion_colaborador WHERE rut = %s',
                    [colab.rut],
                )
                token_nuevo = cursor.fetchone()[0]
            self.assertNotEqual(token_anterior, token_nuevo)
            self.assertTrue(is_encrypted(token_nuevo))

        # Ya se puede retirar key1 y seguir descifrando solo con key2
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key2]):
            colab_db = Colaborador.objects.get(pk=colab.rut)
            self.assertEqual(colab_db.numero_cuenta, '555666777')

        # Validar helper rotate_value
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key2, self.key1]):
            self.assertTrue(is_encrypted(rotate_value(token_anterior)))

    def test_encrypted_date_email_address_and_blind_index_telefono(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1]):
            cand = Candidato.objects.create(
                rut='55.555.555-5',
                nombres='ANA',
                primer_apellido='SILVA',
                fecha_nacimiento=date(1995, 6, 15),
                telefono='+56987654321',
                email='ana.silva@example.com',
                direccion='AV. SIEMPRE VIVA',
                numero='742',
                sector='CENTRO',
                contacto_emergencia_nombre='CARLOS SILVA',
                contacto_emergencia_telefono='+56911223344',
            )

            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT fecha_nacimiento, telefono, telefono_hash, email, direccion, '
                    'contacto_emergencia_nombre FROM reclutamiento_candidato WHERE id = %s',
                    [cand.id],
                )
                f_nac, tel, tel_hash, email_raw, dir_raw, em_nom = cursor.fetchone()
                for val in (f_nac, tel, email_raw, dir_raw, em_nom):
                    self.assertTrue(is_encrypted(val))
                self.assertNotIn('1995', f_nac)
                self.assertNotIn('87654321', tel)
                self.assertNotIn('ana.silva', email_raw)
                self.assertEqual(tel_hash, blind_index_telefono('+56987654321'))

            cand_db = Candidato.objects.get(pk=cand.id)
            self.assertEqual(cand_db.fecha_nacimiento, date(1995, 6, 15))
            self.assertIsNotNone(cand_db.edad)
            self.assertEqual(cand_db.telefono, '+56987654321')
            self.assertEqual(cand_db.email, 'ana.silva@example.com')
            self.assertEqual(cand_db.direccion, 'AV SIEMPRE VIVA')

            # La detección de teléfono duplicado debe encontrar el registro vía telefono_hash
            duplicado = buscar_duplicado_telefono('987654321', excluir_rut='99.999.999-9')
            self.assertIsNotNone(duplicado)
            self.assertTrue(duplicado['existe'])
            self.assertEqual(duplicado['rut'], cand.rut)

    def test_encrypted_image_storage_and_authenticated_media_view(self):
        buf = io.BytesIO()
        Image.new('RGB', (8, 8), color=(30, 90, 200)).save(buf, format='PNG')
        png_bytes = buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(FIELD_ENCRYPTION_KEYS=[self.key1], MEDIA_ROOT=tmp_media):
                storage = EncryptedFileSystemStorage(location=tmp_media)
                saved_name = storage.save('candidatos/selfies/test_selfie.png', ContentFile(png_bytes))

                # En disco los bytes deben estar cifrados y no contener cabecera PNG
                disk_bytes = (Path(tmp_media) / saved_name).read_bytes()
                self.assertTrue(is_encrypted_bytes(disk_bytes))
                self.assertTrue(disk_bytes.startswith(FILE_ENC_MAGIC))
                self.assertFalse(disk_bytes.startswith(b'\x89PNG'))

                # Al abrir vía storage se descifran los bytes exactos
                with storage.open(saved_name, 'rb') as f:
                    self.assertEqual(f.read(), png_bytes)

                # La URL generada apunta a /media-segura/
                url = storage.url(saved_name)
                self.assertEqual(url, f'/media-segura/{saved_name}')

                # Sin login: redirige a login (302)
                resp_anon = self.client.get(url)
                self.assertEqual(resp_anon.status_code, 302)

                # Con login: devuelve imagen PNG descifrada y bloquea carpetas no autorizadas / traversal
                user = User.objects.create_user(username='crypto_tester', password='Password123!')
                self.client.force_login(user)

                # Usar el storage global apuntando a tmp_media vía settings.MEDIA_ROOT
                resp_ok = self.client.get(url)
                self.assertEqual(resp_ok.status_code, 200)
                self.assertEqual(resp_ok['Content-Type'], 'image/png')
                self.assertEqual(resp_ok['Cache-Control'], 'private, no-store')
                self.assertEqual(b''.join(resp_ok.streaming_content), png_bytes)

                # Bloquea prefijo no permitido y traversal
                self.assertEqual(self.client.get('/media-segura/reclutamiento/fondos/bg.png').status_code, 404)
                self.assertEqual(self.client.get('/media-segura/candidatos/../../.env').status_code, 404)

                # Probar comando encriptar_imagenes_sensibles sobre archivo en claro legacy
                legacy_path = Path(tmp_media) / 'colaboradores' / 'fotos' / 'legacy.png'
                legacy_path.parent.mkdir(parents=True, exist_ok=True)
                legacy_path.write_bytes(png_bytes)
                self.assertFalse(is_encrypted_bytes(legacy_path.read_bytes()))

                call_command('encriptar_imagenes_sensibles')
                self.assertTrue(is_encrypted_bytes(legacy_path.read_bytes()))

                # Rotar llave de imágenes
                with override_settings(FIELD_ENCRYPTION_KEYS=[self.key2, self.key1], MEDIA_ROOT=tmp_media):
                    call_command('encriptar_imagenes_sensibles', rotar_llaves=True)

                with override_settings(FIELD_ENCRYPTION_KEYS=[self.key2], MEDIA_ROOT=tmp_media):
                    with storage.open('colaboradores/fotos/legacy.png', 'rb') as f:
                        self.assertEqual(f.read(), png_bytes)
