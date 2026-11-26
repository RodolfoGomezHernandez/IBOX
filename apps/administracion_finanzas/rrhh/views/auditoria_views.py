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

from django.contrib.auth.decorators import user_passes_test

@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.ver_auditoria') or tiene_permiso(u, 'auditoria.ver')), login_url='login')
def auditoria_dotacion(request):
    qs = request.META.get('QUERY_STRING', '')
    url = redirect('configuracion_auditoria').url
    if qs:
        url = f"{url}?{qs}"
    return redirect(url)


@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.administrar_permisos') or tiene_permiso(u, 'auditoria.administrar_permisos')), login_url='login')
def gestionar_permisos_usuario(request, user_id):
    """
    Endpoint para consultar (GET) y actualizar (POST) la configuración de permisos
    de un usuario específico, conmutando entre Rol Estándar y Permisos Granulares.
    """
    from django.contrib.auth.models import User, Group
    from core.permissions import (
        obtener_permisos_usuario,
        obtener_matriz_permisos_organizada,
        actualizar_permisos_usuario,
    )

    target_user = get_object_or_404(User, pk=user_id)

    if request.method == 'GET':
        perfil = getattr(target_user, 'security_profile', None)
        es_personalizado = bool(perfil and getattr(perfil, 'usar_permisos_personalizados', False))
        grupos_usuario = list(target_user.groups.values_list('name', flat=True))
        matriz = obtener_matriz_permisos_organizada(target_user)
        permisos_usuario = obtener_permisos_usuario(target_user)

        return JsonResponse({
            'status': 'ok',
            'user_id': target_user.id,
            'username': target_user.username,
            'nombre_completo': target_user.get_full_name() or target_user.username,
            'email': target_user.email,
            'is_superuser': target_user.is_superuser,
            'is_active': target_user.is_active,
            'es_personalizado': es_personalizado,
            'grupos': grupos_usuario,
            'matriz': matriz,
            'permisos': {k: v['activo'] for k, v in permisos_usuario.items()},
        })

    elif request.method == 'POST':
        try:
            if request.content_type == 'application/json':
                data = json.loads(request.body.decode('utf-8'))
            else:
                data = request.POST

            modo = data.get('modo', 'ESTANDAR')
            es_personalizado = (modo == 'PERSONALIZADO')

            # Actualizar grupos si fueron enviados
            nuevos_grupos = data.get('grupos')
            if nuevos_grupos is not None:
                if isinstance(nuevos_grupos, str):
                    nuevos_grupos = [g.strip() for g in nuevos_grupos.split(',') if g.strip()]
                valid_groups = Group.objects.filter(name__in=nuevos_grupos)
                target_user.groups.set(valid_groups)
                if apps.is_installed('transporte'):
                    try:
                        from transporte.sync_choferes import sincronizar_conductor_desde_usuario
                        sincronizar_conductor_desde_usuario(target_user)
                    except Exception as sync_err:
                        logger.warning(f"Error sincronizando conductor tras actualizar grupos: {sync_err}")

            # Actualizar permisos granulares
            permisos_dict = data.get('permisos', {})
            if isinstance(permisos_dict, str):
                permisos_dict = json.loads(permisos_dict)

            actualizar_permisos_usuario(
                target_user,
                usar_personalizados=es_personalizado,
                permisos_nuevos=permisos_dict,
                actor=request.user,
            )

            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Permisos del usuario '{target_user.username}' guardados correctamente.",
                'es_personalizado': es_personalizado,
            })
        except Exception as e:
            logger.error(f"Error guardando permisos de usuario {user_id}: {e}", exc_info=True)
            return JsonResponse({'status': 'error', 'error': str(e)}, status=400)

    return JsonResponse({'status': 'error', 'error': 'Método no permitido'}, status=405)


@user_passes_test(lambda u: u.is_authenticated and (u.is_superuser or tiene_permiso(u, 'configuracion.administrar_permisos') or tiene_permiso(u, 'auditoria.administrar_permisos')), login_url='login')
@require_POST
def accion_masiva_usuarios_permisos(request):
    """
    Aplica operaciones masivas sobre la selección de usuarios (desde la barra inferior flotante):
    - Restablecer a Rol Estándar
    - Asignar Rol / Grupo masivamente
    """
    from django.contrib.auth.models import User, Group
    from core.models import UserSecurityProfile, ActivityLog
    from django.utils import timezone

    try:
        if request.content_type == 'application/json':
            data = json.loads(request.body.decode('utf-8'))
        else:
            data = request.POST

        accion = data.get('accion')
        user_ids = data.get('user_ids', [])
        if isinstance(user_ids, str):
            user_ids = [int(uid.strip()) for uid in user_ids.split(',') if uid.strip().isdigit()]

        if not user_ids:
            return JsonResponse({'status': 'error', 'error': 'No se seleccionaron usuarios.'}, status=400)

        users = User.objects.filter(id__in=user_ids)
        total_afectados = 0

        if accion == 'restablecer_estandar':
            for u in users:
                perfil, _ = UserSecurityProfile.objects.get_or_create(user=u)
                perfil.usar_permisos_personalizados = False
                perfil.save()
                total_afectados += 1

            ActivityLog.objects.create(
                user_rut=request.user.username,
                user_nombre=request.user.get_full_name() or request.user.username,
                action='UPDATE',
                model_name='Permisos de Usuario',
                object_repr=f"Restablecidos {total_afectados} usuarios a Modo Rol Estándar por {request.user.username}",
                timestamp=timezone.now(),
            )
            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Se restablecieron exitosamente {total_afectados} usuarios a Modo Rol Estándar.",
            })

        elif accion == 'asignar_rol':
            rol_nombre = data.get('rol')
            if not rol_nombre:
                return JsonResponse({'status': 'error', 'error': 'Debe especificar el rol a asignar.'}, status=400)

            grupo = get_object_or_404(Group, name=rol_nombre)
            for u in users:
                u.groups.add(grupo)
                if rol_nombre == 'Chofer' and apps.is_installed('transporte'):
                    try:
                        from transporte.sync_choferes import sincronizar_conductor_desde_usuario
                        sincronizar_conductor_desde_usuario(u)
                    except Exception:
                        pass
                total_afectados += 1

            ActivityLog.objects.create(
                user_rut=request.user.username,
                user_nombre=request.user.get_full_name() or request.user.username,
                action='UPDATE',
                model_name='Permisos de Usuario',
                object_repr=f"Asignado rol '{rol_nombre}' a {total_afectados} usuarios por {request.user.username}",
                timestamp=timezone.now(),
            )
            return JsonResponse({
                'status': 'ok',
                'mensaje': f"Rol '{rol_nombre}' asignado exitosamente a {total_afectados} usuarios.",
            })

        return JsonResponse({'status': 'error', 'error': f'Acción no reconocida: {accion}'}, status=400)
    except Exception as e:
        logger.error(f"Error en acción masiva de permisos de usuarios: {e}", exc_info=True)
        return JsonResponse({'status': 'error', 'error': str(e)}, status=400)

