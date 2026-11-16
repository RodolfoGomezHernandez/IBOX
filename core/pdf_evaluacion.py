import os
from datetime import datetime
from io import BytesIO

from django.conf import settings
from django.http import HttpResponse
from django.utils.html import strip_tags
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Imports in-function para evitar dependencias circulares con views.py si es necesario
# pero como lo importamos aqui a nivel modulo, views.py deberia importar esto dinamicamente.
from core.models import EvaluationQuestion
from core.views import (
    formatear_respuesta_texto,
    _build_question_preview_payload,
    _build_evaluation_structural_kpis,
    _build_response_kpi_views,
)

# Separador entre respuestas multiples dentro de una misma celda del PDF.
SALTO_DE_LINEA = chr(10)


def generate_pdf_report(submission):
    """
    Genera un PDF estilizado para una EvaluationTaskSubmission,
    incluyendo logo de la compania y puntajes por pregunta.
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40,
    )
    
    styles = getSampleStyleSheet()
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Title'],
        fontName='Helvetica-Bold',
        fontSize=20,
        textColor=colors.HexColor("#1a237e"), # Aurora corporativo
        spaceAfter=20,
        alignment=0, # Left
    )
    
    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=14,
        textColor=colors.HexColor("#334155"),
        spaceAfter=10,
    )
    
    normal_style = styles['Normal']
    normal_style.fontName = 'Helvetica'
    normal_style.textColor = colors.HexColor("#475569")

    respuesta_style = ParagraphStyle(
        'RespuestaTexto',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        textColor=colors.HexColor("#475569"),
    )
    
    elements = []
    
    # 1. CABECERA (TÍTULO Y LOGO)
    import pathlib
    base_dir = pathlib.Path(settings.BASE_DIR)
    if base_dir.name == 'aurora_project':
        base_dir = base_dir.parent
    logo_path = os.path.join(base_dir, 'core', 'static', 'core', 'img', 'logo_aurora_oficial.png')
    title_p = Paragraph("Resultados de Evaluación", title_style)
    
    if os.path.exists(logo_path):
        logo = Image(logo_path, width=2*inch, height=0.7*inch, kind='proportional')
        logo.hAlign = 'RIGHT'
        
        # Tabla para poner el título a la izquierda y el logo a la derecha
        header_table = Table([[title_p, logo]], colWidths=[350, 150])
        header_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        elements.append(header_table)
    else:
        elements.append(title_p)

    elements.append(Spacer(1, 20))
    
    # 3. METADATA TABLE
    colab = submission.evaluated_colaborador
    evaluator = submission.evaluator_user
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
    
    meta_data = [
        ["Campaña:", submission.evaluation_form.campaign.title if submission.evaluation_form.campaign else "N/A"],
        ["Formulario:", submission.evaluation_form.title],
        ["Evaluado:", colab.nombre_completo],
        ["Cargo Evaluado:", colab.cargo if colab.cargo else "N/A"],
        ["Evaluador:", f"{evaluator.first_name} {evaluator.last_name} ({evaluator.username})"],
        ["Fecha Completado:", submission.completed_at.strftime('%d/%m/%Y %H:%M')],
        ["Cumplimiento Global:", total_comp_str],
    ]
    
    meta_table = Table(meta_data, colWidths=[120, 380])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0,0), (0,-1), 'Helvetica-Bold'),
        ('FONTNAME', (1,0), (1,-1), 'Helvetica'),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.HexColor("#334155")),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
    ]))
    
    elements.append(meta_table)
    elements.append(Spacer(1, 30))
    
    # 4. RESULTS DATA PROCESSING
    table_data = [
        # Header
        ["Sección / Ítem / Pregunta", "Obtenido", "Esperado", "Cumplimiento"]
    ]
    
    table_styles = [
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#1a237e")),
        ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
        ('ALIGN', (0,0), (-1,0), 'CENTER'),
        ('ALIGN', (0,0), (0,0), 'LEFT'),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0,0), (-1,0), 12),
        ('TOPPADDING', (0,0), (-1,0), 12),
        ('GRID', (0,0), (-1,-1), 1, colors.HexColor("#e2e8f0")),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]
    
    row_idx = 1
    
    sections = form.sections.prefetch_related(
        'items__questions__options', 'questions__options'
    ).order_by('sort_order', 'id')
    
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

    def celdas_de_pregunta(question):
        """Celdas de puntaje de una pregunta, siempre desde el KPI ya calculado.

        Las tres tablas de preguntas (de item, de seccion y generales) tienen que
        salir de la misma fuente. Las generales usaban las funciones de puntaje
        directamente mientras las otras dos usaban el KPI, asi que la misma
        columna mezclaba dos formulas (H16).
        """
        if not _build_question_preview_payload(question).get('use_in_score'):
            return "N/A", "N/A", "N/A"

        q_kpi = get_question_kpi(question.id) or {}
        score_raw = q_kpi.get('obtained_score')
        expected_raw = q_kpi.get('expected_score')
        comp_percent = q_kpi.get('compliance_percent')

        return (
            f"{round(score_raw, 1)}" if score_raw is not None else "-",
            f"{round(expected_raw, 1)}" if expected_raw is not None else "-",
            f"{round(comp_percent, 1)}%" if comp_percent is not None else "-",
        )


    def respuesta_de_pregunta(question):
        """Respuesta registrada, ya escapada y con un salto de linea por valor."""
        texto = formatear_respuesta_texto(answers.get(f'q_{question.id}'), separador=SALTO_DE_LINEA)
        if not texto:
            return ''
        return escape(texto).replace(SALTO_DE_LINEA, '<br/>')

    def agregar_fila_de_pregunta(question):
        """Agrega a la tabla la fila de una pregunta.

        En las preguntas de texto la respuesta ocupa las tres columnas de puntaje,
        que ahi nunca traen un valor util: asi el texto libre queda ordenado y no
        apretado contra la columna del enunciado.
        """
        nonlocal row_idx
        score_str, exp_str, comp_str = celdas_de_pregunta(question)
        respuesta = respuesta_de_pregunta(question)
        enunciado = f"• {escape(strip_tags(question.prompt))}"
        es_pregunta_de_texto = question.question_type == EvaluationQuestion.QuestionType.TEXT

        if respuesta and es_pregunta_de_texto:
            table_data.append([
                Paragraph(enunciado, normal_style),
                Paragraph(respuesta, respuesta_style),
                "", "",
            ])
            table_styles.append(('SPAN', (1, row_idx), (3, row_idx)))
            table_styles.append(('VALIGN', (1, row_idx), (3, row_idx), 'TOP'))
        else:
            if respuesta:
                enunciado += f"<br/><font size=7 color='#475569'>Respuesta:<br/>{respuesta}</font>"
            table_data.append([
                Paragraph(enunciado, normal_style),
                score_str, exp_str, comp_str,
            ])
            table_styles.append(('ALIGN', (1, row_idx), (3, row_idx), 'CENTER'))
        row_idx += 1


    for section in sections:
        # Add section row
        sec_kpi = get_section_kpi(section.id)
        sec_comp = f"{round(sec_kpi['compliance_percent'], 1)}%" if sec_kpi and sec_kpi.get('has_compliance') else "-"
        
        table_data.append([
            Paragraph(f"<b>Sección: {section.title}</b>", normal_style),
            "", "", sec_comp
        ])
        table_styles.append(('BACKGROUND', (0, row_idx), (-1, row_idx), colors.HexColor("#f1f5f9")))
        table_styles.append(('SPAN', (0, row_idx), (2, row_idx)))
        table_styles.append(('ALIGN', (3, row_idx), (3, row_idx), 'CENTER'))
        table_styles.append(('FONTNAME', (3, row_idx), (3, row_idx), 'Helvetica-Bold'))
        row_idx += 1
        
        # Process items
        for item in section.items.order_by('sort_order', 'id'):
            item_kpi = get_item_kpi(item.id)
            item_comp = f"{round(item_kpi['compliance_percent'], 1)}%" if item_kpi and item_kpi.get('has_compliance') else "-"
            
            table_data.append([
                Paragraph(f"<b>Ítem: {item.title}</b>", normal_style),
                "", "", item_comp
            ])
            table_styles.append(('BACKGROUND', (0, row_idx), (-1, row_idx), colors.HexColor("#f8fafc")))
            table_styles.append(('SPAN', (0, row_idx), (2, row_idx)))
            table_styles.append(('ALIGN', (3, row_idx), (3, row_idx), 'CENTER'))
            table_styles.append(('FONTNAME', (3, row_idx), (3, row_idx), 'Helvetica-Bold'))
            row_idx += 1
            
            for q in item.questions.order_by('sort_order', 'id'):
                agregar_fila_de_pregunta(q)
                
        # Process section-level questions
        for q in section.questions.filter(item__isnull=True).order_by('sort_order', 'id'):
            agregar_fila_de_pregunta(q)
            
    # Process form-level questions
    form_questions = form.questions.filter(section__isnull=True, item__isnull=True).order_by('sort_order', 'id')
    if form_questions.exists():
        table_data.append([
            Paragraph(f"<b>Preguntas Generales</b>", normal_style),
            "", "", ""
        ])
        table_styles.append(('BACKGROUND', (0, row_idx), (-1, row_idx), colors.HexColor("#f1f5f9")))
        table_styles.append(('SPAN', (0, row_idx), (-1, row_idx)))
        row_idx += 1
        
        for q in form_questions:
            agregar_fila_de_pregunta(q)

    result_table = Table(table_data, colWidths=[280, 70, 70, 80])
    result_table.setStyle(TableStyle(table_styles))
    
    elements.append(result_table)
    
    # Build doc
    doc.build(elements)
    
    pdf = buffer.getvalue()
    buffer.close()
    
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="Evaluacion_{submission.id}.pdf"'
    response.write(pdf)
    return response
