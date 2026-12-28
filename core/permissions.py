"""
Módulo de Gestión Centralizada de Permisos Granulares (BOPS ERP).

Define el catálogo universal de permisos divididos específicamente entre:
- VER (Visibilidad de módulos, submódulos y secciones sensibles)
- HACER (Acciones operativas: crear, modificar, finiquitar, bloquear, importar, exportar, etc.)

Provee utilidades para verificar permisos, resolver herencia por grupos y registrar auditoría.
"""

import logging
from django.contrib.auth.models import Group, User
from django.utils import timezone

logger = logging.getLogger(__name__)

# Catálogo exhaustivo de permisos del sistema
CATALOGO_PERMISOS = [
    # ── MÓDULO: DOTACIÓN ──────────────────────────────────────────
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'VER',
        'codename': 'dotacion.ver',
        'nombre': 'Ver Dotación y Fichas',
        'descripcion': 'Permite acceder al módulo de dotación y visualizar el listado general y fichas de colaboradores.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'VER',
        'codename': 'dotacion.ver_bloqueados',
        'nombre': 'Ver Lista de Prescindibles',
        'descripcion': 'Permite consultar el registro confidencial de personas prescindibles (no recontratables).',
        'grupos_default': ['RRHH_Dotacion', 'Ver_Lista_Bloqueados', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.crear',
        'nombre': 'Crear Colaboradores',
        'descripcion': 'Permite enrolar e ingresar manualmente nuevos colaboradores al sistema.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.editar',
        'nombre': 'Editar Colaboradores',
        'descripcion': 'Permite actualizar datos personales, contractuales y previsionales de colaboradores.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.finiquitar',
        'nombre': 'Finiquitar Contratos',
        'descripcion': 'Permite dar de baja o finiquitar contratos de forma individual o masiva.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.bloquear',
        'nombre': 'Bloquear / Desbloquear Personas',
        'descripcion': 'Permite bloquear colaboradores en la lista no recontratable o levantar bloqueos.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.cargar_fichas',
        'nombre': 'Carga Masiva de Fichas (Excel)',
        'descripcion': 'Permite procesar archivos Excel para actualización masiva de la dotación.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.exportar',
        'nombre': 'Exportar Dotación a Excel',
        'descripcion': 'Permite descargar la nómina completa de dotación en archivo Excel.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.subir_fotos',
        'nombre': 'Carga Masiva de Fotografías',
        'descripcion': 'Permite cargar empaques ZIP con fotografías para colaboradores.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },
    {
        'modulo': 'Dotación',
        'icono_modulo': 'fa-solid fa-users',
        'categoria': 'HACER',
        'codename': 'dotacion.configurar',
        'nombre': 'Configuración y Sincronización',
        'descripcion': 'Permite ajustar parámetros de configuración de dotación.',
        'grupos_default': ['RRHH_Dotacion', 'Administrador'],
    },

    # ── MÓDULO: OPERACIONES ───────────────────────────────────────
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-industry',
        'categoria': 'VER',
        'codename': 'operaciones.ver',
        'nombre': 'Ver Hub Gerencia de Operaciones',
        'descripcion': 'Permite ingresar al panel general de la Gerencia de Operaciones.',
        'grupos_default': ['Operaciones', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-calendar-days',
        'categoria': 'VER',
        'codename': 'temporadas.ver',
        'nombre': 'Ver Temporadas y Comparativos',
        'descripcion': 'Permite consultar el maestro de temporadas operativas, historial de aperturas y comparativos.',
        'grupos_default': ['Operaciones', 'Jefatura_Operaciones', 'Administrador', 'RRHH_Dotacion', 'Reclutamiento', 'GDO'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-calendar-days',
        'categoria': 'HACER',
        'codename': 'temporadas.gestionar',
        'nombre': 'Gestionar Apertura y Cierre de Temporadas',
        'descripcion': 'Permite abrir nuevas temporadas con herencia de contratos permanentes, clonar faenas y cerrar campañas.',
        'grupos_default': ['Operaciones', 'Jefatura_Operaciones', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-arrows-rotate',
        'categoria': 'VER',
        'codename': 'temporadas.cambiar_contexto',
        'nombre': 'Cambiar Temporada Activa en Sesión',
        'descripcion': 'Permite cambiar libremente el contexto de temporada desde el banner superior del ERP.',
        'grupos_default': [
            'Operaciones', 'Jefatura_Operaciones', 'Administrador',
            'RRHH_Dotacion', 'RRHH_Asistencia', 'Reclutamiento', 'RRHH_Reclutamiento',
            'Compras', 'Bodega', 'Packing', 'GDO', 'Configuración',
        ],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-map-pin',
        'categoria': 'VER',
        'codename': 'faenas.ver',
        'nombre': 'Ver Faenas y Cuadrillas',
        'descripcion': 'Permite consultar faenas de packing, cuadrillas y personal asignado.',
        'grupos_default': ['Operaciones', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-map-pin',
        'categoria': 'HACER',
        'codename': 'faenas.gestionar',
        'nombre': 'Gestionar Faenas y Cuadrillas',
        'descripcion': 'Permite crear/editar faenas, cuadrillas y asignar colaboradores.',
        'grupos_default': ['Operaciones', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-boxes-stacked',
        'categoria': 'VER',
        'codename': 'inventario.ver',
        'nombre': 'Ver Inventario, Kardex y EPP',
        'descripcion': 'Permite consultar bodegas, existencias, movimientos y entregas de EPP.',
        'grupos_default': ['Operaciones', 'Bodega', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-boxes-stacked',
        'categoria': 'HACER',
        'codename': 'inventario.gestionar',
        'nombre': 'Gestionar Bodegas y Movimientos',
        'descripcion': 'Permite crear bodegas, productos y registrar movimientos de inventario.',
        'grupos_default': ['Operaciones', 'Bodega', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-hard-hat',
        'categoria': 'HACER',
        'codename': 'inventario.entregar_epp',
        'nombre': 'Entregar EPP y Vestuario',
        'descripcion': 'Permite registrar entregas de EPP y ropa de trabajo contra RUT de colaborador.',
        'grupos_default': ['Operaciones', 'Bodega', 'Prevencion', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-cart-shopping',
        'categoria': 'VER',
        'codename': 'compras.ver',
        'nombre': 'Ver Compras y Proveedores',
        'descripcion': 'Permite consultar proveedores, requisiciones, órdenes de compra y recepciones.',
        'grupos_default': ['Operaciones', 'Compras', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-cart-shopping',
        'categoria': 'HACER',
        'codename': 'compras.gestionar',
        'nombre': 'Gestionar Compras y Recepciones',
        'descripcion': 'Permite crear proveedores, requisiciones, órdenes de compra y recepcionar en bodega.',
        'grupos_default': ['Operaciones', 'Compras', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-check-double',
        'categoria': 'HACER',
        'codename': 'compras.aprobar',
        'nombre': 'Aprobar Requisiciones de Compra',
        'descripcion': 'Permite aprobar o rechazar requisiciones internas de compra.',
        'grupos_default': ['Operaciones', 'Jefatura_Operaciones', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-box-open',
        'categoria': 'VER',
        'codename': 'produccion.ver',
        'nombre': 'Ver Producción Packing',
        'descripcion': 'Permite consultar líneas de packing, órdenes de trabajo y partes diarios.',
        'grupos_default': ['Operaciones', 'Packing', 'Administrador'],
    },
    {
        'modulo': 'Operaciones',
        'icono_modulo': 'fa-solid fa-box-open',
        'categoria': 'HACER',
        'codename': 'produccion.gestionar',
        'nombre': 'Gestionar Producción Packing',
        'descripcion': 'Permite programar OTs de packing, registrar partes diarios y consumos.',
        'grupos_default': ['Operaciones', 'Packing', 'Administrador'],
    },

    # ── MÓDULO: ASISTENCIA ────────────────────────────────────────
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-clock',
        'categoria': 'VER',
        'codename': 'asistencia.ver',
        'nombre': 'Ver Marcajes y Turnos',
        'descripcion': 'Permite ingresar al módulo de asistencia y consultar marcaciones diarias.',
        'grupos_default': ['RRHH_Asistencia', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-clock',
        'categoria': 'VER',
        'codename': 'asistencia.ver_reportes',
        'nombre': 'Ver Reportes y Horas Perdidas',
        'descripcion': 'Permite visualizar estadísticas de horas perdidas, ausentismo y atrasos.',
        'grupos_default': ['RRHH_Asistencia', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-clock',
        'categoria': 'HACER',
        'codename': 'asistencia.cargar',
        'nombre': 'Cargar Archivo de Asistencia',
        'descripcion': 'Permite subir y procesar el archivo Excel mensual de estadía/asistencia.',
        'grupos_default': ['RRHH_Asistencia', 'Administrador'],
    },
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-clock',
        'categoria': 'HACER',
        'codename': 'asistencia.exportar',
        'nombre': 'Exportar Asistencia a Excel',
        'descripcion': 'Permite descargar nóminas y reportes consolidados de asistencia en Excel.',
        'grupos_default': ['RRHH_Asistencia', 'Administrador'],
    },
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-file-signature',
        'categoria': 'VER',
        'codename': 'asistencia.permisos_ver',
        'nombre': 'Ver Permisos de Salida',
        'descripcion': 'Permite acceder al registro y catálogo de permisos de salida laborales (F-PERS-13).',
        'grupos_default': ['RRHH_Asistencia', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Asistencia',
        'icono_modulo': 'fa-solid fa-file-signature',
        'categoria': 'HACER',
        'codename': 'asistencia.permisos_gestionar',
        'nombre': 'Gestionar Permisos de Salida',
        'descripcion': 'Permite crear, autorizar, editar y anular permisos de salida laborales.',
        'grupos_default': ['RRHH_Asistencia', 'Administrador'],
    },

    # ── MÓDULO: RECLUTAMIENTO ─────────────────────────────────────
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'VER',
        'codename': 'reclutamiento.ver',
        'nombre': 'Ver Solicitudes y Vacantes',
        'descripcion': 'Permite acceder al panel de selección y revisar requerimientos de personal.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'VER',
        'codename': 'reclutamiento.ver_postulantes',
        'nombre': 'Ver Postulantes y CVs',
        'descripcion': 'Permite revisar expedientes de candidatos, postulaciones y antecedentes.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'VER',
        'codename': 'reclutamiento.ver_reportes',
        'nombre': 'Ver Reportes Históricos',
        'descripcion': 'Permite visualizar auditoría de cierres y KPIs de procesos de selección.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'HACER',
        'codename': 'reclutamiento.crear_solicitud',
        'nombre': 'Crear Solicitudes de Vacantes',
        'descripcion': 'Permite abrir nuevos requerimientos y procesos de selección en el sistema.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'HACER',
        'codename': 'reclutamiento.editar_solicitud',
        'nombre': 'Editar Solicitudes',
        'descripcion': 'Permite modificar cupos, condiciones y requisitos de requerimientos activos.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'HACER',
        'codename': 'reclutamiento.gestionar_etapas',
        'nombre': 'Gestionar Etapas de Selección',
        'descripcion': 'Permite avanzar, citar, evaluar y descartar postulantes en el embudo.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'HACER',
        'codename': 'reclutamiento.contratar',
        'nombre': 'Procesar Contratación',
        'descripcion': 'Permite formalizar la contratación y generar ficha de colaborador.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador'],
    },
    {
        'modulo': 'Reclutamiento',
        'icono_modulo': 'fa-solid fa-user-plus',
        'categoria': 'HACER',
        'codename': 'reclutamiento.exportar',
        'nombre': 'Exportar Reportes de Reclutamiento',
        'descripcion': 'Permite descargar nóminas y reportes históricos de reclutamiento a Excel.',
        'grupos_default': ['Reclutamiento', 'RRHH_Reclutamiento', 'Administrador'],
    },

    # ── MÓDULO: TRANSPORTE ────────────────────────────────────────
    {
        'modulo': 'Transporte',
        'icono_modulo': 'fa-solid fa-bus',
        'categoria': 'VER',
        'codename': 'transporte.ver',
        'nombre': 'Ver Recorridos y Buses',
        'descripcion': 'Permite consultar rutas, paradas, buses y capacidad disponible.',
        'grupos_default': ['Transporte', 'RRHH_Transporte', 'Guardias', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Transporte',
        'icono_modulo': 'fa-solid fa-bus',
        'categoria': 'VER',
        'codename': 'transporte.ver_pasajeros',
        'nombre': 'Ver Nómina de Pasajeros',
        'descripcion': 'Permite ver los colaboradores asignados a cada recorrido y parada.',
        'grupos_default': ['Transporte', 'RRHH_Transporte', 'Guardias', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Transporte',
        'icono_modulo': 'fa-solid fa-bus',
        'categoria': 'HACER',
        'codename': 'transporte.asignar_pasajeros',
        'nombre': 'Asignar Pasajeros a Buses',
        'descripcion': 'Permite registrar o modificar la asignación de colaboradores a recorridos.',
        'grupos_default': ['Transporte', 'RRHH_Transporte', 'Administrador'],
    },
    {
        'modulo': 'Transporte',
        'icono_modulo': 'fa-solid fa-bus',
        'categoria': 'HACER',
        'codename': 'transporte.crear_recorridos',
        'nombre': 'Crear y Modificar Rutas',
        'descripcion': 'Permite configurar nuevos recorridos, paradas y capacidades de buses.',
        'grupos_default': ['Transporte', 'RRHH_Transporte', 'Administrador'],
    },
    {
        'modulo': 'Transporte',
        'icono_modulo': 'fa-solid fa-bus',
        'categoria': 'HACER',
        'codename': 'transporte.exportar',
        'nombre': 'Exportar Transporte a Excel',
        'descripcion': 'Permite exportar listas de pasajeros por bus y recorridos.',
        'grupos_default': ['Transporte', 'RRHH_Transporte', 'Administrador'],
    },

    # ── MÓDULO: CASINO (RACIONES) ─────────────────────────────────
    {
        'modulo': 'Casino',
        'icono_modulo': 'fa-solid fa-utensils',
        'categoria': 'VER',
        'codename': 'casino.ver',
        'nombre': 'Ver Módulo de Casino',
        'descripcion': 'Permite acceder al panel de casino y consultar planillas de raciones de alimentación.',
        'grupos_default': ['Casino', 'RRHH_Casino', 'RRHH_Asistencia', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Casino',
        'icono_modulo': 'fa-solid fa-utensils',
        'categoria': 'HACER',
        'codename': 'casino.gestionar',
        'nombre': 'Gestionar Raciones de Casino',
        'descripcion': 'Permite cargar asistencia diaria, ajustar raciones por sección, editar contratistas y exportar a Excel.',
        'grupos_default': ['Casino', 'RRHH_Casino', 'RRHH_Asistencia', 'Administrador'],
    },

    # ── MÓDULO: ACCESOS (PORTERÍA) ────────────────────────────────
    {
        'modulo': 'Accesos',
        'icono_modulo': 'fa-solid fa-id-badge',
        'categoria': 'VER',
        'codename': 'accesos.ver',
        'nombre': 'Ver Control de Portería',
        'descripcion': 'Permite ver personas y contratistas actualmente presentes en planta.',
        'grupos_default': ['Guardias', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Accesos',
        'icono_modulo': 'fa-solid fa-id-badge',
        'categoria': 'VER',
        'codename': 'accesos.ver_historial',
        'nombre': 'Ver Historial de Accesos',
        'descripcion': 'Permite revisar ingresos y salidas anteriores registradas en portería.',
        'grupos_default': ['Guardias', 'Administrador', 'GDO'],
    },
    {
        'modulo': 'Accesos',
        'icono_modulo': 'fa-solid fa-id-badge',
        'categoria': 'HACER',
        'codename': 'accesos.registrar_ingreso',
        'nombre': 'Registrar Entrada de Visitas',
        'descripcion': 'Permite registrar el ingreso físico de visitas y cuadrillas de contratistas.',
        'grupos_default': ['Guardias', 'Administrador'],
    },
    {
        'modulo': 'Accesos',
        'icono_modulo': 'fa-solid fa-id-badge',
        'categoria': 'HACER',
        'codename': 'accesos.registrar_salida',
        'nombre': 'Registrar Salida de Visitas',
        'descripcion': 'Permite marcar la salida física de visitantes y contratistas.',
        'grupos_default': ['Guardias', 'Administrador'],
    },

    # ── MÓDULO: EVALUACIONES (GDO) ────────────────────────────────
    {
        'modulo': 'Evaluaciones',
        'icono_modulo': 'fa-solid fa-clipboard-check',
        'categoria': 'VER',
        'codename': 'evaluaciones.ver',
        'nombre': 'Ver Panel de Evaluaciones',
        'descripcion': 'Permite acceder a la administración de campañas de desempeño y clima.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Evaluaciones',
        'icono_modulo': 'fa-solid fa-clipboard-check',
        'categoria': 'VER',
        'codename': 'evaluaciones.ver_resultados',
        'nombre': 'Ver Resultados e Informes',
        'descripcion': 'Permite revisar puntajes, respuestas e informes consolidados de evaluación.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Evaluaciones',
        'icono_modulo': 'fa-solid fa-clipboard-check',
        'categoria': 'HACER',
        'codename': 'evaluaciones.gestionar_formularios',
        'nombre': 'Diseñar Formularios (Builder)',
        'descripcion': 'Permite crear y diseñar dimensiones, preguntas y plantillas de evaluación.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Evaluaciones',
        'icono_modulo': 'fa-solid fa-clipboard-check',
        'categoria': 'HACER',
        'codename': 'evaluaciones.gestionar_campanas',
        'nombre': 'Gestionar Campañas',
        'descripcion': 'Permite abrir, programar, cerrar y configurar campañas evaluativas.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Evaluaciones',
        'icono_modulo': 'fa-solid fa-clipboard-check',
        'categoria': 'HACER',
        'codename': 'evaluaciones.asignar',
        'nombre': 'Configurar Asignaciones',
        'descripcion': 'Permite emparejar evaluadores y evaluados para procesos de evaluación.',
        'grupos_default': ['Administrador', 'GDO'],
    },

    # ── MÓDULO: PROYECTOS Y GANTT (GDO) ───────────────────────────
    {
        'modulo': 'Proyectos y Cronogramas',
        'icono_modulo': 'fa-solid fa-chart-gantt',
        'categoria': 'VER',
        'codename': 'proyectos.ver',
        'nombre': 'Ver Proyectos y Cronogramas',
        'descripcion': 'Permite acceder a los tableros Kanban, Sprints y Cartas Gantt de proyectos.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Proyectos y Cronogramas',
        'icono_modulo': 'fa-solid fa-chart-gantt',
        'categoria': 'HACER',
        'codename': 'proyectos.administrar',
        'nombre': 'Administrar Proyectos y Sprints',
        'descripcion': 'Permite crear y configurar tableros, columnas, sprints y gestionar asignaciones.',
        'grupos_default': ['Administrador', 'GDO'],
    },

    # ── MÓDULO: AUDITORÍA Y SEGURIDAD ─────────────────────────────
    {
        'modulo': 'Auditoría',
        'icono_modulo': 'fa-solid fa-shield-halved',
        'categoria': 'VER',
        'codename': 'auditoria.ver',
        'nombre': 'Ver Registros de Auditoría',
        'descripcion': 'Permite consultar logs de navegación, conexiones e historial de base de datos.',
        'grupos_default': [],  # Exclusivo SU por defecto
    },
    {
        'modulo': 'Auditoría',
        'icono_modulo': 'fa-solid fa-shield-halved',
        'categoria': 'HACER',
        'codename': 'auditoria.administrar_permisos',
        'nombre': 'Administrar Usuarios y Permisos',
        'descripcion': 'Permite otorgar o revocar permisos específicos a usuarios del sistema.',
        'grupos_default': [],  # Exclusivo SU por defecto
    },
    {
        'modulo': 'Auditoría',
        'icono_modulo': 'fa-solid fa-shield-halved',
        'categoria': 'HACER',
        'codename': 'auditoria.cerrar_sesiones',
        'nombre': 'Cerrar Sesiones Activas (Pánico)',
        'descripcion': 'Permite forzar la expiración inmediata de todas las sesiones de usuarios.',
        'grupos_default': [],  # Exclusivo SU por defecto
    },

    # ── MÓDULO: CONFIGURACIÓN GLOBAL ──────────────────────────────
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-gear',
        'categoria': 'VER',
        'codename': 'configuracion.ver',
        'nombre': 'Acceso a Módulo de Configuración',
        'descripcion': 'Permite visualizar la sección de Configuración global en el menú del sistema.',
        'grupos_default': ['Configuración', 'Administrador'],
    },
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-shield-halved',
        'categoria': 'VER',
        'codename': 'configuracion.ver_auditoria',
        'nombre': 'Ver Auditoría SU',
        'descripcion': 'Permite consultar registros confidenciales de visitas, IPs, inicios de sesión y actividad de BD.',
        'grupos_default': [],  # Exclusivo SU y asignación personalizada
    },
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-user-shield',
        'categoria': 'HACER',
        'codename': 'configuracion.administrar_permisos',
        'nombre': 'Administrar Permisos de Usuario',
        'descripcion': 'Permite gestionar roles, grupos y permisos granulares de los colaboradores del sistema.',
        'grupos_default': [],  # Exclusivo SU y asignación personalizada
    },
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-sitemap',
        'categoria': 'VER',
        'codename': 'configuracion.ver_organizacion',
        'nombre': 'Ver y Gestionar Maestro Organizacional',
        'descripcion': 'Permite administrar el catálogo de cargos, gerencias, áreas, secciones, turnos y faenas.',
        'grupos_default': ['Configuración', 'Administrador', 'RRHH_Dotacion'],
    },
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-calendar-check',
        'categoria': 'VER',
        'codename': 'configuracion.ver_temporadas',
        'nombre': 'Ver y Gestionar Temporadas & KPIs',
        'descripcion': 'Permite acceder al panel unificado de campañas agrícolas, métricas, embudo y Ley 21.719.',
        'grupos_default': ['Configuración', 'Administrador', 'Reclutamiento'],
    },
    {
        'modulo': 'Configuración',
        'icono_modulo': 'fa-solid fa-wand-magic-sparkles',
        'categoria': 'VER',
        'codename': 'configuracion.ver_ornamentacion',
        'nombre': 'Gestionar Ornamentación y Temáticas',
        'descripcion': 'Permite configurar y alternar las temáticas estacionales y festividades del sistema.',
        'grupos_default': ['Configuración', 'Administrador'],
    },

    # ── MÓDULO: SERVICIOS EXTERNOS (CONTRATISTAS) ─────────────────
    {
        'modulo': 'Servicios Externos',
        'icono_modulo': 'fa-solid fa-building-shield',
        'categoria': 'VER',
        'codename': 'servicios_externos.ver',
        'nombre': 'Ver Módulo Servicios Externos',
        'descripcion': 'Permite acceder al panel de control y seguimiento de empresas contratistas.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Servicios Externos',
        'icono_modulo': 'fa-solid fa-building-shield',
        'categoria': 'HACER',
        'codename': 'servicios_externos.administrar_empresas',
        'nombre': 'Administrar Empresas y Nóminas',
        'descripcion': 'Permite crear empresas, asignar responsables y gestionar nóminas de trabajadores.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Servicios Externos',
        'icono_modulo': 'fa-solid fa-building-shield',
        'categoria': 'HACER',
        'codename': 'servicios_externos.configurar_plantillas',
        'nombre': 'Configurar Plantillas Documentales',
        'descripcion': 'Permite diseñar plantillas de documentos y configurar parámetros de lectura asistida.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Servicios Externos',
        'icono_modulo': 'fa-solid fa-building-shield',
        'categoria': 'HACER',
        'codename': 'servicios_externos.revisar_documentos',
        'nombre': 'Revisar y Dictaminar Documentos',
        'descripcion': 'Permite autorizar o rechazar manualmente documentación legal en revisión.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    {
        'modulo': 'Servicios Externos',
        'icono_modulo': 'fa-solid fa-building-shield',
        'categoria': 'VER',
        'codename': 'servicios_externos.portal_contratista',
        'nombre': 'Acceso a Portal Contratistas',
        'descripcion': 'Permite a las empresas externas gestionar su documentación y nómina en el portal.',
        'grupos_default': ['Contratistas'],
    },
    {
        'modulo': 'Comunicaciones',
        'icono_modulo': 'fa-solid fa-headset',
        'categoria': 'VER',
        'codename': 'comunicaciones.ver',
        'nombre': 'Ver Módulo de Comunicaciones',
        'descripcion': 'Permite acceder a la central de comunicaciones y consultar el historial.',
        'grupos_default': ['Administrador', 'GDO', 'RRHH_Dotacion'],
    },
    {
        'modulo': 'Comunicaciones',
        'icono_modulo': 'fa-solid fa-headset',
        'categoria': 'HACER',
        'codename': 'comunicaciones.enviar',
        'nombre': 'Despachar Comunicaciones',
        'descripcion': 'Permite realizar llamadas, emitir mensajes SMS y enviar correos.',
        'grupos_default': ['Administrador', 'GDO', 'RRHH_Dotacion'],
    },
    {
        'modulo': 'Comunicaciones',
        'icono_modulo': 'fa-solid fa-headset',
        'categoria': 'HACER',
        'codename': 'comunicaciones.administrar_plantillas',
        'nombre': 'Gestionar Plantillas de Comunicación',
        'descripcion': 'Permite crear y editar plantillas para SMS, correos y llamadas.',
        'grupos_default': ['Administrador', 'GDO'],
    },
    # ── MÓDULO: SOLICITUDES Y CHAT CORPORATIVO ────────────────────
    {
        'modulo': 'Solicitudes y Chat',
        'icono_modulo': 'fa-solid fa-comments',
        'categoria': 'HACER',
        'codename': 'solicitudes.gestionar_area',
        'nombre': 'Gestionar Solicitudes de su Área',
        'descripcion': 'Permite tomar, asignar y reasignar solicitudes de tareas dirigidas a su gerencia o sección.',
        'grupos_default': ['Administrador', 'GDO', 'Jefatura_Operaciones', 'RRHH_Dotacion'],
    },
    {
        'modulo': 'Solicitudes y Chat',
        'icono_modulo': 'fa-solid fa-comments',
        'categoria': 'HACER',
        'codename': 'solicitudes.administrar_todas',
        'nombre': 'Administrar Todas las Solicitudes',
        'descripcion': 'Permite supervisar y reasignar solicitudes de tareas de cualquier gerencia o área.',
        'grupos_default': ['Administrador'],
    },
    {
        'modulo': 'Solicitudes y Chat',
        'icono_modulo': 'fa-solid fa-comments',
        'categoria': 'HACER',
        'codename': 'chat.crear_grupos',
        'nombre': 'Crear Canales Grupales de Chat',
        'descripcion': 'Permite crear y administrar canales grupales en el Chat Corporativo BOPS.',
        'grupos_default': ['Administrador', 'GDO', 'Jefatura_Operaciones', 'RRHH_Dotacion'],
    },
]

# Diccionario indexado por codename para búsqueda rápida O(1)
MAPA_CATALOGO_PERMISOS = {p['codename']: p for p in CATALOGO_PERMISOS}


def obtener_info_permiso(codename: str) -> dict:
    """Retorna los metadatos de un permiso por su código identificador."""
    return MAPA_CATALOGO_PERMISOS.get(codename)


def tiene_permiso(user, codename: str) -> bool:
    """
    Determina si un usuario tiene autorización para un permiso granular específico.
    
    Reglas de resolución:
    1. Superusuario: Acceso total incondicional (True).
    2. Usuario no autenticado o inactivo: Denegado (False).
    3. Si el usuario tiene activo 'usar_permisos_personalizados' en su perfil:
       Se evalúa estrictamente el valor del codename en su diccionario 'permisos_personalizados'.
    4. Si opera en Modo Estándar:
       Hereda permisos según los Grupos asignados al usuario en Django.
    """
    if not user or not user.is_authenticated:
        return False

    if getattr(user, 'is_superuser', False):
        return True

    if not getattr(user, 'is_active', True):
        return False

    # 1. Verificar si el usuario tiene configuración personalizada activa
    perfil = getattr(user, 'security_profile', None)
    if perfil and getattr(perfil, 'usar_permisos_personalizados', False):
        permisos_dict = getattr(perfil, 'permisos_personalizados', {}) or {}
        if codename in permisos_dict:
            return bool(permisos_dict[codename])
        # Si el permiso no está explícito en su diccionario personalizado, denegado por seguridad
        return False

    # 2. Resolución en Modo Estándar por Grupos
    info_permiso = obtener_info_permiso(codename)
    if not info_permiso:
        # Si el permiso no existe en el catálogo, denegado
        return False

    grupos_default = info_permiso.get('grupos_default', [])
    if not grupos_default:
        # Permisos exclusivos de Superusuario (ej. auditoría)
        return False

    user_groups = set(user.groups.values_list('name', flat=True))
    if 'Administrador' in user_groups:
        return True

    for g_def in grupos_default:
        if g_def in user_groups:
            return True

    # Considerar paraguas GDO para módulos compatibles
    if 'GDO' in user_groups and any(g in ['RRHH_Dotacion', 'RRHH_Asistencia', 'Reclutamiento', 'Transporte', 'Guardias', 'Casino', 'RRHH_Casino'] for g in grupos_default):
        return True

    return False


def obtener_permisos_usuario(user) -> dict:
    """
    Construye el mapa completo de permisos para un usuario, detallando:
    - activo: bool (si el permiso está concedido)
    - origen: 'SUPERUSUARIO' | 'PERSONALIZADO' | 'GRUPO' | 'DENEGADO'
    - grupos_asociados: lista de grupos que concederían el permiso
    """
    es_su = getattr(user, 'is_superuser', False)
    perfil = getattr(user, 'security_profile', None)
    usa_personalizados = bool(perfil and getattr(perfil, 'usar_permisos_personalizados', False))
    permisos_dict = (getattr(perfil, 'permisos_personalizados', {}) or {}) if perfil else {}

    user_groups = set(user.groups.values_list('name', flat=True)) if user and user.is_authenticated else set()

    resultado = {}
    for p in CATALOGO_PERMISOS:
        codename = p['codename']
        grupos_default = p.get('grupos_default', [])

        if es_su:
            activo = True
            origen = 'SUPERUSUARIO'
        elif usa_personalizados:
            activo = bool(permisos_dict.get(codename, False))
            origen = 'PERSONALIZADO'
        else:
            # Modo grupo
            tiene_por_grupo = 'Administrador' in user_groups or any(g in user_groups for g in grupos_default)
            if not tiene_por_grupo and 'GDO' in user_groups and any(g in ['RRHH_Dotacion', 'RRHH_Asistencia', 'Reclutamiento', 'Transporte', 'Guardias', 'Casino', 'RRHH_Casino'] for g in grupos_default):
                tiene_por_grupo = True
            activo = tiene_por_grupo
            origen = 'GRUPO' if tiene_por_grupo else 'DENEGADO'

        resultado[codename] = {
            'codename': codename,
            'nombre': p['nombre'],
            'modulo': p['modulo'],
            'categoria': p['categoria'],
            'descripcion': p['descripcion'],
            'activo': activo,
            'origen': origen,
        }

    return resultado


def obtener_matriz_permisos_organizada(user=None) -> list:
    """
    Retorna la estructura de permisos organizada jerárquicamente por Módulo
    y dividida en 'VER' y 'HACER', con el estado activo de cada permiso si se entrega un usuario.
    """
    permisos_usuario = obtener_permisos_usuario(user) if user else {}

    modulos_dict = {}
    for p in CATALOGO_PERMISOS:
        mod_nombre = p['modulo']
        if mod_nombre not in modulos_dict:
            modulos_dict[mod_nombre] = {
                'modulo': mod_nombre,
                'icono': p.get('icono_modulo', 'fa-solid fa-cube'),
                'ver': [],
                'hacer': [],
            }

        item = dict(p)
        if user:
            item_info = permisos_usuario.get(p['codename'], {})
            item['activo'] = item_info.get('activo', False)
            item['origen'] = item_info.get('origen', 'DENEGADO')
        else:
            item['activo'] = False
            item['origen'] = 'DENEGADO'

        if p['categoria'] == 'VER':
            modulos_dict[mod_nombre]['ver'].append(item)
        else:
            modulos_dict[mod_nombre]['hacer'].append(item)

    return list(modulos_dict.values())


def actualizar_permisos_usuario(user, usar_personalizados: bool, permisos_nuevos: dict, actor=None) -> tuple:
    """
    Guarda la configuración de permisos de un usuario y registra una entrada en ActivityLog.
    """
    from core.models import UserSecurityProfile, ActivityLog

    perfil, _ = UserSecurityProfile.objects.get_or_create(user=user)
    perfil.usar_permisos_personalizados = bool(usar_personalizados)

    if usar_personalizados:
        # Asegurar que solo se guarden codenames válidos en formato boolean
        sanitizados = {}
        for p in CATALOGO_PERMISOS:
            c = p['codename']
            sanitizados[c] = bool(permisos_nuevos.get(c, False))
        perfil.permisos_personalizados = sanitizados
    else:
        # En modo estándar, se conserva el diccionario como respaldo pero se desactiva
        if permisos_nuevos:
            perfil.permisos_personalizados = permisos_nuevos

    perfil.save()
    setattr(user, 'security_profile', perfil)

    # Registro de Auditoría en ActivityLog
    try:
        actor_nombre = actor.get_full_name() or actor.username if actor else 'Sistema'
        actor_rut = getattr(actor, 'username', '') if actor else ''
        modo_str = 'Personalizado Granular' if usar_personalizados else 'Estándar por Roles/Grupos'

        permisos_activos_cnt = sum(1 for v in (perfil.permisos_personalizados or {}).values() if v) if usar_personalizados else len(CATALOGO_PERMISOS)

        ActivityLog.objects.create(
            user_rut=actor_rut,
            user_nombre=actor_nombre,
            action='UPDATE',
            model_name='Permisos de Usuario',
            object_repr=f"Permisos de '{user.username}' actualizados a Modo {modo_str} ({permisos_activos_cnt} permisos)",
            timestamp=timezone.now(),
        )
    except Exception as e:
        logger.error(f"Error registrando auditoría de actualización de permisos: {e}", exc_info=True)

    return True, "Permisos guardados correctamente."
