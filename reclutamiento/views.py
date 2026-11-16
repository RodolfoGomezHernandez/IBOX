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
from django.db.models import Q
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
from dotacion.models import Ciudad, Colaborador, Comuna, PersonaBloqueada, normalizar_texto_match
from dotacion.rut import formatear_rut, limpiar_rut, rut_variantes

from .forms import (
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
from .models import Candidato, SolicitudDotacion, SolicitudSeccion, ResponsableCharla, OrigenInscripcionCatalogo
from .servicios import (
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
from .charlas import asignar_charla_y_silla, enviar_correo_citacion
from .telefono import normalizar_telefono_chile
from .validaciones import (
    limpiar_param_plantilla,
    normalizar_rut,
    normalizar_rut_silencioso,
    normalizar_texto_etl,
    obtener_nombre_saludo,
    partir_nombre,
)

logger = logging.getLogger(__name__)

MENSAJE_ERROR_GENERICO = 'Ocurrió un problema al procesar la solicitud. Intenta nuevamente.'


def error_interno(operacion, excepcion, mensaje=MENSAJE_ERROR_GENERICO, status=500):
    """
    Registra el detalle del error en el log y devuelve al cliente un
    mensaje genérico: los str(e) crudos filtraban rutas y estructura
    interna a la respuesta HTTP.
    """
    logger.exception('[reclutamiento] Error en %s: %s', operacion, excepcion)
    return JsonResponse({'status': 'error', 'success': False, 'message': mensaje}, status=status)


# NOTA: el webhook de WhatsApp por Twilio se retiró. Era un endpoint
# público con @csrf_exempt y sin validar la firma de Twilio, es decir,
# cualquiera podía crear candidatos posteando a esa URL. Twilio hoy no es
# un canal seguro tal como estaba, así que la vía queda
# deshabilitada en lugar de mantenerse abierta.

# ==========================================
# 2. SOLICITUDES DE DOTACIÓN
# ==========================================

def obtener_estructura_organizacional_completa():
    """
    Entrega la jerarquia Gerencia -> Seccion -> Cargo para el selector en cascada.

    Las secciones se identifican por id y no por nombre: `Seccion` solo es unica
    dentro de su gerencia (`unique_together`), asi que dos gerencias pueden tener
    una seccion homonima y agruparlas por nombre mezclaba sus cargos.

    Solo viajan los cargos que tienen seccion asignada; de los demas se informa
    unicamente el total, para poder avisar en el formulario que quedaron fuera.
    """
    from dotacion.models import GerenciaArea, Seccion, CargoEstandar

    gerencias = GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre')
    secciones = Seccion.objects.filter(activo=True).order_by('nombre')
    cargos = CargoEstandar.objects.filter(activo=True).order_by('nombre')

    return {
        'gerencias': [{'id': g.id, 'nombre': g.nombre} for g in gerencias],
        'secciones': [
            {'id': s.id, 'nombre': s.nombre, 'gerencia_id': s.gerencia_id}
            for s in secciones
        ],
        'cargos': [
            {'id': c.id, 'nombre': c.nombre, 'seccion_id': c.seccion_id}
            for c in cargos if c.seccion_id
        ],
        'cargos_sin_seccion': cargos.filter(seccion__isnull=True).count(),
    }

def obtener_estructura_ubicaciones():
    """
    Entrega la jerarquia Region -> Ciudad -> Comuna -> Sector para la ficha de
    candidato, tomada tal cual de la configuracion organizacional.

    Cada nivel viaja con su id y el id de su padre: los nombres de comuna y
    sector no son unicos entre ciudades, asi que agruparlos por nombre mezclaria
    ubicaciones distintas.
    """
    from dotacion.models import Region, Ciudad, Comuna, Sector

    return {
        'regiones': [
            {'id': r.id, 'nombre': r.nombre}
            for r in Region.objects.filter(activo=True).order_by('orden', 'nombre')
        ],
        'ciudades': [
            {'id': c.id, 'nombre': c.nombre, 'region_id': c.region_id}
            for c in Ciudad.objects.filter(activo=True).order_by('nombre')
        ],
        'comunas': [
            {'id': c.id, 'nombre': c.nombre, 'ciudad_id': c.ciudad_id}
            for c in Comuna.objects.filter(activo=True).order_by('nombre')
        ],
        'sectores': [
            {'id': s.id, 'nombre': s.nombre, 'comuna_id': s.comuna_id}
            for s in Sector.objects.filter(activo=True).order_by('nombre')
        ],
    }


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
    from dotacion.rut import limpiar_rut, rut_variantes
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


def asignar_avatares(candidatos):
    """
    Deja en cada candidato `foto_avatar_url`: su selfie o, si no tiene, la
    fotografía de su ficha en Dotación (mismo criterio que
    `Candidato.foto_efectiva_url`), resuelta en una sola consulta para no
    preguntar a Dotación una vez por postulante.
    """
    from dotacion.models import Colaborador

    def url_segura(archivo):
        try:
            return archivo.url if archivo and archivo.name else ''
        except Exception:
            return ''

    sin_selfie = [c for c in candidatos if not url_segura(c.foto_selfie)]
    variantes = set()
    for c in sin_selfie:
        variantes.update(rut_variantes(c.rut))

    fotos_dotacion = {}
    if variantes:
        for colab in Colaborador.objects.filter(rut__in=variantes).exclude(foto='').only('rut', 'foto'):
            url = url_segura(colab.foto)
            if url:
                for variante in rut_variantes(colab.rut):
                    fotos_dotacion[variante] = url

    for c in candidatos:
        c.foto_avatar_url = url_segura(c.foto_selfie) or next(
            (fotos_dotacion[v] for v in rut_variantes(c.rut) if v in fotos_dotacion), ''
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
    from .models import AsignacionCharla, FotoSolicitud
    from .servicios import filtrar_por_nombre, filtrar_por_rut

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
            asignaciones = asignaciones.filter(numero_silla__icontains=q_asiento)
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
    'fecha_desde', 'fecha_hasta', 'q', 'q_rut', 'q_nombre',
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

        from dotacion.models import Turno
        turnos_sol_qs = list(
            SolicitudDotacion.objects.exclude(turno__isnull=True)
            .exclude(turno='')
            .values_list('turno', flat=True)
            .distinct()
        )
        turnos_cat_qs = list(
            Turno.objects.filter(activo=True).values_list('nombre_turno', flat=True)
        )
        context['turnos_solicitudes'] = sorted(list(set(filter(None, turnos_sol_qs + turnos_cat_qs))))

        context['tab_actual'] = tab
        context['fecha_desde'] = fecha_desde
        context['fecha_hasta'] = fecha_hasta
        context['query_q'] = q
        context['query_rut'] = q_rut
        context['query_nombre'] = q_nombre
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
        from .servicios import obtener_metricas_base_general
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
            from .models import AsignacionCharla
            asigs_qs = list(AsignacionCharla.objects.filter(candidato_id__in=[c.id for c in postulantes]))
            asignaciones_sol = {(a.candidato_id, a.solicitud_id): a for a in asigs_qs if a.solicitud_id}
            asignaciones_fecha = {(a.candidato_id, a.fecha): a for a in asigs_qs}
            for s in context['solicitudes']:
                for c in s.candidato_set.all():
                    c.asignacion_charla = asignaciones_sol.get((c.id, s.id)) or asignaciones_fecha.get((c.id, s.fecha_necesidad))
            # Observaciones de la bitácora de cada postulante, para leerlas en
            # la nómina sin tener que abrir ficha por ficha.
            from .models import EventoCandidato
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

    from .servicios import obtener_metricas_base_general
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

def _url_retorno_segura(request, por_defecto):
    url = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return url
    return por_defecto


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

def candidatos_del_listado(request, base_qs=None):
    """
    Los candidatos que muestra el mantenedor con los filtros de `request`.

    Vive aparte para que la vista y el endpoint de "seleccionar todos"
    devuelvan exactamente el mismo conjunto: si divergieran, el usuario
    seleccionaria una cosa y operaria sobre otra.
    """
    qs = base_qs if base_qs is not None else Candidato.objects.all()
    estado = request.GET.get('estado', '').strip().upper()
    base_general = request.GET.get('base_general', '').strip()
    if not base_general and request.GET.get('tipo', '').strip() == 'base_general':
        base_general = '1'
    en_solicitud = bool(request.GET.get('solicitud', '').strip()) and not request.GET.get('q_rut', '').strip()
    if estado == 'DESCARTADO':
        base = qs.filter(Q(estado='DESCARTADO') | Q(estado_ficha='DESCARTADO'))
    elif estado in ('CONTRATADO', 'VIGENTE'):
        base = qs.filter(estado='CONTRATADO')
    elif estado == 'BLOQUEADO':
        base = qs.filter(recomendable=False).exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    elif estado in ('POSTULANTE', 'FINIQUITADO') and en_solicitud:
        # El detalle lo resuelve filtrar_candidatos con la clasificación base.
        base = qs.exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    elif estado == 'POSTULANTE':
        base = qs.filter(solicitud_asociada__isnull=True, recomendable=True).filter(
            Q(estado_ficha__iexact='POSTULANTE') | (Q(estado_ficha__isnull=True) & ~Q(origen_postulacion='FINIQUITADO'))
        ).exclude(estado='CONTRATADO').exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    elif estado == 'FINIQUITADO':
        base = qs.filter(solicitud_asociada__isnull=True, recomendable=True).filter(
            Q(estado_ficha__iexact='FINIQUITADO') | (Q(estado_ficha__isnull=True) & Q(origen_postulacion='FINIQUITADO'))
        ).exclude(estado='CONTRATADO').exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    elif estado == 'CANDIDATO':
        base = qs.filter(solicitud_asociada__isnull=False, recomendable=True).exclude(estado='CONTRATADO').exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    elif estado == 'ANONIMIZADO':
        base = qs.filter(estado_ficha='ANONIMIZADO')
    elif estado == 'NUEVO':
        base = qs.filter(estado='NUEVO').exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
    else:
        base = qs.exclude(estado='DESCARTADO').exclude(estado_ficha='DESCARTADO')
        if base_general == '1':
            base = base.exclude(estado='CONTRATADO')
    return filtrar_candidatos(
        request.GET,
        request.user,
        base_qs=base.select_related('canal_origen', 'solicitud_origen').prefetch_related('experiencias'),
        request=request
    )


@login_required
@group_required('Reclutamiento')
def api_ids_filtrados(request):
    """
    Ids de TODOS los candidatos que calzan con los filtros actuales, no solo
    los de la pagina visible.

    El "seleccionar todos" de la tabla solo podia marcar las filas dibujadas,
    asi que una accion masiva se aplicaba a una pagina y el resto quedaba fuera
    sin que nadie lo notara. Con esto el navegador puede completar la seleccion.
    """
    candidatos = candidatos_del_listado(request).select_related(None).prefetch_related(None).only(
        'id', 'rut', 'nombre_completo', 'nombres', 'primer_apellido', 'estado'
    )

    return JsonResponse({
        'status': 'success',
        'candidatos': [
            {
                'id': c.id,
                'rut': c.rut,
                'nombre': c.nombre_completo or f"{c.nombres or ''} {c.primer_apellido or ''}".strip(),
                'estado': c.estado,
            }
            for c in candidatos
        ],
    })


SESION_FILTROS_CANDIDATOS = 'reclutamiento_candidatos_filtros'
CLAVES_CRITERIOS_FILTRO_CANDIDATOS = (
    'q_rut', 'q_nombre', 'q', 'estado', 'sexo', 'origen',
    'seguimiento', 'experiencia', 'asignado', 'temporada', 'temporada_previa', 'por_pagina'
)


def clave_sesion_filtros_candidatos(params):
    """
    Llave de sesión de los filtros del mantenedor según el ámbito visitado.

    Base General, cada solicitud y el registro completo guardan sus filtros
    por separado. Antes compartían una sola llave: un "Estado: Postulantes
    Nuevos" elegido en la Base General se reaplicaba al entrar a una
    solicitud, donde nadie puede ser postulante sin solicitud, y la nómina
    aparecía vacía como si se hubieran perdido las fichas.
    """
    solicitud_id = params.get('solicitud', '').strip()
    if solicitud_id.isdigit():
        return f'{SESION_FILTROS_CANDIDATOS}:solicitud:{solicitud_id}'
    if params.get('base_general', '').strip() == '1' or params.get('tipo', '').strip() == 'base_general':
        return f'{SESION_FILTROS_CANDIDATOS}:base_general'
    return f'{SESION_FILTROS_CANDIDATOS}:registro'


@method_decorator([login_required, group_required('Reclutamiento')], name='dispatch')
class ListaCandidatosView(ListView):
    model = Candidato
    template_name = 'reclutamiento/mantenedor_lista.html'
    context_object_name = 'candidatos'
    ordering = ['-fecha_actualizacion', '-fecha_postulacion']
    paginate_by = 50

    # Cuántas filas por página puede pedir el usuario. Acotado a una lista fija
    # para que nadie pida "todas" sobre una base de cientos de fichas con foto.
    FILAS_POR_PAGINA = (20, 50, 100, 200)

    def get_paginate_by(self, queryset):
        try:
            pedido = int(self.request.GET.get('por_pagina', ''))
        except (TypeError, ValueError):
            return self.paginate_by
        return pedido if pedido in self.FILAS_POR_PAGINA else self.paginate_by

    def get(self, request, *args, **kwargs):
        clave_sesion = clave_sesion_filtros_candidatos(request.GET)

        # Limpieza explícita de filtros: solo los del ámbito actual.
        if request.GET.get('limpiar'):
            request.session.pop(clave_sesion, None)
            sol_id = request.GET.get('solicitud', '').strip()
            if sol_id:
                return redirect(f"{request.path}?solicitud={sol_id}")
            base_gen = request.GET.get('base_general', '1')
            return redirect(f"{request.path}?base_general={base_gen}")

        vienen_filtros = any(k in request.GET for k in CLAVES_CRITERIOS_FILTRO_CANDIDATOS)

        if vienen_filtros:
            filtros_activos = {}
            for k in CLAVES_CRITERIOS_FILTRO_CANDIDATOS:
                val = request.GET.get(k, '').strip()
                if val:
                    if k == 'sexo':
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
                for k, v in filtros_guardados.items():
                    if v and k not in params:
                        params[k] = v
                return redirect(f"{request.path}?{params.urlencode()}")

        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return candidatos_del_listado(self.request, super().get_queryset())

    def get_context_data(self, **kwargs):
        from django.contrib.auth.models import User
        from .models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, OrigenInscripcionCatalogo, Temporada

        context = super().get_context_data(**kwargs)
        solicitud_id = self.request.GET.get('solicitud', '')
        context['solicitud_id'] = solicitud_id

        solicitud_actual = None
        if solicitud_id:
            solicitud_actual = SolicitudDotacion.objects.filter(id=solicitud_id).first()
        context['solicitud_actual'] = solicitud_actual

        temp_activa = obtener_temporada_activa(self.request)
        context['temporada_activa'] = temp_activa

        temporada_filtro = (solicitud_actual.temporada if (solicitud_actual and solicitud_actual.temporada) else temp_activa)

        solicitudes_qs = SolicitudDotacion.objects.filter(estado__in=['ABIERTA', 'PENDIENTE']).select_related('temporada', 'faena')
        if temporada_filtro:
            solicitudes_qs = solicitudes_qs.filter(temporada=temporada_filtro)
        if solicitud_actual:
            solicitudes_qs = solicitudes_qs.exclude(id=solicitud_actual.id)
        # Ordenadas por sección para agruparlas con <optgroup> en el modal de mover
        context['solicitudes'] = solicitudes_qs.order_by('area', 'seccion', 'cargo', '-fecha_creacion')

        context['temporadas'] = Temporada.objects.all().order_by('-fecha_inicio')
        context['temporada_previa'] = self.request.GET.get('temporada_previa', '')
        context['origenes'] = Candidato.ORIGEN_OPCIONES
        context['origenes_catalogo'] = OrigenInscripcionCatalogo.objects.filter(activo=True).order_by('orden', 'nombre')
        context['q'] = self.request.GET.get('q', '')
        context['estado_filtro'] = self.request.GET.get('estado', '')
        context['sexo_filtro'] = self.request.GET.get('sexo', '').strip().upper()

        # Una solicitud cerrada ya no tiene fichas colgando: su gente volvio a
        # la Base General. Lo que queda es su foto, y es lo que se muestra, en
        # modo consulta. Sin esto la tabla se veria vacia y pareceria que se
        # perdio el proceso.
        context['fotos_solicitud'] = None
        if solicitud_actual and solicitud_actual.tiene_foto:
            context['fotos_solicitud'] = solicitud_actual.fotos.all()

        # Avance del cupo: el cierre se gatilla por confirmaciones, no por
        # asistencias, así que es el número que el reclutador debe vigilar.
        if solicitud_actual:
            confirmados = contar_confirmados(solicitud_actual)
            context['confirmados_count'] = confirmados
            context['cupo_restante'] = max(0, solicitud_actual.cantidad - confirmados)

        context['origen'] = self.request.GET.get('origen', '')
        context['seguimiento'] = self.request.GET.get('seguimiento', '')
        context['asignado_id'] = self.request.GET.get('asignado', '')
        context['reclutadores'] = User.objects.filter(groups__name='Reclutamiento')
        context['motivos_cierre'] = SolicitudDotacion.MOTIVOS_CIERRE
        base_general = self.request.GET.get('base_general', '')
        if not solicitud_actual:
            base_general = '1'
        context['base_general'] = '1' if base_general == '1' else ''

        # Temporada efectivamente aplicada, para que el selector muestre la
        # verdad: sin elección explícita rige la activa, salvo al buscar por RUT.
        temporada_id = self.request.GET.get('temporada', '').strip()
        if not temporada_id and temp_activa and not self.request.GET.get('q_rut', '').strip():
            temporada_id = str(temp_activa.id)
        context['temporada_id'] = temporada_id

        # Canal de captación elegido en el filtro de Origen. Se resuelve aquí
        # porque en la plantilla, "CANAL_"|add:id devuelve '' y hacía que, sin
        # filtro, quedara preseleccionado el último canal del catálogo.
        origen = context['origen']
        origen_canal_id = None
        if origen.startswith('CANAL_') and origen[6:].isdigit():
            origen_canal_id = int(origen[6:])
        elif origen.isdigit():
            origen_canal_id = int(origen)
        elif origen:
            origen_canal_id = next(
                (o.id for o in context['origenes_catalogo'] if o.nombre == origen), None
            )
        context['origen_canal_id'] = origen_canal_id

        # Filtros vigentes, para que paginar o cambiar de pestaña rápida no los
        # pierda. La temporada la gobierna el selector superior (sesión), así
        # que solo se arrastra si vino explícita en la URL.
        filtros = self.request.GET.copy()
        filtros.pop('page', None)
        if context['base_general'] == '1':
            filtros['base_general'] = '1'
        for clave in [c for c, v in filtros.items() if not v]:
            filtros.pop(clave)
        context['filtros_sin_pagina'] = filtros.urlencode()
        filtros_pestanas = filtros.copy()
        for clave in ('estado', 'base_general'):
            filtros_pestanas.pop(clave, None)
        context['filtros_sin_estado'] = filtros_pestanas.urlencode()

        from .servicios import obtener_metricas_base_general
        context['metricas_base'] = obtener_metricas_base_general(temporada_id=temporada_id)
        context['por_pagina'] = self.get_paginate_by(None)
        context['filas_por_pagina'] = self.FILAS_POR_PAGINA

        # Catálogo de experiencias y configuración general del portal
        context['experiencias_catalogo'] = ExperienciaLaboralCatalogo.objects.filter(activo=True).order_by('orden', 'nombre')
        context['experiencia_id'] = self.request.GET.get('experiencia', '')
        context['configuracion_general'] = ConfiguracionGeneralReclutamiento.get_solo()

        # Nombre del ámbito actual, para que las acciones masivas digan
        # sobre qué candidatos van a actuar.
        if solicitud_actual:
            context['ambito_nombre'] = f'la solicitud #{solicitud_actual.id}'
            context['configuracion_citacion'] = obtener_configuracion(solicitud_actual)
        else:
            context['ambito_nombre'] = 'la Base General'

        # Asignaciones de charla/silla para los candidatos de la página actual
        cands = list(context.get('candidatos') or [])
        if cands:
            from .models import AsignacionCharla
            cands_ids = [c.id for c in cands]
            asigs = list(AsignacionCharla.objects.filter(candidato_id__in=cands_ids).order_by('-fecha', '-creada_en'))
            asig_map = {}
            for a in asigs:
                if a.candidato_id not in asig_map:
                    asig_map[a.candidato_id] = a
                elif solicitud_actual and a.solicitud_id == solicitud_actual.id:
                    asig_map[a.candidato_id] = a
            for c in cands:
                c.asignacion_charla = asig_map.get(c.id)

        return context

class ContextoUbicacionesMixin:
    """Entrega al template la jerarquía Región -> Ciudad -> Comuna -> Sector."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['ubicaciones_json'] = json.dumps(obtener_estructura_ubicaciones())
        return context


@method_decorator([login_required, group_required('Reclutamiento')], name='dispatch')
class CandidatoCreateView(ContextoUbicacionesMixin, CreateView):
    model = Candidato
    form_class = CandidatoMantenedorForm
    template_name = 'reclutamiento/mantenedor_form.html'
    success_url = reverse_lazy('lista_candidatos')

    def post(self, request, *args, **kwargs):
        rut_bruto = request.POST.get('rut', '')
        try:
            rut = normalizar_rut(rut_bruto)
        except ValidationError:
            # El RUT no es válido: que el formulario reporte el error.
            return super().post(request, *args, **kwargs)

        if tiene_ficha_vigente_en_dotacion(rut):
            form = self.get_form_class()(request.POST, request.FILES)
            form.is_valid()
            form.add_error('rut', 'No se puede registrar. La ficha está VIGENTE en dotación.')
            return self.form_invalid(form)

        # El alta manual la hace personal interno, así que aquí sí se avisa
        # del bloqueo (a diferencia del portal público, donde el postulante
        # no debe enterarse).
        bloqueado, motivo = revisar_antecedentes(rut)

        # Se busca por RUT a secas, no por RUT + Base General. Cada persona
        # tiene UNA ficha y puede estar en una solicitud: buscándola solo en la
        # Base General no aparecía, se intentaba crear otra y el alta moría con
        # "Ya existe Candidato con este Rut" sin guardar nada.
        candidato_existente = Candidato.objects.filter(rut__in=rut_variantes(rut)).first()
        if candidato_existente:
            solicitud_previa = candidato_existente.solicitud_asociada
            form = self.get_form_class()(request.POST, request.FILES, instance=candidato_existente)
            if not form.is_valid():
                return self.form_invalid(form)
            self.object = form.save(commit=False)
            self.object.origen_postulacion = 'MANUAL'
            # Dar de alta a alguien no lo saca del proceso donde participa.
            if self.object.solicitud_asociada is None:
                self.object.solicitud_asociada = solicitud_previa
                if not self.object.solicitud_asociada:
                    es_ex_colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut)).exists()
                    self.object.estado_ficha = 'FINIQUITADO' if es_ex_colaborador else 'POSTULANTE'
                    if self.object.estado not in ('CONTRATADO', 'DESCARTADO'):
                        self.object.estado = 'NUEVO'
            if bloqueado:
                self.object.recomendable = False
                self.object.motivo_bloqueo = motivo
            self.object.save()
            form.save_m2m()

            # Asegurar participación en la temporada activa para que sea visible en el mantenedor
            temp_activa = obtener_temporada_activa(request)
            if temp_activa:
                registrar_participacion_temporada(
                    candidato=self.object,
                    temporada=temp_activa,
                    solicitud=self.object.solicitud_asociada,
                    origen='MANUAL',
                    canal=self.object.canal_origen,
                    estado_proceso='CITADO' if self.object.solicitud_asociada else 'POSTULANTE',
                )

            if bloqueado:
                messages.warning(request, f'Atención: esta persona está bloqueada ({motivo}).')
            if solicitud_previa:
                messages.success(
                    request,
                    f'Esta persona ya tenía ficha en la solicitud #{solicitud_previa.id} '
                    f'({solicitud_previa.cargo}). Se actualizaron sus datos y sigue en ese proceso.')
            else:
                messages.success(request, 'El candidato ya existía en la Base General y sus datos fueron actualizados con éxito.')
            return redirect(self.get_success_url())

        if bloqueado:
            messages.warning(request, f'Atención: esta persona está bloqueada ({motivo}).')
        self.antecedentes = (bloqueado, motivo)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        logger.warning(
            "[Reclutamiento] Fallo al crear candidato en %s. Errores: %s",
            self.request.path,
            form.errors.as_json()
        )
        errores_lista = []
        for field, errors in form.errors.items():
            if field == '__all__':
                errores_lista.extend(errors)
            else:
                label = form.fields[field].label if field in form.fields and form.fields[field].label else field
                errores_lista.append(f"{label}: {errors[0]}")
        mensaje_error = "No se pudo inscribir al candidato. Por favor revisa los campos señalados: " + "; ".join(errores_lista[:3])
        if len(errores_lista) > 3:
            mensaje_error += f" (y {len(errores_lista) - 3} error(es) más)."
        messages.error(self.request, mensaje_error)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['historial_laboral'] = None
        return context

    def get_success_url(self):
        # Volver exactamente a la vista (con sus filtros) desde donde se abrió
        # la ficha, pero solo dentro del mismo sitio.
        next_url = self.request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()
        ):
            return next_url
        return super().get_success_url()

    def form_valid(self, form):
        form.instance.origen_postulacion = 'MANUAL'
        rut_val = form.instance.rut or ''
        es_ex = Colaborador.objects.filter(rut__in=rut_variantes(rut_val)).exists()
        if not form.instance.solicitud_asociada_id:
            form.instance.estado_ficha = 'FINIQUITADO' if es_ex else 'POSTULANTE'
            if form.instance.estado not in ('CONTRATADO', 'DESCARTADO'):
                form.instance.estado = 'NUEVO'
        bloqueado, motivo = getattr(self, 'antecedentes', (False, ''))
        if bloqueado:
            form.instance.recomendable = False
            form.instance.motivo_bloqueo = motivo

        response = super().form_valid(form)

        # Registrar obligatoriamente la participación en la temporada activa para que
        # el candidato sea visible en el listado y paneles de temporada
        temp_activa = obtener_temporada_activa(self.request)
        if temp_activa and self.object:
            registrar_participacion_temporada(
                candidato=self.object,
                temporada=temp_activa,
                solicitud=self.object.solicitud_asociada,
                origen='MANUAL',
                canal=self.object.canal_origen,
                estado_proceso='CITADO' if self.object.solicitud_asociada else 'POSTULANTE',
            )

        messages.success(self.request, 'Candidato inscrito presencialmente con éxito.')
        return response

@method_decorator([login_required, group_required('Reclutamiento')], name='dispatch')
class CandidatoUpdateView(ContextoUbicacionesMixin, UpdateView):
    model = Candidato
    form_class = CandidatoMantenedorForm
    template_name = 'reclutamiento/mantenedor_form.html'
    success_url = reverse_lazy('lista_candidatos')

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        try:
            # Sincronizar y recuperar automáticamente datos existentes de Colaborador si existen en Dotación
            from .servicios import sincronizar_datos_colaborador_en_candidato
            sincronizar_datos_colaborador_en_candidato(obj, guardar=True)
        except Exception as e:
            logger.warning("Error al sincronizar datos de colaborador en candidato %s: %s", getattr(obj, 'rut', ''), e)
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Modo visualización solo lectura
        if self.request.GET.get('modo') == 'ver' or self.request.GET.get('solo_lectura') == '1':
            context['solo_lectura'] = True

        # Check if candidate has selfie or fallback to Colaborador
        tiene_foto = bool(self.object.foto_selfie and self.object.foto_selfie.name)
        if not tiene_foto:
            from dotacion.models import Colaborador
            from dotacion.rut import rut_variantes
            colaborador = Colaborador.objects.filter(rut__in=rut_variantes(self.object.rut)).first()
            if colaborador and colaborador.foto and colaborador.foto.name:
                tiene_foto = True
        context['tiene_foto_selfie'] = tiene_foto
        context['historial_laboral'] = obtener_historial_laboral_completo(self.object.rut, self.object)
        from .forms import EventoCandidatoForm
        context['form_evento'] = EventoCandidatoForm(initial={'fecha_evento': timezone.localtime().strftime('%Y-%m-%dT%H:%M')})
        return context


    def get_success_url(self):
        # Volver exactamente a la vista (con sus filtros) desde donde se abrió
        # la ficha, pero solo dentro del mismo sitio.
        next_url = self.request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()
        ):
            return next_url
        return super().get_success_url()

    def form_valid(self, form):
        # Si la ficha estaba en FINIQUITADO y no está en una solicitud activa,
        # al editarse explícitamente se reactiva como POSTULANTE activo
        fue_reactivado = False
        val_estado = (self.object.estado_ficha or '').strip().upper()
        if (val_estado == 'FINIQUITADO' or self.object.origen_postulacion == 'FINIQUITADO') and not self.object.solicitud_asociada_id:
            form.instance.estado_ficha = 'POSTULANTE'
            if form.instance.estado not in ('CONTRATADO', 'DESCARTADO'):
                form.instance.estado = 'NUEVO'
            fue_reactivado = True

        response = super().form_valid(form)

        # Sincronizar o registrar participación en temporada activa
        temp_activa = (self.object.solicitud_asociada.temporada if (self.object.solicitud_asociada and self.object.solicitud_asociada.temporada) else obtener_temporada_activa(self.request))
        if temp_activa:
            registrar_participacion_temporada(
                candidato=self.object,
                temporada=temp_activa,
                solicitud=self.object.solicitud_asociada,
                origen=self.object.origen_postulacion or 'MANUAL',
                canal=self.object.canal_origen,
                estado_proceso='CONTRATADO' if self.object.estado == 'CONTRATADO' else ('CITADO' if self.object.solicitud_asociada else 'POSTULANTE'),
                fue_llamado=self.object.fue_llamado,
                confirmo_asistencia=self.object.confirmo_asistencia,
                se_presento=self.object.se_presento,
            )

        if self.request.POST.get('accion') == 'contratar':
            fecha_contratacion = self.request.POST.get('fecha_contratacion')
            try:
                contratar_candidato(self.object, usuario=self.request.user, fecha_contratacion=fecha_contratacion)
                messages.success(self.request, f'Candidato {self.object.nombre_completo} contratado y traspasado exitosamente a Dotación.')
            except ValueError as ve:
                messages.error(self.request, str(ve))
            except Exception as e:
                logger.error("[CandidatoUpdateView] Error al contratar candidato %s: %s", self.object.pk, e)
                messages.error(self.request, f'Error al contratar candidato: {e}')
        else:
            # Sincronizar datos actualizados hacia Colaborador si ya existe en Dotación
            from dotacion.models import Colaborador
            from dotacion.rut import rut_variantes
            from dotacion.services import enriquecer_colaborador_desde_candidato
            colaborador = Colaborador.objects.filter(rut__in=rut_variantes(self.object.rut)).first()
            if colaborador:
                enriquecer_colaborador_desde_candidato(colaborador, guardar=True)
            if fue_reactivado:
                messages.success(self.request, f'Ficha de {self.object.nombre_completo} actualizada y reactivada como Postulante en la Base General.')
            else:
                messages.success(self.request, 'Ficha actualizada con éxito.')
        return response

    def form_invalid(self, form):
        logger.warning(
            "[Reclutamiento] Fallo al actualizar candidato (id=%s) en %s. Errores: %s",
            self.object.pk if hasattr(self, 'object') and self.object else 'desconocido',
            self.request.path,
            form.errors.as_json()
        )
        errores_lista = []
        for field, errors in form.errors.items():
            if field == '__all__':
                errores_lista.extend(errors)
            else:
                label = form.fields[field].label if field in form.fields and form.fields[field].label else field
                errores_lista.append(f"{label}: {errors[0]}")
        mensaje_error = "No se pudieron guardar los cambios del postulante. Por favor revisa los campos señalados: " + "; ".join(errores_lista[:3])
        if len(errores_lista) > 3:
            mensaje_error += f" (y {len(errores_lista) - 3} error(es) más)."
        messages.error(self.request, mensaje_error)
        return super().form_invalid(form)

@login_required
@group_required('Reclutamiento')
@require_POST
def actualizar_seguimiento_candidato(request, pk):
    candidato = get_object_or_404(Candidato, pk=pk)
    try:
        data = json.loads(request.body)
        campo = data.get('campo')
        valor_bool = bool(data.get('valor'))

        if campo not in ('fue_llamado', 'confirmo_asistencia', 'se_presento'):
            return JsonResponse({'status': 'error', 'message': 'Campo no válido'}, status=400)

        # El seguimiento es una escalera: se sube y se baja en orden.
        if valor_bool:
            if campo == 'confirmo_asistencia' and not candidato.fue_llamado:
                return JsonResponse({'status': 'error', 'message': 'Debe marcar como "Llamado" primero.'})
            if campo == 'se_presento' and not candidato.confirmo_asistencia:
                return JsonResponse({'status': 'error', 'message': 'Debe marcar como "Confirmó Asistencia" primero.'})
        else:
            if campo == 'fue_llamado' and (candidato.confirmo_asistencia or candidato.se_presento):
                return JsonResponse({'status': 'error', 'message': 'No puede desmarcar si ya tiene confirmación de asistencia.'})
            if campo == 'confirmo_asistencia' and candidato.se_presento:
                return JsonResponse({'status': 'error', 'message': 'No puede desmarcar si ya se presentó.'})

        # Resolver solicitud asociada (directa o jerárquica)
        solicitud_id = data.get('solicitud_id') or data.get('solicitud')
        solicitud = None
        if solicitud_id:
            try:
                solicitud = SolicitudDotacion.objects.filter(id=int(solicitud_id)).first()
            except (TypeError, ValueError):
                pass
        if not solicitud:
            solicitud = candidato.solicitud_asociada
        if not solicitud:
            solicitud = candidato.solicitud_origen
        if not solicitud:
            foto_sol = candidato.fotos_solicitud.select_related('solicitud').filter(solicitud__isnull=False).order_by('-id').first()
            if foto_sol:
                solicitud = foto_sol.solicitud
        if not solicitud:
            asig_prev = AsignacionCharla.objects.filter(candidato=candidato, solicitud__isnull=False).select_related('solicitud').order_by('-id').first()
            if asig_prev:
                solicitud = asig_prev.solicitud

        # El cupo se mide en confirmaciones: no se cita a inducción a más
        # gente de la solicitada. Que después asistan o no es otra cosa.
        if campo == 'confirmo_asistencia' and valor_bool and solicitud:
            if not candidato.confirmo_asistencia and contar_confirmados(solicitud) >= solicitud.cantidad:
                return JsonResponse({
                    'status': 'error',
                    'message': (f'La solicitud ya tiene sus {solicitud.cantidad} confirmaciones. '
                                f'Para citar a más gente, aumenta la cantidad en la solicitud.')
                })

        asignacion = None
        with transaction.atomic():
            setattr(candidato, campo, valor_bool)
            update_fields = [campo]
            # Cada vez que se (re)marca como "Llamado" es un mensaje nuevo:
            # el estado de recepción anterior queda obsoleto.
            if campo == 'fue_llamado' and valor_bool:
                candidato.mensaje_recibido = False
                update_fields.append('mensaje_recibido')

            # Si encontramos solicitud y el candidato no la tenía asociada, vincularla
            if solicitud and candidato.solicitud_asociada != solicitud:
                candidato.solicitud_asociada = solicitud
                update_fields.append('solicitud_asociada')

            candidato.save(update_fields=update_fields)

            # Mantener sincronizado el registro histórico de ParticipacionTemporada
            temp_target = solicitud.temporada if (solicitud and solicitud.temporada) else obtener_temporada_activa(request)
            if temp_target:
                from .servicios import registrar_participacion_temporada
                registrar_participacion_temporada(
                    candidato=candidato,
                    temporada=temp_target,
                    solicitud=solicitud,
                    fue_llamado=candidato.fue_llamado,
                    confirmo_asistencia=candidato.confirmo_asistencia,
                    se_presento=candidato.se_presento,
                )

            # Confirmar asigna charla y silla correlativamente (o mantiene la ya asignada)
            if campo == 'confirmo_asistencia' and valor_bool:
                asignacion = asignar_charla_y_silla(candidato, solicitud)

        # Enviar correo de citación fuera de la transacción atómica
        estado_correo = None
        detalle_correo = ''
        if campo == 'confirmo_asistencia' and valor_bool and asignacion:
            from .servicios import obtener_configuracion
            config = obtener_configuracion(solicitud) if solicitud else None
            estado_correo = enviar_correo_citacion(asignacion, config=config, forzar=True)
            if estado_correo == 'ENVIADO':
                detalle_correo = f'Correo de citación enviado a {candidato.email}.'
            elif estado_correo == 'OMITIDO_TOPE':
                detalle_correo = 'Se alcanzó el tope diario de correos salientes.'
            elif estado_correo == 'ERROR':
                detalle_correo = 'Aviso: No se pudo enviar el correo de citación.'
            elif not (candidato.email or '').strip():
                detalle_correo = 'El candidato no tiene correo registrado.'

        # Si esta confirmación completó el cupo de la solicitud, se expiran los enlaces
        # que quedan activos para que no entren más confirmados. La solicitud
        # se mantiene ABIERTA para permitir marcar asistencia y contratar.
        auto_completado = False
        meta_mensaje = ''
        if campo == 'confirmo_asistencia' and valor_bool and solicitud:
            if contar_confirmados(solicitud) >= solicitud.cantidad:
                expirados = expirar_enlaces_por_cupo(solicitud)
                auto_completado = True
                meta_mensaje = (f'Cupo alcanzado: {solicitud.cantidad} candidatos confirmados. '
                                f'Se expiraron {expirados} enlaces para no recibir nuevas confirmaciones.')

        asignacion_dict = None
        if asignacion:
            asignacion_dict = {
                'id': asignacion.id,
                'numero_charla': asignacion.numero_charla,
                'numero_silla': asignacion.numero_silla,
                'fecha': asignacion.fecha.strftime('%d/%m/%Y') if asignacion.fecha else '',
                'hora': asignacion.hora or '',
                'texto': f"C{asignacion.numero_charla} · S{asignacion.numero_silla}",
                'correo_estado': estado_correo,
                'correo_detalle': detalle_correo,
            }

        msg_toast = ''
        if meta_mensaje:
            msg_toast = meta_mensaje
        elif asignacion_dict and campo == 'confirmo_asistencia' and valor_bool:
            msg_toast = f"Asistencia confirmada: Charla {asignacion.numero_charla}, Silla {asignacion.numero_silla}."
            if detalle_correo:
                msg_toast = f"{msg_toast} {detalle_correo}"
        elif campo == 'confirmo_asistencia' and not valor_bool:
            msg_toast = 'Confirmación de asistencia desmarcada.'
        else:
            msg_toast = 'Seguimiento actualizado.'

        return JsonResponse({
            'status': 'success',
            'campo': campo,
            'valor': getattr(candidato, campo),
            'auto_completado': auto_completado,
            'asignacion': asignacion_dict,
            'message': msg_toast,
        })
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Petición mal formada'}, status=400)
    except Exception as e:
        return error_interno('actualizar_seguimiento_candidato', e)


@login_required
@group_required('Reclutamiento')
@require_POST
def api_agregar_evento_candidato(request, pk):
    """
    Registra un evento manual o comentario/observación en el historial de la ficha del candidato,
    con soporte para subir una o múltiples imágenes de evidencia y responder JSON con el evento creado.
    """
    candidato = get_object_or_404(Candidato, pk=pk)
    from .forms import EventoCandidatoForm
    from .models import EventoCandidato, AdjuntoEventoCandidato

    form = EventoCandidatoForm(request.POST, request.FILES)
    if not form.is_valid():
        errores = []
        for field, errs in form.errors.items():
            errores.append(f"{field}: {', '.join(errs)}")
        return JsonResponse({
            'status': 'error',
            'message': 'Error al registrar evento: ' + '; '.join(errores)
        }, status=400)

    # Capturar y validar lista de evidencias (soporte múltiple)
    archivos_evidencia = request.FILES.getlist('imagenes') or request.FILES.getlist('imagen')
    for f in archivos_evidencia:
        if f.size > 10 * 1024 * 1024:
            return JsonResponse({
                'status': 'error',
                'message': f'El archivo {f.name} supera el límite de 10 MB.'
            }, status=400)
        ext = f.name.split('.')[-1].lower()
        if ext not in ['jpg', 'jpeg', 'png', 'webp', 'gif']:
            return JsonResponse({
                'status': 'error',
                'message': f'El archivo {f.name} no es una imagen válida (JPG, PNG, WEBP, GIF).'
            }, status=400)

    try:
        with transaction.atomic():
            evento = form.save(commit=False)
            evento.candidato = candidato
            evento.rut = candidato.rut
            evento.creado_por = request.user
            if archivos_evidencia:
                evento.imagen = archivos_evidencia[0]
            evento.save()

            for arch in archivos_evidencia:
                AdjuntoEventoCandidato.objects.create(
                    evento=evento,
                    imagen=arch
                )

            # Sincronizaciones automáticas de conveniencia según tipo de evento:
            if evento.tipo_evento == 'LLAMADO' and not candidato.fue_llamado:
                candidato.fue_llamado = True
                candidato.save(update_fields=['fue_llamado', 'fecha_actualizacion'])
            elif evento.tipo_evento == 'CONFIRMACION' and not candidato.confirmo_asistencia:
                candidato.confirmo_asistencia = True
                candidato.save(update_fields=['confirmo_asistencia', 'fecha_actualizacion'])
            elif evento.tipo_evento == 'ASISTENCIA' and not candidato.se_presento:
                candidato.se_presento = True
                candidato.save(update_fields=['se_presento', 'fecha_actualizacion'])

        fecha_local = timezone.localtime(evento.fecha_evento) if timezone.is_aware(evento.fecha_evento) else evento.fecha_evento
        lista_imgs = evento.lista_imagenes

        ESTILOS_EVENTOS = {
            'LLAMADO': {'icono': 'fa-solid fa-phone', 'color': 'emerald', 'badge': 'Llamado'},
            'SIN_RESPUESTA': {'icono': 'fa-solid fa-phone-slash', 'color': 'amber', 'badge': 'Sin Respuesta'},
            'CITADO_ENTREVISTA': {'icono': 'fa-solid fa-calendar-check', 'color': 'indigo', 'badge': 'Citado a Entrevista'},
            'RECHAZA_OFERTA': {'icono': 'fa-solid fa-user-xmark', 'color': 'rose', 'badge': 'Rechaza Oferta'},
            'CONFIRMACION': {'icono': 'fa-solid fa-circle-check', 'color': 'teal', 'badge': 'Confirmó Asistencia'},
            'ASISTENCIA': {'icono': 'fa-solid fa-user-check', 'color': 'purple', 'badge': 'Se Presentó'},
            'CONTACTO_WHATSAPP': {'icono': 'fa-brands fa-whatsapp', 'color': 'emerald', 'badge': 'WhatsApp'},
            'OBSERVACION': {'icono': 'fa-solid fa-comment-dots', 'color': 'sky', 'badge': 'Observación'},
            'DESCARTE': {'icono': 'fa-solid fa-ban', 'color': 'slate', 'badge': 'Descarte'},
            'BLOQUEO': {'icono': 'fa-solid fa-user-slash', 'color': 'rose', 'badge': 'Bloqueo / No Recomendable'},
            'DESBLOQUEO': {'icono': 'fa-solid fa-lock-open', 'color': 'emerald', 'badge': 'Desbloqueo / Rehabilitación'},
            'OTRO': {'icono': 'fa-solid fa-bookmark', 'color': 'slate', 'badge': 'Otro Evento'},
        }
        conf = ESTILOS_EVENTOS.get(evento.tipo_evento, {'icono': 'fa-solid fa-circle-info', 'color': 'sky', 'badge': evento.get_tipo_evento_display()})

        data_evento = {
            'id': evento.id,
            'tipo_evento': evento.tipo_evento,
            'tipo_evento_display': evento.get_tipo_evento_display(),
            'titulo': evento.titulo,
            'descripcion': evento.descripcion,
            'fecha_evento': fecha_local.strftime('%d/%m/%Y %H:%M'),
            'fecha_iso': fecha_local.isoformat(),
            'autor': request.user.get_full_name() or request.user.username,
            'icono': conf['icono'],
            'color': conf['color'],
            'badge': conf['badge'],
            'imagen_url': evento.imagen_url,
            'imagenes': lista_imgs,
        }

        # Si no fue llamada AJAX/fetch con JSON accept, redirigir
        is_ajax = (request.headers.get('x-requested-with') == 'XMLHttpRequest' or 
                   'application/json' in request.META.get('HTTP_ACCEPT', ''))
        if not is_ajax:
            messages.success(request, f'Evento "{evento.get_tipo_evento_display()}" registrado con éxito.')
            next_url = request.GET.get('next') or request.META.get('HTTP_REFERER') or reverse('editar_candidato', args=[candidato.id])
            return redirect(next_url)

        return JsonResponse({
            'status': 'success',
            'message': f'Evento "{evento.get_tipo_evento_display()}" registrado correctamente.',
            'evento': data_evento,
        })
    except Exception as e:
        logger.exception(f"Error al registrar evento manual para candidato {pk}: {e}")
        return JsonResponse({'status': 'error', 'message': f'Error interno: {str(e)}'}, status=500)


# NOTA: marcar_como_contratado se eliminó. Ninguna plantilla lo usaba y
# marcaba al candidato como CONTRATADO sin crearlo en Dotación, al revés
# que la versión masiva: reactivarlo habría dejado gente contratada que
# nunca llegaba a la dotación. La contratación va por
# contratar_candidatos_masivo, que sí sincroniza con Colaborador.

@login_required
@group_required('Reclutamiento')
@require_POST
def contratar_candidatos_masivo(request):
    try:
        data = json.loads(request.body)
        candidatos_ids = data.get('candidatos', [])
        fecha_contratacion = data.get('fecha_contratacion')

        candidatos = list(Candidato.objects.filter(id__in=candidatos_ids))
        if not candidatos:
            return JsonResponse({
                'status': 'error',
                'success': False,
                'message': 'No se encontraron candidatos seleccionados para procesar.'
            }, status=400)

        contratados = 0
        omitidos = []
        errores = []

        for candidato in candidatos:
            try:
                with transaction.atomic():
                    contratar_candidato(candidato, usuario=request.user, commit=True, fecha_contratacion=fecha_contratacion)
                    contratados += 1
            except ValueError as ve:
                msg = str(ve)
                if 'mantiene un contrato VIGENTE' in msg or candidato.estado == 'CONTRATADO':
                    omitidos.append(f"{candidato.nombre_completo or candidato.rut}")
                else:
                    errores.append(f"{candidato.nombre_completo or candidato.rut}: {msg}")
            except Exception as e:
                logger.error("[contratar_candidatos_masivo] Error al contratar candidato %s: %s", candidato.id, e)
                errores.append(f"{candidato.nombre_completo or candidato.rut}: {str(e)}")

        if contratados > 0:
            partes = [f"¡Se han contratado y traspasado {contratados} candidato{'s' if contratados > 1 else ''} a Dotación exitosamente!"]
            if omitidos:
                partes.append(f"{len(omitidos)} ya contaba{'n' if len(omitidos) > 1 else ''} con contrato activo en Dotación.")
            if errores:
                partes.append(f"{len(errores)} con error.")
            return JsonResponse({
                'status': 'success',
                'contratados': contratados,
                'omitidos': len(omitidos),
                'message': ' '.join(partes)
            })
        elif omitidos and not errores:
            return JsonResponse({
                'status': 'warning',
                'success': False,
                'contratados': 0,
                'omitidos': len(omitidos),
                'message': f"Los {len(omitidos)} candidato(s) seleccionados ya mantienen un contrato vigente activo en Dotación (o requieren finiquito previo)."
            }, status=400)
        else:
            detalle_err = '; '.join(errores) if errores else 'No se pudo contratar a los candidatos seleccionados.'
            return JsonResponse({
                'status': 'error',
                'success': False,
                'message': detalle_err
            }, status=400)
    except Exception as e:
        return error_interno('contratar_candidatos_masivo', e)


@login_required
@group_required('Reclutamiento')
@require_POST
def contratar_candidato_individual(request, pk):
    candidato = get_object_or_404(Candidato, pk=pk)
    try:
        fecha_contratacion = None
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            if request.body:
                try:
                    data = json.loads(request.body)
                    fecha_contratacion = data.get('fecha_contratacion')
                except json.JSONDecodeError:
                    pass
        else:
            fecha_contratacion = request.POST.get('fecha_contratacion')

        colaborador = contratar_candidato(candidato, usuario=request.user, commit=True, fecha_contratacion=fecha_contratacion)
        
        # Petición AJAX / JSON
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({
                'status': 'success',
                'candidato_id': candidato.id,
                'colaborador_rut': colaborador.rut,
                'message': f'Candidato {candidato.nombre_completo} contratado y traspasado a Dotación con éxito.'
            })
        
        messages.success(request, f'Candidato {candidato.nombre_completo} contratado y traspasado exitosamente a Dotación.')
        next_url = request.POST.get('next') or request.GET.get('next') or reverse('lista_candidatos')
        return redirect(next_url)
    except ValueError as ve:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'status': 'error', 'success': False, 'message': str(ve)}, status=400)
        messages.error(request, str(ve))
        return redirect('lista_candidatos')
    except Exception as e:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return error_interno('contratar_candidato_individual', e)
        messages.error(request, f'Error al contratar candidato: {e}')
        return redirect('lista_candidatos')

@login_required
@group_required('Reclutamiento')
@require_POST
def rechazar_candidato(request, pk):
    try:
        candidato = Candidato.objects.get(pk=pk)

        with transaction.atomic():
            solicitud_anterior = candidato.solicitud_asociada
            if candidato.solicitud_asociada is None:
                # Sin solicitud, el candidato vive en Base General: pasa a descartados
                candidato.estado = 'DESCARTADO'
                candidato.estado_ficha = 'DESCARTADO'
                candidato.save(update_fields=['estado', 'estado_ficha'])
                candidato_actual = candidato
                devuelto_a_base = True
            else:
                # Si se descarta de una solicitud, se traslada a la pestaña Descartados de Base General
                ficha_base = Candidato.objects.filter(
                    rut=candidato.rut, solicitud_asociada__isnull=True
                ).exclude(pk=candidato.pk).first()

                if ficha_base:
                    ficha_base.estado = 'DESCARTADO'
                    ficha_base.estado_ficha = 'DESCARTADO'
                    ficha_base.save(update_fields=['estado', 'estado_ficha'])
                    candidato.delete()
                    candidato_actual = ficha_base
                else:
                    candidato.solicitud_asociada = None
                    candidato.estado = 'DESCARTADO'
                    candidato.estado_ficha = 'DESCARTADO'
                    for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
                        setattr(candidato, campo, valor)
                    candidato.save()
                    candidato_actual = candidato
                devuelto_a_base = True

            # Registrar evento en bitacora de auditoria
            from .models import EventoCandidato
            desc_sol = f" ({solicitud_anterior.cargo})" if solicitud_anterior and hasattr(solicitud_anterior, 'cargo') else ""
            desc_evento = f"Descartado de la solicitud #{solicitud_anterior.id}{desc_sol}" if solicitud_anterior else "Descartado desde Base General"
            EventoCandidato.objects.create(
                candidato=candidato_actual,
                tipo_evento='DESCARTE',
                descripcion=desc_evento,
                creado_por=request.user
            )

        return JsonResponse({'success': True, 'devuelto_a_base': devuelto_a_base})
    except Candidato.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Candidato no encontrado'}, status=404)
    except Exception as e:
        return error_interno('rechazar_candidato', e)

@login_required
@group_required('Reclutamiento')
@require_POST
def asignar_reclutador(request, pk):
    try:
        data = json.loads(request.body)
        usuario_id = data.get('usuario_id')
        candidato = Candidato.objects.get(pk=pk)
        
        if usuario_id:
            from django.contrib.auth.models import User
            usuario = User.objects.get(id=usuario_id)
            candidato.asignado_a = usuario
        else:
            candidato.asignado_a = None
            
        candidato.save(update_fields=['asignado_a'])
        return JsonResponse({'success': True})
    except Candidato.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Candidato no encontrado'}, status=404)
    except Exception as e:
        return error_interno('asignar_reclutador', e)

@login_required
@group_required('Reclutamiento')
@require_POST
def asignar_reclutador_masivo(request):
    try:
        data = json.loads(request.body)
        candidato_ids = data.get('ids', [])
        usuario_id = data.get('usuario_id')
        
        if not candidato_ids:
            return JsonResponse({'status': 'error', 'message': 'No se enviaron candidatos'})

        usuario = None
        if usuario_id:
            from django.contrib.auth.models import User
            usuario = User.objects.filter(id=usuario_id).first()
            if usuario is None:
                return JsonResponse({'status': 'error', 'message': 'El responsable indicado no existe'}, status=400)

        with transaction.atomic():
            actualizados = Candidato.objects.filter(id__in=candidato_ids).update(asignado_a=usuario)

        return JsonResponse({'status': 'success', 'asignados': actualizados, 'errores': []})
    except Exception as e:
        return error_interno('asignar_reclutador_masivo', e)

# NOTA: completar_solicitud_api se eliminó. No lo usaba ninguna plantilla
# y desvinculaba a todos los no confirmados borrándoles el seguimiento. El
# cierre correcto vive en servicios.cerrar_solicitud_por_cupo, que expira
# enlaces sin destruir el trabajo de nadie.

@login_required
@group_required('Reclutamiento')
@require_POST
def liberar_candidato_api(request, pk):
    try:
        candidato = Candidato.objects.get(pk=pk)

        with transaction.atomic():
            # Si ya existe una ficha suya en la Base General, esta copia sobra.
            ya_esta_en_base = Candidato.objects.filter(
                rut=candidato.rut, solicitud_asociada__isnull=True
            ).exclude(pk=candidato.pk).exists()

            if ya_esta_en_base:
                candidato.delete()
            else:
                candidato.solicitud_asociada = None
                for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
                    setattr(candidato, campo, valor)
                candidato.save()

        return JsonResponse({'status': 'success', 'message': 'Candidato marcado como inasistente y liberado a la Base General.'})
    except Candidato.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Candidato no encontrado'}, status=404)
    except Exception as e:
        return error_interno('liberar_candidato_api', e)

@login_required
@group_required('Reclutamiento')
@require_POST
def expirar_links_masivo(request):
    """
    Expira los enlaces individuales de citación.

    Siempre acotado: o los candidatos seleccionados (`ids`, `candidatos_ids`
    o `candidato_id`), o los de UNA solicitud, o los de la Base General.
    Además de marcarlo como usado, se regenera el token: el enlace antiguo
    deja de existir aunque luego se reactive el seguimiento.
    """
    try:
        data = json.loads(request.body) if request.body else {}
        candidato_ids = data.get('ids') or data.get('candidatos_ids') or []
        if isinstance(candidato_ids, str):
            candidato_ids = candidato_ids.split(',')
        if data.get('candidato_id'):
            candidato_ids = list(candidato_ids) + [data.get('candidato_id')]
        candidato_ids = [int(i) for i in candidato_ids if str(i).strip().isdigit()]
        solicitud_id = data.get('solicitud_id')
        base_general = data.get('base_general')

        qs = Candidato.objects.filter(link_usado=False).exclude(estado='DESCARTADO')

        if candidato_ids:
            qs = qs.filter(id__in=candidato_ids)
            ambito = 'de los candidatos seleccionados'
        elif solicitud_id:
            qs = qs.filter(solicitud_asociada_id=solicitud_id)
            ambito = 'de esta solicitud'
        elif base_general:
            qs = qs.filter(solicitud_asociada__isnull=True)
            ambito = 'de la Base General'
        else:
            return JsonResponse({
                'status': 'error',
                'message': 'Debes indicar a qué candidatos aplicar: una selección, una solicitud o la Base General.'
            }, status=400)

        expirados = 0
        with transaction.atomic():
            for candidato in qs:
                candidato.link_usado = True
                candidato.link_token = uuid.uuid4()
                candidato.save(update_fields=['link_usado', 'link_token'])
                expirados += 1

        return JsonResponse({
            'status': 'success',
            'expirados': expirados,
            'actualizados': expirados,
            'ambito': ambito,
            'message': f'Se expiró el enlace de {expirados} candidato(s) {ambito}.',
        })
    except Exception as e:
        return error_interno('expirar_links_masivo', e)

@login_required
@group_required('Reclutamiento')
def verificar_rut_bloqueado(request):
    """
    Consulta de antecedentes para el mantenedor interno.

    Solo la usa el formulario del personal de Reclutamiento, nunca el
    portal público: el motivo de un bloqueo es información interna.
    """
    rut_bruto = request.GET.get('rut', '')
    try:
        rut = normalizar_rut(rut_bruto)
    except ValidationError as e:
        return JsonResponse({'exists': False, 'rut_invalido': True, 'message': str(e.message)})

    variantes = rut_variantes(rut)

    bloqueado, motivo = revisar_antecedentes(rut)
    if bloqueado:
        persona = (PersonaBloqueada.objects.filter(rut__in=variantes, activo=True).first()
                   or Colaborador.objects.filter(rut__in=variantes).first()
                   or Candidato.objects.filter(rut__in=variantes, recomendable=False).first())
        return JsonResponse({
            'exists': True,
            'bloqueado': True,
            'nombre': getattr(persona, 'nombre_completo', '') or '',
            'motivo': motivo,
            'vigente_en_dotacion': tiene_ficha_vigente_en_dotacion(rut),
        })

    colaborador = Colaborador.objects.filter(rut__in=variantes).first()
    candidato = Candidato.objects.filter(rut__in=variantes).order_by('-fecha_postulacion').first()

    if not colaborador and not candidato:
        return JsonResponse({'exists': False})

    datos = {}

    if colaborador:
        from .servicios import normalizar_datos_colaborador_dict
        datos_colab = normalizar_datos_colaborador_dict(colaborador, rut_limpio=limpiar_rut(rut))
        if not datos_colab.get('nombres') and not datos_colab.get('primer_apellido'):
            nombres, primer_apellido, segundo_apellido = partir_nombre(colaborador.nombre_completo)
            datos_colab['nombres'] = nombres
            datos_colab['primer_apellido'] = primer_apellido
            datos_colab['segundo_apellido'] = segundo_apellido
        datos.update({k: v for k, v in datos_colab.items() if v not in (None, '')})

    if candidato:
        datos_cand = {
            'nombres': candidato.nombres or '',
            'primer_apellido': candidato.primer_apellido or '',
            'segundo_apellido': candidato.segundo_apellido or '',
            'fecha_nacimiento': candidato.fecha_nacimiento.strftime('%Y-%m-%d') if candidato.fecha_nacimiento else '',
            'sexo': candidato.sexo or '',
            'estado_civil': candidato.estado_civil or '',
            'nacionalidad': candidato.nacionalidad or '',
            'telefono': candidato.telefono or '',
            'email': candidato.email or '',
            'ciudad': candidato.ciudad or '',
            'comuna': candidato.comuna or '',
            'sector': candidato.sector or '',
            'direccion': candidato.direccion or '',
            'numero': candidato.numero or '',
            'escolaridad': candidato.escolaridad or '',
            'titulo_profesional': candidato.titulo_profesional or '',
            'talla_ropa': candidato.talla_ropa or '',
            'numero_calzado': candidato.numero_calzado or '',
            'contacto_emergencia_nombre': candidato.contacto_emergencia_nombre or '',
            'contacto_emergencia_parentesco': candidato.contacto_emergencia_parentesco or '',
            'contacto_emergencia_telefono': candidato.contacto_emergencia_telefono or '',
            'afp': candidato.afp or '',
            'prevision_salud': candidato.prevision_salud or '',
            'isapre': candidato.isapre or '',
            'es_pensionado': bool(candidato.es_pensionado),
            'tipo_pension': candidato.tipo_pension or 'NO',
            'tiene_discapacidad': bool(candidato.tiene_discapacidad),
            'tipo_discapacidad': candidato.tipo_discapacidad or 'NO',
            'banco': candidato.banco or '',
            'tipo_cuenta': candidato.tipo_cuenta or '',
            'numero_cuenta': candidato.numero_cuenta or '',
            'preferencia_turno': candidato.preferencia_turno or '',
            'canal_origen': candidato.canal_origen_id or '',
            'experiencias': list(candidato.experiencias.values_list('id', flat=True)),
        }
        for k, v in datos_cand.items():
            if k == 'experiencias':
                if v and not datos.get('experiencias'):
                    datos['experiencias'] = v
            elif k not in datos or datos[k] in (None, ''):
                datos[k] = v

    # Deducir región a partir de la ciudad registrada para la cascada del formulario
    if datos.get('ciudad') and not datos.get('region'):
        from dotacion.models import Ciudad
        ciudad_obj = Ciudad.objects.filter(nombre_normalizado=datos['ciudad'].upper()).select_related('region').first()
        if ciudad_obj and ciudad_obj.region:
            datos['region'] = ciudad_obj.region.nombre

    return JsonResponse({
        'exists': True,
        'bloqueado': False,
        'ex_colaborador': bool(colaborador),
        'vigente_en_dotacion': bool(colaborador and colaborador.estado == Colaborador.Estado.VIGENTE),
        'datos': datos,
    })


@login_required
@group_required('Reclutamiento')
def verificar_telefono_duplicado(request):
    """
    API para verificar en tiempo real si un número de teléfono ya pertenece a otra
    persona en la base de postulantes o en Dotación activa/histórica.
    Utilizada en el formulario del mantenedor presencial para alertar al administrador.
    """
    telefono = request.GET.get('telefono', '').strip()
    rut = request.GET.get('rut', '').strip()

    if not telefono:
        return JsonResponse({'duplicado': False})

    from .telefono import buscar_duplicado_telefono
    duplicado = buscar_duplicado_telefono(telefono, excluir_rut=rut)
    if duplicado:
        return JsonResponse({
            'duplicado': True,
            'nombre': duplicado['nombre'],
            'rut': duplicado['rut'],
            'tipo': duplicado['tipo'],
            'estado': duplicado['estado'],
            'origen': duplicado['origen'],
            'mensaje': (
                f"Este número ya pertenece a {duplicado['nombre']} "
                f"(RUT {duplicado['rut']}) en {duplicado['origen']} [{duplicado['estado']}]."
            )
        })
    return JsonResponse({'duplicado': False})

@login_required
@group_required('Reclutamiento')
def descargar_plantilla_candidatos(request):
    import pandas as pd
    import io
    from django.http import HttpResponse
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    columns = [
        "RUT",
        "NOMBRES",
        "APELLIDO PATERNO",
        "APELLIDO MATERNO",
        "TELEFONO",
        "SEXO",
        "DIRECCION",
        "FECHA NACIMIENTO",
        "EMAIL"
    ]
    df = pd.DataFrame(columns=columns)
    
    # Fila de ejemplo
    df.loc[0] = [
        "12345678-9",
        "JUAN PABLO",
        "PEREZ",
        "COTAPOS",
        "912345678",
        "MASCULINO",
        "Av. Siempreviva 742, Springfield",
        "1990-05-15",
        "juan.perez@email.com"
    ]

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Plantilla')
        
        workbook = writer.book
        worksheet = writer.sheets['Plantilla']
        
        # Estilos
        header_font = Font(bold=True, color="FFFFFF")
        fill_obligatorio = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid") # Slate-900 (Aurora)
        fill_opcional = PatternFill(start_color="334155", end_color="334155", fill_type="solid") # Slate-700
        header_alignment = Alignment(horizontal="center", vertical="center")
        thin_border = Border(left=Side(style='thin', color='CBD5E1'), 
                             right=Side(style='thin', color='CBD5E1'), 
                             top=Side(style='thin', color='CBD5E1'), 
                             bottom=Side(style='thin', color='CBD5E1'))

        # Formato Cabecera y Anchos
        campos_obligatorios = ["RUT", "NOMBRES", "APELLIDO PATERNO", "TELEFONO"]
        anchos = {
            "RUT": 18,
            "NOMBRES": 25,
            "APELLIDO PATERNO": 22,
            "APELLIDO MATERNO": 22,
            "TELEFONO": 18,
            "SEXO": 16,
            "DIRECCION": 35,
            "FECHA NACIMIENTO": 20,
            "EMAIL": 28,
        }
        for col_num, column_title in enumerate(df.columns, 1):
            cell = worksheet.cell(row=1, column=col_num)
            cell.font = header_font
            cell.fill = fill_obligatorio if column_title in campos_obligatorios else fill_opcional
            cell.alignment = header_alignment
            cell.border = thin_border
            
            col_letter = get_column_letter(col_num)
            worksheet.column_dimensions[col_letter].width = anchos.get(column_title, 22)

        # Formato Fila de Ejemplo
        cell_alignment = Alignment(horizontal="left", vertical="center")
        cell_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid") # Slate-50
        
        for col_num in range(1, len(df.columns) + 1):
            cell = worksheet.cell(row=2, column=col_num)
            cell.alignment = cell_alignment
            cell.border = thin_border
            cell.fill = cell_fill
            
        worksheet.row_dimensions[1].height = 30 # Altura de cabecera

    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="plantilla_carga_candidatos.xlsx"'
    
    return response

@login_required
@group_required('Reclutamiento')
def carga_masiva_candidatos(request):
    import datetime
    import unicodedata

    def normalizar_col_key(c):
        if c is None:
            return ''
        texto = unicodedata.normalize('NFKD', str(c)).encode('ASCII', 'ignore').decode('utf-8')
        return re.sub(r'[^A-Z0-9]', '', texto.upper())

    def parsear_fecha_nacimiento(valor):
        if valor is None or pd.isna(valor):
            return None
        if isinstance(valor, datetime.date) and not isinstance(valor, datetime.datetime):
            return valor
        if isinstance(valor, datetime.datetime):
            return valor.date()
        if isinstance(valor, pd.Timestamp):
            return valor.to_pydatetime().date()
        texto = str(valor).strip()
        if not texto or texto.lower() in ('none', 'nan', 'nat', ''):
            return None
        if texto.endswith('.0'):
            texto = texto[:-2]
        for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%Y/%m/%d', '%d.%m.%Y'):
            try:
                return datetime.datetime.strptime(texto, fmt).date()
            except (ValueError, TypeError):
                pass
        return None

    if request.method == 'POST':
        form = CargaMasivaCandidatosForm(request.POST, request.FILES)
        if form.is_valid():
            archivo = request.FILES['archivo']
            solicitud = None
            
            try:
                if archivo.name.endswith('.csv'):
                    df = pd.read_csv(archivo, dtype=str)
                else:
                    df = pd.read_excel(archivo, dtype=str)
                
                # Mapeo de columnas del DataFrame por clave normalizada
                col_map = {}
                for col in df.columns:
                    key = normalizar_col_key(col)
                    if key:
                        col_map[key] = col

                def obtener_valor(row, aliases):
                    for alias in aliases:
                        if alias in col_map:
                            val = row.get(col_map[alias])
                            if val is not None and not pd.isna(val):
                                val_str = str(val).strip()
                                if val_str.endswith('.0'):
                                    val_str = val_str[:-2].strip()
                                if val_str and val_str.lower() not in ('nan', 'none', 'nat'):
                                    return val_str
                    return ''

                candidatos_creados = 0
                candidatos_actualizados = 0
                descartados = []
                bloqueados = []
                advertencias_telefono = []

                ALIAS_RUT = ['RUT', 'RUTTRABAJADOR', 'RUN', 'DNI', 'IDENTIFICACION', 'CEDULA']
                ALIAS_NOMBRE_COMPLETO = ['NOMBRECOMPLETO', 'NOMBRESYAPELLIDOS', 'NOMBRESTRABAJADOR', 'POSTULANTE', 'CANDIDATO']
                ALIAS_NOMBRES = ['NOMBRES', 'NOMBRE', 'PRIMERNOMBRE', 'PRIMERNOMBRES']
                ALIAS_AP_PATERNO = ['APPATERNO', 'APELLIDOPATERNO', 'PATERNO', '1ERAPELLIDO', 'PRIMERAPELLIDO', 'APELLIDOS']
                ALIAS_AP_MATERNO = ['APMATERNO', 'APELLIDOMATERNO', 'MATERNO', '2DOAPELLIDO', 'SEGUNDOAPELLIDO']
                ALIAS_TELEFONO = ['TELEFONO', 'CELULAR', 'FONO', 'MOVIL', 'WHATSAPP', 'NUMERO', 'CONTACTO', 'TELEFONOMOVIL', 'TELEFONODECONTACTO']
                ALIAS_SEXO = ['SEXO', 'GENERO']
                ALIAS_DIRECCION = ['DIRECCION', 'DOMICILIO', 'CALLE']
                ALIAS_FECHA_NAC = ['FECHANACIMIENTO', 'FECHADENACIMIENTO', 'FECNAC', 'NACIMIENTO']
                ALIAS_EMAIL = ['EMAIL', 'CORREO', 'CORREOELECTRONICO']
                ALIAS_BLOQUEADOS = ['BLOQUEADOS', 'BLOQUEADO', 'ANTECEDENTES', 'RECOMENDABLE']

                # Sin participación en la temporada el candidato no aparece en el
                # listado ni en las búsquedas, que se acotan a la temporada activa.
                temporada_carga = obtener_temporada_activa(request)

                # Canal de captación por defecto para importaciones de plantilla: SOLICITUD DE INGRESO
                canal_solicitud_ingreso = OrigenInscripcionCatalogo.objects.filter(
                    nombre__iexact='SOLICITUD DE INGRESO'
                ).first()
                if not canal_solicitud_ingreso:
                    canal_solicitud_ingreso, _ = OrigenInscripcionCatalogo.objects.get_or_create(
                        nombre='SOLICITUD DE INGRESO',
                        defaults={'activo': True, 'orden': 0}
                    )

                for _, row in df.iterrows():
                    rut_raw = obtener_valor(row, ALIAS_RUT)
                    nombre_completo_raw = obtener_valor(row, ALIAS_NOMBRE_COMPLETO)
                    nombres_raw = obtener_valor(row, ALIAS_NOMBRES)
                    ap_paterno_raw = obtener_valor(row, ALIAS_AP_PATERNO)
                    ap_materno_raw = obtener_valor(row, ALIAS_AP_MATERNO)
                    telefono_raw = obtener_valor(row, ALIAS_TELEFONO)

                    # Si toda la fila está vacía, ignorar
                    if not rut_raw and not nombre_completo_raw and not nombres_raw and not telefono_raw:
                        continue

                    # Determinar nombres y apellidos descompuestos
                    if ap_paterno_raw or ap_materno_raw:
                        nombres = nombres_raw or nombre_completo_raw
                        ap_paterno = ap_paterno_raw
                        ap_materno = ap_materno_raw
                        nombre_completo = f"{nombres} {ap_paterno} {ap_materno}".strip()
                    elif nombre_completo_raw or nombres_raw:
                        texto_nombre = nombre_completo_raw or nombres_raw
                        nomb, ap_pat, ap_mat = partir_nombre(texto_nombre)
                        nombres = nomb
                        ap_paterno = ap_pat
                        ap_materno = ap_mat
                        nombre_completo = f"{nombres} {ap_paterno} {ap_materno}".strip()
                    else:
                        nombres = ''
                        ap_paterno = ''
                        ap_materno = ''
                        nombre_completo = ''

                    nombres = normalizar_texto_etl(nombres)
                    ap_paterno = normalizar_texto_etl(ap_paterno)
                    ap_materno = normalizar_texto_etl(ap_materno)
                    nombre_completo = normalizar_texto_etl(nombre_completo)
                    nombre_visible = nombre_completo or f"{nombres} {ap_paterno} {ap_materno}".strip()

                    # 1. Validar RUT (Obligatorio)
                    if not rut_raw:
                        descartados.append({
                            'rut': '—',
                            'nombre': nombre_visible or '—',
                            'motivo': 'Falta el RUT (campo obligatorio)'
                        })
                        continue

                    rut_limpio = normalizar_rut_silencioso(rut_raw)
                    if not rut_limpio:
                        descartados.append({
                            'rut': rut_raw,
                            'nombre': nombre_visible or '—',
                            'motivo': 'RUT inválido (dígito verificador incorrecto)'
                        })
                        continue

                    # 2. Validar dotación vigente
                    if tiene_ficha_vigente_en_dotacion(rut_limpio):
                        colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut_limpio)).first()
                        descartados.append({
                            'rut': rut_limpio,
                            'nombre': nombre_visible or (colaborador.nombre_completo if colaborador else rut_limpio),
                            'motivo': 'Ficha vigente en dotación'
                        })
                        continue

                    # 3. Validar Nombre (Obligatorio)
                    if not nombre_visible:
                        descartados.append({
                            'rut': rut_limpio,
                            'nombre': '—',
                            'motivo': 'Falta el nombre (campo obligatorio)'
                        })
                        continue

                    # 4. Validar Teléfono (Obligatorio)
                    if not telefono_raw:
                        descartados.append({
                            'rut': rut_limpio,
                            'nombre': nombre_visible,
                            'motivo': 'Falta el teléfono (campo obligatorio)'
                        })
                        continue

                    telefono_normalizado = normalizar_telefono_chile(telefono_raw)
                    if not telefono_normalizado:
                        advertencias_telefono.append({
                            'rut': rut_limpio,
                            'nombre': nombre_visible,
                            'telefono': telefono_raw,
                        })
                        telefono_final = telefono_raw
                    else:
                        telefono_final = telefono_normalizado

                    # Campos opcionales
                    sexo_raw = obtener_valor(row, ALIAS_SEXO).upper()
                    sexo_db = ''
                    if 'FEM' in sexo_raw:
                        sexo_db = 'FEMENINO'
                    elif 'MASC' in sexo_raw:
                        sexo_db = 'MASCULINO'

                    direccion = obtener_valor(row, ALIAS_DIRECCION)
                    email = obtener_valor(row, ALIAS_EMAIL)

                    fecha_nac_val = None
                    for alias in ALIAS_FECHA_NAC:
                        if alias in col_map:
                            raw_fec = row.get(col_map[alias])
                            fecha_nac_val = parsear_fecha_nacimiento(raw_fec)
                            if fecha_nac_val:
                                break

                    # Antecedentes / Bloqueo
                    bloqueado, motivo_bloqueo = revisar_antecedentes(rut_limpio)
                    bloqueados_raw = obtener_valor(row, ALIAS_BLOQUEADOS).upper()
                    if bloqueados_raw and bloqueados_raw != 'RECOMENDABLE':
                        bloqueado = True
                        motivo_bloqueo = motivo_bloqueo or f'Marcado en el Excel: {bloqueados_raw}'

                    if bloqueado:
                        bloqueados.append({
                            'rut': rut_limpio,
                            'nombre': nombre_visible,
                            'motivo': motivo_bloqueo,
                        })

                    colaborador_previo = Colaborador.objects.filter(rut__in=rut_variantes(rut_limpio)).first()

                    # Buscar candidato existente
                    candidato = Candidato.objects.filter(rut__in=rut_variantes(rut_limpio)).first()
                    if candidato:
                        # Si el candidato ya participa en OTRA solicitud que sigue activa, no traspasarlo silenciosamente
                        if (
                            solicitud
                            and candidato.solicitud_asociada_id
                            and candidato.solicitud_asociada_id != solicitud.id
                            and candidato.solicitud_asociada.estado in ('ABIERTA', 'PENDIENTE')
                        ):
                            descartados.append({
                                'rut': rut_limpio,
                                'nombre': nombre_visible,
                                'motivo': f'Omitido: Ya participa en Solicitud #{candidato.solicitud_asociada_id} ({candidato.solicitud_asociada.cargo})'
                            })
                            continue

                        if candidato.solicitud_asociada_id != (solicitud.id if solicitud else None):
                            candidato.solicitud_origen = candidato.solicitud_asociada
                        candidato.solicitud_asociada = solicitud

                        if nombres:
                            candidato.nombres = nombres
                        if ap_paterno:
                            candidato.primer_apellido = ap_paterno
                        if ap_materno:
                            candidato.segundo_apellido = ap_materno
                        if nombre_completo:
                            candidato.nombre_completo = nombre_completo

                        if telefono_final:
                            candidato.telefono = telefono_final

                        # Campos opcionales: no sobreescribir si vienen vacíos en el Excel
                        if sexo_db:
                            candidato.sexo = sexo_db
                        elif not candidato.sexo and colaborador_previo and colaborador_previo.sexo:
                            candidato.sexo = colaborador_previo.sexo.upper()

                        if direccion:
                            candidato.direccion = direccion
                        elif not candidato.direccion and colaborador_previo and colaborador_previo.direccion:
                            candidato.direccion = colaborador_previo.direccion

                        if email:
                            candidato.email = email
                        elif not candidato.email and colaborador_previo and colaborador_previo.email:
                            candidato.email = colaborador_previo.email

                        if fecha_nac_val:
                            candidato.fecha_nacimiento = fecha_nac_val
                        elif not candidato.fecha_nacimiento and colaborador_previo and colaborador_previo.fecha_nacimiento:
                            candidato.fecha_nacimiento = colaborador_previo.fecha_nacimiento

                        candidato.recomendable = not bloqueado
                        if motivo_bloqueo:
                            candidato.motivo_bloqueo = motivo_bloqueo

                        if not candidato.canal_origen:
                            candidato.canal_origen = canal_solicitud_ingreso
                        if not candidato.origen_postulacion or candidato.origen_postulacion in ('WEB', 'MANUAL'):
                            candidato.origen_postulacion = 'MASIVA'

                        candidato.save()
                        candidatos_actualizados += 1
                    else:
                        sexo_crear = sexo_db or ((colaborador_previo.sexo or '').upper() if colaborador_previo else '')
                        direccion_crear = direccion or (colaborador_previo.direccion if colaborador_previo else '')
                        email_crear = email or (colaborador_previo.email if colaborador_previo else '')
                        fecha_nac_crear = fecha_nac_val or (colaborador_previo.fecha_nacimiento if colaborador_previo else None)
                        ciudad_crear = colaborador_previo.ciudad if (colaborador_previo and not direccion) else ''
                        comuna_crear = colaborador_previo.comuna if (colaborador_previo and not direccion) else ''
                        origen = 'FINIQUITADO' if colaborador_previo else 'MASIVA'

                        candidato = Candidato.objects.create(
                            rut=rut_limpio,
                            nombres=nombres,
                            primer_apellido=ap_paterno,
                            segundo_apellido=ap_materno,
                            nombre_completo=nombre_completo,
                            telefono=telefono_final,
                            sexo=sexo_crear,
                            direccion=direccion_crear,
                            fecha_nacimiento=fecha_nac_crear,
                            email=email_crear,
                            ciudad=ciudad_crear,
                            comuna=comuna_crear,
                            solicitud_asociada=solicitud,
                            canal_origen=canal_solicitud_ingreso,
                            estado='NUEVO',
                            stage='COMPLETADO',
                            recomendable=not bloqueado,
                            motivo_bloqueo=motivo_bloqueo,
                            origen_postulacion=origen
                        )
                        candidatos_creados += 1

                    if temporada_carga:
                        registrar_participacion_temporada(
                            candidato=candidato,
                            temporada=temporada_carga,
                            solicitud=solicitud,
                            origen=candidato.origen_postulacion or 'MASIVA',
                            canal=candidato.canal_origen or canal_solicitud_ingreso,
                        )

                context = {
                    'form': CargaMasivaCandidatosForm(),
                    'candidatos_creados': candidatos_creados,
                    'candidatos_actualizados': candidatos_actualizados,
                    'descartados': descartados,
                    'bloqueados': bloqueados,
                    'advertencias_telefono': advertencias_telefono,
                    'cargados_ok': True
                }
                return render(request, 'reclutamiento/carga_masiva.html', context)

            except Exception as e:
                logger.exception('[reclutamiento] Error procesando la carga masiva: %s', e)
                messages.error(request, 'No se pudo procesar el archivo. Revisa que tenga las columnas requeridas.')
    else:
        form = CargaMasivaCandidatosForm()
        
    return render(request, 'reclutamiento/carga_masiva.html', {'form': form})

# ==========================================
# 4. PORTAL PÚBLICO DE REGISTRO
# ==========================================

class RegistroPublicoView(ContextoUbicacionesMixin, CreateView):
    """
    Portal de postulación abierto al público: inscribe postulantes en la Base
    General. No existe postulación directa a una solicitud; los postulantes se
    asignan a un cargo desde reclutamiento y se citan con su enlace individual.

    Regla de privacidad: el formulario público JAMÁS precarga ni muestra datos de
    terceros o de postulaciones anteriores en el navegador. La revisión de antecedentes
    y la vinculación con el historial se realiza estrictamente en el backend.
    """

    model = Candidato
    form_class = CandidatoPublicoForm
    template_name = 'reclutamiento/publico_registro.html'
    success_url = reverse_lazy('registro_publico_exito')

    def dispatch(self, request, *args, **kwargs):
        from .models import ConfiguracionGeneralReclutamiento
        config_gral = ConfiguracionGeneralReclutamiento.get_solo()
        if not config_gral.portal_publico_abierto:
            return render(request, 'reclutamiento/portal_desactivado.html', {
                'mensaje': config_gral.mensaje_portal_desactivado
            }, status=403)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, Temporada, ImagenFondoPortal
        context['experiencias_disponibles'] = ExperienciaLaboralCatalogo.objects.filter(activo=True).order_by('orden', 'nombre')
        context['config_gral'] = ConfiguracionGeneralReclutamiento.get_solo()
        context['fondos_portal'] = ImagenFondoPortal.objects.filter(activo=True).order_by('orden', '-creado_el')

        temporada_slug = self.request.GET.get('temporada')
        temp_activa = None
        if temporada_slug:
            temp_activa = Temporada.objects.filter(slug=temporada_slug, estado__in=['PLANIFICADA', 'EN_CURSO']).first()
        if not temp_activa:
            temp_activa = Temporada.objects.filter(es_vigente_defecto=True, estado__in=['PLANIFICADA', 'EN_CURSO']).first()
        context['temporada_activa'] = temp_activa
        return context

    def form_valid(self, form):
        from django.utils import timezone
        from .models import Temporada
        from .servicios import registrar_participacion_temporada
        foto_b64 = form.cleaned_data.get('foto_facial_base64')
        rut = form.cleaned_data.get('rut', '')
        telefono = form.cleaned_data.get('telefono', '')

        # Regla de Oro: Evitar que la gente se inscriba con nombres distintos y con el mismo número.
        # Si una persona en el portal público se inscribe con un teléfono que ya existe para otra
        # persona en la base de postulantes o en cualquier ficha activa, simplemente se omite el registro.
        from .telefono import buscar_duplicado_telefono
        duplicado_tel = buscar_duplicado_telefono(telefono, excluir_rut=rut)
        if duplicado_tel:
            logger.warning(
                "[reclutamiento] Postulación pública OMITIDA por teléfono repetido: "
                "RUT ingresado %s con teléfono %s ya pertenece a %s (RUT %s, %s en %s).",
                rut, telefono, duplicado_tel['nombre'], duplicado_tel['rut'],
                duplicado_tel['estado'], duplicado_tel['origen']
            )
            # Omitir silenciosamente el registro sin almacenar cambios ni crear nueva ficha
            return redirect(self.get_success_url())

        # Revisión silenciosa de antecedentes: el postulante ve la misma pantalla de éxito
        bloqueado, motivo = revisar_antecedentes(rut)
        if tiene_ficha_vigente_en_dotacion(rut):
            bloqueado, motivo = True, 'Ya tiene ficha vigente en Dotación'

        experiencias = form.cleaned_data.get('experiencias')

        # Determinar temporada aplicable
        temporada_slug = self.request.GET.get('temporada')
        temp_obj = None
        if temporada_slug:
            temp_obj = Temporada.objects.filter(slug=temporada_slug, estado__in=['PLANIFICADA', 'EN_CURSO']).first()
        if not temp_obj:
            temp_obj = Temporada.objects.filter(es_vigente_defecto=True, estado__in=['PLANIFICADA', 'EN_CURSO']).first()

        # Capturar canal o punto de captación manual/presencial si vino por parámetro URL
        from .models import OrigenInscripcionCatalogo
        canal_param = self.request.GET.get('canal') or self.request.GET.get('origen')
        canal_obj = None
        if canal_param:
            canal_param_str = str(canal_param).strip()
            if canal_param_str.startswith('CANAL_'):
                canal_obj = OrigenInscripcionCatalogo.objects.filter(id=canal_param_str[6:], activo=True).first()
            elif canal_param_str.isdigit():
                canal_obj = OrigenInscripcionCatalogo.objects.filter(id=canal_param_str, activo=True).first()
            if not canal_obj:
                canal_obj = OrigenInscripcionCatalogo.objects.filter(nombre__iexact=canal_param_str, activo=True).first()

        # Si no se especifica canal en la URL, el canal oficial por defecto es PORTAL WEB
        if not canal_obj:
            canal_obj = OrigenInscripcionCatalogo.objects.filter(nombre='PORTAL WEB', activo=True).first()

        # Una ficha por persona: se busca por RUT, no por ámbito.
        candidato_existente = Candidato.objects.filter(rut=rut).first()

        if candidato_existente:
            # Actualizar todos los datos suministrados por el postulante
            for field, val in form.cleaned_data.items():
                if field not in ('foto_facial_base64', 'experiencias', 'solicitud_asociada') and hasattr(candidato_existente, field):
                    setattr(candidato_existente, field, val)

            candidato_existente.acepta_politica_privacidad = True
            candidato_existente.fecha_consentimiento_privacidad = timezone.now()
            candidato_existente.version_politica_privacidad = 'v1.0'
            candidato_existente.origen_postulacion = 'WEB'
            if canal_obj:
                candidato_existente.canal_origen = canal_obj

            # Al inscribirse en la Base General: si trabajó antes en la empresa
            # es Ex Colaborador (FINIQUITADO), si no, Postulante Nuevo.
            # Postular no saca a nadie de la solicitud en que ya esté.
            if not candidato_existente.solicitud_asociada_id:
                es_ex = Colaborador.objects.filter(rut__in=rut_variantes(rut)).exists()
                candidato_existente.estado_ficha = 'FINIQUITADO' if es_ex else 'POSTULANTE'
                if candidato_existente.estado not in ('CONTRATADO', 'DESCARTADO'):
                    candidato_existente.estado = 'NUEVO'

            if bloqueado:
                candidato_existente.recomendable = False
                candidato_existente.motivo_bloqueo = motivo

            candidato_existente.save()
            if experiencias is not None:
                candidato_existente.experiencias.set(experiencias)

            # Registrar participación en la temporada activa
            if temp_obj:
                registrar_participacion_temporada(
                    candidato=candidato_existente,
                    temporada=temp_obj,
                    solicitud=None,
                    origen='WEB',
                    canal=canal_obj,
                    estado_proceso='POSTULANTE',
                )

            self.object = candidato_existente
            return redirect(self.get_success_url())

        # Si no existía, crear nueva ficha
        form.instance.origen_postulacion = 'WEB'
        if canal_obj:
            form.instance.canal_origen = canal_obj
        es_ex = Colaborador.objects.filter(rut__in=rut_variantes(rut)).exists()
        form.instance.estado_ficha = 'FINIQUITADO' if es_ex else 'POSTULANTE'
        form.instance.acepta_politica_privacidad = True
        form.instance.fecha_consentimiento_privacidad = timezone.now()
        form.instance.version_politica_privacidad = 'v1.0'

        if bloqueado:
            form.instance.recomendable = False
            form.instance.motivo_bloqueo = motivo
            logger.info('[reclutamiento] Postulación pública de persona bloqueada (%s): %s', rut, motivo)

        response = super().form_valid(form)
        if temp_obj and self.object:
            registrar_participacion_temporada(
                candidato=self.object,
                temporada=temp_obj,
                solicitud=None,
                origen='WEB',
                canal=canal_obj,
                estado_proceso='POSTULANTE',
            )
        return response

    def form_invalid(self, form):
        return super().form_invalid(form)

def registro_publico_exito(request):
    from .models import ConfiguracionGeneralReclutamiento, ImagenFondoPortal
    return render(request, 'reclutamiento/publico_exito.html', {
        'config_gral': ConfiguracionGeneralReclutamiento.get_solo(),
        'fondos_portal': ImagenFondoPortal.objects.filter(activo=True).order_by('orden', '-creado_el'),
    })


def politica_privacidad_view(request):
    """
    Vista legal informativa sobre la Política de Tratamiento de Datos Personales
    Laborales conforme a la Ley N° 21.719 y Ley N° 19.628.
    """
    return render(request, 'reclutamiento/politica_privacidad.html')


@login_required
@group_required('Reclutamiento')
def administracion_experiencias_view(request):
    """
    Mantenedor para la administración de experiencias laborales, orígenes de inscripción manual
    y configuración global del portal público.
    """
    from .models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, OrigenInscripcionCatalogo, ImagenFondoPortal
    from .forms import ExperienciaLaboralCatalogoForm, ConfiguracionPortalForm, OrigenInscripcionCatalogoForm, ImagenFondoPortalForm

    config_gral = ConfiguracionGeneralReclutamiento.get_solo()
    experiencias = ExperienciaLaboralCatalogo.objects.all().order_by('orden', 'nombre')
    origenes_captacion = OrigenInscripcionCatalogo.objects.all().order_by('orden', 'nombre')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'guardar_config_portal':
            form_config = ConfiguracionPortalForm(request.POST, request.FILES, instance=config_gral)
            if form_config.is_valid():
                form_config.save()
                messages.success(request, 'Configuración general del portal público actualizada exitosamente.')
            else:
                errores = '; '.join(e for lista in form_config.errors.values() for e in lista)
                messages.error(request, f'No se pudo guardar la configuración del portal: {errores}')
            return redirect('administracion_experiencias')
        elif action == 'guardar_sillas_por_charla':
            valor = request.POST.get('sillas_por_charla', '').strip()
            if valor.isdigit() and 1 <= int(valor) <= 500:
                config_gral.sillas_por_charla = int(valor)
                config_gral.save(update_fields=['sillas_por_charla'])
                messages.success(request, f'Cupo de charlas actualizado: {valor} sillas por charla.')
            else:
                messages.error(request, 'El cupo de sillas por charla debe ser un número entre 1 y 500.')
            return redirect('administracion_experiencias')
        elif action == 'subir_fondo_portal':
            archivos = request.FILES.getlist('imagenes') or request.FILES.getlist('imagen')
            titulo = request.POST.get('titulo', '').strip()
            if archivos:
                subidos = 0
                for arch in archivos:
                    nombre_titulo = titulo if (subidos == 0 and titulo) else (f"{titulo} ({subidos + 1})" if titulo else "")
                    ImagenFondoPortal.objects.create(
                        imagen=arch,
                        titulo=nombre_titulo,
                        activo=True
                    )
                    subidos += 1
                messages.success(request, f'Se agregaron {subidos} imagen(es) de fondo al portal público.')
            else:
                messages.error(request, 'Debes seleccionar al menos un archivo de imagen para subir.')
            return redirect('administracion_experiencias')
        elif action == 'toggle_fondo_portal':
            fondo_id = request.POST.get('fondo_id')
            if fondo_id and str(fondo_id).isdigit():
                fondo = ImagenFondoPortal.objects.filter(id=int(fondo_id)).first()
                if fondo:
                    fondo.activo = not fondo.activo
                    fondo.save(update_fields=['activo'])
                    estado = "activada" if fondo.activo else "desactivada"
                    messages.success(request, f'Imagen de fondo {estado}.')
            return redirect('administracion_experiencias')
        elif action == 'eliminar_fondo_portal_item':
            fondo_id = request.POST.get('fondo_id')
            if fondo_id and str(fondo_id).isdigit():
                fondo = ImagenFondoPortal.objects.filter(id=int(fondo_id)).first()
                if fondo:
                    if fondo.imagen:
                        try:
                            fondo.imagen.delete(save=False)
                        except Exception:
                            pass
                    fondo.delete()
                    messages.success(request, 'Imagen de fondo eliminada correctamente.')
            return redirect('administracion_experiencias')
        elif action == 'eliminar_fondo_portal':
            if config_gral.imagen_fondo:
                config_gral.imagen_fondo.delete(save=False)
                config_gral.imagen_fondo = None
                config_gral.save(update_fields=['imagen_fondo'])
                messages.success(request, 'Imagen de fondo del portal eliminada correctamente.')
            return redirect('administracion_experiencias')
        elif action == 'crear_experiencia':
            form_exp = ExperienciaLaboralCatalogoForm(request.POST)
            if form_exp.is_valid():
                form_exp.save()
                messages.success(request, f'Experiencia "{form_exp.instance.nombre}" agregada al catálogo.')
                return redirect('administracion_experiencias')
            else:
                messages.error(request, 'Error al guardar la experiencia. Verifique que el nombre no esté duplicado.')
        elif action == 'toggle_experiencia':
            ids_raw = request.POST.getlist('experiencia_ids') or [request.POST.get('experiencia_id')]
            ids = [int(x) for x in ids_raw if str(x).strip().isdigit()]
            exps = ExperienciaLaboralCatalogo.objects.filter(id__in=ids)
            count = exps.count()
            if count == 1:
                exp = exps.first()
                exp.activo = not exp.activo
                exp.save()
                estado = "activada" if exp.activo else "desactivada"
                messages.success(request, f'Experiencia "{exp.nombre}" {estado}.')
            elif count > 1:
                for exp in exps:
                    exp.activo = not exp.activo
                    exp.save()
                messages.success(request, f'Se cambió el estado de {count} experiencias.')
            return redirect('administracion_experiencias')
        elif action == 'eliminar_experiencia':
            ids_raw = request.POST.getlist('experiencia_ids') or [request.POST.get('experiencia_id')]
            ids = [int(x) for x in ids_raw if str(x).strip().isdigit()]
            exps = ExperienciaLaboralCatalogo.objects.filter(id__in=ids)
            count = exps.count()
            if count == 1:
                nombre = exps.first().nombre
                exps.delete()
                messages.success(request, f'Experiencia "{nombre}" eliminada del catálogo.')
            elif count > 1:
                exps.delete()
                messages.success(request, f'Se eliminaron {count} experiencias del catálogo.')
            return redirect('administracion_experiencias')
        elif action == 'crear_origen':
            form_ori = OrigenInscripcionCatalogoForm(request.POST)
            if form_ori.is_valid():
                form_ori.save()
                messages.success(request, f'Origen "{form_ori.instance.nombre}" agregado al catálogo.')
                return redirect('administracion_experiencias')
            else:
                messages.error(request, 'Error al guardar el origen. Verifique que el nombre no esté duplicado.')
        elif action == 'toggle_origen':
            ids_raw = request.POST.getlist('origen_ids') or [request.POST.get('origen_id')]
            ids = [int(x) for x in ids_raw if str(x).strip().isdigit()]
            oris = OrigenInscripcionCatalogo.objects.filter(id__in=ids)
            count = oris.count()
            if count == 1:
                ori = oris.first()
                ori.activo = not ori.activo
                ori.save()
                estado = "activado" if ori.activo else "desactivado"
                messages.success(request, f'Origen "{ori.nombre}" {estado}.')
            elif count > 1:
                for ori in oris:
                    ori.activo = not ori.activo
                    ori.save()
                messages.success(request, f'Se cambió el estado de {count} orígenes.')
            return redirect('administracion_experiencias')
        elif action == 'eliminar_origen':
            ids_raw = request.POST.getlist('origen_ids') or [request.POST.get('origen_id')]
            ids = [int(x) for x in ids_raw if str(x).strip().isdigit()]
            oris = OrigenInscripcionCatalogo.objects.filter(id__in=ids)
            count = oris.count()
            if count == 1:
                nombre = oris.first().nombre
                oris.delete()
                messages.success(request, f'Origen "{nombre}" eliminado del catálogo.')
            elif count > 1:
                oris.delete()
                messages.success(request, f'Se eliminaron {count} orígenes del catálogo.')
            return redirect('administracion_experiencias')

    context = {
        'experiencias': experiencias,
        'origenes_captacion': origenes_captacion,
        'config_gral': config_gral,
        'fondos_portal': ImagenFondoPortal.objects.all().order_by('orden', '-creado_el'),
        'form_exp': ExperienciaLaboralCatalogoForm(),
        'form_origen': OrigenInscripcionCatalogoForm(),
        'form_config': ConfiguracionPortalForm(instance=config_gral),
        'form_fondo': ImagenFondoPortalForm(),
    }
    return render(request, 'reclutamiento/administracion_experiencias.html', context)



# ==========================================
# 5. SUBIDA SEGURA DE FOTOS Y WHATSAPP
# ==========================================

import urllib.parse

def subir_postulacion(request, token):
    # Buscar candidato por su link_token único
    try:
        token_uuid = uuid.UUID(str(token))
    except (ValueError, AttributeError):
        return render(request, 'reclutamiento/link_expirado.html', status=400)
    
    candidato = Candidato.objects.filter(link_token=token_uuid).first()
    if not candidato:
        return render(request, 'reclutamiento/link_expirado.html', status=400)
    
    # Si el link ya fue usado, mostrar página de expirado
    if candidato.link_usado:
        return render(request, 'reclutamiento/link_expirado.html', status=400)
        
    # Si viene con un POST para declinar
    if request.method == 'POST' and 'rechazar' in request.POST:
        with transaction.atomic():
            solicitud_anterior = candidato.solicitud_asociada
            candidato.rechaza_fotos = True
            candidato.estado = 'DESCARTADO'
            candidato.estado_ficha = 'DESCARTADO'
            candidato.solicitud_asociada = None

            for campo, valor in CAMPOS_SEGUIMIENTO_LIMPIOS.items():
                setattr(candidato, campo, valor)

            candidato.link_usado = True
            candidato.save()

            # Registrar evento en bitácora de auditoría
            from .models import EventoCandidato
            desc_sol = f" de la solicitud #{solicitud_anterior.id} ({solicitud_anterior.cargo})" if solicitud_anterior and hasattr(solicitud_anterior, 'cargo') else ""
            desc_evento = f"Declinó citación (No asistiré){desc_sol} a través del formulario público."
            EventoCandidato.objects.create(
                candidato=candidato,
                tipo_evento='RECHAZA_OFERTA',
                descripcion=desc_evento,
                creado_por=request.user if request.user.is_authenticated else None
            )

            # Sincronizar participación en temporada si corresponde
            if solicitud_anterior and solicitud_anterior.temporada:
                from .servicios import registrar_participacion_temporada
                registrar_participacion_temporada(
                    candidato=candidato,
                    temporada=solicitud_anterior.temporada,
                    solicitud=solicitud_anterior,
                    estado_proceso='DESCARTADO',
                    confirmo_asistencia=False,
                )

        from .models import ConfiguracionGeneralReclutamiento
        return render(request, 'reclutamiento/publico_exito.html', {
            'mensaje_personalizado': 'Hemos registrado tu respuesta. Tu citación ha sido declinada. Puedes cerrar esta ventana.',
            'config_gral': ConfiguracionGeneralReclutamiento.get_solo(),
            'es_rechazo': True,
        })

    # Calcular si el candidato ya tiene foto en Reclutamiento o en Dotación
    tiene_foto = bool(candidato.foto_selfie and candidato.foto_selfie.name)
    if not tiene_foto:
        colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
        if colaborador and colaborador.foto and colaborador.foto.name:
            tiene_foto = True

    nueva_foto = None
    if request.method == 'POST':
        # Guardamos la faena/solicitud actual para no perderla
        solicitud_actual = candidato.solicitud_asociada
        
        form = CandidatoConfirmacionCitacionForm(request.POST, instance=candidato)
        # Make rut readonly in validation
        form.fields['rut'].widget.attrs['readonly'] = True
        
        foto_selfie = request.FILES.get('foto_selfie')
        foto_selfie_base64 = request.POST.get('foto_selfie_base64')
        
        if foto_selfie_base64:
            try:
                formato, imgstr = foto_selfie_base64.split(';base64,')
                ext = formato.split('/')[-1]
                nueva_foto = ContentFile(base64.b64decode(imgstr), name=f'selfie_{candidato.rut}.{ext}')
            except Exception as e:
                logger.warning('[reclutamiento] Selfie base64 descartada: %s', e)
                if not tiene_foto:
                    form.add_error(None, 'La fotografía enviada no es válida o ocurrió un error al procesarla. Por favor vuelve a tomarte la foto.')
        elif foto_selfie:
            nueva_foto = foto_selfie

        # Exigir fotografía obligatoria si el candidato no cuenta con una previa
        if not tiene_foto and not nueva_foto:
            form.add_error(None, 'Debes tomarte la fotografía (selfie) en vivo para verificar tu identidad antes de confirmar tu asistencia.')

        if form.is_valid():
            candidato = form.save(commit=False)
            
            # Restaurar la solicitud si el form la vació
            candidato.solicitud_asociada = solicitud_actual
            
            if nueva_foto:
                candidato.foto_selfie = nueva_foto

            # El consentimiento se registra con su fecha y version, igual que
            # en el portal publico: es la prueba de la autorizacion.
            if form.cleaned_data.get('acepta_politica_privacidad'):
                candidato.acepta_politica_privacidad = True
                if not candidato.fecha_consentimiento_privacidad:
                    candidato.fecha_consentimiento_privacidad = timezone.now()
                candidato.version_politica_privacidad = 'v1.0'

            # Siempre confirmar asistencia al enviar
            candidato.confirmo_asistencia = True
            candidato.fue_llamado = True
            candidato.mensaje_recibido = True  # Si completó el formulario, obviamente recibió el mensaje
            candidato.rechaza_fotos = False
            candidato.link_usado = True  # Marcar como usado

            with transaction.atomic():
                candidato.save()

                # Sincronizar datos y fotos con Colaborador si ya existe en Dotación.
                # Colaborador y rut_variantes NO se reimportan aquí: hacerlo los
                # volvía locales de toda la función, y como esta rama solo corre
                # en POST, el GET del formulario reventaba con UnboundLocalError
                # al usarlos más abajo. Vienen del import de módulo.
                from dotacion.services import enriquecer_colaborador_desde_candidato
                colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
                if colaborador:
                    enriquecer_colaborador_desde_candidato(colaborador, guardar=True)

                # Mantener sincronizada la participación en la temporada de la solicitud
                if solicitud_actual and solicitud_actual.temporada:
                    from .servicios import registrar_participacion_temporada
                    registrar_participacion_temporada(
                        candidato=candidato,
                        temporada=solicitud_actual.temporada,
                        solicitud=solicitud_actual,
                        fue_llamado=True,
                        confirmo_asistencia=True,
                    )

                # Si se alcanzó el cupo de confirmados para la solicitud, expirar enlaces restantes
                if solicitud_actual and contar_confirmados(solicitud_actual) >= solicitud_actual.cantidad:
                    expirar_enlaces_por_cupo(solicitud_actual)

                # Charla y silla de inducción, en orden de confirmación del día
                asignacion = asignar_charla_y_silla(candidato, solicitud_actual)

            # El resumen se arma con la configuración de SU solicitud y con
            # las variables ya reemplazadas.
            config = obtener_configuracion(solicitud_actual)
            mensaje_citacion = config.construir_mensaje(candidato, asignacion=asignacion) if config else ''

            # El correo sale fuera de la transacción: un SMTP lento o caído no
            # debe dejar la confirmación a medias.
            if asignacion:
                enviar_correo_citacion(asignacion, config)

            from .models import ConfiguracionGeneralReclutamiento
            return render(request, 'reclutamiento/publico_exito.html', {
                'mensaje_personalizado': '¡Datos actualizados y asistencia confirmada con éxito!',
                'mensaje_citacion': mensaje_citacion,
                'asignacion': asignacion,
                'config': config,
                'config_gral': ConfiguracionGeneralReclutamiento.get_solo(),
                'es_confirmacion_citacion': True,
            })
        else:
            form.fields['rut'].widget.attrs['class'] = f"{form.fields['rut'].widget.attrs.get('class', '')} bg-gray-100 text-gray-500 cursor-not-allowed"

    else:
        form = CandidatoConfirmacionCitacionForm(instance=candidato)
        form.fields['rut'].widget.attrs['readonly'] = True
        form.fields['rut'].widget.attrs['class'] += ' bg-gray-100 text-gray-500 cursor-not-allowed'

    # Calcular campos faltantes
    pendientes = []
    if not candidato.nombres or not candidato.primer_apellido: pendientes.append("Nombre y Apellido Paterno")
    if not candidato.fecha_nacimiento: pendientes.append("Fecha de Nacimiento")
    if not candidato.sexo: pendientes.append("Sexo")
    if not candidato.estado_civil: pendientes.append("Estado Civil")
    if not candidato.nacionalidad: pendientes.append("Nacionalidad")
    if not candidato.escolaridad: pendientes.append("Nivel de Escolaridad")
    if not candidato.telefono: pendientes.append("Teléfono (WhatsApp)")
    if not candidato.email: pendientes.append("Correo Electrónico")
    if not candidato.direccion or not candidato.comuna: pendientes.append("Dirección y Comuna")
    if not candidato.sector: pendientes.append("Sector")
    if not candidato.afp: pendientes.append("AFP")
    if not candidato.prevision_salud: pendientes.append("Previsión de Salud (Fonasa/Isapre)")
    if not candidato.talla_ropa: pendientes.append("Talla de Ropa / EPP")
    if not candidato.numero_calzado: pendientes.append("Número de Calzado / Zapatos")
    if not candidato.segundo_apellido: pendientes.append("Apellido Materno")
    if not candidato.numero: pendientes.append("Número de Dirección")
    if not candidato.contacto_emergencia_nombre or not candidato.contacto_emergencia_parentesco or not candidato.contacto_emergencia_telefono: pendientes.append("Contacto de Emergencia")
    # Servipag es pago presencial: con elegir el banco basta, sin tipo ni número de cuenta
    from dotacion.cuenta_bancaria import BANCOS_SIN_CUENTA
    if not candidato.banco:
        pendientes.append("Datos Bancarios (Banco, Tipo y Número de Cuenta)")
    elif candidato.banco not in BANCOS_SIN_CUENTA and (not candidato.tipo_cuenta or not candidato.numero_cuenta):
        pendientes.append("Datos Bancarios (Banco, Tipo y Número de Cuenta)")
    if not tiene_foto and not nueva_foto: pendientes.append("Fotografía / Selfie")


    from .models import ConfiguracionGeneralReclutamiento, ImagenFondoPortal
    return render(request, 'reclutamiento/subir_postulacion.html', {
        'candidato': candidato,
        'form': form,
        'token': token,
        'tiene_foto': tiene_foto,
        'pendientes': pendientes,
        'config': obtener_configuracion(candidato.solicitud_asociada),
        'config_gral': ConfiguracionGeneralReclutamiento.get_solo(),
        'fondos_portal': ImagenFondoPortal.objects.filter(activo=True).order_by('orden', '-creado_el'),
        'ubicaciones_json': json.dumps(obtener_estructura_ubicaciones()),
    })


# Alias de compatibilidad
subir_fotos_candidato_seguro = subir_postulacion


def asegurar_link_vigente(candidato):
    """
    Deja al candidato con un enlace de postulación utilizable, sin guardar.

    Si su enlace actual sigue vigente se REUTILIZA. Antes cada envío (manual
    o automático) generaba un token nuevo, y eso mataba el enlace que el
    candidato ya tenía en su WhatsApp: bastaba con volver a abrir el envío
    manual con la misma selección, o intentar un envío automático después,
    para que el enlace enviado mostrara "expirado".

    Solo se genera un token nuevo si el enlace ya fue usado o expirado
    (cupo completo, expiración manual): reenviar la citación lo reabre.
    Devuelve True si se generó un token nuevo.
    """
    if candidato.link_token and not candidato.link_usado:
        return False
    candidato.link_token = uuid.uuid4()
    candidato.link_usado = False
    return True


@login_required
@group_required('Reclutamiento')
def api_generar_link_whatsapp(request, pk):
    candidato = get_object_or_404(Candidato, pk=pk)

    # Validar bloqueo universal de antecedentes
    bloqueado, motivo_bloq = revisar_antecedentes(candidato.rut)
    if bloqueado or not candidato.recomendable:
        return JsonResponse({
            'success': False,
            'error': f"Candidato BLOQUEADO / NO RECOMENDABLE ({motivo_bloq or candidato.motivo_bloqueo}). No es posible enviarle citaciones."
        })

    if not candidato.telefono:
        return JsonResponse({'success': False, 'error': 'El candidato no tiene teléfono registrado'})

    telefono_normalizado = normalizar_telefono_chile(candidato.telefono)
    if not telefono_normalizado:
        return JsonResponse({'success': False, 'error': f"Teléfono inválido para WhatsApp: '{candidato.telefono}'. Corrígelo en la ficha del candidato."})

    candidato.telefono = telefono_normalizado
    asegurar_link_vigente(candidato)
    candidato.save(update_fields=['telefono', 'link_token', 'link_usado'])
    
    url_subida = request.build_absolute_uri(str(reverse_lazy('subir_postulacion', kwargs={'token': str(candidato.link_token)})))

    # Cada solicitud tiene su propia citación.
    config = obtener_configuracion(candidato.solicitud_asociada)

    # Este es el envío MANUAL por WhatsApp Web: aquí sí se escribe el
    # mensaje completo, así que el texto base es obligatorio.
    error = configuracion_incompleta(config, exigir_mensaje_base=True)
    if error:
        return JsonResponse({'success': False, 'error': error})

    mensaje = config.construir_mensaje(candidato, url_subida)

    return JsonResponse({
        'success': True,
        'telefono': candidato.telefono,
        'mensaje': mensaje,
        'url_whatsapp': f"https://wa.me/{candidato.telefono}?text={urllib.parse.quote(mensaje)}"
    })


# Códigos de error de Twilio traducidos: son los que aparecen cuando una
# citación no llega y el reclutador necesita entender por qué. Cada texto
# sigue la definición oficial de Twilio (twilio.com/docs/api/errors/<código>):
# una traducción equivocada manda al reclutador a buscar la falla donde no
# está (63024 se mostraba como "parámetros inválidos" cuando en realidad es un
# número sin WhatsApp).
ERRORES_TWILIO_WHATSAPP = {
    # Problemas del destinatario: se resuelven con el candidato, no en el sistema.
    63024: ('El número no tiene una cuenta de WhatsApp activa (o el candidato no aceptó '
            'los términos de WhatsApp o usa una versión antigua de la app). '
            'Confirma el número con el candidato.'),
    63003: 'El destinatario no es un número de WhatsApp válido.',
    63032: 'WhatsApp no permite enviar mensajes a este número por una restricción de Meta.',
    21211: 'El número de destino tiene un formato inválido.',
    21610: 'El destinatario se dio de baja (respondió STOP).',
    # Problemas de la plantilla: afectan a todos los envíos por igual.
    63028: ('La cantidad de variables enviadas no coincide con la plantilla aprobada. '
            'Revisar con: python manage.py inspeccionar_plantilla_twilio'),
    63027: 'La plantilla no existe para el idioma configurado.',
    63030: 'La plantilla recibió un parámetro no soportado por WhatsApp.',
    63021: 'WhatsApp rechazó el contenido del mensaje por parámetros inválidos.',
    63005: 'WhatsApp rechazó el contenido del mensaje.',
    63016: 'Se envió como texto libre fuera de la ventana de 24 h. Debe ir con la plantilla aprobada.',
    63049: 'Meta decidió no entregar el mensaje porque la plantilla está categorizada como MARKETING.',
    # Problemas de la cuenta emisora.
    63007: 'El remitente no está habilitado como número de WhatsApp Business.',
    63018: ('Meta frenó el envío: se alcanzó el límite diario de conversaciones nuevas de la cuenta '
            'de WhatsApp, o se mandaron mensajes muy seguidos al mismo número. Reenvía más tarde. '
            'Diagnóstico: python manage.py diagnosticar_envios_whatsapp'),
    63051: 'La cuenta o el número emisor de WhatsApp está bloqueado por Meta.',
}


# Orden de las variables {{1}}..{{5}} de la plantilla de citación aprobada en
# Twilio. Twilio numera las variables de la plantilla, no las nombra, así que
# este orden TIENE que coincidir con el cuerpo aprobado. Para verificarlo:
#     python manage.py inspeccionar_plantilla_twilio
#
# OJO con `token`: en un botón de tipo URL, WhatsApp NO acepta un enlace
# completo como variable. La plantilla declara la URL base
# (.../reclutamiento/subir-postulacion/) y la variable aporta únicamente el
# SUFIJO que se pega detrás. Si aquí se manda la URL entera, el botón queda
# apuntando a la base concatenada con otra URL y el formulario no abre.
VARIABLES_PLANTILLA_CITACION = ('nombre', 'fecha', 'hora', 'lugar', 'token')


def describir_error_twilio(codigo, mensaje_original=''):
    """
    Texto legible de un error de Twilio: la traducción propia y, si Twilio
    mandó su propio mensaje, también ese. Varios códigos (63018 sobre todo)
    agrupan causas distintas y el texto original ayuda a separarlas.
    """
    try:
        traduccion = ERRORES_TWILIO_WHATSAPP.get(int(codigo)) if codigo else None
    except (TypeError, ValueError):
        traduccion = None
    original = (mensaje_original or '').strip()
    if traduccion and original and original.lower() not in traduccion.lower():
        return f"{traduccion} (Twilio: {original})"
    return traduccion or original or f"error_code={codigo}"


def construir_variables_plantilla(nombre, fecha, hora, lugar, token):
    """
    Arma el dict {'1': ..., '2': ...} que espera `content_variables` de Twilio,
    respetando el orden de VARIABLES_PLANTILLA_CITACION.

    `token` es el sufijo del botón, no una URL. Ver la nota de
    VARIABLES_PLANTILLA_CITACION.
    """
    valores = {'nombre': nombre, 'fecha': fecha, 'hora': hora, 'lugar': lugar, 'token': token}
    return {
        str(i + 1): limpiar_param_plantilla(valores.get(clave, ''))
        for i, clave in enumerate(VARIABLES_PLANTILLA_CITACION)
    }


def construir_sufijo_link(link_token):
    """
    Sufijo que va en el botón de la plantilla: el token y su barra final.

    La barra importa: la ruta de Django es 'subir-postulacion/<token>/'. Sin
    ella el enlace resuelve igual gracias a APPEND_SLASH, pero costando un
    redirect 301 de más en el celular del candidato.
    """
    return f"{link_token}/"


def enviar_plantilla_whatsapp(telefono, content_sid, variables):
    """
    Envía la plantilla de citación por WhatsApp con el cliente oficial de Twilio.
    Retorna (exito, detalle, message_sid, estado).

    WhatsApp es el único canal de envío del módulo, y siempre se despacha como
    PLANTILLA APROBADA. El texto libre (`body`) solo se entrega dentro de la
    ventana de 24 horas desde el último mensaje del destinatario; una citación
    a un candidato que nunca nos escribió cae siempre fuera de esa ventana:
    Twilio acepta la llamada y devuelve `queued`, y recién después marca el
    mensaje como `failed` con el error 63016 ("Failed to send freeform message
    ... use a Message Template"). O sea, la API responde "OK" y el mensaje
    jamás llega. Por eso aquí nunca se manda texto libre.
    """
    import json as _json
    from django.conf import settings

    telefono_limpio = normalizar_telefono_chile(telefono)
    if not telefono_limpio:
        return False, f"Teléfono inválido para WhatsApp: '{telefono}'", None, ''

    if not content_sid:
        return False, ('Falta TWILIO_CONTENT_SID: es el SID (HX...) de la plantilla '
                       'de citación aprobada en Twilio.'), None, ''

    # Una variable vacía hace que WhatsApp rechace la plantilla completa.
    variables = variables or {}
    faltantes = [clave for clave, valor in sorted(variables.items()) if not valor]
    if faltantes:
        return False, (
            f"Faltan datos de la plantilla: variable(s) {faltantes} sin valor. "
            "WhatsApp rechazaría el mensaje completo."
        ), None, ''

    account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')

    if not account_sid or not auth_token:
        print(f"SIMULACIÓN WHATSAPP -> Teléfono: +{telefono_limpio} | Plantilla: {content_sid}")
        return True, "Simulado (credenciales Twilio no configuradas en .env)", None, 'SIMULADO'

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)

        from_number = getattr(settings, 'TWILIO_WHATSAPP_NUMBER', '')
        if from_number and not from_number.startswith('whatsapp:'):
            from_number = f"whatsapp:{from_number}"

        servicio_sid = getattr(settings, 'TWILIO_MESSAGING_SERVICE_SID', '')
        if not from_number and not servicio_sid:
            return False, "Falta configurar TWILIO_WHATSAPP_NUMBER en el .env.", None, ''

        parametros = {
            'to': f"whatsapp:+{telefono_limpio}",
            'content_sid': content_sid,
            'content_variables': _json.dumps(variables, ensure_ascii=False),
        }
        if servicio_sid:
            parametros['messaging_service_sid'] = servicio_sid
        else:
            parametros['from_'] = from_number

        msg = client.messages.create(**parametros)
        estado = (msg.status or '').upper()
        print(f"[TWILIO WHATSAPP] SID={msg.sid} status={msg.status} to=+{telefono_limpio}")

        # Twilio puede rechazar el mensaje de inmediato (número inválido,
        # saldo, plantilla inexistente). Eso no se cuenta como enviado.
        if estado in ('FAILED', 'UNDELIVERED'):
            codigo = getattr(msg, 'error_code', None)
            detalle_error = describir_error_twilio(codigo, getattr(msg, 'error_message', None))
            return False, f"Twilio rechazó el mensaje ({estado}): {detalle_error}", msg.sid, estado

        return True, f"Enviado por WhatsApp ({estado})", msg.sid, estado
    except Exception as e:
        print(f"[TWILIO ERROR] {e}")
        return False, f"Error Twilio: {str(e)}", None, ''


def consultar_estado_twilio(message_sid):
    """
    Consulta en Twilio el estado real de un mensaje ya enviado.
    Retorna {'status': 'DELIVERED', 'motivo': '...'} o None si no se pudo.
    """
    from django.conf import settings

    if not message_sid:
        return None

    account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
    if not account_sid or not auth_token:
        return None

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        msg = client.messages(message_sid).fetch()

        codigo = getattr(msg, 'error_code', None)
        motivo = ''
        if codigo:
            motivo = f"[{codigo}] {describir_error_twilio(codigo, getattr(msg, 'error_message', None))}"

        return {'status': (msg.status or '').upper(), 'motivo': motivo}
    except Exception as e:
        print(f"[TWILIO STATUS] Error consultando {message_sid}: {e}")
        return None


@login_required
@group_required('Reclutamiento')
@require_POST
def api_enviar_citacion_whatsapp(request):
    try:
        import json
        data = json.loads(request.body)
        candidatos_ids = data.get('ids', [])
        
        if not candidatos_ids:
            return JsonResponse({'status': 'error', 'message': 'No se enviaron IDs de candidatos'})
            
        import time
        # Deduplicar IDs para garantizar que no haya envíos repetidos hacia el mismo candidato
        candidatos_ids_unicos = list(dict.fromkeys(candidatos_ids))
        candidatos = list(Candidato.objects.filter(id__in=candidatos_ids_unicos))
        logger.info('[ENVIO MASIVO WHATSAPP] IDs recibidos: %s (únicos: %s) -> candidatos encontrados: %s',
                    len(candidatos_ids), len(candidatos_ids_unicos), len(candidatos))

        # Sin la plantilla aprobada el mensaje se encola en Twilio y muere
        # con error 63016 sin avisar. Es preferible frenar aquí y decirlo.
        content_sid = getattr(settings, 'TWILIO_CONTENT_SID', '')
        credenciales_twilio = getattr(settings, 'TWILIO_ACCOUNT_SID', '') and getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        if credenciales_twilio and not content_sid:
            return JsonResponse({
                'status': 'error',
                'message': ('Falta TWILIO_CONTENT_SID en el .env: es el SID (HX...) de la plantilla '
                            'de citación aprobada. Sin ella WhatsApp no entrega el mensaje.')
            })

        # WhatsApp frena (error 63018) los mensajes seguidos al mismo número.
        # Hay candidatos que comparten teléfono (familiares, fichas
        # duplicadas): en un mismo envío masivo solo el primero recibe la
        # citación y al resto se le informa para reenviar después. El
        # navegador manda en `telefonos_excluidos` los números ya contactados
        # en los lotes anteriores del mismo envío.
        telefonos_contactados = {
            normalizar_telefono_chile(t) for t in (data.get('telefonos_excluidos') or [])
        }
        telefonos_contactados.discard('')
        contactado_por = {}

        enviados = 0
        errores = []
        # Además del texto plano (errores), se devuelve cada fallo
        # estructurado para mostrarlo por candidato en pantalla: antes solo
        # quedaba en la consola del navegador y el reclutador no se enteraba.
        fallidos = []

        def registrar_fallo(cand, motivo):
            nombre = cand.nombre_completo or cand.rut
            errores.append(f"{nombre}: {motivo}")
            fallidos.append({'nombre': nombre, 'telefono': cand.telefono or '', 'motivo': motivo})

        for candidato in candidatos:
            try:
                # 0. Validar antecedentes de bloqueo universal
                bloqueado, motivo_bloq = revisar_antecedentes(candidato.rut)
                if bloqueado or not candidato.recomendable:
                    registrar_fallo(candidato, f"Bloqueado / No recomendable ({motivo_bloq or candidato.motivo_bloqueo})")
                    continue

                if not candidato.telefono:
                    registrar_fallo(candidato, "Sin teléfono")
                    continue

                # La citación es la de SU solicitud.
                config = obtener_configuracion(candidato.solicitud_asociada)

                error_config = configuracion_incompleta(config)
                if error_config:
                    registrar_fallo(candidato, error_config)
                    continue

                nombre_candidato = obtener_nombre_saludo(candidato)
                if not nombre_candidato:
                    registrar_fallo(candidato, "Sin nombre registrado.")
                    continue

                telefono_destino = normalizar_telefono_chile(candidato.telefono)
                if telefono_destino and telefono_destino in telefonos_contactados:
                    otro = contactado_por.get(telefono_destino)
                    previo = (f"Mismo teléfono que {otro}, que ya recibió la citación en este envío. "
                              if otro else
                              "Este teléfono ya recibió la citación en este envío (lo comparte otro candidato). ")
                    registrar_fallo(candidato, previo + (
                        "WhatsApp bloquea mensajes seguidos al mismo número: "
                        "corrige el teléfono o reenvía más tarde."
                    ))
                    continue

                # Reutiliza el enlace vigente: uno nuevo invalidaría el que el
                # candidato ya recibió por el envío manual o uno anterior.
                asegurar_link_vigente(candidato)

                url_subida = request.build_absolute_uri(str(reverse_lazy('subir_postulacion', kwargs={'token': str(candidato.link_token)})))

                # WhatsApp solo entrega texto libre dentro de la ventana de
                # 24 h; una citación siempre va fuera de ella, así que se
                # despacha con la plantilla aprobada (content_sid). El botón
                # recibe solo el sufijo: la URL base vive en la plantilla.
                variables = construir_variables_plantilla(
                    nombre=nombre_candidato,
                    fecha=config.fecha_citacion,
                    hora=config.hora_citacion,
                    lugar=config.lugar_citacion,
                    token=construir_sufijo_link(candidato.link_token),
                )

                logger.info('[ENVIO MASIVO WHATSAPP] Candidato %s -> tel %s (plantilla %s) enlace %s',
                            candidato.id, candidato.telefono, content_sid, url_subida)

                exito, detalle, message_sid, estado = enviar_plantilla_whatsapp(
                    telefono=candidato.telefono,
                    content_sid=content_sid,
                    variables=variables,
                )

                # Si la petición llegó a Twilio, ese número ya cuenta para el
                # límite por destinatario aunque el resultado haya sido error.
                if telefono_destino and (exito or message_sid):
                    telefonos_contactados.add(telefono_destino)
                    contactado_por[telefono_destino] = candidato.nombre_completo or candidato.rut

                # Throttling controlado: pausa de 350 ms entre mensajes para respetar los límites
                # de tasa de ráfaga (burst rate limit) de la API de WhatsApp de Meta y evitar error 63018
                time.sleep(0.35)

                if exito:
                    candidato.telefono = normalizar_telefono_chile(candidato.telefono) or candidato.telefono
                    candidato.fue_llamado = True
                    candidato.mensaje_recibido = False
                    candidato.twilio_message_sid = message_sid or ''
                    candidato.whatsapp_status = estado
                    candidato.save(update_fields=['telefono', 'link_token', 'link_usado', 'fue_llamado', 'mensaje_recibido', 'twilio_message_sid', 'whatsapp_status'])
                    enviados += 1
                else:
                    registrar_fallo(candidato, detalle)
            except Exception as e:
                logger.exception('[ENVIO MASIVO] Falló el candidato %s: %s', candidato.id, e)
                registrar_fallo(candidato, "Error inesperado, revisa el log.")
                continue

        return JsonResponse({
            'status': 'success',
            'enviados': enviados,
            'total': len(candidatos_ids),
            'errores': errores,
            'fallidos': fallidos,
            'telefonos_contactados': sorted(telefonos_contactados),
        })
    except Exception as e:
        return error_interno('api_enviar_citacion_whatsapp', e)
    finally:
        # Los rechazos por límite llegan después del envío: el próximo aviso
        # previo tiene que consultar Twilio de nuevo y no usar el caché.
        from .limite_whatsapp import olvidar_estado_limite
        olvidar_estado_limite()


@login_required
@group_required('Reclutamiento')
@require_GET
def api_estado_limite_whatsapp(request):
    """
    Aviso previo al envío masivo: indica si la cuenta de WhatsApp agotó su
    límite diario de conversaciones nuevas (rechazos 63018 recientes). No
    bloquea el envío: los postulantes que escribieron a la empresa en las
    últimas 24 h igual reciben la citación.
    """
    from .limite_whatsapp import estado_limite_whatsapp
    return JsonResponse({'status': 'success', **estado_limite_whatsapp()})


@login_required
@group_required('Reclutamiento')
@require_POST
def api_verificar_estado_whatsapp(request):
    """
    Consulta el estado real de entrega de los candidatos indicados y lo
    devuelve para mostrarlo en pantalla. Marca mensaje_recibido=True cuando el
    estado es DELIVERED o READ (confirma que entró al WhatsApp del candidato,
    independiente de si lo abrió o respondió).

    """
    try:
        import json
        data = json.loads(request.body)
        candidatos_ids = data.get('ids', [])
        if not candidatos_ids:
            return JsonResponse({'status': 'error', 'message': 'No se enviaron IDs'})

        # Se traen TODOS los seleccionados: los que no tienen envío registrado
        # también hay que reportarlos, si no el reclutador nunca se entera de
        # que a esa persona no se le mandó nada.
        candidatos = list(Candidato.objects.filter(id__in=candidatos_ids))

        verificados = 0
        actualizados = 0
        sin_uuid = []
        errores = []
        detalle = []

        for candidato in candidatos:
            nombre = candidato.nombre_completo or candidato.rut

            if not candidato.twilio_message_sid:
                sin_uuid.append(nombre)
                continue

            try:
                info = consultar_estado_twilio(candidato.twilio_message_sid)
                if not info:
                    errores.append(f"{nombre}: No se pudo consultar el estado en Twilio")
                    continue

                verificados += 1
                estado = (info.get('status') or '').upper()
                motivo = info.get('motivo') or ''
                recibido = estado in ('DELIVERED', 'READ', 'ENTREGADO', 'LEÍDO', 'LEIDO')

                detalle.append({'nombre': nombre, 'telefono': candidato.telefono or '', 'estado': estado, 'motivo': motivo})

                if estado != candidato.whatsapp_status or recibido != candidato.mensaje_recibido:
                    candidato.whatsapp_status = estado
                    candidato.mensaje_recibido = recibido
                    candidato.save(update_fields=['whatsapp_status', 'mensaje_recibido'])
                    actualizados += 1
            except Exception as e:
                errores.append(f"{nombre}: Error inesperado - {str(e)}")
                continue

        return JsonResponse({
            'status': 'success',
            'verificados': verificados,
            'actualizados': actualizados,
            'sin_uuid': sin_uuid,
            'errores': errores,
            'detalle': detalle,
        })
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})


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


def descargar_foto_candidato(request, pk, tipo):
    candidato = get_object_or_404(Candidato, pk=pk)

    campo_foto = None
    if tipo == 'frente':
        campo_foto = candidato.foto_cedula_frente
    elif tipo == 'dorso':
        campo_foto = candidato.foto_cedula_dorso
    elif tipo == 'selfie':
        campo_foto = candidato.foto_selfie
        if not campo_foto or not campo_foto.name:
            colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
            if colaborador and colaborador.foto and colaborador.foto.name:
                campo_foto = colaborador.foto

    if not campo_foto or not campo_foto.name:
        raise Http404("La foto no existe")
        
    try:
        rut_formateado = formatear_rut(candidato.rut) or candidato.rut
        extension = os.path.splitext(campo_foto.name)[1]
        nombre_descarga = f"{rut_formateado}{extension}"
        
        return FileResponse(campo_foto.open('rb'), as_attachment=False, filename=nombre_descarga)
    except Exception:
        raise Http404("Error al leer el archivo")

@login_required
@group_required('Reclutamiento')
@require_POST
def descargar_fotos_masivo(request):
    """
    Descarga en ZIP las fotografías de los candidatos indicados.

    Exige un ámbito explícito (selección, solicitud o Base General). Antes
    partía de "todos los candidatos" y solo filtraba si llegaban
    parámetros, así que un GET sin argumentos devolvía las cédulas y
    selfies de la base completa.
    """
    try:
        qs = filtrar_candidatos(request.POST, request.user, exigir_ambito=True)
    except AmbitoNoEspecificado as e:
        return HttpResponse(str(e), status=400)

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        sin_foto = []
        for candidato in qs:
            rut_formateado = formatear_rut(candidato.rut) or candidato.rut

            def agregar(campo_foto):
                if not (campo_foto and getattr(campo_foto, 'name', '')):
                    return False
                try:
                    extension = os.path.splitext(campo_foto.name)[1]
                    zip_file.writestr(f"{rut_formateado}{extension}", campo_foto.read())
                    return True
                except Exception as e:
                    logger.warning('[reclutamiento] No se pudo leer la foto de %s: %s', rut_formateado, e)
                    return False

            foto_agregada = agregar(candidato.foto_selfie)

            # Si no hay selfie en Reclutamiento, se busca en Dotación.
            if not foto_agregada:
                colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
                if colaborador and colaborador.foto:
                    foto_agregada = agregar(colaborador.foto)

            if not foto_agregada:
                sin_foto.append(f"{candidato.nombre_completo} ({rut_formateado})")

        # Generar reporte si faltan fotos
        if sin_foto:
            reporte = "REPORTE DE DESCARGA - FOTOS FALTANTES\n"
            reporte += "========================================\n"
            reporte += "Los siguientes candidatos seleccionados NO tienen fotografía en el sistema:\n\n"
            for linea in sin_foto:
                reporte += f"- {linea}\n"
            zip_file.writestr("00_REPORTE_FALTANTES.txt", reporte)

    zip_buffer.seek(0)
    response = HttpResponse(zip_buffer, content_type='application/zip')
    response['Content-Disposition'] = 'attachment; filename="fotos_candidatos_masivo.zip"'
    return response

# ==========================================
# 8. MANTENEDOR DE CONFIGURACIÓN
# ==========================================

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
        from .models import FotoSolicitud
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
                from dotacion.models import Colaborador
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
    from .models import FotoSolicitud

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
    from .models import AsignacionCharla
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
    from .export_grex import agregar_hoja_carga_masiva_grex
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



@login_required
@group_required('Reclutamiento')
@require_POST
def eliminar_fotos_candidatos_api(request, pk=None):
    """
    Elimina las fotografías de los candidatos especificados (individual o masivo),
    reseteando su enlace de postulación/citación (link_usado=False) y limpiando
    también la fotografía sincronizada en Dotación (Colaborador) si existe, para que
    el sistema vuelva a exigir obligatoriamente una nueva fotografía selfie en su
    proceso de postulación o citación.
    """
    candidatos_ids = []
    if pk:
        candidatos_ids = [pk]
    else:
        try:
            if request.content_type == 'application/json':
                data = json.loads(request.body)
            else:
                data = request.POST
            candidatos_ids = data.get('candidatos_ids') or data.get('ids') or []
            if isinstance(candidatos_ids, str):
                candidatos_ids = [int(i.strip()) for i in candidatos_ids.split(',') if i.strip().isdigit()]
            elif isinstance(candidatos_ids, list):
                candidatos_ids = [int(i) for i in candidatos_ids if str(i).isdigit()]
        except Exception:
            candidatos_ids = []

        if not candidatos_ids:
            cid = request.POST.get('candidato_id') or (json.loads(request.body).get('candidato_id') if request.content_type == 'application/json' else None)
            if cid and str(cid).isdigit():
                candidatos_ids = [int(cid)]

    if not candidatos_ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron candidatos válidos.'}, status=400)

    from dotacion.models import Colaborador
    from dotacion.rut import rut_variantes

    candidatos = list(Candidato.objects.filter(id__in=candidatos_ids))
    if not candidatos:
        return JsonResponse({'status': 'error', 'message': 'No se encontraron los candidatos solicitados.'}, status=404)

    eliminados = 0
    with transaction.atomic():
        for c in candidatos:
            # 1. Borrar archivos de foto de Candidato
            for campo in ['foto_selfie', 'foto_reconocimiento_facial', 'foto_cedula_frente', 'foto_cedula_dorso']:
                archivo = getattr(c, campo, None)
                if archivo and getattr(archivo, 'name', None):
                    try:
                        archivo.delete(save=False)
                    except Exception as e:
                        logger.warning('[reclutamiento] Error eliminando archivo %s de candidato %s: %s', campo, c.rut, e)
                setattr(c, campo, None)

            # 2. Resetear link_usado para permitir que use el enlace y vuelva a solicitar foto
            c.link_usado = False
            c.rechaza_fotos = False
            if not c.link_token:
                c.link_token = uuid.uuid4()

            c.save(update_fields=[
                'foto_selfie',
                'foto_reconocimiento_facial',
                'foto_cedula_frente',
                'foto_cedula_dorso',
                'link_usado',
                'rechaza_fotos',
                'link_token',
            ])

            # 3. Limpiar foto en Colaborador si ya existía para ese RUT
            colabs = Colaborador.objects.filter(rut__in=rut_variantes(c.rut))
            for colab in colabs:
                if colab.foto and colab.foto.name:
                    try:
                        colab.foto.delete(save=False)
                    except Exception as e:
                        logger.warning('[reclutamiento] Error eliminando foto de colaborador %s: %s', colab.rut, e)
                    colab.foto = None
                    colab.save(update_fields=['foto'])

            eliminados += 1

    msg = (f"Se eliminó la fotografía de {eliminados} candidato(s). "
           f"El sistema volverá a solicitarla obligatoriamente al acceder a su enlace.")
    return JsonResponse({
        'status': 'success',
        'eliminados': eliminados,
        'message': msg
    })


# --- Conflictos al asignar postulantes a una solicitud ---
# Al asignar personas a una solicitud hay dos casos que no se resuelven solos:
#   * la persona ya participa en OTRA solicitud activa (ABIERTA o PENDIENTE);
#   * la persona fue DESCARTADA.
# Si aparecen, la operacion no se aplica y se devuelve una vista previa para
# que el usuario decida:
#   - Cancelar: no se aplica nada;
#   - Forzar ('forzar'): se traspasa a los de otra solicitud y se reincorpora
#     a los descartados (esto ultimo exige un motivo, que queda en la bitacora);
#   - Entendido ('omitir'): se agregan solo los que no tienen conflicto.
RESOLUCIONES_CONFLICTO = ('forzar', 'omitir')
LARGO_MINIMO_MOTIVO_REINCORPORACION = 10
ESTADOS_SOLICITUD_ACTIVA = ('ABIERTA', 'PENDIENTE')


def leer_resolucion_conflictos(data):
    """Devuelve 'forzar', 'omitir' o None (aun no se decide)."""
    resolucion = str(data.get('resolucion') or '').strip().lower()
    if resolucion in RESOLUCIONES_CONFLICTO:
        return resolucion
    return None


def motivo_reincorporacion_valido(motivo):
    return len((motivo or '').strip()) >= LARGO_MINIMO_MOTIVO_REINCORPORACION


def es_ficha_descartada(candidato):
    return candidato.estado == 'DESCARTADO' or candidato.estado_ficha == 'DESCARTADO'


def solicitud_activa_en_conflicto(candidato, solicitud_destino):
    """La otra solicitud activa en la que ya participa el candidato, o None."""
    otra = candidato.solicitud_asociada
    if otra and otra.id != solicitud_destino.id and otra.estado in ESTADOS_SOLICITUD_ACTIVA:
        return otra
    return None


def registrar_reincorporacion_descartado(candidato, solicitud, motivo, usuario):
    """Deja en la bitacora quien reincorporo al descartado, a donde y por que."""
    from .models import EventoCandidato
    EventoCandidato.objects.create(
        candidato=candidato,
        tipo_evento='REINCORPORACION',
        descripcion=(
            f'Reincorporado desde Descartados a la solicitud #{solicitud.id} ({solicitud.cargo}). '
            f'Motivo: {motivo.strip()}'
        ),
        creado_por=usuario,
    )


def respuesta_motivo_reincorporacion_faltante():
    return JsonResponse({
        'status': 'error',
        'message': (
            'Para reincorporar postulantes descartados debes indicar el motivo '
            f'(mínimo {LARGO_MINIMO_MOTIVO_REINCORPORACION} caracteres).'
        ),
    }, status=400)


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
                from .servicios import sincronizar_datos_colaborador_en_candidato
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


@login_required
@group_required('Reclutamiento')
@require_POST
def eliminar_candidatos_masivo(request):
    """
    Elimina definitivamente las fichas de los candidatos seleccionados.

    Se diferencia de `rechazar_candidato`: ese endpoint solo devuelve a la Base
    General a quien esta asociado a una solicitud, por lo que no sirve para el
    boton "Eliminar" del mantenedor, que si debe borrar la ficha.
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Petición mal formada.'}, status=400)

    ids = [int(x) for x in data.get('ids', []) if str(x).strip().isdigit()]
    if not ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron candidatos.'}, status=400)

    eliminados = 0
    bloqueados = 0
    for candidato in Candidato.objects.filter(id__in=ids):
        try:
            # Cada borrado en su propia transaccion: una ficha referenciada no
            # debe impedir que se eliminen las demas de la seleccion.
            with transaction.atomic():
                candidato.delete()
            eliminados += 1
        except Exception:
            bloqueados += 1

    mensaje = f'Se eliminaron {eliminados} candidato(s) definitivamente.'
    if bloqueados:
        mensaje += f' {bloqueados} no se pudieron eliminar por tener registros dependientes.'

    if eliminados == 0:
        return JsonResponse({'status': 'error', 'message': mensaje}, status=400)

    return JsonResponse({
        'status': 'success',
        'eliminados': eliminados,
        'bloqueados': bloqueados,
        'message': mensaje,
    })


@login_required
@group_required('Reclutamiento')
@require_POST
def mover_candidatos_masivo(request):
    """
    Permite mover/asignar uno o varios candidatos desde la Base General o desde
    otra solicitud hacia una solicitud de destino, o desasociarlos hacia la Base General.

    Al asignar, los que estan en otra solicitud activa o fueron descartados son
    conflictos: sin `resolucion` no se mueve a nadie y se responde
    `status='conflicto'` (ver RESOLUCIONES_CONFLICTO).
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Petición mal formada.'}, status=400)

    ids = data.get('ids', [])
    solicitud_id = data.get('solicitud_id')
    resolucion = leer_resolucion_conflictos(data)
    motivo_reincorporacion = (data.get('motivo_reincorporacion') or '').strip()

    if not ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron candidatos.'}, status=400)

    candidatos = Candidato.objects.filter(id__in=ids)
    if not candidatos.exists():
        return JsonResponse({'status': 'error', 'message': 'Candidatos no encontrados.'}, status=404)

    import uuid
    if solicitud_id:
        solicitud = get_object_or_404(SolicitudDotacion, pk=solicitud_id)
        if solicitud.estado == 'CERRADA':
            return JsonResponse({
                'status': 'error',
                'message': f'La solicitud #{solicitud.id} ({solicitud.cargo}) se encuentra CERRADA y no admite nuevos postulantes.'
            }, status=400)

        candidatos = list(candidatos.select_related('solicitud_asociada'))

        # Conflictos: se detectan antes de mover a nadie.
        en_otra_solicitud = []
        descartados = []
        ids_en_conflicto = set()
        for c in candidatos:
            if c.solicitud_asociada_id == solicitud.id:
                continue
            item = {'id': c.id, 'rut': c.rut, 'nombre': c.nombre_completo or c.rut}
            otra = solicitud_activa_en_conflicto(c, solicitud)
            if es_ficha_descartada(c):
                descartados.append(item)
                ids_en_conflicto.add(c.id)
            elif otra:
                item.update({'solicitud_id': otra.id, 'cargo': otra.cargo})
                en_otra_solicitud.append(item)
                ids_en_conflicto.add(c.id)

        conflictos = {'en_otra_solicitud': en_otra_solicitud, 'descartados': descartados}
        if ids_en_conflicto and resolucion is None:
            sin_conflicto = sum(
                1 for c in candidatos
                if c.id not in ids_en_conflicto and c.solicitud_asociada_id != solicitud.id
            )
            return JsonResponse({
                'status': 'conflicto',
                'sin_conflicto': sin_conflicto,
                'detalle': conflictos,
                'message': 'Hay postulantes en conflicto: decide si forzar, omitirlos o cancelar.',
            })
        if descartados and resolucion == 'forzar' and not motivo_reincorporacion_valido(motivo_reincorporacion):
            return respuesta_motivo_reincorporacion_faltante()

        actualizados = 0
        omitidos = []
        omitidos_conflicto = 0
        with transaction.atomic():
            for c in candidatos:
                # Si ya está en la solicitud de destino, omitir
                if c.solicitud_asociada_id == solicitud.id:
                    continue

                if c.id in ids_en_conflicto and resolucion == 'omitir':
                    omitidos_conflicto += 1
                    continue

                # Una persona no puede estar dos veces en la misma solicitud.
                ya_esta = Candidato.objects.filter(
                    rut=c.rut, solicitud_asociada=solicitud
                ).exclude(pk=c.pk).exists()
                if ya_esta:
                    omitidos.append(c.nombre_completo or c.rut)
                    continue

                if es_ficha_descartada(c):
                    registrar_reincorporacion_descartado(c, solicitud, motivo_reincorporacion, request.user)

                # De dónde viene, para que la columna Origen lo diga.
                c.solicitud_origen = c.solicitud_asociada
                c.solicitud_asociada = solicitud
                if c.estado == 'DESCARTADO':
                    c.estado = 'NUEVO'
                if c.estado_ficha == 'DESCARTADO':
                    # Vuelve a su clasificación real. Antes quedaba 'CANDIDATO'
                    # y, al cerrarse la solicitud, regresaba a la Base General
                    # fuera de las pestañas Postulantes y Ex Colaboradores.
                    c.estado_ficha = c.clasificacion_base
                # Se reinician flags de seguimiento para iniciar un ciclo limpio en la nueva solicitud
                c.fue_llamado = False
                c.confirmo_asistencia = False
                c.se_presento = False
                c.link_usado = False
                c.mensaje_recibido = False
                c.whatsapp_status = ''
                c.twilio_message_sid = ''
                c.link_token = uuid.uuid4()
                c.save()

                if solicitud.temporada:
                    from .servicios import registrar_participacion_temporada
                    registrar_participacion_temporada(
                        candidato=c,
                        temporada=solicitud.temporada,
                        solicitud=solicitud,
                        origen='RECONVOCATORIA_INTERNA',
                        estado_proceso='POSTULANTE',
                    )

                actualizados += 1

        mensaje = f'Se asignaron exitosamente {actualizados} candidato(s) a la Solicitud #{solicitud.id} - {solicitud.cargo}.'
        if omitidos:
            mensaje += (f' {len(omitidos)} ya estaba(n) en esa solicitud y se omitieron: '
                        f'{", ".join(omitidos[:5])}.')
        if omitidos_conflicto:
            mensaje += f' {omitidos_conflicto} en conflicto se omitieron.'

        return JsonResponse({
            'status': 'success',
            'moved': actualizados,
            'omitidos': omitidos,
            'omitidos_conflicto': omitidos_conflicto,
            'message': mensaje,
        })
    else:
        # Desasociar a Base General
        actualizados = 0
        temporada_activa = obtener_temporada_activa(request)
        for c in candidatos:
            # Volver a la Base General cierra el recorrido: no queda
            # procedencia que mostrar.
            c.solicitud_origen = None
            c.solicitud_asociada = None
            if c.estado != 'CONTRATADO':
                # Un ex colaborador sigue siéndolo al volver: antes quedaba
                # como "Postulante Nuevo" y salía de la pestaña Ex Colaboradores.
                c.estado_ficha = 'FINIQUITADO' if c.es_ex_colaborador else 'POSTULANTE'
                c.estado = 'NUEVO'
            c.fue_llamado = False
            c.confirmo_asistencia = False
            c.se_presento = False
            c.link_usado = False
            c.mensaje_recibido = False
            c.whatsapp_status = ''
            c.twilio_message_sid = ''
            c.link_token = uuid.uuid4()
            c.save()
            # La Base General se lista por temporada: sin participación en
            # la vigente, la persona quedaba fuera del listado y "se perdía".
            if temporada_activa:
                registrar_participacion_temporada(
                    candidato=c,
                    temporada=temporada_activa,
                    origen=c.origen_postulacion or 'MANUAL',
                    estado_proceso='POSTULANTE',
                )
            actualizados += 1

        return JsonResponse({
            'status': 'success',
            'moved': actualizados,
            'message': f'Se movieron {actualizados} postulante(s) a la Base General.'
        })


@login_required
@group_required('Reclutamiento')
@require_POST
def reactivar_postulantes_masivo(request):
    """
    Reabre o reactiva fichas en estado FINIQUITADO o DESCARTADO para que pasen
    a ser POSTULANTES activos disponibles en la Base General.

    Reactivar a un descartado exige motivo, igual que reincorporarlo a una
    solicitud: si no, este boton seria un atajo para saltarse esa restriccion.
    """
    motivo_reincorporacion = ''
    try:
        data = json.loads(request.body)
        candidato_ids = data.get('candidato_ids', [])
        motivo_reincorporacion = (data.get('motivo_reincorporacion') or '').strip()
    except (json.JSONDecodeError, TypeError):
        candidato_ids = request.POST.getlist('candidato_ids')

    if not candidato_ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron fichas para reactivar.'}, status=400)

    fichas = list(Candidato.objects.filter(
        id__in=candidato_ids,
        solicitud_asociada__isnull=True,
    ).exclude(estado='CONTRATADO'))

    if any(es_ficha_descartada(f) for f in fichas) and not motivo_reincorporacion_valido(motivo_reincorporacion):
        return respuesta_motivo_reincorporacion_faltante()

    from .models import EventoCandidato
    reactivados = 0
    with transaction.atomic():
        for ficha in fichas:
            if es_ficha_descartada(ficha):
                EventoCandidato.objects.create(
                    candidato=ficha,
                    tipo_evento='REINCORPORACION',
                    descripcion=f'Reactivado desde Descartados como Postulante en Base General. Motivo: {motivo_reincorporacion}',
                    creado_por=request.user,
                )
            ficha.reactivar_como_postulante(usuario=request.user)
            reactivados += 1

    return JsonResponse({
        'status': 'success',
        'message': f'Se abrieron {reactivados} ficha(s) como Postulante activo en Base General.',
        'reactivados': reactivados,
    })


@login_required
@group_required('Reclutamiento')
def kpis_captura_view(request):
    """
    Panel analítico de Captura de Postulantes:
    Visualización interactiva de puntos de captación, orígenes, evolución temporal,
    oficios más demandados, distribución geográfica y demografía.
    """
    from .models import OrigenInscripcionCatalogo, ExperienciaLaboralCatalogo
    from .servicios import obtener_kpis_captura, obtener_temporada_activa

    fecha_desde = request.GET.get('fecha_desde', '')
    fecha_hasta = request.GET.get('fecha_hasta', '')
    canal_id = request.GET.get('canal', '')
    experiencia_id = request.GET.get('experiencia', '')
    temporada_id = request.GET.get('temporada', '').strip()
    if not temporada_id:
        temp_activa = obtener_temporada_activa(request)
        if temp_activa:
            temporada_id = str(temp_activa.id)

    datos_kpi = obtener_kpis_captura(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        canal_id=canal_id,
        experiencia_id=experiencia_id,
        temporada_id=int(temporada_id) if temporada_id and str(temporada_id).isdigit() else None,
    )

    canal_catalogo_id = None
    if canal_id.startswith('CANAL_') and canal_id[6:].isdigit():
        canal_catalogo_id = int(canal_id[6:])
    elif canal_id.isdigit():
        canal_catalogo_id = int(canal_id)
    elif canal_id:
        catalogo_match = OrigenInscripcionCatalogo.objects.filter(activo=True, nombre__iexact=canal_id).first()
        if catalogo_match:
            canal_catalogo_id = catalogo_match.id

    context = {
        'kpis': datos_kpi,
        'kpis_json': json.dumps(datos_kpi),
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
        'canal_id': canal_id,
        'canal_catalogo_id': canal_catalogo_id,
        'experiencia_id': experiencia_id,
        'temporada_id': temporada_id,
        'origenes_catalogo': OrigenInscripcionCatalogo.objects.filter(activo=True).order_by('orden', 'nombre'),
        'origenes_vias': [
            ('WEB', 'PORTAL WEB'),
            ('FINIQUITADO', 'EX COLABORADOR (DOTACIÓN)'),
        ],
        'experiencias_catalogo': ExperienciaLaboralCatalogo.objects.filter(activo=True).order_by('orden', 'nombre'),
    }
    return render(request, 'reclutamiento/kpis_captura.html', context)


@login_required
@group_required('Reclutamiento')
def api_datos_kpis_captura(request):
    """
    Endpoint JSON para refrescar dinámicamente los gráficos del dashboard de captura
    al cambiar fechas o filtros sin recargar toda la página.
    """
    from .servicios import obtener_kpis_captura, obtener_temporada_activa

    fecha_desde = request.GET.get('fecha_desde', '')
    fecha_hasta = request.GET.get('fecha_hasta', '')
    canal_id = request.GET.get('canal', '')
    experiencia_id = request.GET.get('experiencia', '')
    temporada_id = request.GET.get('temporada', '').strip()
    if not temporada_id:
        temp_activa = obtener_temporada_activa(request)
        if temp_activa:
            temporada_id = str(temp_activa.id)

    datos = obtener_kpis_captura(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        canal_id=canal_id,
        experiencia_id=experiencia_id,
        temporada_id=int(temporada_id) if temporada_id and str(temporada_id).isdigit() else None,
    )
    return JsonResponse({'status': 'success', 'data': datos})


# ==========================================
# 8. ANALÍTICA Y GESTIÓN DE TEMPORADAS (FRUTA / PERÍODOS)
# ==========================================

@login_required
def kpis_temporadas_view(request):
    """
    Redirige a la ubicación global unificada de Temporadas & Métricas en Configuración.
    """
    qs = request.META.get('QUERY_STRING', '')
    url = redirect('configuracion_temporadas').url
    destino = f"{url}?tab=kpis"
    if qs:
        destino = f"{destino}&{qs}"
    return redirect(destino)


@login_required
@group_required('Reclutamiento')
def api_datos_kpis_temporada(request):
    """
    Endpoint JSON para refrescar dinámicamente el dashboard ejecutivo de temporadas
    o realizar comparativas sin recargar la página completa.
    """
    from .servicios import obtener_kpis_temporada
    temporada_id = request.GET.get('temporada_id')
    comparar_id = request.GET.get('comparar_id')

    if not temporada_id or not str(temporada_id).isdigit():
        return JsonResponse({'status': 'error', 'message': 'ID de temporada no válido.'}, status=400)

    datos = obtener_kpis_temporada(int(temporada_id))
    datos_comp = None
    if comparar_id and str(comparar_id).isdigit():
        datos_comp = obtener_kpis_temporada(int(comparar_id))

    return JsonResponse({
        'status': 'success',
        'data': datos,
        'comparativa': datos_comp,
    })


@login_required
def administracion_temporadas_view(request):
    """
    Redirige a la ubicación global unificada del mantenedor de Temporadas en Configuración.
    """
    qs = request.META.get('QUERY_STRING', '')
    url = redirect('configuracion_temporadas').url
    destino = f"{url}?tab=gestion"
    if qs:
        destino = f"{destino}&{qs}"
    return redirect(destino)


@login_required
@group_required('Reclutamiento')
def api_anonimizar_postulantes_legal(request):
    """
    Endpoint JSON para consultar o ejecutar la purga y anonimización de postulantes
    no contratados conforme a la Ley N° 21.719.
    """
    from .models import Temporada
    from .servicios import anonimizar_postulantes_no_contratados
    if request.method == 'POST':
        try:
            body = json.loads(request.body)
        except Exception:
            body = {}
        dry_run = body.get('dry_run', True)
        dias = body.get('dias')
        temp_id = body.get('temporada_id')
        temp = Temporada.objects.filter(id=temp_id).first() if temp_id else None

        res = anonimizar_postulantes_no_contratados(dias_antiguedad=dias, temporada=temp, dry_run=dry_run)
        return JsonResponse({'status': 'success', 'data': res})

    return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)






@login_required
def descargar_imagen_evento_candidato(request, pk):
    """
    Sirve de forma segura y autenticada la imagen principal o adjunta a un EventoCandidato.
    """
    from .models import EventoCandidato
    evento = get_object_or_404(EventoCandidato, pk=pk)
    campo_archivo = None
    if evento.imagen and hasattr(evento.imagen, 'name') and evento.imagen.name:
        campo_archivo = evento.imagen
    else:
        primero = evento.adjuntos.first()
        if primero and primero.imagen and primero.imagen.name:
            campo_archivo = primero.imagen

    if not campo_archivo:
        raise Http404("El evento no contiene imagen adjunta.")

    try:
        import mimetypes
        content_type, _ = mimetypes.guess_type(campo_archivo.name)
        return FileResponse(campo_archivo.open('rb'), as_attachment=False, content_type=content_type or 'image/jpeg')
    except Exception as e:
        logger.error(f"[reclutamiento] Error al abrir imagen de EventoCandidato {pk}: {e}")
        raise Http404("No se pudo cargar el archivo de imagen.")


@login_required
def descargar_adjunto_evento_candidato(request, pk):
    """
    Sirve de forma segura y autenticada un archivo de evidencia AdjuntoEventoCandidato.
    """
    from .models import AdjuntoEventoCandidato
    adjunto = get_object_or_404(AdjuntoEventoCandidato, pk=pk)
    if not adjunto.imagen or not adjunto.imagen.name:
        raise Http404("La evidencia no contiene archivo.")

    try:
        import mimetypes
        content_type, _ = mimetypes.guess_type(adjunto.imagen.name)
        return FileResponse(adjunto.imagen.open('rb'), as_attachment=False, content_type=content_type or 'image/jpeg')
    except Exception as e:
        logger.error(f"[reclutamiento] Error al abrir AdjuntoEventoCandidato {pk}: {e}")
        raise Http404("No se pudo cargar el archivo de evidencia.")


@login_required
@group_required('Reclutamiento')
def api_desbloquear_candidato(request):
    """
    Desbloquea uno o varios candidatos, rehabilitándolos en el sistema y
    registrando obligatoriamente el motivo y evento en el historial de la ficha.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)

    try:
        data = json.loads(request.body)
        candidato_ids = data.get('candidato_ids', [])
        motivo = (data.get('motivo') or '').strip()
    except (json.JSONDecodeError, TypeError):
        candidato_ids = request.POST.getlist('candidato_ids')
        if not candidato_ids and request.POST.get('candidato_id'):
            candidato_ids = [request.POST.get('candidato_id')]
        motivo = (request.POST.get('motivo') or '').strip()

    if not candidato_ids:
        return JsonResponse({'status': 'error', 'message': 'No se seleccionaron candidatos para desbloquear.'}, status=400)

    if not motivo:
        return JsonResponse({'status': 'error', 'message': 'El motivo del desbloqueo es estrictamente obligatorio.'}, status=400)

    from dotacion.views import _desactivar_persona_bloqueada
    candidatos = Candidato.objects.filter(id__in=candidato_ids)
    desbloqueados = 0
    for cand in candidatos:
        _desactivar_persona_bloqueada(cand.rut, request.user, motivo=motivo)
        desbloqueados += 1

    return JsonResponse({
        'status': 'success',
        'message': f'Se ha desbloqueado a {desbloqueados} candidato(s) con éxito.',
        'desbloqueados': desbloqueados,
    })


@login_required
@group_required('Reclutamiento')
def api_bloquear_candidato(request):
    """
    Bloquea un candidato con rigor: requiriendo responsable de la solicitud,
    motivo y permitiendo adjuntar imágenes de respaldo como evidencia.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)

    candidato_id = request.POST.get('candidato_id')
    responsable_solicitud = (request.POST.get('responsable_solicitud') or '').strip().upper()
    motivo = (request.POST.get('motivo') or '').strip().upper()
    imagenes_respaldo = request.FILES.getlist('imagenes_respaldo')

    if not candidato_id:
        return JsonResponse({'status': 'error', 'message': 'ID de candidato no especificado.'}, status=400)

    if not responsable_solicitud:
        return JsonResponse({'status': 'error', 'message': 'El responsable de la solicitud es estrictamente obligatorio.'}, status=400)

    if not motivo:
        return JsonResponse({'status': 'error', 'message': 'El motivo del bloqueo es estrictamente obligatorio.'}, status=400)

    candidato = get_object_or_404(Candidato, id=candidato_id)
    from dotacion.views import _activar_persona_bloqueada

    _activar_persona_bloqueada(
        rut=candidato.rut,
        nombre=candidato.nombre_completo or f"{candidato.nombres} {candidato.primer_apellido}".strip(),
        motivo=motivo,
        usuario=request.user,
        responsable_solicitud=responsable_solicitud,
        imagenes_respaldo=imagenes_respaldo
    )

    cant_imgs = len(imagenes_respaldo) if imagenes_respaldo else 0
    img_str = f" con {cant_imgs} imagen(es) de respaldo" if cant_imgs > 0 else ""
    return JsonResponse({
        'status': 'success',
        'message': f'{candidato.nombre_completo} ha sido bloqueado exitosamente (Solicitado por: {responsable_solicitud}){img_str}.',
    })
