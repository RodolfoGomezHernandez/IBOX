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

from .common import error_interno, ContextoUbicacionesMixin, obtener_estructura_ubicaciones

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
        from ..models import ConfiguracionGeneralReclutamiento
        config_gral = ConfiguracionGeneralReclutamiento.get_solo()
        if not config_gral.portal_publico_abierto:
            return render(request, 'reclutamiento/portal_desactivado.html', {
                'mensaje': config_gral.mensaje_portal_desactivado
            }, status=403)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from ..models import ExperienciaLaboralCatalogo, ConfiguracionGeneralReclutamiento, Temporada, ImagenFondoPortal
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
        from ..models import Temporada
        from ..servicios import registrar_participacion_temporada
        foto_b64 = form.cleaned_data.get('foto_facial_base64')
        rut = form.cleaned_data.get('rut', '')
        telefono = form.cleaned_data.get('telefono', '')

        # Regla de Oro: Evitar que la gente se inscriba con nombres distintos y con el mismo número.
        # Si una persona en el portal público se inscribe con un teléfono que ya existe para otra
        # persona en la base de postulantes o en cualquier ficha activa, simplemente se omite el registro.
        from ..telefono import buscar_duplicado_telefono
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
        from ..models import OrigenInscripcionCatalogo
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
    from ..models import ConfiguracionGeneralReclutamiento, ImagenFondoPortal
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
            from ..models import EventoCandidato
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
                from ..servicios import registrar_participacion_temporada
                registrar_participacion_temporada(
                    candidato=candidato,
                    temporada=solicitud_anterior.temporada,
                    solicitud=solicitud_anterior,
                    estado_proceso='DESCARTADO',
                    confirmo_asistencia=False,
                )

        from ..models import ConfiguracionGeneralReclutamiento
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
                from apps.administracion_finanzas.rrhh.services import enriquecer_colaborador_desde_candidato
                colaborador = Colaborador.objects.filter(rut__in=rut_variantes(candidato.rut)).first()
                if colaborador:
                    enriquecer_colaborador_desde_candidato(colaborador, guardar=True)

                # Mantener sincronizada la participación en la temporada de la solicitud
                if solicitud_actual and solicitud_actual.temporada:
                    from ..servicios import registrar_participacion_temporada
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

            from ..models import ConfiguracionGeneralReclutamiento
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
    from apps.administracion_finanzas.rrhh.cuenta_bancaria import BANCOS_SIN_CUENTA
    if not candidato.banco:
        pendientes.append("Datos Bancarios (Banco, Tipo y Número de Cuenta)")
    elif candidato.banco not in BANCOS_SIN_CUENTA and (not candidato.tipo_cuenta or not candidato.numero_cuenta):
        pendientes.append("Datos Bancarios (Banco, Tipo y Número de Cuenta)")
    if not tiene_foto and not nueva_foto: pendientes.append("Fotografía / Selfie")


    from ..models import ConfiguracionGeneralReclutamiento, ImagenFondoPortal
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


