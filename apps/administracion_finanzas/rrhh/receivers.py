"""
Internal receivers for dotacion.
External apps should connect their own receivers in their own apps.py.
"""

import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from .access_accounts import sync_access_user_for_colaborador
from .models import Colaborador
from .signals import (
    colaborador_bloqueado,
    colaborador_desbloqueado,
    colaborador_finiquitado,
)

logger = logging.getLogger(__name__)


@receiver(colaborador_bloqueado)
def log_bloqueo(sender, colaborador, motivo, cambiado_por, **kwargs):
    """
    Internal receiver extension point.
    Example: email notification, Slack notification, etc.
    """
    pass


@receiver(colaborador_desbloqueado)
def log_desbloqueo(sender, colaborador, motivo, cambiado_por, **kwargs):
    pass


@receiver(colaborador_finiquitado)
def log_finiquito(sender, colaborador, motivo, cambiado_por, **kwargs):
    pass


@receiver(post_save, sender=Colaborador)
def sync_colaborador_access_user(sender, instance, raw=False, **kwargs):
    if raw or getattr(instance, '_skip_sync', False):
        return
    try:
        sync_access_user_for_colaborador(instance)
    except Exception:
        logger.exception('No se pudo sincronizar la cuenta de acceso para colaborador rut=%s', instance.rut)
