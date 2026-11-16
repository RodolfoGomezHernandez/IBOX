import io
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from django.http import HttpResponse
from django.utils import timezone


AURORA_NAVY = '001E3D'
AURORA_ORANGE = 'FF5500'
AURORA_LIGHT_BLUE = '0284C7'
AURORA_BG = 'F8FAFC'
AURORA_BORDER = 'E2E8F0'

FUENTE_TITULO = Font(name='Calibri', size=16, bold=True, color='FFFFFF')
FUENTE_SUBTITULO = Font(name='Calibri', size=11, bold=True, color=AURORA_NAVY)
FUENTE_CABECERA = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
RELLENO_CABECERA = PatternFill('solid', fgColor=AURORA_NAVY)
RELLENO_TITULO = PatternFill('solid', fgColor=AURORA_NAVY)
RELLENO_FILA_PAR = PatternFill('solid', fgColor='F1F5F9')
ALINEACION_CABECERA = Alignment(horizontal='center', vertical='center', wrap_text=True)
ALINEACION_CENTRO = Alignment(horizontal='center', vertical='center')
ALINEACION_IZQ = Alignment(horizontal='left', vertical='center', wrap_text=True)

BORDE_DELGADO = Border(
    left=Side(style='thin', color=AURORA_BORDER),
    right=Side(style='thin', color=AURORA_BORDER),
    top=Side(style='thin', color=AURORA_BORDER),
    bottom=Side(style='thin', color=AURORA_BORDER),
)


def exportar_respuestas_actividad_excel(announcement):
    """
    Genera un archivo Excel estructurado con todas las respuestas recopiladas
    para la evaluación de una actividad/noticia.
    Cumple estrictamente con la regla de desglosar nombres en:
    NOMBRES, APELLIDO PATERNO y APELLIDO MATERNO.
    """
    from core.views import formatear_respuesta_texto

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Respuestas Actividad"
    ws.views.sheetView[0].showGridLines = True

    # 1. Cabecera Institucional
    ws.merge_cells('A1:G1')
    ws['A1'] = f"PEOPLE ANALYTICS - EVALUACIÓN DE ACTIVIDAD: {announcement.title.upper()}"
    ws['A1'].font = FUENTE_TITULO
    ws['A1'].fill = RELLENO_TITULO
    ws['A1'].alignment = Alignment(horizontal='left', vertical='center', indent=1)
    ws.row_dimensions[1].height = 40

    ws['A2'] = f"Actividad: {announcement.title}"
    ws['A2'].font = FUENTE_SUBTITULO
    ws['A3'] = f"Modalidad: {'Pública (Abierta / Anónima)' if announcement.evaluation_is_public else 'Privada (Autenticación requerida)'}"
    ws['A3'].font = Font(name='Calibri', size=10, italic=True)
    ws['A4'] = f"Fecha de generación: {timezone.localtime():%d/%m/%Y %H:%M}"
    ws['A4'].font = Font(name='Calibri', size=9, color='64748B')

    # 2. Preguntas de la Actividad
    questions = announcement.evaluation_questions or []

    # 3. Columnas de Encabezado
    # Cumplimiento estricto: NOMBRES, APELLIDO PATERNO, APELLIDO MATERNO
    headers = [
        'ID RESPUESTA',
        'FECHA Y HORA',
        'TIPO RESPUESTA',
        'RUT',
        'NOMBRES',
        'APELLIDO PATERNO',
        'APELLIDO MATERNO',
        'ÁREA / GERENCIA',
        'SECCIÓN',
        'CARGO',
    ]

    for q in questions:
        prompt_txt = q.get('prompt', '').strip() if isinstance(q, dict) else str(q)
        headers.append(prompt_txt)

    fila_cabecera = 6
    ws.row_dimensions[fila_cabecera].height = 32

    for col_idx, header_text in enumerate(headers, start=1):
        cell = ws.cell(row=fila_cabecera, column=col_idx, value=header_text)
        cell.font = FUENTE_CABECERA
        cell.fill = RELLENO_CABECERA
        cell.alignment = ALINEACION_CABECERA
        cell.border = BORDE_DELGADO

    # 4. Datos de las Respuestas
    submissions = (
        announcement.evaluation_submissions
        .select_related('user', 'colaborador')
        .order_by('completed_at')
    )

    fila_actual = fila_cabecera + 1
    for idx, sub in enumerate(submissions, start=1):
        ws.row_dimensions[fila_actual].height = 22
        relleno = RELLENO_FILA_PAR if idx % 2 == 0 else PatternFill(fill_type=None)

        tipo_resp = 'PÚBLICA / ANÓNIMA' if sub.is_public or not sub.user else 'COLABORADOR'
        colaborador = sub.colaborador

        if colaborador:
            rut = colaborador.rut or ''
            nombres = (colaborador.nombres or '').strip().upper()
            apellido_paterno = (colaborador.primer_apellido or '').strip().upper()
            apellido_materno = (colaborador.segundo_apellido or '').strip().upper()
            area = (colaborador.area or '').strip().upper()
            seccion = (colaborador.seccion or '').strip().upper()
            cargo = (colaborador.cargo or '').strip().upper()
        elif sub.user:
            rut = sub.user.username
            nombres = (sub.user.first_name or '').strip().upper() or sub.user.username
            last_name_parts = (sub.user.last_name or '').strip().split(maxsplit=1)
            apellido_paterno = last_name_parts[0].upper() if len(last_name_parts) > 0 else ''
            apellido_materno = last_name_parts[1].upper() if len(last_name_parts) > 1 else ''
            area = 'SISTEMA'
            seccion = ''
            cargo = ''
        else:
            rut = 'ANÓNIMO'
            nombres = 'ANÓNIMO'
            apellido_paterno = ''
            apellido_materno = ''
            area = 'PÚBLICO GENERAL'
            seccion = ''
            cargo = ''

        datos_fila = [
            sub.id,
            timezone.localtime(sub.completed_at).strftime('%d/%m/%Y %H:%M'),
            tipo_resp,
            rut,
            nombres,
            apellido_paterno,
            apellido_materno,
            area,
            seccion,
            cargo,
        ]

        answers = sub.answers_payload if isinstance(sub.answers_payload, dict) else {}
        for q in questions:
            q_id = q.get('id') if isinstance(q, dict) else str(q)
            raw_val = answers.get(q_id) if q_id else None
            texto_resp = formatear_respuesta_texto(raw_val)
            datos_fila.append(texto_resp)

        for col_idx, valor in enumerate(datos_fila, start=1):
            cell = ws.cell(row=fila_actual, column=col_idx, value=valor)
            cell.font = Font(name='Calibri', size=10)
            if relleno.fill_type:
                cell.fill = relleno
            cell.border = BORDE_DELGADO
            if col_idx in [1, 2, 3, 4]:
                cell.alignment = ALINEACION_CENTRO
            else:
                cell.alignment = ALINEACION_IZQ

        fila_actual += 1

    # 5. Autoajuste de anchos de columna
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            # No considerar la fila 1 combinada para el ancho
            if cell.row == 1:
                continue
            val_str = str(cell.value or '')
            if len(val_str) > max_len:
                max_len = len(val_str)
        # Limitar ancho razonable entre 12 y 50 caracteres
        ws.column_dimensions[col_letter].width = max(12, min(max_len + 4, 50))

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    nombre_archivo = f"Respuestas_Actividad_{announcement.id}.xlsx"
    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response
