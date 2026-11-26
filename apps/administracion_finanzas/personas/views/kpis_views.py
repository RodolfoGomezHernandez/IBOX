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

from .common import error_interno

@login_required
@group_required('Reclutamiento')
def administracion_experiencias_view(request):
    """
    Mantenedor para la administración de experiencias laborales, orígenes de inscripción manual
    y configuración global del portal público.
    """
    from ..models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, OrigenInscripcionCatalogo, ImagenFondoPortal
    from ..forms import ExperienciaLaboralCatalogoForm, ConfiguracionPortalForm, OrigenInscripcionCatalogoForm, ImagenFondoPortalForm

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


@login_required
@group_required('Reclutamiento')
def kpis_captura_view(request):
    """
    Panel analítico de Captura de Postulantes:
    Visualización interactiva de puntos de captación, orígenes, evolución temporal,
    oficios más demandados, distribución geográfica y demografía.
    """
    from ..models import OrigenInscripcionCatalogo, ExperienciaLaboralCatalogo
    from ..servicios import obtener_kpis_captura, obtener_temporada_activa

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
    from ..servicios import obtener_kpis_captura, obtener_temporada_activa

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
    from ..servicios import obtener_kpis_temporada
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
    from ..models import Temporada
    from ..servicios import anonimizar_postulantes_no_contratados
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






