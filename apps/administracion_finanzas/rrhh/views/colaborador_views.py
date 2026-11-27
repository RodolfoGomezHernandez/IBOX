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
from django.urls import reverse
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
from ..nacionalidades import normalizar_nacionalidad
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
    _sincronizar_bloqueo_en_colaborador,
    _sincronizar_desbloqueo_en_colaborador,
    _sincronizar_bloqueo_en_reclutamiento,
    _sincronizar_desbloqueo_en_reclutamiento,
    _activar_persona_bloqueada,
    _desactivar_persona_bloqueada,
    _sincronizar_colaborador_con_lista_bloqueados,
    usuario_puede_ver_prescindibles,
    procesar_alta_prescindible,
    obtener_contexto_prescindibles,
)

@login_required
@never_cache
@group_required('RRHH_Dotacion')
def index(request):
    fichas_form = CargaFichasForm()
    rotacion_form = CargaRotacionForm()

    if request.method == 'POST':
        accion = request.POST.get('accion', 'fichas')

        if accion == 'prescindible':
            if not usuario_puede_ver_prescindibles(request.user):
                messages.error(request, 'No tienes permisos para registrar prescindibles.')
                return redirect('dotacion_index')
            procesar_alta_prescindible(request)
            return redirect(f"{reverse('dotacion_index')}?vista=prescindibles")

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
    colaboradores = Colaborador.objects.con_bloqueo().select_related('temporada', 'faena', 'cargo_estandar').all()

    # Contexto de Temporada ERP (Opción B)
    # El personal INDEFINIDO es permanente de planta y se mantiene siempre visible.
    # El personal de OBRA O FAENA / PLAZO FIJO se acota a la temporada activa seleccionada.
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
                    | Q(cargo_estandar__nombre__icontains=palabra)
                    | Q(area__icontains=palabra)
                    | Q(seccion__icontains=palabra)
                    | Q(centro_costo__icontains=palabra)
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
        colaboradores = colaboradores.filter(area__iexact=area_filtro)

    # Filtro por Cargo
    if cargo_filtro and cargo_filtro.upper() != 'TODOS':
        colaboradores = colaboradores.filter(
            Q(cargo__iexact=cargo_filtro)
            | Q(cargo_estandar__nombre__iexact=cargo_filtro)
        )

    # Filtro por Sección
    if seccion_filtro and seccion_filtro.upper() != 'TODAS':
        colaboradores = colaboradores.filter(seccion__iexact=seccion_filtro)

    if faltantes == '1':
        colaboradores = colaboradores.filter(
            Q(email__isnull=True) | Q(email='') | Q(telefono__isnull=True) | Q(telefono='')
        )

    rol_privado_filtro = request.GET.get('rol_privado', '').strip()
    if rol_privado_filtro == '1':
        colaboradores = colaboradores.filter(rol_privado=True)

    hoy = date.today()
    finiquitados_mes_filtro = request.GET.get('finiquitados_mes', '').strip()
    if finiquitados_mes_filtro == '1':
        colaboradores = colaboradores.filter(
            fecha_termino_contrato__year=hoy.year,
            fecha_termino_contrato__month=hoy.month,
        )

    paginator = Paginator(colaboradores, 25)
    page = request.GET.get('page', 1)
    page_obj = paginator.get_page(page)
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

    kpis_contratos = []
    for tc in tipos_contrato:
        tc_upper = tc.upper()
        if 'OBRA' in tc_upper or 'FAENA' in tc_upper:
            cnt = vigentes_qs.filter(
                Q(tipo_contrato__iexact=tc) | Q(tipo_contrato__icontains='OBRA') | Q(tipo_contrato__icontains='FAENA')
            ).count()
        elif 'INDEFINIDO' in tc_upper:
            cnt = vigentes_qs.filter(tipo_contrato__icontains='INDEFINIDO').count()
        elif 'PLAZO' in tc_upper:
            cnt = vigentes_qs.filter(tipo_contrato__icontains='PLAZO').count()
        else:
            cnt = vigentes_qs.filter(tipo_contrato__iexact=tc).count()
        kpis_contratos.append({'nombre': tc, 'cantidad': cnt})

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

    puede_ver_prescindibles = usuario_puede_ver_prescindibles(request.user)
    vista_activa = request.GET.get('vista', '').strip()
    if vista_activa == 'prescindibles' and not puede_ver_prescindibles:
        vista_activa = ''

    filtros_avanzados_activos = sum(
        1
        for valor in (area_filtro, seccion_filtro, cargo_filtro, tipo_contrato_filtro, faltantes)
        if valor
    )

    contexto = {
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
        'filtros_avanzados_activos': filtros_avanzados_activos,
        'estado_choices': Colaborador.ESTADO_CHOICES_FILTRO,
        'kpis': kpis,
        'kpis_contratos': kpis_contratos,
        'rol_privado_filtro': rol_privado_filtro,
        'finiquitados_mes_filtro': finiquitados_mes_filtro,
        'puede_ver_prescindibles': puede_ver_prescindibles,
        'vista_activa': vista_activa,
        'prescindibles_standalone': False,
    }

    if puede_ver_prescindibles:
        contexto.update(obtener_contexto_prescindibles(request, use_prefixed=True))

    return render(request, 'dotacion/index.html', contexto)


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
            from apps.administracion_finanzas.personas.models import Temporada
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
    nacionalidad_raw = (
        colaboradores_demografia.exclude(nacionalidad__isnull=True)
        .exclude(nacionalidad='')
        .values('nacionalidad')
        .annotate(total=Count('rut'))
    )
    nacionalidad_consolidada = {}
    for item in nacionalidad_raw:
        clave = normalizar_nacionalidad(item['nacionalidad']) or 'OTRA'
        nacionalidad_consolidada[clave] = nacionalidad_consolidada.get(clave, 0) + item['total']
    nacionalidad_data = [
        {'nacionalidad': k, 'total': v}
        for k, v in sorted(nacionalidad_consolidada.items(), key=lambda x: (-x[1], x[0]))
    ]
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

    from apps.administracion_finanzas.personas.servicios import obtener_historial_laboral_completo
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

    from apps.administracion_finanzas.personas.servicios import obtener_historial_laboral_completo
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
                from apps.administracion_finanzas.personas.servicios import anular_contratacion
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

