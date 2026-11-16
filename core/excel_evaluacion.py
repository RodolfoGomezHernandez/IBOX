from io import BytesIO
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from django.http import HttpResponse
from django.utils.html import strip_tags

from core.views import (
    formatear_respuesta_texto,
    _build_question_preview_payload,
    _build_evaluation_structural_kpis,
    _build_response_kpi_views,
)

def generate_excel_report(submission):
    """
    Genera un Excel ordenado para una EvaluationTaskSubmission.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resultados Evaluación"
    
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1a237e")
    header_align = Alignment(horizontal="center", vertical="center")
    header_align = Alignment(horizontal="center", vertical="center")
    
    meta_font = Font(bold=True)
    
    # Escribir metadatos
    colab = submission.evaluated_colaborador
    evaluator = submission.evaluator_user
    
    ws.append(["Metadatos de la Evaluación"])
    ws["A1"].font = Font(bold=True, size=14, color="1a237e")
    ws.append([])
    
    form = submission.evaluation_form
    answers = submission.answers_payload or {}
    structural_kpis = _build_evaluation_structural_kpis(form, submissions=[submission])
    response_kpis = _build_response_kpi_views(form, structural_kpi=structural_kpis, submissions=[submission])
    
    person_key = submission.evaluated_colaborador.rut or f'unknown-{submission.id}'
    individual_rows = response_kpis.get('individual', {}).get('rows', [])
    person_row = next((r for r in individual_rows if r['person_key'] == person_key), None)
    
    total_comp_str = f"{round(person_row['compliance_percent'], 1)}%" if person_row and person_row.get('has_compliance') else "N/A"
    
    individual_sections = response_kpis.get('individual', {}).get('section_rows_by_person', {}).get(person_key, [])
    individual_items = response_kpis.get('individual', {}).get('item_rows_by_person', {}).get(person_key, [])
    individual_questions = response_kpis.get('individual', {}).get('question_rows_by_person', {}).get(person_key, [])
    
    meta = [
        ("Campaña:", submission.evaluation_form.campaign.title if submission.evaluation_form.campaign else "N/A"),
        ("Formulario:", submission.evaluation_form.title),
        ("Evaluado:", colab.nombre_completo),
        ("Cargo:", colab.cargo if colab.cargo else "N/A"),
        ("Evaluador:", f"{evaluator.first_name} {evaluator.last_name} ({evaluator.username})"),
        ("Fecha Completado:", submission.completed_at.strftime('%d/%m/%Y %H:%M')),
        ("Cumplimiento Global:", total_comp_str),
    ]
    
    for row in meta:
        ws.append(row)
        ws.cell(row=ws.max_row, column=1).font = meta_font
        
    ws.append([])
    ws.append([])
    
    # Headers de la tabla
    headers = ["Sección / Ítem / Pregunta", "Puntaje Obtenido", "Puntaje Esperado", "% de Cumplimiento", "Respuesta"]
    ws.append(headers)
    
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=ws.max_row, column=col_num)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        
    # Ancho de columnas
    ws.column_dimensions['A'].width = 60
    ws.column_dimensions['B'].width = 18
    ws.column_dimensions['C'].width = 18
    ws.column_dimensions['D'].width = 18
    ws.column_dimensions['E'].width = 70
    
    # Datos
    sections = form.sections.prefetch_related('items__questions__options', 'questions__options').order_by('sort_order', 'id')
    
    def get_section_kpi(section_id):
        for s in individual_sections:
            if s.get('section_id') == section_id:
                return s
        return None

    def get_item_kpi(item_id):
        for i in individual_items:
            if i.get('item_id') == item_id:
                return i
        return None
        
    def get_question_kpi(question_id):
        for q in individual_questions:
            if q.get('question_id') == question_id:
                return q
        return None
    
    # Helpers
    section_fill = PatternFill("solid", fgColor="E2E8F0")
    item_fill = PatternFill("solid", fgColor="F1F5F9")
    
    for section in sections:
        sec_kpi = get_section_kpi(section.id)
        sec_comp = f"{round(sec_kpi['compliance_percent'], 1)}%" if sec_kpi and sec_kpi.get('has_compliance') else "-"
        
        ws.append([f"Sección: {section.title}", "", "", sec_comp])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        ws.cell(row=ws.max_row, column=4).font = Font(bold=True)
        ws.cell(row=ws.max_row, column=4).alignment = Alignment(horizontal="center")
        for col_num in range(1, 6):
            ws.cell(row=ws.max_row, column=col_num).fill = section_fill
            
        for item in section.items.order_by('sort_order', 'id'):
            item_kpi = get_item_kpi(item.id)
            item_comp = f"{round(item_kpi['compliance_percent'], 1)}%" if item_kpi and item_kpi.get('has_compliance') else "-"
            
            ws.append([f"Ítem: {item.title}", "", "", item_comp])
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True, italic=True)
            ws.cell(row=ws.max_row, column=4).font = Font(bold=True)
            ws.cell(row=ws.max_row, column=4).alignment = Alignment(horizontal="center")
            for col_num in range(1, 6):
                ws.cell(row=ws.max_row, column=col_num).fill = item_fill
                
            for q in item.questions.order_by('sort_order', 'id'):
                q_payload = _build_question_preview_payload(q)
                ans_val = answers.get(f'q_{q.id}')
                
                if q_payload.get('use_in_score'):
                    q_kpi = get_question_kpi(q.id)
                    if q_kpi:
                        score_raw = q_kpi.get('obtained_score')
                        expected_raw = q_kpi.get('expected_score')
                        comp_percent = q_kpi.get('compliance_percent')
                    else:
                        score_raw = None
                        expected_raw = None
                        comp_percent = None
                    
                    score_str = f"{round(score_raw, 1)}" if score_raw is not None else "-"
                    exp_str = f"{round(expected_raw, 1)}" if expected_raw is not None else "-"
                    comp_str = f"{round(comp_percent, 1)}%" if comp_percent is not None else "-"
                else:
                    score_str, exp_str, comp_str = "N/A", "N/A", "N/A"
                    
                ws.append([f"  • {strip_tags(q.prompt)}", score_str, exp_str, comp_str, formatear_respuesta_texto(ans_val)])
                ws.cell(row=ws.max_row, column=2).alignment = Alignment(horizontal="center")
                ws.cell(row=ws.max_row, column=3).alignment = Alignment(horizontal="center")
                ws.cell(row=ws.max_row, column=4).alignment = Alignment(horizontal="center")
                ws.cell(row=ws.max_row, column=5).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                
        for q in section.questions.filter(item__isnull=True).order_by('sort_order', 'id'):
            q_payload = _build_question_preview_payload(q)
            ans_val = answers.get(f'q_{q.id}')
            
            if q_payload.get('use_in_score'):
                q_kpi = get_question_kpi(q.id)
                if q_kpi:
                    score_raw = q_kpi.get('obtained_score')
                    expected_raw = q_kpi.get('expected_score')
                    comp_percent = q_kpi.get('compliance_percent')
                else:
                    score_raw = None
                    expected_raw = None
                    comp_percent = None
                
                score_str = f"{round(score_raw, 1)}" if score_raw is not None else "-"
                exp_str = f"{round(expected_raw, 1)}" if expected_raw is not None else "-"
                comp_str = f"{round(comp_percent, 1)}%" if comp_percent is not None else "-"
            else:
                score_str, exp_str, comp_str = "N/A", "N/A", "N/A"
                
            ws.append([f"  • {strip_tags(q.prompt)}", score_str, exp_str, comp_str, formatear_respuesta_texto(ans_val)])
            ws.cell(row=ws.max_row, column=2).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=3).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=4).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=5).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
            
    # Form questions
    form_questions = form.questions.filter(section__isnull=True, item__isnull=True).order_by('sort_order', 'id')
    if form_questions.exists():
        ws.append([f"Preguntas Generales"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        for col_num in range(1, 6):
            ws.cell(row=ws.max_row, column=col_num).fill = section_fill
            
        for q in form_questions:
            q_payload = _build_question_preview_payload(q)
            ans_val = answers.get(f'q_{q.id}')
            
            if q_payload.get('use_in_score'):
                q_kpi = get_question_kpi(q.id)
                if q_kpi:
                    score_raw = q_kpi.get('obtained_score')
                    expected_raw = q_kpi.get('expected_score')
                    comp_percent = q_kpi.get('compliance_percent')
                else:
                    score_raw = None
                    expected_raw = None
                    comp_percent = None
                
                score_str = f"{round(score_raw, 1)}" if score_raw is not None else "-"
                exp_str = f"{round(expected_raw, 1)}" if expected_raw is not None else "-"
                comp_str = f"{round(comp_percent, 1)}%" if comp_percent is not None else "-"
            else:
                score_str, exp_str, comp_str = "N/A", "N/A", "N/A"
                
            ws.append([f"  • {strip_tags(q.prompt)}", score_str, exp_str, comp_str, formatear_respuesta_texto(ans_val)])
            ws.cell(row=ws.max_row, column=2).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=3).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=4).alignment = Alignment(horizontal="center")
            ws.cell(row=ws.max_row, column=5).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    response = HttpResponse(
        buffer.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response['Content-Disposition'] = f'attachment; filename="Evaluacion_{submission.id}.xlsx"'
    return response
