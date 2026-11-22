"""
Servicio Centralizado de Gestión Jerárquica de Usuarios y Delegación de Facultades.

Permite:
1. Administrar usuarios según niveles en cascada (0: Superusuario, 1: Admin Gerencial, 2: Jefatura, 3: Supervisor, 4: Operativo).
2. Delimitar la delegación organizacional estricta por Gerencia y Sección.
3. Validar techos jerárquicos y subconjuntos de permisos delegables.
4. Construir la estructura optimizada para el Árbol Jerárquico Visual (UI/UX).
5. Registrar trazabilidad y auditoría de todas las operaciones en ActivityLog.
"""

import logging
from django.contrib.auth.models import User, Group
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.utils import timezone

from core.models import UserSecurityProfile, ActivityLog
from apps.administracion_finanzas.rrhh.models import GerenciaArea, Seccion

logger = logging.getLogger(__name__)


def obtener_perfil_seguridad(user: User) -> UserSecurityProfile:
    """
    Obtiene o crea el UserSecurityProfile asegurando los valores por defecto
    según si el usuario es superuser de Django.
    """
    es_su = bool(user.is_superuser)
    defaults = {
        'force_password_change': not es_su,
        'nivel_jerarquico': UserSecurityProfile.NivelJerarquico.SUPERUSUARIO if es_su else UserSecurityProfile.NivelJerarquico.OPERATIVO,
        'puede_crear_usuarios': es_su,
    }
    perfil, created = UserSecurityProfile.objects.get_or_create(user=user, defaults=defaults)
    if es_su and (perfil.nivel_jerarquico != UserSecurityProfile.NivelJerarquico.SUPERUSUARIO or not perfil.puede_crear_usuarios):
        perfil.nivel_jerarquico = UserSecurityProfile.NivelJerarquico.SUPERUSUARIO
        perfil.puede_crear_usuarios = True
        perfil.save(update_fields=['nivel_jerarquico', 'puede_crear_usuarios'])
    return perfil


def validar_facultades_delegacion(creador: User, target_nivel: int, target_gerencia_id=None, permisos_deseados=None):
    """
    Valida si el usuario creador/administrador tiene facultades para delegar:
    1. Debe tener puede_crear_usuarios=True o ser Superusuario Global (Nivel 0).
    2. El nivel a asignar debe ser estrictamente menor en rango (número mayor) que el del creador.
    3. Si el creador no es Nivel 0, la gerencia destino debe coincidir exactamente con la suya.
    4. Los permisos deseados no pueden exceder los permisos activos que el creador posee.
    """
    perfil_creador = obtener_perfil_seguridad(creador)

    if perfil_creador.es_superusuario_global:
        return True

    if not perfil_creador.puede_crear_usuarios:
        raise PermissionDenied("No tienes facultades para crear o delegar usuarios en el sistema.")

    try:
        target_nivel = int(target_nivel)
    except (ValueError, TypeError):
        raise ValidationError("El nivel jerárquico especificado no es válido.")

    # Regla 1: Techo jerárquico estricto (no puede crear niveles iguales o superiores)
    if target_nivel <= perfil_creador.nivel_jerarquico:
        raise PermissionDenied(
            f"Violación de jerarquía: tu nivel ({perfil_creador.get_nivel_jerarquico_display()}) "
            f"solo puede delegar a niveles subordinados estrictos (Nivel > {perfil_creador.nivel_jerarquico})."
        )

    # Regla 2: Límite por Gerencia
    if perfil_creador.gerencia_asignada_id:
        if not target_gerencia_id or int(target_gerencia_id) != perfil_creador.gerencia_asignada_id:
            raise PermissionDenied(
                f"Límite organizacional: solo puedes crear o delegar usuarios dentro de tu gerencia asignada "
                f"({perfil_creador.gerencia_asignada.nombre})."
            )

    # Regla 3: No delegar permisos que el creador no posee
    if permisos_deseados and isinstance(permisos_deseados, dict):
        from core.permissions import tiene_permiso
        for codename, activo in permisos_deseados.items():
            if activo and not tiene_permiso(creador, codename):
                raise PermissionDenied(
                    f"No puedes delegar el permiso '{codename}' porque no lo tienes concedido en tu cuenta."
                )

    return True


@transaction.atomic
def crear_usuario_jerarquico(
    creador: User,
    username: str,
    email: str,
    first_name: str,
    last_name: str,
    password: str,
    nivel_jerarquico: int,
    gerencia_id=None,
    seccion_id=None,
    puede_crear_usuarios: bool = False,
    permisos_personalizados: dict = None,
    grupos_ids: list = None,
    ip_origen: str = None
) -> User:
    """
    Crea un nuevo usuario en la jerarquía, valida facultades, asigna su perfil de seguridad
    y genera el registro de auditoría en ActivityLog.
    """
    username = (username or '').strip()
    if not username:
        raise ValidationError("El nombre de usuario (RUT o identificador) es obligatorio.")

    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError(f"Ya existe un usuario con el identificador '{username}'.")

    perfil_creador = obtener_perfil_seguridad(creador)

    # Si no se indicó gerencia y el creador tiene una fija, asignarla por defecto
    if not gerencia_id and not perfil_creador.es_superusuario_global and perfil_creador.gerencia_asignada_id:
        gerencia_id = perfil_creador.gerencia_asignada_id

    # Validar permisos y jerarquía
    validar_facultades_delegacion(
        creador=creador,
        target_nivel=nivel_jerarquico,
        target_gerencia_id=gerencia_id,
        permisos_deseados=permisos_personalizados
    )

    # Solo niveles < 4 pueden tener la facultad de crear usuarios delegados
    if int(nivel_jerarquico) >= UserSecurityProfile.NivelJerarquico.OPERATIVO:
        puede_crear_usuarios = False

    # Crear instancia de User
    nuevo_usuario = User(
        username=username,
        email=(email or '').strip(),
        first_name=(first_name or '').strip(),
        last_name=(last_name or '').strip(),
        is_active=True,
    )
    if password:
        nuevo_usuario.set_password(password)
    else:
        nuevo_usuario.set_unusable_password()
    nuevo_usuario.save()

    # Asignar grupos si se especificaron
    if grupos_ids:
        grupos = Group.objects.filter(id__in=grupos_ids)
        nuevo_usuario.groups.set(grupos)

    # Configurar UserSecurityProfile
    gerencia = GerenciaArea.objects.filter(id=gerencia_id).first() if gerencia_id else None
    seccion = Seccion.objects.filter(id=seccion_id).first() if seccion_id else None

    perfil = obtener_perfil_seguridad(nuevo_usuario)
    perfil.nivel_jerarquico = int(nivel_jerarquico)
    perfil.administrador_padre = creador
    perfil.gerencia_asignada = gerencia
    perfil.seccion_asignada = seccion
    perfil.puede_crear_usuarios = bool(puede_crear_usuarios)
    perfil.force_password_change = True

    if permisos_personalizados:
        perfil.usar_permisos_personalizados = True
        perfil.permisos_personalizados = permisos_personalizados
    perfil.save()
    nuevo_usuario.security_profile = perfil

    # Registro de Auditoría en ActivityLog
    try:
        actor_nombre = creador.get_full_name() or creador.username
        actor_rut = getattr(creador, 'username', '')
        gerencia_str = gerencia.nombre if gerencia else 'Transversal'
        nivel_str = perfil.get_nivel_jerarquico_display()

        ActivityLog.objects.create(
            user_rut=actor_rut,
            user_nombre=actor_nombre,
            action='CREATE',
            model_name='Usuario Jerárquico',
            object_repr=f"Usuario '{nuevo_usuario.username}' creado con rol {nivel_str} en {gerencia_str} (delegado por {creador.username})",
            timestamp=timezone.now(),
        )
    except Exception as e:
        logger.error(f"Error registrando auditoría de creación jerárquica: {e}", exc_info=True)

    return nuevo_usuario


@transaction.atomic
def actualizar_usuario_jerarquico(
    modificador: User,
    target_user: User,
    datos: dict
) -> User:
    """
    Actualiza datos, nivel, gerencia o estado de un usuario dentro de los límites jerárquicos permitidos.
    """
    perfil_mod = obtener_perfil_seguridad(modificador)
    perfil_target = obtener_perfil_seguridad(target_user)

    if not perfil_mod.puede_administrar_a(target_user):
        raise PermissionDenied("No tienes permisos jerárquicos u organizacionales para modificar a este usuario.")

    cambios = []

    # 1. Campos básicos de User
    if 'first_name' in datos and datos['first_name'] != target_user.first_name:
        cambios.append(f"Nombre: '{target_user.first_name}' -> '{datos['first_name']}'")
        target_user.first_name = datos['first_name']
    if 'last_name' in datos and datos['last_name'] != target_user.last_name:
        cambios.append(f"Apellido: '{target_user.last_name}' -> '{datos['last_name']}'")
        target_user.last_name = datos['last_name']
    if 'email' in datos and datos['email'] != target_user.email:
        cambios.append(f"Email: '{target_user.email}' -> '{datos['email']}'")
        target_user.email = datos['email']
    if 'is_active' in datos and datos['is_active'] != target_user.is_active:
        estado_str = "Activo" if datos['is_active'] else "Inactivo"
        cambios.append(f"Estado de cuenta: {estado_str}")
        target_user.is_active = bool(datos['is_active'])

    target_user.save()

    # 2. Nivel Jerárquico
    if 'nivel_jerarquico' in datos:
        nuevo_nivel = int(datos['nivel_jerarquico'])
        if nuevo_nivel != perfil_target.nivel_jerarquico:
            if not perfil_mod.puede_asignar_nivel(nuevo_nivel):
                raise PermissionDenied(f"No tienes rango para otorgar el nivel {nuevo_nivel}.")
            cambios.append(f"Nivel: {perfil_target.get_nivel_jerarquico_display()} -> {dict(UserSecurityProfile.NivelJerarquico.choices).get(nuevo_nivel)}")
            perfil_target.nivel_jerarquico = nuevo_nivel

    # 3. Facultad de crear usuarios
    if 'puede_crear_usuarios' in datos:
        nueva_facultad = bool(datos['puede_crear_usuarios'])
        if nueva_facultad != perfil_target.puede_crear_usuarios:
            if perfil_target.nivel_jerarquico >= UserSecurityProfile.NivelJerarquico.OPERATIVO and nueva_facultad:
                raise ValidationError("Un usuario operativo no puede tener facultades para delegar usuarios.")
            cambios.append(f"Capacidad de crear usuarios: {'Habilitada' if nueva_facultad else 'Deshabilitada'}")
            perfil_target.puede_crear_usuarios = nueva_facultad

    # 4. Asignación de Gerencia y Sección
    if 'gerencia_id' in datos and perfil_mod.es_superusuario_global:
        gerencia = GerenciaArea.objects.filter(id=datos['gerencia_id']).first() if datos['gerencia_id'] else None
        if gerencia != perfil_target.gerencia_asignada:
            cambios.append(f"Gerencia: {perfil_target.gerencia_asignada} -> {gerencia}")
            perfil_target.gerencia_asignada = gerencia

    if 'seccion_id' in datos:
        seccion = Seccion.objects.filter(id=datos['seccion_id']).first() if datos['seccion_id'] else None
        if seccion != perfil_target.seccion_asignada:
            cambios.append(f"Sección: {perfil_target.seccion_asignada} -> {seccion}")
            perfil_target.seccion_asignada = seccion

    perfil_target.save()

    # Registrar en ActivityLog
    if cambios:
        try:
            actor_nombre = modificador.get_full_name() or modificador.username
            actor_rut = getattr(modificador, 'username', '')
            ActivityLog.objects.create(
                user_rut=actor_rut,
                user_nombre=actor_nombre,
                action='UPDATE',
                model_name='Usuario Jerárquico',
                object_repr=f"Usuario '{target_user.username}' modificado por '{modificador.username}': {'; '.join(cambios)}",
                timestamp=timezone.now(),
            )
        except Exception as e:
            logger.error(f"Error registrando auditoría de modificación jerárquica: {e}", exc_info=True)

    return target_user


def serializar_nodo_usuario(user: User, usuario_consultor: User) -> dict:
    """
    Serializa los datos de un usuario para el nodo visual del árbol interactivo.
    """
    perfil = obtener_perfil_seguridad(user)
    perfil_consultor = obtener_perfil_seguridad(usuario_consultor)

    # Resolver datos desde Colaborador si existe
    colaborador = None
    try:
        from apps.administracion_finanzas.rrhh.models import Colaborador
        colaborador = Colaborador.objects.filter(rut__iexact=user.username).first()
    except Exception:
        pass

    nombre = user.get_full_name() or (colaborador.nombre_completo if colaborador else user.username)
    cargo = colaborador.cargo if colaborador else ('Superusuario Global' if perfil.es_superusuario_global else 'Colaborador')
    email = user.email or (colaborador.correo_institucional or colaborador.email if colaborador else '')

    gerencia_nom = perfil.gerencia_asignada.nombre if perfil.gerencia_asignada else (colaborador.area if colaborador else 'Transversal')
    seccion_nom = perfil.seccion_asignada.nombre if perfil.seccion_asignada else (colaborador.seccion if colaborador else '')

    return {
        'id': user.id,
        'username': user.username,
        'nombre': nombre,
        'cargo': cargo,
        'email': email,
        'is_active': user.is_active,
        'is_blocked': perfil.esta_bloqueado(),
        'minutos_bloqueo': perfil.minutos_restantes_bloqueo() if perfil.esta_bloqueado() else 0,
        'nivel': perfil.nivel_jerarquico,
        'nivel_display': perfil.get_nivel_jerarquico_display(),
        'gerencia_id': perfil.gerencia_asignada_id,
        'gerencia_nombre': gerencia_nom,
        'seccion_id': perfil.seccion_asignada_id,
        'seccion_nombre': seccion_nom,
        'puede_crear_usuarios': perfil.puede_crear_usuarios,
        'administrador_padre_id': perfil.administrador_padre_id,
        'administrador_padre_nombre': perfil.administrador_padre.get_full_name() or perfil.administrador_padre.username if perfil.administrador_padre else None,
        'can_admin': perfil_consultor.puede_administrar_a(user),
        'can_delegate_under': bool(perfil_consultor.es_superusuario_global or (perfil_consultor.puede_crear_usuarios and user == usuario_consultor)),
        'children': [],
    }


def construir_arbol_jerarquico(usuario_consultor: User, gerencia_id=None) -> list:
    """
    Construye el árbol jerárquico recursivo de usuarios.
    - Si el consultor es Superusuario Global (Nivel 0), puede visualizar toda la organización
      o filtrar por gerencia_id.
    - Si el consultor es un Administrador Gerencial o Jefatura, se ancla a su gerencia y a su
      árbol de subordinados.
    """
    perfil_consultor = obtener_perfil_seguridad(usuario_consultor)
    es_su = perfil_consultor.es_superusuario_global

    # Query base de usuarios
    users_qs = User.objects.all().select_related(
        'security_profile',
        'security_profile__gerencia_asignada',
        'security_profile__seccion_asignada',
        'security_profile__administrador_padre'
    ).order_by('security_profile__nivel_jerarquico', 'first_name', 'username')

    if not es_su:
        # Delimitar al ámbito del consultor
        if perfil_consultor.gerencia_asignada_id:
            users_qs = users_qs.filter(
                security_profile__gerencia_asignada_id=perfil_consultor.gerencia_asignada_id
            )
        else:
            # Si no tiene gerencia asignada pero no es SU, solo ve a sus dependientes
            users_qs = users_qs.filter(
                security_profile__administrador_padre=usuario_consultor
            )
    elif gerencia_id:
        users_qs = users_qs.filter(
            security_profile__gerencia_asignada_id=gerencia_id
        )

    # Serializar todos los nodos en memoria para armar el grafo
    nodos_por_id = {}
    usuarios_lista = list(users_qs)

    for u in usuarios_lista:
        nodos_por_id[u.id] = serializar_nodo_usuario(u, usuario_consultor)

    arbol = []
    for u in usuarios_lista:
        nodo = nodos_por_id[u.id]
        padre_id = nodo['administrador_padre_id']

        if padre_id and padre_id in nodos_por_id:
            nodos_por_id[padre_id]['children'].append(nodo)
        else:
            # Nodo raíz visible para este contexto
            arbol.append(nodo)

    return arbol
