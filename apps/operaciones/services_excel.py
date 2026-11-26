import io

import openpyxl
from django.http import HttpResponse
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def generar_excel_operaciones(nombre_archivo: str, titulo_hoja: str, columnas: list[str], filas: list[list]) -> HttpResponse:
    """Construye una respuesta HTTP XLSX con estilo institucional Nimbus ERP."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = titulo_hoja[:31]

    header_fill = PatternFill(start_color='283C50', end_color='283C50', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True, size=10)
    header_align = Alignment(horizontal='center', vertical='center')

    ws.append(columnas)
    for col_idx in range(1, len(columnas) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align

    for fila in filas:
        ws.append(fila)

    for col_idx, col_title in enumerate(columnas, start=1):
        max_len = len(str(col_title))
        for row_idx in range(2, len(filas) + 2):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 48)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response
