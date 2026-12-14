"""
Comando de gestión para cifrar en reposo las imágenes y archivos sensibles
almacenados en `MEDIA_ROOT` bajo `candidatos/`, `colaboradores/` y `bloqueados/`.

Uso:
    python manage.py encriptar_imagenes_sensibles --verificar
    python manage.py encriptar_imagenes_sensibles
    python manage.py encriptar_imagenes_sensibles --rotar-llaves
"""

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.crypto import (
    encrypt_bytes,
    get_fernet,
    is_encrypted_bytes,
    rotate_bytes,
)

CARPETAS_SENSIBLES = ('candidatos', 'colaboradores', 'bloqueados')


class Command(BaseCommand):
    help = 'Cifra en disco las imágenes sensibles de personas o rota sus llaves Fernet.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--verificar',
            action='store_true',
            help='Solo audita cuántos archivos están cifrados vs en claro sin modificar el disco.',
        )
        parser.add_argument(
            '--rotar-llaves',
            action='store_true',
            help='Re-cifra los archivos ya cifrados con la llave primaria actual de FIELD_ENCRYPTION_KEYS.',
        )

    def handle(self, *args, **options):
        verificar = options['verificar']
        rotar = options['rotar_llaves']

        get_fernet()

        media_root = Path(settings.MEDIA_ROOT)
        if not media_root.exists():
            self.stdout.write(self.style.WARNING('MEDIA_ROOT no existe aún; no hay archivos que procesar.'))
            return

        total_planos = 0
        total_cifrados = 0
        total_actualizados = 0

        for carpeta in CARPETAS_SENSIBLES:
            dir_path = media_root / carpeta
            if not dir_path.exists():
                self.stdout.write(f'  media/{carpeta}/: 0 archivos')
                continue

            planos = 0
            cifrados = 0
            actualizados = 0

            for file_path in dir_path.rglob('*'):
                if not file_path.is_file() or file_path.name.endswith('.enc_tmp'):
                    continue
                data = file_path.read_bytes()
                if not data:
                    continue

                if is_encrypted_bytes(data):
                    cifrados += 1
                    if not verificar and rotar:
                        nuevo = rotate_bytes(data)
                        tmp_path = file_path.with_name(file_path.name + '.enc_tmp')
                        tmp_path.write_bytes(nuevo)
                        os.replace(tmp_path, file_path)
                        actualizados += 1
                else:
                    planos += 1
                    if not verificar:
                        nuevo = encrypt_bytes(data)
                        tmp_path = file_path.with_name(file_path.name + '.enc_tmp')
                        tmp_path.write_bytes(nuevo)
                        os.replace(tmp_path, file_path)
                        actualizados += 1

            total_planos += planos
            total_cifrados += cifrados
            total_actualizados += actualizados

            self.stdout.write(
                f'  media/{carpeta}/: total={planos + cifrados} | '
                f'cifrados={cifrados}, en_claro={planos}'
                + (f', actualizados={actualizados}' if not verificar else '')
            )

        if verificar:
            if total_planos == 0:
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Auditoría OK: 0 imágenes en claro ({total_cifrados} archivos cifrados).'
                    )
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f'Pendientes de cifrar: {total_planos} imágenes en claro '
                        f'({total_cifrados} ya cifradas).'
                    )
                )
        else:
            accion = 'Rotación de imágenes completada' if rotar else 'Cifrado de imágenes completado'
            self.stdout.write(
                self.style.SUCCESS(
                    f'{accion}: {total_actualizados} archivos actualizados '
                    f'(en claro previos={total_planos}, cifrados previos={total_cifrados}).'
                )
            )
