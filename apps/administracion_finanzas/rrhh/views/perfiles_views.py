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

