# Sistema de Diseño Oficial - BOPS UI/UX (Business Operations Platform Suite)

Guía de referencia visual, filosofía de interfaz, arquitectura de componentes y patrones front-end para **BOPS** (*Business Operations Platform Suite* — **BOPS ERP**), construido sobre la base limpia de **Duralux / Bootstrap 5.3**.

---

## 0. Principio Rector: "Menos es Más" (Interfaz Limpia y Sencilla)

Toda vista, tarjeta, tabla o formulario de **BOPS** debe regirse por la regla de **Menos es Más**:

1. **Claridad inmediata**: El usuario debe identificar la acción principal y el estado de la pantalla en menos de 3 segundos.
2. **Un solo foco por pantalla**: Máximo **1 botón primario** (`.btn.btn-primary`) por vista o modal. Las acciones complementarias van en `.btn.btn-light-brand` o agrupadas en un menú desplegable.
3. **Cero ruido visual**: Evitar tarjetas anidadas innecesariamente, bordes duplicados, sombras intensas, degradados estridentes, textos de relleno o acumulación de badges decorativos.
4. **Espacios en blanco respirables**: Preferir aire y alineación precisa sobre densidad excesiva. Usar superficies blancas (`#ffffff`) con bordes suaves (`1px solid #e6ebf2`) sobre un lienzo neutro (`#f5f7fb`).
5. **Divulgación progresiva**: Mostrar solo las columnas, filtros y controles esenciales para operar; relegar configuraciones o flujos secundarios a modales o pestañas limpias.
6. **Animación con propósito**: Toda microinteracción debe ser breve (`150–250ms`) y funcional. En pantallas de carga, usar exclusivamente la animación oficial **BOPS Ensamblaje Modular**.

---

## 1. Identidad Visual, Logotipos y Tokens de Color

### A. Identidad Gráfica BOPS (Concepto "B" Modular)
El isotipo oficial de **BOPS** es una letra **B** geométrica formada por **4 bloques modulares** (en representación de las gerencias integradas del ERP: Personas/RRHH, Operaciones, Finanzas y Comercial):
- **Logo Completo (Fondos Claros):** `/static/core/img/bops_logo_full.svg`
- **Isotipo / Favicon SVG / Mini-Sidebar:** `/static/core/img/bops_logo_symbol.svg`
- **Logo Completo (Modo Oscuro / Fondos Navy `#0f172a`):** `/static/core/img/bops_logo_white.svg`
- **Versiones Raster (PDFs / ReportLab / App Icons):** `bops_logo.png`, `bops_symbol.png`, `favicon.ico`, `favicon.png`, `apple-touch-icon.png`

### B. Paleta de Colores Oficial
| Token | Variable CSS | HEX | Uso |
|---|---|---|---|
| **Primary (Royal Blue)** | `--bops-primary` / `--duralux-primary` | `#3454d1` | Acción principal, enlaces activos, bloque modular BOPS |
| **Primary Hover** | `--bops-primary-hover` | `#2a44a8` | Estados hover de elementos primarios |
| **Primary Light** | `--bops-primary-light` | `#6080f5` | Acento modular del isotipo BOPS y detalles sutiles |
| **Primary Soft** | `--bops-primary-soft` | `#ebeefa` | Fondo suave para estados activos, hover de botones light y badges |
| **Brand Navy** | `--bops-navy` | `#0f172a` | Isotipo principal, modo oscuro y énfasis corporativo |
| **Dark (Titulares)** | `--bops-dark` / `--duralux-dark` | `#283c50` | Encabezados h1-h6, valores KPI, texto principal |
| **Secondary** | `--bops-secondary` | `#64748b` | Texto secundario, subtítulos, iconos neutrales |
| **Body BG** | `--bops-bg` | `#f5f7fb` | Fondo neutro limpio de la aplicación |
| **Border** | `--bops-border` | `#e6ebf2` | Bordes sutiles de tarjetas, tablas y divisores |
| **Success** | `--duralux-success` | `#17c666` | Estados activos y confirmaciones |
| **Warning** | `--duralux-warning` | `#ffa21d` | Estados pendientes y alertas preventivas |
| **Danger** | `--duralux-danger` | `#ea4d4d` | Errores, alertas críticas y bloqueos |
| **Info** | `--duralux-info` | `#3dc7be` | Métricas operacionales |

### C. Parejas Soft / Pastel (Badges y Píldoras)
- **Primary Soft**: `.badge.bg-soft-primary.text-primary` (`bg: #ebeefa; color: #3454d1; border: 1px solid #dae0f7;`)
- **Success Soft**: `.badge.bg-soft-success.text-success` (`bg: #e1fbed; color: #17c666; border: 1px solid #b3f6d1;`)
- **Warning Soft**: `.badge.bg-soft-warning.text-warning` (`bg: #ffebd0; color: #ffa21d; border: 1px solid #ffddac;`)
- **Danger Soft**: `.badge.bg-soft-danger.text-danger` (`bg: #fdeded; color: #ea4d4d; border: 1px solid #fbdfdf;`)
- **Info Soft**: `.badge.bg-soft-info.text-info` (`bg: #dbf5f3; color: #3dc7be; border: 1px solid #c4eeeb;`)

### D. Tipografía e Iconografía
- **Fuente**: `Inter` (pesos 300, 400, 500, 600, 700, 800), escala raíz global al `90%`.
- **Iconos**: **Feather Icons** (`<i data-feather="..."></i>`), grosor de trazo `stroke-width: 2`.

---

## 2. Animación Oficial de Carga: BOPS Ensamblaje Modular

Toda pantalla de carga bloqueante, envío de formularios pesados o indicador de procesamiento en **BOPS** utiliza el componente global **`window.BopsLoader`** (definido en `core/templates/core/base.html`).

### A. Comportamiento Visual
- **Isotipo animado SVG**: Los 4 bloques modulares de la letra **B** ingresan suavemente desde posiciones desplazadas (`±7px`) y encajan en una sola pieza con curva `cubic-bezier(0.22, 1, 0.36, 1)` en ciclos de `2.2s`.
- **Soporte Claro / Oscuro automático**: En modo claro el bloque vertical usa `#0f172a`; en modo oscuro (`html.app-skin-dark`) cambia automáticamente a `#ffffff`.
- **Tarjeta minimalista**: Fondo limpio, sin adornos, con título, subtítulo breve, barra de progreso delgada (`4px`) y lista discreta de pasos cuando corresponde.

### B. Uso Programático (`window.BopsLoader`)
```javascript
// Mostrar overlay global de carga
window.BopsLoader.show({
    title: 'Guardando registros...',
    subtitle: 'Por favor espera un momento.',
    steps: [
        'Validando datos...',
        'Actualizando base de datos...',
        'Finalizando...'
    ]
});

// Ocultar overlay
window.BopsLoader.hide();
```

### C. Micro-Loader Inline (Botones y Tarjetas)
Para estados de carga locales dentro de botones o paneles, usar el helper global `window.BopsLoader.createInlineSvg(size)` o la clase `.bops-loader-assemble` sobre el SVG de 4 bloques.

---

## 3. Catálogo de Botones (Reglas Estrictas Duralux / Bootstrap 5)

### A. Escala Canónica de Tamaños
| Clase Duralux | Uso Típico |
|---|---|
| `.btn-sm` | Acciones en tablas, píldoras compactas, subcabeceras |
| `.btn-md` | Filtros de fecha, acciones secundarias de barra |
| `.btn` (Default) | Botones de formulario estándar, guardar, crear |
| `.btn-lg` | Llamados a la acción prominentes, modales principales |

### B. Prohibición Absoluta de Botones Ad-Hoc Tailwind
Está terminantemente prohibido inventar botones con utilidades ad-hoc de Tailwind (`bg-[#001E3D]`, `bg-[#002e5d]`, `bg-[#FF5500]`, `bg-emerald-*`, `bg-indigo-*`, `rounded-xl`, `px-3.5 py-2`, `px-4 py-2`).

| Elemento Ad-Hoc Prohibido | Clase Oficial BOPS / Duralux | Propósito |
|---|---|---|
| `bg-[#001E3D]`, `bg-indigo-600`, `rounded-xl` | `.btn.btn-primary` | Acción principal única / Guardar / Crear |
| `bg-emerald-50`, `border-slate-200`, `rounded-xl` | `.btn.btn-light-brand` | Acciones secundarias, Plantillas, Cancelar |
| `bg-emerald-700`, `bg-green-600`, `rounded-xl` | `.btn.btn-success` | Confirmaciones de éxito o descarga oficial |
| `bg-red-700`, `bg-rose-600`, `rounded-xl` | `.btn.btn-danger` | Eliminaciones, bloqueos críticos, revocaciones |
| Grupo de exportación manual | `.btn-group` + `.btn.btn-light-brand` + `.dropdown-toggle-split` | Botones divididos con menú de opciones |
| Botón circular manual | `.avatar-text.avatar-md` | Botones circulares de 38x38px |
| Botón cuadrado de icono | `.btn.btn-icon.btn-light-brand` | Botón cuadrado de 38x38px |
| Iconos FontAwesome tintados inline | `<i data-feather="..."></i>` | Iconografía canónica del sistema |

---

## 4. Catálogo de Pestañas y Navegación (Tabs System)

- **Cabecera de Tarjeta**: `.customers-nav-tabs` (pestaña activa con `color: #3454d1`, borde inferior `3px solid #3454d1` y tinte `rgba(52, 84, 209, 0.075)`).
- **Barra Flotante**: `.nav-tabs-custom-style` dentro de `.nav-tabs-wrapper`.
- **Regla JS obligatoria**: Alternar exclusivamente `.active` y `aria-selected`, invocando `feather.replace()` si se insertan iconos dinámicos.

---

## 5. Arquitectura del Layout

```
<body>
  ├── <div class="nxl-menu-overlay"></div> (Overlay backdrop móvil)
  ├── <nav class="nxl-navigation"> (Sidebar 280px / 100px colapsado)
  ├── <header class="nxl-header"> (Cabecera fija 80px)
  └── <main class="nxl-container"> (Contenedor de contenidos)
        └── <div class="nxl-content">
              └── <div class="main-content"> (Vistas Django)
```

### A. Barra Lateral (`.nxl-navigation`)
- En modo expandido muestra `/static/core/img/bops_logo_full.svg` (y automáticamente `/static/core/img/bops_logo_white.svg` en modo oscuro).
- En modo colapsado (`html.minimenu`, `100px`) muestra centrado `/static/core/img/bops_logo_symbol.svg` y centra geométricamente los iconos de primer nivel.
- Al pasar el cursor por encima (`:hover`), se expande fluidamente a `280px`.

### B. Cabecera Superior (`.nxl-header`)
Controles canónicos limpios: Búsqueda desplegable, Pantalla completa, Tema Claro/Oscuro (`bops-theme`), Temporada/Horarios, Notificaciones y Menú de Perfil (`<div class="dropdown-menu ...">`, nunca `<ul>`).

---

## 6. Tarjetas, Tablas y Formularios

- **Tarjetas KPI**: Bordes suaves (`#e6ebf2`), radio `6px`, números con `font-variant-numeric: tabular-nums`, sin sombras pesadas ni saturación de textos.
- **Tablas**: Contenedor `.card.border-gray-200.shadow-sm.overflow-hidden`, cabecera `.table-light.fs-11.text-uppercase.fw-bold.text-muted`, hover sutil `rgba(52, 84, 209, 0.03)`.
- **Formularios**: `.form-control`, `.form-select` (transformados automáticamente por `window.BopsSearchableSelect` en filtros y listados con 6+ opciones), inputs de RUT formateados en vivo por `window.formatearRutChileno`.

---

## 7. Estándar Oficial de Gráficos (ApexCharts) y Calendarios (Flatpickr)

Todo gráfico y selector de fecha en **BOPS ERP** utiliza los motores globales **`window.BopsCharts`** y **`window.BopsDatepicker`** definidos en `core/templates/core/base.html`:

- **Barras y Combinados**: `columnWidth: '30%'`, `borderRadius: 6`, `grid.show: false`, crosshair vertical `#3454d1`, serie principal `#3454d1`.
- **Área / Tendencia**: `type: 'area'`, `curve: 'smooth'`, degradado vertical suave (`0.28 → 0.02`), `grid.show: false`.
- **Donut / Pie**: Paleta azul degradada (`#2541b2` a `#dbeafe`) o semántica, `donut.size: '72%'`, `stroke.width: 0`, leyenda inferior limpia.
- **Calendarios Flatpickr**: Inicialización automática sobre `input[type="date"]` (`locale: 'es'`, `dateFormat: 'Y-m-d'`, `altFormat: 'd-m-Y'`, `disableMobile: true`).
