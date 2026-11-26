import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import openpyxl
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import OperationalError, ProgrammingError, transaction
from django.db.models import Case, Count, IntegerField, Max, Min, Q, When
from django.db.models.functions import TruncWeek
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import group_required
from core.permissions import tiene_permiso

from ..access_accounts import (
    sync_access_user_for_colaborador,
    sync_access_users_for_colaboradores,
)
from ..forms import (
    CargaFichasForm,
    CargaRotacionForm,
    ColaboradorForm,
    PerfilCargoForm,
    GerenciaAreaForm,
    SeccionForm,
    TurnoForm,
    CentroCostoForm,
    CargoEstandarForm,
    TipoContratoForm,
    RegionForm,
    CiudadForm,
    ComunaForm,
    SectorForm,
    TallaRopaForm,
    FaenaForm,
    construir_perfil_formsets,
)
from ..models import (
    Colaborador,
    PerfilCargo,
    PersonaBloqueada,
    AdjuntoPersonaBloqueada,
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
    ModificacionLaboral,
    asegurar_configuraciones_base,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
)
from apps.operaciones.faenas.models import Faena
from ..rut import formatear_rut, rut_variantes
from ..services import (
    aplicar_modificacion_masiva_colaboradores,
    obtener_contexto_evaluacion_colaborador,
    obtener_kpi_rotacion,
    procesar_fichas,
    procesar_rotacion_mensual,
    enriquecer_colaborador_desde_candidato,
    contar_finiquitos_mes,
)

logger = logging.getLogger(__name__)

from .common import (
    DOTACION_HEADERS,
    IMAGE_EXTENSIONS_ALLOWED,
    _redirect_mantenedor_or_next,
    _preparar_hoja_dotacion,
    _fila_colaborador_dotacion,
    _buscar_colaborador_por_rut_flexible,
    _rut_desde_nombre_archivo,
    _nombre_archivo_foto_colaborador,
    _procesar_archivo_foto_colaborador,
)
from .bloqueados_views import (
    _buscar_persona_bloqueada_por_rut_flexible,
)


@login_required
@group_required('RRHH_Dotacion')
def descargar_plantilla_dotacion(request):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dotacion"

    instrucciones = [
        'Completa los datos desde la fila 11. No cambies los nombres de columnas de la fila 10.',
        'Campos obligatorios para procesar: Rut, Nombres y Primer Apellido.',
        'Formato sugerido para fechas: DD-MM-AAAA, por ejemplo 15-04-2026.',
        'Las columnas con opciones tienen listas desplegables validadas con los catalogos configurados en el sistema.',
        'Estado Ficha acepta: Vigente o Finiquitado. Si viene vacio se mantiene el estado existente o se considera finiquitado.',
        'Estado Recomendable: usa RECOMENDABLE o NO RECOMENDABLE.',
        'NO RECOMENDABLE manda sobre Estado Ficha: la persona queda finiquitada y bloqueada aunque la fila diga Vigente.',
    ]
    _preparar_hoja_dotacion(ws, 'Plantilla de carga de dotacion', instrucciones, wb=wb)

    ejemplo = [
        # 1. Identificación y Personales (1-13)
        '12.345.678-9',
        'JUAN CARLOS',
        'PEREZ',
        'SOTO',
        'FIC-001',
        '15-08-1990',
        'MASCULINO',
        'SOLTERO',
        'CHILENA',
        'MEDIA COMPLETA',
        'TECNICO EN ALIMENTOS',
        'L',
        '42',
        # 2. Contacto y Residencia (14-24)
        '+56912345678',
        'juan.perez@email.com',
        'juan.perez@empresa.cl',
        'AV. EJEMPLO 123',
        'REGION METROPOLITANA DE SANTIAGO',
        'SANTIAGO',
        'SANTIAGO',
        'CENTRO',
        'MARIA SOTO',
        'MADRE',
        '+56987654321',
        # 3. Laborales y Organización (25-39)
        'OPERARIO',
        'CC-100',
        'OPERACIONES',
        'PLANTA',
        'TURNO A',
        'INDEFINIDO',
        '01-04-2026',
        '',
        '',
        '9.876.543-2',
        'CARLOS JARA',
        'C-104',
        'T-889',
        'NO',
        'SI',
        # 4. Previsión, Salud e Imponibles (40-48)
        'HABITAT',
        'FONASA',
        '',
        'NO',
        'NO',
        'NO',
        'NO',
        'SI',
        'NO',
        # 5. Bancarios y Pago (49-52)
        'BANCO_ESTADO',
        'RUT',
        '12345678',
        'TRANSFERENCIA',
        # 6. Sindicato, Fueros y Estado (53-60)
        'NO',
        'NO',
        '',
        '',
        '',
        'Vigente',
        'RECOMENDABLE',
        '',
    ]
    for col_idx, value in enumerate(ejemplo, 1):
        ws.cell(row=11, column=col_idx, value=value)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=plantilla_dotacion.xlsx'
    wb.save(response)
    return response


@login_required
@group_required('RRHH_Dotacion')
def exportar_dotacion_xlsx(request):
    if not tiene_permiso(request.user, 'dotacion.exportar'):
        messages.error(request, "No tienes permiso para exportar la dotación a Excel.")
        return redirect('dotacion_index')

    from openpyxl.utils import get_column_letter

    colaboradores = Colaborador.objects.con_bloqueo().order_by('estado', 'nombre_completo', 'rut')
    temporada_filtro = request.GET.get('temporada', '').strip()
    if not temporada_filtro:
        session_temp = request.session.get('temporada_activa_id')
        if session_temp and session_temp != 'todas':
            temporada_filtro = str(session_temp)
        elif not session_temp:
            from apps.administracion_finanzas.personas.models import Temporada
            t_def = Temporada.objects.filter(es_vigente_defecto=True).first()
            if t_def:
                temporada_filtro = str(t_def.id)

    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        colaboradores = colaboradores.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )
    total = colaboradores.count()
    filas_validacion = max(total + 25, 500)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dotacion"
    _preparar_hoja_dotacion(
        ws,
        'Dotacion exportada desde Nimbus ERP',
        [
            'Exportacion de la dotacion registrada en el sistema.',
            'El archivo mantiene el mismo formato de carga: encabezados en fila 10 y datos desde fila 11.',
        ],
        filas_validacion=filas_validacion,
        wb=wb,
    )

    for row_idx, colaborador in enumerate(colaboradores.iterator(), start=11):
        for col_idx, value in enumerate(_fila_colaborador_dotacion(colaborador), start=1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    total_rows = max(total, 1) + 10
    ws.auto_filter.ref = f"A10:{get_column_letter(len(DOTACION_HEADERS))}{total_rows}"

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename=dotacion_{timestamp}.xlsx'
    wb.save(response)
    return response


@login_required
@group_required('RRHH_Dotacion')
def descargar_fichas_contratacion_pdf(request):
    """
    Genera y descarga en formato PDF la Ficha para Contratación con diseño oficial
    para uno o más colaboradores seleccionados en Dotación.
    """
    import re
    from django.utils import timezone
    from apps.administracion_finanzas.personas.pdf_ficha import generar_pdf_fichas_contratacion

    base = Colaborador.objects.all().order_by('primer_apellido', 'nombres')

    ruts_param = request.GET.get('ruts', '') or request.POST.get('ruts', '')
    if ruts_param:
        ruts_list = [r.strip() for r in ruts_param.split(',') if r.strip()]
        qs = base.filter(rut__in=ruts_list)
    else:
        q = request.GET.get('q', '').strip()
        estado = request.GET.get('estado', '').strip()
        qs = base
        if q:
            qs = qs.filter(Q(nombre_completo__icontains=q) | Q(rut__icontains=q))
        if estado and estado != 'TODOS':
            if estado == 'BLOQUEADO':
                qs = qs.filter(bloqueado=True)
            else:
                qs = qs.filter(estado=estado, bloqueado=False)

    colaboradores_list = list(qs)
    if not colaboradores_list:
        messages.warning(request, 'No se encontraron colaboradores para exportar su Ficha a PDF.')
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('dotacion_index')

    try:
        buffer = generar_pdf_fichas_contratacion(colaboradores_list)
    except Exception as e:
        logger.exception('[dotacion] Error al generar Fichas PDF: %s', e)
        messages.error(request, f'Ocurrió un error al generar las Fichas en PDF: {e}')
        return redirect(request.META.get('HTTP_REFERER') or 'dotacion_index')

    if len(colaboradores_list) == 1:
        c = colaboradores_list[0]
        rut_slug = re.sub(r'[^0-9kK]', '', str(c.rut or 'colaborador'))
        nombre_slug = (c.nombres or c.nombre_completo or '').strip().replace(' ', '_')
        nombre_archivo = f"Ficha_Contratacion_{rut_slug}_{nombre_slug}.pdf"
    else:
        fecha_str = timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')
        nombre_archivo = f"Fichas_Contratacion_{len(colaboradores_list)}_Colaboradores_{fecha_str}.pdf"

    disposicion = 'attachment' if request.GET.get('descargar') == '1' else 'inline'
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'{disposicion}; filename="{nombre_archivo}"'
    return response


@login_required
@group_required('RRHH_Dotacion')
def descargar_ficha_individual_pdf(request, rut):
    """Atajo para descargar la ficha PDF de un colaborador individual por su RUT."""
    colaborador = get_object_or_404(Colaborador, rut=rut)
    import re
    from apps.administracion_finanzas.personas.pdf_ficha import generar_pdf_fichas_contratacion
    try:
        buffer = generar_pdf_fichas_contratacion([colaborador])
    except Exception as e:
        logger.exception('[dotacion] Error al generar Ficha PDF de colaborador %s: %s', rut, e)
        messages.error(request, f'Ocurrió un error al generar la Ficha en PDF: {e}')
        return redirect(request.META.get('HTTP_REFERER') or 'dotacion_index')

    rut_slug = re.sub(r'[^0-9kK]', '', str(colaborador.rut or 'colaborador'))
    nombre_slug = (colaborador.nombres or colaborador.nombre_completo or '').strip().replace(' ', '_')
    nombre_archivo = f"Ficha_Contratacion_{rut_slug}_{nombre_slug}.pdf"
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{nombre_archivo}"'
    return response


@login_required
@group_required('RRHH_Dotacion')
@require_POST
def descargar_fotos_colaboradores_zip(request):
    """
    Descarga en un ZIP las fotografias de los colaboradores seleccionados.

    Cada archivo se nombra con el RUT chileno formateado (ej: 12.345.678-5.jpg),
    formato que tambien acepta la carga masiva de fotos, para poder reutilizar el ZIP.
    Responde JSON con error cuando ninguno de los seleccionados tiene foto.
    """
    from io import BytesIO
    from zipfile import ZIP_DEFLATED

    ruts = [r.strip() for r in (request.POST.get('ruts') or '').split(',') if r.strip()]
    if not ruts:
        return JsonResponse({'ok': False, 'error': 'Selecciona al menos un colaborador.'}, status=400)

    colaboradores = list(Colaborador.objects.filter(rut__in=ruts).order_by('primer_apellido', 'nombres'))
    buffer = BytesIO()
    incluidas = 0
    sin_foto = 0
    nombres_usados = set()

    with ZipFile(buffer, 'w', ZIP_DEFLATED) as archivo_zip:
        for colaborador in colaboradores:
            if not colaborador.foto or not colaborador.foto.name:
                sin_foto += 1
                continue
            try:
                with colaborador.foto.open('rb') as foto:
                    contenido = foto.read()
            except (FileNotFoundError, OSError):
                logger.warning('[dotacion] Foto no encontrada en almacenamiento para %s', colaborador.rut)
                sin_foto += 1
                continue
            nombre_base = _nombre_archivo_foto_colaborador(colaborador, colaborador.foto.name)
            extension = Path(nombre_base).suffix
            rut_formateado = formatear_rut(colaborador.rut)
            nombre = f'{rut_formateado}{extension}' if rut_formateado else nombre_base
            if nombre in nombres_usados:
                continue
            nombres_usados.add(nombre)
            archivo_zip.writestr(nombre, contenido)
            incluidas += 1

    if incluidas == 0:
        return JsonResponse(
            {'ok': False, 'error': 'Ninguno de los colaboradores seleccionados tiene fotografía registrada.'},
            status=404,
        )

    fecha_str = timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')
    response = HttpResponse(buffer.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="Fotos_Colaboradores_{incluidas}_{fecha_str}.zip"'
    response['X-Fotos-Incluidas'] = str(incluidas)
    response['X-Fotos-Sin-Foto'] = str(sin_foto)
    response['Access-Control-Expose-Headers'] = 'X-Fotos-Incluidas, X-Fotos-Sin-Foto'
    return response



@login_required
@group_required('RRHH_Dotacion')
def reporte_carga_fichas(request):
    reporte = request.session.get('reporte_carga_dotacion')
    if not reporte:
        return redirect('dotacion_index')
    return render(request, 'dotacion/reporte_carga.html', {'reporte': reporte})


