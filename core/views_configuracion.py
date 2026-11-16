"""
Módulo de Vistas para la Sección de Configuración Global de People Analytics.

Centraliza la administración transversal de:
- Auditoría SU (Movimientos, Conexiones, Modificaciones BD y cierre de sesiones).
- Gestión y Matriz Granular de Permisos de Usuario.
- Maestro Organizacional (Cargos, Áreas, Secciones, Faenas, Turnos, Centros de Costo).
- Temporadas & KPIs (Hub unificado de campañas agrícolas, métricas, embudo y Ley N° 21.719).
- Ornamentación y Temáticas Estacionales del Sistema.
"""

import json
import logging
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from core.decorators import permiso_requerido
from core.audit import obtener_contexto_auditoria
from core.models import ActivityLog
from dotacion.models import Colaborador
from django.contrib.auth.models import User, Group
from django.db.models import Q, Value
from django.db.models.functions import Replace, Upper
from dotacion.rut import limpiar_rut
from reclutamiento.models import Temporada, ConfiguracionGeneralReclutamiento
from reclutamiento.forms import TemporadaForm, ConfiguracionRetencionForm
from reclutamiento.servicios import (
    obtener_kpis_temporada,
    comparar_kpis_temporadas,
    anonimizar_postulantes_no_contratados,
)

logger = logging.getLogger(__name__)


# ── 1. AUDITORÍA SU ─────────────────────────────────────────────────────────────

@login_required
@permiso_requerido('configuracion.ver_auditoria', mensaje_error="Acceso restringido: Se requieren privilegios de Superusuario o permiso explícito de auditoría.")
def configuracion_auditoria_view(request):
    """
    Dashboard de Auditoría General: Visualización de movimientos, inicios de sesión,
    modificaciones en la base de datos y control de sesiones activas.
    Exclusivo para Superusuarios o usuarios autorizados con 'configuracion.ver_auditoria'.
    """
    context = obtener_contexto_auditoria(request)
    context['modo_vista'] = 'AUDITORIA'
    if not context.get('tipo_log_seleccionado') or context['tipo_log_seleccionado'] == 'TODOS':
        context['tipo_log_seleccionado'] = 'NAVEGACION'
    return render(request, 'dotacion/auditoria.html', context)


# ── 2. PERMISOS DE USUARIO ──────────────────────────────────────────────────────

@login_required
@permiso_requerido('configuracion.administrar_permisos', mensaje_error="No posees autorización para administrar permisos de usuarios.")
def configuracion_permisos_view(request):
    """
    Gestión y Matriz de Permisos de Usuario:
    Permite alternar entre Roles Estándar y Permisos Granulares por módulo.
    Protege la privacidad ocultando registros de navegación y accesos confidenciales
    a menos que el usuario cuente simultáneamente con permiso de auditoría.
    """
    context = obtener_contexto_auditoria(request)
    context['modo_vista'] = 'PERMISOS'
    context['tipo_log_seleccionado'] = 'PERMISOS'
    return render(request, 'dotacion/auditoria.html', context)


# ── 3. MAESTRO ORGANIZACIONAL ───────────────────────────────────────────────────

@login_required
@permiso_requerido('configuracion.ver_organizacion', mensaje_error="No cuentas con permisos para administrar el catálogo organizacional.")
def configuracion_organizacion_view(request):
    """
    Maestro Organizacional:
    Administración centralizada de Cargos Estándar, Gerencias, Áreas, Secciones,
    Turnos, Centros de Costo, Faenas, Tipos de Contrato y Parámetros Territoriales.
    """
    from dotacion.views import configuracion_organizacional
    return configuracion_organizacional(request)


# ── 4. TEMPORADAS & KPIS (HUB UNIFICADO) ─────────────────────────────────────────

@login_required
def configuracion_temporadas_view(request):
    """
    Hub Unificado de Temporadas & Métricas:
    Integra en una sola vista ejecutiva:
    - Tab 1 (KPIs): Panel analítico con embudo de conversión, recontratación,
      cumplimiento por faena, fuentes de captura y comparador side-by-side de campañas.
    - Tab 2 (Gestión): Mantenedor CRUD de temporadas agrícolas, activación de campaña vigente,
      cierre de temporada y cumplimiento normativo de retención/anonimización (Ley N° 21.719).
    """
    from core.permissions import tiene_permiso
    if not (request.user.is_superuser or tiene_permiso(request.user, 'configuracion.ver_temporadas') or tiene_permiso(request.user, 'reclutamiento.ver')):
        messages.error(request, "No posees autorización para ver o gestionar temporadas del sistema.")
        return redirect('index')

    tab_activa = request.GET.get('tab', 'kpis')
    config_gral = ConfiguracionGeneralReclutamiento.get_solo()

    # Procesar acciones POST del mantenedor de temporadas y configuración legal
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'guardar_temporada':
            temp_pk = request.POST.get('temporada_id')
            instance = Temporada.objects.filter(id=temp_pk).first() if temp_pk else None
            form_temp = TemporadaForm(request.POST, instance=instance)
            if form_temp.is_valid():
                nuevo_estado = form_temp.cleaned_data.get('estado')
                if nuevo_estado == 'FINALIZADA' and instance:
                    from dotacion.models import Colaborador
                    pendientes = Colaborador.objects.filter(
                        temporada=instance,
                        estado=Colaborador.Estado.VIGENTE,
                    ).exclude(tipo_contrato__icontains='INDEFINIDO')
                    if pendientes.exists():
                        total_p = pendientes.count()
                        ejemplos = ", ".join(list(pendientes.values_list('nombre_completo', flat=True)[:5]))
                        if total_p > 5:
                            ejemplos += f" y {total_p - 5} más"
                        messages.error(
                            request,
                            f"No es posible marcar la temporada '{instance.nombre}' como FINALIZADA: existen {total_p} "
                            f"colaborador(es) de obra o faena en estado VIGENTE ({ejemplos}). "
                            f"Debe registrar sus finiquitos (por día o masivamente en Dotación) antes de cerrar la temporada."
                        )
                        return redirect(f"{request.path}?tab=gestion")
                temp_obj = form_temp.save()
                messages.success(request, f"Temporada '{temp_obj.nombre}' guardada exitosamente.")
                return redirect(f"{request.path}?tab=gestion")
            else:
                messages.error(request, "Por favor corrige los errores del formulario de temporada.")
                tab_activa = 'gestion'

        elif action == 'guardar_configuracion':
            config_f = ConfiguracionRetencionForm(request.POST, instance=config_gral)
            if config_f.is_valid():
                config_f.save()
                messages.success(request, "Parámetros generales y políticas de Ley N° 21.719 actualizados correctamente.")
                return redirect(f"{request.path}?tab=gestion")
            else:
                errores = '; '.join(e for lista in config_f.errors.values() for e in lista)
                messages.error(request, f"Error al guardar la configuración de protección de datos: {errores}")
                tab_activa = 'gestion'

        elif action == 'hacer_vigente_defecto':
            temp_id = request.POST.get('temporada_id')
            temp_obj = get_object_or_404(Temporada, id=temp_id)
            temp_obj.es_vigente_defecto = True
            temp_obj.save()
            messages.success(request, f"'{temp_obj.nombre}' fijada como la temporada vigente por defecto.")
            return redirect(f"{request.path}?tab=gestion")

        elif action == 'finalizar_temporada':
            temp_id = request.POST.get('temporada_id')
            temp_obj = get_object_or_404(Temporada, id=temp_id)

            # Guardia estricta de cierre: al cerrar la temporada NO pueden quedar colaboradores
            # de obra o faena en estado VIGENTE asociados a esta temporada.
            from dotacion.models import Colaborador
            colaboradores_pendientes = Colaborador.objects.filter(
                temporada=temp_obj,
                estado=Colaborador.Estado.VIGENTE,
            ).exclude(tipo_contrato__icontains='INDEFINIDO')

            total_pendientes = colaboradores_pendientes.count()
            if total_pendientes > 0:
                nombres = list(colaboradores_pendientes.values_list('nombre_completo', flat=True)[:5])
                ejemplos = ", ".join(nombres)
                if total_pendientes > 5:
                    ejemplos += f" y {total_pendientes - 5} más"
                messages.error(
                    request,
                    f"No es posible finalizar la temporada '{temp_obj.nombre}': existen {total_pendientes} "
                    f"colaborador(es) de obra o faena en estado VIGENTE ({ejemplos}). "
                    f"Debe registrar sus finiquitos (por día o masivamente en Dotación) antes de cerrar la temporada."
                )
                return redirect(f"{request.path}?tab=gestion")

            temp_obj.estado = 'FINALIZADA'
            if not temp_obj.fecha_fin:
                from datetime import date
                temp_obj.fecha_fin = date.today()
            temp_obj.es_vigente_defecto = False
            temp_obj.save()

            if config_gral.anonimizar_al_finalizar_temporada:
                res = anonimizar_postulantes_no_contratados(temporada=temp_obj, dry_run=False)
                messages.info(
                    request,
                    f"Temporada '{temp_obj.nombre}' finalizada exitosamente. Se anonimizaron {res['total_anonimizados']} postulantes no contratados conforme a la Ley N° 21.719 (los ex-colaboradores finiquitados se conservan por 5 años)."
                )
            else:
                messages.success(request, f"Temporada '{temp_obj.nombre}' finalizada correctamente.")
            return redirect(f"{request.path}?tab=gestion")

        elif action == 'guardar_faena':
            faena_id = request.POST.get('faena_id')
            temporada_id = request.POST.get('temporada_id')
            tab_origen = request.POST.get('tab_origen', 'faenas')
            temp_obj = get_object_or_404(Temporada, id=temporada_id)
            nombre = (request.POST.get('nombre') or '').strip().upper()
            codigo = (request.POST.get('codigo') or '').strip().upper() or None
            descripcion = (request.POST.get('descripcion') or '').strip() or None
            orden_val = request.POST.get('orden')
            orden = int(orden_val) if orden_val and str(orden_val).isdigit() else 0
            activo = request.POST.get('activo') in ('on', 'true', 'True', '1', True)

            if not nombre:
                messages.error(request, "El nombre de la faena es obligatorio.")
                return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={temp_obj.id}")

            from dotacion.models import Faena
            # Validar unicidad dentro de esta temporada
            qs_dup = Faena.objects.filter(temporada=temp_obj, nombre=nombre)
            if faena_id:
                qs_dup = qs_dup.exclude(id=faena_id)
            if qs_dup.exists():
                messages.error(request, f"Ya existe una faena con el nombre '{nombre}' en la temporada '{temp_obj.nombre}'.")
                return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={temp_obj.id}")

            if faena_id:
                faena = get_object_or_404(Faena, id=faena_id, temporada=temp_obj)
                faena.nombre = nombre
                faena.codigo = codigo
                faena.descripcion = descripcion
                faena.orden = orden
                faena.activo = activo
                faena.save()
                messages.success(request, f"Faena '{faena.nombre}' actualizada exitosamente en '{temp_obj.nombre}'.")
            else:
                faena = Faena.objects.create(
                    temporada=temp_obj,
                    nombre=nombre,
                    codigo=codigo,
                    descripcion=descripcion,
                    orden=orden,
                    activo=activo
                )
                messages.success(request, f"Faena '{faena.nombre}' creada exitosamente en '{temp_obj.nombre}'.")
            return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={temp_obj.id}")

        elif action == 'toggle_faena':
            faena_id = request.POST.get('faena_id')
            tab_origen = request.POST.get('tab_origen', 'faenas')
            from dotacion.models import Faena
            faena = get_object_or_404(Faena, id=faena_id)
            faena.activo = not faena.activo
            faena.save()
            estado_txt = "activada" if faena.activo else "desactivada"
            messages.success(request, f"Faena '{faena.nombre}' {estado_txt} correctamente.")
            return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={faena.temporada_id}")

        elif action == 'eliminar_faena':
            faena_id = request.POST.get('faena_id')
            tab_origen = request.POST.get('tab_origen', 'faenas')
            from dotacion.models import Faena
            faena = get_object_or_404(Faena, id=faena_id)
            temp_id = faena.temporada_id
            solicitudes_count = faena.solicitudes.count()
            if solicitudes_count > 0:
                messages.error(
                    request,
                    f"No es posible eliminar la faena '{faena.nombre}' porque está vinculada a {solicitudes_count} solicitud(es) de dotación. Puedes desactivarla para que no se use en nuevas solicitudes."
                )
            else:
                nom = faena.nombre
                faena.delete()
                messages.success(request, f"Faena '{nom}' eliminada correctamente.")
            return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={temp_id}")

        elif action == 'copiar_faenas':
            origen_id = request.POST.get('temporada_origen_id')
            destino_id = request.POST.get('temporada_destino_id')
            tab_origen = request.POST.get('tab_origen', 'faenas')
            temp_origen = get_object_or_404(Temporada, id=origen_id)
            temp_destino = get_object_or_404(Temporada, id=destino_id)
            from dotacion.models import Faena
            faenas_origen = temp_origen.faenas.filter(activo=True)
            copiadas = 0
            for fo in faenas_origen:
                if not temp_destino.faenas.filter(nombre=fo.nombre).exists():
                    Faena.objects.create(
                        temporada=temp_destino,
                        nombre=fo.nombre,
                        codigo=fo.codigo,
                        descripcion=fo.descripcion,
                        orden=fo.orden,
                        activo=True
                    )
                    copiadas += 1
            messages.success(request, f"Se copiaron {copiadas} faenas desde '{temp_origen.nombre}' a '{temp_destino.nombre}'.")
            return redirect(f"{request.path}?tab={tab_origen}&temporada_faena={destino_id}")

    # Obtención y ordenamiento de temporadas con sus faenas prefetchadas
    temporadas = Temporada.objects.prefetch_related('faenas').order_by('-fecha_inicio')
    temp_id = request.GET.get('temporada', '').strip()
    if not temp_id and request.session.get('temporada_activa_id') and request.session.get('temporada_activa_id') != 'todas':
        temp_id = str(request.session.get('temporada_activa_id'))
    comparar_id = request.GET.get('comparar', '').strip()

    temporada_actual = None
    if temp_id and temp_id.isdigit():
        temporada_actual = temporadas.filter(id=int(temp_id)).first()
    if not temporada_actual:
        temporada_actual = temporadas.filter(es_vigente_defecto=True).first() or temporadas.first()

    # Cálculo analítico de métricas
    datos_kpi = None
    datos_comparativa = None
    if temporada_actual:
        datos_kpi = obtener_kpis_temporada(temporada_actual.id)
        if comparar_id and comparar_id.isdigit() and int(comparar_id) != temporada_actual.id:
            datos_comparativa = obtener_kpis_temporada(int(comparar_id))

    # Faenas para la pestaña dedicada de Faenas Operativas
    from dotacion.models import Faena
    from django.db.models import Count
    temp_faena_id = request.GET.get('temporada_faena', '').strip()
    temporada_faena_seleccionada = None
    if temp_faena_id and temp_faena_id.isdigit():
        temporada_faena_seleccionada = temporadas.filter(id=int(temp_faena_id)).first()
    if not temporada_faena_seleccionada:
        temporada_faena_seleccionada = temporada_actual

    faenas_listado = []
    faenas_activas_count = 0
    faenas_inactivas_count = 0
    total_solicitudes_faenas = 0
    if temporada_faena_seleccionada:
        faenas_listado = list(temporada_faena_seleccionada.faenas.annotate(total_solicitudes=Count('solicitudes')).order_by('orden', 'nombre'))
        faenas_activas_count = sum(1 for f in faenas_listado if f.activo)
        faenas_inactivas_count = len(faenas_listado) - faenas_activas_count
        total_solicitudes_faenas = sum(f.total_solicitudes for f in faenas_listado)

    total_faenas_global = Faena.objects.count()

    # Formularios para el mantenedor
    form_temporada = TemporadaForm()
    config_form = ConfiguracionRetencionForm(instance=config_gral)
    edit_id = request.GET.get('editar')
    temporada_edit = None
    if edit_id and edit_id.isdigit():
        temporada_edit = Temporada.objects.filter(id=int(edit_id)).first()
        if temporada_edit:
            form_temporada = TemporadaForm(instance=temporada_edit)
            tab_activa = 'gestion'

    context = {
        'tab_activa': tab_activa,
        'temporadas': temporadas,
        'temporada_actual': temporada_actual,
        'temporada_faena_seleccionada': temporada_faena_seleccionada,
        'faenas_listado': faenas_listado,
        'faenas_activas_count': faenas_activas_count,
        'faenas_inactivas_count': faenas_inactivas_count,
        'total_solicitudes_faenas': total_solicitudes_faenas,
        'total_faenas_global': total_faenas_global,
        'comparar_id': int(comparar_id) if comparar_id and comparar_id.isdigit() else None,
        'kpis': datos_kpi,
        'kpis_json': json.dumps(datos_kpi) if datos_kpi else '{}',
        'comparativa': datos_comparativa,
        'comparativa_json': json.dumps(datos_comparativa) if datos_comparativa else 'null',
        'form_temporada': form_temporada,
        'temporada_edit': temporada_edit,
        'config_form': config_form,
        'config_gral': config_gral,
    }
    return render(request, 'core/configuracion/temporadas_kpis.html', context)


# ── 5. ORNAMENTACIÓN Y TEMÁTICAS ────────────────────────────────────────────────

@login_required
@permiso_requerido('configuracion.ver_ornamentacion', mensaje_error="No posees autorización para gestionar temáticas estacionales.")
def configuracion_ornamentacion_view(request):
    """
    Panel de Ornamentación y Temáticas Festivas del Sistema.
    Permite previsualizar y alternar el tema visual activo del ERP.
    """
    return render(request, 'core/configuracion/ornamentacion.html', {
        'tipo_log_seleccionado': 'TEMATICAS',
    })


# ── 6. ENDPOINTS API PARA TEMPORADAS Y LEY 21.719 ───────────────────────────────

@login_required
@permiso_requerido('configuracion.ver_temporadas')
def api_datos_kpis_temporada(request):
    """
    Endpoint JSON para refrescar dinámicamente los gráficos y métricas de temporadas
    o generar comparativas asíncronas.
    """
    temp_id = request.GET.get('temporada_id')
    comp_id = request.GET.get('comparar_id')

    if not temp_id or not str(temp_id).isdigit():
        return JsonResponse({'status': 'error', 'message': 'ID de temporada no válido.'}, status=400)

    datos = obtener_kpis_temporada(int(temp_id))
    datos_comp = None
    if comp_id and str(comp_id).isdigit():
        datos_comp = obtener_kpis_temporada(int(comp_id))

    return JsonResponse({
        'status': 'success',
        'data': datos,
        'comparativa': datos_comp,
    })


@login_required
@permiso_requerido('configuracion.ver_temporadas')
def api_anonimizar_postulantes_legal(request):
    """
    Endpoint JSON para simular (dry_run) o ejecutar la anonimización legal de
    postulantes no contratados según la Ley N° 21.719.
    """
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


# ── 6. GESTIÓN RÁPIDA DE USUARIOS ─────────────────────────────────────────────

@login_required
@permiso_requerido('configuracion.administrar_permisos', mensaje_error="No posees autorización para buscar colaboradores.")
def api_buscar_colaborador_usuario(request):
    """
    Busca colaboradores existentes para autocompletar la creación de usuarios.
    Retorna RUT, nombres, apellidos, correo y avatar si existen.
    """
    q = (request.GET.get('q') or '').strip()
    if not q or len(q) < 2:
        return JsonResponse({'status': 'ok', 'colaboradores': []})

    # El RUT puede estar guardado con o sin puntos/guion; se compara sin ellos
    # en ambos lados para que '22.413.110-0', '22413110-0' o '22413110' coincidan.
    q_rut = limpiar_rut(q)
    filtro_rut = Q(rut__icontains=q)
    if len(q_rut) >= 2 and q_rut[:-1].isdigit():
        filtro_rut |= Q(rut_limpio__contains=q_rut)

    colabs = Colaborador.objects.annotate(
        rut_limpio=Replace(Replace(Upper('rut'), Value('.'), Value('')), Value('-'), Value(''))
    ).filter(
        filtro_rut |
        Q(nombres__icontains=q) |
        Q(primer_apellido__icontains=q) |
        Q(segundo_apellido__icontains=q) |
        Q(nombre_completo__icontains=q)
    ).order_by('primer_apellido', 'nombres')[:12]

    resultados = []
    for c in colabs:
        foto_url = None
        if getattr(c, 'foto', None):
            try:
                foto_url = c.foto.url if c.foto else None
            except Exception:
                foto_url = None

        nombre_completo = c.nombre_completo or f"{c.nombres} {c.primer_apellido} {c.segundo_apellido or ''}".strip()
        resultados.append({
            'id': c.rut,
            'rut': c.rut,
            'nombres': c.nombres,
            'apellido_paterno': c.primer_apellido,
            'apellido_materno': c.segundo_apellido or '',
            'nombre_completo': nombre_completo,
            'email': c.email or getattr(c, 'correo_institucional', '') or '',
            'cargo': str(c.cargo) if c.cargo else '',
            'foto_url': foto_url,
        })

    return JsonResponse({'status': 'ok', 'colaboradores': resultados})


@login_required
@permiso_requerido('configuracion.administrar_permisos', mensaje_error="No posees autorización para crear usuarios.")
def api_crear_usuario_rapido(request):
    """
    Crea un nuevo usuario de manera rápida y sencilla desde la matriz de permisos.
    Permite asignar roles estándar (ej: APP, Chofer, Guardias, Transporte, etc.) y flags administrativas.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)

    try:
        if request.content_type == 'application/json':
            data = json.loads(request.body.decode('utf-8'))
        else:
            data = request.POST
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f'Error al procesar datos: {str(e)}'}, status=400)

    username = str(data.get('username') or '').strip()
    first_name = str(data.get('first_name') or '').strip()
    last_name = str(data.get('last_name') or '').strip()
    email = str(data.get('email') or '').strip().lower()
    password = str(data.get('password') or '').strip()
    is_staff = bool(data.get('is_staff', False))
    is_superuser = bool(data.get('is_superuser', False))
    is_active = bool(data.get('is_active', True))
    grupos_seleccionados = data.get('grupos', [])

    if not isinstance(grupos_seleccionados, list):
        if isinstance(grupos_seleccionados, str) and grupos_seleccionados:
            grupos_seleccionados = [grupos_seleccionados]
        else:
            grupos_seleccionados = []

    if not username:
        return JsonResponse({'status': 'error', 'message': 'El nombre de usuario o RUT es obligatorio.'}, status=400)

    if not password:
        return JsonResponse({'status': 'error', 'message': 'La contraseña inicial es obligatoria.'}, status=400)

    if len(password) < 4:
        return JsonResponse({'status': 'error', 'message': 'La contraseña debe tener al menos 4 caracteres.'}, status=400)

    # Validar si el usuario ya existe
    if User.objects.filter(username__iexact=username).exists():
        return JsonResponse({'status': 'error', 'message': f'Ya existe un usuario con el identificador "{username}".'}, status=400)

    try:
        # Crear usuario en Django
        nuevo_usuario = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            is_active=is_active,
        )

        # Configurar permisos de superusuario / staff
        if request.user.is_superuser and is_superuser:
            nuevo_usuario.is_superuser = True
            nuevo_usuario.is_staff = True
        elif is_staff:
            nuevo_usuario.is_staff = True

        nuevo_usuario.save()

        # Asignar grupos seleccionados
        grupos_asignados = []
        for nombre_grupo in grupos_seleccionados:
            nombre_grupo = str(nombre_grupo).strip()
            if nombre_grupo:
                grp, _ = Group.objects.get_or_create(name=nombre_grupo)
                nuevo_usuario.groups.add(grp)
                grupos_asignados.append(nombre_grupo)

        # Sincronización bidireccional inmediata con Conductor (Transporte) si es Chofer
        from django.apps import apps
        if 'Chofer' in grupos_asignados and apps.is_installed('transporte'):
            try:
                from transporte.sync_choferes import sincronizar_conductor_desde_usuario
                sincronizar_conductor_desde_usuario(nuevo_usuario)
            except Exception as sync_err:
                logger.warning(f"Error sincronizando conductor desde usuario rápido: {sync_err}")

        # Registrar en auditoría
        try:
            ActivityLog.objects.create(
                user=request.user,
                user_rut=getattr(request.user, 'username', ''),
                user_nombre=request.user.get_full_name() or request.user.username,
                action=ActivityLog.ActionChoices.CREATE,
                model_name='User',
                object_id=str(nuevo_usuario.id),
                object_repr=f"Usuario {nuevo_usuario.username} (Roles: {', '.join(grupos_asignados) or 'Ninguno'})"
            )
        except Exception as log_err:
            logger.warning(f"No se pudo registrar log de creación de usuario: {log_err}")

        return JsonResponse({
            'status': 'ok',
            'message': f'Usuario "{nuevo_usuario.username}" creado exitosamente con {len(grupos_asignados)} roles asignados.',
            'user': {
                'id': nuevo_usuario.id,
                'username': nuevo_usuario.username,
                'nombre_completo': nuevo_usuario.get_full_name() or nuevo_usuario.username,
                'email': nuevo_usuario.email,
                'grupos': grupos_asignados,
            }
        })
    except Exception as e:
        logger.error(f"Error al crear usuario rápido: {str(e)}", exc_info=True)
        return JsonResponse({'status': 'error', 'message': f'Ocurrió un error inesperado al crear el usuario: {str(e)}'}, status=500)

