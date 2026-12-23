"""
Context Processors globales para BOPS ERP.
Inyecta el contexto de Temporada activa y listado de temporadas para el ERP.
"""
from typing import Dict, Any
from django.utils import timezone


def contexto_temporada(request) -> Dict[str, Any]:
    """
    Inyecta la temporada activa seleccionada por el usuario en su sesión
    (o la temporada vigente por defecto si no ha seleccionado ninguna)
    y el listado de campañas disponibles para el selector global del header.
    """
    try:
        from apps.administracion_finanzas.personas.models import Temporada

        temporadas = list(Temporada.objects.all().order_by('-fecha_inicio', 'nombre'))
        session_val = request.session.get('temporada_activa_id')

        temporada_activa = None
        modo_todas = False

        if session_val == 'todas':
            modo_todas = True
            temporada_activa = None
        elif session_val:
            try:
                temp_id = int(session_val)
                temporada_activa = next((t for t in temporadas if t.id == temp_id), None)
            except (ValueError, TypeError):
                temporada_activa = None

        # Si no hay selección manual o la temporada guardada ya no existe
        if not modo_todas and temporada_activa is None and temporadas:
            # 1. Prioridad: Vigente por Defecto
            temporada_activa = next((t for t in temporadas if t.es_vigente_defecto), None)
            # 2. Prioridad: En Curso
            if not temporada_activa:
                temporada_activa = next((t for t in temporadas if t.estado == 'EN_CURSO'), None)
            # 3. Prioridad: La más reciente
            if not temporada_activa:
                temporada_activa = temporadas[0]

        return {
            'TEMPORADAS_DISPONIBLES': temporadas,
            'TEMPORADA_ACTIVA_GLOBAL': temporada_activa,
            'MODO_TODAS_TEMPORADAS': modo_todas,
            'SEMANA_ACTUAL_ISO': timezone.localdate().isocalendar()[1],
        }
    except Exception:
        # Fallback de seguridad ante migraciones o tablas pendientes
        return {
            'TEMPORADAS_DISPONIBLES': [],
            'TEMPORADA_ACTIVA_GLOBAL': None,
            'MODO_TODAS_TEMPORADAS': True,
            'SEMANA_ACTUAL_ISO': timezone.localdate().isocalendar()[1],
        }
