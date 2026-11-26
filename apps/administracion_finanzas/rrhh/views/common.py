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

DOTACION_HEADERS = [
    # 1. Identificación y Personales (Columnas A - M)
    'Rut',
    'Nombres',
    'Primer Apellido',
    'Segundo Apellido',
    'Codigo Ficha',
    'Fecha Nacimiento',
    'Sexo',
    'Estado Civil',
    'Nacionalidad',
    'Escolaridad',
    'Titulo Profesional',
    'Talla Ropa',
    'Numero Calzado',
    # 2. Contacto y Residencia (Columnas N - X)
    'Telefono',
    'Email',
    'Correo Institucional',
    'Direccion',
    'Region',
    'Ciudad',
    'Comuna',
    'Sector',
    'Contacto Emergencia Nombre',
    'Contacto Emergencia Parentesco',
    'Contacto Emergencia Telefono',
    # 3. Laborales y Organización (Columnas Y - AM)
    'Cargo',
    'Centro Costo',
    'Area',
    'Seccion',
    'Turno',
    'Tipo Contrato',
    'Fecha Ingreso',
    'Fecha Termino Contrato',
    'Fecha Renovacion Contrato',
    'Rut Supervisor',
    'Nombre Supervisor',
    'Numero Casillero',
    'Numero Tarjeta',
    'Rol Privado',
    'Acceso Intranet',
    # 4. Previsión, Salud e Imponibles (Columnas AN - AV)
    'AFP',
    'Sistema Salud',
    'Isapre',
    'Es Pensionado',
    'Tipo Pension',
    'Tiene Discapacidad',
    'Tipo Discapacidad',
    'Seguro Cesantia',
    'Trabajo Pesado',
    # 5. Bancarios y Pago (Columnas AW - AZ)
    'Banco',
    'Tipo Cuenta',
    'Numero Cuenta',
    'Forma Pago',
    # 6. Sindicato, Fueros y Estado (Columnas BA - BH)
    'Sindicato',
    'Tiene Fuero',
    'Motivo Fuero',
    'Inicio Fuero',
    'Termino Fuero',
    'Estado Ficha',
    'Estado Recomendable',
    'Motivo Bloqueo',
    'Faena',
]



def _redirect_mantenedor_or_next(request):
    next_url = (request.POST.get('next') or '').strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('dotacion_index')


def _preparar_hoja_dotacion(ws, titulo, instrucciones=None, filas_validacion=500, wb=None):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from ..models import (
        CargoEstandar, GerenciaArea, Seccion, Turno, CentroCosto,
        TipoContrato, Region, Ciudad, Comuna, Sector, TallaRopa
    )

    instrucciones = instrucciones or []

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(DOTACION_HEADERS))
    ws['A1'] = titulo
    ws['A1'].font = Font(size=16, bold=True, color='FFFFFF')
    ws['A1'].fill = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')
    ws['A1'].alignment = Alignment(horizontal='center')

    for row_idx, texto in enumerate(instrucciones, start=3):
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=len(DOTACION_HEADERS))
        cell = ws.cell(row=row_idx, column=1, value=texto)
        cell.font = Font(size=10, color='334155')
        cell.alignment = Alignment(horizontal='left')

    header_fill = PatternFill(start_color='2563EB', end_color='2563EB', fill_type='solid')
    required_fill = PatternFill(start_color='16A34A', end_color='16A34A', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)
    required_headers = {'Rut', 'Nombres', 'Primer Apellido'}

    for col_idx, header in enumerate(DOTACION_HEADERS, 1):
        cell = ws.cell(row=10, column=col_idx, value=header)
        cell.fill = required_fill if header in required_headers else header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = max(len(header) + 4, 15)

    ws.freeze_panes = 'A11'
    ws.auto_filter.ref = f"A10:{get_column_letter(len(DOTACION_HEADERS))}10"

    # Fechas con formato
    indices_fechas = [6, 31, 32, 33, 56, 57]  # Fecha Nacimiento, Ingreso, Término, Renovación, Inicio Fuero, Término Fuero
    for c_idx in indices_fechas:
        c_letter = get_column_letter(c_idx)
        for row in range(11, filas_validacion + 11):
            ws[f'{c_letter}{row}'].number_format = 'DD-MM-YYYY'

    # Crear hoja de listas de validación si tenemos wb
    if wb:
        ws_listas = wb.create_sheet(title="Listas_Validacion")
        
        # Mapeo de listas a poblar en Listas_Validacion
        catalogos = {
            'A': ('REGIONES', list(Region.objects.filter(activo=True).values_list('nombre', flat=True)) or ['REGION METROPOLITANA DE SANTIAGO', 'REGION DE LOS LAGOS']),
            'B': ('CIUDADES', list(Ciudad.objects.filter(activo=True).values_list('nombre', flat=True)) or ['SANTIAGO', 'PUERTO MONTT', 'OSORNO', 'CASTRO']),
            'C': ('COMUNAS', list(Comuna.objects.filter(activo=True).values_list('nombre', flat=True)) or ['SANTIAGO', 'PUERTO MONTT', 'OSORNO', 'CASTRO', 'CALBUCO']),
            'D': ('SECTORES', list(Sector.objects.filter(activo=True).values_list('nombre', flat=True)) or ['CENTRO', 'NORTE', 'SUR']),
            'E': ('CARGOS', list(CargoEstandar.objects.filter(activo=True).values_list('nombre', flat=True)) or ['OPERARIO', 'JEFE DE TURNO', 'ADMINISTRATIVO']),
            'F': ('AREAS', list(GerenciaArea.objects.filter(activo=True).values_list('nombre', flat=True)) or ['GERENCIA GENERAL', 'OPERACIONES', 'ADMINISTRACION Y FINANZAS']),
            'G': ('SECCIONES', list(Seccion.objects.filter(activo=True).values_list('nombre', flat=True)) or ['PLANTA', 'PACKING', 'BODEGA', 'CALIDAD']),
            'H': ('TURNOS', list(Turno.objects.filter(activo=True).values_list('nombre_turno', flat=True)) or ['TURNO A', 'TURNO B', 'ROTATIVO']),
            'I': ('CENTROS_COSTO', list(CentroCosto.objects.filter(activo=True).values_list('codigo', flat=True)) or ['CC-100', 'CC-200', 'CC-300']),
            'J': ('TIPOS_CONTRATO', list(TipoContrato.objects.filter(activo=True).values_list('nombre', flat=True)) or ['INDEFINIDO', 'PLAZO FIJO', 'POR OBRA O FAENA']),
            'K': ('TALLAS', list(TallaRopa.objects.filter(activo=True).values_list('nombre', flat=True)) or ['XS', 'S', 'M', 'L', 'XL', 'XXL', '3XL']),
            'L': ('SEXO', ['MASCULINO', 'FEMENINO', 'OTRO']),
            'M': ('ESTADO_CIVIL', ['SOLTERO', 'CASADO', 'DIVORCIADO', 'VIUDO', 'CONVIVIENTE_CIVIL']),
            'N': ('NACIONALIDAD', ['CHILENA', 'VENEZOLANA', 'COLOMBIANA', 'PERUANA', 'HAITIANA', 'BOLIVIANA', 'ARGENTINA', 'OTRA']),
            'O': ('SISTEMA_SALUD', ['FONASA', 'ISAPRE']),
            'P': ('ISAPRE', ['BANMEDICA', 'COLMENA', 'CONSALUD', 'CRUZBLANCA', 'NUEVA_MASVIDA', 'VIDA_TRES', 'ESENCIAL', 'DIPRECA']),
            'Q': ('AFP', ['CAPITAL', 'CUPRUM', 'HABITAT', 'MODELO', 'PLANVITAL', 'PROVIDA', 'UNO', 'NO_COTIZA']),
            'R': ('TIPO_PENSION', ['NO', 'VEJEZ', 'INVALIDEZ_TOTAL', 'INVALIDEZ_PARCIAL', 'SOBREVIVENCIA']),
            'S': ('TIPO_DISCAPACIDAD', ['NO', 'SI_RND', 'SI_PENSION_INVALIDEZ', 'SI_EN_TRAMITE']),
            'T': ('BANCO', ['BANCO_ESTADO', 'BANCO_CHILE', 'BCI', 'SANTANDER', 'SCOTIABANK', 'ITAU', 'FALABELLA', 'RIPLEY', 'SECURITY', 'BICE', 'CONSORCIO', 'TENPO', 'MERCADO_PAGO', 'SERVIPAG']),
            'TIPO_CUENTA': ('TIPO_CUENTA', ['CORRIENTE', 'VISTA', 'RUT', 'AHORRO']),
            'FORMA_PAGO': ('FORMA_PAGO', ['TRANSFERENCIA', 'VALE_VISTA', 'CHEQUE']),
            'ESTADO_FICHA': ('ESTADO_FICHA', ['Vigente', 'Finiquitado']),
            'ESTADO_REC': ('ESTADO_REC', ['RECOMENDABLE', 'NO RECOMENDABLE']),
            'SI_NO': ('SI_NO', ['SI', 'NO']),
        }

        # Escribir listas en columnas
        col_list_idx = 1
        posiciones_listas = {}
        for clave, (titulo_col, items) in catalogos.items():
            col_l = get_column_letter(col_list_idx)
            ws_listas.cell(row=1, column=col_list_idx, value=titulo_col)
            for r_idx, val in enumerate(items, start=2):
                ws_listas.cell(row=r_idx, column=col_list_idx, value=str(val))
            max_r = max(len(items) + 1, 2)
            posiciones_listas[titulo_col] = f"=Listas_Validacion!${col_l}$2:${col_l}${max_r}"
            col_list_idx += 1

        ws_listas.sheet_state = 'hidden'

        # Asignar validaciones de datos a las columnas de la hoja principal
        validaciones_columna = {
            7: posiciones_listas.get('SEXO'),                # Sexo (G)
            8: posiciones_listas.get('ESTADO_CIVIL'),        # Estado Civil (H)
            9: posiciones_listas.get('NACIONALIDAD'),        # Nacionalidad (I)
            12: posiciones_listas.get('TALLAS'),             # Talla Ropa (L)
            18: posiciones_listas.get('REGIONES'),           # Region (R)
            19: posiciones_listas.get('CIUDADES'),           # Ciudad (S)
            20: posiciones_listas.get('COMUNAS'),            # Comuna (T)
            21: posiciones_listas.get('SECTORES'),           # Sector (U)
            25: posiciones_listas.get('CARGOS'),             # Cargo (Y)
            26: posiciones_listas.get('CENTROS_COSTO'),      # Centro Costo (Z)
            27: posiciones_listas.get('AREAS'),              # Area (AA)
            28: posiciones_listas.get('SECCIONES'),          # Seccion (AB)
            29: posiciones_listas.get('TURNOS'),             # Turno (AC)
            30: posiciones_listas.get('TIPOS_CONTRATO'),     # Tipo Contrato (AD)
            38: posiciones_listas.get('SI_NO'),              # Rol Privado (AL)
            39: posiciones_listas.get('SI_NO'),              # Acceso Intranet (AM)
            40: posiciones_listas.get('AFP'),                # AFP (AN)
            41: posiciones_listas.get('SISTEMA_SALUD'),      # Sistema Salud (AO)
            42: posiciones_listas.get('ISAPRE'),             # Isapre (AP)
            43: posiciones_listas.get('SI_NO'),              # Es Pensionado (AQ)
            44: posiciones_listas.get('TIPO_PENSION'),        # Tipo Pension (AR)
            45: posiciones_listas.get('SI_NO'),              # Tiene Discapacidad (AS)
            46: posiciones_listas.get('TIPO_DISCAPACIDAD'),   # Tipo Discapacidad (AT)
            47: posiciones_listas.get('SI_NO'),              # Seguro Cesantia (AU)
            48: posiciones_listas.get('SI_NO'),              # Trabajo Pesado (AV)
            49: posiciones_listas.get('BANCO'),              # Banco (AW)
            50: posiciones_listas.get('TIPO_CUENTA'),        # Tipo Cuenta (AX)
            52: posiciones_listas.get('FORMA_PAGO'),          # Forma Pago (AZ)
            53: posiciones_listas.get('SI_NO'),              # Sindicato (BA)
            54: posiciones_listas.get('SI_NO'),              # Tiene Fuero (BB)
            58: posiciones_listas.get('ESTADO_FICHA'),       # Estado Ficha (BF)
            59: posiciones_listas.get('ESTADO_REC'),         # Estado Recomendable (BG)
        }

        for col_num, formula in validaciones_columna.items():
            if formula:
                col_l = get_column_letter(col_num)
                dv = DataValidation(type='list', formula1=formula, allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{col_l}11:{col_l}{filas_validacion + 10}")


def _fila_colaborador_dotacion(colaborador):
    estado_labels = {
        'VIGENTE': 'Vigente',
        'FINIQUITADO': 'Finiquitado',
    }
    return [
        # 1. Identificación y Personales (1-13)
        colaborador.rut_formateado,
        colaborador.nombres or (colaborador.nombre_completo.split()[0] if colaborador.nombre_completo else ''),
        colaborador.primer_apellido or (colaborador.nombre_completo.split()[1] if colaborador.nombre_completo and len(colaborador.nombre_completo.split()) > 1 else ''),
        colaborador.segundo_apellido or '',
        colaborador.codigo_ficha or '',
        colaborador.fecha_nacimiento,
        colaborador.sexo or '',
        colaborador.estado_civil or '',
        colaborador.nacionalidad or 'CHILENA',
        colaborador.escolaridad or '',
        colaborador.titulo_profesional or '',
        colaborador.talla_ropa or '',
        colaborador.numero_calzado or '',
        # 2. Contacto y Residencia (14-24)
        colaborador.telefono or '',
        colaborador.email or '',
        colaborador.correo_institucional or '',
        colaborador.direccion or '',
        colaborador.region or '',
        colaborador.ciudad or '',
        colaborador.comuna or '',
        colaborador.sector or '',
        colaborador.contacto_emergencia_nombre or '',
        colaborador.contacto_emergencia_parentesco or '',
        colaborador.contacto_emergencia_telefono or '',
        # 3. Laborales y Organización (25-39)
        colaborador.cargo or '',
        colaborador.centro_costo or '',
        colaborador.area or '',
        colaborador.seccion or '',
        colaborador.turno or '',
        colaborador.tipo_contrato or '',
        colaborador.fecha_ingreso,
        colaborador.fecha_termino_contrato,
        colaborador.fecha_renovacion_contrato,
        colaborador.supervisor_rut or '',
        colaborador.supervisor_nombre or '',
        colaborador.numero_casillero or '',
        colaborador.numero_tarjeta or '',
        'SI' if colaborador.rol_privado else 'NO',
        'SI' if colaborador.acceso_intranet_habilitado else 'NO',
        # 4. Previsión, Salud e Imponibles (40-48)
        colaborador.afp or '',
        colaborador.sistema_salud or '',
        colaborador.isapre or '',
        'SI' if colaborador.es_pensionado else 'NO',
        colaborador.tipo_pension or 'NO',
        'SI' if colaborador.tiene_discapacidad else 'NO',
        colaborador.tipo_discapacidad or 'NO',
        'SI' if colaborador.seguro_cesantia else 'NO',
        'SI' if colaborador.trabajo_pesado else 'NO',
        # 5. Bancarios y Pago (49-52)
        colaborador.banco or '',
        colaborador.tipo_cuenta or '',
        colaborador.numero_cuenta or '',
        colaborador.forma_pago or '',
        # 6. Sindicato, Fueros y Estado (53-60)
        'SI' if colaborador.sindicato else 'NO',
        'SI' if colaborador.tiene_fuero else 'NO',
        colaborador.motivo_fuero or '',
        colaborador.inicio_fuero,
        colaborador.termino_fuero,
        estado_labels.get(colaborador.estado, colaborador.estado),
        'NO RECOMENDABLE' if colaborador.esta_bloqueado else 'RECOMENDABLE',
        colaborador.motivo_bloqueo or '',
        colaborador.faena.nombre if colaborador.faena else '',
    ]


def _buscar_colaborador_por_rut_flexible(rut):
    return Colaborador.objects.filter(rut__in=rut_variantes(rut)).order_by('created_at').first()


IMAGE_EXTENSIONS_ALLOWED = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}


def _rut_desde_nombre_archivo(filename):
    stem = Path(filename).stem.strip()
    return formatear_rut(stem, validar=True)


def _nombre_archivo_foto_colaborador(colaborador, original_name):
    extension = Path(original_name).suffix.lower()
    if extension not in IMAGE_EXTENSIONS_ALLOWED:
        extension = '.jpg'
    rut_limpio = ''.join(char for char in str(colaborador.rut or '') if char.isdigit() or char.upper() == 'K').upper()
    return f'{rut_limpio}{extension}'


def _procesar_archivo_foto_colaborador(source_file, source_name, resultado):
    resultado['total_archivos'] += 1

    extension = Path(source_name).suffix.lower()
    if extension not in IMAGE_EXTENSIONS_ALLOWED:
        resultado['omitidos_no_imagen'] += 1
        return

    rut = _rut_desde_nombre_archivo(source_name)
    if not rut:
        resultado['omitidos_rut_invalido'] += 1
        resultado['detalles_rut_invalido'].append(source_name)
        return

    colaborador = _buscar_colaborador_por_rut_flexible(rut)
    if not colaborador:
        resultado['omitidos_sin_coincidencia'] += 1
        resultado['detalles_sin_coincidencia'].append({'archivo': source_name, 'rut': rut})
        return

    try:
        if hasattr(source_file, 'seek'):
            source_file.seek(0)
        target_name = _nombre_archivo_foto_colaborador(colaborador, source_name)
        colaborador.foto.save(target_name, source_file, save=False)
        colaborador.save(update_fields=['foto', 'updated_at'])
        resultado['actualizados'] += 1
    except Exception:
        logger.exception('Error subiendo foto de colaborador desde archivo %s', source_name)
        resultado['errores'] += 1
        resultado['detalles_errores'].append(source_name)


