"""
Comando de gestión para cifrar en reposo los campos sensibles declarados con
EncryptedCharField / EncryptedTextField en Nimbus ERP.

Uso:
    python manage.py encriptar_datos_sensibles --verificar
    python manage.py encriptar_datos_sensibles
    python manage.py encriptar_datos_sensibles --rotar-llaves
"""

from datetime import date, datetime

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from core.crypto import (
    EncryptedDateField,
    _EncryptedFieldMixin,
    blind_index_telefono,
    decrypt_value,
    encrypt_value,
    get_fernet,
    is_encrypted,
    rotate_value,
)


def _modelos_con_campos_cifrados():
    resultado = []
    for model in apps.get_models():
        if model._meta.proxy or not model._meta.managed:
            continue
        campos = [
            f for f in model._meta.local_fields
            if isinstance(f, (_EncryptedFieldMixin, EncryptedDateField))
        ]
        if campos:
            resultado.append((model, campos))
    return resultado


class Command(BaseCommand):
    help = 'Cifra en la base de datos todos los campos sensibles en texto plano o rota sus llaves.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--verificar',
            action='store_true',
            help='Solo audita cuántos valores están cifrados vs texto plano sin modificar la BD.',
        )
        parser.add_argument(
            '--rotar-llaves',
            action='store_true',
            help='Re-cifra todos los valores existentes usando la llave primaria actual de FIELD_ENCRYPTION_KEYS.',
        )

    def handle(self, *args, **options):
        verificar = options['verificar']
        rotar = options['rotar_llaves']

        # Valida que FIELD_ENCRYPTION_KEYS esté configurada y sea válida antes de empezar
        get_fernet()

        modelos = _modelos_con_campos_cifrados()
        if not modelos:
            self.stdout.write(self.style.WARNING('No se encontraron modelos con campos cifrados.'))
            return

        qn = connection.ops.quote_name
        total_planos = 0
        total_cifrados = 0
        total_actualizados = 0

        for model, campos in modelos:
            tabla = model._meta.db_table
            pk_col = model._meta.pk.column
            cols = [f.column for f in campos]

            select_cols = ', '.join([qn(pk_col)] + [qn(c) for c in cols])
            with connection.cursor() as cursor:
                cursor.execute(f'SELECT {select_cols} FROM {qn(tabla)}')
                filas = cursor.fetchall()

            modelo_planos = 0
            modelo_cifrados = 0
            updates = []

            for fila in filas:
                pk_val = fila[0]
                valores = fila[1:]
                nuevos = []
                requiere_update = False

                for val in valores:
                    if val is None or val == '':
                        nuevos.append(val)
                        continue
                    if isinstance(val, datetime):
                        val = val.date().isoformat()
                    elif isinstance(val, date):
                        val = val.isoformat()
                    if is_encrypted(val):
                        modelo_cifrados += 1
                        if rotar:
                            nuevos.append(rotate_value(val))
                            requiere_update = True
                        else:
                            nuevos.append(val)
                    else:
                        modelo_planos += 1
                        if not verificar:
                            nuevos.append(encrypt_value(val))
                            requiere_update = True
                        else:
                            nuevos.append(val)

                if requiere_update and not verificar:
                    updates.append(tuple(nuevos) + (pk_val,))

            total_planos += modelo_planos
            total_cifrados += modelo_cifrados

            if not verificar and updates:
                set_clause = ', '.join(f'{qn(c)} = %s' for c in cols)
                sql_update = f'UPDATE {qn(tabla)} SET {set_clause} WHERE {qn(pk_col)} = %s'
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.executemany(sql_update, updates)
                total_actualizados += len(updates)

            # Sincronizar índice ciego telefono_hash si el modelo lo declara
            field_names = {f.name for f in model._meta.local_fields}
            if not verificar and 'telefono' in field_names and 'telefono_hash' in field_names:
                with connection.cursor() as cursor:
                    cursor.execute(
                        f'SELECT {qn(pk_col)}, {qn("telefono")}, {qn("telefono_hash")} FROM {qn(tabla)}'
                    )
                    filas_tel = cursor.fetchall()
                hash_updates = []
                for pk_t, tel_raw, hash_actual in filas_tel:
                    tel_plain = decrypt_value(tel_raw) if tel_raw else ''
                    esperado = blind_index_telefono(tel_plain)
                    if (hash_actual or '') != esperado:
                        hash_updates.append((esperado, pk_t))
                if hash_updates:
                    with transaction.atomic():
                        with connection.cursor() as cursor:
                            cursor.executemany(
                                f'UPDATE {qn(tabla)} SET {qn("telefono_hash")} = %s WHERE {qn(pk_col)} = %s',
                                hash_updates,
                            )

            self.stdout.write(
                f'  {model._meta.label}: {len(filas)} filas | '
                f'cifrados={modelo_cifrados}, texto_plano={modelo_planos}'
                + (f', actualizadas={len(updates)}' if not verificar else '')
            )

        if verificar:
            if total_planos == 0:
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Auditoría OK: 0 valores en texto plano ({total_cifrados} valores cifrados).'
                    )
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f'Pendientes de cifrar: {total_planos} valores en texto plano '
                        f'({total_cifrados} ya cifrados).'
                    )
                )
        else:
            accion = 'Rotación completada' if rotar else 'Cifrado completado'
            self.stdout.write(
                self.style.SUCCESS(
                    f'{accion}: {total_actualizados} registros actualizados '
                    f'(texto plano previo={total_planos}, cifrados previos={total_cifrados}).'
                )
            )
