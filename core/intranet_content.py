from django.urls import reverse

GDO_GROUPS = {'GDO', 'Administrador'}
CONTENT_EDITOR_GROUPS = {'GDO', 'Administrador'}

ORG_FOCUS_ITEMS = [
    'Centralizar informacion corporativa para toda Aurora en un punto comun.',
    'Mantener los procesos especializados de GDO separados del resto de la intranet.',
    'Permitir que los contenidos se editen sin exponer herramientas operativas a toda la organizacion.',
]

INSTITUTIONAL_PILLARS = [
    {
        'eyebrow': 'Mision',
        'title': 'Agregamos valor con procesos operacionales y comerciales de excelencia.',
        'description': (
            'Agregamos valor realizando procesos operacionales y comerciales de excelencia, '
            'entregando a nuestros clientes y productores un servicio extraordinario.'
        ),
        'icon': 'fa-bullseye',
        'tags': ['Valor', 'Excelencia', 'Servicio'],
    },
    {
        'eyebrow': 'Vision',
        'title': 'Ser el socio preferido de los productores para potenciar su produccion y exportacion.',
        'description': (
            'Queremos ser la opcion preferida de los productores para sus productos y servicios '
            'de produccion y exportacion, construyendo una relacion cercana y de confianza.'
        ),
        'icon': 'fa-eye',
        'tags': ['Confianza', 'Cercania', 'Proyeccion'],
    },
    {
        'eyebrow': 'Compromiso',
        'title': 'Hacemos propios los objetivos organizacionales.',
        'description': (
            'Reconocemos como propios los objetivos organizacionales, involucrandonos y '
            'sacando lo mejor de cada uno para lograrlos.'
        ),
        'icon': 'fa-handshake-angle',
        'tags': ['Involucramiento', 'Equipo', 'Resultados'],
    },
    {
        'eyebrow': 'Servicio',
        'title': 'Ponemos atencion real en cada necesidad.',
        'description': (
            'Brindamos especial atencion a las necesidades e intereses de los productores y clientes.'
        ),
        'icon': 'fa-heart',
        'tags': ['Cuidado', 'Escucha', 'Cercania'],
    },
    {
        'eyebrow': 'Calidad',
        'title': 'Protegemos el cuidado e inocuidad de la fruta.',
        'description': (
            'Aseguramos el cuidado e inocuidad de la fruta durante todo el proceso.'
        ),
        'icon': 'fa-shield-heart',
        'tags': ['Inocuidad', 'Cuidado', 'Proceso'],
    },
    {
        'eyebrow': 'Excelencia',
        'title': 'Cumplimos los objetivos con calidad y consistencia.',
        'description': (
            'Trabajamos para cumplir con calidad cada objetivo y cada meta.'
        ),
        'icon': 'fa-award',
        'tags': ['Metas', 'Calidad', 'Cumplimiento'],
    },
]

RESOURCE_CATEGORY_META = {
    'POLITICA': {
        'title': 'Politicas y procedimientos',
        'icon': 'fa-book-open',
    },
    'BENEFICIO': {
        'title': 'Beneficios y bienestar',
        'icon': 'fa-heart',
    },
    'ORGANIGRAMA': {
        'title': 'Organigrama y estructura',
        'icon': 'fa-sitemap',
    },
    'FORMULARIO': {
        'title': 'Formularios y solicitudes',
        'icon': 'fa-clipboard-list',
    },
    'ENLACE': {
        'title': 'Enlaces utiles',
        'icon': 'fa-link',
    },
}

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
        'label': 'Evaluaciones',
        'description': 'Configurar campañas, formularios y ver métricas de resultados.',
        'url_name': 'evaluation_form_list',
        'icon': 'fa-clipboard-question',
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
