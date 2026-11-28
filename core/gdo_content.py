from django.urls import reverse

GDO_GROUPS = {'GDO', 'Administrador'}

GDO_RESOURCE_DEFS = [
    {
        'label': 'Dotacion',
        'description': 'Analisis de dotacion, mantenedor de colaboradores y control de bloqueados.',
        'url_name': 'dotacion_index',
        'icon': 'fa-users',
    },
    {
        'label': 'Asistencia',
        'description': 'Revision de anomalias, turnos y seguimiento diario de marcajes.',
        'url_name': 'asistencia_index',
        'icon': 'fa-clock',
    },
    {
        'label': 'Accesos',
        'description': 'Control de visitas, porteria y registros de entrada y salida.',
        'url_name': 'accesos_control',
        'icon': 'fa-door-open',
    },
    {
        'label': 'Transporte',
        'description': 'Operacion de flota, rutas y tablero administrativo de transporte.',
        'url_name': 'transporte_home',
        'icon': 'fa-bus',
    },
    {
        'label': 'Solicitudes de reclutamiento',
        'description': 'Puente entre necesidad de dotacion y apertura de nuevas vacantes.',
        'url_name': 'crear_solicitud',
        'icon': 'fa-user-plus',
    },
    {
        'label': 'Proyectos y Cronogramas',
        'description': 'Gestión ágil de proyectos, tableros Kanban, sprints Scrum y cartas Gantt.',
        'url_name': 'proyectos:tableros_list',
        'icon': 'fa-chart-gantt',
    },
]

GDO_WORKSTREAMS = [
    {
        'title': 'Gobierno del maestro de personas',
        'description': 'Control de altas, bloqueos, consistencia del rut y trazabilidad de cambios.',
    },
    {
        'title': 'Seguimiento de asistencia y turnos',
        'description': 'Monitoreo de anomalias, reglas operativas y alertas para la gestion diaria.',
    },
    {
        'title': 'Vinculo entre dotacion y reclutamiento',
        'description': 'Uso del hub GDO para conectar necesidades de dotacion con solicitudes futuras.',
    },
]


def build_gdo_resources():
    return [
        {
            **item,
            'url': reverse(item['url_name']),
        }
        for item in GDO_RESOURCE_DEFS
    ]
