"""Exportable de KPIs a nivel de campaña, en varias hojas y con formato Aurora.

Reemplaza al CSV plano del tablero: mismo alcance de datos, pero con el detalle
completo que el CSV no podia representar, hasta el nivel de pregunta por persona.

Todos los porcentajes salen del mismo motor que alimenta la pantalla
(_build_evaluation_structural_kpis, _build_response_kpi_views y
_build_company_overview_kpis), asi que el archivo y el tablero no pueden
discrepar.
"""

import os
from io import BytesIO

import openpyxl
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import strip_tags
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.views import (
    _build_company_overview_kpis,
    _build_evaluation_form_kpi_snapshots,
    _build_evaluation_structural_kpis,
    _build_response_kpi_views,
    _get_default_kpi_snapshot,
)

# Paleta corporativa, tomada de las variables CSS de base.html.
AURORA_SKY = '0277BD'
AURORA_ORANGE = 'FF5500'
AURORA_CHARCOAL = '424242'
AURORA_MIST = 'F5F5F5'

FUENTE_TITULO = Font(bold=True, size=16, color=AURORA_CHARCOAL)
FUENTE_SUBTITULO = Font(bold=True, size=11, color=AURORA_SKY)
FUENTE_CABECERA = Font(bold=True, size=10, color='FFFFFF')
RELLENO_CABECERA = PatternFill('solid', fgColor=AURORA_SKY)
RELLENO_SUAVE = PatternFill('solid', fgColor=AURORA_MIST)
FUENTE_ETIQUETA = Font(bold=True, color=AURORA_CHARCOAL)
ALINEACION_CABECERA = Alignment(horizontal='center', vertical='center', wrap_text=True)


def _texto(valor):
    return strip_tags(str(valor or '')).strip()


def _porcentaje(valor):
    """Devuelve el numero para que Excel lo trate como tal, o '-' si no hay dato."""
    return round(float(valor), 2) if valor is not None else '-'


def _escribir_cabecera(hoja, columnas):
    hoja.append(columnas)
    fila = hoja.max_row
    for indice in range(1, len(columnas) + 1):
        celda = hoja.cell(row=fila, column=indice)
        celda.font = FUENTE_CABECERA
        celda.fill = RELLENO_CABECERA
        celda.alignment = ALINEACION_CABECERA
    hoja.freeze_panes = hoja.cell(row=fila + 1, column=1)


def _ajustar_anchos(hoja, anchos):
    for indice, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(indice)].width = ancho


def _agregar_logo(hoja):
    ruta_base = settings.BASE_DIR
    if os.path.basename(str(ruta_base)) == 'aurora_project':
        ruta_base = os.path.dirname(str(ruta_base))
    ruta_logo = os.path.join(str(ruta_base), 'core', 'static', 'core', 'img', 'logo_aurora_oficial.png')
    if not os.path.exists(ruta_logo):
        return
    try:
        logo = ExcelImage(ruta_logo)
        logo.height = 48
        logo.width = 140
        hoja.add_image(logo, 'D1')
    except Exception:
        # El logo es decorativo: si openpyxl no puede incrustarlo (falta Pillow,
        # archivo corrupto), el informe se genera igual.
        pass


def _hoja_resumen(libro, campaign, evaluations, empresa, generado_por):
    hoja = libro.active
    hoja.title = 'Resumen'
    _ajustar_anchos(hoja, [34, 22, 22, 24, 20])
    _agregar_logo(hoja)

    hoja['A1'] = 'Informe de KPIs de evaluacion'
    hoja['A1'].font = FUENTE_TITULO
    hoja['A2'] = campaign.title if campaign else 'Todas las campañas'
    hoja['A2'].font = FUENTE_SUBTITULO

    hoja.append([])
    for etiqueta, valor in (
        ('Generado', timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M')),
        ('Generado por', generado_por),
        ('Formularios incluidos', len(evaluations)),
    ):
        hoja.append([etiqueta, valor])
        hoja.cell(row=hoja.max_row, column=1).font = FUENTE_ETIQUETA

    hoja.append([])
    hoja.append(['Indicadores consolidados'])
    hoja.cell(row=hoja.max_row, column=1).font = FUENTE_SUBTITULO

    if empresa:
        indicadores = [
            ('Cumplimiento general (%)', _porcentaje(empresa.get('overall_compliance_percent'))),
            ('Completitud de respuestas (%)', _porcentaje(empresa.get('overall_completion_percent'))),
            ('Personas evaluadas', empresa.get('people_count') or 0),
            ('Personas con puntaje', empresa.get('scored_people_count') or 0),
            ('Envios recibidos', empresa.get('submission_count') or 0),
            ('Personas sobre la meta (>= 90%)', empresa.get('people_at_or_above_target') or 0),
        ]
    else:
        indicadores = [('Sin datos', '-')]

    for etiqueta, valor in indicadores:
        hoja.append([etiqueta, valor])
        hoja.cell(row=hoja.max_row, column=1).font = FUENTE_ETIQUETA

    hoja.append([])
    hoja.append(['Distribucion por banda de desempeño'])
    hoja.cell(row=hoja.max_row, column=1).font = FUENTE_SUBTITULO
    _escribir_cabecera(hoja, ['Banda', 'Rango', 'Personas', 'Participacion (%)'])
    for banda in ((empresa or {}).get('band_rows') or []):
        hoja.append([
            _texto(banda.get('label')),
            _texto(banda.get('range_label')),
            banda.get('people_count') or 0,
            _porcentaje(banda.get('share_percent')),
        ])

    hoja.append([])
    nota = hoja.cell(row=hoja.max_row + 1, column=1)
    nota.value = (
        'El cumplimiento general es el promedio simple del % consolidado de cada persona '
        'evaluada: cada persona pesa igual, sin importar cuantos evaluadores la respondieron.'
    )
    nota.font = Font(italic=True, size=9, color=AURORA_CHARCOAL)


def _hoja_formularios(libro, evaluations, kpi_por_formulario, cumplimiento_por_formulario):
    hoja = libro.create_sheet('Formularios')
    _ajustar_anchos(hoja, [40, 12, 12, 16, 16, 16, 16, 18, 18, 22])
    _escribir_cabecera(hoja, [
        'Formulario', 'Publicado', 'Envios', 'Evaluadores', 'Evaluados',
        'Objetivo', 'Cobertura (%)', 'Completitud (%)', 'Cumplimiento (%)', 'Ultima respuesta',
    ])
    for evaluation in evaluations:
        kpi = kpi_por_formulario.get(evaluation.id) or _get_default_kpi_snapshot()
        ultima = kpi.get('latest_completed_at')
        hoja.append([
            _texto(evaluation.title),
            'Si' if evaluation.is_published else 'No',
            kpi.get('total_submissions') or 0,
            kpi.get('unique_evaluators') or 0,
            kpi.get('completed_targets') or 0,
            kpi.get('expected_targets') or 0,
            _porcentaje(kpi.get('target_coverage_percent')),
            _porcentaje(kpi.get('avg_answer_completion_percent')),
            _porcentaje(cumplimiento_por_formulario.get(evaluation.id)),
            timezone.localtime(ultima).strftime('%d/%m/%Y %H:%M') if ultima else '',
        ])


def _hoja_personas(libro, filas_persona):
    hoja = libro.create_sheet('Personas')
    _ajustar_anchos(hoja, [38, 16, 12, 14, 18, 18, 16, 16, 18])
    _escribir_cabecera(hoja, [
        'Persona', 'RUT', 'Envios', 'Evaluadores', 'Respondidas', 'Esperadas',
        'Completitud (%)', 'Cumplimiento (%)', 'Estado',
    ])
    for fila in filas_persona:
        hoja.append([
            _texto(fila.get('target_name')),
            _texto(fila.get('target_rut')),
            fila.get('submission_count') or 0,
            fila.get('evaluator_count') or 0,
            fila.get('answered_questions_total') or 0,
            fila.get('expected_questions_total') or 0,
            _porcentaje(fila.get('completion_percent')),
            _porcentaje(fila.get('compliance_percent')),
            _texto(fila.get('completion_status_label')),
        ])


def _hoja_cortes(libro, titulo, filas, encabezado_nombre):
    hoja = libro.create_sheet(titulo)
    _ajustar_anchos(hoja, [40, 30, 14, 18, 16, 18])
    columnas = [encabezado_nombre]
    if encabezado_nombre == 'Sub-dimension':
        columnas.append('Dimension')
    columnas += ['Peso (%)', 'Cumplimiento (%)', 'Brecha (%)', 'Completitud (%)']
    _escribir_cabecera(hoja, columnas)

    for fila in filas:
        datos = [_texto(fila.get('name'))]
        if encabezado_nombre == 'Sub-dimension':
            datos.append(_texto(fila.get('dimension_name')))
        datos += [
            _porcentaje(fila.get('weight_percentage')),
            _porcentaje(fila.get('score_percent')),
            _porcentaje(fila.get('gap_percent')),
            _porcentaje(fila.get('completion_percent')),
        ]
        hoja.append(datos)


def _hoja_detalle_seccion(libro, filas_persona, secciones_por_persona):
    hoja = libro.create_sheet('Detalle por seccion')
    _ajustar_anchos(hoja, [34, 16, 34, 14, 18, 18])
    _escribir_cabecera(hoja, [
        'Persona', 'RUT', 'Seccion / Dimension', 'Peso (%)', 'Cumplimiento (%)', 'Completitud (%)',
    ])
    for persona in filas_persona:
        for fila in secciones_por_persona.get(persona['person_key']) or []:
            hoja.append([
                _texto(persona.get('target_name')),
                _texto(persona.get('target_rut')),
                _texto(fila.get('section_title')),
                _porcentaje(fila.get('section_weight_percentage')),
                _porcentaje(fila.get('compliance_percent')),
                _porcentaje(fila.get('completion_percent')),
            ])


def _hoja_detalle_item(libro, filas_persona, items_por_persona):
    hoja = libro.create_sheet('Detalle por item')
    _ajustar_anchos(hoja, [34, 16, 30, 30, 14, 18, 18])
    _escribir_cabecera(hoja, [
        'Persona', 'RUT', 'Seccion', 'Item / Sub-dimension', 'Peso (%)',
        'Cumplimiento (%)', 'Completitud (%)',
    ])
    for persona in filas_persona:
        for fila in items_por_persona.get(persona['person_key']) or []:
            hoja.append([
                _texto(persona.get('target_name')),
                _texto(persona.get('target_rut')),
                _texto(fila.get('section_title')),
                _texto(fila.get('item_title')),
                _porcentaje(fila.get('item_weight_percentage')),
                _porcentaje(fila.get('compliance_percent')),
                _porcentaje(fila.get('completion_percent')),
            ])


def _hoja_detalle_pregunta(libro, filas_persona, preguntas_por_persona):
    hoja = libro.create_sheet('Detalle por pregunta')
    _ajustar_anchos(hoja, [30, 15, 24, 24, 52, 16, 12, 14, 14, 16, 34])
    _escribir_cabecera(hoja, [
        'Persona', 'RUT', 'Seccion', 'Item', 'Pregunta', 'Tipo', 'Peso (%)',
        'Obtenido', 'Meta', 'Cumplimiento (%)', 'Respuesta(s)',
    ])
    for persona in filas_persona:
        for fila in preguntas_por_persona.get(persona['person_key']) or []:
            respuestas = fila.get('answers') or []
            respuestas_texto = ' | '.join(
                _texto(r) if not isinstance(r, (dict, list)) else _texto(r)
                for r in respuestas
            )
            hoja.append([
                _texto(persona.get('target_name')),
                _texto(persona.get('target_rut')),
                _texto(fila.get('section_title')),
                _texto(fila.get('item_title')),
                _texto(fila.get('prompt')),
                _texto(fila.get('question_type_label')),
                _porcentaje(fila.get('question_weight_percentage')),
                _porcentaje(fila.get('obtained_score')),
                _porcentaje(fila.get('expected_score')),
                _porcentaje(fila.get('compliance_percent')),
                respuestas_texto[:500],
            ])


def generate_campaign_kpi_excel(evaluations, campaign=None, generado_por=''):
    """Construye el libro de KPIs de campaña y lo devuelve como HttpResponse."""
    evaluations = list(evaluations or [])

    kpi_por_formulario = _build_evaluation_form_kpi_snapshots(evaluations)

    cumplimiento_por_formulario = {}
    for evaluation in evaluations:
        estructural = _build_evaluation_structural_kpis(evaluation)
        cumplimiento_por_formulario[evaluation.id] = estructural.get('overall_weighted_score')

    if evaluations:
        estructural_global = _build_evaluation_structural_kpis(evaluations)
        vistas = _build_response_kpi_views(evaluations, structural_kpi=estructural_global)
        empresa = _build_company_overview_kpis(
            evaluations,
            structural_kpi=estructural_global,
            response_kpi_views=vistas,
        )
        individual = vistas.get('individual') or {}
    else:
        empresa = None
        individual = {}

    filas_persona = individual.get('rows') or []

    libro = openpyxl.Workbook()
    _hoja_resumen(libro, campaign, evaluations, empresa, generado_por)
    _hoja_formularios(libro, evaluations, kpi_por_formulario, cumplimiento_por_formulario)
    _hoja_personas(libro, filas_persona)
    _hoja_cortes(libro, 'Dimensiones', (empresa or {}).get('dimension_rows') or [], 'Dimension')
    _hoja_cortes(libro, 'Sub-dimensiones', (empresa or {}).get('subdimension_rows') or [], 'Sub-dimension')
    _hoja_detalle_seccion(libro, filas_persona, individual.get('section_rows_by_person') or {})
    _hoja_detalle_item(libro, filas_persona, individual.get('item_rows_by_person') or {})
    _hoja_detalle_pregunta(libro, filas_persona, individual.get('question_rows_by_person') or {})

    buffer = BytesIO()
    libro.save(buffer)
    buffer.seek(0)

    nombre = 'kpis_campana' if campaign else 'kpis_evaluaciones'
    marca = timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')
    respuesta = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    respuesta['Content-Disposition'] = f'attachment; filename={nombre}_{marca}.xlsx'
    return respuesta
