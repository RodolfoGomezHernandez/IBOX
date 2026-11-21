import logging
import uuid
from django.db import transaction
from django.db.models.signals import post_delete, post_init, post_save
from django.dispatch import receiver
from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.rrhh.rut import formatear_rut, rut_variantes
from apps.administracion_finanzas.personas.models import Candidato, SolicitudDotacion

logger = logging.getLogger(__name__)

_SIN_CARGAR = object()
_CAMPOS_ASISTENCIA_FACIAL = (
    'confirmo_asistencia',
    'estado',
    'solicitud_asociada_id',
    'foto_selfie',
    'foto_reconocimiento_facial',
)


def _snapshot_facial_candidato(instance):
    """Lee campos relevantes de asistencia facial desde __dict__ sin disparar consultas diferidas."""
    snap = {}
    for campo in _CAMPOS_ASISTENCIA_FACIAL:
        val = instance.__dict__.get(campo, _SIN_CARGAR)
        if val is not _SIN_CARGAR and campo in ('foto_selfie', 'foto_reconocimiento_facial'):
            val = str(getattr(val, 'name', val) or '')
        snap[campo] = val
    return snap


def _actualizar_cache_candidato_despues_de_commit(candidato_id=None, rut=None):
    def tarea():
        try:
            from apps.administracion_finanzas.personas.asistencia_facial import actualizar_candidato_en_cache
            actualizar_candidato_en_cache(candidato_id=candidato_id, rut=rut)
        except Exception as e:
            logger.warning('No se pudo actualizar caché facial de postulante (id=%s, rut=%s): %s', candidato_id, rut, e)
    transaction.on_commit(tarea)


@receiver(post_init, sender=Candidato, dispatch_uid='facial_snapshot_original_candidato')
def recordar_estado_facial_candidato(sender, instance, **kwargs):
    instance._facial_snapshot_original = _snapshot_facial_candidato(instance)


@receiver(post_save, sender=Candidato, dispatch_uid='facial_actualizar_candidato')
def actualizar_cache_si_cambio_candidato(sender, instance, created, **kwargs):
    original = getattr(instance, '_facial_snapshot_original', None) or {}
    actual = _snapshot_facial_candidato(instance)

    if created:
        cambio = bool(actual.get('confirmo_asistencia') is True)
    else:
        cambio = any(
            actual.get(c) is not _SIN_CARGAR
            and original.get(c) is not _SIN_CARGAR
            and actual.get(c) != original.get(c)
            for c in _CAMPOS_ASISTENCIA_FACIAL
        )

    if cambio:
        _actualizar_cache_candidato_despues_de_commit(candidato_id=instance.pk, rut=instance.rut)
    instance._facial_snapshot_original = actual


@receiver(post_delete, sender=Candidato, dispatch_uid='facial_retirar_candidato')
def retirar_candidato_de_cache(sender, instance, **kwargs):
    if instance.rut:
        _actualizar_cache_candidato_despues_de_commit(rut=instance.rut)


@receiver(post_init, sender=SolicitudDotacion, dispatch_uid='facial_estado_original_solicitud')
def recordar_estado_solicitud_facial(sender, instance, **kwargs):
    instance._estado_facial_original = instance.__dict__.get('estado', _SIN_CARGAR)


@receiver(post_save, sender=SolicitudDotacion, dispatch_uid='facial_sincronizar_solicitud')
def sincronizar_cache_si_cambio_estado_solicitud(sender, instance, created, **kwargs):
    original = getattr(instance, '_estado_facial_original', _SIN_CARGAR)
    actual = instance.__dict__.get('estado', _SIN_CARGAR)
    if not created and original is not _SIN_CARGAR and actual is not _SIN_CARGAR and original != actual:
        def tarea():
            try:
                from apps.administracion_finanzas.personas.asistencia_facial import lanzar_sincronizacion_asincrona
                lanzar_sincronizacion_asincrona()
            except Exception as e:
                logger.warning('No se pudo disparar sincronización de postulantes: %s', e)
        transaction.on_commit(tarea)
    instance._estado_facial_original = actual


def _sincronizar_participacion_finiquito(candidato, colaborador):
    if colaborador.temporada and candidato:
        from apps.administracion_finanzas.personas.models import ParticipacionTemporada
        part = ParticipacionTemporada.objects.filter(candidato=candidato, temporada=colaborador.temporada).first()
        if part:
            part.estado_proceso = 'FINIQUITADO'
            if colaborador.fecha_termino_contrato:
                part.fecha_termino = colaborador.fecha_termino_contrato
            part.save(update_fields=['estado_proceso', 'fecha_termino'])


@receiver(post_save, sender=Colaborador)
def retornar_candidato_a_base_general_al_finiquitar(sender, instance, **kwargs):
    """
    Al finiquitar a un colaborador en Dotación, la ficha NO pasa automáticamente a la
    Base General. La persona queda en Dotación como FINIQUITADO únicamente.
    Solo si manifiesta su intención de trabajar una nueva temporada (inscribiéndose vía
    portal web, control de acceso u otro canal de reclutamiento) ingresará a la Base General
    como Ex Colaborador.

    Aquí únicamente se sincroniza el término de contrato en su ParticipacionTemporada
    (si existía ficha/participación previa) para reflejar la fecha y estado en los KPIs
    de la temporada que concluye.
    """
    if instance.estado != Colaborador.Estado.FINIQUITADO:
        return

    variantes = list(rut_variantes(instance.rut))
    ficha = Candidato.objects.filter(rut__in=variantes).order_by('-fecha_postulacion', '-id').first()
    if ficha:
        _sincronizar_participacion_finiquito(ficha, instance)
        logger.info("Finiquito sincronizado en participación para RUT %s (permanece solo en Dotación).", instance.rut)
    return


@receiver(post_save, sender=Colaborador)
def sincronizar_bloqueo_colaborador_en_candidatos(sender, instance, **kwargs):
    """
    Si un colaborador se bloquea o desbloquea, sincroniza el estado recomendable
    en todas sus fichas de postulante en Reclutamiento.
    """
    variantes = list(rut_variantes(instance.rut))
    if instance.esta_bloqueado:
        Candidato.objects.filter(rut__in=variantes).update(
            recomendable=False,
            motivo_bloqueo=instance.motivo_bloqueo or 'Bloqueado en Dotación'
        )
        logger.info("Bloqueo sincronizado a candidatos para RUT %s.", instance.rut)
    else:
        # Solo volver a recomendable si no está en PersonaBloqueada activa
        from apps.administracion_finanzas.rrhh.models import PersonaBloqueada
        en_lista_negra = PersonaBloqueada.objects.filter(rut__in=variantes, activo=True).exists()
        if not en_lista_negra:
            Candidato.objects.filter(rut__in=variantes, recomendable=False).update(
                recomendable=True,
                motivo_bloqueo=''
            )
            logger.info("Desbloqueo sincronizado a candidatos para RUT %s.", instance.rut)


try:
    from apps.administracion_finanzas.rrhh.models import PersonaBloqueada

    @receiver(post_save, sender=PersonaBloqueada)
    def sincronizar_persona_bloqueada_en_candidatos(sender, instance, **kwargs):
        """
        Sincroniza la lista negra de PersonaBloqueada con las fichas de Reclutamiento.
        """
        variantes = list(rut_variantes(instance.rut))
        if instance.activo:
            Candidato.objects.filter(rut__in=variantes).update(
                recomendable=False,
                motivo_bloqueo=instance.motivo or 'Bloqueado en Lista Negra',
                responsable_bloqueo=instance.responsable_solicitud or '',
                estado_ficha='BLOQUEADO'
            )
            logger.info("Bloqueo de lista negra sincronizado a candidatos para RUT %s.", instance.rut)
        else:
            colab = Colaborador.objects.filter(rut__in=variantes).first()
            if not (colab and colab.esta_bloqueado):
                Candidato.objects.filter(rut__in=variantes, recomendable=False).update(
                    recomendable=True,
                    motivo_bloqueo='',
                    responsable_bloqueo=''
                )
                logger.info("Desbloqueo de lista negra sincronizado a candidatos para RUT %s.", instance.rut)
except Exception:
    pass
