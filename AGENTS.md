# Reglas Operativas del Agente - BOPS (Business Operations Platform Suite)

Este documento establece las **Directivas Arquitectónicas, Operativas y de Desarrollo** para agentes de IA y desarrolladores en el repositorio **BOPS** (*Business Operations Platform Suite* — **BOPS ERP**).

---

## 1. Identidad de Marca y Naming (Estricto)

- **Nombre Oficial Único**: **BOPS** (*Business Operations Platform Suite*), **BOPS ERP** o **BOPS Enterprise ERP**.
- **Significado Oficial**: **B**usiness **O**perations **P**latform **S**uite — plataforma integral que une las gerencias y módulos operativos en un solo sistema.
- **Prohibición Total**: Bajo ninguna circunstancia se debe reintroducir o mencionar *"Nimbus"*, *"Nimbus ERP"*, *"People Analytics"*, *"Aurora"*, *"Aurora Australis"* o *"Aurora HR"* en código, plantillas, títulos, correos, nombres de archivos, carpetas, enlaces, documentación o interfaces de usuario.
- **Logotipos Oficiales (Concepto "B" Modular — 4 Bloques de Gerencia)**:
  - Logo Principal Completo: `/static/core/img/bops_logo_full.svg`
  - Símbolo Isotipo (Mini-Sidebar y Favicon SVG): `/static/core/img/bops_logo_symbol.svg`
  - Variante Blanca (Modo Oscuro / Fondos Navy `#0f172a`): `/static/core/img/bops_logo_white.svg`
  - Versiones Raster (PDFs / Reportes): `/static/core/img/bops_logo.png`, `/static/core/img/bops_symbol.png`
  - Favicons: `/static/core/img/favicon.ico`, `/static/core/img/favicon.png`, `/static/core/img/apple-touch-icon.png`
- **Animación Oficial de Carga**: **BOPS Ensamblaje Modular** (`window.BopsLoader` y clase SVG `.bops-loader-assemble`), donde los 4 bloques geométricos de la letra **B** se ensamblan suavemente.

---

## 2. Cumplimiento Front-End, Sistema de Diseño y Regla "Menos es Más"

Todo cambio, vista o componente de interfaz **DEBE** apegarse estrictamente a la especificación detallada en:
👉 **[DESIGN_SYSTEM.md](file:///c:/BOPS/DESIGN_SYSTEM.md)**

### Regla Rectora de Diseño: "Menos es Más" (Interfaz Limpia y Sencilla)
1. **Claridad y Simplicidad ante Todo**: Cada pantalla debe tener un propósito evidente en menos de 3 segundos. Eliminar ruido visual, decoraciones innecesarias, texto repetitivo, bordes dobles, sombras pesadas y badges ornamentales.
2. **Jerarquía Visual Única**:
   - Máximo **1 acción primaria** (`.btn.btn-primary`) por vista, tarjeta o modal.
   - Todas las acciones secundarias deben usar `.btn.btn-light-brand` o agruparse en un menú desplegable discreto (`.btn-group` / dropdown).
3. **Espacio en Blanco Respirable**: Usar separaciones consistentes y tarjetas sobrias (`border: 1px solid #e6ebf2`, fondos blancos limpios sobre superficie `#f5f7fb`), evitando comprimir bloques o apilar recuadros anidados sin necesidad.
4. **Divulgación Progresiva**: Mostrar únicamente los campos, columnas y controles esenciales para la tarea principal; delegar opciones avanzadas, cargas masivas o configuraciones secundarias a modales, pestañas limpias o paneles colapsables.
5. **Consistencia Cromática y Tipográfica**:
   - Paleta base disciplinada: **Azul Royal (`#3454d1`)** como único color de acento interactivo, **Navy Profundo (`#0f172a` / `#283c50`)** para titulares, y grises neutros (`#64748b`, `#e6ebf2`, `#f5f7fb`) para estructura.
   - Colores semánticos (`success`, `warning`, `danger`, `info`) reservados exclusivamente para estados reales de negocio.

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
4. **Tailwind CSS**: Se utiliza únicamente para espaciados y utilidades de layout secundarias, con `corePlugins: { preflight: false }` para evitar sobrescribir los estilos de Duralux/Bootstrap.
5. **Estructura de Dropdowns**: Los menús desplegables de la cabecera superior (`.nxl-h-dropdown`) deben ser contenedores `<div>`, **nunca `<ul>`**, para evitar que la regla nativa de flexbox de la cabecera los distorsione horizontalmente.
6. **Gráficos, Calendarios y Carga Oficiales BOPS**:
   - Todo gráfico debe renderizarse con **ApexCharts** (`window.BopsCharts`) siguiendo exactamente el estándar de `DESIGN_SYSTEM.md`.
   - Todo campo de fecha debe respetar la inicialización global **Flatpickr** (`window.BopsDatepicker`).
   - Toda pantalla de carga bloqueante o transición pesada debe usar el componente oficial **`window.BopsLoader`** con la animación SVG **BOPS Ensamblaje Modular**.
7. **Escala Tipográfica Global (90%)**: El tamaño base raíz del sistema está fijado en `html { font-size: 90%; }` en `core/templates/core/base.html` para mantener una densidad visual cómoda y compacta en todo el ERP.
8. **Preservación de Contexto y Posición al Guardar**: Al guardar o actualizar un dato, se debe mantener al usuario en la **misma vista, pestaña y posición de scroll** (sin redirigir a pantallas principales ni perder el punto de trabajo), mostrando la pantalla de carga bloqueante global (`window.BopsLoader`) cuando el proceso lo requiera.

---

## 3. Protocolo de Ejecución y Entorno de Desarrollo

- **Entorno Virtual Oficial**:
  - Windows: `.\venv\Scripts\python.exe` (raíz actual del repositorio)
- **Módulo de Configuración Django (SETTINGS)**:
  - `DJANGO_SETTINGS_MODULE = 'bops_project.settings.local'`
- **Aprovisionamiento Obligatorio de Base de Datos en Worktrees**:
  - Al crear o inicializar cualquier nuevo *git worktree*, **SIEMPRE se debe copiar la base de datos de desarrollo** desde la raíz del repositorio (`db.sqlite3`) hacia el worktree (`.\db.sqlite3`).
  - Debido a que `db.sqlite3` está excluido en `.gitignore`, un worktree nuevo sin esta copia genera un archivo SQLite de 0 bytes, provocando errores `OperationalError: no such table: auth_user` en el login.
- **Comandos de Gestión**:
  - Para migraciones: `.\venv\Scripts\python.exe manage.py migrate`
  - Para chequeo del sistema: `.\venv\Scripts\python.exe manage.py check`
  - Para pruebas unitarias: `.\venv\Scripts\python.exe manage.py test`

---

## 4. Seguridad, Permisos y Protección de Datos

### 4.1 Cero Secretos Expuestos y Gestión de Credenciales
1. **Prohibición Total de Hardcoding**:
   - NUNCA escribir contraseñas, API keys, tokens JWT, llaves privadas, certificados ni el `SECRET_KEY` de Django en código fuente, plantillas, scripts de migración o comentarios.
2. **Consumo Exclusivo por Entorno**:
   - Todo secreto o credencial debe obtenerse mediante variables de entorno (`os.environ`, `python-decouple` o `django-environ`).
3. **Aislamiento en Control de Versiones**:
   - Archivos `.env`, claves `.pem`, `.key`, certificados y bases de datos locales (`*.sqlite3`, `*.sql`) deben permanecer estrictamente ignorados en `.gitignore`.
4. **Sanitización de Salidas y Logs**:
   - Prohibido registrar en logs de consola o archivos payloads crudos que contengan contraseñas, números de tarjeta, DNI/RUT sin anonimizar o cabeceras `Authorization`.

### 4.2 Prevención de Inyecciones (SQLi, Command Injection, Path Traversal)
1. **SQL Injection (SQLi)**:
   - Uso prioritario del **ORM de Django** (`filter`, `exclude`, `get`, etc.).
   - **Prohibición de concatenación en SQL crudo**: Queda estrictamente prohibido usar f-strings, formateo `%` o concatenación con `+` en `raw()` o `cursor.execute()`. Si se requiere SQL nativo, usar SIEMPRE parámetros enlazados:
     ```python
     # CORRECTO:
     cursor.execute("SELECT id FROM core_empleado WHERE rut = %s", [rut_usuario])
     # VULNERABLE (PROHIBIDO):
     cursor.execute(f"SELECT id FROM core_empleado WHERE rut = '{rut_usuario}'")
     ```
2. **Inyección de Comandos del Sistema Operativo**:
   - Nunca ejecutar comandos usando `os.system()` o `subprocess` con `shell=True` pasando variables provistas por el usuario. Emplear listas de argumentos validadas (`subprocess.run(["comando", arg1, arg2], check=True)`).
3. **Path Traversal**:
   - Prohibido concatenar directamente nombres de archivo proporcionados por el usuario a rutas del sistema de archivos. Validar y normalizar rutas para impedir secuencias de escape (`../`).

### 4.3 Seguridad Front-End y Web (XSS, CSRF, Clickjacking)
1. **Cross-Site Scripting (XSS)**:
   - **Prohibición de `|safe` sin sanitización**: El filtro de plantilla `|safe` no debe aplicarse a variables ingresadas por usuarios o fuentes externas a menos que se hayan sanitizado mediante librerías comprobadas (ej. `bleach`).
   - **Inyección en Scripts**: Al transferir datos desde Django a scripts JavaScript, usar exclusivamente la etiqueta `{{ variable|json_script:"id-script" }}` en lugar de interpolar variables directamente en bloques `<script>`.
2. **Protección CSRF**:
   - Todo formulario HTML con método `POST`, `PUT` o `DELETE` debe incluir `{% csrf_token %}`.
   - Toda llamada AJAX / Fetch debe enviar el encabezado `X-CSRFToken` recuperado mediante `getCsrfToken()`.
   - Prohibido usar `@csrf_exempt` salvo en webhooks externos expresamente requeridos y protegidos por validación de firma criptográfica (HMAC-SHA256).
3. **Cabeceras de Seguridad y Clickjacking**:
   - Mantener activas las cabeceras `X-Frame-Options`, `Content-Security-Policy` (CSP) y `X-Content-Type-Options: nosniff` a través del middleware de seguridad de Django.

### 4.4 Control de Acceso y Prevención de BOLA / IDOR
1. **Aislamiento Multitenant / Empresa (Anti-IDOR)**:
   - Al consultar o manipular registros mediante IDs o UUIDs recibidos en URLs o parámetros, **nunca** confiar únicamente en la clave primaria. Validar siempre la pertenencia al contexto del usuario autenticado:
     ```python
     # CORRECTO:
     empleado = get_object_or_404(Empleado, pk=empleado_id, empresa=request.user.empresa_activa)
     # VULNERABLE A IDOR:
     empleado = get_object_or_404(Empleado, pk=empleado_id)
     ```
2. **Permisos Granulares**:
   - Toda vista y acción sensible debe ser validada mediante el sistema centralizado de permisos en `core/permissions.py`.
   - En plantillas, controlar la visualización mediante:
     `{% if request.user|tiene_permiso:"modulo.permiso" or request.user.is_superuser %}`.

### 4.5 Carga Segura de Archivos
1. **Validación de Contenido Real**:
   - No validar archivos basándose únicamente en la extensión o el encabezado `Content-Type` del cliente. Verificar la firma de bytes mágicos del archivo.
2. **Almacenamiento Seguro**:
   - Generar nombres de archivo únicos (ej. UUID) al almacenar y asegurar que el directorio de carga no permita la ejecución directa de scripts (`.py`, `.sh`, `.php`, `.exe`, `.html`).

### 4.6 Prevención de SSRF (Server-Side Request Forgery)
1. **Restricción de Peticiones Salientes**:
   - Si el sistema realiza peticiones HTTP salientes basadas en URLs configuradas por usuarios, validar contra una lista blanca estricta de dominios permitidos.
   - Bloquear terminantemente conexiones hacia IPs privadas o locales (`127.0.0.1`, `localhost`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, y metadatos cloud `169.254.169.254`).

### 4.7 Auditoría y Trazabilidad
1. **Registro Obligatorio de Eventos Críticos**:
   - Cambios de estado en dotación, bloqueos de personal, asignación de permisos sensibles y modificaciones en postulaciones deben registrar trazabilidad inmutable en los servicios de auditoría del ERP.

---

## 5. Estructura Arquitectónica de Aplicaciones por Gerencia (Estricto)

1. **Jerarquía Oficial de Aplicaciones**:
   Todo nuevo desarrollo modular del ERP debe organizarse bajo el directorio contenedor `apps/` agrupado por Gerencias:
   - `apps/administracion_finanzas/` y `apps/rrhh/`: Gerencia de Personas y Capital Humano (`dotacion/`, `reclutamiento/`, `remuneraciones/`, `asistencia/`, `talento/`).
   - `apps/operaciones/`: Gerencia de Operaciones y Cadena de Suministro (`faenas/`, `inventario/`, `compras/`, `produccion/`).
   - `apps/finanzas/`: Gerencia de Finanzas y Contabilidad (`contabilidad/`, `tesoreria/`, `facturacion_sii/`, `presupuestos/`).
   - `apps/comercial/`: Gerencia Comercial (`crm/`, `ventas/`).
   - `core/`: Núcleo transversal de la empresa (Autenticación, Jerarquía Delegada, Permisos, Auditoría Global, Multi-empresa).
   - `bops_project/`: Configuración raíz del proyecto Django (`settings/`, `urls.py`, `wsgi.py`, `asgi.py`).
2. **Definición Previa Obligatoria de Ubicación**:
   - **Antes de escribir una sola línea de código, modelo o vista**, el agente o desarrollador **DEBE definir y explicitar en qué gerencia (`apps/<gerencia>/`) y en qué módulo/aplicación específica quedará ubicado**.
   - Queda estrictamente prohibido crear aplicaciones sueltas en la raíz del proyecto o mezclar responsabilidades de distintas gerencias.
3. **Estructura Interna Estandarizada**:
   Cada aplicación dentro de una gerencia debe mantener una separación limpia por capas:
   - `models/` o `models.py`: Capa de Dominio (Entidades de BD).
   - `views/`: Capa de Presentación (Controladores modulares en paquete `views/`, nunca archivos monolíticos).
   - `services/`: Capa de Negocio y Casos de Uso (Lógica transaccional pesada, validaciones e integraciones).
   - `forms/`: Formularios Django y validaciones de entrada.
   - `templates/<modulo>/`: Plantillas Duralux / Bootstrap 5.3 + Feather Icons siguiendo el principio "Menos es Más".
   - `tests/`: Pruebas unitarias y de integración.
4. **Propiedad Exclusiva de Dominio y Comunicación Intermodular (ERP Integral)**:
   - **Desacoplamiento y Propiedad Exclusiva**: Cada entidad de negocio pertenece exclusivamente a su gerencia propietaria (ej. `Faena`, `Bodega`, `Producto`, `OrdenCompra`, `Produccion` pertenecen a `apps/operaciones/`; nunca deben residir ni acoplarse como propiedad de `rrhh`).
   - **Comunicación Intermodular Obligatoria**: Desacoplar la propiedad no significa aislar los módulos. Todas las apps y sub-apps del ERP deben comunicarse de forma limpia y trazable mediante relaciones explícitas (`'app_label.Modelo'`), capa de servicios intermodulares (`services/`), `apps.get_model()` o señales de dominio (ej. `Operaciones` consume dotación/tallas de `RRHH` y campañas `Temporada`, mientras `RRHH` y `Asistencia` referencian las faenas propiedad de `Operaciones`).
   - **Extracción Ordenada de Legados**: Si un modelo operativo reside históricamente en otra gerencia, debe desacoplarse hacia su gerencia dueña migrando datos e integridad referencial sin romper la comunicación con los módulos consumidores.

---

## 6. Higiene del Repositorio y Eliminación Obligatoria de Archivos de Prueba

1. **Eliminación Inmediata de Artefactos de Prueba**:
   - Cada vez que un agente o desarrollador ejecute pruebas, scripts temporales, utilidades de testing, generadores de datos o bases de datos efímeras, **DEBEN SER ELIMINADOS INMEDIATAMENTE tras su ejecución**.
   - Queda estrictamente prohibido dejar archivos de prueba sueltos, scripts de verificación temporal (`test_*.py`, `temp_*`, `.bak`, `.dump`, `.log`) en el repositorio o confirmados en commits.
2. **Saneamiento Continuo**:
   - Ningún remanente de código, estilos, imágenes o textos provenientes de desarrollos anteriores (*"Nimbus"*, *"People Analytics"*, *"Aurora"*) puede persistir en archivos activos del proyecto.
   - La suite de tests oficial debe residir exclusivamente en la carpeta `tests/` designada para cada módulo o en los archivos de test formales de Django.

---

## 7. Estandarización Obligatoria de Inputs de RUT Chileno

1. **Formato Único (Puntos y Guion)**:
   - Todo campo de entrada (`<input>`) que solicite un **RUT** (ya sea en búsquedas, filtros, creación, edición, login o modales) **DEBE** formatear el valor al estándar chileno con puntos y guion (`XX.XXX.XXX-X`) utilizando la función global `window.formatearRutChileno(valor)` definida en `core/templates/core/base.html`.
2. **Integración Obligatoria en Formularios y Buscadores**:
   - En frontend, incluir explícitamente el atributo `data-rut-input="true"` en cualquier input de RUT (especialmente si su `name` o `id` no contiene `"rut"`), para garantizar el formateo automático en vivo y al perder foco.
   - En backend, normalizar y consultar siempre usando `formatear_rut()` y `rut_variantes()` (`apps/administracion_finanzas/rrhh/rut.py`).

---

## 8. Estandarización Obligatoria de Filtros y Selectores Buscables

1. **Búsqueda Interactiva en Todo Filtro con Listado**:
   - Todo filtro de búsqueda o campo `<select>` que presente un listado de opciones en **BOPS ERP** **DEBE** permitir al usuario escribir para filtrar y resaltar coincidencias en vivo de forma clara y legible mediante el componente global `window.BopsSearchableSelect` (`core/templates/core/base.html`).
2. **Aplicación Global y Control Explícito**:
   - Todos los `<select>` dentro de barras/formularios de filtros (`form[method="get"]`), así como cualquier `<select>` con 6 o más opciones, se transforman automáticamente manteniendo sincronizado el `<select>` nativo y sus eventos `change`.
   - Incluir `data-searchable-select="true"` cuando se desee habilitar explícitamente en selectores cortos; usar `data-no-search="true"` únicamente en selectores fijos muy breves (2–3 opciones) donde la búsqueda no aporte valor.

---

## 9. Actualización Obligatoria de Manuales y Documentación Técnica

- **Regla General de Desarrollo**: Todo cambio funcional, de interfaz, de rutas, permisos, modelos o reglas de negocio **DEBE** ir acompañado de la actualización correspondiente en:
  - **Manuales de Usuario** (`docs/manual_usuario/<gerencia>/<modulo>.md`).
  - **Documentación Técnica** (`docs/tecnica/<gerencia>/...` y/o `docs/tecnica/ARQUITECTURA_MODULAR.md`).
- Seguir el protocolo de `.gemini/skills/bops-doc-manager/SKILL.md`.
- No se considera completo un desarrollo o refactorización hasta que tanto el código como sus manuales y documentación técnica reflejen fielmente el comportamiento actual del sistema.
