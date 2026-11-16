import io
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple
from django.utils import timezone
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel

from core.models import IntranetMinute, clean_etl_text

# Columnas de dias en la planilla: C (3) hasta I (9), es decir Lunes a Domingo.
PRIMERA_COLUMNA_DIA = 3
ULTIMA_COLUMNA_DIA = 9

# Mapeo universal de meses en español e inglés (nombres completos y abreviaturas).
MESES_MAPA: Dict[str, int] = {
    'ene': 1, 'enero': 1, 'jan': 1, 'january': 1,
    'feb': 2, 'febrero': 2, 'february': 2,
    'mar': 3, 'marzo': 3, 'march': 3,
    'abr': 4, 'abril': 4, 'apr': 4, 'april': 4,
    'may': 5, 'mayo': 5,
    'jun': 6, 'junio': 6, 'june': 6,
    'jul': 7, 'julio': 7, 'july': 7,
    'ago': 8, 'agosto': 8, 'aug': 8, 'august': 8,
    'sep': 9, 'sept': 9, 'set': 9, 'septiembre': 9, 'setiembre': 9, 'september': 9,
    'oct': 10, 'octubre': 10, 'october': 10,
    'nov': 11, 'noviembre': 11, 'november': 11,
    'dic': 12, 'diciembre': 12, 'dec': 12, 'december': 12,
}

# Desplazamiento en días para cabeceras que solo indican el nombre del día.
DIAS_SEMANA_OFFSET: Dict[str, int] = {
    'lunes': 0, 'mon': 0, 'monday': 0,
    'martes': 1, 'tue': 1, 'tuesday': 1,
    'miercoles': 2, 'miércoles': 2, 'wed': 2, 'wednesday': 2,
    'jueves': 3, 'thu': 3, 'thursday': 3,
    'viernes': 4, 'fri': 4, 'friday': 4,
    'sabado': 5, 'sábado': 5, 'sat': 5, 'saturday': 5,
    'domingo': 6, 'sun': 6, 'sunday': 6,
}

# Categorias del menu almacenadas en IntranetMinute.menu_data.
CATEGORIAS_MENU = (
    'ensaladas',
    'sopa',
    'legumbres',
    'tradicional',
    'campestre',
    'hipocalorico',
    'postres',
)

# Palabras clave por familia. Se buscan primero en las etiquetas de las columnas
# PLATO y ALTERNATIVA, que es donde el casino describe el tipo de preparacion.
PALABRAS_ENSALADA = ('ENSALADA',)
PALABRAS_SOPA = ('SOPA', 'CONSOME')
PALABRAS_LEGUMBRES = ('LEGUMBRE', 'TAZON', 'GUISO')
PALABRAS_HIPOCALORICO = ('HUERTA', 'HIPOCALORICO', 'DIETETICO', 'LIGHT', 'SALUDABLE', 'VEGETARIANO')
PALABRAS_CAMPESTRE = ('CAMPESTRE',)
PALABRAS_POSTRE = (
    'POSTRE', 'JALEA', 'LACTEO', 'FRUTA', 'PASTELERIA', 'DULCE', 'HELADO',
    'YOGUR', 'COMPOTA', 'MOUSSE', 'FLAN', 'MACEDONIA', 'GELATINA', 'KUCHEN',
    'MANJAR', 'TORTA',
)

# Subconjunto seguro para deducir postres desde el nombre del plato cuando la
# etiqueta de la fila no dice nada reconocible. Deliberadamente no incluye
# palabras ambiguas como CREMA o FRUTA, que tambien aparecen en platos salados.
PALABRAS_POSTRE_PLATO = (
    'JALEA', 'FLAN', 'HELADO', 'MOUSSE', 'MACEDONIA', 'COMPOTA', 'KUCHEN',
    'MANJAR', 'GELATINA', 'BRAZO DE REINA',
)


def _contiene(texto: str, palabras: Tuple[str, ...]) -> bool:
    """Indica si alguna de las palabras clave aparece dentro del texto."""
    return any(palabra in texto for palabra in palabras)


def _clasificar_item(plato_cat: str, alternativa: str, dish_name: str) -> str:
    """
    Determina a que categoria del menu pertenece un plato.

    Se prioriza lo declarado en las columnas PLATO y ALTERNATIVA; solo si esas
    etiquetas no corresponden a ninguna familia conocida se deduce desde el
    nombre del plato. Todo lo que no calce cae en 'tradicional'.
    """
    etiquetas = f"{plato_cat} {alternativa}"

    if _contiene(etiquetas, PALABRAS_ENSALADA):
        return 'ensaladas'
    if _contiene(etiquetas, PALABRAS_SOPA):
        return 'sopa'
    if _contiene(etiquetas, PALABRAS_LEGUMBRES):
        return 'legumbres'
    if _contiene(etiquetas, PALABRAS_HIPOCALORICO):
        return 'hipocalorico'
    if _contiene(etiquetas, PALABRAS_CAMPESTRE):
        return 'campestre'
    if _contiene(etiquetas, PALABRAS_POSTRE):
        return 'postres'

    if _contiene(dish_name, PALABRAS_SOPA):
        return 'sopa'
    if _contiene(dish_name, PALABRAS_LEGUMBRES):
        return 'legumbres'
    if _contiene(dish_name, PALABRAS_POSTRE_PLATO):
        return 'postres'

    return 'tradicional'


def _extract_calories_and_name(cell_value) -> Tuple[str, int]:
    """
    Extrae la descripción del plato y las calorías (kcal) entre corchetes o paréntesis.
    Ejemplo: 'Merluza Apanada [120 kcal]' -> ('MERLUZA APANADA', 120)
    """
    if not cell_value:
        return "", 0

    text = str(cell_value).strip()
    match = re.search(r'\[(\d+)\s*(?:kcal)?\]|\((\d+)\s*(?:kcal)?\)', text, re.IGNORECASE)
    kcal = 0
    if match:
        kcal_str = match.group(1) or match.group(2)
        kcal = int(kcal_str)
        text = re.sub(r'\[\d+\s*(?:kcal)?\]|\(\d+\s*(?:kcal)?\)', '', text, flags=re.IGNORECASE).strip()

    name = clean_etl_text(text)
    return name, kcal


def _extract_date(val, default_year: Optional[int] = None) -> Optional[date]:
    """
    Interpreta de manera versátil una fecha desde cualquier formato comúnmente usado en Excel:
    - Objetos datetime.date o datetime.datetime nativos.
    - Números de serie de Excel (int o float entre 30000 y 80000, ej: 46305).
    - Formatos numéricos de 3 partes con '/', '-', o '.' (ej: '10/10/2026', '10-10-2026', '10.10.2026', '2026-10-10', '10/10/26', '10-10-26').
    - Formatos textuales en español/inglés con día primero (ej: '10 de Oct. 2026', '10 de Octubre de 2026', '10-oct-26', '10-oct.-26', '10 de Octubre').
    - Formatos textuales con mes primero (ej: 'Octubre 10, 2026', 'Oct 10, 2026').
    - Formatos numéricos de 2 partes (ej: '10/10', '10-10', '10.10').
    - Textos mixtos que incluyen día de la semana (ej: 'Lunes 10/10/2026', 'Lunes\n10-10-2026', 'Lunes, 10 de Octubre de 2026').
    """
    if val is None:
        return None

    if default_year is None:
        default_year = timezone.localdate().year

    # 1. Fechas ya parseadas por openpyxl
    if isinstance(val, (datetime, date)):
        if isinstance(val, datetime):
            return val.date()
        return val

    # 2. Número de serie de Excel numérico (int o float)
    if isinstance(val, (int, float)):
        if 30000 <= val <= 80000:
            try:
                dt_excel = from_excel(val)
                return dt_excel.date() if isinstance(dt_excel, datetime) else dt_excel
            except Exception:
                pass
        return None

    val_str = str(val).strip()
    if not val_str:
        return None

    # 3. Número de serie de Excel guardado como cadena de texto puro
    if val_str.isdigit() and len(val_str) == 5:
        num = int(val_str)
        if 30000 <= num <= 80000:
            try:
                dt_excel = from_excel(num)
                return dt_excel.date() if isinstance(dt_excel, datetime) else dt_excel
            except Exception:
                pass

    # Normalizar espacios y saltos de línea internos
    text = re.sub(r'\s+', ' ', val_str).strip()

    # 4. Numérico completo de 3 partes: DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY, YYYY-MM-DD, DD/MM/YY
    m_num3 = re.search(r'(?<!\d)(\d{1,4})[\/\-\.](\d{1,2})[\/\-\.](\d{2,4})(?!\d)', text)
    if m_num3:
        p1, p2, p3 = int(m_num3.group(1)), int(m_num3.group(2)), int(m_num3.group(3))
        if len(m_num3.group(1)) == 4:
            yr, mon, day = p1, p2, p3
        else:
            day, mon, yr = p1, p2, p3
            if yr < 100:
                yr += 2000
        try:
            return date(yr, mon, day)
        except ValueError:
            pass

    # 5. Textual con día primero: '10 de Oct. 2026', '10 de Octubre de 2026', '10-oct-26', '10-oct.-26', '10 de Octubre'
    m_text = re.search(
        r'(\d{1,2})\s*(?:de|\/|-|\.)?\s*([a-zA-ZáéíóúÁÉÍÓÚ]{3,12})\.?(?:\s*(?:de|del)?\s*(\d{2,4}))?',
        text,
        re.IGNORECASE,
    )
    if m_text:
        day_cand = int(m_text.group(1))
        mon_str = m_text.group(2).lower()
        mon_num = MESES_MAPA.get(mon_str)
        if mon_num:
            yr_str = m_text.group(3)
            yr = int(yr_str) if yr_str else default_year
            if yr < 100:
                yr += 2000
            try:
                return date(yr, mon_num, day_cand)
            except ValueError:
                pass

    # 6. Textual con mes primero: 'Octubre 10, 2026', 'Oct 10, 2026'
    m_month_first = re.search(
        r'([a-zA-ZáéíóúÁÉÍÓÚ]{3,12})\.?,?\s*(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{2,4})?',
        text,
        re.IGNORECASE,
    )
    if m_month_first:
        mon_str = m_month_first.group(1).lower()
        mon_num = MESES_MAPA.get(mon_str)
        if mon_num:
            day_cand = int(m_month_first.group(2))
            yr_str = m_month_first.group(3)
            yr = int(yr_str) if yr_str else default_year
            if yr < 100:
                yr += 2000
            try:
                return date(yr, mon_num, day_cand)
            except ValueError:
                pass

    # 7. Numérico de 2 partes: DD/MM, DD-MM, DD.MM (asume default_year)
    m_num2 = re.search(r'(?<!\d)(\d{1,2})[\/\-\.](\d{1,2})(?!\d)', text)
    if m_num2:
        day = int(m_num2.group(1))
        mon = int(m_num2.group(2))
        try:
            return date(default_year, mon, day)
        except ValueError:
            pass

    return None


def _parse_header_date(header_val, fallback_monday=None, col_idx=0) -> date:
    """
    Interpreta una fecha desde el encabezado de columna de forma versátil.
    Si no trae fecha explícita, resuelve mediante el nombre del día
    (ej: 'Lunes' -> fallback_monday) o la posición de la columna.
    """
    default_year = fallback_monday.year if fallback_monday else timezone.localdate().year
    extracted = _extract_date(header_val, default_year=default_year)
    if extracted:
        return extracted

    # Fallback por nombre de día si aparece en el texto (ej: 'Lunes', 'Martes', 'Miércoles')
    if header_val:
        words = re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚ]+', str(header_val).lower())
        for w in words:
            if w in DIAS_SEMANA_OFFSET and fallback_monday:
                return fallback_monday + timedelta(days=DIAS_SEMANA_OFFSET[w])

    # Fallback posicional según columna del día (Lunes = 0, Martes = 1...)
    if fallback_monday:
        return fallback_monday + timedelta(days=col_idx)

    return timezone.localdate()


def generate_minuta_template(start_date=None, days: int = 7) -> io.BytesIO:
    """
    Genera un archivo Excel (.xlsx) estructurado como plantilla descargable para la Minuta del Casino.
    Soporta generar plantillas semanales (por defecto 7 días) o por períodos mayores (ej: mes completo).
    """
    if not start_date:
        today = timezone.localdate()
        start_date = today - timedelta(days=today.weekday())  # Lunes de esta semana

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Minuta Casino"

    # Estilos
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    category_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    category_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    thin_border = Border(
        left=Side(style='thin', color='E2E8F0'),
        right=Side(style='thin', color='E2E8F0'),
        top=Side(style='thin', color='E2E8F0'),
        bottom=Side(style='thin', color='E2E8F0')
    )
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=True)

    # Cabeceras (Columnas A y B + días solicitados)
    headers = ["PLATO", "ALTERNATIVA"]
    day_names = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

    for i in range(days):
        curr_date = start_date + timedelta(days=i)
        day_name = day_names[curr_date.weekday()]
        headers.append(f"{day_name}\n{curr_date.strftime('%d/%m/%Y')}")

    ws.append(headers)

    # Filas predefinidas con ejemplos amigables, con las mismas familias de
    # alternativas que usa la minuta real del casino.
    rows_def = [
        ("Ensalada", "Ensalada 1", ["Ensalada de Lechuga con Perejil [12 kcal]", "Ensalada de Lechuga con Perejil [12 kcal]", "Ensalada de Lechuga con Perejil [12 kcal]", "Ensalada de Lechuga con Perejil [12 kcal]", "Ensalada de Lechuga con Aceituna [18 kcal]", "", ""]),
        ("Ensalada", "Ensalada 2", ["Ensalada de Tomate con Sésamo [22 kcal]", "Ensalada de Pepino con Orégano [15 kcal]", "Ensalada de Zanahoria con Sésamo [44 kcal]", "Ensalada de Tomate con Orégano [23 kcal]", "Ensalada Betarraga Chilena [57 kcal]", "", ""]),
        ("Ensalada", "Ensalada 3", ["Ensalada de Apio con Aceituna [30 kcal]", "Ensalada de Choclo con Cilantro [100 kcal]", "Ensalada Cochayuyo con Salsa Verde [14 kcal]", "Ensalada de Repollo con Aceituna [20 kcal]", "", "", ""]),
        ("Sopa", "Sopa", ["Sopa de Pollo-Verduras [65 kcal]", "Consomé de Vacuno-Cilantro [36 kcal]", "Sopa de Pollo-Arroz [73 kcal]", "Sopa de Carne-Verdura [39 kcal]", "Consomé de Vacuno-Fideos [44 kcal]", "", ""]),
        ("Tazón de Legumbres", "Tazón de Legumbres", ["Tazón Carbonada de Vacuno [225 kcal]", "Tazón de Porotos con Tallarines [704 kcal]", "Tazón Pantrucas [228 kcal]", "Tazón de Garbanzos Guisados [733 kcal]", "Tazón de Arvejitas Guisadas [147 kcal]", "", ""]),
        ("Plato de Fondo", "Tradicional", ["Merluza Apanada [120 kcal]", "Salsa Boloñesa [135 kcal]", "Cazuela de Vacuno [385 kcal]", "Sándwich Completo Italiano [532 kcal]", "Curry de Cerdo [238 kcal]", "", ""]),
        ("Plato de Fondo", "Tradicional Acompañamiento", ["Puré de Papas [271 kcal]", "Fideos al Cilantro [396 kcal]", "", "Papas Fritas y Nuggets [606 kcal]", "Arroz Árabe [448 kcal]", "", ""]),
        ("Plato de Fondo", "De Mi Huerta / Hipocalórico", ["Pechuga de Pollo al Jugo [318 kcal]", "Asado Molido al Jugo [196 kcal]", "Vacuno al Coñac [258 kcal]", "", "", "", ""]),
        ("Plato de Fondo", "Hipocalórico Acompañamiento", ["Lechuga [11 kcal]", "Huevo Duro [70 kcal]", "Lechuga [11 kcal]", "", "", "", ""]),
        ("Plato de Fondo", "Campestre", ["Hígados de Pollo a la Jardinera [230 kcal]", "Porotos con Tallarines y Chorizo [780 kcal]", "Carbonada de Ave [453 kcal]", "", "", "", ""]),
        ("Plato de Fondo", "Campestre Acompañamiento", ["Arroz al Ciboulette [402 kcal]", "", "", "", "", "", ""]),
        ("Postre", "Jalea", ["Jalea [48 kcal]", "Jalea [42 kcal]", "Jalea Bicolor [27 kcal]", "Jalea de Fruta Manzana [42 kcal]", "", "", ""]),
        ("Postre", "Lácteo 1", ["Crema Catalana [165 kcal]", "Avena con Leche [101 kcal]", "Flan [128 kcal]", "", "", "", ""]),
        ("Postre", "Fruta Procesada", ["Manzana Asada y Merengue [135 kcal]", "Compota Mixta (Pera Manzana) [118 kcal]", "Macedonia [100 kcal]", "", "", "", ""]),
        ("Postre", "Fruta 1", ["Naranja [43 kcal]", "Manzana [86 kcal]", "Manzana [86 kcal]", "", "", "", ""]),
        ("Postre", "Pastelería", ["", "", "Brazo de Reina [240 kcal]", "", "", "", ""]),
    ]

    for cat, alt, examples in rows_def:
        fila_ejemplos = (examples[:days] + [""] * max(0, days - len(examples))) if days != 7 else examples
        ws.append([cat, alt] + fila_ejemplos)

    total_cols = len(headers)

    # Formatear celdas
    for row in ws.iter_rows(min_row=1, max_row=len(rows_def) + 1, min_col=1, max_col=total_cols):
        for cell in row:
            cell.border = thin_border
            if cell.row == 1:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
            elif cell.column in (1, 2):
                cell.fill = category_fill
                cell.font = category_font
                cell.alignment = left_align
            else:
                cell.alignment = left_align
                cell.font = Font(name="Calibri", size=10)

    # Anchos de columna
    ws.column_dimensions['A'].width = 20
    ws.column_dimensions['B'].width = 28
    for col_idx in range(PRIMERA_COLUMNA_DIA, total_cols + 1):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = 30

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output


def import_minuta_excel(file_obj) -> Tuple[int, List[str]]:
    """
    Parsea una planilla Excel subida e importa/actualiza las minutas para cada día.
    Retorna (count_dias_importados, lista_mensajes).

    Soporta cualquier rango de días (semanal, quincenal, mensual o multi-mes),
    escaneando dinámicamente desde la columna 3 (C) en adelante.
    Los mensajes incluyen el resultado por día y las advertencias sobre columnas
    descartadas o fechas duplicadas en la cabecera.
    """
    wb = openpyxl.load_workbook(file_obj, data_only=True)
    ws = wb.active

    messages: List[str] = []

    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    default_year = monday.year

    # Límite superior de seguridad para no iterar celdas vacías infinitas si la hoja
    # tiene formatos aplicados hasta el final de Excel (16384 columnas).
    # 370 columnas cubre holgadamente un año completo de 366 días.
    max_hoja = ws.max_column or PRIMERA_COLUMNA_DIA
    limite_col = min(max(max_hoja, PRIMERA_COLUMNA_DIA), 370)

    # Detectar si las fechas vienen en la Fila 1 o en la Fila 2
    # (ej: Fila 1 = "Lunes", Fila 2 = "10/10/2026", Filas 3+ = Platos).
    fechas_fila_1 = {}
    fechas_fila_2 = {}
    for col_excel in range(PRIMERA_COLUMNA_DIA, limite_col + 1):
        v1 = ws.cell(row=1, column=col_excel).value
        d1 = _extract_date(v1, default_year=default_year)
        if d1:
            fechas_fila_1[col_excel] = d1

        v2 = ws.cell(row=2, column=col_excel).value
        d2 = _extract_date(v2, default_year=default_year)
        if d2:
            fechas_fila_2[col_excel] = d2

    if not fechas_fila_1 and fechas_fila_2:
        fila_cabecera = 2
        min_row_platos = 3
    else:
        fila_cabecera = 1
        min_row_platos = 2

    # Filas de platos. Se leen antes de la cabecera para poder advertir
    # cuando una columna con datos quedó sin fecha y para determinar la última columna activa.
    filas = list(ws.iter_rows(min_row=min_row_platos, values_only=True))

    def _columna_tiene_datos(col_idx: int) -> bool:
        """Revisa si la columna (indice base 0) trae al menos un plato escrito."""
        for fila in filas:
            if col_idx < len(fila) and fila[col_idx] and str(fila[col_idx]).strip():
                return True
        return False

    # Determinar la última columna activa que contenga fecha, cabecera o platos
    ultima_col_activa = PRIMERA_COLUMNA_DIA
    for col_excel in range(PRIMERA_COLUMNA_DIA, limite_col + 1):
        col_idx = col_excel - 1
        h = ws.cell(row=fila_cabecera, column=col_excel).value
        h_aux = ws.cell(row=1, column=col_excel).value if fila_cabecera == 2 else None
        tiene_cabecera = bool(
            (h is not None and str(h).strip()) or
            (h_aux is not None and str(h_aux).strip())
        )
        if tiene_cabecera or _columna_tiene_datos(col_idx):
            ultima_col_activa = col_excel

    dates_map: Dict[int, date] = {}
    fechas_vistas: Dict[date, int] = {}

    for col_excel in range(PRIMERA_COLUMNA_DIA, ultima_col_activa + 1):
        col_idx = col_excel - 1  # indice base 0 dentro de las tuplas de fila
        header_val = ws.cell(row=fila_cabecera, column=col_excel).value
        letra = get_column_letter(col_excel)

        if header_val is None or not str(header_val).strip():
            val_aux = ws.cell(row=1, column=col_excel).value if fila_cabecera == 2 else None
            if val_aux and str(val_aux).strip():
                header_val = val_aux
            elif _columna_tiene_datos(col_idx):
                messages.append(
                    f"Advertencia: la columna {letra} tiene platos pero no tiene fecha en la cabecera; se omitió."
                )
                continue
            else:
                continue

        fecha = _parse_header_date(header_val, fallback_monday=monday, col_idx=col_excel - PRIMERA_COLUMNA_DIA)

        if fecha in fechas_vistas:
            letra_previa = get_column_letter(fechas_vistas[fecha])
            messages.append(
                f"Advertencia: las columnas {letra_previa} e {letra} tienen la misma fecha "
                f"({fecha.strftime('%d/%m/%Y')}); sus platos se combinaron en un solo día."
            )
        else:
            fechas_vistas[fecha] = col_excel

        dates_map[col_idx] = fecha

    if not dates_map:
        messages.append("No se encontraron fechas válidas en la cabecera de la planilla Excel.")
        return 0, messages

    # Acumular por columna (no por fecha) para no perder una columna cuando dos
    # comparten la misma fecha en la cabecera.
    datos_por_columna: Dict[int, Dict[str, List[Dict[str, any]]]] = {
        col_idx: {categoria: [] for categoria in CATEGORIAS_MENU}
        for col_idx in dates_map
    }

    for row in filas:
        if not row or len(row) < 3:
            continue

        plato_cat = clean_etl_text(str(row[0] or ""))
        alternativa = clean_etl_text(str(row[1] or ""))

        for col_idx in dates_map:
            if col_idx >= len(row):
                continue

            cell_val = row[col_idx]
            if not cell_val or not str(cell_val).strip():
                continue

            dish_name, kcal = _extract_calories_and_name(cell_val)
            if not dish_name:
                continue

            categoria = _clasificar_item(plato_cat, alternativa, dish_name)
            datos_por_columna[col_idx][categoria].append({
                'option': alternativa,
                'name': dish_name,
                'kcal': kcal,
            })

    # Consolidar por fecha, combinando columnas que compartan el mismo dia.
    daily_data: Dict[date, Dict[str, List[Dict[str, any]]]] = {}
    for col_idx in sorted(datos_por_columna):
        fecha = dates_map[col_idx]
        destino = daily_data.setdefault(fecha, {categoria: [] for categoria in CATEGORIAS_MENU})
        for categoria, items in datos_por_columna[col_idx].items():
            destino[categoria].extend(items)

    imported_count = 0

    for d_val in sorted(daily_data):
        menu_dict = daily_data[d_val]
        # Verificar si hay contenido cargado
        total_items = sum(len(v) for v in menu_dict.values())
        if total_items == 0:
            messages.append(f"Sin platos para el {d_val.strftime('%d/%m/%Y')}: la columna venía vacía.")
            continue

        # Generar un resumen limpio para el campo summary
        summary_parts = []
        if menu_dict['tradicional']:
            plato_trad = menu_dict['tradicional'][0]
            summary_parts.append(f"TRADICIONAL: {plato_trad['name']}" + (f" [{plato_trad['kcal']} KCAL]" if plato_trad['kcal'] else ""))
        if menu_dict['hipocalorico']:
            plato_hipo = menu_dict['hipocalorico'][0]
            summary_parts.append(f"HIPOCALORICO: {plato_hipo['name']}" + (f" [{plato_hipo['kcal']} KCAL]" if plato_hipo['kcal'] else ""))

        summary_text = " | ".join(summary_parts) if summary_parts else f"MENU CASINO DEL {d_val.strftime('%d/%m/%Y')}"
        title_text = clean_etl_text(f"MINUTA CASINO - {d_val.strftime('%d/%m/%Y')}")

        minute_obj, created = IntranetMinute.objects.update_or_create(
            meeting_date=d_val,
            defaults={
                'title': title_text,
                'summary': summary_text,
                'body': summary_text,
                'menu_data': menu_dict,
                'is_published': True,
            }
        )
        imported_count += 1
        action_str = "Creado" if created else "Actualizado"
        messages.append(f"{action_str} menú del {d_val.strftime('%d/%m/%Y')} con {total_items} ítems.")

    return imported_count, messages
