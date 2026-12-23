# Arquitectura Modular e Integración — BOPS Enterprise ERP

Este documento describe la arquitectura oficial por Gerencias de **BOPS ERP**, las relaciones intermodulares entre aplicaciones y la matriz completa de permisos RBAC del sistema de diseño Duralux.

> Ver también el esquema detallado de base de datos en [Diagrama Entidad-Relación (ERD)](DIAGRAMA_ENTIDAD_RELACION.md).

---

## 1. Organización Modular por Gerencia

| Gerencia / Núcleo | Ubicación en Repositorio | `app_label` Django | Responsabilidad Principal |
| :--- | :--- | :--- | :--- |
| **Configuración Raíz Django** | `bops_project/` | N/A | Settings (`base`, `local`, `production`), enrutamiento global `urls.py`, WSGI y ASGI |
| **Núcleo Transversal** | `core/` | `core` | Autenticación, Jerarquía Delegada, RBAC, Auditoría SU, Notificaciones, Configuraciones globales, UI/UX base (`window.BopsLoader`, `window.BopsCharts`, `window.BopsSearchableSelect`, `window.BopsDatepicker`) |
| **Administración y Finanzas — Personas** | `apps/administracion_finanzas/personas/` | `reclutamiento` | Solicitudes de selección, portal público de postulación, citaciones, base de postulantes, contratación hacia Dotación y métricas de temporada |
| **Administración y Finanzas — RRHH** | `apps/administracion_finanzas/rrhh/` | `dotacion` | Maestro Organizacional, directorio de colaboradores, fichas, modificaciones laborales, historial de estados y prescindibles |
| **Administración y Finanzas — Asistencia** | `apps/administracion_finanzas/rrhh/asistencia/` | `asistencia` | Reglas de turno, biometría local, marcajes, incidencias y cierre mensual |
| **Operaciones — Hub** | `apps/operaciones/` | `operaciones` | Tablero resumen de la Gerencia de Operaciones, auditoría transversal y exportación |
| **Operaciones — Temporadas** | `apps/operaciones/temporadas/` | `temporadas` | Gestión operativa de temporadas/campañas como caja contenedora, apertura con herencia de contratos permanentes, cierre histórico y comparativos |
| **Operaciones — Faenas** | `apps/operaciones/faenas/` | `faenas` | Faenas operativas de temporada, cuadrillas y asignación de colaboradores |
| **Operaciones — Inventario y EPP** | `apps/operaciones/inventario/` | `inventario` | Bodegas, catálogo de productos, stock, kardex de movimientos y entrega de EPP por tallas |
| **Operaciones — Compras** | `apps/operaciones/compras/` | `compras` | Proveedores, requisiciones internas, órdenes de compra (OC) y recepciones en bodega |
| **Operaciones — Producción Packing** | `apps/operaciones/produccion/` | `produccion` | Líneas de packing, órdenes de trabajo (OT), partes diarios, consumo de insumos, pallets y mantención |

---

## 2. Diagrama de Relaciones Intermodulares

```mermaid
flowchart LR
    CORE["Núcleo (core: User, UserSecurityProfile, Auditoría)"]
    REC["Personas / Reclutamiento (reclutamiento: Temporada, SolicitudDotacion, Candidato)"]
    DOT["RRHH / Dotación (dotacion: Colaborador, CargoEstandar, CentroCosto, Turno)"]
    ASI["Asistencia (asistencia: ReglaAsistencia, MarcajeAsistencia, CierreMensual)"]
    FAE["Operaciones - Faenas (faenas: Faena, Cuadrilla, AsignacionCuadrilla)"]
    INV["Operaciones - Inventario (inventario: Bodega, StockBodega, Movimiento, EntregaEPP)"]
    COM["Operaciones - Compras (compras: Proveedor, Requisicion, OrdenCompra, Recepcion)"]
    PRO["Operaciones - Producción (produccion: LineaPacking, OT, ParteDiario, Pallet)"]

    CORE -->|"Permisos y Jerarquía"| DOT
    CORE -->|"Permisos y Jerarquía"| FAE
    REC -->|"Contratación hacia Dotación"| DOT
    REC -->|"Temporada activa"| DOT
    REC -->|"Temporada"| FAE
    REC -->|"Temporada"| COM
    REC -->|"Temporada"| PRO

    DOT -->|"Colaborador, Turno, CentroCosto"| FAE
    DOT -->|"Colaborador, Tallas y CentroCosto"| INV
    DOT -->|"CentroCosto"| COM
    DOT -->|"Colaborador, Turno, CentroCosto"| PRO
    DOT -->|"Colaborador"| ASI
    FAE -->|"Faena"| DOT
    FAE -->|"Faena"| ASI
    FAE -->|"Faena"| INV
    FAE -->|"Faena"| COM
    FAE -->|"Faena y Cuadrilla"| PRO
    COM -->|"RecepcionCompra a StockBodega"| INV
    INV -->|"ConsumoInsumoPacking desde Bodega"| PRO
```

---

## 3. Matriz de Permisos RBAC Duralux (`core/permissions.py`)

Todos los permisos se validan en backend con `@group_required` / `tiene_permiso()` y en plantillas mediante `request.user|tiene_permiso:"modulo.permiso"`.

| Módulo | Categoría | Codename | Nombre | Grupos por Defecto |
| :--- | :--- | :--- | :--- | :--- |
| Dotación | VER | `dotacion.ver` | Ver Dotación y Fichas | `RRHH_Dotacion`, `Administrador`, `GDO` |
| Dotación | VER | `dotacion.ver_bloqueados` | Ver Lista de Prescindibles | `RRHH_Dotacion`, `Ver_Lista_Bloqueados`, `Administrador`, `GDO` |
| Dotación | HACER | `dotacion.crear` | Crear Colaboradores | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.editar` | Editar Colaboradores | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.finiquitar` | Finiquitar Contratos | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.bloquear` | Bloquear / Desbloquear Personas | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.cargar_fichas` | Carga Masiva de Fichas (Excel) | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.exportar` | Exportar Dotación a Excel | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.subir_fotos` | Carga Masiva de Fotografías | `RRHH_Dotacion`, `Administrador` |
| Dotación | HACER | `dotacion.configurar` | Configuración y Sincronización | `RRHH_Dotacion`, `Administrador` |
| Operaciones | VER | `operaciones.ver` | Ver Hub Gerencia de Operaciones | `Operaciones`, `Administrador` |
| Operaciones | VER | `temporadas.ver` | Ver Temporadas y Comparativos | `Operaciones`, `Jefatura_Operaciones`, `Administrador`, `RRHH_Dotacion`, `Reclutamiento`, `GDO` |
| Operaciones | HACER | `temporadas.gestionar` | Gestionar Apertura y Cierre de Temporadas | `Operaciones`, `Jefatura_Operaciones`, `Administrador` |
| Operaciones | VER | `temporadas.cambiar_contexto` | Cambiar Temporada Activa en Sesión | `Operaciones`, `Jefatura_Operaciones`, `Administrador`, `RRHH_Dotacion`, `RRHH_Asistencia`, `Reclutamiento`, `Compras`, `Bodega`, `Packing`, `GDO`, `Configuración` |
| Operaciones | VER | `faenas.ver` | Ver Faenas y Cuadrillas | `Operaciones`, `Administrador` |
| Operaciones | HACER | `faenas.gestionar` | Gestionar Faenas y Cuadrillas | `Operaciones`, `Administrador` |
| Operaciones | VER | `inventario.ver` | Ver Inventario, Kardex y EPP | `Operaciones`, `Bodega`, `Administrador` |
| Operaciones | HACER | `inventario.gestionar` | Gestionar Bodegas y Movimientos | `Operaciones`, `Bodega`, `Administrador` |
| Operaciones | HACER | `inventario.entregar_epp` | Entregar EPP y Vestuario | `Operaciones`, `Bodega`, `Prevencion`, `Administrador` |
| Operaciones | VER | `compras.ver` | Ver Compras y Proveedores | `Operaciones`, `Compras`, `Administrador` |
| Operaciones | HACER | `compras.gestionar` | Gestionar Compras y Recepciones | `Operaciones`, `Compras`, `Administrador` |
| Operaciones | HACER | `compras.aprobar` | Aprobar Requisiciones de Compra | `Operaciones`, `Jefatura_Operaciones`, `Administrador` |
| Operaciones | VER | `produccion.ver` | Ver Producción Packing | `Operaciones`, `Packing`, `Administrador` |
| Operaciones | HACER | `produccion.gestionar` | Gestionar Producción Packing | `Operaciones`, `Packing`, `Administrador` |
| Asistencia | VER | `asistencia.ver` | Ver Marcajes y Turnos | `RRHH_Asistencia`, `Administrador`, `GDO` |
| Asistencia | VER | `asistencia.ver_reportes` | Ver Reportes y Horas Perdidas | `RRHH_Asistencia`, `Administrador`, `GDO` |
| Asistencia | HACER | `asistencia.cargar` | Cargar Archivo de Asistencia | `RRHH_Asistencia`, `Administrador` |
| Asistencia | HACER | `asistencia.exportar` | Exportar Asistencia a Excel | `RRHH_Asistencia`, `Administrador` |
| Asistencia | VER | `asistencia.permisos_ver` | Ver Permisos de Salida | `RRHH_Asistencia`, `Administrador`, `GDO` |
| Asistencia | HACER | `asistencia.permisos_gestionar` | Gestionar Permisos de Salida | `RRHH_Asistencia`, `Administrador` |
| Reclutamiento | VER | `reclutamiento.ver` | Ver Solicitudes y Vacantes | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador`, `GDO` |
| Reclutamiento | VER | `reclutamiento.ver_postulantes` | Ver Postulantes y CVs | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador`, `GDO` |
| Reclutamiento | VER | `reclutamiento.ver_reportes` | Ver Reportes Históricos | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador`, `GDO` |
| Reclutamiento | HACER | `reclutamiento.crear_solicitud` | Crear Solicitudes de Vacantes | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador` |
| Reclutamiento | HACER | `reclutamiento.editar_solicitud` | Editar Solicitudes | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador` |
| Reclutamiento | HACER | `reclutamiento.gestionar_etapas` | Gestionar Etapas de Selección | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador` |
| Reclutamiento | HACER | `reclutamiento.contratar` | Procesar Contratación | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador` |
| Reclutamiento | HACER | `reclutamiento.exportar` | Exportar Reportes de Reclutamiento | `Reclutamiento`, `RRHH_Reclutamiento`, `Administrador` |
| Configuración | VER | `configuracion.ver` | Acceso a Módulo de Configuración | `Configuración`, `Administrador` |
| Configuración | VER | `configuracion.ver_auditoria` | Ver Auditoría SU | Superusuario |
| Configuración | HACER | `configuracion.administrar_permisos` | Administrar Permisos de Usuario | Superusuario |
| Configuración | VER | `configuracion.ver_organizacion` | Ver y Gestionar Maestro Organizacional | `Configuración`, `Administrador`, `RRHH_Dotacion` |
| Configuración | VER | `configuracion.ver_temporadas` | Ver y Gestionar Temporadas & KPIs | `Configuración`, `Administrador`, `Reclutamiento` |
| Configuración | VER | `configuracion.ver_ornamentacion` | Gestionar Ornamentación y Temáticas | `Configuración`, `Administrador` |
| Auditoría | VER | `auditoria.ver` | Ver Registros de Auditoría | Superusuario |
| Auditoría | HACER | `auditoria.administrar_permisos` | Administrar Usuarios y Permisos | Superusuario |
| Auditoría | HACER | `auditoria.cerrar_sesiones` | Cerrar Sesiones Activas (Pánico) | Superusuario |

*(El catálogo incluye además definiciones base para `Transporte`, `Casino`, `Accesos`, `Evaluaciones`, `Proyectos y Cronogramas`, `Servicios Externos` y `Comunicaciones` registradas en `core/permissions.py`.)*

---

## 4. Transversalidad Técnica Clave

- **Identificador Único de Personas:** El RUT en formato chileno estándar (`XX.XXX.XXX-X`) mediante `formatear_rut()` y `rut_variantes()` (`apps/administracion_finanzas/rrhh/rut.py`) en backend y `window.formatearRutChileno()` en frontend (`core/templates/core/base.html`).
- **Normalización de Nacionalidades:** Catálogo canónico único en `apps/administracion_finanzas/rrhh/nacionalidades.py` (`NACIONALIDADES_OFICIALES`, `normalizar_nacionalidad()`) compartido entre `dotacion.Colaborador` y `reclutamiento.Candidato`.
- **Feedback Bloqueante Global:** `window.BOPSLoader` en `core/templates/core/base.html` intercepta envíos de formularios y navegaciones pesadas (> 180 ms) con etapas en vivo.
