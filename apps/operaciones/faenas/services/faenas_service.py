from functools import lru_cache

from django.db import models, transaction

from apps.administracion_finanzas.rrhh.models import normalizar_texto_match
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones


@lru_cache(maxsize=1024)
def resolver_faena_estandar(nombre, temporada_id=None):
    """Resuelve una Faena activa por nombre normalizado o código, opcionalmente acotada a temporada."""
    from apps.operaciones.faenas.models import Faena

    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    qs = Faena.objects.filter(models.Q(nombre_normalizado=norm) | models.Q(codigo__iexact=norm), activo=True)
    if temporada_id:
        qs = qs.filter(temporada_id=temporada_id)
    return qs.first()


@transaction.atomic
def asignar_colaborador_a_cuadrilla(cuadrilla, colaborador, rol_en_cuadrilla, fecha_inicio, usuario=None, observacion=''):
    """Asigna un colaborador vigente a una cuadrilla y sincroniza su faena operativa en RRHH."""
    from apps.operaciones.faenas.models import AsignacionCuadrilla

    AsignacionCuadrilla.objects.filter(colaborador=colaborador, activo=True).update(
        activo=False,
        fecha_fin=fecha_inicio,
    )
    asignacion = AsignacionCuadrilla.objects.create(
        cuadrilla=cuadrilla,
        colaborador=colaborador,
        rol_en_cuadrilla=rol_en_cuadrilla,
        fecha_inicio=fecha_inicio,
        activo=True,
        observacion=observacion or '',
    )
    if colaborador.faena_id != cuadrilla.faena_id:
        colaborador.faena = cuadrilla.faena
        colaborador.save(update_fields=['faena', 'updated_at'])

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='AsignacionCuadrilla',
        object_id=asignacion.pk,
        object_repr=f'{colaborador.rut} asignado a {cuadrilla.nombre} ({cuadrilla.faena.nombre})',
    )
    return asignacion


@transaction.atomic
def desasignar_colaborador_cuadrilla(asignacion, fecha_fin, usuario=None):
    """Finaliza la asignación activa de un colaborador en una cuadrilla."""
    asignacion.activo = False
    asignacion.fecha_fin = fecha_fin
    asignacion.save(update_fields=['activo', 'fecha_fin'])
    registrar_auditoria_operaciones(
        usuario=usuario,
        action='UPDATE',
        model_name='AsignacionCuadrilla',
        object_id=asignacion.pk,
        object_repr=f'{asignacion.colaborador.rut} desasignado de {asignacion.cuadrilla.nombre}',
    )
    return asignacion
