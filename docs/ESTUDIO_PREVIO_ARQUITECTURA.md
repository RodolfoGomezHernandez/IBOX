# Estudio Previo de Arquitectura y Estructuración de Software
## Nimbus Enterprise ERP: Plan de Evolución a ERP Integral

- **Fecha:** 21 de Noviembre de 2026
- **Rama Activa:** `estudio_previo_arquitectura`
- **Rama Base:** `dev` (Commit: `de3260c`)
- **Ramas Integradas:** `revisar_estilos_guia` (Commit: `d6afc6d`)
- **Entorno de Trabajo:** Worktree Aislado (`Nimbus/estudio_previo_arquitectura`)
- **Framework & Runtime:** Django 6.x | Python 3.12+ (Entorno Virtual: `C:\Nimbus\venv`)
- **Sistema de Diseño:** Duralux SCSS Framework (`core/static/core/css/duralux.css`) + Feather Icons

---

## 1. Visión Estratégica: De Sistema RRHH a ERP Corporativo Completo

### 1.1 Propósito y Alcance de la Transformación
El objetivo estratégico es convertir **Nimbus ERP** en una solución integral de planificación de recursos empresariales (**Enterprise Resource Planning**). A partir de la sólida base operativa actual en **Gestión de Personas (Dotación, Reclutamiento, Seguridad y Control Organizacional)**, se planifica la expansión modular hacia las cuatro áreas neurálgicas de la organización:

1. **Recursos Humanos & Gestión de Personas (RRHH):** Ampliación con Remuneraciones/Nómina (LRE DT), Control de Asistencia legal y Desempeño.
2. **Operaciones & Cadena de Suministro:** Gestión de Faenas, Cuadrillas, Bodega/Inventario, Compras y Abastecimiento.
3. **Finanzas & Contabilidad:** Contabilidad General multimoneda, Plan de Cuentas, Tesorería, Facturación Electrónica DTE (SII Chile) y Control Presupuestario por Centro de Costo.
4. **Comercial & Ventas (CRM):** Gestión de Clientes, Contratos de Venta, Cotizaciones, Pedidos y Facturación Comercial.
5. **Plataforma Transversal (Core):** Soporte Multi-empresa (Holding), Motor de Aprobaciones/Workflows, Seguridad Jerárquica Delegada y Auditoría Integral.

---

## 2. Diagnóstico del Estado Actual y Estado de la Fase 0

### 2.1 Módulos y Estado de Refactorización

| Módulo | Estado Previo (As-Is) | Estado Actual (Fase 0 + Estilos Integrados) |
| :--- | :--- | :--- |
| **`core`** | Modelos con textos de marca obsoletos (`IntranetConfig`), `auth_views` con nomenclatura antigua. | **Saneado:** Nombres actualizados a Nimbus ERP, migración `0039` aplicada. `NimbusLoginView` establecido con aliases oficiales. |
| **`dotacion`** | Monolito `views.py` (164 KB / 3.730 líneas). | **Reestructurado en Sub-App RRHH:** Migrado a `apps/administracion_finanzas/rrhh/` con vistas modulares (`views/`). URLs y permisos 100% retrocompatibles. |
| **`reclutamiento`** | Monolito `views.py` (290 KB / 6.225 líneas). | **Reestructurado en Sub-App Personas (Foco Actual):** Migrado a `apps/administracion_finanzas/personas/` con vistas modulares (`views/`). URLs y rutas canónicas verificadas. |
| **Diseño & UI** | Diferencias visuales y botones ad-hoc en dotación y dashboard. | **Integrado:** Rama `revisar_estilos_guia` fusionada. Especificación canónica en `DESIGN_SYSTEM.md`, pestañas `.customers-nav-tabs`, remoción de selector de idioma y mejoras responsivas. |

### 2.2 Reestructuración Modular: Macro-Aplicación Administración y Finanzas
Se organizó la jerarquía de código para responder a la estructura empresarial real:
```text
apps/
└── administracion_finanzas/                  # Aplicación Principal
    ├── __init__.py
    ├── apps.py                               # AdministracionFinanzasConfig
    ├── urls.py                               # Enrutador principal del área
    ├── personas/                             # Sub-aplicación Personas (Reclutamiento y Selección - FOCO ACTUAL)
    │   ├── apps.py                           # PersonasConfig (label='reclutamiento' para integridad de BD y Auth)
    │   ├── models.py                         # Candidatos, Solicitudes, Charlas, Fichas, Temporadas
    │   ├── urls.py                           # Rutas de reclutamiento, portal público, KPIs y webhooks
    │   ├── views/                            # Paquete modular de 7 submódulos de vistas
    │   ├── forms.py, servicios.py, etc.
    │   └── templates/reclutamiento/          # Plantillas UI Duralux
    └── rrhh/                                 # Sub-aplicación RRHH (Dotación y Colaboradores)
        ├── apps.py                           # RRHHConfig (label='dotacion' para integridad de BD y Auth)
        ├── models.py                         # Colaboradores, Fichas, Bloqueados, Estructura
        ├── urls.py                           # Rutas de dotación, fichas, perfiles y auditoría
        ├── views/                            # Paquete modular de 7 submódulos de vistas
        └── templates/dotacion/               # Plantillas UI Duralux
```

#### Enrutamiento Canónico y Retrocompatibilidad de Rutas:
- **Área Principal:** `/administracion-finanzas/personas/...` y `/administracion-finanzas/rrhh/...`
- **Sub-Apps Canónicas:** `/personas/...` y `/rrhh/...`
- **Alias de Compatibilidad:** `/reclutamiento/...` y `/dotacion/...` (mantienen vigencia para enlaces externos, QR y marcadores).
- **Resolución Inversa:** Todos los nombres de URL (`lista_solicitudes`, `lista_candidatos`, `dotacion_index`, etc.) se resuelven sin alterar templates existentes.

---

## 3. Arquitectura del ERP Integral (To-Be)

```mermaid
graph TD
    subgraph CorePlatform [Plataforma Transversal & Gobernanza]
        Empresa[Multi-Empresa / Razón Social]
        Seguridad[Seguridad Jerárquica & RBAC Delegado]
        Auditoria[Auditoría Global & Trazabilidad]
        Workflows[Motor de Aprobaciones & Notificaciones]
    end

    subgraph RRHH [1. Recursos Humanos & Capital Humano]
        Dotacion[Dotación & Fichas]
        Recluta[Reclutamiento & Selección]
        Nomina[Nómina & Remuneraciones - LRE]
        Asistencia[Control de Asistencia & Turnos]
        Talento[Desempeño, Clima & Capacitación]
    end

    subgraph Operaciones [2. Operaciones & Cadena de Suministro]
        Faenas[Faenas, Cuadrillas & Plantas]
        Inventario[Bodegas & Control de Existencias]
        Compras[Compras & Abastecimiento]
        Produccion[Partes Diarios de Producción / OT]
    end

    subgraph Finanzas [3. Finanzas, Contabilidad & Tesorería]
        Contabilidad[Plan de Cuentas & Libro Mayor]
        CentrosCosto[Centros de Costo & Presupuestos]
        Tesoreria[Tesorería, Bancos & Pagos Masivos]
        FacturacionSII[Facturación Electrónica DTE - SII]
        CuentasPagar[Cuentas por Pagar (Proveedores)]
        CuentasCobrar[Cuentas por Cobrar (Clientes)]
    end

    subgraph Comercial [4. Comercial, Ventas & Clientes]
        CRM[Gestión de Clientes & Contactos]
        Cotizaciones[Cotizaciones & Tarifarios]
        ContratosVenta[Contratos de Servicios & Pedidos]
    end

    %% Relaciones Intermodulares Clave
    Nomina -.->|Asientos de Sueldos y Leyes Sociales| Contabilidad
    Nomina -.->|Nóminas de Pago Bancarias| Tesoreria
    Dotacion -.->|Asignación de Personal| Faenas
    Asistencia -.->|Días trabajados y HH| Nomina
    Asistencia -.->|Disponibilidad de personal| Faenas

    Compras -.->|Recepción de Mercaderías| Inventario
    Compras -.->|Facturas de Compra| CuentasPagar
    CuentasPagar -.->|Asientos Contables| Contabilidad
    CuentasPagar -.->|Propuesta de Pagos| Tesoreria

    Faenas -.->|Consumo de Insumos| Inventario
    Faenas -.->|Costos Operacionales| CentrosCosto

    Cotizaciones --> ContratosVenta
    ContratosVenta -.->|Órdenes de Trabajo / Faena| Faenas
    ContratosVenta -.->|Emisión de Facturas DTE| FacturacionSII
    FacturacionSII --> CuentasCobrar
    CuentasCobrar -.->|Cobranza & Recaudación| Tesoreria
    CuentasCobrar -.->|Asientos Contables| Contabilidad

    CorePlatform --> RRHH
    CorePlatform --> Operaciones
    CorePlatform --> Finanzas
    CorePlatform --> Comercial
```

---

## 4. Hoja de Ruta de Implementación por Fases (Roadmap Integral)

| Fase | Alcance y Entregables | Estado |
| :---: | :--- | :---: |
| **Fase 0 (Inmediata)** | **Saneamiento, Modularización Base y Estilos:**<br>- Limpieza de textos residuales de marca en `core/models.py`.<br>- Migración `core.0039` aplicada con éxito.<br>- Modularización de `dotacion/views.py` (164 KB -> paquete con 7 módulos).<br>- Modularización de `reclutamiento/views.py` (290 KB -> paquete con 7 módulos).<br>- Fusión e integración de la rama `revisar_estilos_guia` (`d6afc6d`).<br>- `manage.py test` ejecutado con éxito (0 fallos). | **COMPLETADA** ✅ |
| **Fase 1** | **Completitud de RRHH & Legal:**<br>- Módulo de Nómina/Remuneraciones con cálculo legal e interfaz con LRE DT.<br>- Módulo de Asistencia con cumplimiento Res. Exenta 058.<br>- Extracción de evaluaciones a app propia (`evaluaciones`). | **SIGUIENTE** ⏳ |
| **Fase 2** | **Operaciones y Cadena de Suministro:**<br>- App `compras` (Requisiciones con aprobación y Órdenes de Compra).<br>- App `inventario` (Bodegas, kardex valorizado PMP, insumos agrícolas/operacionales).<br>- Vinculación de dotación a faenas operativas. | Pendiente |
| **Fase 3** | **Finanzas, Contabilidad & Facturación Electrónica:**<br>- App `contabilidad` con Plan de Cuentas IFRS y asientos automáticos.<br>- App `facturacion_sii` con emisión DTE y sincronización de compras SII.<br>- App `tesoreria` con conciliación bancaria y pagos masivos. | Pendiente |
| **Fase 4** | **Comercial & CRM:**<br>- App `comercial` (Clientes, cotizaciones, órdenes de venta y facturación recurrente).<br>- Trazabilidad desde cotización hasta entrega de servicio en faena. | Pendiente |
| **Fase 5** | **Gobierno Corporativo y Multi-Empresa:**<br>- Multi-razón social (soporte holding).<br>- Reportería analítica y dashboards gerenciales consolidados en Duralux. | Pendiente |
