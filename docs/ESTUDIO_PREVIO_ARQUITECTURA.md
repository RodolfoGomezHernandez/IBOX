# Estudio Previo de Arquitectura y Estructuración de Software
## Nimbus Enterprise ERP

- **Fecha:** 21 de Noviembre de 2026
- **Rama Activa:** `estudio_previo_arquitectura`
- **Rama Base:** `dev` (Commit: `de3260c`)
- **Entorno de Trabajo:** Worktree Aislado (`Nimbus/estudio_previo_arquitectura`)
- **Framework & Runtime:** Django 6.x | Python 3.12+ (Entorno Virtual: `C:\Nimbus\venv`)
- **Sistema de Diseño:** Duralux SCSS Framework (`core/static/core/css/duralux.css`) + Feather Icons

---

## 1. Contexto y Objetivos del Estudio

### 1.1 Propósito
El propósito de este estudio previo es establecer un diagnóstico formal y definir la hoja de ruta técnica para estructurar y evolucionar **Nimbus Enterprise ERP**. Con el crecimiento acelerado de los módulos de Dotación, Reclutamiento, Intranet y Gestión Organizacional, el proyecto requiere transicionar de una arquitectura monolítica con archivos masivos hacia una arquitectura modular en capas (Domain-Driven / Clean Architecture adaptada a Django), garantizando alta mantenibilidad, trazabilidad, seguridad jerárquica y observabilidad.

### 1.2 Objetivos Estratégicos
1. **Descomposición Modular:** Eliminar los archivos "God Files" (`views.py` de +7.000 líneas y +300 KB) transformándolos en paquetes modulares cohesivos sin romper la compatibilidad de URLs ni la experiencia de usuario.
2. **Capa de Servicios y Reglas de Negocio:** Trasladar la lógica de negocio, validaciones transaccionales y exportaciones desde los controladores/vistas hacia servicios de dominio dedicados (`services/`).
3. **Gobierno de Seguridad y Delegación:** Consolidar el árbol jerárquico de usuarios delegados y permisos granulares (`UserSecurityProfile` y `core/permissions.py`), garantizando auditoría total.
4. **Cumplimiento Estricto de Diseño y Marca:** Asegurar el 100% de apego a las directivas de `AGENTS.md` y `DESIGN_SYSTEM.md` (identidad Nimbus ERP, componentes Duralux, Feather Icons, prohibición de botones Tailwind ad-hoc).
5. **Cumplimiento Legal y Normalización de Datos:** Salvaguardar la privacidad de datos (Ley N° 21.719 en Chile), normalización ETL y algoritmos de verificación para RUT y cuentas bancarias.

---

## 2. Diagnóstico Técnico del Estado Actual (As-Is)

### 2.1 Métricas de Volumen de Código
Un análisis estático de los módulos principales evidencia el tamaño y la complejidad acumulada:

| Módulo | Modelos | Líneas / Tamaño Vistas | Formularios | Servicios / Utilidades |
| :--- | :--- | :--- | :--- | :--- |
| **`core`** | 24 modelos (1.102 líneas) | `views.py`: 305 KB (~7.500 líneas)<br>`views_configuracion.py`: 44 KB | `forms.py`: 61 KB | `audit.py`, `permissions.py`, `middleware.py`, `excel_*.py` |
| **`dotacion`** | 27 modelos (2.050 líneas) | `views.py`: 164 KB (~4.200 líneas) | `forms.py`: 57 KB | `services.py`: 81 KB<br>`services_configuracion.py`: 64 KB |
| **`reclutamiento`** | 17 modelos (1.650 líneas) | `views.py`: 290 KB (~7.200 líneas) | `forms.py`: 68 KB | `servicios.py`: 117 KB<br>`pdf_ficha.py`: 88 KB<br>`export_grex.py`: 43 KB |

### 2.2 Puntos Críticos Detectados (Deuda Técnica)

1. **Controladores Monolíticos ("Fat Views"):**
   - `core/views.py`, `dotacion/views.py` y `reclutamiento/views.py` concentran vistas funcionales (FBVs), consultas directas al ORM, generación de respuestas JSON, validaciones de permisos repetitivas y generación de archivos binarios (Excel/PDF).
   - Esto dificulta el trabajo colaborativo en ramas concurrentes y eleva el riesgo de conflictos de fusión (merge conflicts).

2. **Sobrecarga de Responsabilidades en `core`:**
   - La aplicación `core` actualmente contiene dominios heterogéneos:
     - Seguridad y Autenticación (Árbol jerárquico, login, bloqueo de IP, auditoría).
     - Intranet y Comunicaciones (Comunicados, noticias, galerías multimedia, actas).
     - Evaluaciones de Clima y Desempeño (Campañas, dimensiones, cuestionarios dinámicos).
     - Servicios biométricos y PWA móvil.
   - Se recomienda desacoplar las evaluaciones y la intranet hacia aplicaciones Django independientes (`evaluaciones` y `comunicaciones`).

3. **Remanentes de Naming y Marca:**
   - Se detectaron cadenas predeterminadas en modelos de intranet que hacen referencia a marcas obsoletas (`site_name = 'Intranet Aurora'` en `core/models.py`), lo cual infringe la directiva estricta de `AGENTS.md`. Requiere saneamiento inmediato a nivel de modelo y migración.

4. **Front-End y Duplicación de Estilos:**
   - Aunque se cuenta con el framework Duralux compilado (`duralux.css`), existen botones o vistas que requieren estandarización completa para asegurar que no se introduzcan clases utilitarias incompatibles de Tailwind.

---

## 3. Arquitectura Objetivo Propuesta (To-Be)

```mermaid
graph TD
    subgraph Capa de Presentación [Capa de Presentación / UI & API]
        Templates[Plantillas Duralux / Bootstrap 5.3 + Feather Icons]
        ViewsCore[views/ (Auth, Jerarquía, Auditoría)]
        ViewsDotacion[views/ (Colaboradores, Contratos, Bloqueados)]
        ViewsRecluta[views/ (Temporadas, Solicitudes, Funnel)]
        MobileAPI[Endpoints REST / PWA Mobile]
    end

    subgraph Capa de Aplicación [Capa de Servicios de Dominio / Casos de Uso]
        AuthService[Servicio de Autenticación y Delegación]
        DotacionService[Servicio de Ciclo Laboral y Bloqueos]
        ReclutaService[Servicio de Solicitudes y Notificaciones]
        AuditoriaService[Servicio Centralizado de Auditoría]
        ExportService[Servicio de Reportes Excel/PDF]
    end

    subgraph Capa de Dominio [Capa de Dominio / Modelos y Reglas de Negocio]
        ModelosOrg[Estructura Organizacional: Áreas, Faenas, Cargos]
        ModelosColab[Colaboradores, Historial, Contratos]
        ModelosPost[Candidatos, Temporadas, Solicitudes]
        ModelosSec[UserSecurityProfile, Jerarquía, Logs]
        ReglasNegocio[Validación RUT, Cuentas Bancarias, ETL]
    end

    subgraph Capa de Infraestructura [Infraestructura & Integraciones]
        DB[(PostgreSQL / SQLite3)]
        Twilio[Twilio WhatsApp Gateway]
        EmailServer[Office365 SMTP]
        Storage[WhiteNoise / Archivos Media]
    end

    Templates --> ViewsCore
    Templates --> ViewsDotacion
    Templates --> ViewsRecluta
    ViewsCore --> AuthService
    ViewsDotacion --> DotacionService
    ViewsRecluta --> ReclutaService
    ViewsCore --> AuditoriaService
    ViewsDotacion --> ExportService
    ViewsRecluta --> ExportService

    AuthService --> ModelosSec
    DotacionService --> ModelosColab
    DotacionService --> ModelosOrg
    ReclutaService --> ModelosPost
    ReclutaService --> ModelosOrg

    ModelosColab --> DB
    ModelosPost --> DB
    ModelosSec --> DB
    ModelosOrg --> DB

    ReclutaService --> Twilio
    AuthService --> EmailServer
    ExportService --> Storage
```

### 3.1 Descomposición Modular de Aplicaciones Django

| Dominio / Módulo | Responsabilidad Principal | Modelos Clave |
| :--- | :--- | :--- |
| **`core`** | Identidad, autenticación, árbol jerárquico de usuarios delegados, middleware y auditoría. | `UserSecurityProfile`, `ActivityLog`, `LoginLog`, `PageVisitLog`, `IPBloqueada`, `Notificacion`. |
| **`organizacion`** *(Refactor)* | Maestros organizacionales compartidos por toda la empresa. | `GerenciaArea`, `Seccion`, `Faena`, `Turno`, `CentroCosto`, `CargoEstandar`, `PerfilCargo`. |
| **`dotacion`** | Ficha integral del colaborador, contratos, historial laboral, colaboradores bloqueados y nóminas. | `Colaborador`, `ModificacionLaboral`, `HistorialEstado`, `PersonaBloqueada`, `RotacionMensual`. |
| **`reclutamiento`** | Gestión de campañas estacionales, solicitudes de dotación, funnel de selección, entrevistas, WhatsApp. | `Temporada`, `SolicitudDotacion`, `Candidato`, `EventoCandidato`, `ParticipacionTemporada`. |
| **`comunicaciones`** *(Refactor)* | Intranet corporativa, comunicados oficiales, recursos y actas. | `IntranetConfig`, `IntranetAnnouncement`, `IntranetPhoto`, `IntranetResource`, `IntranetMinute`. |
| **`evaluaciones`** *(Refactor)* | Campañas de evaluación de clima, encuestas y desempeño. | `EvaluationCampaign`, `EvaluationDimension`, `EvaluationForm`, `EvaluationTaskSubmission`. |

### 3.2 Estructura Interna Estandarizada por Módulo

Para cada aplicación (`dotacion`, `reclutamiento`, `core`), se adoptará la siguiente estructura modular de carpetas:

```text
modulo/
├── __init__.py
├── apps.py
├── urls.py
├── models/                  # Si el modelo supera 500 líneas, modularizado por submateria
│   ├── __init__.py
│   ├── base.py
│   └── especificos.py
├── views/                   # Sustitución de views.py monolítico
│   ├── __init__.py          # Exporta las vistas para mantener urls.py intacto
│   ├── list_views.py
│   ├── detail_views.py
│   ├── action_views.py
│   └── export_views.py
├── services/                # Casos de uso y transacciones de negocio
│   ├── __init__.py
│   ├── workflow_service.py
│   └── export_service.py
├── forms/                   # Formularios modulares y validaciones
│   ├── __init__.py
│   └── especificos.py
├── templates/modulo/        # Plantillas Duralux
└── tests/                   # Pruebas unitarias e integración
```

---

## 4. Gobernanza de Seguridad, Permisos y Datos

1. **Árbol Jerárquico de Usuarios Delegados:**
   - Todo usuario creado en la plataforma (a excepción del superusuario global) está adscrito a una línea jerárquica mediante `UserSecurityProfile.parent_user`.
   - La visibilidad de registros (colaboradores, candidatos, solicitudes) está filtrada automáticamente en la capa de servicios según las áreas y faenas asignadas al usuario.
2. **Sistema Centralizado de Permisos:**
   - Validación estricta a través del módulo `core/permissions.py` y el decorador unificado `@requiere_permiso("modulo.accion")`.
   - En plantillas, uso exclusivo del filtro:
     ```django
     {% if request.user|tiene_permiso:"modulo.permiso" or request.user.is_superuser %}
     ```
3. **Auditoría Automática y Trazabilidad:**
   - Cada mutación sensible (bloqueo de colaboradores, cambio de estado de candidatos, asignación de permisos) registra automáticamente actor, IP, timestamp y diferencial de datos en `ActivityLog`.
4. **Ley N° 21.719 (Protección de Datos Personales):**
   - Anonimización automática de RUT y datos de contacto para candidatos que no son seleccionados transcurrido el plazo legal de conservación.

---

## 5. Front-End y Sistema de Diseño Duralux

Para garantizar la coherencia visual absoluta según `DESIGN_SYSTEM.md`:
1. **Regla de Estilos:**
   - La hoja de estilo soberana es `core/static/core/css/duralux.css`.
   - Prohibición tajante de botones con colores arbitrarios de Tailwind (`bg-[#001E3D]`, `bg-[#FF5500]`).
2. **Matriz de Botones Canónicos Duralux:**
   - Acción Principal: `.btn.btn-primary` (Azul Royal `#3454d1`, `font-semibold`, radio 5px).
   - Acción Secundaria / Cancelar / Exportar / Reset: `.btn.btn-light-brand`.
   - Acción de Éxito / Contratar / Aprobar: `.btn.btn-success`.
   - Acción Crítica / Bloquear / Eliminar: `.btn.btn-danger`.
   - Botones con Icono Cuadrado: `.btn.btn-icon.btn-light-brand`.
3. **Iconografía Unificada:**
   - Exclusivamente **Feather Icons** (`<i data-feather="..."></i>`), garantizando la ejecución de `feather.replace()` en renderizado y llamados asíncronos.

---

## 6. Hoja de Ruta de Implementación (Roadmap)

| Fase | Tarea Principal | Entregable / Impacto |
| :---: | :--- | :--- |
| **Fase 1** | **Saneamiento Inmediato y Base Limpia** | - Corrección de textos de marca en `core/models.py`.<br>- Validación de migraciones en SQLite y entorno de desarrollo. |
| **Fase 2** | **Modularización de Vistas en `dotacion`** | - Transformación de `dotacion/views.py` (164 KB) en paquete `dotacion/views/`.<br>- Cero disrupción en `urls.py`. |
| **Fase 3** | **Modularización de Vistas en `reclutamiento`** | - Transformación de `reclutamiento/views.py` (290 KB) en paquete `reclutamiento/views/`.<br>- Desacoplamiento de generación de reportes y PDFs. |
| **Fase 4** | **Modularización de Vistas en `core` y Servicios** | - Transformación de `core/views.py` (305 KB) en paquete `core/views/`.<br>- Consolidación de servicios de autenticación y auditoría. |
| **Fase 5** | **Estandarización Front-End Duralux & Testing** | - Auditoría de vistas para erradicar botones ad-hoc y validar `duralux.css`.<br>- Ejecución de suite de tests unitarios (`python manage.py test`). |
