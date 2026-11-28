# Sistema de Diseño Oficial - Duralux UI/UX (Nimbus ERP)

Guía de referencia visual, arquitectura de componentes y patrones front-end para **Nimbus ERP**, basado con fidelidad 100% en **Duralux React Dashboard** (`https://duralux-react-dashboard.vercel.app/`).

---

## 1. Fundamentos Visuales y Tokens

### A. Paleta de Colores
| Token | Variable CSS | HEX | Uso |
|---|---|---|---|
| **Primary** | `--duralux-primary` / `--bs-primary` | `#3454d1` | Azul Royal SaaS, botones primarios, enlaces activos |
| **Primary Hover** | `--duralux-primary-hover` | `#2a44a8` | Estados hover de elementos primarios |
| **Primary Soft** | `--duralux-primary-soft` | `#ebeefa` | Fondo suave para botones light y badges |
| **Secondary** | `--duralux-secondary` | `#64748b` | Texto secundario, subtítulos, iconos neutrales |
| **Dark (Titulares)**| `--duralux-dark` | `#283c50` | Encabezados h1-h6, valores KPI, texto principal |
| **Body BG** | `--duralux-body-bg` | `#f0f2f8` | Fondo de la aplicación |
| **Border** | `--duralux-border` | `#e5e7eb` | Bordes de tarjetas, tablas, divisores |
| **Success** | `--duralux-success` | `#17c666` | Estados activos, confirmaciones |
| **Warning** | `--duralux-warning` | `#ffa21d` | Estados pendientes, revisiones |
| **Danger** | `--duralux-danger` | `#ea4d4d` | Alertas críticas, badges de notificación, bloqueos |
| **Info** | `--duralux-info` | `#3dc7be` | Métricas operacionales, acentos cian |

### B. Parejas Soft / Pastel (Badges y Píldoras)
- **Primary Soft**: `.badge.bg-soft-primary.text-primary` (`bg: #ebeefa; color: #3454d1; border: 1px solid #dae0f7;`)
- **Success Soft**: `.badge.bg-soft-success.text-success` (`bg: #e1fbed; color: #17c666; border: 1px solid #b3f6d1;`)
- **Warning Soft**: `.badge.bg-soft-warning.text-warning` (`bg: #ffebd0; color: #ffa21d; border: 1px solid #ffddac;`)
- **Danger Soft**: `.badge.bg-soft-danger.text-danger` (`bg: #fdeded; color: #ea4d4d; border: 1px solid #fbdfdf;`)
- **Info Soft**: `.badge.bg-soft-info.text-info` (`bg: #dbf5f3; color: #3dc7be; border: 1px solid #c4eeeb;`)

### C. Tipografía
- **Fuente**: `Inter`, cargada con pesos 300, 400, 500, 600, 700 y 800.
- **Iconos**: **Feather Icons** (`<i data-feather="..."></i>`), grosor de trazo `stroke-width: 2`.

---

## 2. Catálogo de Botones (Reglas Estrictas Extraídas de Duralux Web)

Duralux redefine los botones sobre Bootstrap 5 con una tipografía en mayúsculas, centrado por flexbox, tracking `0.5px`, bordes sutiles y transiciones suaves (`all 0.3s ease`).

### A. Especificación Base del Botón (`.btn`)
Todo botón del sistema comparte estas propiedades fundamentales:
```css
.btn {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 12px 16px;
    font-size: 10px;
    font-weight: 700;
    line-height: normal;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-radius: 3px;
    text-decoration: none;
    cursor: pointer;
    user-select: none;
    transition: all 0.3s ease;
}
```

### B. Escala Canónica de Tamaños
| Clase Duralux | Padding | Font Size | Uso Típico |
|---|---|---|---|
| `.btn-sm`, `.btn-group-sm > .btn` | `7px 15px` | `9px` | Acciones en tablas, píldoras compactas, subcabeceras |
| `.btn-md`, `.btn-group-md > .btn` | `10px 15px` | `10px` | Filtros de fecha, acciones secundarias de barra |
| `.btn` (Default) | `12px 16px` | `10px` | Botones de formulario estándar, guardar, crear |
| `.btn-lg`, `.btn-group-lg > .btn` | `15px 20px` | `11px` | Llamados a la acción prominentes, modales principales |
| `.btn-xl` | `20px 30px` | `12px` | Portadas, héroes o flujos guiados |
| `.btn-xxl` | `25px 35px` | `15px` | Landing pages y accesos de alta visibilidad |

### C. Prohibición Absoluta de Botones Ad-Hoc Tailwind
Está terminantemente prohibido inventar botones con utilidades ad-hoc de Tailwind (`bg-[#001E3D]`, `bg-[#002e5d]`, `bg-[#FF5500]`, `bg-emerald-*`, `bg-indigo-*`, `rounded-xl`, `px-3.5 py-2`, `px-4 py-2`).

#### Tabla de Equivalencias Obligatorias:
| Elemento Ad-Hoc Prohibido | Clase Oficial Duralux | Propósito |
|---|---|---|
| `bg-[#001E3D]`, `bg-indigo-600`, `rounded-xl` | `.btn.btn-primary` (o `.btn-md.btn-primary`) | Botón de acción principal / Guardar / Crear |
| `bg-emerald-50`, `border-slate-200`, `rounded-xl` | `.btn.btn-light-brand` | Acciones secundarias, Plantillas, Cancelar, Sincronizaciones |
| `bg-emerald-700`, `bg-green-600`, `rounded-xl` | `.btn.btn-success` | Confirmaciones de éxito o descarga oficial |
| `bg-red-700`, `bg-rose-600`, `rounded-xl` | `.btn.btn-danger` | Eliminaciones, bloqueos críticos, revocaciones |
| `rounded-xl shadow-lg` en grupo de exportación | `.btn-group` con `.btn.btn-light-brand` y `.dropdown-toggle-split` | Botones divididos con menú de opciones |
| Botón circular con clase manual | `.avatar-text.avatar-md` | Botones circulares de 38x38px para acciones rápidas |
| Botón cuadrado de icono | `.btn.btn-icon.btn-light-brand` | Botón cuadrado de 38x38px con borde sutil |
| Iconos FontAwesome con `text-[#FF5500]` | Feather Icons (`<i data-feather="..."></i>`) | Iconografía canónica del sistema |

### D. Botón Primario (`.btn.btn-primary`)
Azul Royal (`#3454d1`), fondo `#3454d1`, texto blanco `#ffffff`, hover `#2c47b2`, esquinas redondeadas de 3px, tipografía en mayúsculas:
```html
<button type="button" class="btn btn-primary">
    <span>Guardar Cambios</span>
</button>

<!-- Con icono Feather (Filtros / Actualizar / Nuevo) -->
<button type="button" onclick="cargarDatos()" class="btn btn-md btn-primary d-inline-flex align-items-center gap-2">
    <i data-feather="rotate-cw" style="width: 14px; height: 14px;"></i>
    <span>Actualizar Gráficos</span>
</button>
```

### E. Botón Soft / Light Brand (`.btn.btn-light-brand`)
Fondo transparente/blanco con borde `1px solid #dcdee4`, texto `#283c50`. Al interactuar (`:hover`, `:focus`, `:active`), el borde pasa a `#ced4da` y adquiere fondo `#ebeefa`:
```html
<button type="button" class="btn btn-light-brand">
    <span>Cancelar</span>
</button>

<!-- Filtro Secundario -->
<button type="button" class="btn btn-md btn-light-brand d-inline-flex align-items-center gap-2">
    <i data-feather="filter" style="width: 14px; height: 14px;"></i>
    <span>Filtrar</span>
</button>
```

### F. Botón de Icono Standalone (`.btn.btn-icon`)
Botón cuadrado de 38x38px con `padding: 11px`, alineación centrada y borde `#dcdee4`:
```html
<button type="button" class="btn btn-icon btn-light-brand" title="Imprimir reporte">
    <i data-feather="printer" style="width: 16px; height: 16px;"></i>
</button>
```

### G. Botón Dividido / Split Dropdown (`.btn-group`)
Para acciones de exportación o múltiples opciones:
```html
<div class="btn-group">
    <a href="..." class="btn btn-light-brand d-inline-flex align-items-center gap-2">
        <i data-feather="download" style="width: 14px; height: 14px;"></i>
        <span>Exportar Excel</span>
    </a>
    <button type="button" class="btn btn-light-brand dropdown-toggle dropdown-toggle-split" data-bs-toggle="dropdown" aria-expanded="false">
        <span class="visually-hidden">Opciones</span>
    </button>
    <div class="dropdown-menu dropdown-menu-end shadow-lg border-gray-200 p-2" style="width: 280px;">
        <a href="..." class="dropdown-item d-flex align-items-center gap-2 py-2 fs-12 fw-semibold rounded">
            <i data-feather="grid" class="text-primary" style="width: 14px; height: 14px;"></i>
            <span>Exportar Todo</span>
        </a>
    </div>
</div>
```

---

## 3. Catálogo de Pestañas y Navegación (Tabs System)

Duralux implementa tres patrones canónicos para navegación por pestañas en paneles y dashboards.

### A. Patrón 1: Cabecera de Tarjeta (`.customers-nav-tabs`)
Utilizado en cabeceras de vistas principales y módulos operativos (como Dotación, Perfiles o Clientes).

#### Estructura HTML:
```html
<div class="card border border-gray-200 rounded-3 shadow-sm mb-4 bg-white overflow-hidden" role="tablist">
    <div class="card-header p-0 bg-white border-bottom d-flex flex-column flex-sm-row align-items-sm-center justify-content-between px-3">
        <ul class="nav nav-tabs customers-nav-tabs border-0 mb-0" role="tablist">
            <li class="nav-item" role="presentation">
                <button type="button" id="tabBtnDirectorio" onclick="cambiarTabDotacion('directorio')" class="nav-link active d-inline-flex align-items-center gap-2" role="tab" aria-selected="true">
                    <i data-feather="users" style="width: 16px; height: 16px;"></i>
                    <span>Directorio de Personas</span>
                    <span class="badge bg-soft-primary text-primary ms-1.5">1,248</span>
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button type="button" id="tabBtnDashboard" onclick="cambiarTabDotacion('dashboard')" class="nav-link d-inline-flex align-items-center gap-2" role="tab" aria-selected="false">
                    <i data-feather="pie-chart" style="width: 16px; height: 16px;"></i>
                    <span>Dashboard y KPIs</span>
                </button>
            </li>
        </ul>
        <div class="fs-11 fw-semibold text-muted py-2 py-sm-0 pe-2">
            Navegación rápida: <kbd class="px-1.5 py-0.5 rounded bg-light border text-muted font-monospace fs-10">F1</kbd> Directorio / <kbd class="px-1.5 py-0.5 rounded bg-light border text-muted font-monospace fs-10">F2</kbd> Dashboard
        </div>
    </div>
</div>
```

#### Especificación CSS Computada:
- **Contenedor**: `.customers-nav-tabs { margin-bottom: -1px; }`
- **Tab Inactivo (`.nav-link`)**:
  - `border: none;`
  - `padding: 20px 30px;` (o `16px 24px` en barras densas)
  - `color: #283c50;`
  - `font-weight: 600;`
  - `border-radius: 0;`
  - `border-bottom: 3px solid transparent;`
  - `transition: all 0.3s ease;`
- **Tab Activo (`.nav-link.active`)**:
  - `color: #3454d1;`
  - `border-bottom: 3px solid #3454d1;`
  - `background-color: #3454d113;` (tinte azul suave `rgba(52, 84, 209, 0.075)`)
  - `transition: all 0.3s ease;`
- **Modo Oscuro (`html.app-skin-dark`)**:
  - Inactivo: `color: #fff !important; border-color: transparent !important;`
  - Activo: `color: #3454d1 !important; border-bottom-color: #3454d1 !important; background-color: #1c2438;`

### B. Patrón 2: Barra de Pestañas Flotante (`.nav-tabs-custom-style`)
Utilizado en subpáginas de propuestas, tareas y configuraciones (`.nav-tabs-wrapper`):
```html
<div class="nav-tabs-wrapper">
    <ul class="nav nav-tabs nav-tabs-custom-style" role="tablist">
        <li class="nav-item">
            <button class="nav-link active" data-bs-toggle="tab" data-bs-target="#tab1">General</button>
        </li>
        <li class="nav-item">
            <button class="nav-link" data-bs-toggle="tab" data-bs-target="#tab2">Auditoría</button>
        </li>
    </ul>
</div>
```

### C. Patrón 3: Pestañas de Métrica / Pipeline (`.sales-pipeline-tabs`)
Utilizado cuando las pestañas funcionan simultáneamente como tarjetas interactivas de KPIs:
- Borde dashed: `border: 1px dashed #dcdee4; background-color: #fff; border-radius: 5px; padding: 15px 30px;`
- Estado activo: `border: 1px dashed #91a1b6; color: #000;`

### D. Regla Obligatoria para JavaScript de Pestañas
**PROHIBIDO**: Manipular `tabBtn.className = "..."` concatenando cadenas de utilidades ad-hoc de Tailwind con `border-[#FF5500]` o `text-[#001E3D]`.
**OBLIGATORIO**: Alternar exclusivamente el estado de la clase `.active` y el atributo de accesibilidad:
```javascript
// Activar
tabBtn.classList.add('active');
tabBtn.setAttribute('aria-selected', 'true');

// Desactivar
tabBtn.classList.remove('active');
tabBtn.setAttribute('aria-selected', 'false');

// Si se usan Feather Icons dinámicos
if (typeof feather !== 'undefined') {
    feather.replace();
}
```

---

---

## 3. Arquitectura del Layout Duralux

```
<body>
  ├── <div class="nxl-menu-overlay"></div> (Overlay backdrop móvil)
  ├── <nav class="nxl-navigation"> (Sidebar 280px / 100px)
  ├── <header class="nxl-header"> (Cabecera fija 80px)
  └── <main class="nxl-container"> (Contenedor de contenidos)
        ├── <div class="content-area-header sticky-top"> (Barra de acción)
        └── <div class="nxl-content">
              └── <div class="main-content"> (Vistas Django)
```

### A. Barra Lateral (`.nxl-navigation`)
1. **Cabecera de Marca (`.m-header`)**:
   - Altura: 80px fijo con borde inferior y derecho.
   - Contiene el logo completo (`.logo.logo-lg`) y el isotipo para mini-sidebar (`.logo.logo-sm`).
2. **Mini-Sidebar (`html.minimenu`)**:
   - Cuando se colapsa la navegación, `html` adquiere la clase `.minimenu`.
   - `.nxl-navigation` reduce su ancho a `100px` con `overflow: hidden`.
   - `.logo-lg`, `.nxl-mtext`, `.nxl-arrow`, y los submenús `.nxl-submenu` se ocultan estrictamente (`display: none !important`).
   - `.logo-sm` se muestra centrado en `.m-header` (100px de ancho con `margin: 0 auto`).
   - **Centrado Perfecto de Iconos y Cajas Activas**:
     - `.nxl-item` en modo colapsado tiene `display: flex; justify-content: center; width: 100%`.
     - `.nxl-link` tiene `width: 48px; height: 44px; margin: 0 auto; display: flex; align-items: center; justify-content: center; border-radius: 8px`.
     - `.nxl-micon` tiene `margin: 0; width: 100%; height: 100%; display: flex; align-items: center; justify-content: center`.
     - Esto garantiza que tanto los iconos inactivos como la caja de fondo activa (`#eaebef` / `#ebeefa`) queden exactamente en el centro geométrico de la barra de 100px, sin desbordar ni desplazarse hacia la izquierda.
   - Al pasar el cursor por encima (`:hover`), la navegación se expande fluidamente a `280px` mostrando las etiquetas y submenús activos.
3. **Submenús (`.nxl-hasmenu`)**:
   - El contenedor del menú desplegable es `<li class="nxl-item nxl-hasmenu">`.
   - Al expandirse adquiere la clase `.nxl-trigger.active`.
   - **Prohibición de estilos inline**: Nunca colocar `style="display: block;"` en `<ul class="nxl-submenu">`; la visibilidad es gobernada exclusivamente por las clases de Duralux (`.nxl-trigger`).
   - La flecha `<span class="nxl-arrow">` rota 90° automáticamente.

### B. Cabecera Superior (`.nxl-header`) - Los 6 Controles Canónicos
1. **Search**: `<a class="nxl-head-link" data-bs-toggle="collapse" data-bs-target="#headerSearchCollapse"><i data-feather="search"></i></a>`
2. **Fullscreen**: Toggle interactivo `<i data-feather="maximize">` / `minimize`.
3. **Theme**: Toggle claro/oscuro `<i data-feather="moon">` / `sun` aplicando `html.app-skin-dark`.
4. **Horarios & Campaña ERP**: `<i data-feather="clock">` con `<span class="badge bg-success nxl-h-badge">2</span>`.
5. **Notificaciones**: `<i data-feather="bell">` con `<span class="badge bg-danger nxl-h-badge">3</span>`.
6. **Perfil de Usuario**: `<div class="dropdown-menu dropdown-menu-end nxl-h-dropdown nxl-user-dropdown">` (**siempre `<div>`, nunca `<ul>`**), con `.dropdown-header` vertical.
*(Nota: El selector de idioma fue deshabilitado y removido de la interfaz y configuración backend).*

### C. Barra de Acción Subheader (`.content-area-header`) - Los 5 Controles
1. Búsqueda circular: `<a class="avatar-text avatar-md"><i data-feather="search"></i></a>`
2. Anterior `<` circular: `<a class="avatar-text avatar-md"><i data-feather="chevron-left"></i></a>`
3. Siguiente `>` circular: `<a class="avatar-text avatar-md"><i data-feather="chevron-right"></i></a>`
4. Píldora Dropdown `NEWEST ▾`: `<button class="btn btn-light-brand btn-sm rounded-pill dropdown-toggle">NEWEST</button>`
5. Opciones `⋮` circular: `<a class="avatar-text avatar-md" data-bs-toggle="dropdown"><i data-feather="more-vertical"></i></a>`

---

## 4. Tarjetas y Paneles KPI

### A. Tarjeta KPI Métrica (`.short-info-card`)
```html
<div class="card border border-gray-200 rounded-2 p-4 shadow-sm hover:shadow transition bg-white">
    <div class="d-flex align-items-start justify-content-between mb-3">
        <div class="d-flex align-items-center gap-3">
            <div class="wd-45 ht-45 rounded-2 bg-soft-primary text-primary d-flex align-items-center justify-content-center shrink-0">
                <i data-feather="users" style="width: 20px; height: 20px;"></i>
            </div>
            <div>
                <div class="fs-22 fw-bold text-dark lh-1">1,248</div>
                <h6 class="fs-13 text-muted mb-0 mt-1">Colaboradores Activos</h6>
            </div>
        </div>
        <span class="badge bg-soft-success text-success fs-11">+12.4%</span>
    </div>
    <div class="pt-3 border-top border-gray-100">
        <div class="d-flex align-items-center justify-content-between fs-12 text-muted mb-1.5">
            <span>Meta de Cobertura</span>
            <span class="fw-bold text-dark">92%</span>
        </div>
        <div class="progress ht-3">
            <div class="progress-bar bg-primary" style="width: 92%;"></div>
        </div>
    </div>
</div>
```

---

## 5. Tablas y Formularios

### A. Tablas
- Contenedor: `<div class="card border-gray-200 shadow-sm overflow-hidden">`
- Tabla: `<table class="table table-hover align-middle mb-0">`
- Cabecera: `<thead class="table-light fs-11 text-uppercase fw-bold text-muted border-bottom">`
- Filas: `<tr class="border-bottom">` con hover azul suave `#f8faff`.

### B. Formularios
- Inputs: `.form-control` (borde `#e5e7eb`, font-size `13px`, texto `#283c50`).
- Foco: `border-color: #3454d1; box-shadow: 0 0 0 0.25rem rgba(52, 84, 209, 0.15);`
- Selects: `.form-select` (transformados automáticamente por `window.NimbusSearchableSelect` en filtros y listados).
- Checkboxes: `.form-check-input`

---

## 6. Estándar Oficial de Gráficos (ApexCharts) y Calendarios (Flatpickr) Duralux

Todo gráfico y selector de fecha en **Nimbus ERP** debe replicar con fidelidad exacta la estética de `https://duralux-react-dashboard.vercel.app/` utilizando el motor global `window.NimbusCharts` y `window.NimbusDatepicker` definidos en `core/templates/core/base.html`.

### A. Gráficos de Barras y Combinados (*Payment Record Style*)
- **Motor obligatorio:** **ApexCharts** (`window.NimbusCharts.render(...)`).
- **Geometría de barras:** `columnWidth: '30%'`, puntas redondeadas (`borderRadius: 6`, `borderRadiusApplication: 'end'`), sin borde (`stroke.width: 0`).
- **Paleta:** Serie principal `#3454d1`, serie comparativa/fondo `#e2e8f0` (y línea suave `curve: 'smooth'` en `rgba(203, 213, 225, 0.85)` detrás).
- **Ejes y grilla:** `grid.show: false` (sin líneas de grilla horizontales ni verticales), `xaxis.axisBorder.show: false`, `xaxis.axisTicks.show: false`, **crosshair vertical azul** (`#3454d1`, `1px`) al hacer hover.
- **Cabecera de tarjeta de gráfico:** `.duralux-chart-dots` (puntos `#ea4d4d`, `#ffa21d`, `#17c666`) + resumen inferior con `.duralux-stat-dashed` (`border: 1px dashed #e2e8f0`) y barra de progreso de `4px`.

### B. Gráficos de Área / Tendencia (*Tasks Completed Style*)
- `type: 'area'`, `stroke: { curve: 'smooth', width: 2.4 }`, degradado vertical suave (`opacityFrom: 0.28`, `opacityTo: 0.02`), `grid.show: false`, colores `#3454d1` (Primary), `#17c666` (Success) o `#ea4d4d` (Danger).

### C. Gráficos Donut / Pie (*Leads Overview Style*)
- **Paleta monocromática azul degradada:** `['#2541b2', '#3454d1', '#3b82f6', '#60a5fa', '#7dd3fc', '#93c5fd', '#bfdbfe', '#dbeafe']` (o paleta semántica Duralux para categorías nominales).
- `donut.size: '72%'`, `stroke.width: 0`, `dataLabels.enabled: false`, leyenda inferior con puntos circulares (`radius: 12`).

### D. Calendarios y Selectores de Fecha (*Flatpickr Duralux*)
- Todo `input[type="date"]` se inicializa globalmente con **Flatpickr** (`locale: 'es'`, `dateFormat: 'Y-m-d'`, `altFormat: 'd-m-Y'`, `disableMobile: true`), mostrando el calendario flotante Duralux (`.flatpickr-calendar`) con selección en `#3454d1` y rango en `#ebeefa`.
