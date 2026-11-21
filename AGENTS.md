# Reglas Operativas del Agente - Nimbus Enterprise ERP

Este documento establece las **Directivas Arquitectónicas, Operativas y de Desarrollo** para agentes de IA y desarrolladores en el repositorio **Nimbus ERP**.

---

## 1. Identidad de Marca y Naming (Estricto)

- **Nombre Oficial Único**: **Nimbus ERP** o **Nimbus Enterprise ERP**.
- **Prohibición Total**: Bajo ninguna circunstancia se debe reintroducir o mencionar *"People Analytics"*, *"Aurora Australis"* o *"Aurora HR"* en código, plantillas, títulos, correos, nombres de archivos, documentación o interfaces de usuario.
- **Logotipos Oficiales**:
  - Logo Principal Completo: `/static/core/img/nimbus_logo_full.svg`
  - Símbolo Isotipo: `/static/core/img/nimbus_logo_symbol.svg`
  - Variante Blanca: `/static/core/img/nimbus_logo_white.svg`
  - Favicons: `/static/core/img/favicon.ico`, `favicon.png`, `apple-touch-icon.png`

---

## 2. Cumplimiento Front-End y Sistema de Diseño

Todo cambio, vista o componente de interfaz **DEBE** apegarse estrictamente a la especificación detallada en:
👉 **[DESIGN_SYSTEM.md](file:///c:/Nimbus/DESIGN_SYSTEM.md)**

### Directivas Esenciales de Front-End:
1. **Hoja de Estilo Principal**: `core/static/core/css/duralux.css` (Bootstrap 5.3 + Duralux SCSS Framework compilado oficial).
2. **Prohibición Total de Botones Ad-Hoc Tailwind**:
   - Bajo ninguna circunstancia un agente o desarrollador debe construir botones usando utilidades de Tailwind (`bg-[#001E3D]`, `bg-[#FF5500]`, `bg-emerald-*`, `bg-indigo-*`, `rounded-xl`, `px-3.5 py-2`, `px-4 py-2`).
   - Todo botón, enlace de acción o control interactivo **DEBE** emplear exclusivamente las clases canónicas Duralux/Bootstrap 5:
     - Primario (Azul Royal `#3454d1`, radio 5px, Inter Semibold 13px): `.btn.btn-primary`
     - Secundario / Soft / Cancelar / Exportar / Sync: `.btn.btn-light-brand`
     - Éxito / Confirmación: `.btn.btn-success`
     - Peligro / Eliminar / Bloquear: `.btn.btn-danger`
     - Botones Divididos (Split): `<div class="btn-group">` con `.btn.btn-light-brand` y `.dropdown-toggle-split`
     - Iconos circulares: `.avatar-text.avatar-md`
     - Iconos cuadrados: `.btn.btn-icon.btn-light-brand`
   - Los iconos dentro de botones deben ser **Feather Icons** (`<i data-feather="..."></i>`), nunca FontAwesome con tintes inline (`text-[#FF5500]`).
3. **Iconografía Oficial**: **Feather Icons** (`<i data-feather="..."></i>`), invocando `feather.replace()` en la carga o mutación dinámica del DOM.
4. **Tailwind CSS**: Se utiliza únicamente para espaciados y utilidades secundarias, con `corePlugins: { preflight: false }` para evitar sobrescribir los estilos de Duralux/Bootstrap.
5. **Estructura de Dropdowns**: Los menús desplegables de la cabecera superior (`.nxl-h-dropdown`) deben ser contenedores `<div>`, **nunca `<ul>`**, para evitar que la regla nativa de flexbox de la cabecera los distorsione horizontalmente.

---

## 3. Protocolo de Ejecución y Entorno de Desarrollo

- **Entorno Virtual Oficial**:
  - Windows: `C:\Nimbus\venv\Scripts\python.exe` (o `.\venv\Scripts\python.exe`)
- **Módulo de Configuración Django (SETTINGS)**:
  - `DJANGO_SETTINGS_MODULE = 'nimbus_project.settings.local'`
- **Aprovisionamiento Obligatorio de Base de Datos en Worktrees**:
  - Al crear o inicializar cualquier nuevo *git worktree*, **SIEMPRE se debe copiar la base de datos de desarrollo** desde la raíz `C:\Nimbus\db.sqlite3` hacia el worktree (`.\db.sqlite3`).
  - Debido a que `db.sqlite3` está excluido en `.gitignore`, un worktree nuevo sin esta copia genera un archivo SQLite de 0 bytes, provocando errores `OperationalError: no such table: auth_user` en el login.
- **Comandos de Gestión**:
  - Para migraciones: `.\venv\Scripts\python.exe manage.py migrate`
  - Para chequeo del sistema: `.\venv\Scripts\python.exe manage.py check`
  - Para pruebas unitarias: `.\venv\Scripts\python.exe manage.py test`

---

## 4. Seguridad, Permisos y Datos

1. **Permisos Granulares**:
   - Toda vista y acción sensible debe ser validada mediante el sistema centralizado de permisos en `core/permissions.py`.
   - En plantillas, validar visibilidad con el filtro `{% if request.user|tiene_permiso:"modulo.permiso" or request.user.is_superuser %}`.
2. **Protección CSRF**:
   - Todo formulario POST debe incluir `{% csrf_token %}`.
   - Peticiones AJAX / Fetch deben incluir el encabezado `X-CSRFToken` recuperado mediante la función global `getCsrfToken()`.
3. **Auditoría**:
   - Cambios de estado en dotación, bloqueos o modificaciones en postulaciones deben registrar trazabilidad en los servicios de auditoría del ERP.
