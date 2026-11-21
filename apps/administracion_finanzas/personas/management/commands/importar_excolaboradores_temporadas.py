"""
Comando de gestión para producción: importar_excolaboradores_temporadas

Permite procesar un archivo Excel con el histórico de temporadas de trabajadores
(ej: 'Consulta Temporadas.xlsx'), cruzarlo contra la base de datos de postulantes/candidatos,
actualizar su estado como Ex Colaborador (FINIQUITADO) con su cantidad de temporadas históricas,
y opcionalmente crear en Base General a los trabajadores que no existían aún.
"""
import os
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

import openpyxl

from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut, es_rut_valido, rut_variantes
from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.personas.models import Candidato
from apps.administracion_finanzas.personas.validaciones import normalizar_texto_etl


class Command(BaseCommand):
    help = (
        "Importa trabajadores históricos desde un archivo Excel de temporadas, "
        "los cruza con la base de postulantes/candidatos, asigna la cantidad de temporadas "
        "y los marca como Ex Colaborador (FINIQUITADO)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'archivo_posicional',
            nargs='?',
            type=str,
            default=None,
            help="Ruta al archivo Excel (ej: 'Consulta Temporadas.xlsx')."
        )
        parser.add_argument(
            '--archivo',
            type=str,
            default=None,
            help="Ruta alternativa al archivo Excel."
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help="Ejecuta en modo simulación sin modificar la base de datos."
        )
        parser.add_argument(
            '--solo-actualizar',
            action='store_true',
            help="Solo actualiza candidatos existentes, sin crear nuevas fichas en Base General."
        )
        parser.add_argument(
            '--hoja-consolidado',
            type=str,
            default='Consolidado',
            help="Nombre de la hoja de consolidado (por defecto: 'Consolidado')."
        )
        parser.add_argument(
            '--hoja-temporadas',
            type=str,
            default='Per x Temp',
            help="Nombre de la hoja de temporadas (por defecto: 'Per x Temp')."
        )
        parser.add_argument(
            '--limite',
            type=int,
            default=None,
            help="Límite máximo de registros a procesar (para pruebas rápidas)."
        )

    def _resolver_ruta_archivo(self, ruta_posicional, ruta_opcional):
        candidatas = []
        if ruta_opcional:
            candidatas.append(ruta_opcional)
        if ruta_posicional:
            candidatas.append(ruta_posicional)

        # Rutas comunes por defecto
        candidatas.extend([
            os.path.join(os.getcwd(), 'Consulta Temporadas.xlsx'),
            os.path.join(settings.BASE_DIR, 'Consulta Temporadas.xlsx'),
            os.path.expanduser('~/Downloads/Consulta Temporadas.xlsx'),
            os.path.join(settings.MEDIA_ROOT, 'Consulta Temporadas.xlsx'),
        ])

        for ruta in candidatas:
            if ruta and os.path.exists(ruta):
                return os.path.abspath(ruta)

        rutas_probadas = "\n - ".join(c for c in candidatas if c)
        raise CommandError(
            f"No se encontró el archivo Excel de temporadas.\n"
            f"Por favor indique la ruta explícita al ejecutar el comando:\n"
            f"  python manage.py importar_excolaboradores_temporadas <ruta_al_archivo.xlsx>\n\n"
            f"Rutas verificadas:\n - {rutas_probadas}"
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        solo_actualizar = options['solo_actualizar']
        crear_faltantes = not solo_actualizar
        limite = options['limite']
        hoja_cons_nombre = options['hoja_consolidado']
        hoja_temp_nombre = options['hoja_temporadas']

        ruta_archivo = self._resolver_ruta_archivo(
            options['archivo_posicional'], options['archivo']
        )

        self.stdout.write(self.style.NOTICE("=" * 70))
        self.stdout.write(self.style.NOTICE("  IMPORTADOR DE EX COLABORADORES Y TEMPORADAS HISTÓRICAS"))
        self.stdout.write(self.style.NOTICE("=" * 70))
        self.stdout.write(f"Archivo: {ruta_archivo}")
        if dry_run:
            self.stdout.write(self.style.WARNING("MODO DRY-RUN ACTIVO: Simulación sin modificar la base de datos."))
        self.stdout.write(f"Crear registros faltantes en Base General: {'SÍ' if crear_faltantes else 'NO (solo actualizar)'}")
        self.stdout.write("")

        # 1. Cargar el libro Excel
        self.stdout.write("Cargando libro Excel (esto puede tomar unos segundos)...")
        try:
            wb = openpyxl.load_workbook(ruta_archivo, data_only=True)
        except Exception as e:
            raise CommandError(f"Error al abrir el archivo Excel '{ruta_archivo}': {e}")

        temporadas_por_rut = {}
        anos_por_rut = {}
        rut_formateado_map = {}

        # 2. Procesar hoja de temporadas ('Per x Temp')
        if hoja_temp_nombre in wb.sheetnames:
            self.stdout.write(f"Leyendo hoja '{hoja_temp_nombre}'...")
            sheet_temp = wb[hoja_temp_nombre]
            
            # Recorrer filas de registros individuales (Cols A-D: Rut Trabajador, DV, Apellido, Año)
            filas_temp = 0
            for r in range(2, sheet_temp.max_row + 1):
                c_rut = sheet_temp.cell(r, 1).value
                c_dv = sheet_temp.cell(r, 2).value
                c_ano = sheet_temp.cell(r, 4).value

                if c_rut is not None and c_dv is not None:
                    raw_rut = f"{c_rut}-{c_dv}".strip().upper()
                    clean_rut = limpiar_rut(raw_rut).lstrip('0')
                    if clean_rut:
                        filas_temp += 1
                        if clean_rut not in anos_por_rut:
                            anos_por_rut[clean_rut] = set()
                        if c_ano is not None:
                            try:
                                anos_por_rut[clean_rut].add(int(c_ano))
                            except (ValueError, TypeError):
                                anos_por_rut[clean_rut].add(str(c_ano))
                        else:
                            anos_por_rut[clean_rut].add(f"temp_{r}")

                        if clean_rut not in rut_formateado_map:
                            try:
                                rut_formateado_map[clean_rut] = formatear_rut(raw_rut)
                            except Exception:
                                rut_formateado_map[clean_rut] = raw_rut

            # Calcular temporadas totales por RUT según años
            for r_clean, anos_set in anos_por_rut.items():
                temporadas_por_rut[r_clean] = len(anos_set)

            self.stdout.write(self.style.SUCCESS(
                f" - Filas de temporadas leídas: {filas_temp} ({len(temporadas_por_rut)} colaboradores únicos)."
            ))
        else:
            self.stdout.write(self.style.WARNING(f"Aviso: La hoja '{hoja_temp_nombre}' no existe en el archivo."))

        # 3. Procesar hoja 'Consolidado' con antecedentes detallados
        datos_consolidado = {}
        if hoja_cons_nombre in wb.sheetnames:
            self.stdout.write(f"Leyendo hoja '{hoja_cons_nombre}'...")
            sheet_cons = wb[hoja_cons_nombre]

            # Buscar la fila de encabezados
            header_row = None
            headers = {}
            for r in range(1, min(15, sheet_cons.max_row + 1)):
                row_vals = [sheet_cons.cell(r, c).value for c in range(1, sheet_cons.max_column + 1)]
                str_vals = [str(v).strip().upper() for v in row_vals if v is not None]
                if any('RUT' in v for v in str_vals) and any('PATERNO' in v or 'NOMBRE' in v for v in str_vals):
                    header_row = r
                    for c in range(1, sheet_cons.max_column + 1):
                        val = sheet_cons.cell(r, c).value
                        if val is not None:
                            headers[str(val).strip().upper()] = c
                    break

            if header_row:
                self.stdout.write(f" - Encabezados encontrados en fila {header_row}: {len(headers)} columnas detectadas.")
                
                col_rut = headers.get('RUT') or headers.get('RUT TRABAJADOR') or headers.get('RUTFORMATEADO') or 3
                col_ficha = headers.get('FICHA') or 2
                col_paterno = headers.get('AP. PATERNO') or headers.get('APELLIDO PATERNO') or 4
                col_materno = headers.get('AP. MATERNO') or headers.get('APELLIDO MATERNO') or 5
                col_nombres = headers.get('NOMBRES') or headers.get('NOMBRE') or 6
                col_nom_comp = headers.get('NOMCOMPLETO') or headers.get('NOMBRE COMPLETO') or 7
                col_temp = headers.get('CANTIDAD DE TEMPORADAS') or headers.get('TEMPORADAS') or 8
                col_direccion = headers.get('DIRECCIÓN') or headers.get('DIRECCION') or 15
                col_comuna = headers.get('COMUNA') or 16
                col_telefono = headers.get('TELEFONO') or headers.get('TELÉFONO') or 17
                col_cargo = headers.get('CARGO') or 18
                col_sexo = headers.get('SEXO') or 19
                col_banco = headers.get('BANCO') or 22
                col_cuenta = headers.get('NUMERO CUENTA') or headers.get('NRO CUENTA') or 23
                col_afp = headers.get('AFP') or 24
                col_mail = headers.get('MAIL') or headers.get('EMAIL') or headers.get('CORREO') or 32
                col_nacimiento = headers.get('FECHA NACIMIENTO') or 14

                for r in range(header_row + 1, sheet_cons.max_row + 1):
                    raw_rut = sheet_cons.cell(r, col_rut).value
                    if not raw_rut:
                        raw_rut = sheet_cons.cell(r, col_ficha).value
                    if not raw_rut:
                        continue

                    clean_rut = limpiar_rut(str(raw_rut)).lstrip('0')
                    if not clean_rut:
                        continue

                    if clean_rut not in rut_formateado_map:
                        try:
                            rut_formateado_map[clean_rut] = formatear_rut(str(raw_rut))
                        except Exception:
                            rut_formateado_map[clean_rut] = str(raw_rut)

                    # Cantidad de temporadas en Consolidado
                    temp_val = sheet_cons.cell(r, col_temp).value if col_temp else None
                    temp_count = 0
                    if temp_val is not None:
                        try:
                            temp_count = int(temp_val)
                        except (ValueError, TypeError):
                            pass

                    # Normalizar datos de contacto y demográficos
                    paterno = normalizar_texto_etl(str(sheet_cons.cell(r, col_paterno).value or ''))
                    materno = normalizar_texto_etl(str(sheet_cons.cell(r, col_materno).value or ''))
                    nombres = normalizar_texto_etl(str(sheet_cons.cell(r, col_nombres).value or ''))
                    nom_comp = normalizar_texto_etl(str(sheet_cons.cell(r, col_nom_comp).value or ''))
                    direccion = normalizar_texto_etl(str(sheet_cons.cell(r, col_direccion).value or ''))
                    comuna = normalizar_texto_etl(str(sheet_cons.cell(r, col_comuna).value or ''))
                    cargo = normalizar_texto_etl(str(sheet_cons.cell(r, col_cargo).value or ''))
                    telefono = str(sheet_cons.cell(r, col_telefono).value or '').strip()
                    email = str(sheet_cons.cell(r, col_mail).value or '').strip().lower()
                    sexo_raw = str(sheet_cons.cell(r, col_sexo).value or '').strip().upper()
                    sexo = 'FEMENINO' if sexo_raw in ('F', 'FEMENINO') else ('MASCULINO' if sexo_raw in ('M', 'MASCULINO') else '')
                    banco = str(sheet_cons.cell(r, col_banco).value or '').strip()
                    nro_cuenta = str(sheet_cons.cell(r, col_cuenta).value or '').strip()
                    afp = str(sheet_cons.cell(r, col_afp).value or '').strip()
                    fnac = sheet_cons.cell(r, col_nacimiento).value

                    fecha_nac = None
                    if isinstance(fnac, datetime):
                        fecha_nac = fnac.date()
                    elif fnac:
                        try:
                            fecha_nac = datetime.strptime(str(fnac).strip()[:10], '%d/%m/%Y').date()
                        except ValueError:
                            try:
                                fecha_nac = datetime.strptime(str(fnac).strip()[:10], '%Y-%m-%d').date()
                            except ValueError:
                                fecha_nac = None

                    datos_consolidado[clean_rut] = {
                        'rut_raw': str(raw_rut),
                        'paterno': paterno,
                        'materno': materno,
                        'nombres': nombres,
                        'nom_comp': nom_comp or f"{nombres} {paterno} {materno}".strip(),
                        'temporadas': temp_count,
                        'direccion': direccion,
                        'comuna': comuna,
                        'cargo': cargo,
                        'telefono': telefono,
                        'email': email,
                        'sexo': sexo,
                        'banco': banco,
                        'nro_cuenta': nro_cuenta,
                        'afp': afp,
                        'fecha_nacimiento': fecha_nac,
                    }

                    if temp_count > 0:
                        temporadas_por_rut[clean_rut] = max(temporadas_por_rut.get(clean_rut, 0), temp_count)

                self.stdout.write(self.style.SUCCESS(
                    f" - Datos de ficha procesados en Consolidado: {len(datos_consolidado)} trabajadores."
                ))
            else:
                self.stdout.write(self.style.WARNING("No se encontró la fila de encabezados en la hoja 'Consolidado'."))

        # Universo total de trabajadores únicos a procesar
        todos_ruts = set(temporadas_por_rut.keys()) | set(datos_consolidado.keys())
        total_trabajadores = len(todos_ruts)
        self.stdout.write(self.style.NOTICE(f"\nTotal general de trabajadores únicos a procesar: {total_trabajadores}"))

        if limite:
            self.stdout.write(self.style.WARNING(f"Aplicando límite de prueba: {limite} registros."))
            todos_ruts = set(list(todos_ruts)[:limite])

        # 4. Cargar candidatos existentes e indexar por RUT limpio
        self.stdout.write("Indexando candidatos existentes en la base de datos...")
        candidatos_todos = list(Candidato.objects.all())
        candidatos_por_rut = {}
        for c in candidatos_todos:
            c_clean = limpiar_rut(c.rut).lstrip('0')
            if c_clean:
                candidatos_por_rut[c_clean] = c

        self.stdout.write(f" - Candidatos cargados en memoria: {len(candidatos_todos)}")

        # Indexar Colaboradores de Dotación para recuperar datos si faltan
        colaboradores_por_rut = {}
        for colab in Colaborador.objects.all():
            col_clean = limpiar_rut(colab.rut).lstrip('0')
            if col_clean:
                colaboradores_por_rut[col_clean] = colab

        # Estadísticas de ejecución
        stats = {
            'actualizados': 0,
            'ya_al_dia': 0,
            'creados': 0,
            'con_temporadas_asignadas': 0,
        }

        # 5. Ejecución del cruce y actualización
        self.stdout.write("\nIniciando cruce y actualización...")

        def _ejecutar_proceso():
            for rut_clean in todos_ruts:
                temporadas_count = temporadas_por_rut.get(rut_clean, 0)
                if temporadas_count == 0:
                    temporadas_count = 1
                
                datos_cons = datos_consolidado.get(rut_clean, {})
                candidato = candidatos_por_rut.get(rut_clean)
                colab = colaboradores_por_rut.get(rut_clean)

                if candidato:
                    cambios = []
                    
                    # A. Actualizar cantidad de temporadas
                    if temporadas_count > candidato.cantidad_temporadas:
                        candidato.cantidad_temporadas = temporadas_count
                        cambios.append(f'temporadas={temporadas_count}')

                    # B. Si no está contratado activo, asegurar que esté como Ex Colaborador (FINIQUITADO)
                    if candidato.estado != 'CONTRATADO':
                        if candidato.estado_ficha != 'FINIQUITADO':
                            candidato.estado_ficha = 'FINIQUITADO'
                            cambios.append('estado_ficha=FINIQUITADO')
                        if candidato.origen_postulacion in ('WEB', 'MANUAL', 'RUTS', 'MASIVA', 'POSTULANTE', ''):
                            candidato.origen_postulacion = 'FINIQUITADO'
                            cambios.append('origen=FINIQUITADO')

                    # C. Enriquecer datos faltantes desde Consolidado o Colaborador
                    if not candidato.telefono and datos_cons.get('telefono'):
                        candidato.telefono = datos_cons['telefono']
                        cambios.append('telefono')
                    elif not candidato.telefono and colab and colab.telefono:
                        candidato.telefono = colab.telefono
                        cambios.append('telefono')

                    if not candidato.email and datos_cons.get('email'):
                        candidato.email = datos_cons['email']
                        cambios.append('email')

                    if not candidato.direccion and datos_cons.get('direccion'):
                        candidato.direccion = datos_cons['direccion']
                        cambios.append('direccion')

                    if not candidato.comuna and datos_cons.get('comuna'):
                        candidato.comuna = datos_cons['comuna']
                        cambios.append('comuna')

                    if not candidato.sexo and datos_cons.get('sexo'):
                        candidato.sexo = datos_cons['sexo']
                        cambios.append('sexo')

                    if not candidato.fecha_nacimiento and datos_cons.get('fecha_nacimiento'):
                        candidato.fecha_nacimiento = datos_cons['fecha_nacimiento']
                        cambios.append('fecha_nacimiento')

                    if not candidato.afp and datos_cons.get('afp'):
                        candidato.afp = datos_cons['afp'][:20]
                        cambios.append('afp')

                    if not candidato.numero_cuenta and datos_cons.get('nro_cuenta'):
                        candidato.numero_cuenta = datos_cons['nro_cuenta']
                        cambios.append('numero_cuenta')

                    if cambios:
                        if not dry_run:
                            candidato.save()
                        stats['actualizados'] += 1
                        stats['con_temporadas_asignadas'] += 1
                    else:
                        stats['ya_al_dia'] += 1

                elif crear_faltantes:
                    # Crear nuevo candidato en Base General como Ex Colaborador
                    rut_formateado = rut_formateado_map.get(rut_clean)
                    if not rut_formateado:
                        if colab and colab.rut:
                            rut_formateado = formatear_rut(colab.rut)
                        else:
                            rut_formateado = formatear_rut(rut_clean)

                    nombres = datos_cons.get('nombres') or (colab.nombres if colab else '')
                    paterno = datos_cons.get('paterno') or (colab.apellido_paterno if colab else '')
                    materno = datos_cons.get('materno') or (colab.apellido_materno if colab else '')
                    nom_comp = datos_cons.get('nom_comp') or f"{nombres} {paterno} {materno}".strip()
                    if not nom_comp:
                        nom_comp = f"TRABAJADOR {rut_formateado}"

                    telefono = datos_cons.get('telefono') or (colab.telefono if colab else 'Sin teléfono')
                    if not telefono or telefono.strip() == '':
                        telefono = 'Sin teléfono'

                    nuevo = Candidato(
                        rut=rut_formateado,
                        nombres=nombres,
                        primer_apellido=paterno,
                        segundo_apellido=materno,
                        nombre_completo=nom_comp,
                        telefono=telefono,
                        email=datos_cons.get('email') or (colab.email if colab else None),
                        direccion=datos_cons.get('direccion') or (colab.direccion if colab else None),
                        comuna=datos_cons.get('comuna') or (colab.comuna if colab else None),
                        sexo=datos_cons.get('sexo') or (colab.sexo if colab else None),
                        fecha_nacimiento=datos_cons.get('fecha_nacimiento') or (colab.fecha_nacimiento if colab else None),
                        afp=(datos_cons.get('afp') or (colab.afp if colab else ''))[:20] or None,
                        numero_cuenta=datos_cons.get('nro_cuenta') or (colab.numero_cuenta if colab else None),
                        estado_ficha='FINIQUITADO',
                        origen_postulacion='FINIQUITADO',
                        estado='NUEVO',
                        solicitud_asociada=None,
                        cantidad_temporadas=temporadas_count,
                        recomendable=True,
                    )
                    if not dry_run:
                        nuevo.save()
                    candidatos_por_rut[rut_clean] = nuevo
                    stats['creados'] += 1
                    stats['con_temporadas_asignadas'] += 1

        if dry_run:
            _ejecutar_proceso()
        else:
            with transaction.atomic():
                _ejecutar_proceso()

        # 6. Resumen de resultados
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 70))
        self.stdout.write(self.style.SUCCESS("  RESUMEN DE SINCRONIZACIÓN DE EX COLABORADORES"))
        self.stdout.write(self.style.SUCCESS("=" * 70))
        self.stdout.write(f"Total trabajadores únicos en archivo Excel: {total_trabajadores}")
        self.stdout.write(f"Candidatos existentes actualizados con temporadas y Ex Colaborador: {stats['actualizados']}")
        self.stdout.write(f"Candidatos que ya estaban al día: {stats['ya_al_dia']}")
        if crear_faltantes:
            self.stdout.write(f"Nuevos Ex Colaboradores creados en Base General: {stats['creados']}")
        self.stdout.write(f"Total registros con temporadas procesados: {stats['con_temporadas_asignadas']}")
        if dry_run:
            self.stdout.write(self.style.WARNING("\n[DRY-RUN] Simulación completa. No se modificó la base de datos."))
            self.stdout.write("Para aplicar los cambios definitivamente en producción, ejecute sin el parámetro --dry-run.")
        else:
            self.stdout.write(self.style.SUCCESS("\n¡Base de datos actualizada exitosamente!"))
