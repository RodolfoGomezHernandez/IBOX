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

---

## 5. Estructura Arquitectónica de Aplicaciones por Gerencia (Estricto)

1. **Jerarquía Oficial de Aplicaciones**:
   Todo nuevo desarrollo modular del ERP debe organizarse bajo el directorio contenedor `apps/` agrupado por Gerencias:
   - `apps/rrhh/`: Gerencia de Personas y Capital Humano (`dotacion/`, `reclutamiento/`, `remuneraciones/`, `asistencia/`, `talento/`).
   - `apps/operaciones/`: Gerencia de Operaciones y Cadena de Suministro (`faenas/`, `inventario/`, `compras/`, `produccion/`).
   - `apps/finanzas/`: Gerencia de Finanzas y Contabilidad (`contabilidad/`, `tesoreria/`, `facturacion_sii/`, `presupuestos/`).
   - `apps/comercial/`: Gerencia Comercial (`crm/`, `ventas/`).
   - `core/`: Núcleo transversal de la empresa (Autenticación, Jerarquía Delegada, Permisos, Auditoría Global, Multi-empresa).
2. **Definición Previa Obligatoria de Ubicación**:
   - **Antes de escribir una sola línea de código, modelo o vista**, el agente o desarrollador **DEBE definir y explicitar en qué gerencia (`apps/<gerencia>/`) y en qué módulo/aplicación específica quedará ubicado**.
   - Queda estrictamente prohibido crear aplicaciones sueltas en la raíz del proyecto o mezclar responsabilidades de distintas gerencias.
3. **Estructura Interna Estandarizada**:
   Cada aplicación dentro de una gerencia debe mantener una separación limpia por capas:
   - `models/` o `models.py`: Capa de Dominio (Entidades de BD).
   - `views/`: Capa de Presentación (Controladores modulares en paquete `views/`, nunca archivos monolíticos).
   - `services/`: Capa de Negocio y Casos de Uso (Lógica transaccional pesada, validaciones e integraciones).
   - `forms/`: Formularios Django y validaciones de entrada.
   - `templates/<modulo>/`: Plantillas Duralux / Bootstrap 5.3 + Feather Icons.
   - `tests/`: Pruebas unitarias y de integración.

---

## 6. Higiene del Repositorio y Eliminación Obligatoria de Archivos de Prueba

1. **Eliminación Inmediata de Artefactos de Prueba**:
   - Cada vez que un agente o desarrollador ejecute pruebas, scripts temporales, utilidades de testing, generadores de datos o bases de datos efímeras, **DEBEN SER ELIMINADOS INMEDIATAMENTE tras su ejecución**.
   - Queda estrictamente prohibido dejar archivos de prueba sueltos, scripts de verificación temporal (`test_*.py`, `temp_*`, `.bak`, `.dump`, `.log`) en el repositorio o confirmados en commits.
2. **Saneamiento Continuo**:
   - Ningún remanente de código o textos provenientes de desarrollos anteriores o prototipos (*"People Analytics"*, *"Aurora"*) puede persistir en archivos del proyecto.
   - La suite de tests oficial debe residir exclusivamente en la carpeta `tests/` designada para cada módulo o en los archivos de test formales de Django.
