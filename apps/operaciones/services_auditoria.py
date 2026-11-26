import logging

from django.utils import timezone

logger = logging.getLogger(__name__)


def registrar_auditoria_operaciones(usuario, action: str, model_name: str, object_id, object_repr: str) -> None:
    """Registra eventos operativos críticos en ActivityLog de forma centralizada."""
    from core.models import ActivityLog

    try:
        user_nombre = (usuario.get_full_name() or usuario.username) if usuario and getattr(usuario, 'is_authenticated', False) else 'Sistema'
        user_rut = getattr(usuario, 'username', '') if usuario and getattr(usuario, 'is_authenticated', False) else ''
        ActivityLog.objects.create(
            user=usuario if usuario and getattr(usuario, 'is_authenticated', False) else None,
            user_rut=user_rut,
            user_nombre=user_nombre,
            action=action,
            model_name=model_name,
            object_id=str(object_id) if object_id is not None else None,
            object_repr=str(object_repr)[:255],
            timestamp=timezone.now(),
        )
    except Exception as exc:
        logger.warning("No se pudo registrar auditoría operativa (%s): %s", model_name, exc)
