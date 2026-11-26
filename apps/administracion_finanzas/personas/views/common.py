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
    from apps.administracion_finanzas.rrhh.models import GerenciaArea, Seccion, CargoEstandar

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
    from apps.administracion_finanzas.rrhh.models import Region, Ciudad, Comuna, Sector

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
            {
                'id': s.id,
                'nombre': s.nombre,
                'comuna_id': s.comuna_id,
                'ciudad_id': s.comuna.ciudad_id if s.comuna else None,
            }
            for s in Sector.objects.filter(activo=True).select_related('comuna').order_by('nombre')
        ],
    }



class ContextoUbicacionesMixin:
    """Entrega al template la jerarquía Región -> Ciudad -> Comuna -> Sector."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['ubicaciones_json'] = json.dumps(obtener_estructura_ubicaciones())
        return context



def _url_retorno_segura(request, por_defecto):
    url = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return url
    return por_defecto


