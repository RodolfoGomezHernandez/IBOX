# Estudio Previo de Arquitectura y Estructuración de Software
## Nimbus Enterprise ERP: Plan de Evolución a ERP Integral

- **Fecha:** 21 de Noviembre de 2026
- **Rama Activa:** `estudio_previo_arquitectura`
- **Rama Base:** `dev` (Commit: `de3260c`)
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

## 2. Diagnóstico del Estado Actual (As-Is)

### 2.1 Módulos Existentes
- **`core`**: Autenticación, árbol jerárquico de usuarios delegados (`UserSecurityProfile`), auditoría (`ActivityLog`, `LoginLog`, `PageVisitLog`), comunicados de intranet, evaluaciones de desempeño y APIs móviles.
- **`dotacion`**: Ficha maestra de colaboradores, validación y formateo de RUT, Cuenta RUT, turnos, contratos, colaboradores bloqueados (vetos) y reportes en Excel/PDF.
- **`reclutamiento`**: Gestión de temporadas agrícolas y campañas, solicitudes de dotación por faena/cargo, funnel de candidatos, citaciones por WhatsApp (Twilio) y biometría facial.

### 2.2 Saneamiento Base Requerido (Fase Inmediata 0)
Antes de incorporar nuevos módulos, es mandatario ejecutar el plan de saneamiento:
1. **Saneamiento de Marca y Naming:** Eliminar referencias predeterminadas obsoletas en `core/models.py` (`site_name = 'Intranet Aurora'`) y consolidar la identidad única **Nimbus ERP**.
2. **Modularización de Vistas Monolíticas:**
   - Descomponer `core/views.py` (305 KB / 7.500 líneas).
   - Descomponer `dotacion/views.py` (164 KB / 4.200 líneas).
   - Descomponer `reclutamiento/views.py` (290 KB / 7.200 líneas).
3. **Consolidación de Servicios:** Trasladar lógica transaccional de controladores a capas de servicio (`services/`).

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

    subgraph RRHH [Gestión de Personas & Capital Humano]
        Dotacion[Dotación & Fichas]
        Recluta[Reclutamiento & Selección]
        Nomina[Nómina & Remuneraciones - LRE]
        Asistencia[Control de Asistencia & Turnos]
        Talento[Desempeño, Clima & Capacitación]
    end

    subgraph Operaciones [Operaciones & Cadena de Suministro]
        Faenas[Faenas, Cuadrillas & Plantas]
        Inventario[Bodegas & Control de Existencias]
        Compras[Compras & Abastecimiento]
        Produccion[Partes Diarios de Producción / OT]
    end

    subgraph Finanzas [Finanzas, Contabilidad & Tesorería]
        Contabilidad[Plan de Cuentas & Libro Mayor]
        CentrosCosto[Centros de Costo & Presupuestos]
        Tesoreria[Tesorería, Bancos & Pagos Masivos]
        FacturacionSII[Facturación Electrónica DTE - SII]
        CuentasPagar[Cuentas por Pagar (Proveedores)]
        CuentasCobrar[Cuentas por Cobrar (Clientes)]
    end

    subgraph Comercial [Comercial, Ventas & Clientes]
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

## 4. Especificación de Dominios del ERP

### 4.1 Dominio 1: Recursos Humanos y Capital Humano (`rrhh`)
- **Submódulos:**
  - **Dotación:** Maestro de colaboradores, contratos, anexos, credenciales, finiquitos, colaboradores bloqueados.
  - **Reclutamiento:** Solicitudes de personal, funnel, temporadas estacionales, citaciones automáticas por WhatsApp (Twilio), biometría de enrolamiento.
  - **Remuneraciones / Nómina (`remuneraciones`):**
    - Liquidaciones de sueldo con cálculo legal chileno (Haberes imponibles/no imponibles, descuentos previsionales AFP, Fonasa/Isapre, Seguro de Cesantía, Impuesto Único de Segunda Categoría).
    - Generación y exportación del Libro de Remuneraciones Electrónico (LRE) de la Dirección del Trabajo (DT).
    - Generación de archivos de pago masivo bancario (Previred, BancoEstado, Santander, etc.).
  - **Control de Asistencia (`asistencia`):**
    - Integración con dispositivos de marcaje y biometría.
    - Cumplimiento de la Resolución Exenta DT N° 058 (registro automatizado de jornada laboral).
    - Control de horas extras, atrasos, licencias médicas y vacaciones legales.
  - **Gestión del Talento (`talento`):**
    - Evaluaciones de clima y desempeño por competencias (migración y especialización del submódulo actual en `core`).

### 4.2 Dominio 2: Operaciones y Cadena de Suministro (`operaciones`)
- **Submódulos:**
  - **Gestión de Faenas & Cuadrillas (`faenas`):** Planificación diaria de turnos, asignación de cuadrillas por sector y control de asistencia en terreno.
  - **Inventario & Bodega (`inventario`):**
    - Catálogo de productos, insumos, herramientas y EPPs (Equipos de Protección Personal).
    - Multibodega, stock mínimo, alertas de reposición y valorización de inventario (PMP / FIFO).
    - Guías de recepción, guías de despacho internas y mermas.
  - **Compras & Adquisiciones (`compras`):**
    - Solicitudes de compra (Requisiciones) con flujo de aprobación jerárquico.
    - Órdenes de Compra (OC), comparador de cotizaciones de proveedores.
    - Recepción física y matching tridireccional (OC vs. Guía de Recepción vs. Factura de Proveedor).
  - **Partes Operativos y Rendimiento (`produccion`):**
    - Registro de jornales, rendimientos por hectárea/faena/línea y control de costos de maquinaria.

### 4.3 Dominio 3: Finanzas, Contabilidad y Tesorería (`finanzas`)
- **Submódulos:**
  - **Contabilidad General (`contabilidad`):**
    - Plan de Cuentas estandarizado (IFRS / NIIF) de 4 a 6 niveles.
    - Libro Diario, Libro Mayor, Balance General y Estado de Resultados.
    - Motor de contabilización automática de eventos de negocio (Devengo de sueldos, compras, ventas, depreciaciones).
  - **Centros de Costo y Control Presupuestario (`presupuestos`):**
    - Distribución de costos por Unidad de Negocio, Gerencia, Faena y Proyecto.
    - Control de ejecución presupuestaria vs. gasto real.
  - **Tesorería y Gestión Bancaria (`tesoreria`):**
    - Fichas de cuentas corrientes corporativas.
    - Conciliación bancaria manual y automática mediante carga de cartolas (Excel / CSV / APIs bancarias).
    - Programación de pagos a proveedores y pago masivo de remuneraciones.
  - **Cuentas por Pagar y Cuentas por Cobrar (`cxp_cxc`):**
    - Aging de cartera (análisis de vencimientos a 30, 60, 90+ días).
    - Gestión de cobranza y provisiones de incobrabilidad.
  - **Facturación Electrónica DTE Chile (`facturacion_sii`):**
    - Conexión con Web Services del SII (Servicio de Impuestos Internos) o proveedor PAC autorizado.
    - Generación y timbrado XML de Facturas Afectas/Exentas, Boletas, Notas de Crédito, Notas de Débito y Guías de Despacho Electrónicas.

### 4.4 Dominio 4: Comercial y Gestión de Clientes (`comercial`)
- **Submódulos:**
  - **Maestro de Clientes & Contactos:** Ficha comercial, RUT corporativo, condiciones de pago y límites de crédito.
  - **Tarifarios & Catálogo de Servicios/Productos:** Matriz de precios por temporada, volumen o faena.
  - **Cotizaciones & Oportunidades:** Emisión de ofertas comerciales con control de versiones y márgenes estimados.
  - **Contratos & Órdenes de Servicio:** Registro de contratos marco con clientes, hitos de entrega y activación automática para facturación periódica.

### 4.5 Dominio 5: Núcleo Transversal y Gobernanza (`core` ampliado)
- **Multi-Empresa / Multi-RUT:** Capacidad de gestionar múltiples razones sociales (Holdings) con consolidación contable y separación estricta de datos.
- **Motor de Workflows y Aprobaciones:** Motor genérico y configurable de aprobaciones para:
  - Requisiciones y Órdenes de Compra.
  - Solicitudes de dotación y contrataciones fuera de presupuesto.
  - Pagos de tesorería y notas de crédito comerciales.
- **Seguridad Jerárquica Delegada (Vigente):** Ampliación del modelo `UserSecurityProfile` para restringir accesos según roles operativos, gerenciales y financieros.
- **Auditoría & Trazabilidad:** Registro inmutable de cada transacción contable y cambio de estado crítico.

---

## 5. Hoja de Ruta de Implementación por Fases (Roadmap Integral)

```mermaid
timeline
    title Hoja de Ruta Nimbus Enterprise ERP
    Fase 0 : Saneamiento Base & Marca : Modularización Vistas Monolíticas : Desacoplamiento Servicios
    Fase 1 : Consolidación RRHH : Nómina Legal Chilena (LRE) : Asistencia & Marcajes DT 058
    Fase 2 : Operaciones & Abastecimiento : Compras & Requisiciones : Inventario & Bodega : Faenas
    Fase 3 : Finanzas & Contabilidad : Plan de Cuentas IFRS : Centros de Costo : Facturación DTE SII : Tesorería
    Fase 4 : Comercial & CRM : Catálogo Clientes & Tarifarios : Cotizaciones & Contratos
    Fase 5 : Plataforma Multi-Empresa : Consolidación Holdings : BI & Reportes Ejecutivos
```

### Detalle de las Fases:

| Fase | Alcance y Entregables | Dependencias |
| :---: | :--- | :--- |
| **Fase 0 (Inmediata)** | **Saneamiento y Estructuración Base:**<br>- Limpieza de textos residuales en `core/models.py`.<br>- Modularización de `dotacion/views.py`, `reclutamiento/views.py` y `core/views.py`.<br>- Estandarización de componentes Duralux (`DESIGN_SYSTEM.md`). | Ninguna (en curso en esta rama). |
| **Fase 1** | **Completitud de RRHH & Legal:**<br>- Módulo de Nómina/Remuneraciones con cálculo legal e interfaz con LRE DT.<br>- Módulo de Asistencia con cumplimiento Res. Exenta 058.<br>- Extracción de evaluaciones a app propia. | Fase 0. |
| **Fase 2** | **Operaciones y Cadena de Suministro:**<br>- App `compras` (Requisiciones con aprobación y Órdenes de Compra).<br>- App `inventario` (Bodegas, kardex valorizado PMP, insumos agrícolas/operacionales).<br>- Vinculación de dotación a faenas operativas. | Fase 0 y Fase 1. |
| **Fase 3** | **Finanzas, Contabilidad & Facturación Electrónica:**<br>- App `contabilidad` con Plan de Cuentas IFRS y asientos automáticos.<br>- App `facturacion_sii` con emisión DTE y sincronización de compras SII.<br>- App `tesoreria` con conciliación bancaria y pagos masivos. | Fase 1 y Fase 2. |
| **Fase 4** | **Comercial & CRM:**<br>- App `comercial` (Clientes, cotizaciones, órdenes de venta y facturación recurrente).<br>- Trazabilidad desde cotización hasta entrega de servicio en faena. | Fase 3. |
| **Fase 5** | **Gobierno Corporativo y Multi-Empresa:**<br>- Multi-razón social (soporte holding).<br>- Reportería analítica y dashboards gerenciales consolidados en Duralux. | Fases 1 a 4. |

---

## 6. Próximos Pasos Inmediatos (Ejecución de la Fase 0)

1. **Paso 0.1:** Ejecutar el saneamiento de cadenas residuales en `core/models.py` (`IntranetConfig`) y generar la migración correspondiente.
2. **Paso 0.2:** Crear la estructura de paquetes modulares para `dotacion/views/` preservando el contrato público de URLs.
3. **Paso 0.3:** Validar chequeo de Django (`manage.py check`) y suite de pruebas (`manage.py test`).
