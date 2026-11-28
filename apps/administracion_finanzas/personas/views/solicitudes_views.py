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

from .common import error_interno, obtener_estructura_organizacional_completa, obtener_estructura_ubicaciones, _url_retorno_segura
from .candidatos_views import (
    asignar_avatares,
    es_ficha_descartada,
    leer_resolucion_conflictos,
    motivo_reincorporacion_valido,
    registrar_reincorporacion_descartado,
    respuesta_motivo_reincorporacion_faltante,
    solicitud_activa_en_conflicto,
)

@login_required
@group_required('Reclutamiento')
def crear_solicitud(request):
    if not tiene_permiso(request.user, 'reclutamiento.crear_solicitud'):
        messages.error(request, 'No tienes permiso para crear solicitudes de dotación.')
        return redirect('lista_solicitudes')

    temp_activa = obtener_temporada_activa(request)
    solicitante = f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username

    # Agregar cargos a una sección ya existente: su encabezado no se toca.
    seccion_existente = None
    seccion_id = request.GET.get('solicitud_seccion', '').strip()
    if seccion_id.isdigit():
        seccion_existente = SolicitudSeccion.objects.filter(pk=seccion_id).first()
        if seccion_existente is None or seccion_existente.estado not in SolicitudSeccion.ESTADOS_ACTIVOS:
            # Solo se agregan cargos a secciones pendientes o abiertas. En vez de
            # una página "Not Found", se avisa el motivo y se abre una solicitud nueva.
            if seccion_existente is None:
                aviso = f'La sección N° {seccion_id} no existe.'
            else:
                aviso = (
                    f'La sección N° {seccion_id} está {seccion_existente.get_estado_display().lower()} '
                    'y ya no admite nuevos cargos.'
                )
            messages.warning(
                request,
                f'{aviso} Este formulario crea una solicitud nueva: al guardarla recibirá el siguiente número disponible.',
            )
            return redirect('crear_solicitud')

    # El ingreso es por sección (el mandante): un encabezado común y una línea
    # por cargo. Cada línea es una SolicitudDotacion con su link de postulación.
    if request.method == 'POST':
        form = None if seccion_existente else SolicitudSeccionForm(request.POST)
        lineas = LineasCargoFormSet(request.POST, prefix='cargos')
        formularios = None
        encabezado_valido = seccion_existente is not None or form.is_valid()
        if encabezado_valido and lineas.is_valid():
            formularios = construir_formularios_por_linea(seccion_existente or form, lineas)

        if formularios:
            with transaction.atomic():
                if seccion_existente:
                    seccion_obj = seccion_existente
                else:
                    seccion_obj = form.save(commit=False)
                    seccion_obj.solicitante = solicitante
                    if not seccion_obj.temporada_id and temp_activa:
                        seccion_obj.temporada = temp_activa
                    seccion_obj.save()
                for formulario in formularios:
                    solicitud = formulario.save(commit=False)
                    solicitud.solicitud_seccion = seccion_obj
                    solicitud.solicitante = seccion_obj.solicitante
                    solicitud.temporada = seccion_obj.temporada
                    solicitud.estado = seccion_obj.estado
                    solicitud.save()
            cantidad = len(formularios)
            nombre_seccion = seccion_obj.seccion or 'SIN SECCIÓN'
            if seccion_existente:
                messages.success(request, f'¡Se agregaron {cantidad} cargo(s) a la sección {nombre_seccion}!')
            else:
                messages.success(request, f'¡Solicitud de la sección {nombre_seccion} creada con {cantidad} cargo(s)!')
            return redirect('lista_solicitudes')
        messages.error(request, 'Por favor completa todos los campos requeridos.')
    else:
        form = None
        if not seccion_existente:
            inicial = {'temporada': temp_activa} if temp_activa else {}
            form = SolicitudSeccionForm(initial=inicial)
        lineas = LineasCargoFormSet(prefix='cargos')

    return render(request, 'reclutamiento/crear_solicitud.html', {
        'modo': 'agregar' if seccion_existente else 'crear',
        'form': form,
        'lineas': lineas,
        'seccion_obj': seccion_existente,
        'temporada_activa': temp_activa,
        'estructura_json': json.dumps(obtener_estructura_organizacional_completa())
    })


@login_required
@group_required('Reclutamiento')
def editar_seccion(request, pk):
    """Edita los datos comunes de una sección y los propaga a todos sus cargos."""
    if not tiene_permiso(request.user, 'reclutamiento.crear_solicitud'):
        messages.error(request, 'No tienes permiso para editar solicitudes de dotación.')
        return redirect('lista_solicitudes')

    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    if request.method == 'POST':
        form = SolicitudSeccionForm(request.POST, instance=seccion_obj)
        if form.is_valid():
            with transaction.atomic():
                seccion_obj = form.save()
                seccion_obj.propagar_a_cargos()
                # El responsable de charla y el reclutador también viven en la
                # ficha de cada postulante de la sección.
                postulantes = Candidato.objects.filter(solicitud_asociada__solicitud_seccion=seccion_obj)
                postulantes.update(responsable_charla=seccion_obj.responsable_charla)
                if seccion_obj.reclutador_id:
                    postulantes.update(asignado_a=seccion_obj.reclutador)
            messages.success(request, f'¡Sección {seccion_obj.seccion or "SIN SECCIÓN"} actualizada en todos sus cargos!')
            return redirect('lista_solicitudes')
        messages.error(request, 'Por favor completa todos los campos requeridos.')
    else:
        form = SolicitudSeccionForm(instance=seccion_obj)

    return render(request, 'reclutamiento/crear_solicitud.html', {
        'modo': 'editar_seccion',
        'form': form,
        'seccion_obj': seccion_obj,
        'temporada_activa': seccion_obj.temporada or obtener_temporada_activa(request),
        'estructura_json': json.dumps(obtener_estructura_organizacional_completa()),
    })


@method_decorator([login_required, group_required('Reclutamiento')], name='dispatch')
class SolicitudDotacionUpdateView(UpdateView):
    """
    Edita los datos propios de un cargo (cargo, turno, contrato, centro de
    costo y vacantes). Lo común se edita en su sección con `editar_seccion`.
    """
    model = SolicitudDotacion
    form_class = CargoEdicionForm
    template_name = 'reclutamiento/crear_solicitud.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['modo'] = 'editar_cargo'
        context['cargo_obj'] = self.object
        context['seccion_obj'] = self.object.solicitud_seccion
        context['temporada_activa'] = self.object.temporada or obtener_temporada_activa(self.request)
        context['estructura_json'] = json.dumps(obtener_estructura_organizacional_completa())
        return context

    def form_valid(self, form):
        # La jerarquía cargo -> sección se valida igual que al crear: combinando
        # la línea con los datos comunes de la sección.
        completo = validar_linea(datos_compartidos(self.object.solicitud_seccion), form, instance=self.object)
        if completo is None:
            return self.form_invalid(form)
        self.object = completo.save()
        messages.success(self.request, f'¡Cargo #{self.object.id} actualizado exitosamente!')
        return redirect('lista_solicitudes')

    def form_invalid(self, form):
        messages.error(self.request, 'Por favor completa todos los campos requeridos.')
        return super().form_invalid(form)

@login_required
@group_required('Reclutamiento')
def eliminar_solicitud(request, pk):
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    if request.method == 'POST':
        solicitud_id = eliminar_solicitud_dotacion(solicitud, request.user)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'success', 'message': f'¡Solicitud #{solicitud_id} eliminada exitosamente!'})
        messages.success(request, f'¡Solicitud #{solicitud_id} eliminada exitosamente!')
        return redirect('lista_solicitudes')
    return HttpResponse("Método no permitido", status=405)


@login_required
@group_required('Reclutamiento')
@require_POST
def eliminar_cargos_lote(request):
    """
    Elimina uno o más cargos de su sección. Sus postulantes vuelven a la Base
    General; si una sección queda sin cargos, se elimina también.
    """
    ids = [int(x) for x in request.POST.get('solicitudes_ids', '').split(',') if x.strip().isdigit()]
    cargos = list(SolicitudDotacion.objects.filter(id__in=ids).select_related('solicitud_seccion'))
    if not cargos:
        messages.error(request, 'No hay cargos seleccionados para eliminar.')
        return redirect('lista_solicitudes')

    with transaction.atomic():
        for cargo in cargos:
            eliminar_solicitud_dotacion(cargo, request.user)

    nombres = ', '.join(c.cargo for c in cargos[:3]) + ('…' if len(cargos) > 3 else '')
    messages.success(request, f'Se eliminaron {len(cargos)} cargo(s): {nombres}. Sus postulantes volvieron a la Base General.')
    return redirect('lista_solicitudes')


@login_required
@group_required('Reclutamiento')
def api_responsables_charla(request):
    """
    API para listar relatores de charla activos o crear un nuevo relator rápidamente.
    """
    if request.method == 'POST':
        form = ResponsableCharlaForm(request.POST)
        if form.is_valid():
            responsable = form.save()
            return JsonResponse({
                'ok': True,
                'id': responsable.id,
                'nombre': responsable.nombre,
                'cargo': responsable.cargo or '',
                'rut': responsable.rut or '',
                'texto': str(responsable)
            })
        errores = {k: v[0] for k, v in form.errors.items()}
        return JsonResponse({'ok': False, 'errores': errores}, status=400)

    responsables = ResponsableCharla.objects.filter(activo=True).order_by('nombre')
    data = [
        {
            'id': r.id,
            'nombre': r.nombre,
            'cargo': r.cargo or '',
            'rut': r.rut or '',
            'texto': str(r)
        }
        for r in responsables
    ]
    return JsonResponse({'ok': True, 'responsables': data})


@login_required
@group_required('Reclutamiento')
def api_asignar_responsable_charla_solicitud(request, pk):
    """
    Asigna o actualiza el responsable de charla a una solicitud y lo propaga a sus candidatos.
    """
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    if request.method == 'POST':
        responsable_id = request.POST.get('responsable_charla_id', '').strip()
        responsable = None
        if responsable_id:
            responsable = get_object_or_404(ResponsableCharla, pk=responsable_id)

        # El responsable es de la sección mandante: se aplica a todos sus cargos.
        actualizados = _asignar_responsable_charla_a_seccion(solicitud.solicitud_seccion, responsable)

        return JsonResponse({
            'ok': True,
            'mensaje': f'Responsable de charla actualizado para la solicitud #{solicitud.id}.',
            'responsable_nombre': str(responsable) if responsable else 'Sin asignar',
            'actualizados': actualizados
        })
    return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)


def calcular_kpis_solicitudes_cerradas(solicitudes_qs):
    """
    Calcula los KPIs consolidados para un conjunto de solicitudes cerradas,
    respetando los filtros de fecha, búsqueda y temporada.
    """
    solicitudes = list(solicitudes_qs.prefetch_related('fotos'))
    total_solicitudes = len(solicitudes)
    if total_solicitudes == 0:
        return {
            'total_solicitudes': 0,
            'total_vacantes': 0,
            'total_contratados': 0,
            'cobertura_promedio': 0,
            'tiempo_promedio_cierre': 0,
            'completas': 0,
            'parciales': 0,
            'canceladas': 0,
            'porcentaje_completas': 0,
            'total_postulantes': 0,
            'total_llamados': 0,
            'total_asistentes': 0,
            'tasa_asistencia': 0,
            'tasa_conversion': 0,
        }

    total_vacantes = sum(s.requeridos for s in solicitudes)
    total_contratados = 0
    total_postulantes = 0
    total_llamados = 0
    total_asistentes = 0
    dias_totales = 0
    solicitudes_con_dias = 0
    completas = 0
    parciales = 0
    canceladas = 0

    for s in solicitudes:
        contratados = s.contratados_count
        total_contratados += contratados
        total_postulantes += s.postulantes_count
        total_llamados += s.llamados_count
        total_asistentes += s.asistentes_count

        if s.motivo_cierre == 'COMPLETA':
            completas += 1
        elif s.motivo_cierre == 'PARCIAL':
            parciales += 1
        else:
            canceladas += 1

        dias = s.dias_proceso
        dias_totales += dias
        solicitudes_con_dias += 1

    cobertura = round((total_contratados / total_vacantes * 100), 1) if total_vacantes > 0 else 0
    tiempo_promedio = round(dias_totales / solicitudes_con_dias, 1) if solicitudes_con_dias > 0 else 0
    pct_completas = round((completas / total_solicitudes * 100), 1) if total_solicitudes > 0 else 0
    tasa_asistencia = round((total_asistentes / total_llamados * 100), 1) if total_llamados > 0 else 0
    tasa_conversion = round((total_contratados / total_postulantes * 100), 1) if total_postulantes > 0 else 0

    # Metricas de contratacion de Ex Colaboradores vs Nuevos
    from apps.administracion_finanzas.rrhh.rut import limpiar_rut, rut_variantes
    ruts_contratados = []
    for s in solicitudes:
        if s.tiene_foto:
            for f in s.fotos.all():
                if f.estado_final == 'CONTRATADO':
                    ruts_contratados.append((limpiar_rut(f.rut).lstrip('0'), (f.origen_postulacion or '').upper()))
        else:
            for c in s.candidato_set.filter(estado='CONTRATADO'):
                ruts_contratados.append((limpiar_rut(c.rut).lstrip('0'), (c.origen_postulacion or '').upper()))

    total_contratados_ex = 0
    if ruts_contratados:
        ruts_limpios = {r[0] for r in ruts_contratados if r[0]}
        variantes_totales = set()
        for r in ruts_limpios:
            variantes_totales.update(rut_variantes(r))

        cands_con_temporadas = set(
            limpiar_rut(r).lstrip('0')
            for r in Candidato.objects.filter(
                rut__in=variantes_totales,
                cantidad_temporadas__gt=0
            ).values_list('rut', flat=True)
        )
        cands_finiquitados = set(
            limpiar_rut(r).lstrip('0')
            for r in Candidato.objects.filter(
                rut__in=variantes_totales,
                estado_ficha='FINIQUITADO'
            ).values_list('rut', flat=True)
        )
        ex_colabs_set = cands_con_temporadas | cands_finiquitados

        for r_clean, origen in ruts_contratados:
            if r_clean in ex_colabs_set or 'FINIQUITADO' in origen or 'COLABORADOR' in origen:
                total_contratados_ex += 1

    total_contratados_nuevos = max(0, total_contratados - total_contratados_ex)
    tasa_recontratacion = round((total_contratados_ex / total_contratados * 100), 1) if total_contratados > 0 else 0
    tasa_nuevos = round((total_contratados_nuevos / total_contratados * 100), 1) if total_contratados > 0 else 0

    return {
        'total_solicitudes': total_solicitudes,
        'total_vacantes': total_vacantes,
        'total_contratados': total_contratados,
        'cobertura_promedio': cobertura,
        'tiempo_promedio_cierre': tiempo_promedio,
        'completas': completas,
        'parciales': parciales,
        'canceladas': canceladas,
        'porcentaje_completas': pct_completas,
        'total_postulantes': total_postulantes,
        'total_llamados': total_llamados,
        'total_asistentes': total_asistentes,
        'tasa_asistencia': tasa_asistencia,
        'tasa_conversion': tasa_conversion,
        'total_contratados_ex': total_contratados_ex,
        'total_contratados_nuevos': total_contratados_nuevos,
        'tasa_recontratacion': tasa_recontratacion,
        'tasa_nuevos': tasa_nuevos,
    }


def agrupar_solicitudes_por_seccion(solicitudes):
    """
    Agrupa cargos (SolicitudDotacion) bajo su sección mandante con totales.

    Se agrupa por la entidad `SolicitudSeccion`, no por nombre: dos gerencias
    pueden tener secciones homónimas y una misma sección puede pedir personal
    en requerimientos distintos.
    """
    grupos = {}
    for s in solicitudes:
        llave = s.solicitud_seccion_id
        grupo = grupos.get(llave)
        if grupo is None:
            seccion_obj = s.solicitud_seccion
            grupo = {
                'seccion_obj': seccion_obj,
                'id': seccion_obj.id,
                'area': seccion_obj.area or '',
                'seccion': (seccion_obj.seccion or '').strip() or None,
                'solicitudes': [],
                'vacantes': 0,
                'citados': 0,
                'confirmaron': 0,
                'asistieron': 0,
                'contratados': 0,
                'hombres': 0,
                'mujeres': 0,
                'otros_sexo': 0,
                'hombres_contratados': 0,
                'mujeres_contratadas': 0,
                'temporada_id': s.temporada_id,
                'faena_id': s.faena_id,
            }
            grupos[llave] = grupo

        cands = list(s.candidato_set.all())
        total_p = len(cands)
        s_hombres = sum(1 for c in cands if (c.sexo or '').upper() == 'MASCULINO')
        s_mujeres = sum(1 for c in cands if (c.sexo or '').upper() == 'FEMENINO')
        s_otros = total_p - (s_hombres + s_mujeres)
        s_hombres_cont = sum(1 for c in cands if (c.sexo or '').upper() == 'MASCULINO' and c.estado == 'CONTRATADO')
        s_mujeres_cont = sum(1 for c in cands if (c.sexo or '').upper() == 'FEMENINO' and c.estado == 'CONTRATADO')

        s.hombres_count = s_hombres
        s.mujeres_count = s_mujeres
        s.otros_sexo_count = s_otros
        s.hombres_pct = round(s_hombres / total_p * 100) if total_p > 0 else 0
        s.mujeres_pct = round(s_mujeres / total_p * 100) if total_p > 0 else 0
        s.hombres_contratados = s_hombres_cont
        s.mujeres_contratadas = s_mujeres_cont

        grupo['solicitudes'].append(s)
        grupo['vacantes'] += s.requeridos
        grupo['citados'] += s.llamados_count
        grupo['confirmaron'] += s.checkeados_count
        grupo['asistieron'] += s.asistentes_count
        grupo['contratados'] += s.contratados_count
        grupo['hombres'] += s_hombres
        grupo['mujeres'] += s_mujeres
        grupo['otros_sexo'] += s_otros
        grupo['hombres_contratados'] += s_hombres_cont
        grupo['mujeres_contratadas'] += s_mujeres_cont

    for grupo in grupos.values():
        vacantes = grupo['vacantes']
        grupo['porcentaje_cumplimiento'] = (
            min(100, round(grupo['contratados'] / vacantes * 100)) if vacantes > 0 else 0
        )
        total_sec = grupo['hombres'] + grupo['mujeres'] + grupo['otros_sexo']
        grupo['total_postulantes'] = total_sec
        grupo['hombres_pct'] = round(grupo['hombres'] / total_sec * 100) if total_sec > 0 else 0
        grupo['mujeres_pct'] = round(grupo['mujeres'] / total_sec * 100) if total_sec > 0 else 0

    return sorted(
        grupos.values(),
        key=lambda g: (g['seccion'] is None, g['seccion'] or '', g['area'], g['id']),
    )



def filtrar_solicitudes_dashboard(qs, params, tab):
    """
    Aplica los filtros del dashboard de solicitudes según la pestaña.

    - Activas: solo filtros del cargo (fechas, texto, turno). Los filtros por
      persona (RUT, nombre, charla, asiento, seguimiento) los aplica el
      navegador en vivo sobre la nómina completa, junto con sus conteos. Si el
      servidor también descartara cargos por ellos, al borrar el RUT buscado
      el resto de las solicitudes seguiría fuera de la página hasta recargar
      y parecería que se perdieron.
    - Cerradas: también por persona, buscando en la foto del proceso, que es
      donde queda la gente una vez que la solicitud libera sus fichas.
    """
    from datetime import datetime
    from ..models import AsignacionCharla, FotoSolicitud
    from ..servicios import filtrar_por_nombre, filtrar_por_rut

    def fecha(clave):
        try:
            return datetime.strptime(params.get(clave, '').strip(), '%Y-%m-%d').date()
        except ValueError:
            return None

    f_desde, f_hasta = fecha('fecha_desde'), fecha('fecha_hasta')
    if f_desde:
        if tab == 'cerradas':
            qs = qs.filter(Q(fecha_cierre__date__gte=f_desde) | Q(fecha_necesidad__gte=f_desde))
        else:
            qs = qs.filter(fecha_necesidad__gte=f_desde)
    if f_hasta:
        if tab == 'cerradas':
            qs = qs.filter(Q(fecha_cierre__date__lte=f_hasta) | Q(fecha_necesidad__lte=f_hasta))
        else:
            qs = qs.filter(fecha_necesidad__lte=f_hasta)

    q = params.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(cargo__icontains=q) | Q(area__icontains=q) |
            Q(seccion__icontains=q) | Q(solicitante__icontains=q)
        )

    q_turno = params.get('q_turno', '').strip()
    if q_turno:
        qs = qs.filter(turno__icontains=q_turno)

    if tab != 'cerradas':
        return qs

    q_cargo = params.get('q_cargo', '').strip()
    if q_cargo:
        qs = qs.filter(cargo__iexact=q_cargo)

    q_rut = params.get('q_rut', '').strip()
    if q_rut:
        sols_fichas = filtrar_por_rut(Candidato.objects.all(), q_rut).values('solicitud_asociada_id')
        sols_fotos = filtrar_por_rut(FotoSolicitud.objects.all(), q_rut).values('solicitud_id')
        qs = qs.filter(Q(id__in=sols_fichas) | Q(id__in=sols_fotos))

    q_nombre = params.get('q_nombre', '').strip()
    if q_nombre:
        sols_fichas = filtrar_por_nombre(Candidato.objects.all(), q_nombre).values('solicitud_asociada_id')
        fotos = FotoSolicitud.objects.all()
        for palabra in normalizar_texto_etl(q_nombre).split():
            fotos = fotos.filter(nombre_completo__icontains=palabra)
        qs = qs.filter(
            Q(id__in=sols_fichas) | Q(id__in=fotos.values('solicitud_id')) |
            Q(cargo__icontains=q_nombre) | Q(seccion__icontains=q_nombre) | Q(area__icontains=q_nombre)
        )

    q_charla = params.get('q_charla', '').strip()
    q_asiento = params.get('q_asiento', '').strip()
    if q_charla or q_asiento:
        asignaciones = AsignacionCharla.objects.all()
        if q_charla:
            asignaciones = asignaciones.filter(numero_charla__icontains=q_charla)
        if q_asiento:
            asignaciones = asignaciones.filter(numero_silla__iexact=q_asiento)
        qs = qs.filter(id__in=asignaciones.exclude(solicitud__isnull=True).values('solicitud_id'))

    q_seguimiento = params.get('q_seguimiento', '').strip()
    criterio_seguimiento = {
        'pendiente': dict(fue_llamado=False, confirmo_asistencia=False, se_presento=False),
        'fue_llamado': dict(fue_llamado=True, confirmo_asistencia=False, se_presento=False),
        'confirmo_asistencia': dict(confirmo_asistencia=True, se_presento=False),
        'se_presento': dict(se_presento=True),
    }.get(q_seguimiento)
    if criterio_seguimiento:
        qs = qs.filter(id__in=FotoSolicitud.objects.filter(**criterio_seguimiento).values('solicitud_id'))

    return qs


SESION_SOLICITUDES_TAB = 'reclutamiento_solicitudes_tab'
SESION_FILTROS_SOLICITUDES_ACTIVAS = 'reclutamiento_solicitudes_activas_filtros'
SESION_FILTROS_SOLICITUDES_CERRADAS = 'reclutamiento_solicitudes_cerradas_filtros'

MAPA_SESION_FILTROS_SOLICITUDES = {
    'activas': SESION_FILTROS_SOLICITUDES_ACTIVAS,
    'cerradas': SESION_FILTROS_SOLICITUDES_CERRADAS,
}

CLAVES_FILTRO_SOLICITUDES = (
    'fecha_desde', 'fecha_hasta', 'q', 'q_rut', 'q_nombre', 'q_cargo',
    'q_turno', 'q_charla', 'q_asiento', 'q_seguimiento', 'q_sexo'
)


@method_decorator([login_required, group_required('Reclutamiento')], name='dispatch')
class ListaSolicitudesView(ListView):
    model = SolicitudDotacion
    template_name = 'reclutamiento/lista_solicitudes.html'
    context_object_name = 'solicitudes'

    def get(self, request, *args, **kwargs):
        tab_param = request.GET.get('tab')
        if tab_param in ('activas', 'cerradas'):
            tab = tab_param
            request.session[SESION_SOLICITUDES_TAB] = tab
        else:
            tab = request.session.get(SESION_SOLICITUDES_TAB, 'activas')

        clave_sesion = MAPA_SESION_FILTROS_SOLICITUDES.get(tab, SESION_FILTROS_SOLICITUDES_ACTIVAS)

        # Manejo de limpieza explícita de filtros
        if request.GET.get('limpiar'):
            request.session.pop(clave_sesion, None)
            return redirect(f"{request.path}?tab={tab}")

        vienen_filtros = any(k in request.GET for k in CLAVES_FILTRO_SOLICITUDES)

        if vienen_filtros:
            filtros_activos = {}
            for k in CLAVES_FILTRO_SOLICITUDES:
                val = request.GET.get(k, '').strip()
                if val:
                    if k == 'q_sexo':
                        val = val.upper()
                    filtros_activos[k] = val

            if filtros_activos:
                request.session[clave_sesion] = filtros_activos
            else:
                request.session.pop(clave_sesion, None)
        else:
            filtros_guardados = request.session.get(clave_sesion)
            if filtros_guardados and any(filtros_guardados.values()):
                params = request.GET.copy()
                params['tab'] = tab
                for k, v in filtros_guardados.items():
                    if v and k not in params:
                        params[k] = v
                return redirect(f"{request.path}?{params.urlencode()}")
            elif 'tab' not in request.GET and tab != 'activas':
                return redirect(f"{request.path}?tab={tab}")

        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        tab = self.request.GET.get('tab', 'activas')
        temp_activa = obtener_temporada_activa(self.request)

        qs = SolicitudDotacion.objects.select_related(
            'temporada', 'faena', 'cerrado_por', 'solicitud_seccion', 'solicitud_seccion__faena', 'solicitud_seccion__responsable_charla',
            'solicitud_seccion__reclutador',
        ).prefetch_related('candidato_set', 'fotos')

        if temp_activa:
            qs = qs.filter(temporada=temp_activa)
        qs = filtrar_solicitudes_dashboard(qs, self.request.GET, tab)

        if tab == 'cerradas':
            return qs.filter(estado__in=['CERRADA', 'RECHAZADA']).order_by('-fecha_cierre', '-fecha_creacion')
        return qs.filter(estado__in=['ABIERTA', 'PENDIENTE']).order_by('area', 'seccion', 'cargo', '-fecha_creacion')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tab = self.request.GET.get('tab', 'activas')
        fecha_desde = self.request.GET.get('fecha_desde', '').strip()
        fecha_hasta = self.request.GET.get('fecha_hasta', '').strip()
        q = self.request.GET.get('q', '').strip()
        q_rut = self.request.GET.get('q_rut', '').strip()
        q_nombre = self.request.GET.get('q_nombre', '').strip()
        q_cargo = self.request.GET.get('q_cargo', '').strip()
        q_charla = self.request.GET.get('q_charla', '').strip()
        q_asiento = self.request.GET.get('q_asiento', '').strip()
        q_seguimiento = self.request.GET.get('q_seguimiento', '').strip()
        q_sexo = self.request.GET.get('q_sexo', '').strip().upper()
        context['query_sexo'] = q_sexo

        temp_activa = obtener_temporada_activa(self.request)

        base_qs = SolicitudDotacion.objects.all()
        if temp_activa:
            base_qs = base_qs.filter(temporada=temp_activa)
        q_turno = self.request.GET.get('q_turno', '').strip()

        estados_tab = ['CERRADA', 'RECHAZADA'] if tab == 'cerradas' else ['ABIERTA', 'PENDIENTE']
        qs_tab = base_qs.filter(estado__in=estados_tab)

        cargos_qs = list(
            qs_tab.exclude(cargo__isnull=True)
            .exclude(cargo='')
            .values_list('cargo', flat=True)
            .distinct()
        )
        if q_cargo and q_cargo not in cargos_qs:
            cargos_qs.append(q_cargo)
        context['cargos_solicitudes'] = sorted(list(set(filter(None, (c.strip() for c in cargos_qs)))))

        turnos_sol_qs = list(
            qs_tab.exclude(turno__isnull=True)
            .exclude(turno='')
            .values_list('turno', flat=True)
            .distinct()
        )
        if q_turno and q_turno not in turnos_sol_qs:
            turnos_sol_qs.append(q_turno)
        context['turnos_solicitudes'] = sorted(list(set(filter(None, (t.strip() for t in turnos_sol_qs)))))

        context['tab_actual'] = tab
        context['fecha_desde'] = fecha_desde
        context['fecha_hasta'] = fecha_hasta
        context['query_q'] = q
        context['query_rut'] = q_rut
        context['query_nombre'] = q_nombre
        context['query_cargo'] = q_cargo
        context['query_turno'] = q_turno
        context['query_charla'] = q_charla
        context['query_asiento'] = q_asiento
        context['query_seguimiento'] = q_seguimiento
        context['temporada_activa'] = temp_activa
        # La solicitud es la sección: se cuentan secciones, no cargos.
        context['total_activas'] = (
            filtrar_solicitudes_dashboard(base_qs, self.request.GET, 'activas')
            .filter(estado__in=['ABIERTA', 'PENDIENTE']).values('solicitud_seccion').distinct().count()
        )
        context['total_cerradas'] = (
            filtrar_solicitudes_dashboard(base_qs, self.request.GET, 'cerradas')
            .filter(estado__in=['CERRADA', 'RECHAZADA']).values('solicitud_seccion').distinct().count()
        )
        context['motivos_cierre'] = SolicitudDotacion.MOTIVOS_CIERRE
        from ..servicios import obtener_metricas_base_general
        temporada_id = str(temp_activa.id) if temp_activa else None
        metricas_base = obtener_metricas_base_general(temporada_id=temporada_id)
        context['metricas_base'] = metricas_base
        context['candidatos_base_count'] = metricas_base['total']
        if tab == 'cerradas':
            context['kpis_cerradas'] = calcular_kpis_solicitudes_cerradas(self.get_queryset())
            context['secciones_cerradas'] = agrupar_solicitudes_por_seccion(context['solicitudes'])
        else:
            context['secciones_activas'] = agrupar_solicitudes_por_seccion(context['solicitudes'])
            # Fotografías y charla/silla de los postulantes desplegables de cada cargo
            postulantes = [c for s in context['solicitudes'] for c in s.candidato_set.all()]
            asignar_avatares(postulantes)
            from ..models import AsignacionCharla
            asigs_qs = list(AsignacionCharla.objects.filter(candidato_id__in=[c.id for c in postulantes]))
            asignaciones_sol = {(a.candidato_id, a.solicitud_id): a for a in asigs_qs if a.solicitud_id}
            asignaciones_fecha = {(a.candidato_id, a.fecha): a for a in asigs_qs}
            for s in context['solicitudes']:
                for c in s.candidato_set.all():
                    c.asignacion_charla = asignaciones_sol.get((c.id, s.id)) or asignaciones_fecha.get((c.id, s.fecha_necesidad))
            # Observaciones de la bitácora de cada postulante, para leerlas en
            # la nómina sin tener que abrir ficha por ficha.
            from ..models import EventoCandidato
            observaciones = {}
            eventos = (
                EventoCandidato.objects.filter(candidato_id__in=[c.id for c in postulantes])
                .exclude(descripcion='')
                .select_related('creado_por')
                .only('candidato_id', 'tipo_evento', 'titulo', 'descripcion', 'fecha_evento',
                      'creado_por__username', 'creado_por__first_name', 'creado_por__last_name')
                .order_by('-fecha_evento', '-fecha_creacion')
            )
            for evento in eventos:
                observaciones.setdefault(evento.candidato_id, []).append(evento)
            for c in postulantes:
                lista = observaciones.get(c.id, [])
                c.observaciones_count = len(lista)
                c.ultima_observacion = lista[0] if lista else None
            # Para asignar responsable a los postulantes desplegados en cada cargo
            from django.contrib.auth.models import User
            context['reclutadores'] = list(User.objects.filter(groups__name='Reclutamiento'))
        return context


@login_required
@group_required('Reclutamiento')
def api_conteo_base_general(request):
    """
    Conteo actual de la Base General para refrescar el contador del dashboard
    sin recargar la página, desglosando postulantes y finiquitados acotado a la temporada activa.
    """
    temporada_id = request.GET.get('temporada', '').strip()
    if not temporada_id:
        temp_activa = obtener_temporada_activa(request)
        if temp_activa:
            temporada_id = str(temp_activa.id)

    from ..servicios import obtener_metricas_base_general
    metricas = obtener_metricas_base_general(temporada_id=temporada_id)
    return JsonResponse({
        'status': 'success',
        'total': metricas['total'],
        'postulantes': metricas['postulantes'],
        'finiquitados': metricas['finiquitados'],
        'ex_colaboradores': metricas.get('ex_colaboradores', metricas['finiquitados']),
        'bloqueados': metricas['bloqueados'],
        'descartados': metricas.get('descartados', 0),
    })


@login_required
@group_required('Reclutamiento')
@require_POST
def cerrar_solicitud(request, pk):
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    
    if request.content_type == 'application/json':
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            data = {}
        motivo = data.get('motivo', 'COMPLETA')
        observaciones = data.get('observaciones', '')
        liberar_restantes = data.get('liberar_restantes', True)
        es_json = True
    else:
        motivo = request.POST.get('motivo', 'COMPLETA')
        observaciones = request.POST.get('observaciones', '')
        liberar_restantes = request.POST.get('liberar_restantes') in ('true', '1', 'on', True)
        es_json = False

    resultado = cerrar_solicitud_manual(
        solicitud=solicitud,
        usuario=request.user,
        motivo=motivo,
        observaciones=observaciones,
        liberar_no_contratados=liberar_restantes
    )

    if es_json:
        return JsonResponse({'status': 'success', 'resultado': resultado, 'message': f'Solicitud #{solicitud.id} cerrada exitosamente.'})
    
    messages.success(request, f'Solicitud #{solicitud.id} ({solicitud.cargo}) cerrada exitosamente.')
    next_url = request.POST.get('next') or reverse('lista_solicitudes') + '?tab=cerradas'
    return redirect(next_url)


@login_required
@group_required('Reclutamiento')
@require_POST
def cerrar_solicitudes_lote(request):
    """
    Cierra varias solicitudes activas de una vez (ej: todos los cargos de una sección).

    El motivo 'AUTO' deja que `cerrar_solicitud_manual` lo deduzca de la
    cobertura de cada solicitud (completa, parcial o cancelada), porque en un
    lote cada cargo puede haber quedado en una situación distinta.
    """
    ids = [
        int(x) for x in request.POST.get('solicitudes_ids', '').split(',')
        if x.strip().isdigit()
    ]
    motivo = request.POST.get('motivo', 'AUTO')
    if motivo == 'AUTO':
        motivo = ''
    observaciones = request.POST.get('observaciones', '')
    liberar_restantes = request.POST.get('liberar_restantes') in ('true', '1', 'on')
    next_url = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = reverse('lista_solicitudes') + '?tab=cerradas'

    solicitudes = list(
        SolicitudDotacion.objects.filter(id__in=ids, estado__in=['ABIERTA', 'PENDIENTE']).order_by('id')
    )
    if not solicitudes:
        messages.error(request, 'No hay solicitudes activas seleccionadas para cerrar.')
        return redirect(next_url)

    with transaction.atomic():
        for solicitud in solicitudes:
            cerrar_solicitud_manual(
                solicitud=solicitud,
                usuario=request.user,
                motivo=motivo,
                observaciones=observaciones,
                liberar_no_contratados=liberar_restantes,
            )

    messages.success(request, f'Se cerraron {len(solicitudes)} solicitudes exitosamente.')
    return redirect(next_url)


# ==========================================
@login_required
@group_required('Reclutamiento')
@require_POST
def reabrir_solicitud(request, pk):
    """
    Reabre una solicitud de dotación cerrada:
    - Mantiene a los contratados.
    - Reincorpora a los postulantes devueltos a Base General con su seguimiento.
    - Vuelve a activar la solicitud y su sección mandante.
    """
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    es_json = request.content_type == 'application/json'

    if solicitud.estado != 'CERRADA':
        msg = f'La solicitud #{solicitud.id} no está cerrada.'
        if es_json:
            return JsonResponse({'status': 'error', 'message': msg}, status=400)
        messages.warning(request, msg)
        return redirect(reverse('lista_candidatos') + f'?solicitud={solicitud.id}')

    resultado = reabrir_solicitud_manual(solicitud=solicitud, usuario=request.user)

    msg = f'Solicitud #{solicitud.id} ({solicitud.cargo}) reabierta exitosamente. Se reincorporaron {resultado["reincorporados_count"]} postulantes.'
    if es_json:
        return JsonResponse({'status': 'success', 'resultado': resultado, 'message': msg})

    messages.success(request, msg)
    next_url = request.POST.get('next')
    if not next_url or not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = reverse('lista_candidatos') + f'?solicitud={solicitud.id}'
    return redirect(next_url)


@login_required
@group_required('Reclutamiento')
@require_POST
def reabrir_solicitudes_lote(request):
    """
    Reabre varias solicitudes cerradas a la vez.
    """
    ids = [
        int(x) for x in request.POST.get('solicitudes_ids', '').split(',')
        if x.strip().isdigit()
    ]
    next_url = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = reverse('lista_solicitudes') + '?tab=activas'

    solicitudes = list(
        SolicitudDotacion.objects.filter(id__in=ids, estado='CERRADA').order_by('id')
    )
    if not solicitudes:
        messages.error(request, 'No hay solicitudes cerradas seleccionadas para reabrir.')
        return redirect(next_url)

    total_reincorporados = 0
    with transaction.atomic():
        for solicitud in solicitudes:
            res = reabrir_solicitud_manual(solicitud=solicitud, usuario=request.user)
            total_reincorporados += res.get('reincorporados_count', 0)

    messages.success(request, f'Se reabrieron {len(solicitudes)} solicitudes exitosamente ({total_reincorporados} postulantes reincorporados).')
    return redirect(next_url)


# ==========================================
# ACCIONES DE LA SECCIÓN (MANDANTE)
# ==========================================


@login_required
@group_required('Reclutamiento')
@require_POST
def cerrar_seccion(request, pk):
    """Cierra la sección completa con todos sus cargos abiertos."""
    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    motivo = request.POST.get('motivo', 'AUTO')
    resultado = cerrar_seccion_manual(
        seccion_obj,
        usuario=request.user,
        motivo='' if motivo == 'AUTO' else motivo,
        observaciones=request.POST.get('observaciones', ''),
        liberar_no_contratados=request.POST.get('liberar_restantes') in ('true', '1', 'on'),
    )
    messages.success(
        request,
        f'Sección {seccion_obj.seccion or "SIN SECCIÓN"} cerrada ({resultado["cargos_cerrados"]} cargo(s)).',
    )
    return redirect(_url_retorno_segura(request, reverse('lista_solicitudes') + '?tab=cerradas'))


@login_required
@group_required('Reclutamiento')
@require_POST
def eliminar_seccion_view(request, pk):
    """Elimina la sección y sus cargos; los postulantes vuelven a la Base General."""
    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    nombre = seccion_obj.seccion or 'SIN SECCIÓN'
    cantidad = eliminar_seccion(seccion_obj, request.user)
    messages.success(request, f'Sección {nombre} eliminada junto a sus {cantidad} cargo(s).')
    return redirect('lista_solicitudes')


def _asignar_responsable_charla_a_seccion(seccion_obj, responsable):
    """Fija el responsable en la sección, sus cargos y las fichas de sus postulantes."""
    with transaction.atomic():
        seccion_obj.responsable_charla = responsable
        seccion_obj.save(update_fields=['responsable_charla'])
        seccion_obj.cargos.update(responsable_charla=responsable)
        return Candidato.objects.filter(solicitud_asociada__solicitud_seccion=seccion_obj).update(
            responsable_charla=responsable
        )


@login_required
@group_required('Reclutamiento')
@require_POST
def api_asignar_responsable_charla_seccion(request, pk):
    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    responsable_id = request.POST.get('responsable_charla_id', '').strip()
    responsable = get_object_or_404(ResponsableCharla, pk=responsable_id) if responsable_id else None
    actualizados = _asignar_responsable_charla_a_seccion(seccion_obj, responsable)
    return JsonResponse({
        'ok': True,
        'mensaje': f'Responsable de charla actualizado para la sección {seccion_obj.seccion or "SIN SECCIÓN"}.',
        'responsable_nombre': str(responsable) if responsable else 'Sin asignar',
        'actualizados': actualizados,
    })


@login_required
@group_required('Reclutamiento')
@require_POST
def api_asignar_reclutador_seccion(request, pk):
    """Fija el reclutador de la sección y lo asigna a todos sus postulantes."""
    from django.contrib.auth.models import User

    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    usuario_id = (request.POST.get('usuario_id') or '').strip()
    reclutador = None
    if usuario_id:
        reclutador = get_object_or_404(User, pk=usuario_id, groups__name='Reclutamiento')

    with transaction.atomic():
        seccion_obj.reclutador = reclutador
        seccion_obj.save(update_fields=['reclutador'])
        actualizados = Candidato.objects.filter(
            solicitud_asociada__solicitud_seccion=seccion_obj
        ).update(asignado_a=reclutador)

    nombre = (reclutador.get_full_name() or reclutador.username) if reclutador else 'Sin asignar'
    return JsonResponse({
        'ok': True,
        'mensaje': f'Reclutador de la sección {seccion_obj.seccion or "SIN SECCIÓN"}: {nombre}.',
        'actualizados': actualizados,
    })


@login_required
@group_required('Reclutamiento')
def reporte_historico_seccion(request, pk):
    """Resultado consolidado de una sección con su desglose por cargo."""
    seccion_obj = get_object_or_404(
        SolicitudSeccion.objects.prefetch_related('cargos__candidato_set', 'cargos__fotos'), pk=pk
    )
    filas = []
    for cargo in seccion_obj.cargos.all().order_by('cargo', 'id'):
        _registros, metricas, es_foto = participantes_de_solicitud(cargo)
        filas.append({'cargo': cargo, 'metricas': metricas, 'es_foto': es_foto})

    return render(request, 'reclutamiento/reporte_historico_seccion.html', {
        'seccion_obj': seccion_obj,
        'filas': filas,
        'kpis': calcular_kpis_solicitudes_cerradas(seccion_obj.cargos.all()),
    })


@login_required
@group_required('Reclutamiento')
def api_previsualizar_cierre_solicitud(request, pk):
    """
    Entrega el listado clasificado de candidatos antes de cerrar una solicitud:
    - contratados: Los que quedarán en Dotación (Vigentes).
    - no_contratados: Los que volverán a la Base General (indicando si como Postulante o Ex Colaborador).
    """
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    candidatos = list(solicitud.candidato_set.all())

    contratados = []
    no_contratados = []

    for c in candidatos:
        nombre = c.nombre_completo or f"{c.nombres or ''} {c.primer_apellido or ''}".strip() or "Sin nombre"
        if c.estado == 'CONTRATADO':
            contratados.append({
                'id': c.id,
                'rut': c.rut,
                'nombre': nombre,
                'estado': 'CONTRATADO',
                'destino': 'Queda en Dotación Activa (Vigente)',
            })
        else:
            es_ex_colaborador = (
                c.origen_postulacion == 'FINIQUITADO'
                or (c.estado_ficha and c.estado_ficha.upper() == 'FINIQUITADO')
                or Colaborador.objects.filter(rut__in=rut_variantes(c.rut)).exists()
            )
            tipo_retorno = 'Ex Colaborador' if es_ex_colaborador else 'Postulante'
            no_contratados.append({
                'id': c.id,
                'rut': c.rut,
                'nombre': nombre,
                'estado': c.get_estado_display(),
                'tipo_retorno': tipo_retorno,
                'destino': f'Retorna a Base General como {tipo_retorno}',
            })

    return JsonResponse({
        'status': 'success',
        'solicitud': {
            'id': solicitud.id,
            'cargo': solicitud.cargo,
            'area': solicitud.area,
            'cantidad_solicitada': solicitud.requeridos,
            'cupo_citacion': solicitud.cantidad,
            'total_participantes': len(candidatos),
            'total_contratados': len(contratados),
            'total_no_contratados': len(no_contratados),
        },
        'contratados': contratados,
        'no_contratados': no_contratados,
    })



def participantes_de_solicitud(solicitud):
    """
    Quiénes pasaron por la solicitud, y con qué métricas.

    Si ya tiene foto, manda la foto: es el registro congelado del proceso y no
    cambia aunque las personas sigan su camino después. Mientras la solicitud
    está abierta se calcula en vivo sobre las fichas.

    Devuelve (registros, metricas, es_foto).
    """
    fotos = solicitud.fotos.all()
    if fotos.exists():
        metricas = metricas_embudo(
            fotos, solicitud.requeridos, lambda f: f.estado_final == 'CONTRATADO'
        )
        return fotos, metricas, True

    candidatos = Candidato.objects.filter(
        solicitud_asociada=solicitud
    ).order_by('estado', 'primer_apellido', 'nombres')
    metricas = metricas_embudo(
        candidatos, solicitud.requeridos, lambda c: c.estado == 'CONTRATADO'
    )
    return candidatos, metricas, False


@login_required
@group_required('Reclutamiento')
def reporte_historico_solicitud(request, pk):
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    registros, metricas, es_foto = participantes_de_solicitud(solicitud)

    return render(request, 'reclutamiento/reporte_historico.html', {
        'solicitud': solicitud,
        'candidatos': registros,
        'metricas': metricas,
        'es_foto': es_foto,
    })


@login_required
@group_required('Reclutamiento')
@require_POST
def api_sincronizar_filtros_solicitudes(request):
    try:
        import json
        payload = json.loads(request.body or '{}')
        tab = payload.get('tab', 'activas')
        if tab not in ('activas', 'cerradas'):
            tab = 'activas'
        filtros = payload.get('filtros', {})
        clave_sesion = MAPA_SESION_FILTROS_SOLICITUDES.get(tab, SESION_FILTROS_SOLICITUDES_ACTIVAS)

        filtros_validos = {}
        for k in CLAVES_FILTRO_SOLICITUDES:
            val = str(filtros.get(k, '')).strip()
            if val:
                if k == 'q_sexo':
                    val = val.upper()
                filtros_validos[k] = val

        if filtros_validos:
            request.session[clave_sesion] = filtros_validos
        else:
            request.session.pop(clave_sesion, None)

        request.session[SESION_SOLICITUDES_TAB] = tab
        request.session.modified = True
        return JsonResponse({'status': 'success'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)



@login_required
@group_required('Reclutamiento')
def configurar_mensaje(request, pk):
    """Citación (fecha, hora, lugar y mensaje) de UN cargo (SolicitudDotacion)."""
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    config = obtener_configuracion(solicitud)

    if request.method == 'POST':
        config.mensaje_whatsapp = request.POST.get('mensaje_whatsapp', config.mensaje_whatsapp)
        config.fecha_citacion = request.POST.get('fecha_citacion', config.fecha_citacion)
        config.hora_citacion = request.POST.get('hora_citacion', config.hora_citacion)
        config.lugar_citacion = request.POST.get('lugar_citacion', config.lugar_citacion)
        if 'archivo_recorrido' in request.FILES:
            config.archivo_recorrido = request.FILES['archivo_recorrido']
        elif request.POST.get('limpiar_archivo_recorrido') == '1':
            if config.archivo_recorrido:
                config.archivo_recorrido.delete(save=False)
            config.archivo_recorrido = None
        config.save()
        messages.success(request, f'Citación del cargo "{solicitud.cargo}" actualizada exitosamente.')
        return redirect('lista_solicitudes')

    return render(request, 'reclutamiento/configuracion_form.html', {
        'config': config,
        'solicitud': solicitud,
        'listo_para_masivo': configuracion_incompleta(config) is None,
        'listo_para_manual': configuracion_incompleta(config, exigir_mensaje_base=True) is None,
    })


@login_required
@group_required('Reclutamiento')
def configurar_mensaje_seccion(request, pk):
    """Ruta legacy: redirige a la configuración del primer cargo de la sección."""
    seccion_obj = get_object_or_404(SolicitudSeccion, pk=pk)
    primer_cargo = seccion_obj.cargos.first()
    if primer_cargo:
        messages.info(request, 'La configuración de citación de WhatsApp se gestiona por cada cargo.')
        return redirect('configuracion_reclutamiento', pk=primer_cargo.pk)
    messages.warning(request, 'Esta sección no cuenta con cargos registrados para configurar citación.')
    return redirect('lista_solicitudes')

@login_required
@group_required('Reclutamiento')
def api_reorganizar_charlas(request):
    """
    Endpoint para reorganizar y reasignar las charlas y sillas de postulantes
    confirmados agrupados por (fecha, horario). Notifica por correo y devuelve el reporte.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido'}, status=405)

    import json
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        data = request.POST

    solicitudes_ids = data.get('solicitudes_ids', [])
    enviar_correos = data.get('enviar_correos', True)
    if isinstance(enviar_correos, str):
        enviar_correos = enviar_correos.lower() in ('true', '1', 'yes')

    if isinstance(solicitudes_ids, (int, str)):
        solicitudes_ids = [s.strip() for s in str(solicitudes_ids).split(',') if s.strip()]
    solicitudes_ids = [int(s) for s in solicitudes_ids if s is not None and str(s).isdigit()]

    if not solicitudes_ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron solicitudes válidas para reorganizar.'}, status=400)

    try:
        from .charlas import reorganizar_charlas_y_sillas
        resultado = reorganizar_charlas_y_sillas(solicitudes_ids, enviar_notificaciones=enviar_correos)
        return JsonResponse({
            'status': 'success',
            'resumen': resultado['resumen'],
            'detalles': resultado['detalles'],
            'message': resultado['mensaje'],
        })
    except Exception as e:
        logger.exception('[reclutamiento] Error en api_reorganizar_charlas: %s', e)
        return JsonResponse({'status': 'error', 'message': f'Error interno: {str(e)}'}, status=500)

# ==========================================
# 8.9 EXPORTACIÓN DE FICHAS DE CONTRATACIÓN EN PDF
# ==========================================


@login_required
@group_required('Reclutamiento')
@require_POST
def carga_masiva_ruts_solicitud(request, pk):
    """
    Trae candidatos a una solicitud pegando una lista de RUTs.

    Cada RUT se valida y se informa qué pasó con él: antes se creaban
    fichas fantasma "Nuevo Candidato (12.345.678-9)" a partir de simples
    errores de tipeo, sin avisar de nada.

    Si hay conflictos (personas en otra solicitud activa o descartadas) y aun
    no se indica `resolucion`, no se guarda nada: se responde
    `status='conflicto'` con la vista previa para que el usuario cancele,
    fuerce u omita los conflictos.
    """
    solicitud = get_object_or_404(SolicitudDotacion, pk=pk)
    if solicitud.estado == 'CERRADA':
        return JsonResponse({
            'status': 'error',
            'message': f'La solicitud #{solicitud.id} ({solicitud.cargo}) se encuentra CERRADA y no admite nuevos postulantes.'
        }, status=400)
    try:
        data = json.loads(request.body)
        ruts_text = data.get('ruts', '')
        resolucion = leer_resolucion_conflictos(data)
        motivo_reincorporacion = (data.get('motivo_reincorporacion') or '').strip()

        # Contabilidad detallada: cada RUT cae en exactamente una categoría.
        detalle = {
            'invalidos': [],          # dígito verificador incorrecto
            'ya_en_solicitud': [],    # repetidos en la lista o ya presentes
            'vigentes': [],           # trabajando actualmente en la empresa
            'bloqueados': [],         # se agregan, pero como no recomendables
            'en_otra_solicitud': [],  # conflicto: ya participan en otra solicitud activa
            'descartados': [],        # conflicto: fueron descartados
            'no_encontrados': [],     # no existen en la base de postulantes (o su ficha fue anonimizada)
            'sin_postulacion_vigente': [],  # postularon en una temporada anterior: deben volver a postular
            'desde_base': [],         # estaban libres en la Base General
            'movidos': [],            # estaban en otra solicitud y se traspasaron
            'reincorporados': [],     # estaban descartados y se reincorporaron con motivo
        }

        temporada_solicitud = solicitud.temporada or obtener_temporada_activa(request)
        vistos = set()

        with transaction.atomic():
            for rut_bruto in re.split(r'[\n,;]+', ruts_text):
                rut_bruto = rut_bruto.strip()
                if not rut_bruto:
                    continue

                rut = normalizar_rut_silencioso(rut_bruto)
                if not rut:
                    detalle['invalidos'].append(rut_bruto)
                    continue

                if rut in vistos:
                    detalle['ya_en_solicitud'].append(rut)
                    continue
                vistos.add(rut)

                variantes = rut_variantes(rut)

                # 1. Ya está en esta solicitud
                if Candidato.objects.filter(rut__in=variantes, solicitud_asociada=solicitud).exists():
                    detalle['ya_en_solicitud'].append(rut)
                    continue

                # 2. Trabajando hoy en la empresa: no corresponde citarlo
                if tiene_ficha_vigente_en_dotacion(rut):
                    detalle['vigentes'].append(rut)
                    continue

                # 3. Buscar en candidatos existentes o recuperar desde colaboradores históricos en Dotación
                existente = (
                    Candidato.objects.filter(rut__in=variantes)
                    .exclude(estado_ficha='ANONIMIZADO')
                    .order_by('-fecha_postulacion')
                    .first()
                )
                from ..servicios import sincronizar_datos_colaborador_en_candidato
                if not existente:
                    colab = Colaborador.objects.filter(rut__in=variantes).first()
                    if colab:
                        existente = Candidato.objects.create(
                            rut=rut,
                            origen_postulacion='MANUAL',
                            estado_ficha='POSTULANTE',
                            solicitud_asociada=None,
                        )
                        sincronizar_datos_colaborador_en_candidato(existente, colab, guardar=True)
                    else:
                        detalle['no_encontrados'].append(rut)
                        continue
                else:
                    # 4. Conflictos: se revisan ANTES de tocar la ficha, para que
                    # un omitido no quede con participacion ni datos modificados.
                    descartado = es_ficha_descartada(existente)
                    otra_solicitud = solicitud_activa_en_conflicto(existente, solicitud)
                    if (descartado or otra_solicitud) and resolucion != 'forzar':
                        item = {'rut': rut, 'nombre': existente.nombre_completo or rut}
                        if descartado:
                            detalle['descartados'].append(item)
                        else:
                            item.update({'solicitud_id': otra_solicitud.id, 'cargo': otra_solicitud.cargo})
                            detalle['en_otra_solicitud'].append(item)
                        continue
                    if descartado:
                        if not motivo_reincorporacion_valido(motivo_reincorporacion):
                            transaction.set_rollback(True)
                            return respuesta_motivo_reincorporacion_faltante()
                        registrar_reincorporacion_descartado(
                            existente, solicitud, motivo_reincorporacion, request.user
                        )
                        detalle['reincorporados'].append(rut)
                    sincronizar_datos_colaborador_en_candidato(existente, guardar=True)

                if temporada_solicitud and not existente.participaciones_temporada.filter(
                    temporada=temporada_solicitud
                ).exists():
                    registrar_participacion_temporada(
                        candidato=existente,
                        temporada=temporada_solicitud,
                        solicitud=solicitud,
                        origen=existente.origen_postulacion or 'MANUAL',
                        estado_proceso='CITADO',
                    )


                bloqueado, motivo = revisar_antecedentes(rut)
                comunes = {
                    'estado': 'NUEVO',
                    'estado_ficha': 'POSTULANTE',
                    'solicitud_asociada': solicitud,
                    'recomendable': not bloqueado,
                    'motivo_bloqueo': motivo if bloqueado else '',
                }

                venia_de_base = existente.solicitud_asociada is None
                existente.solicitud_origen = existente.solicitud_asociada
                for campo, valor in comunes.items():
                    setattr(existente, campo, valor)
                for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
                    setattr(existente, campo, valor)
                existente.link_usado = False  # entra a un proceso nuevo
                existente.save()
                if bloqueado:
                    detalle['bloqueados'].append({'rut': rut, 'motivo': motivo})
                detalle['desde_base' if venia_de_base else 'movidos'].append(rut)

            conflictos = len(detalle['en_otra_solicitud']) + len(detalle['descartados'])
            # Sin decision del usuario, la pasada fue solo una vista previa:
            # se deshace todo para que "Cancelar" realmente no deje rastro.
            es_vista_previa = resolucion is None and conflictos > 0
            if es_vista_previa:
                transaction.set_rollback(True)

        agregados = len(detalle['desde_base']) + len(detalle['movidos'])
        omitidos = (len(detalle['invalidos']) + len(detalle['ya_en_solicitud'])
                    + len(detalle['vigentes']) + conflictos
                    + len(detalle['no_encontrados']) + len(detalle['sin_postulacion_vigente']))

        return JsonResponse({
            'status': 'conflicto' if es_vista_previa else 'success',
            'conflictos': conflictos,
            'procesados': agregados + omitidos,
            'agregados': agregados,
            'omitidos': omitidos,
            'detalle': detalle,
        })
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Petición mal formada'}, status=400)
    except Exception as e:
        return error_interno('carga_masiva_ruts_solicitud', e)


