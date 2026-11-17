import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import openpyxl
from django.contrib import messages
from django.contrib.auth.decorators import login_required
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

from .access_accounts import (
    sync_access_user_for_colaborador,
    sync_access_users_for_colaboradores,
)
from .forms import (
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
from .models import (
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
    Faena,
    ModificacionLaboral,
    asegurar_configuraciones_base,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
)
from .rut import formatear_rut, rut_variantes
from .services import (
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
    from .models import (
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


def _buscar_persona_bloqueada_por_rut_flexible(rut):
    return PersonaBloqueada.objects.filter(rut__in=rut_variantes(rut)).order_by('-activo', '-fecha_bloqueo').first()


def _sincronizar_bloqueo_en_colaborador(rut, motivo, usuario, fecha_bloqueo=None):
    colaborador = _buscar_colaborador_por_rut_flexible(rut)
    if not colaborador:
        return None

    # Toda la regla (finiquitar, fechar el termino y registrar la transicion
    # real VIGENTE -> FINIQUITADO) vive en el modelo, para que bloquear desde
    # el mantenedor, desde la lista negra o desde una carga haga lo mismo.
    colaborador.marcar_no_recomendable(motivo, usuario=usuario, fecha_bloqueo=fecha_bloqueo)
    return colaborador


def _sincronizar_desbloqueo_en_colaborador(rut, usuario, motivo='Desbloqueado desde lista de bloqueados.'):
    colaborador = _buscar_colaborador_por_rut_flexible(rut)
    if not colaborador:
        return None

    # Desbloquear solo devuelve la condicion de recontratable: el finiquito no
    # se revierte, y como `estado` no cambia no hay transicion que historiar.
    colaborador.quitar_no_recomendable()
    return colaborador


def _sincronizar_bloqueo_en_reclutamiento(rut, motivo, usuario, responsable_solicitud='', persona_bloqueada=None):
    try:
        from reclutamiento.models import Candidato, EventoCandidato, AdjuntoEventoCandidato
        from dotacion.rut import rut_variantes
        variantes = list(rut_variantes(rut))
        candidatos = Candidato.objects.filter(rut__in=variantes)
        for c in candidatos:
            c.recomendable = False
            c.motivo_bloqueo = motivo
            c.responsable_bloqueo = responsable_solicitud or ''
            c.estado_ficha = 'BLOQUEADO'
            c.save(update_fields=['recomendable', 'motivo_bloqueo', 'responsable_bloqueo', 'estado_ficha', 'fecha_actualizacion'])

            # Registrar evento en el historial de la ficha del candidato evitando duplicados inmediatos
            hace_un_minuto = timezone.now() - timezone.timedelta(seconds=60)
            ya_registrado = EventoCandidato.objects.filter(
                candidato=c,
                tipo_evento='BLOQUEO',
                fecha_creacion__gte=hace_un_minuto
            ).exists()
            if not ya_registrado:
                sol_str = f" (Solicitante: {responsable_solicitud})" if responsable_solicitud else ""
                evento = EventoCandidato.objects.create(
                    candidato=c,
                    rut=c.rut,
                    tipo_evento='BLOQUEO',
                    titulo=f'Bloqueo / Lista Negra{sol_str}',
                    descripcion=f'SOLICITANTE: {responsable_solicitud or "NO REGISTRADO"}\nMOTIVO: {motivo}',
                    creado_por=usuario if (usuario and getattr(usuario, 'is_authenticated', False)) else None,
                    fecha_evento=timezone.now(),
                )
                # Copiar evidencias al evento del candidato para que se vean en su ficha
                if persona_bloqueada:
                    for adj in persona_bloqueada.adjuntos.all():
                        if adj.imagen:
                            AdjuntoEventoCandidato.objects.create(
                                evento=evento,
                                imagen=adj.imagen
                            )
                    if not persona_bloqueada.adjuntos.exists() and persona_bloqueada.foto:
                        AdjuntoEventoCandidato.objects.create(
                            evento=evento,
                            imagen=persona_bloqueada.foto
                        )
    except Exception as e:
        logger.warning(f"Error sincronizando bloqueo en Reclutamiento para {rut}: {e}")


def _sincronizar_desbloqueo_en_reclutamiento(rut, usuario, motivo='Desbloqueado desde lista de bloqueados.'):
    try:
        from reclutamiento.models import Candidato, EventoCandidato
        from dotacion.models import Colaborador
        from dotacion.rut import rut_variantes
        variantes = list(rut_variantes(rut))
        candidatos = Candidato.objects.filter(rut__in=variantes)
        es_ex = Colaborador.objects.filter(rut__in=variantes).exists()
        for c in candidatos:
            c.recomendable = True
            c.motivo_bloqueo = ''
            c.responsable_bloqueo = ''
            if c.estado_ficha == 'BLOQUEADO':
                c.estado_ficha = 'FINIQUITADO' if es_ex else 'POSTULANTE'
            c.save(update_fields=['recomendable', 'motivo_bloqueo', 'responsable_bloqueo', 'estado_ficha', 'fecha_actualizacion'])

            # Registrar evento de desbloqueo en la ficha del candidato
            hace_un_minuto = timezone.now() - timezone.timedelta(seconds=60)
            ya_registrado = EventoCandidato.objects.filter(
                candidato=c,
                tipo_evento='DESBLOQUEO',
                fecha_creacion__gte=hace_un_minuto
            ).exists()
            if not ya_registrado:
                nom_autor = usuario.get_full_name() or usuario.username if (usuario and getattr(usuario, 'is_authenticated', False)) else "Sistema"
                EventoCandidato.objects.create(
                    candidato=c,
                    rut=c.rut,
                    tipo_evento='DESBLOQUEO',
                    titulo='Desbloqueo / Rehabilitación',
                    descripcion=f'MOTIVO: {motivo or "Rehabilitado en lista de bloqueados."}\nAUTORIZADO POR: {nom_autor}',
                    creado_por=usuario if (usuario and getattr(usuario, 'is_authenticated', False)) else None,
                    fecha_evento=timezone.now(),
                )
    except Exception as e:
        logger.warning(f"Error sincronizando desbloqueo en Reclutamiento para {rut}: {e}")


def _activar_persona_bloqueada(rut, nombre, motivo, usuario, foto=None, fecha_bloqueo=None, responsable_solicitud='', imagenes_respaldo=None):
    rut_formateado = formatear_rut(rut, validar=True)
    if not rut_formateado:
        return None

    persona = _buscar_persona_bloqueada_por_rut_flexible(rut_formateado)
    defaults = {
        'nombre_completo': nombre,
        'motivo': motivo,
        'responsable_solicitud': (responsable_solicitud or '').strip().upper(),
        'bloqueado_por': usuario,
        'activo': True,
    }
    if foto:
        defaults['foto'] = foto

    if persona:
        persona.rut = rut_formateado
        for field, value in defaults.items():
            setattr(persona, field, value)
        if fecha_bloqueo:
            persona.fecha_bloqueo = fecha_bloqueo
        persona.save()
    else:
        if fecha_bloqueo:
            defaults['fecha_bloqueo'] = fecha_bloqueo
        persona = PersonaBloqueada.objects.create(rut=rut_formateado, **defaults)

    if imagenes_respaldo:
        for f in imagenes_respaldo:
            if f:
                AdjuntoPersonaBloqueada.objects.create(
                    persona_bloqueada=persona,
                    imagen=f,
                    nombre_original=getattr(f, 'name', '')[:255]
                )
        if not persona.foto and persona.adjuntos.exists():
            primer_adj = persona.adjuntos.first()
            if primer_adj and primer_adj.imagen:
                persona.foto = primer_adj.imagen
                persona.save(update_fields=['foto'])

    _sincronizar_bloqueo_en_colaborador(rut_formateado, motivo, usuario, fecha_bloqueo=persona.fecha_bloqueo)
    _sincronizar_bloqueo_en_reclutamiento(rut_formateado, motivo, usuario, responsable_solicitud=persona.responsable_solicitud, persona_bloqueada=persona)
    return persona


def _desactivar_persona_bloqueada(rut, usuario, motivo='Desbloqueado desde dotacion.'):
    persona = _buscar_persona_bloqueada_por_rut_flexible(rut)
    if persona and persona.activo:
        persona.rut = formatear_rut(persona.rut) or persona.rut
        persona.activo = False
        persona.save(update_fields=['rut', 'activo'])
    _sincronizar_desbloqueo_en_colaborador(rut, usuario, motivo)
    _sincronizar_desbloqueo_en_reclutamiento(rut, usuario, motivo)
    return persona


def _sincronizar_colaborador_con_lista_bloqueados(colaborador, usuario):
    if colaborador.bloqueado:
        motivo = colaborador.motivo_bloqueo or 'Bloqueado desde mantenedor de dotacion.'
        return _activar_persona_bloqueada(
            colaborador.rut,
            colaborador.nombre_completo,
            motivo,
            usuario,
        )

    return _desactivar_persona_bloqueada(
        colaborador.rut,
        usuario,
        'Estado actualizado desde mantenedor de dotacion.',
    )


def _formsets_perfil_validos(formsets):
    return all(formset.is_valid() for formset in formsets.values())


def _guardar_formsets_perfil(perfil, formsets):
    for formset in formsets.values():
        formset.instance = perfil
        formset.save()


def _catalogo_distinto_colaborador(field_name):
    try:
        values = (
            Colaborador.objects.exclude(**{f'{field_name}__isnull': True})
            .exclude(**{field_name: ''})
            .order_by(field_name)
            .values_list(field_name, flat=True)
            .distinct()
        )
        if field_name == 'seccion':
            normalizadas = {normalizar_seccion_estandar(value) for value in values if value}
            return sorted([value for value in normalizadas if value])
        return [value for value in values if value]
    except (OperationalError, ProgrammingError):
        return []


def _obtener_catalogos_perfiles():
    return {
        'cargos': _catalogo_distinto_colaborador('cargo'),
        'areas': _catalogo_distinto_colaborador('area'),
        'secciones': _catalogo_distinto_colaborador('seccion'),
        'escolaridad': _catalogo_distinto_colaborador('escolaridad'),
        'tipo_contrato': _catalogo_distinto_colaborador('tipo_contrato'),
        'centros_costo': _catalogo_distinto_colaborador('centro_costo'),
    }


@login_required
@never_cache
@group_required('RRHH_Dotacion')
def index(request):
    fichas_form = CargaFichasForm()
    rotacion_form = CargaRotacionForm()

    if request.method == 'POST':
        accion = request.POST.get('accion', 'fichas')

        if accion == 'rotacion':
            rotacion_form = CargaRotacionForm(request.POST)
            if rotacion_form.is_valid():
                try:
                    resultado = procesar_rotacion_mensual(
                        tabla_texto=rotacion_form.cleaned_data['tabla_rotacion'],
                    )
                    messages.success(
                        request,
                        "Rotacion mensual actualizada. "
                        f"Nuevos: {resultado['creados']} | "
                        f"Actualizados: {resultado['actualizados']} | "
                        f"Procesados: {resultado['procesados']}"
                    )
                    if resultado['errores']:
                        messages.warning(
                            request,
                            f"Se omitieron {len(resultado['errores'])} filas de rotacion por formato."
                        )
                        for err in resultado['errores'][:5]:
                            messages.warning(request, err)
                    return redirect('dotacion_index')
                except ValueError as exc:
                    logger.warning("Error de validacion en rotacion: %s", exc)
                    messages.error(request, str(exc))
                except Exception as exc:
                    logger.exception("Error inesperado procesando rotacion")
                    messages.error(request, f"Error inesperado procesando rotacion: {exc}")
        else:
            fichas_form = CargaFichasForm(request.POST, request.FILES)
            if fichas_form.is_valid():
                try:
                    resultado = procesar_fichas(request.FILES['archivo'])
                    request.session['reporte_carga_dotacion'] = resultado
                    return redirect('dotacion_reporte_carga')
                except ValueError as exc:
                    logger.warning("Error de validacion en fichas: %s", exc)
                    messages.error(request, str(exc))
                except Exception as exc:
                    logger.exception("Error inesperado procesando fichas")
                    messages.error(request, f"Error inesperado procesando fichas: {exc}")
            else:
                for campo, errores in fichas_form.errors.items():
                    for err in errores:
                        messages.error(request, f"Error en formulario ({campo}): {err}")


    rut_query = request.GET.get('rut', '').strip()
    query = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()
    tipo_contrato_filtro = request.GET.get('tipo_contrato', '').strip()
    faena_filtro = request.GET.get('faena', '').strip()
    area_filtro = request.GET.get('area', '').strip()
    cargo_filtro = request.GET.get('cargo', '').strip()
    seccion_filtro = request.GET.get('seccion', '').strip()
    faltantes = request.GET.get('faltantes', '').strip()

    # con_bloqueo() evita una consulta a la lista negra por cada fila al pintar
    # el estado de la tabla.
    colaboradores = Colaborador.objects.con_bloqueo().select_related('perfil_cargo', 'temporada', 'faena', 'cargo_estandar').all()

    # Contexto de Temporada ERP (Opción B)
    # El personal INDEFINIDO es permanente de planta y se mantiene siempre visible.
    # El personal de OBRA O FAENA / PLAZO FIJO se acota a la temporada activa seleccionada.
    temporada_filtro = request.GET.get('temporada', '').strip()
    if not temporada_filtro:
        session_temp = request.session.get('temporada_activa_id')
        if session_temp and session_temp != 'todas':
            temporada_filtro = str(session_temp)
        elif not session_temp:
            from reclutamiento.models import Temporada
            t_def = Temporada.objects.filter(es_vigente_defecto=True).first()
            if t_def:
                temporada_filtro = str(t_def.id)

    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        colaboradores = colaboradores.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )

    # Búsqueda por RUT (exacta o variantes de formato)
    if rut_query:
        rut_limpio = "".join(c for c in rut_query if c.isalnum()).upper()
        colaboradores = colaboradores.filter(
            Q(rut__icontains=rut_query)
            | Q(rut__icontains=rut_limpio)
            | Q(rut__in=rut_variantes(rut_query))
        )

    # Búsqueda por Nombre, Cargo o Área (multipalabra con ponderación por relevancia)
    if query:
        reemplazos = (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"), ("Ü", "U"))
        query_norm = query.upper()
        for a, b in reemplazos:
            query_norm = query_norm.replace(a, b)

        palabras = [p for p in query_norm.split() if p]

        if palabras:
            score_cases = []
            for palabra in palabras:
                condicion = (
                    Q(nombre_completo__icontains=palabra)
                    | Q(cargo__icontains=palabra)
                    | Q(area__icontains=palabra)
                    | Q(seccion__icontains=palabra)
                    | Q(centro_costo__icontains=palabra)
                    | Q(perfil_cargo__nombre_cargo__icontains=palabra)
                    | Q(perfil_cargo__gerencia__icontains=palabra)
                    | Q(perfil_cargo__area__icontains=palabra)
                )
                score_cases.append(
                    Case(
                        When(condicion, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                )

            score_expr = score_cases[0]
            for expr in score_cases[1:]:
                score_expr = score_expr + expr

            colaboradores = colaboradores.annotate(relevancia=score_expr).filter(relevancia__gt=0).order_by('-relevancia', 'nombre_completo', 'rut')
        else:
            colaboradores = colaboradores.order_by('nombre_completo', 'rut')
    else:
        colaboradores = colaboradores.order_by('nombre_completo', 'rut')

    # Por defecto, el mantenedor muestra exclusivamente la dotación VIGENTE
    # (personal activo en planta). El filtro permite auditar finiquitados o bloqueados.
    if estado == Colaborador.FILTRO_BLOQUEADO:
        colaboradores = colaboradores.bloqueados()
    elif estado == 'FINIQUITADO':
        colaboradores = colaboradores.filter(estado=Colaborador.Estado.FINIQUITADO).no_bloqueados()
    elif estado in ('TODOS', 'ALL'):
        pass  # Auditoría global: no se filtra estado
    else:
        # Default: VIGENTE
        estado = 'VIGENTE'
        colaboradores = colaboradores.filter(estado=Colaborador.Estado.VIGENTE).no_bloqueados()

    # Filtro por Tipo de Contrato
    if tipo_contrato_filtro and tipo_contrato_filtro.upper() != 'TODOS':
        tc_upper = tipo_contrato_filtro.upper()
        if 'OBRA' in tc_upper or 'FAENA' in tc_upper:
            colaboradores = colaboradores.filter(
                Q(tipo_contrato__iexact=tipo_contrato_filtro)
                | Q(tipo_contrato__icontains='OBRA')
                | Q(tipo_contrato__icontains='FAENA')
            )
        elif 'INDEFINIDO' in tc_upper:
            colaboradores = colaboradores.filter(tipo_contrato__icontains='INDEFINIDO')
        elif 'PLAZO' in tc_upper:
            colaboradores = colaboradores.filter(tipo_contrato__icontains='PLAZO')
        else:
            colaboradores = colaboradores.filter(tipo_contrato__iexact=tipo_contrato_filtro)

    # Filtro por Faena / Planta
    if faena_filtro and faena_filtro.upper() != 'TODAS':
        if faena_filtro.isdigit():
            colaboradores = colaboradores.filter(faena_id=int(faena_filtro))
        elif faena_filtro.upper() == 'SIN_FAENA':
            colaboradores = colaboradores.filter(faena__isnull=True)

    # Filtro por Área
    if area_filtro and area_filtro.upper() != 'TODAS':
        colaboradores = colaboradores.filter(
            Q(area__iexact=area_filtro) | Q(perfil_cargo__area__iexact=area_filtro)
        )

    # Filtro por Cargo
    if cargo_filtro and cargo_filtro.upper() != 'TODOS':
        colaboradores = colaboradores.filter(
            Q(cargo__iexact=cargo_filtro)
            | Q(cargo_estandar__nombre__iexact=cargo_filtro)
            | Q(perfil_cargo__nombre_cargo__iexact=cargo_filtro)
        )

    # Filtro por Sección
    if seccion_filtro and seccion_filtro.upper() != 'TODAS':
        colaboradores = colaboradores.filter(seccion__iexact=seccion_filtro)

    if faltantes == '1':
        colaboradores = colaboradores.filter(
            Q(email__isnull=True) | Q(email='') | Q(telefono__isnull=True) | Q(telefono='')
        )

    paginator = Paginator(colaboradores, 25)
    page = request.GET.get('page', 1)
    page_obj = paginator.get_page(page)

    hoy = date.today()
    meses_es_upper = [
        '', 'ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
        'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE'
    ]
    fecha_hoy_texto = f"{hoy.day:02d} DE {meses_es_upper[hoy.month]} DE {hoy.year}"
    periodo_texto = f"ENERO - {meses_es_upper[hoy.month]} {hoy.year}"

    # Persistencia de fechas en la sesión del usuario
    param_inicio = request.GET.get('inicio')
    param_fin = request.GET.get('fin')

    if param_inicio:
        request.session['dotacion_fecha_inicio'] = param_inicio
    if param_fin:
        request.session['dotacion_fecha_fin'] = param_fin

    fecha_inicio_sesion = request.session.get('dotacion_fecha_inicio')
    fecha_fin_sesion = request.session.get('dotacion_fecha_fin')

    fecha_inicio_default = fecha_inicio_sesion or date(hoy.year, 1, 1).strftime('%Y-%m-%d')
    fecha_fin_default = fecha_fin_sesion or hoy.strftime('%Y-%m-%d')

    try:
        inicio_dt = datetime.strptime(fecha_inicio_default, '%Y-%m-%d').date()
        fin_dt = datetime.strptime(fecha_fin_default, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        inicio_dt = date(hoy.year, 1, 1)
        fin_dt = hoy

    vigentes_qs = Colaborador.objects.vigentes()
    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        vigentes_qs = vigentes_qs.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )
    total_vigentes = vigentes_qs.count()
    vigentes_regulares_qs = vigentes_qs.filter(rol_privado=False)
    total_regulares = vigentes_regulares_qs.count()
    total_rol_privado = vigentes_qs.filter(rol_privado=True).count()

    temporada_kpi = int(temporada_filtro) if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit() else None
    finiquitos_periodo = contar_finiquitos_mes(fin_dt.year, fin_dt.month, temporada_kpi)
    finiquitos_mes = contar_finiquitos_mes(hoy.year, hoy.month)
    total_general_personas = total_vigentes

    kpis = {
        'vigentes': total_vigentes,
        'indefinidos': vigentes_regulares_qs.filter(tipo_contrato__icontains='INDEFINIDO').count(),
        'obra_faena': vigentes_regulares_qs.filter(Q(tipo_contrato__icontains='OBRA') | Q(tipo_contrato__icontains='FAENA')).count(),
        'rol_privado': total_rol_privado,
        'finiquitados_periodo': finiquitos_periodo['total'],
        'finiquitados_periodo_recontratados': finiquitos_periodo['recontratados'],
        'sin_perfil_incompletos': vigentes_qs.filter(perfil_cargo__isnull=True).count(),
        'finiquitados_mes': finiquitos_mes['total'],
        'finiquitados_mes_recontratados': finiquitos_mes['recontratados'],
        'total_general_personas': total_general_personas,
    }

    tipos_cat = list(TipoContrato.objects.filter(activo=True).values_list('nombre', flat=True))
    tipos_colab = list(
        Colaborador.objects.exclude(tipo_contrato__isnull=True)
        .exclude(tipo_contrato='')
        .values_list('tipo_contrato', flat=True)
        .distinct()
    )
    tipos_contrato = sorted(list(set([t.strip().upper() for t in (tipos_cat + tipos_colab) if t and t.strip()])))

    # Catálogos de opciones para filtros organizacionales
    areas_cat = list(GerenciaArea.objects.filter(activo=True).values_list('nombre', flat=True))
    areas_colab = list(
        Colaborador.objects.exclude(area__isnull=True).exclude(area='').values_list('area', flat=True).distinct()
    )
    areas_filtro_opciones = sorted(list(set([a.strip() for a in (areas_cat + areas_colab) if a and a.strip()])))

    cargos_cat = list(CargoEstandar.objects.filter(activo=True).values_list('nombre', flat=True))
    cargos_colab = list(
        Colaborador.objects.exclude(cargo__isnull=True).exclude(cargo='').values_list('cargo', flat=True).distinct()
    )
    cargos_filtro_opciones = sorted(list(set([c.strip() for c in (cargos_cat + cargos_colab) if c and c.strip()])))

    secciones_cat = list(Seccion.objects.filter(activo=True).values_list('nombre', flat=True))
    secciones_colab = list(
        Colaborador.objects.exclude(seccion__isnull=True).exclude(seccion='').values_list('seccion', flat=True).distinct()
    )
    secciones_filtro_opciones = sorted(list(set([s.strip() for s in (secciones_cat + secciones_colab) if s and s.strip()])))

    return render(
        request,
        'dotacion/index.html',
        {
            'fichas_form': fichas_form,
            'rotacion_form': rotacion_form,
            'fecha_inicio_default': fecha_inicio_default,
            'fecha_fin_default': fecha_fin_default,
            'anio_actual': hoy.year,
            'fecha_hoy_texto': fecha_hoy_texto,
            'periodo_texto': periodo_texto,
            'colaboradores': page_obj,
            'rut_query': rut_query,
            'q': query,
            'estado': estado,
            'tipo_contrato_filtro': tipo_contrato_filtro,
            'tipos_contrato': tipos_contrato,
            'faena_filtro': faena_filtro,
            'area_filtro': area_filtro,
            'cargo_filtro': cargo_filtro,
            'seccion_filtro': seccion_filtro,
            'areas_filtro_opciones': areas_filtro_opciones,
            'cargos_filtro_opciones': cargos_filtro_opciones,
            'secciones_filtro_opciones': secciones_filtro_opciones,
            'faenas_disponibles': list(Faena.objects.filter(activo=True).order_by('orden', 'nombre')),
            'turnos_disponibles': list(Turno.objects.filter(activo=True).order_by('nombre_turno')),
            'areas_disponibles': list(GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre')),
            'secciones_disponibles': list(Seccion.objects.filter(activo=True).order_by('nombre')),
            'centros_costo_disponibles': list(CentroCosto.objects.filter(activo=True).order_by('codigo', 'nombre')),
            'cargos_disponibles': list(CargoEstandar.objects.filter(activo=True).order_by('nombre')),
            'faltantes': faltantes,
            'estado_choices': Colaborador.ESTADO_CHOICES_FILTRO,
            'kpis': kpis,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
@never_cache
def api_kpis(request):
    inicio_str = request.GET.get('inicio')
    fin_str = request.GET.get('fin')
    rotacion_anio_str = request.GET.get('rotacion_anio')
    hoy = date.today()

    # Persistir en la sesión si se envían nuevas fechas
    if inicio_str:
        request.session['dotacion_fecha_inicio'] = inicio_str
    elif request.session.get('dotacion_fecha_inicio'):
        inicio_str = request.session.get('dotacion_fecha_inicio')

    if fin_str:
        request.session['dotacion_fecha_fin'] = fin_str
    elif request.session.get('dotacion_fecha_fin'):
        fin_str = request.session.get('dotacion_fecha_fin')

    try:
        inicio = datetime.strptime(inicio_str, '%Y-%m-%d').date() if inicio_str else date(hoy.year, 1, 1)
        fin = datetime.strptime(fin_str, '%Y-%m-%d').date() if fin_str else hoy
    except ValueError:
        inicio = date(hoy.year, 1, 1)
        fin = hoy

    try:
        rotacion_anio = int(rotacion_anio_str) if rotacion_anio_str else hoy.year
    except ValueError:
        rotacion_anio = hoy.year

    temporada_filtro = request.GET.get('temporada', '').strip()
    if not temporada_filtro:
        session_temp = request.session.get('temporada_activa_id')
        if session_temp and session_temp != 'todas':
            temporada_filtro = str(session_temp)
        elif not session_temp:
            from reclutamiento.models import Temporada
            t_def = Temporada.objects.filter(es_vigente_defecto=True).first()
            if t_def:
                temporada_filtro = str(t_def.id)

    vigentes = Colaborador.objects.vigentes().filter(
        Q(fecha_ingreso__isnull=True) | Q(fecha_ingreso__lte=fin)
    )
    vigentes_actuales = Colaborador.objects.vigentes().filter(
        Q(fecha_ingreso__isnull=True) | Q(fecha_ingreso__lte=hoy)
    )
    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        vigentes = vigentes.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )
        vigentes_actuales = vigentes_actuales.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )

    total_vigentes = vigentes.count()
    total_historico = Colaborador.objects.count()
    sin_contacto = vigentes.filter(
        Q(email__isnull=True)
        | Q(email='')
        | Q(telefono__isnull=True)
        | Q(telefono='')
    ).count()

    # Universo para análisis demográfico y distribuciones:
    # Solo personal vigente (excluye finiquitados, incluye rol privado).
    colaboradores_demografia = vigentes

    todos_qs = Colaborador.objects.filter(
        Q(fecha_ingreso__isnull=True) | Q(fecha_ingreso__lte=fin)
    )
    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        todos_qs = todos_qs.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )
    todos = list(
        todos_qs.values(
            'fecha_ingreso',
            'fecha_termino_contrato',
            'estado',
        )
    )

    def _calcular_dotacion_activa(fecha_corte):
        return sum(
            1
            for colaborador in todos
            if (colaborador['fecha_ingreso'] is None or colaborador['fecha_ingreso'] <= fecha_corte)
            and (
                colaborador['fecha_termino_contrato'] is None
                or colaborador['fecha_termino_contrato'] >= fecha_corte
                or (colaborador['estado'] == Colaborador.Estado.VIGENTE and fecha_corte <= hoy)
            )
        )

    semana = inicio - timedelta(days=inicio.weekday())
    dotacion_labels = []
    dotacion_values = []
    while semana <= fin:
        dotacion_labels.append(semana.strftime('%d/%m/%Y'))
        dotacion_values.append(_calcular_dotacion_activa(semana))
        semana += timedelta(weeks=1)

    fin_str_fmt = fin.strftime('%d/%m/%Y')
    if not dotacion_labels or dotacion_labels[-1] != fin_str_fmt:
        dotacion_labels.append(fin_str_fmt)
        dotacion_values.append(_calcular_dotacion_activa(fin))

    contrataciones_qs = Colaborador.objects.filter(
        fecha_ingreso__isnull=False,
        fecha_ingreso__range=[inicio, fin]
    )
    if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit():
        contrataciones_qs = contrataciones_qs.filter(
            Q(tipo_contrato__icontains='INDEFINIDO') | Q(temporada_id=int(temporada_filtro))
        )

    # Desglose de contrataciones:
    # Si el rango es acotado (<= 45 días), desglosar todos los días directamente.
    # Si el rango es amplio (> 45 días), las semanas históricas se agrupan por semana y los
    # últimos 14 días (o las 2 semanas más recientes con contrataciones) se desglosan por día.
    dias_rango = (fin - inicio).days
    contrataciones_labels = []
    contrataciones_values = []

    if dias_rango <= 45:
        dias_qs = (
            contrataciones_qs
            .values('fecha_ingreso')
            .annotate(total=Count('rut'))
            .order_by('fecha_ingreso')
        )
        for item in dias_qs:
            contrataciones_labels.append(item['fecha_ingreso'].strftime('%d/%m/%Y'))
            contrataciones_values.append(item['total'])
    else:
        ultima_semana = (
            contrataciones_qs
            .annotate(semana=TruncWeek('fecha_ingreso'))
            .aggregate(max_semana=Max('semana'))
            ['max_semana']
        )
        if ultima_semana:
            corte_dias = ultima_semana - timedelta(days=7)
            semanas_previas = (
                contrataciones_qs
                .annotate(semana=TruncWeek('fecha_ingreso'))
                .filter(semana__lt=corte_dias)
                .values('semana')
                .annotate(
                    total=Count('rut'),
                    fecha_min=Min('fecha_ingreso'),
                )
                .order_by('semana')
            )
            for item in semanas_previas:
                contrataciones_labels.append((item['fecha_min'] or item['semana']).strftime('%d/%m/%Y'))
                contrataciones_values.append(item['total'])

            dias_recientes = (
                contrataciones_qs
                .filter(fecha_ingreso__gte=corte_dias)
                .values('fecha_ingreso')
                .annotate(total=Count('rut'))
                .order_by('fecha_ingreso')
            )
            for item in dias_recientes:
                contrataciones_labels.append(item['fecha_ingreso'].strftime('%d/%m/%Y'))
                contrataciones_values.append(item['total'])

    rangos = {'18-25': 0, '26-35': 0, '36-45': 0, '46-55': 0, '56+': 0}
    for colaborador in colaboradores_demografia.filter(fecha_nacimiento__isnull=False):
        edad = colaborador.edad
        if edad is None:
            continue
        if 18 <= edad <= 25:
            rangos['18-25'] += 1
        elif 26 <= edad <= 35:
            rangos['26-35'] += 1
        elif 36 <= edad <= 45:
            rangos['36-45'] += 1
        elif 46 <= edad <= 55:
            rangos['46-55'] += 1
        elif edad >= 56:
            rangos['56+'] += 1

    escolaridad_data = list(
        colaboradores_demografia.exclude(escolaridad__isnull=True)
        .exclude(escolaridad='')
        .values('escolaridad')
        .annotate(total=Count('rut'))
        .order_by('-total')
    )
    nacionalidad_data = list(
        colaboradores_demografia.exclude(nacionalidad__isnull=True)
        .exclude(nacionalidad='')
        .values('nacionalidad')
        .annotate(total=Count('rut'))
        .order_by('-total')
    )
    comuna_data = list(
        colaboradores_demografia.exclude(comuna__isnull=True)
        .exclude(comuna='')
        .values('comuna')
        .annotate(total=Count('rut'))
        .order_by('-total')[:12]
    )
    sexo_data = list(
        colaboradores_demografia.exclude(sexo__isnull=True)
        .exclude(sexo='')
        .values('sexo')
        .annotate(total=Count('rut'))
        .order_by('-total')
    )

    rangos_perm = {
        '< 3 meses': 0,
        '3-6 meses': 0,
        '6-12 meses': 0,
        '1-2 anios': 0,
        '2-5 anios': 0,
        '5+ anios': 0,
    }
    for colaborador in colaboradores_demografia.filter(fecha_ingreso__isnull=False):
        meses = colaborador.meses_permanencia
        if meses is None:
            continue
        if meses < 3:
            rangos_perm['< 3 meses'] += 1
        elif meses < 6:
            rangos_perm['3-6 meses'] += 1
        elif meses < 12:
            rangos_perm['6-12 meses'] += 1
        elif meses < 24:
            rangos_perm['1-2 anios'] += 1
        elif meses < 60:
            rangos_perm['2-5 anios'] += 1
        else:
            rangos_perm['5+ anios'] += 1

    tipo_contrato_data = list(
        colaboradores_demografia.exclude(tipo_contrato__isnull=True)
        .exclude(tipo_contrato='')
        .values('tipo_contrato')
        .annotate(total=Count('rut'))
        .order_by('-total')
    )
    area_map = {}
    areas_vigentes = (
        colaboradores_demografia.exclude(area__isnull=True)
        .exclude(area='')
        .values_list('area', flat=True)
    )
    for area in areas_vigentes:
        area_oficial = normalizar_gerencia_oficial(area) or 'Sin gerencia'
        area_map[area_oficial] = area_map.get(area_oficial, 0) + 1

    area_data = [
        {'area': area_label, 'total': total}
        for area_label, total in sorted(area_map.items(), key=lambda item: (-item[1], item[0]))
    ]

    try:
        rotacion = obtener_kpi_rotacion(rotacion_anio)
    except Exception:
        logger.exception('No se pudo cargar el KPI de rotacion mensual.')
        rotacion = {
            'anio': rotacion_anio,
            'anios_disponibles': [rotacion_anio],
            'tabla': [],
            'grafico': {'labels': [], 'values': []},
            'tiene_datos': False,
            'mensaje': 'Rotacion no disponible. Ejecuta migrate para habilitar este KPI.',
        }

    total_rol_privado = Colaborador.objects.vigentes().filter(rol_privado=True).count()
    meses_es_upper = [
        '', 'ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
        'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE'
    ]
    fecha_hoy_texto = f"{hoy.day:02d} DE {meses_es_upper[hoy.month]} DE {hoy.year}"
    periodo_texto = f"{meses_es_upper[inicio.month]} - {meses_es_upper[fin.month]} {fin.year}"
    indefinidos_count = vigentes.filter(rol_privado=False, tipo_contrato__icontains='INDEFINIDO').count()
    obra_faena_count = vigentes.filter(rol_privado=False).filter(Q(tipo_contrato__icontains='OBRA') | Q(tipo_contrato__icontains='FAENA')).count()
    temporada_kpi = int(temporada_filtro) if temporada_filtro and temporada_filtro != 'todas' and temporada_filtro.isdigit() else None
    finiquitos_periodo = contar_finiquitos_mes(fin.year, fin.month, temporada_kpi)

    return JsonResponse(
        {
            'fecha_hoy_texto': fecha_hoy_texto,
            'periodo_texto': periodo_texto,
            'kpi_vigentes': total_vigentes,
            'kpi_indefinidos': indefinidos_count,
            'kpi_obra_faena': obra_faena_count,
            'kpi_rol_privado': total_rol_privado,
            'kpi_finiquitados_periodo': finiquitos_periodo['total'],
            'kpi_finiquitados_recontratados': finiquitos_periodo['recontratados'],
            'kpi_total_general': total_vigentes,
            'kpi_historico': total_historico,
            'kpi_sin_contacto': sin_contacto,
            'dotacion': {'labels': dotacion_labels, 'values': dotacion_values},
            'contrataciones': {'labels': contrataciones_labels, 'values': contrataciones_values},
            'edad': {'labels': list(rangos.keys()), 'values': list(rangos.values())},
            'escolaridad': {
                'labels': [item['escolaridad'] for item in escolaridad_data],
                'values': [item['total'] for item in escolaridad_data],
            },
            'nacionalidad': {
                'labels': [item['nacionalidad'] for item in nacionalidad_data],
                'values': [item['total'] for item in nacionalidad_data],
            },
            'comuna': {
                'labels': [item['comuna'] for item in comuna_data],
                'values': [item['total'] for item in comuna_data],
            },
            'sexo': {
                'labels': [item['sexo'] for item in sexo_data],
                'values': [item['total'] for item in sexo_data],
            },
            'permanencia': {'labels': list(rangos_perm.keys()), 'values': list(rangos_perm.values())},
            'tipo_contrato': {
                'labels': [item['tipo_contrato'] for item in tipo_contrato_data],
                'values': [item['total'] for item in tipo_contrato_data],
            },
            'area': {
                'labels': [item['area'] for item in area_data],
                'values': [item['total'] for item in area_data],
            },
            'rotacion': rotacion,
        }
    )


@login_required
@group_required('RRHH_Dotacion')
def api_buscar(request):
    if not request.user.is_staff and not request.user.is_superuser:
        return JsonResponse({'error': '403'}, status=403)

    query = request.GET.get('q', '').strip()
    if len(query) < 3:
        return JsonResponse({'resultados': []})

    colaboradores = Colaborador.objects.con_bloqueo().filter(
        Q(rut__icontains=query)
        | Q(rut__in=rut_variantes(query))
        | Q(nombre_completo__icontains=query)
    )[:10]
    resultados = [
        {
            'rut': colaborador.rut_formateado,
            'nombre_completo': colaborador.nombre_completo,
            'cargo': colaborador.cargo,
            'perfil_cargo': str(colaborador.perfil_cargo) if colaborador.perfil_cargo else '',
            'centro_costo': colaborador.centro_costo,
            'estado': colaborador.estado_visible,
            'motivo_bloqueo': colaborador.motivo_bloqueo,
        }
        for colaborador in colaboradores
    ]
    return JsonResponse({'resultados': resultados})


@login_required
@group_required('RRHH_Dotacion')
def api_buscar_colaborador_por_rut(request):
    rut = request.GET.get('rut', '').strip()
    if not rut:
        return JsonResponse({'encontrado': False})

    colaborador = _buscar_colaborador_por_rut_flexible(rut)
    if not colaborador:
        return JsonResponse({'encontrado': False})

    return JsonResponse(
        {
            'encontrado': True,
            'rut': colaborador.rut_formateado,
            'nombre': colaborador.nombre_completo,
            'estado': colaborador.estado_visible,
            'cargo': colaborador.cargo or '',
            'area': colaborador.area or '',
            'perfil_cargo': str(colaborador.perfil_cargo) if colaborador.perfil_cargo else '',
            'motivo_bloqueo': colaborador.motivo_bloqueo or '',
        }
    )



@login_required
@group_required('RRHH_Dotacion')
def sincronizar_accesos_intranet(request):
    if request.method != 'POST':
        return redirect('dotacion_index')

    colaboradores = Colaborador.objects.vigentes()
    resumen = sync_access_users_for_colaboradores(colaboradores)
    errores = resumen.get('errors', 0)
    message_level = messages.WARNING if errores else messages.SUCCESS
    message_text = (
        'Sincronizacion de accesos completada. '
        f"Creados: {resumen['created']} | "
        f'Actualizados: {resumen["updated"]} | '
        f'Desactivados: {resumen["deactivated"]} | '
        f'Sin cambios: {resumen["unchanged"]} | '
        f'Omitidos: {resumen["skipped"]}'
    )
    if errores:
        message_text += f' | Errores: {errores}'
    messages.add_message(request, message_level, message_text)
    return _redirect_mantenedor_or_next(request)


@login_required
@group_required('RRHH_Dotacion')
def alternar_acceso_intranet_colaborador(request, rut):
    if request.method != 'POST':
        return redirect('dotacion_index')

    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    colaborador.acceso_intranet_habilitado = not colaborador.acceso_intranet_habilitado
    colaborador.save(update_fields=['acceso_intranet_habilitado', 'updated_at'])
    _, status = sync_access_user_for_colaborador(colaborador, include_status=True)

    estado = 'habilitado' if colaborador.acceso_intranet_habilitado else 'deshabilitado'
    messages.success(
        request,
        f'Ingreso a intranet {estado} para {colaborador.nombre_completo}. Estado de cuenta: {status}.',
    )
    return _redirect_mantenedor_or_next(request)


@login_required
@group_required('RRHH_Dotacion')
def carga_masiva_fotos_colaboradores(request):
    resultado = None

    if request.method == 'POST':
        archivos = request.FILES.getlist('fotos')
        archivo_zip = request.FILES.get('archivo_zip')
        hubo_error_validacion = False

        if not archivos and not archivo_zip:
            messages.error(request, 'Selecciona imagenes o un archivo ZIP para procesar la carga masiva.')
            return redirect('dotacion_colaborador_fotos_masiva')

        resultado = {
            'total_archivos': 0,
            'actualizados': 0,
            'omitidos_no_imagen': 0,
            'omitidos_rut_invalido': 0,
            'omitidos_sin_coincidencia': 0,
            'errores': 0,
            'detalles_rut_invalido': [],
            'detalles_sin_coincidencia': [],
            'detalles_errores': [],
        }

        for archivo in archivos:
            _procesar_archivo_foto_colaborador(archivo, archivo.name, resultado)

        if archivo_zip:
            if not archivo_zip.name.lower().endswith('.zip'):
                messages.error(request, 'El archivo comprimido debe tener extension .zip')
                hubo_error_validacion = True
            else:
                try:
                    with ZipFile(archivo_zip) as zip_ref:
                        for zip_info in zip_ref.infolist():
                            if zip_info.is_dir():
                                continue
                            entry_name = Path(zip_info.filename).name
                            if not entry_name:
                                continue
                            file_data = zip_ref.read(zip_info)
                            _procesar_archivo_foto_colaborador(
                                ContentFile(file_data, name=entry_name),
                                entry_name,
                                resultado,
                            )
                except BadZipFile:
                    messages.error(request, 'No fue posible abrir el ZIP. Verifica que el archivo no este danado.')
                    hubo_error_validacion = True

        if resultado['actualizados']:
            messages.success(
                request,
                f"Fotos actualizadas: {resultado['actualizados']} colaborador(es). El organigrama y directorio se sincronizan automaticamente.",
            )
        elif not hubo_error_validacion:
            messages.warning(request, 'No se actualizaron fotos. Revisa el formato de nombres y coincidencias por RUT.')

    return render(
        request,
        'dotacion/carga_fotos_masiva.html',
        {
            'resultado': resultado,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def crear_colaborador(request):
    if not tiene_permiso(request.user, 'dotacion.crear'):
        messages.error(request, "No tienes permiso para crear colaboradores.")
        return redirect('dotacion_index')

    if request.method == 'POST':
        form = ColaboradorForm(request.POST, request.FILES, usuario=request.user)
        if form.is_valid():
            colaborador = form.save()
            _sincronizar_colaborador_con_lista_bloqueados(colaborador, request.user)
            # La sincronización puede haber finiquitado la ficha; sin releer, el
            # alta de la cuenta de intranet decidiría con un estado ya viejo.
            colaborador.refresh_from_db()
            sync_access_user_for_colaborador(colaborador)
            messages.success(request, f'Colaborador {colaborador.nombre_completo} creado correctamente.')
            return redirect('dotacion_index')
        else:
            logger.warning("Error de validacion al crear colaborador: %s", form.errors)
            messages.error(request, 'No se pudo crear el colaborador. Revisa los campos marcados en rojo.')
    else:
        form = ColaboradorForm(usuario=request.user)

    return render(
        request,
        'dotacion/form_colaborador.html',
        {
            'form': form,
            'titulo': 'Nuevo colaborador',
            'subtitulo': 'Registro manual en dotacion.',
            'accion': 'Crear colaborador',
            'colaborador': None,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def ver_colaborador(request, rut):
    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    enriquecer_colaborador_desde_candidato(colaborador, guardar=True)

    form = ColaboradorForm(instance=colaborador, usuario=request.user)

    from reclutamiento.servicios import obtener_historial_laboral_completo
    historial_laboral = obtener_historial_laboral_completo(colaborador.rut)

    return render(
        request,
        'dotacion/form_colaborador.html',
        {
            'form': form,
            'titulo': 'Ficha de Colaborador',
            'subtitulo': colaborador.nombre_completo,
            'colaborador': colaborador,
            'historial_laboral': historial_laboral,
            'solo_lectura': True,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def editar_colaborador(request, rut):
    if not tiene_permiso(request.user, 'dotacion.editar'):
        messages.error(request, "No tienes permiso para editar colaboradores.")
        return redirect('dotacion_index')

    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    enriquecer_colaborador_desde_candidato(colaborador, guardar=True)

    if request.method == 'POST':
        form = ColaboradorForm(request.POST, request.FILES, instance=colaborador, usuario=request.user)
        if form.is_valid():
            colaborador = form.save()
            _sincronizar_colaborador_con_lista_bloqueados(colaborador, request.user)
            sync_access_user_for_colaborador(colaborador)
            messages.success(request, f'Colaborador {colaborador.nombre_completo} actualizado correctamente.')
            return redirect('dotacion_index')
        else:
            logger.warning("Error de validacion al editar colaborador %s: %s", colaborador.rut, form.errors)
            messages.error(request, 'No se pudieron guardar los cambios. Revisa los campos marcados en rojo.')
    else:
        form = ColaboradorForm(instance=colaborador, usuario=request.user)

    from reclutamiento.servicios import obtener_historial_laboral_completo
    historial_laboral = obtener_historial_laboral_completo(colaborador.rut)

    return render(
        request,
        'dotacion/form_colaborador.html',
        {
            'form': form,
            'titulo': 'Editar colaborador',
            'subtitulo': colaborador.nombre_completo,
            'accion': 'Guardar cambios',
            'colaborador': colaborador,
            'historial_laboral': historial_laboral,
            'solo_lectura': False,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def eliminar_colaborador(request, rut):
    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    if request.method != 'POST':
        return redirect('dotacion_index')

    nombre = colaborador.nombre_completo
    colaborador.delete()
    messages.success(request, f'Colaborador {nombre} eliminado correctamente.')
    return redirect('dotacion_index')


@login_required
@group_required('RRHH_Dotacion')
def finiquitar_colaborador(request, rut):
    """
    Finiquita individualmente a un colaborador, asignando fecha de término
    y registrando la transición de estado.
    """
    if not tiene_permiso(request.user, 'dotacion.finiquitar'):
        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('accept', '')
        if is_ajax:
            return JsonResponse({'status': 'error', 'error': 'No tienes permiso para finiquitar contratos.'}, status=403)
        messages.error(request, "No tienes permiso para finiquitar contratos.")
        return redirect('dotacion_index')

    if request.method != 'POST':
        return redirect('dotacion_index')

    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    fecha_termino_str = request.POST.get('fecha_termino') or request.POST.get('fecha_termino_contrato')
    motivo = (request.POST.get('motivo') or request.POST.get('motivo_finiquito') or 'Finiquito de contrato desde mantenedor').strip()

    fecha_termino = None
    if fecha_termino_str:
        try:
            fecha_termino = datetime.strptime(fecha_termino_str, '%Y-%m-%d').date()
        except ValueError:
            fecha_termino = date.today()
    else:
        fecha_termino = date.today()

    estado_anterior = colaborador.estado
    colaborador.estado = Colaborador.Estado.FINIQUITADO
    colaborador.fecha_termino_contrato = fecha_termino
    colaborador.save(update_fields=['estado', 'fecha_termino_contrato', 'updated_at'])

    if estado_anterior != Colaborador.Estado.FINIQUITADO:
        colaborador.registrar_transicion_estado(estado_anterior, motivo, usuario=request.user)

    sync_access_user_for_colaborador(colaborador)

    es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
    if es_ajax:
        return JsonResponse({
            'success': True,
            'mensaje': f'Colaborador {colaborador.nombre_completo} ha sido finiquitado con fecha {fecha_termino.strftime("%d/%m/%Y")}.',
            'rut': colaborador.rut,
            'estado': colaborador.estado,
        })

    messages.success(request, f'Colaborador {colaborador.nombre_completo} ha sido finiquitado correctamente.')
    return _redirect_mantenedor_or_next(request)


@login_required
@group_required('RRHH_Dotacion')
def reactivar_colaborador(request, rut):
    """
    Reactiva a un colaborador finiquitado de regreso al estado VIGENTE.
    """
    if request.method != 'POST':
        return redirect('dotacion_index')

    colaborador = get_object_or_404(Colaborador, rut__in=rut_variantes(rut))
    estado_anterior = colaborador.estado

    colaborador.estado = Colaborador.Estado.VIGENTE
    colaborador.bloqueado = False
    colaborador.motivo_bloqueo = ''
    if colaborador.fecha_termino_contrato and colaborador.fecha_termino_contrato <= date.today():
        colaborador.fecha_termino_contrato = None
    colaborador.save(update_fields=['estado', 'bloqueado', 'motivo_bloqueo', 'fecha_termino_contrato', 'updated_at'])

    _desactivar_persona_bloqueada(colaborador.rut, request.user, 'Reactivado a vigente desde mantenedor')

    if estado_anterior != Colaborador.Estado.VIGENTE:
        colaborador.registrar_transicion_estado(estado_anterior, 'Reactivación de contrato a Vigente', usuario=request.user)

    sync_access_user_for_colaborador(colaborador)

    es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
    if es_ajax:
        return JsonResponse({
            'success': True,
            'mensaje': f'Colaborador {colaborador.nombre_completo} ha sido reactivado al estado Vigente.',
            'rut': colaborador.rut,
            'estado': colaborador.estado,
        })

    messages.success(request, f'Colaborador {colaborador.nombre_completo} reactivado a Vigente correctamente.')
    return _redirect_mantenedor_or_next(request)


@login_required
@group_required('RRHH_Dotacion')
@login_required
@group_required('RRHH_Dotacion')
def modificacion_masiva_colaboradores(request):
    """
    Vista AJAX y POST para aplicar modificaciones masivas de condiciones laborales
    (Faena, Turno, Área, Sección, Centro de Costo, Cargo, Supervisor, Tipo Contrato, Fechas)
    a uno o más colaboradores seleccionados, registrando trazabilidad y Anexos.
    """
    if request.method != 'POST':
        return redirect('dotacion_index')

    if not tiene_permiso(request.user, 'dotacion.editar'):
        msg_perm = 'No tienes permiso para modificar colaboradores.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '') or request.content_type == 'application/json':
            return JsonResponse({'success': False, 'error': msg_perm}, status=403)
        messages.error(request, msg_perm)
        return redirect('dotacion_index')

    import json
    if request.content_type == 'application/json':
        try:
            body = json.loads(request.body.decode('utf-8'))
        except Exception:
            body = {}
        ruts = body.get('ruts', [])
        datos_modificacion = body.get('datos_modificacion', {})
        fecha_aplicacion = body.get('fecha_aplicacion')
        motivo = body.get('motivo', '')
        genera_anexo = body.get('genera_anexo', True)
    else:
        ruts = request.POST.getlist('ruts') or request.POST.get('ruts', '').split(',')
        datos_modificacion = {}
        campos_permitidos = [
            'faena_id', 'nueva_faena_nombre', 'turno', 'area', 'seccion',
            'centro_costo', 'cargo', 'supervisor_nombre', 'supervisor_rut',
            'tipo_contrato', 'fecha_termino_contrato', 'fecha_renovacion_contrato',
            'temporada_id'
        ]
        for campo in campos_permitidos:
            if campo in request.POST and request.POST.get(campo) != '':
                datos_modificacion[campo] = request.POST.get(campo)

        fecha_aplicacion = request.POST.get('fecha_aplicacion')
        motivo = request.POST.get('motivo', '')
        genera_anexo = request.POST.get('genera_anexo') not in ('0', 'false', 'False', None)

    ruts = [r.strip() for r in ruts if r and r.strip()]
    if not ruts:
        return JsonResponse({'success': False, 'error': 'No se seleccionaron colaboradores.'}, status=400)

    if not datos_modificacion:
        return JsonResponse({'success': False, 'error': 'Debes especificar al menos un concepto a modificar.'}, status=400)

    resultado = aplicar_modificacion_masiva_colaboradores(
        ruts=ruts,
        datos_modificacion=datos_modificacion,
        usuario=request.user,
        fecha_aplicacion=fecha_aplicacion,
        motivo=motivo,
        genera_anexo=genera_anexo,
    )

    es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '') or request.content_type == 'application/json'
    if es_ajax:
        return JsonResponse(resultado, status=200 if resultado['success'] else 400)

    if resultado['success']:
        messages.success(request, resultado['mensaje'])
    else:
        messages.error(request, resultado['mensaje'])
    return _redirect_mantenedor_or_next(request)


def _resolver_colaboradores_solicitados(ruts):
    """
    Resuelve cada RUT pedido a su ficha, tolerando formatos distintos
    (con o sin puntos). Devuelve [(rut_pedido, colaborador_o_None)] en el
    mismo orden, sin repetir fichas.
    """
    resultado = []
    vistos = set()
    for rut in ruts:
        colaborador = (
            Colaborador.objects.filter(rut__in=rut_variantes(rut) or [rut])
            .order_by('created_at')
            .first()
        )
        if colaborador is not None:
            if colaborador.pk in vistos:
                continue
            vistos.add(colaborador.pk)
        resultado.append((rut, colaborador))
    return resultado


def _fila_reporte_masivo(rut, colaborador, resultado, antes='', despues='', detalle=''):
    """Fila del reporte por persona. Nombres y apellidos van en columnas separadas."""
    return {
        'rut': colaborador.rut if colaborador else rut,
        'nombres': (colaborador.nombres or '') if colaborador else '',
        'apellido_paterno': (colaborador.primer_apellido or '') if colaborador else '',
        'apellido_materno': (colaborador.segundo_apellido or '') if colaborador else '',
        'nombre_completo': (colaborador.nombre_completo or '') if colaborador else '',
        'antes': antes,
        'despues': despues,
        'resultado': resultado,
        'detalle': detalle,
    }


def _resumen_reporte_masivo(detalle):
    resumen = {'ok': 0, 'sin_cambios': 0, 'no_encontrados': 0, 'errores': 0}
    claves = {'OK': 'ok', 'SIN CAMBIOS': 'sin_cambios', 'NO ENCONTRADO': 'no_encontrados', 'ERROR': 'errores'}
    for fila in detalle:
        resumen[claves.get(fila['resultado'], 'errores')] += 1
    resumen['total'] = len(detalle)
    return resumen


def _fecha_texto(valor):
    return valor.strftime('%d-%m-%Y') if valor else ''


@login_required
@group_required('RRHH_Dotacion')
def resolver_ruts_seleccion(request):
    """
    Recibe una lista de RUTs pegados (JSON {'ruts': [...]}) y devuelve cuales
    existen en Dotacion, para agregarlos a la seleccion masiva del mantenedor.
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Metodo no permitido.'}, status=405)
    try:
        body = json.loads(request.body.decode('utf-8'))
    except Exception:
        body = {}
    ruts = [str(r).strip() for r in body.get('ruts', []) if str(r).strip()][:2000]
    encontrados, no_encontrados = [], []
    for rut, colaborador in _resolver_colaboradores_solicitados(ruts):
        if colaborador is None:
            no_encontrados.append(rut)
        else:
            encontrados.append({
                'rut': colaborador.rut,
                'nombre': colaborador.nombre_completo or '',
                'estado': colaborador.estado,
            })
    return JsonResponse({'success': True, 'encontrados': encontrados, 'no_encontrados': no_encontrados})


@login_required
@group_required('RRHH_Dotacion')
def accion_masiva_colaboradores(request):
    """
    Ejecuta acciones masivas sobre una selección de colaboradores:
    - finiquitar
    - reactivar
    - intranet_activar
    - intranet_desactivar
    - bloquear
    - eliminar
    - anular_contratacion

    Responde con un reporte por RUT ('detalle'), verificado contra la base de
    datos despues de guardar, para confirmar que cada ficha quedo como se pidio.
    """
    if request.method != 'POST':
        return redirect('dotacion_index')

    if request.content_type == 'application/json':
        try:
            body_data = json.loads(request.body.decode('utf-8'))
        except Exception:
            body_data = {}
        ruts = body_data.get('ruts', [])
        accion = body_data.get('accion', '')
        fecha_termino_str = body_data.get('fecha_termino', '')
        motivo = body_data.get('motivo', '')
    else:
        ruts = request.POST.getlist('ruts') or request.POST.get('ruts', '').split(',')
        accion = request.POST.get('accion', '')
        fecha_termino_str = request.POST.get('fecha_termino', '')
        motivo = request.POST.get('motivo', '')

    ruts = [r.strip() for r in ruts if r and r.strip()]
    if not ruts:
        return JsonResponse({'success': False, 'error': 'No se seleccionaron colaboradores.'}, status=400)

    acciones_validas = {'finiquitar', 'reactivar', 'intranet_activar', 'intranet_desactivar', 'bloquear', 'eliminar', 'anular_contratacion'}
    if accion not in acciones_validas:
        return JsonResponse({'success': False, 'error': f'Acción "{accion}" no reconocida.'}, status=400)

    hoy = date.today()
    fecha_termino = hoy
    if accion == 'finiquitar' and fecha_termino_str:
        try:
            fecha_termino = datetime.strptime(fecha_termino_str, '%Y-%m-%d').date()
        except ValueError:
            return JsonResponse({'success': False, 'error': 'La fecha de término no es válida.'}, status=400)
    motivo_finiquito = (motivo or 'Finiquito masivo desde mantenedor').strip()
    motivo_bloqueo = (motivo or 'Bloqueado masivamente desde mantenedor').strip()

    detalle = []
    for rut, c in _resolver_colaboradores_solicitados(ruts):
        if c is None:
            detalle.append(_fila_reporte_masivo(rut, None, 'NO ENCONTRADO', detalle='No existe una ficha con este RUT.'))
            continue
        try:
            if accion == 'finiquitar':
                antes = f'{c.estado} {_fecha_texto(c.fecha_termino_contrato)}'.strip()
                if c.estado == Colaborador.Estado.FINIQUITADO and c.fecha_termino_contrato == fecha_termino:
                    detalle.append(_fila_reporte_masivo(rut, c, 'SIN CAMBIOS', antes, antes, 'Ya estaba finiquitado con esa fecha.'))
                    continue
                estado_anterior = c.estado
                with transaction.atomic():
                    c.estado = Colaborador.Estado.FINIQUITADO
                    c.fecha_termino_contrato = fecha_termino
                    c.save(update_fields=['estado', 'fecha_termino_contrato', 'updated_at'])
                    if estado_anterior != Colaborador.Estado.FINIQUITADO:
                        c.registrar_transicion_estado(estado_anterior, motivo_finiquito, usuario=request.user)
                sync_access_user_for_colaborador(c)
                c.refresh_from_db()
                despues = f'{c.estado} {_fecha_texto(c.fecha_termino_contrato)}'.strip()
                ok = c.estado == Colaborador.Estado.FINIQUITADO and c.fecha_termino_contrato == fecha_termino
                nota = motivo_finiquito
                if estado_anterior == Colaborador.Estado.FINIQUITADO:
                    nota = 'Ya estaba finiquitado: se actualizó la fecha de término.'
                detalle.append(_fila_reporte_masivo(rut, c, 'OK' if ok else 'ERROR', antes, despues, nota if ok else 'La ficha no quedó finiquitada.'))

            elif accion == 'reactivar':
                antes = c.estado + (' (bloqueado)' if c.bloqueado else '')
                if c.estado == Colaborador.Estado.VIGENTE and not c.bloqueado:
                    detalle.append(_fila_reporte_masivo(rut, c, 'SIN CAMBIOS', antes, antes, 'Ya estaba vigente.'))
                    continue
                estado_anterior = c.estado
                with transaction.atomic():
                    c.estado = Colaborador.Estado.VIGENTE
                    c.bloqueado = False
                    c.motivo_bloqueo = ''
                    if c.fecha_termino_contrato and c.fecha_termino_contrato <= hoy:
                        c.fecha_termino_contrato = None
                    c.save(update_fields=['estado', 'bloqueado', 'motivo_bloqueo', 'fecha_termino_contrato', 'updated_at'])
                    _desactivar_persona_bloqueada(c.rut, request.user, 'Reactivado a vigente masivo')
                    if estado_anterior != Colaborador.Estado.VIGENTE:
                        c.registrar_transicion_estado(estado_anterior, 'Reactivación a Vigente masiva', usuario=request.user)
                sync_access_user_for_colaborador(c)
                c.refresh_from_db()
                ok = c.estado == Colaborador.Estado.VIGENTE and not c.bloqueado
                detalle.append(_fila_reporte_masivo(rut, c, 'OK' if ok else 'ERROR', antes, c.estado, '' if ok else 'La ficha no quedó vigente.'))

            elif accion in ('intranet_activar', 'intranet_desactivar'):
                valor = accion == 'intranet_activar'
                antes = 'HABILITADO' if c.acceso_intranet_habilitado else 'DESHABILITADO'
                if c.acceso_intranet_habilitado == valor:
                    detalle.append(_fila_reporte_masivo(rut, c, 'SIN CAMBIOS', antes, antes))
                    continue
                c.acceso_intranet_habilitado = valor
                c.save(update_fields=['acceso_intranet_habilitado', 'updated_at'])
                sync_access_user_for_colaborador(c)
                c.refresh_from_db()
                despues = 'HABILITADO' if c.acceso_intranet_habilitado else 'DESHABILITADO'
                detalle.append(_fila_reporte_masivo(rut, c, 'OK' if c.acceso_intranet_habilitado == valor else 'ERROR', antes, despues))

            elif accion == 'bloquear':
                antes = c.estado + (' (bloqueado)' if c.bloqueado else '')
                with transaction.atomic():
                    c.marcar_no_recomendable(motivo_bloqueo, usuario=request.user, guardar=True)
                    _activar_persona_bloqueada(c.rut, c.nombre_completo, motivo_bloqueo, request.user)
                sync_access_user_for_colaborador(c)
                c.refresh_from_db()
                despues = c.estado + (' (bloqueado)' if c.bloqueado else '')
                detalle.append(_fila_reporte_masivo(rut, c, 'OK' if c.bloqueado else 'ERROR', antes, despues, motivo_bloqueo))

            elif accion == 'anular_contratacion':
                from reclutamiento.servicios import anular_contratacion
                antes = f'{c.estado} desde {_fecha_texto(c.fecha_ingreso)}'.strip()
                pk = c.pk
                try:
                    anular_contratacion(c, usuario=request.user, motivo=motivo)
                except ValueError as exc:
                    detalle.append(_fila_reporte_masivo(rut, c, 'SIN CAMBIOS', antes, antes, str(exc)))
                    continue
                anulado = not Colaborador.objects.filter(pk=pk).exists()
                c.rut = pk  # delete() deja la llave en None; el reporte necesita el RUT
                detalle.append(_fila_reporte_masivo(
                    rut, c, 'OK' if anulado else 'ERROR', antes,
                    'POSTULANTE (ficha eliminada)' if anulado else antes,
                    'Contratación anulada.' if anulado else 'La ficha no se pudo eliminar.',
                ))

            elif accion == 'eliminar':
                antes = c.estado
                pk = c.pk
                # Transaccion por ficha: una referencia protegida no debe abortar
                # el resto de la seleccion ni dejar la respuesta en error 500.
                with transaction.atomic():
                    c.delete()
                eliminado = not Colaborador.objects.filter(pk=pk).exists()
                c.rut = pk  # delete() deja la llave en None; el reporte necesita el RUT
                detalle.append(_fila_reporte_masivo(rut, c, 'OK' if eliminado else 'ERROR', antes, 'ELIMINADO' if eliminado else antes))
        except Exception as exc:
            logger.warning('Accion masiva %s fallo para RUT %s: %s', accion, rut, exc)
            motivo_error = 'Tiene registros dependientes y no se puede eliminar.' if accion == 'eliminar' else str(exc)
            detalle.append(_fila_reporte_masivo(rut, c, 'ERROR', detalle=motivo_error))

    resumen = _resumen_reporte_masivo(detalle)
    procesados = resumen['ok']
    verbos = {
        'finiquitar': f'finiquitados con fecha {fecha_termino.strftime("%d/%m/%Y")}',
        'reactivar': 'reactivados a Vigente',
        'intranet_activar': 'con acceso a intranet habilitado',
        'intranet_desactivar': 'con acceso a intranet deshabilitado',
        'bloquear': 'bloqueados como No Recomendables',
        'eliminar': 'eliminados',
        'anular_contratacion': 'con contratación anulada',
    }
    msg = f'{procesados} de {resumen["total"]} colaborador(es) {verbos[accion]}.'

    es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '') or request.content_type == 'application/json'
    if es_ajax:
        exito = procesados > 0 or resumen['sin_cambios'] > 0
        return JsonResponse(
            {
                'success': exito,
                'procesados': procesados,
                'mensaje': msg,
                'error': '' if exito else msg,
                'accion': accion,
                'resumen': resumen,
                'detalle': detalle,
            },
            status=200 if exito else 400,
        )

    messages.success(request, msg)
    return _redirect_mantenedor_or_next(request)


@login_required
@group_required('RRHH_Dotacion')
def mantenedor_perfiles(request):
    query = request.GET.get('q', '').strip()
    activo = request.GET.get('activo', '1').strip()
    catalogos = _obtener_catalogos_perfiles()

    perfiles = (
        PerfilCargo.objects.annotate(total_vinculados=Count('colaboradores'))
        .select_related('jefatura_colaborador', 'cargo_estandar')
        .prefetch_related('colaboradores_a_cargo')
        .order_by('nombre_cargo', 'gerencia', 'area')
    )

    if query:
        perfiles = perfiles.filter(
            Q(nombre_cargo__icontains=query)
            | Q(cargo_estandar__nombre__icontains=query)
            | Q(gerencia__icontains=query)
            | Q(area__icontains=query)
            | Q(depende_de__icontains=query)
            | Q(jefatura_colaborador__nombre_completo__icontains=query)
        )

    if activo in {'1', '0'}:
        perfiles = perfiles.filter(activo=activo == '1')

    paginator = Paginator(perfiles, 20)
    page = request.GET.get('page', 1)
    perfiles_page = paginator.get_page(page)

    return render(
        request,
        'dotacion/mantenedor_perfiles.html',
        {
            'perfiles': perfiles_page,
            'q': query,
            'activo': activo,
            'total_filtrado': perfiles.count(),
            'total_general': PerfilCargo.objects.count(),
            'catalogos': catalogos,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def crear_perfil_cargo(request):
    perfil = PerfilCargo()
    catalogos = _obtener_catalogos_perfiles()
    cargo_id = request.GET.get('cargo_id')

    if request.method == 'POST':
        form = PerfilCargoForm(request.POST, instance=perfil, catalogos=catalogos)
        formsets = construir_perfil_formsets(data=request.POST, instance=perfil, catalogos=catalogos)
        if form.is_valid() and _formsets_perfil_validos(formsets):
            perfil = form.save()
            _guardar_formsets_perfil(perfil, formsets)
            messages.success(request, f'Perfil {perfil.nombre_cargo} creado correctamente.')
            return redirect('dotacion_perfiles')
    else:
        initial_data = {'activo': True}
        if cargo_id:
            cargo_obj = CargoEstandar.objects.filter(pk=cargo_id).select_related('seccion', 'seccion__gerencia').first()
            if cargo_obj:
                initial_data['cargo_estandar'] = cargo_obj.pk
                initial_data['nombre_cargo'] = cargo_obj.nombre
                if cargo_obj.seccion:
                    initial_data['area'] = cargo_obj.seccion.nombre
                    if cargo_obj.seccion.gerencia:
                        initial_data['gerencia'] = cargo_obj.seccion.gerencia.nombre

        form = PerfilCargoForm(instance=perfil, initial=initial_data, catalogos=catalogos)
        formsets = construir_perfil_formsets(instance=perfil, catalogos=catalogos)

    return render(
        request,
        'dotacion/form_perfil_cargo.html',
        {
            'form': form,
            'formsets': formsets,
            'catalogos': catalogos,
            'titulo': 'Nuevo perfil de cargo',
            'subtitulo': 'Registro manual del descriptor completo para futuras evaluaciones.',
            'accion': 'Crear perfil',
            'perfil': None,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def editar_perfil_cargo(request, pk):
    perfil = get_object_or_404(PerfilCargo, pk=pk)
    catalogos = _obtener_catalogos_perfiles()

    if request.method == 'POST':
        form = PerfilCargoForm(request.POST, instance=perfil, catalogos=catalogos)
        formsets = construir_perfil_formsets(data=request.POST, instance=perfil, catalogos=catalogos)
        if form.is_valid() and _formsets_perfil_validos(formsets):
            perfil = form.save()
            _guardar_formsets_perfil(perfil, formsets)
            messages.success(request, f'Perfil {perfil.nombre_cargo} actualizado correctamente.')
            return redirect('dotacion_perfiles')
    else:
        form = PerfilCargoForm(instance=perfil, catalogos=catalogos)
        formsets = construir_perfil_formsets(instance=perfil, catalogos=catalogos)

    return render(
        request,
        'dotacion/form_perfil_cargo.html',
        {
            'form': form,
            'formsets': formsets,
            'catalogos': catalogos,
            'titulo': 'Editar perfil de cargo',
            'subtitulo': str(perfil),
            'accion': 'Guardar cambios',
            'perfil': perfil,
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def alternar_estado_perfil_cargo(request, pk):
    if request.method != 'POST':
        return redirect('dotacion_perfiles')

    perfil = get_object_or_404(PerfilCargo, pk=pk)
    perfil.activo = not perfil.activo
    perfil.save(update_fields=['activo', 'updated_at'])

    accion = 'reactivado' if perfil.activo else 'archivado'
    messages.success(request, f'Perfil {perfil.nombre_cargo} {accion} correctamente.')
    return redirect('dotacion_perfiles')


@login_required
@group_required('RRHH_Dotacion')
@require_POST
def accion_masiva_perfiles_cargo(request):
    """
    Ejecuta acciones masivas (archivar, reactivar, toggle) sobre perfiles de cargo.
    """
    if request.content_type == 'application/json':
        try:
            body = json.loads(request.body)
            ids = [int(x) for x in body.get('ids', []) if str(x).isdigit()]
            accion = body.get('accion', 'toggle')
        except Exception:
            ids = []
            accion = 'toggle'
    else:
        ids_raw = request.POST.getlist('ids') or request.POST.get('ids', '').split(',')
        ids = [int(x.strip()) for x in ids_raw if str(x).strip().isdigit()]
        accion = request.POST.get('accion', 'toggle')

    if not ids:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'message': 'No se seleccionaron perfiles.'}, status=400)
        messages.warning(request, 'No se seleccionaron perfiles.')
        return redirect('dotacion_perfiles')

    qs = PerfilCargo.objects.filter(id__in=ids)
    count = qs.count()
    if accion in ('archivar', 'reactivar'):
        nuevo_estado = accion == 'reactivar'
        for p in qs:
            p.activo = nuevo_estado
            p.save(update_fields=['activo', 'updated_at'])
        verbo = 'reactivaron' if nuevo_estado else 'archivaron'
        msg = f'Se {verbo} {count} perfiles de cargo.'
    else:  # toggle
        for p in qs:
            p.activo = not p.activo
            p.save(update_fields=['activo', 'updated_at'])
        msg = f'Se cambió el estado de {count} perfiles de cargo.'

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'status': 'success', 'message': msg})
    messages.success(request, msg)
    return redirect('dotacion_perfiles')


@login_required
@group_required('RRHH_Dotacion', 'Ver_Lista_Bloqueados')
def lista_bloqueados(request):
    if request.method == 'POST':
        rut = request.POST.get('rut', '').strip()
        nombre = request.POST.get('nombre', '').strip().upper()
        responsable_solicitud = request.POST.get('responsable_solicitud', '').strip().upper()
        motivo = request.POST.get('motivo', '').strip().upper()
        foto = request.FILES.get('foto')
        imagenes_respaldo = request.FILES.getlist('imagenes_respaldo')

        # Rigurosidad: Responsable de la solicitud y motivo son estrictamente obligatorios
        if not rut or not nombre or not motivo or not responsable_solicitud:
            messages.error(request, 'Todos los campos obligatorios deben completarse: RUT, Nombre Completo, Responsable de la Solicitud y Motivo.')
            return redirect('dotacion_bloqueados')

        persona = _activar_persona_bloqueada(
            rut, nombre, motivo, request.user,
            foto=foto,
            responsable_solicitud=responsable_solicitud,
            imagenes_respaldo=imagenes_respaldo
        )
        if not persona:
            messages.error(request, 'RUT inválido o no procesable. Revisa el formato ingresado.')
            return redirect('dotacion_bloqueados')

        cant_imgs = len(imagenes_respaldo) if imagenes_respaldo else 0
        img_str = f" y {cant_imgs} imagen(es) de respaldo" if cant_imgs > 0 else ""
        messages.success(request, f'{nombre} agregado a la lista de bloqueados (Solicitado por: {responsable_solicitud}){img_str}. Sincronizado con Dotación y Reclutamiento.')
        return redirect('dotacion_bloqueados')

    rut_query = request.GET.get('rut', '').strip()
    query = request.GET.get('q', '').strip()
    queryset = PersonaBloqueada.objects.filter(activo=True).select_related('bloqueado_por').prefetch_related('adjuntos').order_by('-fecha_bloqueo')

    # Búsqueda exclusiva por RUT
    if rut_query:
        rut_limpio = "".join(c for c in rut_query if c.isalnum()).upper()
        queryset = queryset.filter(
            Q(rut__icontains=rut_query)
            | Q(rut__icontains=rut_limpio)
            | Q(rut__in=rut_variantes(rut_query))
        )

    # Búsqueda exclusiva por Texto (Nombre o Motivo con soporte multipalabra y relevancia aproximada)
    if query:
        reemplazos = (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"), ("Ü", "U"))
        query_norm = query.upper()
        for a, b in reemplazos:
            query_norm = query_norm.replace(a, b)

        palabras = [p for p in query_norm.split() if p]

        if palabras:
            condicion_total = Q()
            score_cases = []
            for palabra in palabras:
                cond_palabra = (
                    Q(nombre_completo__icontains=palabra)
                    | Q(motivo__icontains=palabra)
                )
                condicion_total |= cond_palabra
                score_cases.append(
                    Case(
                        When(cond_palabra, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                )

            score_expr = score_cases[0]
            for expr in score_cases[1:]:
                score_expr = score_expr + expr

            queryset = (
                queryset.filter(condicion_total)
                .annotate(relevancia=score_expr)
                .order_by('-relevancia', '-fecha_bloqueo', 'nombre_completo')
            )
        else:
            queryset = queryset.filter(
                Q(nombre_completo__icontains=query)
                | Q(motivo__icontains=query)
            )

    paginator = Paginator(queryset, 20)
    page = request.GET.get('page', 1)
    bloqueados = paginator.get_page(page)

    return render(
        request,
        'dotacion/lista_bloqueados.html',
        {
            'bloqueados': bloqueados,
            'rut': rut_query,
            'q': query,
            'total': PersonaBloqueada.objects.filter(activo=True).count(),
        },
    )


@login_required
@group_required('RRHH_Dotacion')
def desbloquear_persona(request, pk):
    persona = get_object_or_404(PersonaBloqueada, pk=pk)
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        return JsonResponse({'ok': False, 'error': 'El motivo del desbloqueo es estrictamente obligatorio.'}, status=400)
    _desactivar_persona_bloqueada(persona.rut, request.user, motivo=motivo)

    return JsonResponse({'ok': True, 'nombre': persona.nombre_completo, 'mensaje': f'{persona.nombre_completo} ha sido desbloqueado con éxito.'})


@login_required
@group_required('RRHH_Dotacion')
def descargar_plantilla_bloqueados(request):
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bloqueados"

    headers = ['RUT', 'NOMBRE_COMPLETO', 'RESPONSABLE_SOLICITUD', 'MOTIVO']
    header_fill = PatternFill(start_color='C0392B', end_color='C0392B', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center')
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 28

    ejemplos = [
        ['12.345.678-9', 'GARCIA LOPEZ JUAN', 'RODRIGO MORALES (SUPERVISOR)', 'Conducta inapropiada en instalaciones'],
        ['9.876.543-2', 'PEREZ SOTO MARIA', 'CARLOS REYES (JEFE CUADRILLA)', 'Incumplimiento grave reiterado'],
    ]
    for row in ejemplos:
        ws.append(row)

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=plantilla_bloqueados.xlsx'
    wb.save(response)
    return response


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
            from reclutamiento.models import Temporada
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
    from reclutamiento.pdf_ficha import generar_pdf_fichas_contratacion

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
    from reclutamiento.pdf_ficha import generar_pdf_fichas_contratacion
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
def exportar_bloqueados_xlsx(request):
    if not request.user.is_staff:
        messages.error(request, 'Solo los administradores pueden exportar la lista de bloqueados.')
        return redirect('dotacion_index')

    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    rut_query = request.GET.get('rut', '').strip()
    query = request.GET.get('q', '').strip()
    queryset = PersonaBloqueada.objects.filter(activo=True).select_related('bloqueado_por')

    if rut_query:
        rut_limpio = "".join(c for c in rut_query if c.isalnum()).upper()
        queryset = queryset.filter(
            Q(rut__icontains=rut_query)
            | Q(rut__icontains=rut_limpio)
            | Q(rut__in=rut_variantes(rut_query))
        )

    if query:
        reemplazos = (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"), ("Ü", "U"))
        query_norm = query.upper()
        for a, b in reemplazos:
            query_norm = query_norm.replace(a, b)

        palabras = [p for p in query_norm.split() if p]

        if palabras:
            condicion_total = Q()
            score_cases = []
            for palabra in palabras:
                cond_palabra = (
                    Q(nombre_completo__icontains=palabra)
                    | Q(motivo__icontains=palabra)
                )
                condicion_total |= cond_palabra
                score_cases.append(
                    Case(
                        When(cond_palabra, then=1),
                        default=0,
                        output_field=IntegerField(),
                    )
                )

            score_expr = score_cases[0]
            for expr in score_cases[1:]:
                score_expr = score_expr + expr

            queryset = (
                queryset.filter(condicion_total)
                .annotate(relevancia=score_expr)
                .order_by('-relevancia', '-fecha_bloqueo', 'nombre_completo')
            )
        else:
            queryset = queryset.filter(
                Q(nombre_completo__icontains=query)
                | Q(motivo__icontains=query)
            )

    registros = list(queryset)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bloqueados"

    headers = ['RUT', 'NOMBRE_COMPLETO', 'RESPONSABLE_SOLICITUD', 'MOTIVO', 'FECHA_BLOQUEO', 'BLOQUEADO_POR']
    header_fill = PatternFill(start_color='C0392B', end_color='C0392B', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for row_idx, persona in enumerate(registros, start=2):
        bloqueado_por = ''
        if persona.bloqueado_por:
            nombre_usuario = persona.bloqueado_por.get_full_name().strip()
            bloqueado_por = nombre_usuario or persona.bloqueado_por.username

        ws.cell(row=row_idx, column=1, value=persona.rut_formateado)
        ws.cell(row=row_idx, column=2, value=persona.nombre_completo)
        ws.cell(row=row_idx, column=3, value=persona.responsable_solicitud or '—')
        ws.cell(row=row_idx, column=4, value=persona.motivo)
        ws.cell(row=row_idx, column=5, value=persona.fecha_bloqueo)
        ws.cell(row=row_idx, column=6, value=bloqueado_por)

    total_rows = max(len(registros), 1) + 1
    ws.auto_filter.ref = f"A1:F{total_rows}"
    ws.freeze_panes = "A2"

    for row_idx in range(2, len(registros) + 2):
        ws.cell(row=row_idx, column=4).number_format = 'DD/MM/YYYY'

    for col_idx, header in enumerate(headers, start=1):
        letter = get_column_letter(col_idx)
        max_len = len(header)
        for row_idx in range(2, len(registros) + 2):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))
        ws.column_dimensions[letter].width = min(max(max_len + 2, 14), 60)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f'bloqueados_{timestamp}.xlsx'
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename={filename}'
    wb.save(response)
    return response


@login_required
@group_required('RRHH_Dotacion')
def carga_masiva_bloqueados(request):
    if request.method != 'POST':
        return redirect('dotacion_bloqueados')

    archivo = request.FILES.get('archivo_masivo')
    if not archivo:
        messages.error(request, 'No se recibio ningun archivo.')
        return redirect('dotacion_bloqueados')

    try:
        wb = openpyxl.load_workbook(archivo, read_only=True, data_only=True)
        ws = wb.active
        creados = 0
        omitidos = 0
        errores = []

        for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not any(row):
                continue

            rut = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ''
            nombre = str(row[1]).strip().upper() if len(row) > 1 and row[1] is not None else ''

            # Soporte inteligente para 4 columnas (RUT, NOMBRE, RESPONSABLE, MOTIVO)
            # o 3 columnas legado (RUT, NOMBRE, MOTIVO)
            if len(row) >= 4 and row[3] is not None and str(row[3]).strip():
                responsable = str(row[2]).strip().upper() if row[2] is not None else 'CARGA MASIVA'
                motivo = str(row[3]).strip().upper()
            else:
                responsable = 'CARGA MASIVA'
                motivo = str(row[2]).strip().upper() if len(row) > 2 and row[2] is not None else ''

            if not rut or not nombre or not motivo:
                omitidos += 1
                if len(errores) < 10:
                    errores.append(
                        f"Fila {row_num}: rut='{rut}' | nombre='{nombre[:20]}' | motivo='{motivo[:20]}'"
                    )
                continue

            rut_formateado = formatear_rut(rut, validar=True)
            if not rut_formateado:
                errores.append(f"Fila {row_num}: RUT no procesable -> '{rut}'")
                omitidos += 1
                continue

            _activar_persona_bloqueada(rut_formateado, nombre, motivo, request.user, responsable_solicitud=responsable)
            creados += 1

        wb.close()
        messages.success(request, f'Registrados: {creados} | Omitidos: {omitidos}')
        if errores:
            messages.warning(request, 'Primeras omisiones detectadas:')
            for err in errores:
                messages.warning(request, err)

    except Exception as exc:
        return redirect('dotacion_bloqueados')


from django.contrib.auth.decorators import user_passes_test

@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.ver_auditoria') or tiene_permiso(u, 'auditoria.ver')), login_url='login')
def auditoria_dotacion(request):
    qs = request.META.get('QUERY_STRING', '')
    url = redirect('configuracion_auditoria').url
    if qs:
        url = f"{url}?{qs}"
    return redirect(url)


@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.administrar_permisos') or tiene_permiso(u, 'auditoria.administrar_permisos')), login_url='login')
def gestionar_permisos_usuario(request, user_id):
    """
    Endpoint para consultar (GET) y actualizar (POST) la configuración de permisos
    de un usuario específico, conmutando entre Rol Estándar y Permisos Granulares.
    """
    from django.contrib.auth.models import User, Group
    from core.permissions import (
        obtener_permisos_usuario,
        obtener_matriz_permisos_organizada,
        actualizar_permisos_usuario,
    )

    target_user = get_object_or_404(User, pk=user_id)

    if request.method == 'GET':
        perfil = getattr(target_user, 'security_profile', None)
        es_personalizado = bool(perfil and getattr(perfil, 'usar_permisos_personalizados', False))
        grupos_usuario = list(target_user.groups.values_list('name', flat=True))
        matriz = obtener_matriz_permisos_organizada(target_user)
        permisos_usuario = obtener_permisos_usuario(target_user)

        return JsonResponse({
            'status': 'ok',
            'user_id': target_user.id,
            'username': target_user.username,
            'nombre_completo': target_user.get_full_name() or target_user.username,
            'email': target_user.email,
            'is_superuser': target_user.is_superuser,
            'is_active': target_user.is_active,
            'es_personalizado': es_personalizado,
            'grupos': grupos_usuario,
            'matriz': matriz,
            'permisos': {k: v['activo'] for k, v in permisos_usuario.items()},
        })

    elif request.method == 'POST':
        try:
            if request.content_type == 'application/json':
                data = json.loads(request.body.decode('utf-8'))
            else:
                data = request.POST

            modo = data.get('modo', 'ESTANDAR')
            es_personalizado = (modo == 'PERSONALIZADO')

            # Actualizar grupos si fueron enviados
            nuevos_grupos = data.get('grupos')
            if nuevos_grupos is not None:
                if isinstance(nuevos_grupos, str):
                    nuevos_grupos = [g.strip() for g in nuevos_grupos.split(',') if g.strip()]
                valid_groups = Group.objects.filter(name__in=nuevos_grupos)
                target_user.groups.set(valid_groups)
                if apps.is_installed('transporte'):
                    try:
                        from transporte.sync_choferes import sincronizar_conductor_desde_usuario
                        sincronizar_conductor_desde_usuario(target_user)
                    except Exception as sync_err:
                        logger.warning(f"Error sincronizando conductor tras actualizar grupos: {sync_err}")

            # Actualizar permisos granulares
            permisos_dict = data.get('permisos', {})
            if isinstance(permisos_dict, str):
                permisos_dict = json.loads(permisos_dict)

            actualizar_permisos_usuario(
                target_user,
                usar_personalizados=es_personalizado,
                permisos_nuevos=permisos_dict,
                actor=request.user,
            )

            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Permisos del usuario '{target_user.username}' guardados correctamente.",
                'es_personalizado': es_personalizado,
            })
        except Exception as e:
            logger.error(f"Error guardando permisos de usuario {user_id}: {e}", exc_info=True)
            return JsonResponse({'status': 'error', 'error': str(e)}, status=400)

    return JsonResponse({'status': 'error', 'error': 'Método no permitido'}, status=405)


@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.administrar_permisos') or tiene_permiso(u, 'auditoria.administrar_permisos')), login_url='login')
@require_POST
def accion_masiva_usuarios_permisos(request):
    """
    Aplica operaciones masivas sobre la selección de usuarios (desde la barra inferior flotante):
    - Restablecer a Rol Estándar
    - Asignar Rol / Grupo masivamente
    """
    from django.contrib.auth.models import User, Group
    from core.models import UserSecurityProfile, ActivityLog
    from django.utils import timezone

    try:
        if request.content_type == 'application/json':
            data = json.loads(request.body.decode('utf-8'))
        else:
            data = request.POST

        accion = data.get('accion')
        user_ids = data.get('user_ids', [])
        if isinstance(user_ids, str):
            user_ids = [int(uid.strip()) for uid in user_ids.split(',') if uid.strip().isdigit()]

        if not user_ids:
            return JsonResponse({'status': 'error', 'error': 'No se seleccionaron usuarios.'}, status=400)

        users = User.objects.filter(id__in=user_ids)
        total_afectados = 0

        if accion == 'restablecer_estandar':
            for u in users:
                perfil, _ = UserSecurityProfile.objects.get_or_create(user=u)
                perfil.usar_permisos_personalizados = False
                perfil.save()
                total_afectados += 1

            ActivityLog.objects.create(
                user_rut=request.user.username,
                user_nombre=request.user.get_full_name() or request.user.username,
                action='UPDATE',
                model_name='Permisos de Usuario',
                object_repr=f"Restablecidos {total_afectados} usuarios a Modo Rol Estándar por {request.user.username}",
                timestamp=timezone.now(),
            )
            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Se restablecieron exitosamente {total_afectados} usuarios a Modo Rol Estándar.",
            })

        elif accion == 'asignar_rol':
            rol_nombre = data.get('rol')
            if not rol_nombre:
                return JsonResponse({'status': 'error', 'error': 'Debe especificar el rol a asignar.'}, status=400)

            grupo = get_object_or_404(Group, name=rol_nombre)
            for u in users:
                u.groups.add(grupo)
                if rol_nombre == 'Chofer' and apps.is_installed('transporte'):
                    try:
                        from transporte.sync_choferes import sincronizar_conductor_desde_usuario
                        sincronizar_conductor_desde_usuario(u)
                    except Exception:
                        pass
                total_afectados += 1

            ActivityLog.objects.create(
                user_rut=request.user.username,
                user_nombre=request.user.get_full_name() or request.user.username,
                action='UPDATE',
                model_name='Permisos de Usuario',
                object_repr=f"Asignado rol '{rol_nombre}' a {total_afectados} usuarios por {request.user.username}",
                timestamp=timezone.now(),
            )
            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Rol '{rol_nombre}' asignado exitosamente a {total_afectados} usuarios.",
            })

        return JsonResponse({'status': 'error', 'error': f'Acción no reconocida: {accion}'}, status=400)
    except Exception as e:
        logger.error(f"Error en acción masiva de permisos de usuarios: {e}", exc_info=True)
        return JsonResponse({'status': 'error', 'error': str(e)}, status=400)


@login_required
@group_required('RRHH_Dotacion')
def reporte_carga_fichas(request):
    reporte = request.session.get('reporte_carga_dotacion')
    if not reporte:
        return redirect('dotacion_index')
    return render(request, 'dotacion/reporte_carga.html', {'reporte': reporte})


@login_required
@group_required('RRHH_Dotacion')
def configuracion_organizacional(request):
    tab = request.GET.get('tab', 'cargos')
    if tab == 'faenas' and request.method == 'GET':
        return redirect(f"{redirect('configuracion_temporadas').url}?tab=faenas")
    asegurar_configuraciones_base()
    query = request.GET.get('q', '').strip()

    # Procesar creación o edición
    if request.method == 'POST':
        tipo_form = request.POST.get('tipo_item')
        item_id = request.POST.get('item_id')

        if tipo_form == 'cargo':
            instancia = get_object_or_404(CargoEstandar, pk=item_id) if item_id else None
            form = CargoEstandarForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Cargo '{form.instance.nombre}' guardado exitosamente.")
                return redirect(f"{request.path}?tab=cargos")
            else:
                messages.error(request, f"Error guardando cargo: {form.errors}")

        elif tipo_form == 'gerencia':
            instancia = get_object_or_404(GerenciaArea, pk=item_id) if item_id else None
            form = GerenciaAreaForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Gerencia/Área '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=gerencias")
            else:
                messages.error(request, f"Error guardando gerencia: {form.errors}")

        elif tipo_form == 'seccion':
            instancia = get_object_or_404(Seccion, pk=item_id) if item_id else None
            form = SeccionForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Sección '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=secciones")
            else:
                messages.error(request, f"Error guardando sección: {form.errors}")

        elif tipo_form == 'turno':
            instancia = get_object_or_404(Turno, pk=item_id) if item_id else None
            form = TurnoForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Turno '{form.instance.nombre_turno}' guardado exitosamente.")
                return redirect(f"{request.path}?tab=turnos")
            else:
                messages.error(request, f"Error guardando turno: {form.errors}")

        elif tipo_form == 'centro':
            instancia = get_object_or_404(CentroCosto, pk=item_id) if item_id else None
            form = CentroCostoForm(request.POST, instance=instancia)
            if form.is_valid():
                codigo_previo = instancia.codigo if instancia else None
                centro = form.save()
                if codigo_previo and codigo_previo != centro.codigo:
                    messages.success(
                        request,
                        f"Centro de Costo '{centro.nombre}' actualizado exitosamente. El código cambió de '{codigo_previo}' a '{centro.codigo}' y se propagó a todas las fichas de colaboradores y solicitudes asociadas."
                    )
                else:
                    messages.success(request, f"Centro de Costo '{centro.nombre}' guardado exitosamente.")
                return redirect(f"{request.path}?tab=centros")
            else:
                messages.error(request, f"Error guardando centro de costo: {form.errors}")

        elif tipo_form in ('contrato', 'tipo_contrato'):
            instancia = get_object_or_404(TipoContrato, pk=item_id) if item_id else None
            form = TipoContratoForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Tipo de Contrato '{form.instance.nombre}' guardado exitosamente.")
                return redirect(f"{request.path}?tab=contratos")
            else:
                messages.error(request, f"Error guardando tipo de contrato: {form.errors}")

        elif tipo_form in ('region', 'regiones'):
            instancia = get_object_or_404(Region, pk=item_id) if item_id else None
            form = RegionForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Región '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=regiones")
            else:
                messages.error(request, f"Error guardando región: {form.errors}")

        elif tipo_form == 'ciudad':
            instancia = get_object_or_404(Ciudad, pk=item_id) if item_id else None
            form = CiudadForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Ciudad '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=ciudades")
            else:
                messages.error(request, f"Error guardando ciudad: {form.errors}")

        elif tipo_form == 'comuna':
            instancia = get_object_or_404(Comuna, pk=item_id) if item_id else None
            form = ComunaForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Comuna '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=comunas")
            else:
                messages.error(request, f"Error guardando comuna: {form.errors}")

        elif tipo_form in ('sector', 'sectores'):
            instancia = get_object_or_404(Sector, pk=item_id) if item_id else None
            form = SectorForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Sector '{form.instance.nombre}' guardado exitosamente.")
                return redirect(f"{request.path}?tab=sectores")
            else:
                messages.error(request, f"Error guardando sector: {form.errors}")

        elif tipo_form in ('talla', 'talla_ropa'):
            instancia = get_object_or_404(TallaRopa, pk=item_id) if item_id else None
            form = TallaRopaForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Talla de Ropa '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=tallas")
            else:
                messages.error(request, f"Error guardando talla de ropa: {form.errors}")

        elif tipo_form in ('faena', 'faenas'):
            instancia = get_object_or_404(Faena, pk=item_id) if item_id else None
            form = FaenaForm(request.POST, instance=instancia)
            if form.is_valid():
                form.save()
                messages.success(request, f"Faena '{form.instance.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=faenas")
            else:
                messages.error(request, f"Error guardando faena: {form.errors}")

    # Querysets con filtro de búsqueda opcional
    cargos_qs = CargoEstandar.objects.select_related('seccion', 'seccion__gerencia').prefetch_related('perfiles').all().order_by('nombre')
    gerencias_qs = GerenciaArea.objects.all().order_by('orden', 'nombre')
    secciones_qs = Seccion.objects.select_related('gerencia').all().order_by('nombre')
    turnos_qs = Turno.objects.all().order_by('nombre_turno')
    centros_qs = CentroCosto.objects.prefetch_related('gerencias').all().order_by('codigo', 'nombre')
    contratos_qs = TipoContrato.objects.all().order_by('nombre')
    regiones_qs = Region.objects.all().order_by('orden', 'nombre')
    ciudades_qs = Ciudad.objects.select_related('region').all().order_by('nombre')
    comunas_qs = Comuna.objects.select_related('ciudad', 'ciudad__region').all().order_by('nombre')
    sectores_qs = Sector.objects.select_related('comuna', 'comuna__ciudad', 'comuna__ciudad__region').all().order_by('nombre')
    tallas_qs = TallaRopa.objects.all().order_by('orden', 'nombre')
    faenas_qs = Faena.objects.select_related('temporada').all().order_by('temporada__fecha_inicio', 'orden', 'nombre')

    if query:
        cargos_qs = cargos_qs.filter(Q(nombre__icontains=query) | Q(aliases__icontains=query))
        gerencias_qs = gerencias_qs.filter(Q(nombre__icontains=query) | Q(codigo__icontains=query))
        secciones_qs = secciones_qs.filter(Q(nombre__icontains=query) | Q(gerencia__nombre__icontains=query))
        turnos_qs = turnos_qs.filter(Q(nombre_turno__icontains=query))
        centros_qs = centros_qs.filter(Q(codigo__icontains=query) | Q(nombre__icontains=query) | Q(gerencias__nombre__icontains=query)).distinct()
        contratos_qs = contratos_qs.filter(Q(nombre__icontains=query) | Q(codigo__icontains=query))
        regiones_qs = regiones_qs.filter(Q(nombre__icontains=query) | Q(codigo__icontains=query))
        ciudades_qs = ciudades_qs.filter(Q(nombre__icontains=query) | Q(region__nombre__icontains=query))
        comunas_qs = comunas_qs.filter(Q(nombre__icontains=query) | Q(ciudad__nombre__icontains=query) | Q(ciudad__region__nombre__icontains=query) | Q(codigo__icontains=query))
        sectores_qs = sectores_qs.filter(Q(nombre__icontains=query) | Q(comuna__nombre__icontains=query) | Q(comuna__ciudad__nombre__icontains=query) | Q(codigo__icontains=query))
        tallas_qs = tallas_qs.filter(Q(nombre__icontains=query))
        faenas_qs = faenas_qs.filter(Q(nombre__icontains=query) | Q(codigo__icontains=query) | Q(descripcion__icontains=query) | Q(temporada__nombre__icontains=query))

    context = {
        'tab': tab,
        'query': query,
        'cargos': cargos_qs,
        'gerencias': gerencias_qs,
        'secciones': secciones_qs,
        'turnos': turnos_qs,
        'centros': centros_qs,
        'contratos': contratos_qs,
        'regiones': regiones_qs,
        'ciudades': ciudades_qs,
        'comunas': comunas_qs,
        'sectores': sectores_qs,
        'tallas': tallas_qs,
        'faenas': faenas_qs,
        'form_cargo': CargoEstandarForm(),
        'form_gerencia': GerenciaAreaForm(),
        'form_seccion': SeccionForm(),
        'form_turno': TurnoForm(),
        'form_centro': CentroCostoForm(),
        'form_contrato': TipoContratoForm(),
        'form_region': RegionForm(),
        'form_ciudad': CiudadForm(),
        'form_comuna': ComunaForm(),
        'form_sector': SectorForm(),
        'form_talla': TallaRopaForm(),
        'form_faena': FaenaForm(),
        'total_cargos': CargoEstandar.objects.count(),
        'total_perfiles': PerfilCargo.objects.count(),
        'total_gerencias': GerenciaArea.objects.count(),
        'total_secciones': Seccion.objects.count(),
        'total_turnos': Turno.objects.count(),
        'total_centros': CentroCosto.objects.count(),
        'total_contratos': TipoContrato.objects.count(),
        'total_regiones': Region.objects.count(),
        'total_ciudades': Ciudad.objects.count(),
        'total_comunas': Comuna.objects.count(),
        'total_sectores': Sector.objects.count(),
        'total_tallas': TallaRopa.objects.count(),
        'total_faenas': Faena.objects.count(),
        # Jerarquia incompleta: cargos sin seccion y secciones sin gerencia no se
        # pueden ofrecer en las solicitudes de dotacion hasta regularizarlos.
        'cargos_sin_seccion': CargoEstandar.objects.filter(seccion__isnull=True).count(),
        'secciones_sin_gerencia': Seccion.objects.filter(gerencia__isnull=True).count(),
        'secciones_para_asignar': Seccion.objects.filter(activo=True).select_related('gerencia').order_by(
            'gerencia__orden', 'gerencia__nombre', 'nombre'
        ),
        'gerencias_para_asignar': GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre'),
    }
    return render(request, 'dotacion/configuracion_organizacional.html', context)


@login_required
@group_required('RRHH_Dotacion')
def toggle_activo_configuracion(request, tipo, pk):
    if request.method != 'POST':
        return redirect('configuracion_organizacion')

    tab = tipo
    if tipo == 'cargos':
        item = get_object_or_404(CargoEstandar, pk=pk)
    elif tipo == 'gerencias':
        item = get_object_or_404(GerenciaArea, pk=pk)
    elif tipo == 'secciones':
        item = get_object_or_404(Seccion, pk=pk)
    elif tipo == 'turnos':
        item = get_object_or_404(Turno, pk=pk)
    elif tipo == 'centros':
        item = get_object_or_404(CentroCosto, pk=pk)
    elif tipo in ('contratos', 'tipo_contrato'):
        item = get_object_or_404(TipoContrato, pk=pk)
        tab = 'contratos'
    elif tipo in ('regiones', 'region'):
        item = get_object_or_404(Region, pk=pk)
        tab = 'regiones'
    elif tipo in ('ciudades', 'ciudad'):
        item = get_object_or_404(Ciudad, pk=pk)
        tab = 'ciudades'
    elif tipo in ('comunas', 'comuna'):
        item = get_object_or_404(Comuna, pk=pk)
        tab = 'comunas'
    elif tipo in ('sectores', 'sector'):
        item = get_object_or_404(Sector, pk=pk)
        tab = 'sectores'
    elif tipo in ('tallas', 'talla_ropa'):
        item = get_object_or_404(TallaRopa, pk=pk)
        tab = 'tallas'
    elif tipo in ('faenas', 'faena'):
        item = get_object_or_404(Faena, pk=pk)
        tab = 'faenas'
    else:
        messages.error(request, 'Tipo de configuración inválido.')
        return redirect('configuracion_organizacion')

    item.activo = not item.activo
    item.save(update_fields=['activo', 'updated_at'])
    estado_str = 'activado' if item.activo else 'desactivado'
    messages.success(request, f"Registro {estado_str} exitosamente.")
    return redirect(f"{redirect('configuracion_organizacion').url}?tab={tab}")


@login_required
@group_required('RRHH_Dotacion')
def eliminar_item_configuracion(request, tipo, pk):
    if request.method != 'POST':
        return redirect('configuracion_organizacion')

    tab = tipo
    if tipo == 'cargos':
        item = get_object_or_404(CargoEstandar, pk=pk)
    elif tipo == 'gerencias':
        item = get_object_or_404(GerenciaArea, pk=pk)
    elif tipo == 'secciones':
        item = get_object_or_404(Seccion, pk=pk)
    elif tipo == 'turnos':
        item = get_object_or_404(Turno, pk=pk)
    elif tipo == 'centros':
        item = get_object_or_404(CentroCosto, pk=pk)
    elif tipo in ('contratos', 'tipo_contrato'):
        item = get_object_or_404(TipoContrato, pk=pk)
        tab = 'contratos'
    elif tipo in ('regiones', 'region'):
        item = get_object_or_404(Region, pk=pk)
        tab = 'regiones'
    elif tipo in ('ciudades', 'ciudad'):
        item = get_object_or_404(Ciudad, pk=pk)
        tab = 'ciudades'
    elif tipo in ('comunas', 'comuna'):
        item = get_object_or_404(Comuna, pk=pk)
        tab = 'comunas'
    elif tipo in ('sectores', 'sector'):
        item = get_object_or_404(Sector, pk=pk)
        tab = 'sectores'
    elif tipo in ('tallas', 'talla_ropa'):
        item = get_object_or_404(TallaRopa, pk=pk)
        tab = 'tallas'
    elif tipo in ('faenas', 'faena'):
        item = get_object_or_404(Faena, pk=pk)
        tab = 'faenas'
    else:
        messages.error(request, 'Tipo de configuración inválido.')
        return redirect('configuracion_organizacion')

    try:
        nombre_item = str(item)
        item.delete()
        messages.success(request, f"'{nombre_item}' eliminado exitosamente.")
    except Exception as exc:
        messages.error(request, f"No se pudo eliminar el registro porque está referenciado por otros datos: {exc}")

    return redirect(f"{redirect('configuracion_organizacion').url}?tab={tab}")


@login_required
@group_required('RRHH_Dotacion')
@require_POST
def accion_masiva_configuracion(request, tipo):
    """
    Ejecuta acciones masivas (eliminar, activar, desactivar, toggle)
    sobre múltiples elementos de un catálogo de configuración organizacional.
    """
    MODELO_POR_TIPO = {
        'cargos': CargoEstandar,
        'cargo': CargoEstandar,
        'gerencias': GerenciaArea,
        'gerencia': GerenciaArea,
        'secciones': Seccion,
        'seccion': Seccion,
        'turnos': Turno,
        'turno': Turno,
        'centros': CentroCosto,
        'centro': CentroCosto,
        'contratos': TipoContrato,
        'contrato': TipoContrato,
        'tipo_contrato': TipoContrato,
        'regiones': Region,
        'region': Region,
        'ciudades': Ciudad,
        'ciudad': Ciudad,
        'comunas': Comuna,
        'comuna': Comuna,
        'sectores': Sector,
        'sector': Sector,
        'tallas': TallaRopa,
        'talla': TallaRopa,
        'talla_ropa': TallaRopa,
        'faenas': Faena,
        'faena': Faena,
    }
    modelo = MODELO_POR_TIPO.get(tipo.lower())
    if not modelo:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'message': f'Tipo de catálogo no válido: {tipo}'}, status=400)
        messages.error(request, f'Tipo de catálogo no válido: {tipo}')
        return redirect('configuracion_organizacion')

    # Parsear IDs y acción
    ids = []
    accion = 'eliminar'
    padre_id = ''
    if request.content_type == 'application/json':
        try:
            body = json.loads(request.body)
            ids = [int(x) for x in body.get('ids', []) if str(x).isdigit()]
            accion = body.get('accion', 'eliminar')
            padre_id = str(body.get('padre_id', '')).strip()
        except Exception:
            ids = []
    else:
        ids_raw = request.POST.getlist('ids') or request.POST.get('ids', '').split(',')
        ids = [int(x.strip()) for x in ids_raw if str(x).strip().isdigit()]
        accion = request.POST.get('accion', 'eliminar')
        padre_id = request.POST.get('padre_id', '').strip()

    if not ids:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'message': 'No se seleccionaron elementos.'}, status=400)
        messages.warning(request, 'No se seleccionaron elementos para procesar.')
        return redirect(f"{redirect('configuracion_organizacion').url}?tab={tipo}")

    qs = modelo.objects.filter(id__in=ids)
    total_encontrados = qs.count()

    if accion == 'eliminar':
        eliminados = 0
        bloqueados = 0
        for item in qs:
            try:
                # Cada borrado va en su propia transaccion para que una referencia
                # protegida no invalide los borrados siguientes.
                with transaction.atomic():
                    item.delete()
                eliminados += 1
            except Exception:
                bloqueados += 1

        msg = f"Se eliminaron {eliminados} registro(s) correctamente."
        if bloqueados > 0:
            msg += f" ({bloqueados} no se pudieron eliminar por tener registros dependientes)."

        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'success', 'message': msg, 'eliminados': eliminados, 'bloqueados': bloqueados})
        if bloqueados > 0 and eliminados == 0:
            messages.error(request, msg)
        else:
            messages.success(request, msg)

    elif accion in ('activar', 'desactivar'):
        nuevo_estado = accion == 'activar'
        # Se guarda instancia por instancia (y no con .update()) para que corran
        # los save() de cada catalogo: limpieza de caches de resolucion y
        # sincronizacion de turnos con las reglas de asistencia.
        for item in qs:
            item.activo = nuevo_estado
            item.save(update_fields=['activo', 'updated_at'])
        verbo = 'activaron' if nuevo_estado else 'desactivaron'
        msg = f"Se {verbo} {total_encontrados} elemento(s)."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'success', 'message': msg})
        messages.success(request, msg)

    elif accion == 'asignar_padre':
        # Regulariza la jerarquia: asigna sección a cargos o gerencia a secciones.
        if modelo is CargoEstandar:
            campo, modelo_padre, etiqueta = 'seccion', Seccion, 'sección'
        elif modelo is Seccion:
            campo, modelo_padre, etiqueta = 'gerencia', GerenciaArea, 'gerencia'
        else:
            mensaje_error = 'Solo los cargos y las secciones tienen jerarquía superior asignable.'
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': mensaje_error}, status=400)
            messages.error(request, mensaje_error)
            return redirect(f"{redirect('configuracion_organizacion').url}?tab={tipo}")

        padre = modelo_padre.objects.filter(pk=padre_id, activo=True).first() if padre_id.isdigit() else None
        if padre is None:
            mensaje_error = f'Debes elegir una {etiqueta} válida y activa.'
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'status': 'error', 'message': mensaje_error}, status=400)
            messages.error(request, mensaje_error)
            return redirect(f"{redirect('configuracion_organizacion').url}?tab={tipo}")

        for item in qs:
            setattr(item, campo, padre)
            item.save(update_fields=[campo, 'updated_at'])
        msg = f"Se asignó la {etiqueta} {padre} a {total_encontrados} registro(s)."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'success', 'message': msg})
        messages.success(request, msg)

    elif accion == 'toggle':
        for item in qs:
            item.activo = not item.activo
            item.save(update_fields=['activo', 'updated_at'])
        msg = f"Se cambió el estado de {total_encontrados} elemento(s)."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'success', 'message': msg})
        messages.success(request, msg)

    return redirect(f"{redirect('configuracion_organizacion').url}?tab={tipo}")


@login_required
def api_despliegue_ubicaciones(request):
    """
    API JSON para el despliegue dinámico y en cascada de ubicaciones:
    - tipo=ciudades [&region_id=X]
    - tipo=comunas [&ciudad_id=Y | &region_id=X]
    - tipo=sectores [&comuna_id=Z]
    - arbol=1 (devuelve árbol jerárquico completo: Región -> Ciudad -> Comuna -> Sector)
    """
    tipo = request.GET.get('tipo', '').strip().lower()
    arbol = request.GET.get('arbol') in ('1', 'true', 'True')

    if arbol:
        regiones = list(Region.objects.filter(activo=True).order_by('orden', 'nombre'))
        ciudades = list(Ciudad.objects.filter(activo=True).select_related('region').order_by('nombre'))
        comunas = list(Comuna.objects.filter(activo=True).select_related('ciudad').order_by('nombre'))
        sectores = list(Sector.objects.filter(activo=True).select_related('comuna').order_by('nombre'))

        sectores_por_comuna = {}
        for s in sectores:
            if s.comuna_id:
                sectores_por_comuna.setdefault(s.comuna_id, []).append({
                    'id': s.id,
                    'nombre': s.nombre,
                    'codigo': s.codigo or '',
                })

        comunas_por_ciudad = {}
        for c in comunas:
            if c.ciudad_id:
                comunas_por_ciudad.setdefault(c.ciudad_id, []).append({
                    'id': c.id,
                    'nombre': c.nombre,
                    'codigo': c.codigo or '',
                    'sectores': sectores_por_comuna.get(c.id, []),
                })

        ciudades_por_region = {}
        ciudades_sin_region = []
        for ciu in ciudades:
            c_data = {
                'id': ciu.id,
                'nombre': ciu.nombre,
                'comunas': comunas_por_ciudad.get(ciu.id, []),
            }
            if ciu.region_id:
                ciudades_por_region.setdefault(ciu.region_id, []).append(c_data)
            else:
                ciudades_sin_region.append(c_data)

        resultado = []
        for r in regiones:
            resultado.append({
                'id': r.id,
                'nombre': r.nombre,
                'codigo': r.codigo or '',
                'orden': r.orden,
                'ciudades': ciudades_por_region.get(r.id, []),
            })
        if ciudades_sin_region:
            resultado.append({
                'id': 0,
                'nombre': 'OTRAS CIUDADES',
                'codigo': 'S/R',
                'orden': 999,
                'ciudades': ciudades_sin_region,
            })
        return JsonResponse({'status': 'ok', 'arbol': resultado})

    if tipo == 'ciudades':
        region_id = request.GET.get('region_id')
        qs = Ciudad.objects.filter(activo=True).order_by('nombre')
        if region_id:
            qs = qs.filter(region_id=region_id)
        data = [{'id': c.id, 'nombre': c.nombre, 'region_id': c.region_id} for c in qs]
        return JsonResponse({'status': 'ok', 'ciudades': data})

    if tipo == 'comunas':
        ciudad_id = request.GET.get('ciudad_id')
        region_id = request.GET.get('region_id')
        qs = Comuna.objects.filter(activo=True).order_by('nombre')
        if ciudad_id:
            qs = qs.filter(ciudad_id=ciudad_id)
        elif region_id:
            qs = qs.filter(ciudad__region_id=region_id)
        data = [{'id': c.id, 'nombre': c.nombre, 'codigo': c.codigo or '', 'ciudad_id': c.ciudad_id} for c in qs]
        return JsonResponse({'status': 'ok', 'comunas': data})

    if tipo == 'sectores':
        comuna_id = request.GET.get('comuna_id')
        qs = Sector.objects.filter(activo=True).order_by('nombre')
        if comuna_id:
            qs = qs.filter(comuna_id=comuna_id)
        data = [{'id': s.id, 'nombre': s.nombre, 'codigo': s.codigo or '', 'comuna_id': s.comuna_id} for s in qs]
        return JsonResponse({'status': 'ok', 'sectores': data})

    regiones = list(Region.objects.filter(activo=True).order_by('orden', 'nombre'))
    data = [{'id': r.id, 'nombre': r.nombre, 'codigo': r.codigo or '', 'orden': r.orden} for r in regiones]
    return JsonResponse({'status': 'ok', 'regiones': data})


@login_required
@group_required('RRHH_Dotacion')
def descargar_plantilla_configuracion_xlsx(request):
    from .services_configuracion import generar_plantilla_configuraciones_excel
    wb = generar_plantilla_configuraciones_excel()
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=plantilla_configuracion_organizacional.xlsx'
    wb.save(response)
    return response


@login_required
@group_required('RRHH_Dotacion')
def exportar_configuracion_xlsx(request):
    """
    Exporta el catálogo maestro organizacional en formato Excel (.xlsx) con
    la identidad visual y colores corporativos oficiales de la empresa.
    Permite exportar el catálogo completo (12 pestañas) o una pestaña específica.
    """
    from .services_configuracion import generar_exportacion_configuracion_excel

    tab = request.GET.get('tab', '').strip()
    query = request.GET.get('q', '').strip()
    solo_tab_param = request.GET.get('solo_tab', '').strip().lower()

    solo_tab = solo_tab_param in ('1', 'true', 'si')

    wb = generar_exportacion_configuracion_excel(tab=tab, query=query, solo_tab=solo_tab)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    if solo_tab and tab:
        nombre_archivo = f'configuracion_{tab}_{timestamp}.xlsx'
    else:
        nombre_archivo = f'catalogo_configuracion_organizacional_{timestamp}.xlsx'

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename={nombre_archivo}'
    wb.save(response)
    return response


def _avisar_filas_rechazadas(request, errores, maximo=8):
    """Informa las filas que la carga masiva no pudo importar, sin inundar la pantalla."""
    if not errores:
        return
    visibles = errores[:maximo]
    restantes = len(errores) - len(visibles)
    detalle = ' | '.join(visibles)
    if restantes > 0:
        detalle += f' | y {restantes} más.'
    messages.warning(request, f"{len(errores)} registro(s) no se importaron: {detalle}")


@login_required
@group_required('RRHH_Dotacion')
def importar_configuracion_masiva(request):
    if request.method != 'POST':
        return redirect('configuracion_organizacion')

    from .services_configuracion import (
        procesar_archivo_configuraciones_masivas,
        procesar_pegado_masivo_configuracion,
    )

    tab_actual = request.POST.get('tab_origen', 'cargos')
    metodo = request.POST.get('metodo_carga', 'archivo')  # 'archivo' o 'pegado'

    try:
        if metodo == 'archivo':
            archivo = request.FILES.get('archivo_configuracion')
            if not archivo:
                messages.error(request, "Debes seleccionar un archivo Excel (.xlsx) para importar.")
                return redirect(f"{redirect('configuracion_organizacion').url}?tab={tab_actual}")

            resumen = procesar_archivo_configuraciones_masivas(archivo)
            detalles = []
            if resumen['cargos']['creados'] or resumen['cargos']['actualizados']:
                detalles.append(f"Cargos: {resumen['cargos']['creados']} creados, {resumen['cargos']['actualizados']} actualizados")
            if resumen['gerencias']['creados'] or resumen['gerencias']['actualizados']:
                detalles.append(f"Gerencias: {resumen['gerencias']['creados']} creadas, {resumen['gerencias']['actualizados']} actualizadas")
            if resumen['secciones']['creados'] or resumen['secciones']['actualizados']:
                detalles.append(f"Secciones: {resumen['secciones']['creados']} creadas, {resumen['secciones']['actualizados']} actualizadas")
            if resumen['turnos']['creados'] or resumen['turnos']['actualizados']:
                detalles.append(f"Turnos: {resumen['turnos']['creados']} creados, {resumen['turnos']['actualizados']} actualizados")
            if resumen['centros']['creados'] or resumen['centros']['actualizados']:
                detalles.append(f"Centros Costo: {resumen['centros']['creados']} creados, {resumen['centros']['actualizados']} actualizados")

            if detalles:
                messages.success(request, f"Carga masiva completada con éxito. {'; '.join(detalles)}.")
            else:
                messages.info(request, "El archivo fue procesado pero no contenía registros nuevos para incorporar.")

            # Las filas rechazadas por jerarquía incompleta deben verse: si se
            # descartan en silencio el usuario cree que se importó todo.
            _avisar_filas_rechazadas(request, [
                error for datos in resumen.values() for error in datos.get('errores', [])
            ])

        elif metodo == 'pegado':
            tipo_item = request.POST.get('tipo_item', tab_actual)
            texto_crudo = request.POST.get('texto_masivo', '').strip()
            if not texto_crudo:
                messages.error(request, "Debes ingresar o pegar texto para procesar la carga masiva.")
                return redirect(f"{redirect('configuracion_organizacion').url}?tab={tipo_item}")

            stats = procesar_pegado_masivo_configuracion(tipo_item, texto_crudo)
            if stats['creados'] or stats['actualizados']:
                messages.success(
                    request,
                    f"Carga masiva de {tipo_item} completada: {stats['creados']} creados, {stats['actualizados']} actualizados."
                )
            else:
                messages.info(request, "No se procesaron registros válidos del texto ingresado.")
            _avisar_filas_rechazadas(request, stats.get('errores', []))
            tab_actual = tipo_item

    except Exception as exc:
        messages.error(request, f"Error durante la carga masiva: {exc}")

    return redirect(f"{redirect('configuracion_organizacion').url}?tab={tab_actual}")



