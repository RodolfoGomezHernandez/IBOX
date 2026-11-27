# Documentación Técnica: Gerencia de Administración y Finanzas (Personas, Dotación y Asistencia) — Nimbus ERP

## 1. Arquitectura de Dominio y Flujo de Datos

```mermaid
flowchart TD
    TEMP["Temporada (reclutamiento.Temporada)"]
    SOL["SolicitudSeccion / SolicitudDotacion (reclutamiento)"]
    CAND["Candidato y ParticipacionTemporada (reclutamiento)"]
    COL["Colaborador (dotacion.Colaborador)"]
    MAESTRO["Maestro Organizacional (GerenciaArea, Seccion, CargoEstandar, Turno, CentroCosto)"]
    BLQ["PersonaBloqueada (dotacion.PersonaBloqueada)"]
    HIST["HistorialEstado y ModificacionLaboral (dotacion)"]
    ASI["MarcajeAsistencia, IncidenciaAsistencia, CierreMensual (asistencia)"]

    TEMP --> SOL
    TEMP --> COL
    MAESTRO --> COL
    SOL --> CAND
    CAND -->|"Contratación en servicios.py"| COL
    BLQ <-->|"Sincronización por RUT"| COL
    BLQ <-->|"Validación preventiva"| CAND
    COL --> HIST
    COL --> ASI
```

---

## 2. Modelos Principales

### 2.1 Dotación y Maestro Organizacional (`apps/administracion_finanzas/rrhh/models.py`)
- **Catálogos Base:** `GerenciaArea`, `Seccion` (FK `gerencia`), `CargoEstandar` (FK `seccion`), `Turno`, `CentroCosto`, `TipoContrato`, `Region`, `Ciudad` (FK `region`), `Comuna` (FK `ciudad`), `Sector` (FK `comuna`), `TallaRopa`, `SemillaCatalogo` (`CLAVES_SEMILLA_BASE`), `CargoPendienteHomologacion`.
- **`Colaborador` (PK `rut`):**
  - Relaciones: `cargo_estandar` (`dotacion.CargoEstandar`), `temporada` (`reclutamiento.Temporada`), `faena` (`faenas.Faena`).
  - Campos normalizados en `save()`: `cargo` homologado vía `CargoEstandar`, `area` vía `normalizar_gerencia_oficial()`, `seccion` vía `normalizar_seccion_estandar()`, `nacionalidad` vía `normalizar_nacionalidad()`.
- **Trazabilidad:** `ModificacionLaboral`, `HistorialEstado`, `PersonaBloqueada`, `AdjuntoPersonaBloqueada`, `RotacionMensual`.

### 2.2 Personas / Reclutamiento (`apps/administracion_finanzas/personas/models.py`)
- `Temporada`: campaña activa (`es_vigente_defecto`, `estado`).
- `SolicitudSeccion`, `SolicitudDotacion`, `FotoSolicitud`.
- `Candidato`, `ParticipacionTemporada`, `EventoCandidato`, `AdjuntoEventoCandidato`.
- `AsignacionCharla`, `RegistroCorreo`, `ConfiguracionReclutamiento`, `ConfiguracionGeneralReclutamiento`, `OrigenInscripcionCatalogo`, `ExperienciaLaboralCatalogo`, `ResponsableCharla`.

### 2.3 Asistencia (`apps/administracion_finanzas/rrhh/asistencia/models.py`)
- `ReglaAsistencia`, `PerfilBiometricoColaborador` (FK `dotacion.Colaborador`), `MarcajeAsistencia` (FK `Colaborador`, `ReglaAsistencia`, `faenas.Faena`, `auth.User`), `IncidenciaAsistencia`, `CierreMensualAsistencia`.

---

## 3. Catálogo de Endpoints y Servicios Transaccionales

### 3.1 Dotación y Maestro Organizacional (`/administracion-finanzas/rrhh/`)
| Ruta | `url_name` | Vista Controladora | Propósito |
| :--- | :--- | :--- | :--- |
| `/administracion-finanzas/rrhh/` | `dotacion_index` | `colaborador_views.index` | Dashboard KPI + Directorio paginado de colaboradores y Prescindibles |
| `/administracion-finanzas/rrhh/api/kpis/` | `dotacion_api_kpis` | `colaborador_views.api_kpis` | Datos JSON para gráficos Chart.js (demografía, rotación, contratos, nacionalidad) |
| `/administracion-finanzas/rrhh/api/buscar/` | `dotacion_api_buscar` | `colaborador_views.api_buscar` | Búsqueda rápida AJAX por RUT o nombre |
| `/administracion-finanzas/rrhh/mantenedor/nuevo/` | `dotacion_colaborador_crear` | `colaborador_views.crear_colaborador` | Enrolamiento manual de colaborador |
| `/administracion-finanzas/rrhh/mantenedor/<path:rut>/ver/` | `dotacion_colaborador_ver` | `colaborador_views.ver_colaborador` | Ficha de solo lectura |
| `/administracion-finanzas/rrhh/mantenedor/<path:rut>/editar/` | `dotacion_colaborador_editar` | `colaborador_views.editar_colaborador` | Edición de ficha |
| `/administracion-finanzas/rrhh/mantenedor/accion-masiva/` | `dotacion_colaborador_accion_masiva` | `colaborador_views.accion_masiva_colaboradores` | Finiquitar, reactivar, anular, bloquear, eliminar o habilitar intranet |
| `/administracion-finanzas/rrhh/mantenedor/modificacion-masiva/` | `dotacion_colaborador_modificacion_masiva` | `colaborador_views.modificacion_masiva_colaboradores` | Cambios masivos de faena/turno/cargo/área con `ModificacionLaboral` |
| `/administracion-finanzas/rrhh/configuracion/` | `dotacion_configuracion` | `configuracion_views.configuracion_organizacional` | Mantenedor de los 11 catálogos del Maestro Organizacional |
| `/administracion-finanzas/rrhh/configuracion/importar-masivo/` | `dotacion_configuracion_importar_masivo` | `configuracion_views.importar_configuracion_masiva` | Importación multi-hoja `.xlsx` o pegado rápido |
| `/administracion-finanzas/rrhh/bloqueados/` | `dotacion_bloqueados` | `bloqueados_views.lista_bloqueados` | Gestión de personas prescindibles |

**Servicios clave (`apps/administracion_finanzas/rrhh/services.py` y `services_configuracion.py`):**
- `procesar_fichas()`: valida archivo Excel de dotación contra Maestro Organizacional, normaliza RUT/nacionalidad, asigna faena activa y temporada vigente por defecto si vienen vacías, respeta `rol_privado`, detecta prescindibles y auto-finiquita ausentes.
- `aplicar_modificacion_masiva_colaboradores()`: actualiza masivamente condiciones laborales dentro de `@transaction.atomic` generando trazabilidad en `ModificacionLaboral`.
- `procesar_archivo_configuraciones_masivas()` y `procesar_pegado_masivo_configuracion()`: carga atómica de catálogos organizacionales.

### 3.2 Reclutamiento y Personas (`/administracion-finanzas/personas/` y `/personas/`)
| Ruta | `url_name` | Vista Controladora | Propósito |
| :--- | :--- | :--- | :--- |
| `/personas/solicitudes/` | `lista_solicitudes` | `solicitudes_views.view` | Panel de solicitudes de dotación por gerencia y sección |
| `/personas/solicitudes/nueva/` | `crear_solicitud` | `solicitudes_views.crear_solicitud` | Creación de vacantes |
| `/personas/candidatos/` | `lista_candidatos` | `candidatos_views.view` | Base general de postulantes y gestión de etapas |
| `/personas/candidatos/api/<int:pk>/contratar/` | `contratar_candidato_individual` | `candidatos_views.contratar_candidato_individual` | Transfiere candidato aprobado hacia `dotacion.Colaborador` |
| `/personas/candidatos/api/contratar-masivo/` | `contratar_candidatos_masivo` | `candidatos_views.contratar_candidatos_masivo` | Contratación en lote |
| `/personas/postular/` | `registro_publico` | `portal_views.view` | Formulario público de postulación |
| `/personas/subir-postulacion/<str:token>/` | `subir_postulacion` | `portal_views.subir_postulacion` | Formulario por token de citación y subida de antecedentes |
| `/personas/metricas-temporadas/` | `kpis_temporadas` | `kpis_views.kpis_temporadas_view` | Métricas comparativas por campaña |

### 3.3 Asistencia (`/administracion-finanzas/rrhh/asistencia/`)
| Ruta | `url_name` | Vista Controladora | Propósito |
| :--- | :--- | :--- | :--- |
| `/administracion-finanzas/rrhh/asistencia/` | `asistencia_index` | `marcajes_views.asistencia_index` | Control de marcajes diarios e importación CSV |
| `/administracion-finanzas/rrhh/asistencia/biometria/` | `asistencia_biometria_local` | `marcajes_views.asistencia_biometria_local` | Enrolamiento y registro biométrico local |
| `/administracion-finanzas/rrhh/asistencia/incidencias/` | `asistencia_incidencias` | `incidencias_views.asistencia_incidencias` | Permisos de salida y justificación de incidencias |
| `/administracion-finanzas/rrhh/asistencia/cierre-mensual/` | `asistencia_cierre_mensual` | `cierre_views.asistencia_cierre_mensual` | Consolidación y exportación CSV de cierre mensual |
