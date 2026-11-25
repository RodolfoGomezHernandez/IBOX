from .cierre_views import asistencia_cierre_exportar_csv, asistencia_cierre_mensual
from .incidencias_views import asistencia_incidencias
from .marcajes_views import (
    asistencia_biometria_local,
    asistencia_index,
)

__all__ = [
    'asistencia_index',
    'asistencia_biometria_local',
    'asistencia_incidencias',
    'asistencia_cierre_mensual',
    'asistencia_cierre_exportar_csv',
]
