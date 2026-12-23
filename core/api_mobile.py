import json
import logging
from datetime import date
from django.contrib.auth import authenticate
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from core.auth_backends import resolver_usuario_por_identificador
from core.mobile_auth import (
    CAPACIDAD_DOTACION,
    acceso_movil_revocado,
    emitir_token_movil,
    requiere_usuario_movil,
    roles_movil,
    usuario_desde_token,
)
from core.permissions import tiene_permiso
from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut, rut_variantes

logger = logging.getLogger(__name__)


def _formatear_fecha(valor_fecha):
    if not valor_fecha:
        return ''
    if hasattr(valor_fecha, 'strftime'):
        return valor_fecha.strftime('%d/%m/%Y')
    return str(valor_fecha)




def _buscar_colaborador_de_usuario(user, identificador=''):
    """Localiza la ficha de Colaborador asociada al usuario (por RUT y luego por correo)."""
    for candidato in (identificador, user.username):
        rut_clean = limpiar_rut(candidato) if candidato else None
        if rut_clean:
            colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut_clean)).first()
            if colaborador:
                return colaborador
    if user.email:
        return Colaborador.objects.filter(
            Q(email__iexact=user.email) | Q(correo_institucional__iexact=user.email)
        ).first()
    return None


def _construir_perfil_movil(user, identificador=''):
    """Perfil que consume la app: datos del colaborador + roles calculados por el backend."""
    colaborador = _buscar_colaborador_de_usuario(user, identificador)
    if not colaborador:
        perfil = {
            'rut': user.username,
            'nombreCompleto': f"{user.first_name} {user.last_name}".strip() or user.username,
            'nombres': user.first_name or user.username,
            'apellidoPaterno': user.last_name or '',
            'apellidoMaterno': '',
            'cargo': 'ADMINISTRADOR' if user.is_staff else 'USUARIO CORPORATIVO',
            'area': 'ADMINISTRACIÓN' if user.is_staff else 'GENERAL',
            'sede': 'CENTRAL',
            'correo': user.email or '',
            'tipoContrato': 'INDEFINIDO',
            'esStaff': user.is_staff,
            'avatarUrl': None,
        }
    else:
        perfil = {
            'rut': colaborador.rut,
            'nombreCompleto': colaborador.nombre_completo,
            'nombres': colaborador.nombres or '',
            'apellidoPaterno': colaborador.primer_apellido or '',
            'apellidoMaterno': colaborador.segundo_apellido or '',
            'cargo': colaborador.cargo or 'COLABORADOR',
            'area': colaborador.area or (colaborador.gerencia_area_nombre if hasattr(colaborador, 'gerencia_area_nombre') else 'OPERACIONES'),
            'sede': colaborador.ciudad or 'PLANTA CENTRAL',
            'correo': colaborador.correo_institucional or colaborador.email or user.email or '',
            'tipoContrato': colaborador.tipo_contrato or 'INDEFINIDO',
            'esStaff': user.is_staff,
            'avatarUrl': colaborador.foto.url if colaborador.foto else None,
        }

    roles = roles_movil(user)
    perfil.update({
        'grupos': roles['grupos'],
        'esAdministrativo': roles['esAdministrativo'],
        'esChofer': roles['esChofer'],
        'esGuardia': roles['esGuardia'],
        'tieneApp': roles['tieneApp'],
        'modulosDisponibles': roles['modulosDisponibles'],
    })
    return perfil


@csrf_exempt
@require_http_methods(["POST"])
def mobile_login(request):
    """
    Endpoint de autenticación para la app móvil BOPS Móvil.
    Recibe identificador (RUT, usuario o correo) y contraseña.
    Retorna el perfil del colaborador y el token de sesión móvil.
    """
    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'success': False, 'error': 'Formato JSON inválido.'}, status=400)

    identificador = str(data.get('identificador', '') or data.get('rut', '')).strip()
    contrasena = str(data.get('contrasena', '') or data.get('password', '')).strip()

    if not identificador or not contrasena:
        return JsonResponse({'success': False, 'error': 'Debe ingresar identificador y contraseña.'}, status=400)

    # 1. Resolver usuario mediante el backend de autenticación
    user = authenticate(request, username=identificador, password=contrasena)

    if not user:
        # Intentar resolver primero el usuario por RUT/identificador para autenticar explícitamente
        user_obj = resolver_usuario_por_identificador(identificador)
        if user_obj:
            user = authenticate(request, username=user_obj.username, password=contrasena)

            # Primer ingreso de un colaborador común (NO gestión): se inicializa la clave con los
            # 4 primeros dígitos del RUT. Solo aplica si la cuenta nunca ha iniciado sesión, para
            # que nadie pueda sobrescribir la clave de una cuenta en uso conociendo solo el RUT.
            if not user and user_obj.is_active and user_obj.last_login is None and not acceso_movil_revocado(user_obj):
                grupos_admin = {'GDO', 'RRHH_Dotacion', 'RRHH_Asistencia', 'Transporte', 'Reclutamiento', 'Guardias', 'Administrador', 'Contratistas'}
                es_gestion = user_obj.is_staff or user_obj.is_superuser or user_obj.groups.filter(name__in=grupos_admin).exists()
                if not es_gestion:
                    rut_cand = limpiar_rut(identificador) or limpiar_rut(user_obj.username)
                    if rut_cand and len(rut_cand) >= 4 and contrasena == rut_cand[:4]:
                        user_obj.set_password(contrasena)
                        user_obj.save(update_fields=['password'])
                        user = authenticate(request, username=user_obj.username, password=contrasena)

    if not user:
        return JsonResponse({'success': False, 'error': 'Credenciales incorrectas. Verifique su RUT o contraseña.'}, status=401)

    if not user.is_active:
        return JsonResponse({'success': False, 'error': 'Su usuario se encuentra inactivo. Contacte a Personas.'}, status=403)

    if acceso_movil_revocado(user):
        return JsonResponse({'success': False, 'error': 'Su acceso a BOPS Móvil no está habilitado. Contacte a Personas.'}, status=403)

    user.last_login = timezone.now()
    user.save(update_fields=['last_login'])

    return JsonResponse({
        'success': True,
        'token': emitir_token_movil(user),
        'usuario': _construir_perfil_movil(user, identificador),
        'mensaje': 'Autenticación exitosa.',
    })


@require_http_methods(["GET"])
@requiere_usuario_movil()
def mobile_perfil(request):
    """
    Retorna el perfil vigente del usuario autenticado.
    La app lo consulta al abrirse para reflejar cambios de roles sin cerrar sesión.
    """
    return JsonResponse({
        'success': True,
        'usuario': _construir_perfil_movil(request.usuario_movil),
    })




@require_http_methods(["GET"])
@requiere_usuario_movil(CAPACIDAD_DOTACION)
def mobile_dotacion_lista(request):
    """
    Directorio de dotación para consulta móvil en terreno.
    Permite búsqueda por RUT o Nombre de colaborador según estándar AGENTS.md.
    """
    rut_q = request.GET.get('rut', '').strip()
    nombre_q = request.GET.get('nombre', '').strip()

    qs = Colaborador.objects.filter(estado__iexact='VIGENTE')

    if rut_q:
        rut_clean = limpiar_rut(rut_q)
        qs = qs.filter(Q(rut__icontains=rut_q) | Q(rut__icontains=rut_clean))
    if nombre_q:
        qs = qs.filter(
            Q(nombres__icontains=nombre_q) |
            Q(primer_apellido__icontains=nombre_q) |
            Q(segundo_apellido__icontains=nombre_q) |
            Q(cargo__icontains=nombre_q)
        )

    total = qs.count()
    colabs = qs.order_by('primer_apellido', 'nombres')[:50]

    resultado = []
    for c in colabs:
        resultado.append({
            'id': c.rut,
            'rut': c.rut,
            'nombreCompleto': c.nombre_completo,
            'nombres': c.nombres or '',
            'apellidos': f"{c.primer_apellido or ''} {c.segundo_apellido or ''}".strip(),
            'cargo': c.cargo or 'COLABORADOR',
            'area': c.area or 'OPERACIONES',
            'sede': c.ciudad or 'PLANTA CENTRAL',
            'tipoContrato': c.tipo_contrato or 'INDEFINIDO',
            'estado': c.estado or 'VIGENTE',
            'fotoUrl': c.foto.url if c.foto else None,
        })

    return JsonResponse({
        'success': True,
        'total': total,
        'colaboradores': resultado,
    })



def _evaluar_permisos_gdo(user):
    """
    Evalúa la jerarquía GDO y permisos granulares para el usuario sobre fichas de colaboradores.
    - Superusuarios y staff: Acceso total.
    - Grupos GDO, Administrador, RRHH_Dotacion: Edición completa, finiquitar, reactivar y accesos.
    - Permiso granular dotacion.editar: Autorizado según configuración de seguridad.
    """
    if not user:
        return {
            'puedeEditar': False,
            'puedeFiniquitar': False,
            'puedeReactivar': False,
            'puedeToggleAcceso': False,
            'esGdo': False,
        }
    if user.is_superuser:
        return {
            'puedeEditar': True,
            'puedeFiniquitar': True,
            'puedeReactivar': True,
            'puedeToggleAcceso': True,
            'esGdo': True,
        }
    grupos = set(user.groups.values_list('name', flat=True))
    es_gdo = bool(grupos.intersection({'GDO', 'Administrador', 'RRHH_Dotacion'})) or user.is_staff
    puede_editar = es_gdo or tiene_permiso(user, 'dotacion.editar')
    return {
        'puedeEditar': puede_editar,
        'puedeFiniquitar': puede_editar,
        'puedeReactivar': puede_editar,
        'puedeToggleAcceso': puede_editar,
        'esGdo': es_gdo,
    }


@require_http_methods(["GET"])
@requiere_usuario_movil(CAPACIDAD_DOTACION)
def mobile_dotacion_ficha(request, rut):
    """
    Entrega el detalle exhaustivo de la ficha del colaborador para la app móvil,
    respetando la jerarquía GDO y permisos del usuario consultante.
    """
    colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut)).first()
    if not colaborador:
        colaborador = Colaborador.objects.filter(rut__iexact=rut).first()
    if not colaborador:
        rut_clean = limpiar_rut(rut)
        if rut_clean:
            colaborador = Colaborador.objects.filter(rut__icontains=rut_clean).first()

    if not colaborador:
        return JsonResponse({'success': False, 'error': 'Colaborador no encontrado.'}, status=404)

    user_solicitante = request.usuario_movil
    permisos = _evaluar_permisos_gdo(user_solicitante)

    # Historial laboral completo de campañas anteriores
    historial_laboral = None
    try:
        from apps.administracion_finanzas.personas.servicios import obtener_historial_laboral_completo
        h = obtener_historial_laboral_completo(colaborador.rut)
        if h:
            solicitudes = []
            for s in h.get('solicitudes_previas', [])[:10]:
                if isinstance(s, dict):
                    solicitudes.append({
                        'cargo': s.get('cargo', ''),
                        'fecha': str(s.get('fecha_postulacion') or s.get('created_at') or ''),
                        'estado': s.get('estado', ''),
                    })
            historial_laboral = {
                'vecesTrabajadas': h.get('veces_trabajadas', 0),
                'esExColaborador': h.get('es_ex_colaborador', False),
                'ultimoCargo': h.get('ultimo_cargo', ''),
                'ultimaArea': h.get('ultima_area', ''),
                'estadoDotacion': h.get('estado_dotacion', ''),
                'solicitudes': solicitudes,
            }
    except Exception:
        pass

    ficha_data = {
        'rut': colaborador.rut,
        'codigoFicha': colaborador.codigo_ficha or '',
        'nombres': colaborador.nombres or '',
        'primerApellido': colaborador.primer_apellido or '',
        'segundoApellido': colaborador.segundo_apellido or '',
        'nombreCompleto': colaborador.nombre_completo,
        'fotoUrl': colaborador.foto.url if (colaborador and colaborador.foto) else None,
        'fechaNacimiento': _formatear_fecha(colaborador.fecha_nacimiento),
        'sexo': colaborador.get_sexo_display() if hasattr(colaborador, 'get_sexo_display') and colaborador.sexo else (colaborador.sexo or ''),
        'sexoRaw': colaborador.sexo or '',
        'estadoCivil': colaborador.get_estado_civil_display() if hasattr(colaborador, 'get_estado_civil_display') and colaborador.estado_civil else (colaborador.estado_civil or ''),
        'nacionalidad': colaborador.get_nacionalidad_display() if hasattr(colaborador, 'get_nacionalidad_display') and colaborador.nacionalidad else (colaborador.nacionalidad or 'CHILENA'),
        'escolaridad': colaborador.escolaridad or '',
        'tituloProfesional': colaborador.titulo_profesional or '',
        'tallaRopa': colaborador.talla_ropa or '',
        'numeroCalzado': colaborador.numero_calzado or '',
        
        # Contacto y Emergencia
        'email': colaborador.email or '',
        'correoInstitucional': colaborador.correo_institucional or '',
        'telefono': colaborador.telefono or '',
        'direccion': colaborador.direccion or '',
        'region': colaborador.region or '',
        'ciudad': colaborador.ciudad or '',
        'comuna': colaborador.comuna or '',
        'sector': colaborador.sector or '',
        'contactoEmergenciaNombre': colaborador.contacto_emergencia_nombre or '',
        'contactoEmergenciaParentesco': colaborador.contacto_emergencia_parentesco or '',
        'contactoEmergenciaTelefono': colaborador.contacto_emergencia_telefono or '',

        # Laborales y Organizacionales
        'cargo': colaborador.cargo or 'COLABORADOR',
        'cargoEstandar': colaborador.cargo_estandar.nombre if colaborador.cargo_estandar else '',
        'centroCosto': colaborador.centro_costo or '',
        'area': colaborador.area or (colaborador.gerencia_area_nombre if hasattr(colaborador, 'gerencia_area_nombre') else 'OPERACIONES'),
        'seccion': colaborador.seccion or '',
        'turno': colaborador.turno or '',
        'tipoContrato': colaborador.tipo_contrato or 'INDEFINIDO',
        'temporada': colaborador.temporada.nombre if colaborador.temporada else '',
        'fechaIngreso': _formatear_fecha(colaborador.fecha_ingreso),
        'fechaTermino': _formatear_fecha(colaborador.fecha_termino_contrato),
        'estado': colaborador.estado or 'VIGENTE',

        # Previsión & Bancarios
        'afp': colaborador.get_afp_display() if hasattr(colaborador, 'get_afp_display') and colaborador.afp else (colaborador.afp or ''),
        'sistemaSalud': colaborador.sistema_salud or 'FONASA',
        'isapre': colaborador.get_isapre_display() if hasattr(colaborador, 'get_isapre_display') and colaborador.isapre else (colaborador.isapre or ''),
        'banco': colaborador.get_banco_display() if hasattr(colaborador, 'get_banco_display') and colaborador.banco else (colaborador.banco or ''),
        'bancoRaw': colaborador.banco or '',
        'tipoCuenta': colaborador.get_tipo_cuenta_display() if hasattr(colaborador, 'get_tipo_cuenta_display') and colaborador.tipo_cuenta else (colaborador.tipo_cuenta or ''),
        'tipoCuentaRaw': colaborador.tipo_cuenta or '',
        'numeroCuenta': colaborador.numero_cuenta or '',
        'formaPago': colaborador.get_forma_pago_display() if hasattr(colaborador, 'get_forma_pago_display') and colaborador.forma_pago else (colaborador.forma_pago or ''),

        # Historial Laboral
        'historialLaboral': historial_laboral,

        # Catálogos para los selectores de la app (solo se aceptan estos códigos al editar)
        'opcionesBanco': [{'valor': v, 'etiqueta': e} for v, e in Colaborador.Banco.choices],
        'opcionesTipoCuenta': [{'valor': v, 'etiqueta': e} for v, e in Colaborador.TipoCuentaBanco.choices],
    }

    return JsonResponse({
        'success': True,
        'colaborador': ficha_data,
        'permisos': permisos,
    })


CAMPOS_CATALOGO_BANCARIO = {
    'banco': Colaborador.Banco.choices,
    'tipo_cuenta': Colaborador.TipoCuentaBanco.choices,
}


@csrf_exempt
@require_http_methods(["POST"])
@requiere_usuario_movil(CAPACIDAD_DOTACION)
def mobile_dotacion_ficha_editar(request, rut):
    """
    Permite actualizar los campos editables de una ficha de colaborador en la app móvil,
    respetando la jerarquía GDO.
    """
    colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut)).first()
    if not colaborador:
        return JsonResponse({'success': False, 'error': 'Colaborador no encontrado.'}, status=404)

    user_solicitante = request.usuario_movil
    permisos = _evaluar_permisos_gdo(user_solicitante)
    if not permisos['puedeEditar']:
        return JsonResponse({'success': False, 'error': 'No tienes permisos suficientes en GDO para editar fichas.'}, status=403)

    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'success': False, 'error': 'Formato JSON inválido.'}, status=400)

    campos_permitidos = [
        'telefono', 'email', 'correo_institucional', 'direccion', 'comuna', 'ciudad',
        'cargo', 'area', 'seccion', 'centro_costo', 'tipo_contrato',
        'banco', 'tipo_cuenta', 'numero_cuenta',
        'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
    ]

    campos_modificados = []
    for campo in campos_permitidos:
        camel_campo = ''.join(word.capitalize() if i > 0 else word for i, word in enumerate(campo.split('_')))
        if campo in data or camel_campo in data:
            val = data.get(campo, data.get(camel_campo))
            if val is not None:
                val_str = str(val).strip()
                if campo not in ('email', 'correo_institucional'):
                    val_str = val_str.upper()
                if campo in CAMPOS_CATALOGO_BANCARIO:
                    # Banco y tipo de cuenta solo aceptan códigos del catálogo (o vacío)
                    # (un valor antiguo fuera de catálogo que no se modificó se deja pasar)
                    validos = {v for v, _ in CAMPOS_CATALOGO_BANCARIO[campo]}
                    actual = (getattr(colaborador, campo) or '').upper()
                    if val_str and val_str not in validos and val_str != actual:
                        return JsonResponse({
                            'success': False,
                            'error': f'Valor no válido para {campo.replace("_", " ")}. Selecciónalo desde la lista.',
                        }, status=400)
                    val_str = val_str or None
                setattr(colaborador, campo, val_str)
                campos_modificados.append(campo)

    if any(c in campos_modificados for c in ('banco', 'tipo_cuenta', 'numero_cuenta')):
        from apps.administracion_finanzas.rrhh.cuenta_bancaria import aplicar_reglas_cuenta_bancaria
        datos_banco = {
            'banco': colaborador.banco,
            'tipo_cuenta': colaborador.tipo_cuenta,
            'numero_cuenta': colaborador.numero_cuenta,
        }
        errores_banco = aplicar_reglas_cuenta_bancaria(datos_banco, rut=colaborador.rut)
        if errores_banco:
            return JsonResponse({'success': False, 'error': ' '.join(m for _, m in errores_banco)}, status=400)
        for campo, valor in datos_banco.items():
            if getattr(colaborador, campo) != valor:
                setattr(colaborador, campo, valor)
                if campo not in campos_modificados:
                    campos_modificados.append(campo)

    if campos_modificados:
        colaborador.save()
        try:
            from apps.administracion_finanzas.rrhh.access_accounts import sync_access_user_for_colaborador
            sync_access_user_for_colaborador(colaborador)
        except Exception:
            pass

    return JsonResponse({
        'success': True,
        'mensaje': f'Ficha de {colaborador.nombre_completo} actualizada correctamente.',
        'camposActualizados': campos_modificados,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_usuario_movil(CAPACIDAD_DOTACION)
def mobile_dotacion_ficha_accion(request, rut):
    """
    Ejecuta acciones de administración de ficha según jerarquía GDO:
    - 'finiquitar': cambia estado a FINIQUITADO y revoca acceso
    - 'reactivar': cambia estado a VIGENTE y restaura acceso
    """
    colaborador = Colaborador.objects.filter(rut__in=rut_variantes(rut)).first()
    if not colaborador:
        return JsonResponse({'success': False, 'error': 'Colaborador no encontrado.'}, status=404)

    user_solicitante = request.usuario_movil
    permisos = _evaluar_permisos_gdo(user_solicitante)
    if not permisos['puedeEditar']:
        return JsonResponse({'success': False, 'error': 'No tienes permisos suficientes en GDO para modificar el estado de esta ficha.'}, status=403)

    try:
        data = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'success': False, 'error': 'Formato JSON inválido.'}, status=400)

    accion = str(data.get('accion', '')).strip().lower()

    if accion == 'finiquitar':
        fecha_termino_str = data.get('fecha_termino') or date.today().strftime('%Y-%m-%d')
        colaborador.estado = Colaborador.Estado.FINIQUITADO
        try:
            from datetime import datetime
            colaborador.fecha_termino_contrato = datetime.strptime(fecha_termino_str, '%Y-%m-%d').date()
        except Exception:
            colaborador.fecha_termino_contrato = date.today()
        colaborador.save()
        try:
            from apps.administracion_finanzas.rrhh.access_accounts import sync_access_user_for_colaborador
            sync_access_user_for_colaborador(colaborador)
        except Exception:
            pass
        return JsonResponse({
            'success': True,
            'mensaje': f'Colaborador {colaborador.nombre_completo} ha sido finiquitado.',
            'estado': colaborador.estado,
            'fechaTermino': _formatear_fecha(colaborador.fecha_termino_contrato),
        })

    elif accion == 'reactivar':
        colaborador.estado = Colaborador.Estado.VIGENTE
        colaborador.fecha_termino_contrato = None
        colaborador.save()
        try:
            from apps.administracion_finanzas.rrhh.access_accounts import sync_access_user_for_colaborador
            sync_access_user_for_colaborador(colaborador)
        except Exception:
            pass
        return JsonResponse({
            'success': True,
            'mensaje': f'Colaborador {colaborador.nombre_completo} reactivado a estado VIGENTE.',
            'estado': colaborador.estado,
        })

    return JsonResponse({'success': False, 'error': f"Acción '{accion}' no reconocida."}, status=400)




# ══════════════════════════════════════════════════════════════════
# CENTRO DE NOTIFICACIONES MÓVIL
# ══════════════════════════════════════════════════════════════════

@require_http_methods(["GET"])
@requiere_usuario_movil()
def mobile_notificaciones_lista(request):
    """
    Retorna la lista de notificaciones del colaborador y el conteo de no leídas.
    """
    user = request.usuario_movil

    from core.services.notificaciones import listar_notificaciones_recientes, obtener_conteo_no_leidas
    notifs = listar_notificaciones_recientes(user, limite=30)
    conteo = obtener_conteo_no_leidas(user)
    return JsonResponse({
        'success': True,
        'unreadCount': conteo,
        'notificaciones': notifs,
    })


@csrf_exempt
@require_http_methods(["POST"])
@requiere_usuario_movil()
def mobile_notificacion_marcar_leida(request, pk):
    """
    Marca una notificación específica como leída para el usuario móvil.
    """
    user = request.usuario_movil

    from core.services.notificaciones import marcar_como_leida
    ok = marcar_como_leida(pk, user)
    return JsonResponse({'success': ok})


@csrf_exempt
@require_http_methods(["POST"])
@requiere_usuario_movil()
def mobile_notificaciones_marcar_todas_leidas(request):
    """
    Marca todas las notificaciones pendientes del colaborador como leídas.
    """
    user = request.usuario_movil

    from core.services.notificaciones import marcar_todas_como_leidas
    actualizadas = marcar_todas_como_leidas(user)
    return JsonResponse({'success': True, 'actualizadas': actualizadas})
