import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import openpyxl
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import OperationalError, ProgrammingError, transaction
from django.db.models import Case, Count, IntegerField, Max, Min, Q, When
from django.db.models.functions import TruncWeek
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import group_required, user_has_group_access
from core.permissions import tiene_permiso

from ..access_accounts import (
    sync_access_user_for_colaborador,
    sync_access_users_for_colaboradores,
)
from ..forms import (
    CargaFichasForm,
    CargaRotacionForm,
    ColaboradorForm,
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
)
from ..models import (
    Colaborador,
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
        from apps.administracion_finanzas.personas.models import Candidato, EventoCandidato, AdjuntoEventoCandidato
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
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
        from apps.administracion_finanzas.personas.models import Candidato, EventoCandidato
        from apps.administracion_finanzas.rrhh.models import Colaborador
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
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




def usuario_puede_ver_prescindibles(user):
    """Retorna True si el usuario tiene permiso para consultar el registro de prescindibles."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return tiene_permiso(user, 'dotacion.ver_bloqueados') or user_has_group_access(user, 'Ver_Lista_Bloqueados')


def _url_prescindibles_destino(user, params=None):
    """Resuelve la URL de retorno hacia Prescindibles (integrada en Dotación si tiene acceso)."""
    if user_has_group_access(user, 'RRHH_Dotacion'):
        base_url = reverse('dotacion_index')
        query_params = {'vista': 'prescindibles'}
        if params:
            query_params.update({k: v for k, v in params.items() if v})
        return f"{base_url}?{urlencode(query_params)}"
    base_url = reverse('dotacion_bloqueados')
    if params:
        limpios = {k: v for k, v in params.items() if v}
        if limpios:
            return f"{base_url}?{urlencode(limpios)}"
    return base_url


def _filtrar_prescindibles_queryset(rut_query='', query=''):
    """Filtra personas prescindibles activas por RUT y búsqueda multipalabra por relevancia."""
    queryset = (
        PersonaBloqueada.objects.filter(activo=True)
        .select_related('bloqueado_por')
        .prefetch_related('adjuntos')
        .order_by('-fecha_bloqueo')
    )

    if rut_query:
        rut_limpio = "".join(c for c in rut_query if c.isalnum()).upper()
        queryset = queryset.filter(
            Q(rut__icontains=rut_query)
            | Q(rut__icontains=rut_limpio)
            | Q(rut__in=rut_variantes(rut_query))
        )

    if query:
        reemplazos = (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U"), ("Ü", "U"))

        def _norm_busqueda(texto):
            t = str(texto or '').upper()
            for a, b in reemplazos:
                t = t.replace(a, b)
            return t

        query_norm = _norm_busqueda(query)
        palabras = [p for p in query_norm.split() if p]
        if palabras:
            # `motivo` está cifrado en BD; se evalúa en memoria junto a `nombre_completo`
            puntajes = {}
            for p_id, nom, mot in queryset.values_list('id', 'nombre_completo', 'motivo'):
                nom_n = _norm_busqueda(nom)
                mot_n = _norm_busqueda(mot)
                score = sum(1 for palabra in palabras if (palabra in nom_n or palabra in mot_n))
                if score > 0:
                    puntajes[p_id] = score

            if not puntajes:
                return queryset.none()

            orden_cases = [When(id=p_id, then=score) for p_id, score in puntajes.items()]
            queryset = (
                queryset.filter(id__in=puntajes.keys())
                .annotate(relevancia=Case(*orden_cases, default=0, output_field=IntegerField()))
                .order_by('-relevancia', '-fecha_bloqueo', 'nombre_completo')
            )
        else:
            pks = [
                p_id for p_id, nom, mot in queryset.values_list('id', 'nombre_completo', 'motivo')
                if query_norm in _norm_busqueda(nom) or query_norm in _norm_busqueda(mot)
            ]
            queryset = queryset.filter(id__in=pks)

    return queryset


def procesar_alta_prescindible(request):
    """Procesa el registro individual de una persona en la lista de prescindibles."""
    rut = request.POST.get('rut', '').strip()
    nombre = request.POST.get('nombre', '').strip().upper()
    responsable_solicitud = request.POST.get('responsable_solicitud', '').strip().upper()
    motivo = request.POST.get('motivo', '').strip().upper()
    foto = request.FILES.get('foto')
    imagenes_respaldo = request.FILES.getlist('imagenes_respaldo')

    if not rut or not nombre or not motivo or not responsable_solicitud:
        messages.error(request, 'Todos los campos obligatorios deben completarse: RUT, Nombre Completo, Responsable de la Solicitud y Motivo.')
        return False

    persona = _activar_persona_bloqueada(
        rut, nombre, motivo, request.user,
        foto=foto,
        responsable_solicitud=responsable_solicitud,
        imagenes_respaldo=imagenes_respaldo,
    )
    if not persona:
        messages.error(request, 'RUT inválido o no procesable. Revisa el formato ingresado.')
        return False

    cant_imgs = len(imagenes_respaldo) if imagenes_respaldo else 0
    img_str = f" y {cant_imgs} imagen(es) de respaldo" if cant_imgs > 0 else ""
    messages.success(request, f'{nombre} agregado a la lista de prescindibles (Solicitado por: {responsable_solicitud}){img_str}. Sincronizado con Dotación y Reclutamiento.')
    return True


def obtener_contexto_prescindibles(request, use_prefixed=False):
    """Construye el contexto paginado de prescindibles para vista integrada o standalone."""
    if use_prefixed:
        rut_query = (request.GET.get('p_rut') or '').strip()
        query = (request.GET.get('p_q') or '').strip()
        page = request.GET.get('p_page', 1)
    else:
        rut_query = (request.GET.get('rut') or '').strip()
        query = (request.GET.get('q') or '').strip()
        page = request.GET.get('page', 1)

    queryset = _filtrar_prescindibles_queryset(rut_query=rut_query, query=query)
    paginator = Paginator(queryset, 20)
    bloqueados = paginator.get_page(page)
    total = PersonaBloqueada.objects.filter(activo=True).count()

    return {
        'bloqueados': bloqueados,
        'rut': rut_query,
        'q': query,
        'total': total,
        'prescindibles_rut': rut_query,
        'prescindibles_q': query,
        'total_prescindibles': total,
    }


@login_required
@group_required('RRHH_Dotacion', 'Ver_Lista_Bloqueados')
def lista_bloqueados(request):
    if request.method == 'POST':
        procesar_alta_prescindible(request)
        return redirect(_url_prescindibles_destino(request.user))

    if user_has_group_access(request.user, 'RRHH_Dotacion'):
        return redirect(
            _url_prescindibles_destino(
                request.user,
                params={
                    'p_rut': request.GET.get('rut', '').strip(),
                    'p_q': request.GET.get('q', '').strip(),
                    'p_page': request.GET.get('page', '').strip(),
                },
            )
        )

    contexto = obtener_contexto_prescindibles(request, use_prefixed=False)
    contexto['prescindibles_standalone'] = True
    return render(request, 'dotacion/lista_bloqueados.html', contexto)


@login_required
@require_POST
@group_required('RRHH_Dotacion')
def desbloquear_persona(request, pk):
    persona = get_object_or_404(PersonaBloqueada, pk=pk)
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        return JsonResponse({'ok': False, 'error': 'El motivo de habilitación es estrictamente obligatorio.'}, status=400)
    _desactivar_persona_bloqueada(persona.rut, request.user, motivo=motivo)

    return JsonResponse({'ok': True, 'nombre': persona.nombre_completo, 'mensaje': f'{persona.nombre_completo} ha sido removido de la lista de prescindibles.'})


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
def exportar_bloqueados_xlsx(request):
    if not request.user.is_staff:
        messages.error(request, 'Solo los administradores pueden exportar la lista de prescindibles.')
        return redirect('dotacion_index')

    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    rut_query = (request.GET.get('p_rut') or request.GET.get('rut') or '').strip()
    query = (request.GET.get('p_q') or request.GET.get('q') or '').strip()
    queryset = _filtrar_prescindibles_queryset(rut_query=rut_query, query=query)

    registros = list(queryset)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prescindibles"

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
    destino = _url_prescindibles_destino(request.user)
    if request.method != 'POST':
        return redirect(destino)

    archivo = request.FILES.get('archivo_masivo')
    if not archivo:
        messages.error(request, 'No se recibió ningún archivo.')
        return redirect(destino)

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
        logger.exception("Error procesando carga masiva de prescindibles")
        messages.error(request, f'Error al procesar el archivo: {exc}')

    return redirect(destino)


