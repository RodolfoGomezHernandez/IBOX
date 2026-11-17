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

## 2. Catálogo de Botones (Reglas Estrictas)

### A. Prohibición Absoluta de Botones Ad-Hoc Tailwind
Está terminantemente prohibido inventar botones con clases ad-hoc de Tailwind (`bg-[#001E3D]`, `bg-[#002e5d]`, `bg-[#FF5500]`, `bg-emerald-*`, `bg-indigo-*`, `rounded-xl`, `px-3.5 py-2`, `px-4 py-2`).

#### Tabla de Equivalencias Obligatorias:
| Elemento Ad-Hoc Prohibido | Clase Oficial Duralux | Propósito |
|---|---|---|
| `bg-[#001E3D]`, `bg-indigo-600`, `rounded-xl` | `.btn.btn-primary` | Botón de acción principal / Guardar / Crear |
| `bg-emerald-50`, `border-slate-200`, `rounded-xl` | `.btn.btn-light-brand` | Acciones secundarias, Plantillas, Cancelar, Sincronizaciones |
| `bg-emerald-700`, `bg-green-600`, `rounded-xl` | `.btn.btn-success` | Confirmaciones de éxito o descarga oficial |
| `bg-red-700`, `bg-rose-600`, `rounded-xl` | `.btn.btn-danger` | Eliminaciones, bloqueos críticos, revocaciones |
| `rounded-xl shadow-lg` en grupo de exportación | `.btn-group` con `.btn.btn-light-brand` y `.dropdown-toggle-split` | Botones divididos con menú de opciones |
| Botón circular con clase manual | `.avatar-text.avatar-md` | Botones circulares de 38x38px para acciones rápidas |
| Iconos FontAwesome con `text-[#FF5500]` | Feather Icons (`<i data-feather="..."></i>`) | Iconografía canónica del sistema |

### B. Botón Primario (`.btn.btn-primary`)
Azul Royal (`#3454d1`), esquinas redondeadas de 5px, tipografía Inter Semibold de 13px, sombra difusa suave:
```html
<button type="button" class="btn btn-primary">
    <span>Guardar Cambios</span>
</button>

<!-- Con icono Feather -->
<a href="..." class="btn btn-primary d-inline-flex align-items-center gap-2">
    <i data-feather="plus" style="width: 15px; height: 15px;"></i>
    <span>Nuevo Registro</span>
</a>
```

### C. Botón Soft / Light Brand (`.btn.btn-light-brand`)
Fondo blanco o gris suave con borde sutil `1px solid #e5e7eb` y texto `#283c50`. Al hover pasa a `#ebeefa` y texto `#3454d1`:
```html
<button type="button" class="btn btn-light-brand">
    <span>Cancelar</span>
</button>

<!-- Con icono Feather -->
<button type="button" class="btn btn-light-brand d-inline-flex align-items-center gap-2">
    <i data-feather="refresh-cw" style="width: 14px; height: 14px;"></i>
    <span>Sync Intranet</span>
</button>
```

### D. Botón Dividido / Split Dropdown (`.btn-group`)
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

### E. Tamaños y Formas de Botones
- **Normal / Default**: `.btn.btn-primary` (padding `9px 20px`, 13px)
- **Pequeño (Small)**: `.btn.btn-sm.btn-primary` o `.btn.btn-sm.btn-light-brand` (padding `6px 14px`, 12px)
- **Grande (Large)**: `.btn.btn-lg.btn-primary` (padding `12px 26px`, 14px)
- **Icono Cuadrado**: `.btn.btn-icon.btn-light-brand` (38x38px, radio 5px)
- **Icono Circular**: `.avatar-text.avatar-md` (38x38px circular con hover azul suave)
- **Píldora**: `.btn.btn-sm.btn-light-brand.rounded-pill` (como `NEWEST ▾`)

### F. Capa de Normalización Automática (CSS Safeguard)
Para garantizar consistencia incluso si persisten clases legadas en plantillas secundarias, `core/templates/core/base.html` cuenta con interceptores CSS que fuerzan automáticamente a cualquier botón con `bg-[#001E3D]`, `bg-[#FF5500]`, `bg-emerald-*`, o `rounded-xl` a renderizarse con el radio de borde oficial (5px), tipografía Inter y la paleta Duralux correspondiente.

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

### B. Cabecera Superior (`.nxl-header`) - Los 7 Controles
1. **Search**: `<a class="nxl-head-link" data-bs-toggle="collapse" data-bs-target="#headerSearchCollapse"><i data-feather="search"></i></a>`
2. **Language**: `<div class="dropdown nxl-h-item nxl-header-language">` con contenedor `<div class="dropdown-menu dropdown-menu-end nxl-h-dropdown nxl-language-dropdown">` y banderas en `.avatar-image.avatar-sm` (20x15px).
3. **Fullscreen**: Toggle interactivo `<i data-feather="maximize">` / `minimize`.
4. **Theme**: Toggle claro/oscuro `<i data-feather="moon">` / `sun` aplicando `html.app-skin-dark`.
5. **Horarios & Campaña ERP**: `<i data-feather="clock">` con `<span class="badge bg-success nxl-h-badge">2</span>`.
6. **Notificaciones**: `<i data-feather="bell">` con `<span class="badge bg-danger nxl-h-badge">3</span>`.
7. **Perfil de Usuario**: `<div class="dropdown-menu dropdown-menu-end nxl-h-dropdown nxl-user-dropdown">` (**siempre `<div>`, nunca `<ul>`**), con `.dropdown-header` vertical.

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
- Selects: `.form-select`
- Checkboxes: `.form-check-input`
