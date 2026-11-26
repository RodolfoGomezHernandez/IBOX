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
    _redirect_mantenedor_or_next,
)
from .perfiles_views import (
    _catalogo_distinto_colaborador,
)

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
        ciudad_id = request.GET.get('ciudad_id')
        qs = Sector.objects.filter(activo=True).select_related('comuna').order_by('nombre')
        if comuna_id:
            qs = qs.filter(comuna_id=comuna_id)
        elif ciudad_id:
            qs = qs.filter(comuna__ciudad_id=ciudad_id)
        data = [
            {
                'id': s.id,
                'nombre': s.nombre,
                'codigo': s.codigo or '',
                'comuna_id': s.comuna_id,
                'ciudad_id': s.comuna.ciudad_id if s.comuna else None,
            }
            for s in qs
        ]
        return JsonResponse({'status': 'ok', 'sectores': data})

    regiones = list(Region.objects.filter(activo=True).order_by('orden', 'nombre'))
    data = [{'id': r.id, 'nombre': r.nombre, 'codigo': r.codigo or '', 'orden': r.orden} for r in regiones]
    return JsonResponse({'status': 'ok', 'regiones': data})


@login_required
@group_required('RRHH_Dotacion')
def descargar_plantilla_configuracion_xlsx(request):
    from ..services_configuracion import generar_plantilla_configuraciones_excel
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
    from ..services_configuracion import generar_exportacion_configuracion_excel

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

    from ..services_configuracion import (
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



