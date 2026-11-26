import io
import re
from datetime import datetime, time as time_type
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from django.db.models import Q
from core.models import clean_etl_text
from apps.operaciones.faenas.models import Faena
from apps.operaciones.faenas.services.faenas_service import resolver_faena_estandar
from apps.administracion_finanzas.rrhh.models import (
    CargoEstandar,
    GerenciaArea,
    Seccion,
    Turno,
    CentroCosto,
    TipoContrato,
    Region,
    Ciudad,
    Comuna,
    Sector,
    TallaRopa,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
    resolver_region_estandar,
    resolver_seccion_estandar,
    resolver_ciudad_estandar,
    resolver_comuna_estandar,
    resolver_sector_estandar,
)


def _parse_hora_flexible(valor, hora_defecto=None):
    """Parsea una hora desde string, objeto time o datetime."""
    if valor is None:
        return hora_defecto
    if isinstance(valor, time_type):
        return valor
    if isinstance(valor, datetime):
        return valor.time()
    s = str(valor).strip()
    if not s or s.lower() in ('none', 'nan', 'nat', '-'):
        return hora_defecto
    for fmt in ('%H:%M', '%H:%M:%S', '%I:%M %p', '%I:%M%p'):
        try:
            return datetime.strptime(s, fmt).time()
        except ValueError:
            continue
    # Intento de extracción por regex (ej. "08:00 hrs")
    m = re.search(r'(\d{1,2}):(\d{2})', s)
    if m:
        try:
            h, m_val = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= m_val <= 59:
                return time_type(h, m_val)
        except Exception:
            pass
    return hora_defecto


def generar_plantilla_configuraciones_excel() -> openpyxl.Workbook:
    """
    Genera un libro Excel profesional con 5 pestañas preconfiguradas
    para la carga masiva de catálogos organizacionales.
    """
    wb = openpyxl.Workbook()
    # Eliminar hoja por defecto al final
    hoja_inicial = wb.active

    color_primario = '001E3D'  # Azul corporativo Nimbus ERP (#001E3D)
    color_fondo_ejemplo = 'F8FAFC'
    fill_header = PatternFill(start_color=color_primario, end_color=color_primario, fill_type='solid')
    font_header = Font(color='FFFFFF', bold=True, size=11)
    font_ejemplo = Font(color='475569', italic=True, size=10)
    fill_ejemplo = PatternFill(start_color=color_fondo_ejemplo, end_color=color_fondo_ejemplo, fill_type='solid')
    border_delgado = Border(
        left=Side(style='thin', color='E2E8F0'),
        right=Side(style='thin', color='E2E8F0'),
        top=Side(style='thin', color='E2E8F0'),
        bottom=Side(style='thin', color='E2E8F0'),
    )

    # 1. HOJA CARGOS
    ws_cargos = wb.create_sheet(title='Cargos')
    # La sección es obligatoria: es la jerarquía superior del cargo y de ella
    # hereda la gerencia. Un cargo sin sección no se puede pedir en una solicitud.
    headers_cargos = ['CARGO_OFICIAL', 'SECCION', 'ALIAS_IMPORTACION', 'DESCRIPCION']
    ws_cargos.append(headers_cargos)
    ejemplos_cargos = [
        ['OPERARIO DE PLANTA', 'PACKING', 'OP. PLANTA, OPERARIO PLANTA, OPERARIO GENERAL', 'Personal operativo de planta de proceso'],
        ['SUPERVISOR DE PACKING', 'PACKING', 'SUP. PACKING, SUPERVISOR PACKING', 'Supervisión de línea de embalaje'],
        ['ANALISTA DE CONTROL DE CALIDAD', 'CALIDAD', 'ANALISTA CC, ANALISTA CALIDAD', 'Control y aseguramiento de calidad en línea'],
        ['CONDUCTOR DE TRANSPORTE', 'LOGISTICA', 'CHOFER, CONDUCTOR', 'Transporte de colaboradores'],
    ]
    for row in ejemplos_cargos:
        ws_cargos.append(row)

    # 2. HOJA GERENCIAS
    ws_gerencias = wb.create_sheet(title='Gerencias')
    headers_gerencias = ['NOMBRE_GERENCIA_O_AREA', 'CODIGO', 'ORDEN']
    ws_gerencias.append(headers_gerencias)
    ejemplos_gerencias = [
        ['GERENCIA GENERAL', 'GG', 1],
        ['GERENCIA DE OPERACIONES', 'GOP', 2],
        ['GERENCIA DE ADMINISTRACION Y FINANZAS', 'GAF', 3],
        ['GERENCIA DE PERSONAS Y CULTURA', 'GPC', 4],
        ['GERENCIA DE CALIDAD', 'GCAL', 5],
    ]
    for row in ejemplos_gerencias:
        ws_gerencias.append(row)

    # 3. HOJA SECCIONES
    ws_secciones = wb.create_sheet(title='Secciones')
    headers_secciones = ['NOMBRE_SECCION', 'GERENCIA_ASOCIADA', 'CODIGO']
    ws_secciones.append(headers_secciones)
    ejemplos_secciones = [
        ['PACKING', 'GERENCIA DE OPERACIONES', 'SEC-OP-01'],
        ['FRIGORIFICO', 'GERENCIA DE OPERACIONES', 'SEC-OP-02'],
        ['ENVASADO', 'GERENCIA DE OPERACIONES', 'SEC-OP-03'],
        ['LABORATORIO', 'GERENCIA DE CALIDAD', 'SEC-CAL-01'],
        ['RECLUTAMIENTO Y SELECCION', 'GERENCIA DE PERSONAS Y CULTURA', 'SEC-PER-01'],
    ]
    for row in ejemplos_secciones:
        ws_secciones.append(row)

    # 4. HOJA TURNOS
    ws_turnos = wb.create_sheet(title='Turnos')
    headers_turnos = ['NOMBRE_TURNO', 'ENTRADA_TEORICA', 'SALIDA_TEORICA', 'MINUTOS_COLACION', 'HOLGURA_ATRASO_MIN']
    ws_turnos.append(headers_turnos)
    ejemplos_turnos = [
        ['TURNO DIA (08:00 A 18:00)', '08:00', '18:00', 60, 10],
        ['TURNO NOCHE (20:00 A 06:00)', '20:00', '06:00', 60, 10],
        ['LUNES A JUEVES DE 08:00 A 18:00 HRS Y VIERNES DE 07:00 A 13:00 HR', '08:00', '18:00', 60, 10],
        ['TURNO FIN DE SEMANA (08:00 A 20:00)', '08:00', '20:00', 60, 15],
    ]
    for row in ejemplos_turnos:
        ws_turnos.append(row)

    # 5. HOJA CENTROS DE COSTO
    ws_centros = wb.create_sheet(title='CentrosCosto')
    headers_centros = ['CODIGO_CENTRO_COSTO', 'NOMBRE_CENTRO_COSTO', 'GERENCIA_ASOCIADA']
    ws_centros.append(headers_centros)
    ejemplos_centros = [
        ['CC-100', 'OPERACIONES PACKING', 'GERENCIA DE OPERACIONES'],
        ['CC-101', 'OPERACIONES FRIGORIFICO', 'GERENCIA DE OPERACIONES'],
        ['CC-200', 'ADMINISTRACION CENTRAL', 'GERENCIA DE ADMINISTRACION Y FINANZAS'],
        ['CC-300', 'RECURSOS HUMANOS', 'GERENCIA DE PERSONAS Y CULTURA'],
    ]
    for row in ejemplos_centros:
        ws_centros.append(row)

    # 6. HOJA TIPOS DE CONTRATO
    ws_contratos = wb.create_sheet(title='TiposContrato')
    headers_contratos = ['TIPO_CONTRATO', 'CODIGO']
    ws_contratos.append(headers_contratos)
    ejemplos_contratos = [
        ['INDEFINIDO', 'IND'],
        ['PLAZO FIJO', 'PF'],
        ['OBRA O FAENA', 'OF'],
        ['PART TIME', 'PT'],
        ['PRACTICA PROFESIONAL', 'PRAC'],
    ]
    for row in ejemplos_contratos:
        ws_contratos.append(row)

    # 7. HOJA REGIONES
    ws_regiones = wb.create_sheet(title='Regiones')
    headers_regiones = ['NOMBRE_REGION', 'CODIGO', 'ORDEN']
    ws_regiones.append(headers_regiones)
    ejemplos_regiones = [
        ['REGION DE LOS LAGOS', 'X', 14],
        ['REGION METROPOLITANA DE SANTIAGO', 'RM', 7],
        ['REGION DE LOS RIOS', 'XIV', 13],
        ['REGION DEL BIOBIO', 'VIII', 11],
        ['REGION DE LA ARAUCANIA', 'IX', 12],
        ['REGION DE VALPARAISO', 'V', 6],
    ]
    for row in ejemplos_regiones:
        ws_regiones.append(row)

    # 8. HOJA CIUDADES
    ws_ciudades = wb.create_sheet(title='Ciudades')
    headers_ciudades = ['CIUDAD', 'REGION']
    ws_ciudades.append(headers_ciudades)
    ejemplos_ciudades = [
        ['PUERTO MONTT', 'REGION DE LOS LAGOS'],
        ['SANTIAGO', 'REGION METROPOLITANA DE SANTIAGO'],
        ['OSORNO', 'REGION DE LOS LAGOS'],
        ['CONCEPCION', 'REGION DEL BIOBIO'],
    ]
    for row in ejemplos_ciudades:
        ws_ciudades.append(row)

    # 9. HOJA COMUNAS
    ws_comunas = wb.create_sheet(title='Comunas')
    headers_comunas = ['COMUNA', 'CIUDAD_ASOCIADA', 'CODIGO']
    ws_comunas.append(headers_comunas)
    ejemplos_comunas = [
        ['LLANQUIHUE', 'PUERTO MONTT', '10107'],
        ['PUERTO VARAS', 'PUERTO MONTT', '10109'],
        ['PUDAHUEL', 'SANTIAGO', '13124'],
        ['CALBUCO', 'PUERTO MONTT', '10102'],
    ]
    for row in ejemplos_comunas:
        ws_comunas.append(row)

    # 10. HOJA SECTORES
    ws_sectores = wb.create_sheet(title='Sectores')
    headers_sectores = ['SECTOR', 'COMUNA_ASOCIADA', 'CODIGO']
    ws_sectores.append(headers_sectores)
    ejemplos_sectores = [
        ['ALERCE', 'PUERTO MONTT', 'SEC-PM-01'],
        ['MIRASOL', 'PUERTO MONTT', 'SEC-PM-02'],
        ['NUEVA BRAUNAU', 'PUERTO VARAS', 'SEC-PV-01'],
        ['RAHUE ALTO', 'OSORNO', 'SEC-OS-01'],
        ['ENEA', 'PUDAHUEL', 'SEC-PUD-01'],
    ]
    for row in ejemplos_sectores:
        ws_sectores.append(row)

    # 11. HOJA TALLAS DE ROPA
    ws_tallas = wb.create_sheet(title='TallasRopa')
    headers_tallas = ['TALLA', 'ORDEN']
    ws_tallas.append(headers_tallas)
    ejemplos_tallas = [
        ['S', 1],
        ['M', 2],
        ['L', 3],
        ['XL', 4],
        ['XXL', 5],
        ['42', 10],
        ['44', 11],
        ['46', 12],
    ]
    for row in ejemplos_tallas:
        ws_tallas.append(row)

    # 12. HOJA FAENAS
    ws_faenas = wb.create_sheet(title='Faenas')
    headers_faenas = ['NOMBRE_FAENA', 'CODIGO', 'DESCRIPCION', 'ORDEN']
    ws_faenas.append(headers_faenas)
    ejemplos_faenas = [
        ['PLANTA CENTRAL', 'PC', 'Planta y faena principal de procesos', 1],
        ['PLANTA PACKING', 'PP', 'Planta de packing y embalaje', 2],
        ['FAENA CAMPO', 'FC', 'Faena agrícola y de cosecha en terreno', 3],
    ]
    for row in ejemplos_faenas:
        ws_faenas.append(row)

    # Estilar todas las hojas
    for ws in [ws_cargos, ws_gerencias, ws_secciones, ws_turnos, ws_centros, ws_contratos, ws_regiones, ws_ciudades, ws_comunas, ws_sectores, ws_tallas, ws_faenas]:
        # Encabezado (Fila 1)
        for col_num in range(1, ws.max_column + 1):
            cell = ws.cell(row=1, column=col_num)
            cell.fill = fill_header
            cell.font = font_header
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border_delgado
        ws.row_dimensions[1].height = 28

        # Filas de datos de ejemplo
        for row_num in range(2, ws.max_row + 1):
            ws.row_dimensions[row_num].height = 20
            for col_num in range(1, ws.max_column + 1):
                cell = ws.cell(row=row_num, column=col_num)
                cell.font = font_ejemplo
                cell.fill = fill_ejemplo
                cell.border = border_delgado
                cell.alignment = Alignment(vertical='center')

        # Autoajustar ancho de columnas
        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 16)

    # Eliminar hoja por defecto inicial
    if hoja_inicial in wb.worksheets and len(wb.worksheets) > 1:
        wb.remove(hoja_inicial)

    return wb


def procesar_archivo_configuraciones_masivas(archivo) -> dict:
    """
    Procesa un archivo Excel con una o varias hojas para cargar
    masivamente Cargos, Gerencias, Secciones, Turnos y Centros de Costo.
    """
    resumen = {
        'cargos': {'creados': 0, 'actualizados': 0, 'errores': []},
        'gerencias': {'creados': 0, 'actualizados': 0, 'errores': []},
        'secciones': {'creados': 0, 'actualizados': 0, 'errores': []},
        'turnos': {'creados': 0, 'actualizados': 0, 'errores': []},
        'centros': {'creados': 0, 'actualizados': 0, 'errores': []},
        'contratos': {'creados': 0, 'actualizados': 0, 'errores': []},
        'regiones': {'creados': 0, 'actualizados': 0, 'errores': []},
        'ciudades': {'creados': 0, 'actualizados': 0, 'errores': []},
        'comunas': {'creados': 0, 'actualizados': 0, 'errores': []},
        'sectores': {'creados': 0, 'actualizados': 0, 'errores': []},
        'tallas': {'creados': 0, 'actualizados': 0, 'errores': []},
        'faenas': {'creados': 0, 'actualizados': 0, 'errores': []},
        'total_procesados': 0,
    }

    try:
        wb = openpyxl.load_workbook(archivo, data_only=True)
    except Exception as exc:
        raise ValueError(f"No se pudo leer el archivo Excel: {exc}")

    # Las hojas se recorren de arriba hacia abajo en la jerarquia: una sección
    # necesita su gerencia ya creada, y un cargo necesita su sección.
    for sheetname in sorted(wb.sheetnames, key=_prioridad_jerarquica_hoja):
        ws = wb[sheetname]
        nombre_hoja = clean_etl_text(sheetname).lower()

        # Determinar a qué catálogo corresponde la hoja
        if 'cargo' in nombre_hoja:
            _procesar_hoja_cargos(ws, resumen['cargos'])
        elif 'gerencia' in nombre_hoja or 'area' in nombre_hoja:
            _procesar_hoja_gerencias(ws, resumen['gerencias'])
        elif 'seccion' in nombre_hoja:
            _procesar_hoja_secciones(ws, resumen['secciones'])
        elif 'turno' in nombre_hoja:
            _procesar_hoja_turnos(ws, resumen['turnos'])
        elif 'centro' in nombre_hoja or 'costo' in nombre_hoja:
            _procesar_hoja_centros(ws, resumen['centros'])
        elif 'contrato' in nombre_hoja:
            _procesar_hoja_tipos_contrato(ws, resumen['contratos'])
        elif 'region' in nombre_hoja:
            _procesar_hoja_regiones(ws, resumen['regiones'])
        elif 'sector' in nombre_hoja:
            _procesar_hoja_sectores(ws, resumen['sectores'])
        elif 'comuna' in nombre_hoja:
            _procesar_hoja_comunas(ws, resumen['comunas'])
        elif 'ciudad' in nombre_hoja:
            _procesar_hoja_ciudades(ws, resumen['ciudades'])
        elif 'talla' in nombre_hoja or 'ropa' in nombre_hoja:
            _procesar_hoja_tallas_ropa(ws, resumen['tallas'])
        elif 'faena' in nombre_hoja:
            _procesar_hoja_faenas(ws, resumen['faenas'])
        else:
            # Intentar deducir por encabezados de la fila 1
            encabezados = [clean_etl_text(str(ws.cell(row=1, column=c).value or '')) for c in range(1, ws.max_column + 1)]
            encabezados_str = ' '.join(encabezados)

            if 'CARGO' in encabezados_str:
                _procesar_hoja_cargos(ws, resumen['cargos'])
            elif 'GERENCIA' in encabezados_str or 'AREA' in encabezados_str:
                _procesar_hoja_gerencias(ws, resumen['gerencias'])
            elif 'SECCION' in encabezados_str:
                _procesar_hoja_secciones(ws, resumen['secciones'])
            elif 'TURNO' in encabezados_str or 'ENTRADA' in encabezados_str:
                _procesar_hoja_turnos(ws, resumen['turnos'])
            elif 'CENTRO' in encabezados_str:
                _procesar_hoja_centros(ws, resumen['centros'])
            elif 'CONTRATO' in encabezados_str:
                _procesar_hoja_tipos_contrato(ws, resumen['contratos'])
            elif 'REGION' in encabezados_str:
                _procesar_hoja_regiones(ws, resumen['regiones'])
            elif 'SECTOR' in encabezados_str:
                _procesar_hoja_sectores(ws, resumen['sectores'])
            elif 'COMUNA' in encabezados_str:
                _procesar_hoja_comunas(ws, resumen['comunas'])
            elif 'CIUDAD' in encabezados_str:
                _procesar_hoja_ciudades(ws, resumen['ciudades'])
            elif 'TALLA' in encabezados_str:
                _procesar_hoja_tallas_ropa(ws, resumen['tallas'])
            elif 'FAENA' in encabezados_str:
                _procesar_hoja_faenas(ws, resumen['faenas'])

    resumen['total_procesados'] = sum(
        cat['creados'] + cat['actualizados']
        for k, cat in resumen.items()
        if isinstance(cat, dict) and 'creados' in cat
    )
    return resumen


def _resolver_seccion_para_cargo(nombre_cargo, nombre_seccion):
    """
    Busca la seccion de un cargo durante una carga masiva.

    Devuelve (seccion, None) si la resuelve, o (None, mensaje) explicando por que
    la fila se rechaza: sin seccion el cargo queda fuera de la jerarquia y no se
    puede pedir en una solicitud de dotacion.
    """
    if not nombre_seccion:
        return None, f"'{nombre_cargo}': falta la sección en la segunda columna y no se importó."

    coincidencias = list(
        Seccion.objects.filter(
            nombre_normalizado=normalizar_seccion_estandar(nombre_seccion), activo=True
        ).select_related('gerencia')[:2]
    )
    if not coincidencias:
        return None, f"'{nombre_cargo}': la sección '{nombre_seccion}' no existe en el catálogo."
    if len(coincidencias) > 1:
        # Dos gerencias pueden tener secciones homonimas: no se adivina.
        return None, f"'{nombre_cargo}': la sección '{nombre_seccion}' existe en más de una gerencia."
    return coincidencias[0], None


def _prioridad_jerarquica_hoja(sheetname):
    """
    Orden de procesamiento de las hojas del libro.

    Gerencias primero, luego secciones y los cargos al final: cada nivel de la
    jerarquia necesita que el nivel superior ya exista en el catalogo.
    """
    nombre = clean_etl_text(sheetname).lower()
    if 'gerencia' in nombre or 'area' in nombre:
        return 0
    if 'seccion' in nombre:
        return 1
    if 'cargo' in nombre:
        return 3
    return 2


def _procesar_hoja_cargos(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_cargo = ws.cell(row=row_idx, column=1).value
        val_seccion = ws.cell(row=row_idx, column=2).value
        val_alias = ws.cell(row=row_idx, column=3).value
        val_desc = ws.cell(row=row_idx, column=4).value

        nombre_limpio = clean_etl_text(str(val_cargo or ''))
        if not nombre_limpio:
            continue

        # La seccion es la jerarquia superior del cargo: sin ella la fila se
        # rechaza en vez de crear un cargo huerfano imposible de solicitar.
        nombre_seccion = clean_etl_text(str(val_seccion or ''))
        if not nombre_seccion:
            stats['errores'].append(
                f"Fila {row_idx}: el cargo '{nombre_limpio}' no indica SECCION y no se importó."
            )
            continue

        seccion_obj, error_seccion = _resolver_seccion_para_cargo(nombre_limpio, nombre_seccion)
        if seccion_obj is None:
            stats['errores'].append(f"Fila {row_idx}: {error_seccion}")
            continue

        aliases_limpios = clean_etl_text(str(val_alias or '')) if val_alias else ''
        desc_limpia = str(val_desc or '').strip()

        cargo_obj, created = CargoEstandar.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'seccion': seccion_obj, 'aliases': aliases_limpios, 'activo': True}
        )
        if not created and cargo_obj.seccion_id != seccion_obj.id:
            cargo_obj.seccion = seccion_obj
            cargo_obj.save(update_fields=['seccion', 'updated_at'])
            stats['actualizados'] += 1
        if created:
            stats['creados'] += 1
        else:
            # Fusión de alias si vienen nuevos
            actualizado = False
            if aliases_limpios:
                existentes = [clean_etl_text(a) for a in (cargo_obj.aliases or '').split(',') if clean_etl_text(a)]
                nuevos = [clean_etl_text(a) for a in aliases_limpios.split(',') if clean_etl_text(a)]
                combinados = list(dict.fromkeys(existentes + nuevos))
                nueva_cadena = ', '.join(combinados)
                if nueva_cadena != cargo_obj.aliases:
                    cargo_obj.aliases = nueva_cadena
                    actualizado = True
            if actualizado or not cargo_obj.activo:
                cargo_obj.activo = True
                cargo_obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_gerencias(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_codigo = ws.cell(row=row_idx, column=2).value
        val_orden = ws.cell(row=row_idx, column=3).value

        nombre_limpio = normalizar_gerencia_oficial(clean_etl_text(str(val_nombre or '')))
        if not nombre_limpio:
            continue

        codigo_limpio = clean_etl_text(str(val_codigo or ''))
        try:
            orden_val = int(val_orden) if val_orden is not None and str(val_orden).isdigit() else 100
        except Exception:
            orden_val = 100

        obj, created = GerenciaArea.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'codigo': codigo_limpio, 'orden': orden_val, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_secciones(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_gerencia = ws.cell(row=row_idx, column=2).value
        val_codigo = ws.cell(row=row_idx, column=3).value

        nombre_limpio = normalizar_seccion_estandar(clean_etl_text(str(val_nombre or '')))
        if not nombre_limpio:
            continue

        # La gerencia es la jerarquia superior de la seccion y es obligatoria:
        # una seccion huerfana arrastra a todos sus cargos fuera de la jerarquia.
        gerencia_obj = None
        if val_gerencia:
            g_nombre = normalizar_gerencia_oficial(clean_etl_text(str(val_gerencia)))
            if g_nombre:
                gerencia_obj = GerenciaArea.objects.filter(nombre__iexact=g_nombre).first()
                if not gerencia_obj:
                    gerencia_obj = GerenciaArea.objects.create(nombre=g_nombre, activo=True)

        if gerencia_obj is None:
            stats['errores'].append(
                f"Fila {row_idx}: la sección '{nombre_limpio}' no indica GERENCIA_ASOCIADA y no se importó."
            )
            continue

        codigo_limpio = clean_etl_text(str(val_codigo or ''))

        obj, created = Seccion.objects.get_or_create(
            nombre=nombre_limpio,
            gerencia=gerencia_obj,
            defaults={'codigo': codigo_limpio, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_turnos(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_ent = ws.cell(row=row_idx, column=2).value
        val_sal = ws.cell(row=row_idx, column=3).value
        val_col = ws.cell(row=row_idx, column=4).value
        val_hol = ws.cell(row=row_idx, column=5).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue

        ent_time = _parse_hora_flexible(val_ent, time_type(8, 0))
        sal_time = _parse_hora_flexible(val_sal, time_type(18, 0))

        try:
            col_min = int(val_col) if val_col is not None and str(val_col).isdigit() else 60
        except Exception:
            col_min = 60

        try:
            hol_min = int(val_hol) if val_hol is not None and str(val_hol).isdigit() else 10
        except Exception:
            hol_min = 10

        obj, created = Turno.objects.get_or_create(
            nombre_turno=nombre_limpio,
            defaults={
                'entrada_teorica': ent_time,
                'salida_teorica': sal_time,
                'minutos_colacion': col_min,
                'holgura_atraso': hol_min,
                'activo': True,
            }
        )
        if created:
            stats['creados'] += 1
        else:
            obj.entrada_teorica = ent_time
            obj.salida_teorica = sal_time
            obj.minutos_colacion = col_min
            obj.holgura_atraso = hol_min
            obj.activo = True
            obj.save()
            stats['actualizados'] += 1


def _procesar_hoja_centros(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_codigo = ws.cell(row=row_idx, column=1).value
        val_nombre = ws.cell(row=row_idx, column=2).value
        val_gerencia = ws.cell(row=row_idx, column=3).value

        codigo_limpio = clean_etl_text(str(val_codigo or ''))
        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not codigo_limpio and not nombre_limpio:
            continue
        if not codigo_limpio:
            codigo_limpio = nombre_limpio

        gerencias_objs = []
        if val_gerencia:
            partes_g = [p.strip() for p in str(val_gerencia).replace(';', ',').replace('/', ',').split(',') if p.strip()]
            for p in partes_g:
                g_nombre = normalizar_gerencia_oficial(clean_etl_text(p))
                if g_nombre:
                    g_found = GerenciaArea.objects.filter(nombre__iexact=g_nombre).first()
                    if g_found and g_found not in gerencias_objs:
                        gerencias_objs.append(g_found)

        obj, created = CentroCosto.objects.get_or_create(
            codigo=codigo_limpio,
            defaults={'nombre': nombre_limpio, 'activo': True}
        )
        if created:
            if gerencias_objs:
                obj.gerencias.set(gerencias_objs)
            stats['creados'] += 1
        else:
            actualizado = False
            if nombre_limpio and obj.nombre != nombre_limpio:
                obj.nombre = nombre_limpio
                actualizado = True
            if gerencias_objs:
                for g in gerencias_objs:
                    if not obj.gerencias.filter(pk=g.pk).exists():
                        obj.gerencias.add(g)
                        actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_tipos_contrato(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_codigo = ws.cell(row=row_idx, column=2).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue
        codigo_limpio = clean_etl_text(str(val_codigo or ''))

        obj, created = TipoContrato.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'codigo': codigo_limpio, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
            obj.activo = True
            obj.save()
            stats['actualizados'] += 1


def _procesar_hoja_regiones(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_codigo = ws.cell(row=row_idx, column=2).value
        val_orden = ws.cell(row=row_idx, column=3).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue
        codigo_limpio = clean_etl_text(str(val_codigo or ''))
        try:
            orden_val = int(val_orden) if val_orden is not None and str(val_orden).isdigit() else 100
        except Exception:
            orden_val = 100

        obj, created = Region.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'codigo': codigo_limpio, 'orden': orden_val, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if orden_val != 100 and obj.orden == 100:
                obj.orden = orden_val
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_ciudades(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_region = ws.cell(row=row_idx, column=2).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue
        region_limpia = clean_etl_text(str(val_region or ''))

        reg_obj = None
        if region_limpia:
            reg_obj = resolver_region_estandar(region_limpia)
            if not reg_obj:
                reg_obj, _ = Region.objects.get_or_create(nombre=region_limpia, defaults={'activo': True})

        obj, created = Ciudad.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'region': reg_obj, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if reg_obj and not obj.region:
                obj.region = reg_obj
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_comunas(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_ciudad = ws.cell(row=row_idx, column=2).value
        val_codigo = ws.cell(row=row_idx, column=3).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue

        ciudad_obj = None
        if val_ciudad:
            c_nom = clean_etl_text(str(val_ciudad))
            if c_nom:
                ciudad_obj = resolver_ciudad_estandar(c_nom)
                if not ciudad_obj:
                    ciudad_obj, _ = Ciudad.objects.get_or_create(nombre=c_nom, defaults={'activo': True})

        codigo_limpio = clean_etl_text(str(val_codigo or ''))

        obj, created = Comuna.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'ciudad': ciudad_obj, 'codigo': codigo_limpio, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if ciudad_obj and not obj.ciudad:
                obj.ciudad = ciudad_obj
                actualizado = True
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_sectores(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_comuna = ws.cell(row=row_idx, column=2).value
        val_codigo = ws.cell(row=row_idx, column=3).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue

        comuna_obj = None
        if val_comuna:
            c_nom = clean_etl_text(str(val_comuna))
            if c_nom:
                comuna_obj = resolver_comuna_estandar(c_nom)
                if not comuna_obj:
                    comuna_obj, _ = Comuna.objects.get_or_create(nombre=c_nom, defaults={'activo': True})

        codigo_limpio = clean_etl_text(str(val_codigo or ''))

        obj, created = Sector.objects.get_or_create(
            nombre=nombre_limpio,
            comuna=comuna_obj,
            defaults={'codigo': codigo_limpio, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def _procesar_hoja_tallas_ropa(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_orden = ws.cell(row=row_idx, column=2).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue

        try:
            orden_val = int(val_orden) if val_orden is not None and str(val_orden).isdigit() else 100
        except Exception:
            orden_val = 100

        obj, created = TallaRopa.objects.get_or_create(
            nombre=nombre_limpio,
            defaults={'orden': orden_val, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            obj.orden = orden_val
            obj.activo = True
            obj.save()
            stats['actualizados'] += 1


def _procesar_hoja_faenas(ws, stats):
    for row_idx in range(2, ws.max_row + 1):
        val_nombre = ws.cell(row=row_idx, column=1).value
        val_codigo = ws.cell(row=row_idx, column=2).value
        val_desc = ws.cell(row=row_idx, column=3).value
        val_orden = ws.cell(row=row_idx, column=4).value

        nombre_limpio = clean_etl_text(str(val_nombre or ''))
        if not nombre_limpio:
            continue

        codigo_limpio = clean_etl_text(str(val_codigo or ''))
        desc_limpia = clean_etl_text(str(val_desc or ''))
        try:
            orden_val = int(val_orden) if val_orden is not None and str(val_orden).isdigit() else 0
        except Exception:
            orden_val = 0

        from apps.administracion_finanzas.personas.models import Temporada
        from datetime import date
        temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
        if not temp_def:
            temp_def = Temporada.objects.create(
                nombre='TEMPORADA BASE',
                fecha_inicio=date.today(),
                estado='EN_CURSO',
                es_vigente_defecto=True
            )

        obj, created = Faena.objects.get_or_create(
            temporada=temp_def,
            nombre=nombre_limpio,
            defaults={'codigo': codigo_limpio, 'descripcion': desc_limpia, 'orden': orden_val, 'activo': True}
        )
        if created:
            stats['creados'] += 1
        else:
            actualizado = False
            if codigo_limpio and not obj.codigo:
                obj.codigo = codigo_limpio
                actualizado = True
            if desc_limpia and not obj.descripcion:
                obj.descripcion = desc_limpia
                actualizado = True
            if not obj.activo:
                obj.activo = True
                actualizado = True
            if orden_val != obj.orden:
                obj.orden = orden_val
                actualizado = True
            if actualizado:
                obj.save()
                stats['actualizados'] += 1


def procesar_pegado_masivo_configuracion(tipo_item: str, texto_crudo: str) -> dict:
    """
    Procesa un texto plano con múltiples líneas pegado directamente
    desde Excel o un bloc de notas para una categoría específica.
    """
    stats = {'creados': 0, 'actualizados': 0, 'errores': []}
    if not texto_crudo or not texto_crudo.strip():
        return stats

    lineas = [l.strip() for l in texto_crudo.strip().splitlines() if l.strip()]

    for linea in lineas:
        # Detectar delimitador: Tab (\t), punto y coma (;), o coma (,) si no hay tabs
        if '\t' in linea:
            partes = [p.strip() for p in linea.split('\t')]
        elif ';' in linea:
            partes = [p.strip() for p in linea.split(';')]
        else:
            partes = [linea.strip()]

        if not partes or not partes[0]:
            continue

        if tipo_item in ('cargos', 'cargo'):
            nombre = clean_etl_text(partes[0])
            if not nombre:
                continue

            # Columna 2: seccion a la que pertenece el cargo. Es su jerarquia
            # superior y por eso viene en el pegado, no se asigna despues a mano.
            nombre_seccion = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            seccion_obj, error_seccion = _resolver_seccion_para_cargo(nombre, nombre_seccion)
            if seccion_obj is None:
                stats['errores'].append(error_seccion)
                continue

            aliases = clean_etl_text(partes[2]) if len(partes) > 2 else ''
            desc = partes[3] if len(partes) > 3 else ''

            cargo, created = CargoEstandar.objects.get_or_create(
                nombre=nombre,
                defaults={'seccion': seccion_obj, 'aliases': aliases, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if cargo.seccion_id != seccion_obj.id:
                    cargo.seccion = seccion_obj
                if aliases:
                    existentes = [clean_etl_text(a) for a in (cargo.aliases or '').split(',') if clean_etl_text(a)]
                    nuevos = [clean_etl_text(a) for a in aliases.split(',') if clean_etl_text(a)]
                    cargo.aliases = ', '.join(dict.fromkeys(existentes + nuevos))
                cargo.activo = True
                cargo.save()
                stats['actualizados'] += 1

        elif tipo_item in ('gerencias', 'gerencia'):
            nombre = normalizar_gerencia_oficial(clean_etl_text(partes[0]))
            if not nombre:
                continue
            codigo = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            g, created = GerenciaArea.objects.get_or_create(
                nombre=nombre,
                defaults={'codigo': codigo, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if codigo and not g.codigo:
                    g.codigo = codigo
                g.activo = True
                g.save()
                stats['actualizados'] += 1

        elif tipo_item in ('secciones', 'seccion'):
            nombre = normalizar_seccion_estandar(clean_etl_text(partes[0]))
            if not nombre:
                continue
            # Columna 2: gerencia a la que pertenece la seccion, obligatoria.
            gerencia_obj = None
            if len(partes) > 1 and partes[1]:
                g_nom = normalizar_gerencia_oficial(clean_etl_text(partes[1]))
                if g_nom:
                    gerencia_obj, _ = GerenciaArea.objects.get_or_create(nombre=g_nom, defaults={'activo': True})
            if gerencia_obj is None:
                stats['errores'].append(
                    f"'{nombre}': falta la gerencia en la segunda columna y no se importó."
                )
                continue
            sec, created = Seccion.objects.get_or_create(
                nombre=nombre,
                gerencia=gerencia_obj,
                defaults={'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                sec.activo = True
                sec.save()
                stats['actualizados'] += 1

        elif tipo_item in ('turnos', 'turno'):
            nombre = clean_etl_text(partes[0])
            if not nombre:
                continue
            ent = _parse_hora_flexible(partes[1] if len(partes) > 1 else None, time_type(8, 0))
            sal = _parse_hora_flexible(partes[2] if len(partes) > 2 else None, time_type(18, 0))
            col = int(partes[3]) if len(partes) > 3 and partes[3].isdigit() else 60
            hol = int(partes[4]) if len(partes) > 4 and partes[4].isdigit() else 10

            t, created = Turno.objects.get_or_create(
                nombre_turno=nombre,
                defaults={
                    'entrada_teorica': ent,
                    'salida_teorica': sal,
                    'minutos_colacion': col,
                    'holgura_atraso': hol,
                    'activo': True,
                }
            )
            if created:
                stats['creados'] += 1
            else:
                t.entrada_teorica = ent
                t.salida_teorica = sal
                t.minutos_colacion = col
                t.holgura_atraso = hol
                t.activo = True
                t.save()
                stats['actualizados'] += 1

        elif tipo_item in ('centros', 'centro'):
            cod = clean_etl_text(partes[0])
            nom = clean_etl_text(partes[1]) if len(partes) > 1 else cod
            if not cod:
                continue
            c, created = CentroCosto.objects.get_or_create(
                codigo=cod,
                defaults={'nombre': nom, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if nom and c.nombre != nom:
                    c.nombre = nom
                c.activo = True
                c.save()
                stats['actualizados'] += 1

        elif tipo_item in ('contratos', 'tipo_contrato', 'contrato'):
            nom = clean_etl_text(partes[0])
            cod = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            if not nom:
                continue
            tc, created = TipoContrato.objects.get_or_create(
                nombre=nom,
                defaults={'codigo': cod, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if cod and not tc.codigo:
                    tc.codigo = cod
                tc.activo = True
                tc.save()
                stats['actualizados'] += 1

        elif tipo_item in ('regiones', 'region'):
            nom = clean_etl_text(partes[0])
            if not nom:
                continue
            cod = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            ord_val = int(partes[2]) if len(partes) > 2 and partes[2].isdigit() else 100
            reg, created = Region.objects.get_or_create(
                nombre=nom,
                defaults={'codigo': cod, 'orden': ord_val, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if cod and not reg.codigo:
                    reg.codigo = cod
                if ord_val != 100 and reg.orden == 100:
                    reg.orden = ord_val
                reg.activo = True
                reg.save()
                stats['actualizados'] += 1

        elif tipo_item in ('ciudades', 'ciudad'):
            nom = clean_etl_text(partes[0])
            reg_nom = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            if not nom:
                continue
            reg_obj = None
            if reg_nom:
                reg_obj = resolver_region_estandar(reg_nom)
                if not reg_obj:
                    reg_obj, _ = Region.objects.get_or_create(nombre=reg_nom, defaults={'activo': True})
            ciu, created = Ciudad.objects.get_or_create(
                nombre=nom,
                defaults={'region': reg_obj, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if reg_obj and not ciu.region:
                    ciu.region = reg_obj
                ciu.activo = True
                ciu.save()
                stats['actualizados'] += 1

        elif tipo_item in ('comunas', 'comuna'):
            nom = clean_etl_text(partes[0])
            if not nom:
                continue
            ciu_obj = None
            if len(partes) > 1 and partes[1]:
                c_nom = clean_etl_text(partes[1])
                if c_nom:
                    ciu_obj = resolver_ciudad_estandar(c_nom)
                    if not ciu_obj:
                        ciu_obj, _ = Ciudad.objects.get_or_create(nombre=c_nom, defaults={'activo': True})
            cod = clean_etl_text(partes[2]) if len(partes) > 2 else ''
            com, created = Comuna.objects.get_or_create(
                nombre=nom,
                defaults={'ciudad': ciu_obj, 'codigo': cod, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if ciu_obj and not com.ciudad:
                    com.ciudad = ciu_obj
                if cod and not com.codigo:
                    com.codigo = cod
                com.activo = True
                com.save()
                stats['actualizados'] += 1

        elif tipo_item in ('sectores', 'sector'):
            nom = clean_etl_text(partes[0])
            if not nom:
                continue
            com_obj = None
            if len(partes) > 1 and partes[1]:
                c_nom = clean_etl_text(partes[1])
                if c_nom:
                    com_obj = resolver_comuna_estandar(c_nom)
                    if not com_obj:
                        com_obj, _ = Comuna.objects.get_or_create(nombre=c_nom, defaults={'activo': True})
            cod = clean_etl_text(partes[2]) if len(partes) > 2 else ''
            sec, created = Sector.objects.get_or_create(
                nombre=nom,
                comuna=com_obj,
                defaults={'codigo': cod, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if com_obj and not sec.comuna:
                    sec.comuna = com_obj
                if cod and not sec.codigo:
                    sec.codigo = cod
                sec.activo = True
                sec.save()
                stats['actualizados'] += 1

        elif tipo_item in ('tallas', 'talla', 'talla_ropa'):
            nom = clean_etl_text(partes[0])
            if not nom:
                continue
            ord_val = int(partes[1]) if len(partes) > 1 and partes[1].isdigit() else 100
            tal, created = TallaRopa.objects.get_or_create(
                nombre=nom,
                defaults={'orden': ord_val, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                tal.orden = ord_val
                tal.activo = True
                tal.save()
                stats['actualizados'] += 1

        elif tipo_item in ('faenas', 'faena'):
            nom = clean_etl_text(partes[0])
            if not nom:
                continue
            cod = clean_etl_text(partes[1]) if len(partes) > 1 else ''
            desc = clean_etl_text(partes[2]) if len(partes) > 2 else ''
            ord_val = int(partes[3]) if len(partes) > 3 and partes[3].isdigit() else 0
            from apps.administracion_finanzas.personas.models import Temporada
            from datetime import date
            temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
            if not temp_def:
                temp_def = Temporada.objects.create(
                    nombre='TEMPORADA BASE',
                    fecha_inicio=date.today(),
                    estado='EN_CURSO',
                    es_vigente_defecto=True
                )
            fae, created = Faena.objects.get_or_create(
                temporada=temp_def,
                nombre=nom,
                defaults={'codigo': cod, 'descripcion': desc, 'orden': ord_val, 'activo': True}
            )
            if created:
                stats['creados'] += 1
            else:
                if cod and not fae.codigo:
                    fae.codigo = cod
                if desc and not fae.descripcion:
                    fae.descripcion = desc
                if ord_val:
                    fae.orden = ord_val
                fae.activo = True
                fae.save()
                stats['actualizados'] += 1

    return stats


def _obtener_datos_catalogo(clave, query=None, align_left=None, align_center=None):
    """
    Recupera los datos de un catálogo específico con soporte para filtros de búsqueda.
    Retorna una tupla (headers, data_rows, col_alignments).
    """
    align_left = align_left or Alignment(horizontal='left', vertical='center')
    align_center = align_center or Alignment(horizontal='center', vertical='center')

    q_str = (query or '').strip()

    if clave == 'cargos':
        headers = ['CARGO_OFICIAL', 'SECCION', 'GERENCIA', 'ALIAS_IMPORTACION', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_left, 4: align_left, 5: align_center}
        qs = CargoEstandar.objects.select_related('seccion__gerencia').all()
        if q_str:
            qs = qs.filter(
                Q(nombre__icontains=q_str)
                | Q(aliases__icontains=q_str)
                | Q(seccion__nombre__icontains=q_str)
                | Q(seccion__gerencia__nombre__icontains=q_str)
            )
        qs = qs.order_by('nombre')
        rows = [
            [
                c.nombre,
                c.seccion.nombre if c.seccion else '',
                c.seccion.gerencia.nombre if c.seccion and c.seccion.gerencia else '',
                c.aliases or '',
                'ACTIVO' if c.activo else 'INACTIVO',
            ]
            for c in qs
        ]
        return headers, rows, alignments

    elif clave == 'gerencias':
        headers = ['NOMBRE_GERENCIA_O_AREA', 'CODIGO', 'ORDEN', 'ESTADO']
        alignments = {1: align_left, 2: align_center, 3: align_center, 4: align_center}
        qs = GerenciaArea.objects.all()
        if q_str:
            qs = qs.filter(Q(nombre__icontains=q_str) | Q(codigo__icontains=q_str))
        qs = qs.order_by('orden', 'nombre')
        rows = [
            [
                g.nombre,
                g.codigo or '',
                g.orden,
                'ACTIVO' if g.activo else 'INACTIVO',
            ]
            for g in qs
        ]
        return headers, rows, alignments

    elif clave == 'secciones':
        headers = ['NOMBRE_SECCION', 'GERENCIA_ASOCIADA', 'CODIGO', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_center, 4: align_center}
        qs = Seccion.objects.select_related('gerencia').all()
        if q_str:
            qs = qs.filter(
                Q(nombre__icontains=q_str)
                | Q(codigo__icontains=q_str)
                | Q(gerencia__nombre__icontains=q_str)
            )
        qs = qs.order_by('gerencia__nombre', 'nombre')
        rows = [
            [
                s.nombre,
                s.gerencia.nombre if s.gerencia else '',
                s.codigo or '',
                'ACTIVO' if s.activo else 'INACTIVO',
            ]
            for s in qs
        ]
        return headers, rows, alignments

    elif clave == 'turnos':
        headers = ['NOMBRE_TURNO', 'ENTRADA_TEORICA', 'SALIDA_TEORICA', 'MINUTOS_COLACION', 'HOLGURA_ATRASO_MIN', 'ESTADO']
        alignments = {1: align_left, 2: align_center, 3: align_center, 4: align_center, 5: align_center, 6: align_center}
        qs = Turno.objects.all()
        if q_str:
            qs = qs.filter(Q(nombre_turno__icontains=q_str))
        qs = qs.order_by('nombre_turno')
        rows = [
            [
                t.nombre_turno,
                t.entrada_teorica.strftime('%H:%M') if t.entrada_teorica else '',
                t.salida_teorica.strftime('%H:%M') if t.salida_teorica else '',
                t.minutos_colacion,
                t.holgura_atraso,
                'ACTIVO' if t.activo else 'INACTIVO',
            ]
            for t in qs
        ]
        return headers, rows, alignments

    elif clave == 'centros':
        headers = ['CODIGO_CENTRO_COSTO', 'NOMBRE_CENTRO_COSTO', 'GERENCIAS_ASOCIADAS', 'ESTADO']
        alignments = {1: align_center, 2: align_left, 3: align_left, 4: align_center}
        qs = CentroCosto.objects.prefetch_related('gerencias').all()
        if q_str:
            qs = qs.filter(
                Q(codigo__icontains=q_str)
                | Q(nombre__icontains=q_str)
                | Q(gerencias__nombre__icontains=q_str)
            ).distinct()
        qs = qs.order_by('codigo')
        rows = [
            [
                cc.codigo,
                cc.nombre,
                ', '.join(g.nombre for g in cc.gerencias.all()),
                'ACTIVO' if cc.activo else 'INACTIVO',
            ]
            for cc in qs
        ]
        return headers, rows, alignments

    elif clave == 'contratos':
        headers = ['TIPO_CONTRATO', 'CODIGO', 'ESTADO']
        alignments = {1: align_left, 2: align_center, 3: align_center}
        qs = TipoContrato.objects.all()
        if q_str:
            qs = qs.filter(Q(nombre__icontains=q_str) | Q(codigo__icontains=q_str))
        qs = qs.order_by('nombre')
        rows = [
            [
                tc.nombre,
                tc.codigo or '',
                'ACTIVO' if tc.activo else 'INACTIVO',
            ]
            for tc in qs
        ]
        return headers, rows, alignments

    elif clave == 'regiones':
        headers = ['NOMBRE_REGION', 'CODIGO', 'ORDEN', 'ESTADO']
        alignments = {1: align_left, 2: align_center, 3: align_center, 4: align_center}
        qs = Region.objects.all()
        if q_str:
            qs = qs.filter(Q(nombre__icontains=q_str) | Q(codigo__icontains=q_str))
        qs = qs.order_by('orden', 'nombre')
        rows = [
            [
                r.nombre,
                r.codigo or '',
                r.orden,
                'ACTIVO' if r.activo else 'INACTIVO',
            ]
            for r in qs
        ]
        return headers, rows, alignments

    elif clave == 'ciudades':
        headers = ['CIUDAD', 'REGION', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_center}
        qs = Ciudad.objects.select_related('region').all()
        if q_str:
            qs = qs.filter(Q(nombre__icontains=q_str) | Q(region__nombre__icontains=q_str))
        qs = qs.order_by('nombre')
        rows = [
            [
                c.nombre,
                c.region.nombre if c.region else '',
                'ACTIVO' if c.activo else 'INACTIVO',
            ]
            for c in qs
        ]
        return headers, rows, alignments

    elif clave == 'comunas':
        headers = ['COMUNA', 'CIUDAD_ASOCIADA', 'CODIGO', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_center, 4: align_center}
        qs = Comuna.objects.select_related('ciudad').all()
        if q_str:
            qs = qs.filter(
                Q(nombre__icontains=q_str)
                | Q(codigo__icontains=q_str)
                | Q(ciudad__nombre__icontains=q_str)
            )
        qs = qs.order_by('nombre')
        rows = [
            [
                com.nombre,
                com.ciudad.nombre if com.ciudad else '',
                com.codigo or '',
                'ACTIVO' if com.activo else 'INACTIVO',
            ]
            for com in qs
        ]
        return headers, rows, alignments

    elif clave == 'sectores':
        headers = ['SECTOR', 'COMUNA_ASOCIADA', 'CODIGO', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_center, 4: align_center}
        qs = Sector.objects.select_related('comuna').all()
        if q_str:
            qs = qs.filter(
                Q(nombre__icontains=q_str)
                | Q(codigo__icontains=q_str)
                | Q(comuna__nombre__icontains=q_str)
            )
        qs = qs.order_by('nombre')
        rows = [
            [
                sec.nombre,
                sec.comuna.nombre if sec.comuna else '',
                sec.codigo or '',
                'ACTIVO' if sec.activo else 'INACTIVO',
            ]
            for sec in qs
        ]
        return headers, rows, alignments

    elif clave == 'tallas':
        headers = ['TALLA', 'ORDEN', 'ESTADO']
        alignments = {1: align_center, 2: align_center, 3: align_center}
        qs = TallaRopa.objects.all()
        if q_str:
            qs = qs.filter(Q(nombre__icontains=q_str))
        qs = qs.order_by('orden', 'nombre')
        rows = [
            [
                t.nombre,
                t.orden,
                'ACTIVO' if t.activo else 'INACTIVO',
            ]
            for t in qs
        ]
        return headers, rows, alignments

    elif clave == 'faenas':
        headers = ['TEMPORADA', 'NOMBRE_FAENA', 'CODIGO', 'DESCRIPCION', 'ORDEN', 'ESTADO']
        alignments = {1: align_left, 2: align_left, 3: align_center, 4: align_left, 5: align_center, 6: align_center}
        qs = Faena.objects.select_related('temporada').all()
        if q_str:
            qs = qs.filter(
                Q(nombre__icontains=q_str)
                | Q(codigo__icontains=q_str)
                | Q(descripcion__icontains=q_str)
                | Q(temporada__nombre__icontains=q_str)
            )
        qs = qs.order_by('temporada__nombre', 'orden', 'nombre')
        rows = [
            [
                f.temporada.nombre if f.temporada else '',
                f.nombre,
                f.codigo or '',
                f.descripcion or '',
                f.orden,
                'ACTIVO' if f.activo else 'INACTIVO',
            ]
            for f in qs
        ]
        return headers, rows, alignments

    return [], [], {}


def generar_exportacion_configuracion_excel(tab=None, query=None, solo_tab=False) -> openpyxl.Workbook:
    """
    Genera un libro Excel (.xlsx) con los datos actuales del catálogo organizacional
    siguiendo la identidad visual corporativa oficial de Nimbus ERP:
    - Encabezados Azul Marino Profundo (#001E3D) con texto blanco (#FFFFFF).
    - Filas de datos con franjas cebra (#FFFFFF / #F8FAFC) y bordes sutiles (#E2E8F0).
    - Badges de estado estilizados para ACTIVO (verde suave) e INACTIVO (rojo suave).
    - Paneles inmovilizados y ajuste automático de ancho de columnas.
    """
    wb = openpyxl.Workbook()
    hoja_inicial = wb.active

    color_navy = '001E3D'
    fill_header = PatternFill(start_color=color_navy, end_color=color_navy, fill_type='solid')
    font_header = Font(name='Segoe UI', color='FFFFFF', bold=True, size=11)

    font_data = Font(name='Segoe UI', color='1E293B', size=10)

    fill_even = PatternFill(start_color='FFFFFF', end_color='FFFFFF', fill_type='solid')
    fill_odd = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')

    fill_activo = PatternFill(start_color='DCFCE7', end_color='DCFCE7', fill_type='solid')
    font_activo = Font(name='Segoe UI', color='166534', bold=True, size=9)
    fill_inactivo = PatternFill(start_color='FEE2E2', end_color='FEE2E2', fill_type='solid')
    font_inactivo = Font(name='Segoe UI', color='991B1B', bold=True, size=9)

    border_header = Border(
        left=Side(style='thin', color='334E68'),
        right=Side(style='thin', color='334E68'),
        top=Side(style='thin', color='334E68'),
        bottom=Side(style='thin', color='334E68'),
    )
    border_cell = Border(
        left=Side(style='thin', color='E2E8F0'),
        right=Side(style='thin', color='E2E8F0'),
        top=Side(style='thin', color='E2E8F0'),
        bottom=Side(style='thin', color='E2E8F0'),
    )
    align_center = Alignment(horizontal='center', vertical='center')
    align_left = Alignment(horizontal='left', vertical='center')

    catalogos_def = [
        ('cargos', 'Cargos'),
        ('gerencias', 'Gerencias'),
        ('secciones', 'Secciones'),
        ('turnos', 'Turnos'),
        ('centros', 'CentrosCosto'),
        ('contratos', 'TiposContrato'),
        ('regiones', 'Regiones'),
        ('ciudades', 'Ciudades'),
        ('comunas', 'Comunas'),
        ('sectores', 'Sectores'),
        ('tallas', 'TallasRopa'),
        ('faenas', 'Faenas'),
    ]

    tab_actual = (tab or '').lower().strip()
    dict_map = dict(catalogos_def)

    if solo_tab and tab_actual in dict_map:
        catalogos_a_procesar = [(tab_actual, dict_map[tab_actual])]
    else:
        catalogos_a_procesar = catalogos_def

    for clave, sheet_title in catalogos_a_procesar:
        ws = wb.create_sheet(title=sheet_title)

        q_filtro = query if (clave == tab_actual and query) else None
        headers, data_rows, col_alignments = _obtener_datos_catalogo(clave, q_filtro, align_left, align_center)

        # 1. Encabezados
        ws.append(headers)
        ws.row_dimensions[1].height = 28
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = fill_header
            cell.font = font_header
            cell.alignment = align_center
            cell.border = border_header

        # 2. Filas de datos
        for r_idx, row_data in enumerate(data_rows, start=2):
            ws.row_dimensions[r_idx].height = 20
            fill_row = fill_even if r_idx % 2 == 0 else fill_odd

            for c_idx, val in enumerate(row_data, start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.font = font_data
                cell.fill = fill_row
                cell.border = border_cell
                cell.alignment = col_alignments.get(c_idx, align_left)

                if headers[c_idx - 1] == 'ESTADO':
                    val_str = str(val or '').strip().upper()
                    if val_str == 'ACTIVO':
                        cell.fill = fill_activo
                        cell.font = font_activo
                    elif val_str == 'INACTIVO':
                        cell.fill = fill_inactivo
                        cell.font = font_inactivo

        # Panel inmovilizado y autofiltro
        ws.freeze_panes = 'A2'
        total_filas = max(len(data_rows) + 1, 1)
        letra_max = get_column_letter(len(headers))
        ws.auto_filter.ref = f"A1:{letra_max}{total_filas}"
        ws.views.sheetView[0].showGridLines = True

        # Ajuste de ancho de columnas
        for col in ws.columns:
            max_len = max(len(str(c.value or '')) for c in col)
            header_val = str(col[0].value or '')
            max_len = max(max_len, len(header_val))
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 16)

    # Eliminar hoja por defecto inicial
    if hoja_inicial in wb.worksheets and len(wb.worksheets) > 1:
        wb.remove(hoja_inicial)

    # Si es multihoja y se especificó tab, activarla
    if not solo_tab and tab_actual in dict_map:
        target_title = dict_map[tab_actual]
        if target_title in wb.sheetnames:
            wb.active = wb[target_title]

    return wb

