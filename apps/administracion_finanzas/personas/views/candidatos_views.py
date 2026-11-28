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

from .common import error_interno, obtener_estructura_ubicaciones, ContextoUbicacionesMixin, _url_retorno_segura

def asignar_avatares(candidatos):
    """
    Deja en cada candidato `foto_avatar_url`: su selfie o, si no tiene, la
    fotografía de su ficha en Dotación (mismo criterio que
    `Candidato.foto_efectiva_url`), resuelta en una sola consulta para no
    preguntar a Dotación una vez por postulante.
    """
    from apps.administracion_finanzas.rrhh.models import Colaborador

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
    es_ex_colab = request.GET.get('es_ex_colaborador', '').strip().upper()
    if es_ex_colab in ('SI', 'NO'):
        cond_ex = Q(estado_ficha__iexact='FINIQUITADO') | Q(origen_postulacion='FINIQUITADO') | Q(cantidad_temporadas__gt=0)
        base = base.filter(cond_ex) if es_ex_colab == 'SI' else base.exclude(cond_ex)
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
        from ..models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, OrigenInscripcionCatalogo, Temporada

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
        context['es_ex_colaborador_filtro'] = self.request.GET.get('es_ex_colaborador', '').strip().upper()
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

        from ..servicios import obtener_metricas_base_general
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
            from ..models import AsignacionCharla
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
            from ..servicios import sincronizar_datos_colaborador_en_candidato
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
            from apps.administracion_finanzas.rrhh.models import Colaborador
            from apps.administracion_finanzas.rrhh.rut import rut_variantes
            colaborador = Colaborador.objects.filter(rut__in=rut_variantes(self.object.rut)).first()
            if colaborador and colaborador.foto and colaborador.foto.name:
                tiene_foto = True
        context['tiene_foto_selfie'] = tiene_foto
        context['historial_laboral'] = obtener_historial_laboral_completo(self.object.rut, self.object)
        from apps.administracion_finanzas.rrhh.models import PersonaBloqueada
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
        context['persona_bloqueada'] = PersonaBloqueada.objects.filter(
            rut__in=rut_variantes(self.object.rut),
            activo=True
        ).prefetch_related('adjuntos').first()
        from ..forms import EventoCandidatoForm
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
            from apps.administracion_finanzas.rrhh.models import Colaborador
            from apps.administracion_finanzas.rrhh.rut import rut_variantes
            from apps.administracion_finanzas.rrhh.services import enriquecer_colaborador_desde_candidato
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
                from ..servicios import registrar_participacion_temporada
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
            from ..servicios import obtener_configuracion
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
    from ..forms import EventoCandidatoForm
    from ..models import EventoCandidato, AdjuntoEventoCandidato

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
            from ..models import EventoCandidato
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
        from ..servicios import normalizar_datos_colaborador_dict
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
        from apps.administracion_finanzas.rrhh.models import Ciudad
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

    from ..telefono import buscar_duplicado_telefono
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

    from apps.administracion_finanzas.rrhh.models import Colaborador
    from apps.administracion_finanzas.rrhh.rut import rut_variantes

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
    from ..models import EventoCandidato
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
                    from ..servicios import registrar_participacion_temporada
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

    from ..models import EventoCandidato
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
def descargar_imagen_evento_candidato(request, pk):
    """
    Sirve de forma segura y autenticada la imagen principal o adjunta a un EventoCandidato.
    """
    from ..models import EventoCandidato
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
    from ..models import AdjuntoEventoCandidato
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

    from apps.administracion_finanzas.rrhh.views import _desactivar_persona_bloqueada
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
    from apps.administracion_finanzas.rrhh.views import _activar_persona_bloqueada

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
