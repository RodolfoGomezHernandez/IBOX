import base64
import io
import json
import logging
import os
import re
import urllib.parse
import uuid
import zipfile

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd
from django.conf import settings

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q, Count
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, ListView, UpdateView

from core.decorators import group_required
from core.permissions import tiene_permiso
from apps.administracion_finanzas.rrhh.models import Ciudad, Colaborador, Comuna, PersonaBloqueada, normalizar_texto_match, GerenciaArea, Seccion, Turno
from apps.operaciones.faenas.models import Faena
from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut, rut_variantes

from ..forms import (
    CandidatoMantenedorForm,
    CandidatoConfirmacionCitacionForm,
    CandidatoPublicoForm,
    CargaMasivaCandidatosForm,
    SolicitudSeccionForm,
    CargoEdicionForm,
    LineasCargoFormSet,
    construir_formularios_por_linea,
    datos_compartidos,
    validar_linea,
    ResponsableCharlaForm,
)
from ..models import Candidato, SolicitudDotacion, SolicitudSeccion, ResponsableCharla, OrigenInscripcionCatalogo, EventoCandidato, AdjuntoEventoCandidato, FotoSolicitud, Temporada
from ..servicios import (
    metricas_embudo,
    AmbitoNoEspecificado,
    expirar_enlaces_por_cupo,
    cerrar_solicitud_por_cupo,
    cerrar_solicitud_manual,
    reabrir_solicitud_manual,
    cerrar_seccion_manual,
    eliminar_solicitud_dotacion,
    eliminar_seccion,
    contratar_candidato,
    configuracion_incompleta,
    contar_confirmados,
    filtrar_candidatos,
    obtener_configuracion,
    obtener_configuracion_seccion,
    obtener_historial_laboral_completo,
    revisar_antecedentes,
    tiene_ficha_vigente_en_dotacion,
    CAMPOS_SEGUIMIENTO_LIMPIOS,
    obtener_temporada_activa,
    registrar_participacion_temporada,
)
from ..charlas import asignar_charla_y_silla, enviar_correo_citacion
from ..telefono import normalizar_telefono_chile
from ..validaciones import (
    limpiar_param_plantilla,
    normalizar_rut,
    normalizar_rut_silencioso,
    normalizar_texto_etl,
    obtener_nombre_saludo,
    partir_nombre,
)

logger = logging.getLogger(__name__)

MENSAJE_ERROR_GENERICO = 'Ocurrió un problema al procesar la solicitud. Intenta nuevamente.'

from .common import error_interno
from .solicitudes_views import filtrar_solicitudes_dashboard
from .candidatos_views import candidatos_del_listado

@login_required
@group_required('Reclutamiento')
def exportar_historico_solicitud_excel(request, pk):
    if not tiene_permiso(request.user, 'reclutamiento.exportar'):
        messages.error(request, 'No tienes permiso para exportar reportes de reclutamiento.')
        return redirect('lista_solicitudes')

    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    # Misma fuente que el reporte en pantalla: la foto si la solicitud ya
    # cerro, las fichas vivas si sigue abierta.
    registros, _metricas, _es_foto = participantes_de_solicitud(solicitud)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Solicitud #{solicitud.id}"
    ws.views.sheetView[0].showGridLines = True

    navy_dark = '1F4E79'
    font_title = Font(name='Segoe UI', size=14, bold=True, color='1F4E79')
    font_sub = Font(name='Segoe UI', size=10, italic=True, color='595959')
    font_header = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    font_bold = Font(name='Segoe UI', size=10, bold=True)
    font_regular = Font(name='Segoe UI', size=10)
    fill_header = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type='solid')
    thin = Side(border_style='thin', color='D9D9D9')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws['A1'] = f"REPORTE HISTÓRICO DE RECLUTAMIENTO - SOLICITUD #{solicitud.id}"
    ws['A1'].font = font_title
    faena_nombre = solicitud.faena.nombre if solicitud.faena else "Sin Faena"
    ws['A2'] = f"Cargo: {solicitud.cargo} | Faena: {faena_nombre} | Área: {solicitud.area} | Solicitante: {solicitud.solicitante}"
    ws['A2'].font = font_sub

    datos_meta = [
        ("Faena / Planta:", faena_nombre),
        ("Estado Final:", solicitud.get_estado_display()),
        ("Motivo de Cierre:", solicitud.get_motivo_cierre_display() if hasattr(solicitud, 'get_motivo_cierre_display') else solicitud.motivo_cierre),
        ("Fecha Creación:", solicitud.fecha_creacion.strftime('%d/%m/%Y %H:%M') if solicitud.fecha_creacion else '-'),
        ("Fecha Requerimiento:", solicitud.fecha_necesidad.strftime('%d/%m/%Y') if solicitud.fecha_necesidad else '-'),
        ("Fecha Cierre:", solicitud.fecha_cierre.strftime('%d/%m/%Y %H:%M') if solicitud.fecha_cierre else '-'),
        ("Cerrado Por:", (solicitud.cerrado_por.get_full_name() or solicitud.cerrado_por.username) if solicitud.cerrado_por else '-'),
        ("Requerido Real:", solicitud.requeridos),
        ("Cupo de Citación:", solicitud.cantidad),
        ("Vacantes Contratadas:", solicitud.contratados_count),
        ("Cumplimiento:", f"{solicitud.porcentaje_cumplimiento}%"),
        ("Observaciones:", solicitud.observaciones_cierre or 'Sin observaciones'),
    ]

    r = 4
    for label, val in datos_meta:
        ws.cell(row=r, column=1, value=label).font = font_bold
        ws.cell(row=r, column=2, value=val).font = font_regular
        r += 1

    r += 1
    headers = ["RUT", "NOMBRES", "APELLIDO PATERNO", "APELLIDO MATERNO", "TELÉFONO", "COMUNA", "LLAMADO", "CONFIRMÓ", "ASISTIÓ", "ESTADO FINAL", "FECHA POSTULACIÓN"]
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=r, column=col_idx, value=h)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = Alignment(horizontal='center', vertical='center')

    r += 1
    for c in registros:
        nombres = getattr(c, 'nombres', '') or ''
        ap_paterno = getattr(c, 'primer_apellido', '') or ''
        ap_materno = getattr(c, 'segundo_apellido', '') or ''
        if not nombres and not ap_paterno and getattr(c, 'nombre_completo', ''):
            nombres, ap_paterno, ap_materno = partir_nombre(c.nombre_completo)

        vals = [
            c.rut,
            nombres,
            ap_paterno,
            ap_materno,
            c.telefono,
            getattr(c, 'comuna', '') or '',
            'SÍ' if c.fue_llamado else 'NO',
            'SÍ' if c.confirmo_asistencia else 'NO',
            'SÍ' if c.se_presento else 'NO',
            c.get_estado_final_display() if hasattr(c, 'get_estado_final_display') else c.get_estado_display(),
            c.fecha_postulacion.strftime('%d/%m/%Y') if getattr(c, 'fecha_postulacion', None) else '-'
        ]
        for col_idx, val in enumerate(vals, 1):
            cell = ws.cell(row=r, column=col_idx, value=val)
            cell.font = font_regular
            cell.border = border
            if col_idx in [1, 5, 7, 8, 9, 10, 11]:
                cell.alignment = Alignment(horizontal='center')
            else:
                cell.alignment = Alignment(horizontal='left')
        r += 1

    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    nombre_archivo = f"Reporte_Solicitud_{solicitud.id}_{solicitud.cargo.replace(' ', '_')}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response


# ==========================================
# 3. VISTAS DEL MANTENEDOR (CRUD)
# ==========================================


@login_required
@group_required('Reclutamiento')
def descargar_fichas_contratacion_pdf(request):
    """
    Genera y descarga en formato PDF la Ficha para Contratación con diseño oficial
    para uno o más candidatos seleccionados o para solicitudes completas.
    """
    import re
    from django.utils import timezone
    from .pdf_ficha import generar_pdf_fichas_contratacion

    ids_param = request.GET.get('ids', '') or request.POST.get('ids', '')
    ruts_param = request.GET.get('ruts', '') or request.POST.get('ruts', '')
    solicitudes_param = request.GET.get('solicitudes_ids', '') or request.POST.get('solicitudes_ids', '')
    ruts_fotos = []

    # Con una selección explícita (fichas, RUTs o solicitudes) se generan
    # exactamente las fichas seleccionadas: una solicitud reabierta conserva
    # asociadas fichas en estado DESCARTADO que la lista muestra y permite
    # marcar. Solo la descarga por filtros excluye a los descartados.
    base = Candidato.objects.select_related(
        'solicitud_asociada', 'solicitud_asociada__faena', 'solicitud_asociada__responsable_charla',
        'solicitud_origen', 'asignado_a'
    ).prefetch_related('experiencias').order_by('primer_apellido', 'nombres')
    if not (ids_param or ruts_param or solicitudes_param):
        base = base.exclude(estado='DESCARTADO')

    if ids_param:
        ids_list = [int(x.strip()) for x in ids_param.split(',') if x.strip().isdigit()]
        qs = base.filter(id__in=ids_list)
    elif ruts_param:
        ruts_list = [r.strip() for r in ruts_param.split(',') if r.strip()]
        qs = base.filter(rut__in=ruts_list)
    elif solicitudes_param:
        sols_list = [int(x.strip()) for x in solicitudes_param.split(',') if x.strip().isdigit()]
        candidatos_ids = list(Candidato.objects.filter(solicitud_asociada_id__in=sols_list).values_list('id', flat=True))
        
        # Para solicitudes cerradas o completadas, rescatar RUTs de la foto histórica
        from ..models import FotoSolicitud
        ruts_fotos = list(FotoSolicitud.objects.filter(solicitud_id__in=sols_list).values_list('rut', flat=True))
        if ruts_fotos:
            candidatos_ids_fotos = list(Candidato.objects.filter(rut__in=ruts_fotos).values_list('id', flat=True))
            candidatos_ids = list(set(candidatos_ids + candidatos_ids_fotos))
        
        qs = base.filter(id__in=candidatos_ids)
    else:
        qs = filtrar_candidatos(request.GET, request.user, base_qs=base)

    candidatos_list = list(qs)
    
    # En caso de solicitudes cerradas donde personas contratadas existan en Dotación
    if solicitudes_param and ruts_fotos:
        ruts_candidatos = set(c.rut for c in candidatos_list)
        ruts_faltantes = [r for r in ruts_fotos if r not in ruts_candidatos]
        if ruts_faltantes:
            try:
                from apps.administracion_finanzas.rrhh.models import Colaborador
                colabs_extra = list(Colaborador.objects.filter(rut__in=ruts_faltantes))
                candidatos_list.extend(colabs_extra)
            except Exception:
                pass

    if not candidatos_list:
        messages.warning(request, 'No se encontraron fichas de candidatos para exportar a PDF.')
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('lista_candidatos')

    # Limitar lote a un máximo de 100 fichas para garantizar descarga rápida sin timeout
    MAX_FICHAS_PDF = 100
    total_encontrados = len(candidatos_list)
    if total_encontrados > MAX_FICHAS_PDF:
        logger.info('[reclutamiento] Exportación PDF acotada a %d de %d candidatos para prevenir timeout', MAX_FICHAS_PDF, total_encontrados)
        candidatos_list = candidatos_list[:MAX_FICHAS_PDF]

    try:
        buffer = generar_pdf_fichas_contratacion(candidatos_list)
    except Exception as e:
        logger.exception('[reclutamiento] Error al generar Fichas PDF: %s', e)
        messages.error(request, f'Ocurrió un error al generar las Fichas en PDF: {e}')
        return redirect(request.META.get('HTTP_REFERER') or 'lista_candidatos')

    # Nombre del archivo descriptivo
    if len(candidatos_list) == 1:
        c = candidatos_list[0]
        rut_slug = re.sub(r'[^0-9kK]', '', str(c.rut or 'candidato'))
        nombre_slug = (c.nombres or c.nombre_completo or '').strip().replace(' ', '_')
        nombre_archivo = f"Ficha_Contratacion_{rut_slug}_{nombre_slug}.pdf"
    else:
        sol_id = request.GET.get('solicitud') or ''
        fecha_str = timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')
        if sol_id:
            nombre_archivo = f"Fichas_Contratacion_Solicitud_{sol_id}_{fecha_str}.pdf"
        elif total_encontrados > MAX_FICHAS_PDF:
            nombre_archivo = f"Fichas_Contratacion_Primeros_{len(candidatos_list)}_de_{total_encontrados}_{fecha_str}.pdf"
        else:
            nombre_archivo = f"Fichas_Contratacion_{len(candidatos_list)}_Candidatos_{fecha_str}.pdf"

    disposicion = 'attachment' if request.GET.get('descargar') == '1' else 'inline'
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'{disposicion}; filename="{nombre_archivo}"'
    return response


# ==========================================
# 9. EXPORTACIÓN A EXCEL (.XLSX)
# ==========================================

def candidatos_para_exportar_de_solicitudes(sols_list, base_qs):
    """
    Fichas de las personas que pasaron por las solicitudes indicadas.

    Una solicitud abierta se lee de sus fichas vivas. Una cerrada ya liberó
    a su gente a la Base General (sin solicitud y con el seguimiento
    reiniciado), así que se reconstruye desde su foto: se busca la ficha
    por RUT y se le asignan, solo en memoria, la solicitud y el embudo tal
    como quedaron al cierre. Las personas cuya ficha ya no existe no se
    pueden exportar como ficha.
    """
    from ..models import FotoSolicitud

    candidatos = list(base_qs.filter(solicitud_asociada_id__in=sols_list))
    vistos = {c.id for c in candidatos}

    fotos = list(
        FotoSolicitud.objects.filter(solicitud_id__in=sols_list)
        .select_related('solicitud', 'solicitud__faena')
        .order_by('-solicitud__fecha_cierre', '-id')
    )
    if fotos:
        variantes = {}
        for foto in fotos:
            for variante in rut_variantes(foto.rut):
                variantes.setdefault(variante, foto)
        # Las fichas descartadas también pasaron por la solicitud: en el
        # histórico se incluyen.
        fichas = Candidato.objects.filter(rut__in=list(variantes)).select_related(
            'solicitud_asociada', 'solicitud_asociada__faena', 'solicitud_origen', 'asignado_a'
        ).prefetch_related('experiencias')
        for ficha in fichas:
            if ficha.id in vistos:
                continue
            foto = variantes.get(ficha.rut)
            if foto is None:
                continue
            ficha._solicitud_export = foto.solicitud
            ficha.fue_llamado = foto.fue_llamado
            ficha.confirmo_asistencia = foto.confirmo_asistencia
            ficha.se_presento = foto.se_presento
            candidatos.append(ficha)
            vistos.add(ficha.id)

    return candidatos


@login_required
@group_required('Reclutamiento')
def exportar_candidatos_excel(request):
    ids_param = request.GET.get('ids', '') or request.POST.get('ids', '')
    ids_list = [int(x.strip()) for x in ids_param.split(',') if x.strip().isdigit()]

    solicitudes_param = request.GET.get('solicitudes_ids', '') or request.POST.get('solicitudes_ids', '')
    sols_list = [int(x.strip()) for x in solicitudes_param.split(',') if x.strip().isdigit()]

    # 1. Mismos filtros que la lista y la descarga de fotos. Con una selección
    # explícita (fichas o solicitudes) se exporta exactamente lo que el usuario
    # ve y marca: una solicitud reabierta conserva asociadas fichas en estado
    # DESCARTADO y la lista de la solicitud las muestra, así que excluirlas
    # aquí hacía que el Excel trajera menos filas que las seleccionadas.
    base = Candidato.objects.select_related(
        'solicitud_asociada', 'solicitud_asociada__faena', 'solicitud_origen', 'asignado_a', 'canal_origen'
    ).prefetch_related('experiencias').order_by('-fecha_postulacion')
    if not ids_list and not sols_list:
        base = base.exclude(estado='DESCARTADO')

    qs = filtrar_candidatos(request.GET, request.user, base_qs=base)
    if ids_list:
        qs = qs.filter(id__in=ids_list)

    # 2. Particionar los candidatos para los distintos sheets
    if sols_list:
        # Selección explícita de solicitudes: manda la selección, no los
        # filtros del mantenedor (que acotan a la temporada o al pool).
        todos = candidatos_para_exportar_de_solicitudes(sols_list, base)
    else:
        todos = list(qs)
    llamados = [c for c in todos if c.fue_llamado and not c.confirmo_asistencia]
    confirmados = [c for c in todos if c.confirmo_asistencia and not c.se_presento]
    asistidos = [c for c in todos if c.se_presento]
    pendientes = [c for c in todos if not c.fue_llamado and not c.confirmo_asistencia and not c.se_presento]

    # 3. Crear Workbook de openpyxl
    wb = openpyxl.Workbook()

    
    # Configurar estilos comunes
    navy_dark = '1F4E79'
    border_color = 'D9D9D9'
    
    font_title = Font(name='Segoe UI', size=16, bold=True, color='1F4E79')
    font_subtitle = Font(name='Segoe UI', size=10, italic=True, color='595959')
    font_header = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    font_data = Font(name='Segoe UI', size=10)
    font_bold = Font(name='Segoe UI', size=10, bold=True)
    font_kpi_num = Font(name='Segoe UI', size=20, bold=True, color='1F4E79')
    font_kpi_label = Font(name='Segoe UI', size=9, bold=True, color='595959')
    
    fill_header = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type='solid')
    fill_zebra = PatternFill(start_color='F9FBFD', end_color='F9FBFD', fill_type='solid')
    fill_kpi = PatternFill(start_color='F2F4F7', end_color='F2F4F7', fill_type='solid')
    
    thin_border_side = Side(border_style='thin', color=border_color)
    border_all = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)
    
    # 4. HOJA 1: RESUMEN / DASHBOARD
    ws_res = wb.active
    ws_res.title = "Resumen"
    ws_res.views.sheetView[0].showGridLines = True
    
    # Título principal
    ws_res['A1'] = "Reporte de Seguimiento de Reclutamiento"
    ws_res['A1'].font = font_title
    from django.utils import timezone
    ws_res['A2'] = f"Generado el: {timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M')}"
    ws_res['A2'].font = font_subtitle
    
    # KPIs horizontales (Tarjetas de métricas)
    # KPI 1: Total
    ws_res.merge_cells('B4:C4')
    ws_res.merge_cells('B5:C5')
    ws_res['B4'] = "TOTAL CANDIDATOS"
    ws_res['B5'] = len(todos)
    # KPI 2: Llamados
    ws_res.merge_cells('E4:F4')
    ws_res.merge_cells('E5:F5')
    ws_res['E4'] = "LLAMADOS (PEND. CONF.)"
    ws_res['E5'] = len(llamados)
    # KPI 3: Confirmados
    ws_res.merge_cells('H4:I4')
    ws_res.merge_cells('H5:I5')
    ws_res['H4'] = "CONFIRMADOS (PEND. ASIST.)"
    ws_res['H5'] = len(confirmados)
    # KPI 4: Asistidos
    ws_res.merge_cells('K4:L4')
    ws_res.merge_cells('K5:L5')
    ws_res['K4'] = "ASISTIERON / PRESENTADOS"
    ws_res['K5'] = len(asistidos)
    
    # Estilar KPIs
    kpi_ranges = [('B4', 'B5', 'B4:C5'), ('E4', 'E5', 'E4:F5'), ('H4', 'H5', 'H4:I5'), ('K4', 'K5', 'K4:L5')]
    for top_cell, bottom_cell, merge_range in kpi_ranges:
        ws_res[top_cell].font = font_kpi_label
        ws_res[top_cell].alignment = Alignment(horizontal='center', vertical='center')
        ws_res[bottom_cell].font = font_kpi_num
        ws_res[bottom_cell].alignment = Alignment(horizontal='center', vertical='center')
        
        cols_range = ws_res[merge_range]
        for row in cols_range:
            for cell in row:
                cell.fill = fill_kpi
                cell.border = border_all
                
    # Tabla de resumen por estado
    ws_res['B8'] = "Etapa del Embudo"
    ws_res['C8'] = "Cantidad"
    ws_res['D8'] = "Porcentaje"
    
    for col in ['B8', 'C8', 'D8']:
        ws_res[col].font = font_header
        ws_res[col].fill = fill_header
        ws_res[col].alignment = Alignment(horizontal='center')
        ws_res[col].border = border_all
        
    data_resumen = [
        ("Pendientes (Sin contacto)", len(pendientes)),
        ("Llamados (Solo Llamados)", len(llamados)),
        ("Confirmados (Solo Confirmados)", len(confirmados)),
        ("Asistieron (Se Presentaron)", len(asistidos)),
    ]
    
    total_val = len(todos)
    row_idx = 9
    for label, count in data_resumen:
        pct = (count / total_val) if total_val > 0 else 0
        ws_res.cell(row=row_idx, column=2, value=label).font = font_data
        ws_res.cell(row=row_idx, column=3, value=count).font = font_data
        ws_res.cell(row=row_idx, column=4, value=pct).font = font_data
        
        ws_res.cell(row=row_idx, column=2).border = border_all
        ws_res.cell(row=row_idx, column=3).border = border_all
        ws_res.cell(row=row_idx, column=4).border = border_all
        
        ws_res.cell(row=row_idx, column=3).alignment = Alignment(horizontal='right')
        ws_res.cell(row=row_idx, column=4).alignment = Alignment(horizontal='right')
        ws_res.cell(row=row_idx, column=4).number_format = '0.0%'
        row_idx += 1
        
    # Fila de Total
    ws_res.cell(row=row_idx, column=2, value="Total General").font = font_bold
    ws_res.cell(row=row_idx, column=3, value=total_val).font = font_bold
    ws_res.cell(row=row_idx, column=4, value=1.0 if total_val > 0 else 0).font = font_bold
    
    ws_res.cell(row=row_idx, column=2).border = border_all
    ws_res.cell(row=row_idx, column=3).border = border_all
    ws_res.cell(row=row_idx, column=4).border = border_all
    
    ws_res.cell(row=row_idx, column=3).alignment = Alignment(horizontal='right')
    ws_res.cell(row=row_idx, column=4).alignment = Alignment(horizontal='right')
    ws_res.cell(row=row_idx, column=4).number_format = '0.0%'
    
    # Configurar anchos fijos para la pestaña de resumen
    ws_res.column_dimensions['A'].width = 3
    ws_res.column_dimensions['B'].width = 30
    ws_res.column_dimensions['C'].width = 15
    ws_res.column_dimensions['D'].width = 15
    ws_res.column_dimensions['E'].width = 15
    ws_res.column_dimensions['F'].width = 15
    ws_res.column_dimensions['G'].width = 5
    ws_res.column_dimensions['H'].width = 15
    ws_res.column_dimensions['I'].width = 15
    ws_res.column_dimensions['J'].width = 5
    ws_res.column_dimensions['K'].width = 15
    ws_res.column_dimensions['L'].width = 15
    
    # 5. GENERAR HOJAS DE DETALLE
    hojas_detalle = [
        ("Llamados", llamados, "Candidatos Llamados (Pendiente Confirmación)"),
        ("Confirmados", confirmados, "Candidatos Confirmados (Pendiente Asistencia)"),
        ("Asistidos", asistidos, "Candidatos Asistidos / Presentados"),
        ("Todos los Filtrados", todos, "Lista Completa de Candidatos")
    ]
    
    headers = [
        "RUT", "NOMBRES", "APELLIDO PATERNO", "APELLIDO MATERNO",
        "Cargo", "Centro de Costo", "Gerencia", "Sección",
        "Llamado", "Confirmó Asistencia", "Se Presentó", "Charla", "Silla",
        "Fecha Requerimiento", "Turno", "Preferencia Turno", "Faena / Solicitud Asociada",
        "Estado Ficha",
        "Teléfono", "Email",
        "Fecha Nacimiento", "Edad", "Sexo", "Estado Civil", "Nacionalidad",
        "Escolaridad", "Título Profesional",
        "Región", "Ciudad", "Comuna", "Sector", "Dirección (Calle)", "Número",
        "Talla Ropa", "Nº Calzado", "Previsión Salud", "Isapre", "AFP", "Es Pensionado", "Tipo Pensión",
        "Posee Discapacidad", "Tipo Discapacidad", "Banco", "Tipo Cuenta", "Nº Cuenta",
        "Contacto Emergencia Nombre", "Contacto Emergencia Parentesco", "Contacto Emergencia Teléfono",
        "Reclutador Asignado", "Origen Postulación",
        "Ex Colaborador", "Cantidad de Temporadas", "Estado en Dotación", "Última Temporada",
        "Último Cargo", "Fecha Término Último Contrato",
        "Oficios / Experiencias Declaradas",
        "Fecha Postulación", "Acepta Política Privacidad"
    ]

    # Precargar en una sola consulta lo que se necesita de Dotación por RUT
    # (pensión para GREX y el último contrato para las columnas de ex
    # colaborador), para no consultar una vez por fila.
    colabs_info_map = {}
    historial_dotacion = {}
    try:
        colaboradores = Colaborador.objects.select_related('temporada').only(
            'rut', 'es_pensionado', 'tipo_pension', 'afp',
            'estado', 'cargo', 'fecha_termino_contrato', 'temporada__nombre',
        )
        for col in colaboradores:
            lr = limpiar_rut(col.rut)
            if lr:
                colabs_info_map[lr] = (col.es_pensionado, str(col.tipo_pension or '').strip().upper(), col.afp)
                historial_dotacion[lr] = col
    except Exception:
        colabs_info_map = {}
        historial_dotacion = {}

    # La ficha solo guarda ciudad y comuna: la región sale de los catálogos
    region_por_comuna = dict(
        Comuna.objects.filter(ciudad__region__isnull=False)
        .values_list('nombre_normalizado', 'ciudad__region__nombre')
    )
    region_por_ciudad = dict(
        Ciudad.objects.filter(region__isnull=False)
        .values_list('nombre_normalizado', 'region__nombre')
    )

    # Charla y silla de cada persona para la fecha de su solicitud (o la más reciente)
    from ..models import AsignacionCharla
    asignaciones_por_candidato = {}
    cand_ids = [c.id for c in todos]
    for asignacion in AsignacionCharla.objects.filter(candidato_id__in=cand_ids).order_by('-fecha'):
        asignaciones_por_candidato.setdefault(asignacion.candidato_id, []).append(asignacion)
    
    for sheet_title, lista_cands, desc_titulo in hojas_detalle:
        ws = wb.create_sheet(title=sheet_title)
        ws.views.sheetView[0].showGridLines = True
        
        # Título de la hoja
        ws['A1'] = desc_titulo
        ws['A1'].font = font_title
        ws['A2'] = f"Total registros: {len(lista_cands)}"
        ws['A2'].font = font_subtitle
        
        # Fila vacía 3 y encabezados en fila 4
        ws.append([])
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=4, column=col_idx)
            cell.font = font_header
            cell.fill = fill_header
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border_all
            
        ws.row_dimensions[4].height = 26
        
        # Datos en fila 5+ usando ws.append() de alta velocidad
        for cand in lista_cands:
            nombres = cand.nombres or ''
            ap_paterno = cand.primer_apellido or ''
            ap_materno = cand.segundo_apellido or ''
            if not nombres and not ap_paterno and cand.nombre_completo:
                nombres, ap_paterno, ap_materno = partir_nombre(cand.nombre_completo)

            # Al exportar solicitudes cerradas, la persona ya volvió a la Base
            # General: la solicitud que corresponde es la de su foto.
            sol_export = getattr(cand, '_solicitud_export', None) or cand.solicitud_asociada
            sol_obj = sol_export or getattr(cand, 'solicitud_origen', None)
            solicitud = (f"#{sol_export.id} - {sol_export.cargo} ({sol_export.area})" + (f" - {sol_export.faena.nombre}" if sol_export.faena else "")) if sol_export else "Base General (Sin solicitud)"
            
            # Cargo, Centro de Costo, Gerencia y Sección
            cargo = (sol_obj.cargo if (sol_obj and sol_obj.cargo) else None) or getattr(cand, 'cargo', None) or '-'
            if cargo == '-' and solicitud.startswith('#') and ' - ' in solicitud and ' (' in solicitud:
                try:
                    cargo = solicitud.split(' - ', 1)[1].split(' (')[0].strip() or '-'
                except Exception:
                    pass

            centro_costo = (sol_obj.centro_costo if (sol_obj and sol_obj.centro_costo) else None) or getattr(cand, 'centro_costo', None) or '-'

            # En fichas asociadas a una solicitud (activa o histórica), mandan los datos
            # actuales y vigentes de la solicitud sobre cualquier copia desactualizada en la ficha.
            gerencia = (sol_obj.area if (sol_obj and sol_obj.area) else None) or cand.area or '-'
            if gerencia == '-' and solicitud.startswith('#') and '(' in solicitud and ')' in solicitud:
                try:
                    gerencia = solicitud.split('(')[1].split(')')[0].strip() or '-'
                except Exception:
                    pass

            seccion = (sol_obj.seccion if (sol_obj and sol_obj.seccion) else None) or cand.seccion or '-'
            fecha_requerimiento = sol_obj.fecha_necesidad.strftime('%d/%m/%Y') if (sol_obj and sol_obj.fecha_necesidad) else "-"
            turno = (sol_obj.turno if (sol_obj and sol_obj.turno) else None) or cand.turno or "-"
            responsable = (cand.asignado_a.get_full_name() or cand.asignado_a.username) if cand.asignado_a else "-"
            fecha_reg = cand.fecha_postulacion.strftime('%d/%m/%Y %H:%M') if cand.fecha_postulacion else "-"
            exps = [e.nombre for e in cand.experiencias.all()]
            exps_str = ", ".join(exps) if exps else "Sin oficios declarados"

            asignaciones = asignaciones_por_candidato.get(cand.id, [])
            asignacion = next((a for a in asignaciones if sol_obj and a.fecha == sol_obj.fecha_necesidad), None)
            asignacion = asignacion or (asignaciones[0] if asignaciones else None)

            colab = historial_dotacion.get(limpiar_rut(cand.rut))
            region = (
                region_por_comuna.get(normalizar_texto_match(cand.comuna))
                or region_por_ciudad.get(normalizar_texto_match(cand.ciudad))
                or "-"
            )

            row_data = [
                cand.rut,
                nombres,
                ap_paterno,
                ap_materno,
                cargo,
                centro_costo,
                gerencia,
                seccion,
                "SÍ" if cand.fue_llamado else "NO",
                "SÍ" if cand.confirmo_asistencia else "NO",
                "SÍ" if cand.se_presento else "NO",
                asignacion.numero_charla if asignacion else "-",
                asignacion.numero_silla if asignacion else "-",
                fecha_requerimiento,
                turno,
                cand.get_preferencia_turno_display() or cand.preferencia_turno or "-",
                solicitud,
                cand.estado_ficha_label,
                cand.telefono or "-",
                cand.email or "-",
                cand.fecha_nacimiento.strftime('%d/%m/%Y') if cand.fecha_nacimiento else "-",
                cand.edad if cand.edad is not None else "-",
                cand.get_sexo_display() or cand.sexo or "-",
                cand.get_estado_civil_display() or cand.estado_civil or "-",
                cand.nacionalidad or "-",
                cand.get_escolaridad_display() or cand.escolaridad or "-",
                cand.titulo_profesional or "-",
                region,
                cand.ciudad or "-",
                cand.comuna or "-",
                cand.sector or "-",
                cand.direccion or "-",
                cand.numero or "-",
                cand.talla_ropa or "-",
                cand.numero_calzado or "-",
                cand.get_prevision_salud_display() or cand.prevision_salud or "-",
                cand.get_isapre_display() or cand.isapre or "-",
                cand.get_afp_display() or cand.afp or "-",
                "SÍ" if cand.es_pensionado else "NO",
                cand.get_tipo_pension_display() or cand.tipo_pension or "-",
                "SÍ" if cand.tiene_discapacidad else "NO",
                cand.get_tipo_discapacidad_display() or cand.tipo_discapacidad or "-",
                cand.get_banco_display() or cand.banco or "-",
                cand.get_tipo_cuenta_display() or cand.tipo_cuenta or "-",
                cand.numero_cuenta or "-",
                cand.contacto_emergencia_nombre or "-",
                cand.contacto_emergencia_parentesco or "-",
                cand.contacto_emergencia_telefono or "-",
                responsable,
                cand.origen_visible or cand.get_origen_postulacion_display() or "-",
                "SÍ" if cand.es_ex_colaborador else "NO",
                cand.cantidad_temporadas or 0,
                colab.get_estado_display() if colab else "-",
                colab.temporada.nombre if (colab and colab.temporada) else "-",
                (colab.cargo if colab else None) or "-",
                colab.fecha_termino_contrato.strftime('%d/%m/%Y') if (colab and colab.fecha_termino_contrato) else "-",
                exps_str,
                fecha_reg,
                "SÍ" if cand.acepta_politica_privacidad else "NO"
            ]
            ws.append(row_data)
            
        # Auto-ajustar anchos de columna muestreando primeras filas (ultra rápido)
        for col_idx, header in enumerate(headers, 1):
            col_letter = get_column_letter(col_idx)
            max_len = len(str(header or ''))
            for r in range(4, min(ws.max_row + 1, 54)):
                val = ws.cell(row=r, column=col_idx).value
                if val is not None:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[col_letter].width = max(max_len + 4, 12)
            
    # 6. HOJA CARGA MASIVA GREX
    from ..export_grex import agregar_hoja_carga_masiva_grex
    agregar_hoja_carga_masiva_grex(wb, todos, asignaciones_por_candidato=asignaciones_por_candidato, colabs_info_map=colabs_info_map)

    # 7. Preparar respuesta HTTP
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    filename = f"candidatos_seguimiento_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    wb.save(response)
    return response


@login_required
@group_required('Reclutamiento')
def exportar_todas_solicitudes_excel(request):
    """
    Exporta solicitudes (todas, activas o cerradas) a Excel con hoja ejecutiva y detalle.
    """
    from datetime import datetime

    alcance = request.GET.get('alcance', 'todas').strip().lower()

    fecha_desde = request.GET.get('fecha_desde', '').strip()
    fecha_hasta = request.GET.get('fecha_hasta', '').strip()
    q = request.GET.get('q', '').strip()

    qs = SolicitudDotacion.objects.prefetch_related('candidato_set', 'fotos').select_related('cerrado_por', 'faena')

    # Filtrar por IDs de solicitudes seleccionadas
    solicitudes_param = request.GET.get('solicitudes_ids', '') or request.GET.get('ids', '') or request.POST.get('ids', '')
    if solicitudes_param:
        sols_list = [int(x.strip()) for x in solicitudes_param.split(',') if x.strip().isdigit()]
        if sols_list:
            qs = qs.filter(id__in=sols_list)
    else:
        temp_activa = obtener_temporada_activa(request)
        if temp_activa:
            qs = qs.filter(temporada=temp_activa)

    if fecha_desde:
        try:
            f_desde = datetime.strptime(fecha_desde, '%Y-%m-%d').date()
            qs = qs.filter(fecha_necesidad__gte=f_desde)
        except ValueError:
            pass

    if fecha_hasta:
        try:
            f_hasta = datetime.strptime(fecha_hasta, '%Y-%m-%d').date()
            qs = qs.filter(fecha_necesidad__lte=f_hasta)
        except ValueError:
            pass

    if q:
        qs = qs.filter(
            Q(cargo__icontains=q) |
            Q(area__icontains=q) |
            Q(seccion__icontains=q) |
            Q(solicitante__icontains=q)
        )

    q_turno = request.GET.get('q_turno', '').strip()
    if q_turno:
        qs = qs.filter(turno__icontains=q_turno)

    if solicitudes_param and sols_list:
        titulo_alcance = f"Solicitudes Seleccionadas ({len(sols_list)})"
        qs = qs.order_by('area', 'seccion', 'cargo', '-fecha_creacion')
    elif alcance == 'activas':
        qs = qs.filter(estado__in=['ABIERTA', 'PENDIENTE']).order_by('area', 'seccion', 'cargo', '-fecha_creacion')
        titulo_alcance = "Solicitudes Activas"
    elif alcance == 'cerradas':
        qs = qs.filter(estado__in=['CERRADA', 'RECHAZADA']).order_by('-fecha_cierre', '-fecha_creacion')
        titulo_alcance = "Historial de Solicitudes Cerradas"
    else:
        qs = qs.all().order_by('area', 'seccion', 'cargo', '-fecha_creacion')
        titulo_alcance = "Todas las Solicitudes (Activas y Cerradas)"


    solicitudes = list(qs)
    total_sols = len(solicitudes)
    activas_count = sum(1 for s in solicitudes if s.estado in ['ABIERTA', 'PENDIENTE'])
    cerradas_count = sum(1 for s in solicitudes if s.estado in ['CERRADA', 'RECHAZADA'])
    total_vacantes = sum(s.requeridos for s in solicitudes)
    total_contratados = sum(s.contratados_count for s in solicitudes)
    cumplimiento_prom = round((total_contratados / total_vacantes * 100)) if total_vacantes > 0 else 0

    wb = openpyxl.Workbook()

    navy_dark = '1F4E79'
    font_title = Font(name='Segoe UI', size=16, bold=True, color='1F4E79')
    font_subtitle = Font(name='Segoe UI', size=10, italic=True, color='595959')
    font_header = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    font_data = Font(name='Segoe UI', size=10)
    font_bold = Font(name='Segoe UI', size=10, bold=True)
    font_kpi_num = Font(name='Segoe UI', size=20, bold=True, color='1F4E79')
    font_kpi_label = Font(name='Segoe UI', size=9, bold=True, color='595959')

    fill_header = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type='solid')
    fill_zebra = PatternFill(start_color='F9FBFD', end_color='F9FBFD', fill_type='solid')
    fill_kpi = PatternFill(start_color='F2F4F7', end_color='F2F4F7', fill_type='solid')

    thin_border_side = Side(border_style='thin', color='D9D9D9')
    border_all = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    # 1. HOJA RESUMEN
    ws_res = wb.active
    ws_res.title = "Resumen Ejecutivo"
    ws_res.views.sheetView[0].showGridLines = True

    ws_res['A1'] = "Reporte Ejecutivo de Solicitudes de Dotación"
    ws_res['A1'].font = font_title
    filtro_txt = f" | Requerimiento: {fecha_desde} al {fecha_hasta}" if (fecha_desde or fecha_hasta) else ""
    ws_res['A2'] = f"Ámbito: {titulo_alcance}{filtro_txt} | Generado el: {timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M')}"
    ws_res['A2'].font = font_subtitle

    kpis = [
        ('B4', 'B5', 'B4:C4', 'B5:C5', 'TOTAL SOLICITUDES', total_sols),
        ('E4', 'E5', 'E4:F4', 'E5:F5', 'SOLICITUDES ACTIVAS', activas_count),
        ('H4', 'H5', 'H4:I4', 'H5:I5', 'SOLICITUDES CERRADAS', cerradas_count),
        ('K4', 'K5', 'K4:L4', 'K5:L5', 'TOTAL VACANTES PEDIDAS', total_vacantes),
        ('N4', 'N5', 'N4:O4', 'N5:O5', 'TOTAL CONTRATADOS', total_contratados),
        ('Q4', 'Q5', 'Q4:R4', 'Q5:R5', 'CUMPLIMIENTO GLOBAL', f"{cumplimiento_prom}%"),
    ]
    for top_cell, bottom_cell, top_range, bottom_range, label, val in kpis:
        ws_res.merge_cells(top_range)
        ws_res.merge_cells(bottom_range)
        ws_res[top_cell] = label
        ws_res[bottom_cell] = val
        ws_res[top_cell].font = font_kpi_label
        ws_res[top_cell].alignment = Alignment(horizontal='center', vertical='center')
        ws_res[bottom_cell].font = font_kpi_num
        ws_res[bottom_cell].alignment = Alignment(horizontal='center', vertical='center')
        for m_range in [top_range, bottom_range]:
            for row in ws_res[m_range]:
                for cell in row:
                    cell.fill = fill_kpi
                    cell.border = border_all


    ws_res['B8'] = "Estado / Condición"
    ws_res['C8'] = "Cantidad Solicitudes"
    ws_res['D8'] = "Vacantes Pedidas"
    ws_res['E8'] = "Contratados"
    ws_res['F8'] = "% Cumplimiento"
    for col in ['B8', 'C8', 'D8', 'E8', 'F8']:
        ws_res[col].font = font_header
        ws_res[col].fill = fill_header
        ws_res[col].alignment = Alignment(horizontal='center')
        ws_res[col].border = border_all

    estados_resumen = [
        ('Activas / Buscando Candidatos', [s for s in solicitudes if s.estado == 'ABIERTA']),
        ('Pendientes de Aprobación', [s for s in solicitudes if s.estado == 'PENDIENTE']),
        ('Cerradas / Histórico', [s for s in solicitudes if s.estado == 'CERRADA']),
        ('Rechazadas', [s for s in solicitudes if s.estado == 'RECHAZADA']),
    ]
    r_idx = 9
    for nombre_est, lista_s in estados_resumen:
        cnt = len(lista_s)
        vacs = sum(s.requeridos for s in lista_s)
        conts = sum(s.contratados_count for s in lista_s)
        cumpl = (conts / vacs) if vacs > 0 else 0
        ws_res.cell(row=r_idx, column=2, value=nombre_est).font = font_data
        ws_res.cell(row=r_idx, column=3, value=cnt).font = font_data
        ws_res.cell(row=r_idx, column=4, value=vacs).font = font_data
        ws_res.cell(row=r_idx, column=5, value=conts).font = font_data
        ws_res.cell(row=r_idx, column=6, value=cumpl).font = font_data
        for c in range(2, 7):
            ws_res.cell(row=r_idx, column=c).border = border_all
        ws_res.cell(row=r_idx, column=3).alignment = Alignment(horizontal='right')
        ws_res.cell(row=r_idx, column=4).alignment = Alignment(horizontal='right')
        ws_res.cell(row=r_idx, column=5).alignment = Alignment(horizontal='right')
        ws_res.cell(row=r_idx, column=6).alignment = Alignment(horizontal='right')
        ws_res.cell(row=r_idx, column=6).number_format = '0.0%'
        r_idx += 1

    ws_res.cell(row=r_idx, column=2, value="Total General").font = font_bold
    ws_res.cell(row=r_idx, column=3, value=total_sols).font = font_bold
    ws_res.cell(row=r_idx, column=4, value=total_vacantes).font = font_bold
    ws_res.cell(row=r_idx, column=5, value=total_contratados).font = font_bold
    ws_res.cell(row=r_idx, column=6, value=(total_contratados / total_vacantes) if total_vacantes > 0 else 0).font = font_bold
    for c in range(2, 7):
        ws_res.cell(row=r_idx, column=c).border = border_all
    ws_res.cell(row=r_idx, column=3).alignment = Alignment(horizontal='right')
    ws_res.cell(row=r_idx, column=4).alignment = Alignment(horizontal='right')
    ws_res.cell(row=r_idx, column=5).alignment = Alignment(horizontal='right')
    ws_res.cell(row=r_idx, column=6).alignment = Alignment(horizontal='right')
    ws_res.cell(row=r_idx, column=6).number_format = '0.0%'

    for col_l in ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R']:
        ws_res.column_dimensions[col_l].width = 18
    ws_res.column_dimensions['B'].width = 32

    # 2. HOJA DETALLE SOLICITUDES
    ws_det = wb.create_sheet(title="Detalle Solicitudes")
    ws_det.views.sheetView[0].showGridLines = True

    ws_det['A1'] = f"Listado Detallado de Solicitudes ({titulo_alcance})"
    ws_det['A1'].font = font_title
    ws_det['A2'] = f"Total registros: {total_sols}"
    ws_det['A2'].font = font_subtitle

    headers_sol = [
        "ID Solicitud", "Faena / Planta", "Cargo", "Centro de Costo", "Área / Gerencia", "Sección", "Turno", "Solicitante", "Estado",
        "Requerido Real", "Cupo Citación", "Contratados", "% Cumplimiento", "Citados (Llamados)", "Confirmaron",
        "Asistieron", "Fecha Creación", "Fecha Requerimiento", "Fecha Cierre", "Cerrado Por", "Motivo Cierre",
        "Observaciones Cierre", "Días de Proceso"
    ]

    headers_sol_centrados = {
        "ID Solicitud", "Centro de Costo", "Estado", "Requerido Real", "Cupo Citación", "Contratados", "% Cumplimiento",
        "Citados (Llamados)", "Confirmaron", "Asistieron", "Fecha Creación",
        "Fecha Requerimiento", "Fecha Cierre", "Días de Proceso"
    }

    for col_idx, h in enumerate(headers_sol, 1):
        cell = ws_det.cell(row=4, column=col_idx, value=h)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border_all
    ws_det.row_dimensions[4].height = 26

    for r_i, s in enumerate(solicitudes, 5):
        cerrado_por_nombre = (s.cerrado_por.get_full_name() or s.cerrado_por.username) if s.cerrado_por else "-"
        f_crea = s.fecha_creacion.strftime('%d/%m/%Y %H:%M') if s.fecha_creacion else "-"
        f_neces = s.fecha_necesidad.strftime('%d/%m/%Y') if s.fecha_necesidad else "-"
        f_cierre = s.fecha_cierre.strftime('%d/%m/%Y %H:%M') if s.fecha_cierre else "-"
        motivo_c = s.get_motivo_cierre_display() if hasattr(s, 'get_motivo_cierre_display') and s.fecha_cierre else "-"

        row_vals = [
            f"#{s.id}",
            s.faena.nombre if s.faena else "-",
            s.cargo or "-",
            s.centro_costo or "-",
            s.area or "-",
            s.seccion or "-",
            s.turno or "-",
            s.solicitante or "-",
            s.get_estado_display() or s.estado,
            s.requeridos,
            s.cantidad,
            s.contratados_count,
            f"{s.porcentaje_cumplimiento}%",
            s.llamados_count,
            s.checkeados_count,
            s.asistentes_count,
            f_crea,
            f_neces,
            f_cierre,
            cerrado_por_nombre,
            motivo_c,
            s.observaciones_cierre or "-",
            s.dias_proceso
        ]

        for col_idx, val in enumerate(row_vals, 1):
            cell = ws_det.cell(row=r_i, column=col_idx, value=val)
            cell.font = font_data
            cell.border = border_all
            header_col = headers_sol[col_idx - 1]
            if header_col in headers_sol_centrados:
                cell.alignment = Alignment(horizontal='center')
            else:
                cell.alignment = Alignment(horizontal='left')
            if r_i % 2 == 0:
                cell.fill = fill_zebra
        ws_det.row_dimensions[r_i].height = 20

    for col in ws_det.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col[3:]:
            if cell.value:
                max_len = max(max_len, len(str(cell.value)))
        ws_det.column_dimensions[col_letter].width = max(max_len + 4, 12)

    import io
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    nombre_archivo = f"Reporte_Solicitudes_{alcance}_{timezone.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response



