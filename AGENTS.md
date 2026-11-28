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
6. **Gráficos y Calendarios Oficiales Duralux**: Todo gráfico debe renderizarse con **ApexCharts** (`window.NimbusCharts`) siguiendo exactamente el estándar de `DESIGN_SYSTEM.md` (Sección 6), y todo campo de fecha debe respetar la inicialización global **Flatpickr** (`window.NimbusDatepicker`).
7. **Escala Tipográfica Global (90%)**: El tamaño base raíz del sistema está fijado en `html { font-size: 90%; }` en `core/templates/core/base.html` para mantener una densidad visual cómoda y compacta en todo el ERP.
8. **Preservación de Contexto y Posición al Guardar**: Al guardar o actualizar un dato, se debe mantener al usuario en la **misma vista, pestaña y posición de scroll** (sin redirigir a pantallas principales ni perder el punto de trabajo), mostrando la pantalla de carga bloqueante global cuando el proceso lo requiera.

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
   - Ningún remanente de código o textos provenientes de desarrollos anteriores o prototipos (*"People Analytics"*, *"Aurora"*) puede persistir en archivos del proyecto.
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
   - Todo filtro de búsqueda o campo `<select>` que presente un listado de opciones en **Nimbus ERP** **DEBE** permitir al usuario escribir para filtrar y resaltar coincidencias en vivo de forma clara y legible mediante el componente global `window.NimbusSearchableSelect` (`core/templates/core/base.html`).
2. **Aplicación Global y Control Explícito**:
   - Todos los `<select>` dentro de barras/formularios de filtros (`form[method="get"]`), así como cualquier `<select>` con 6 o más opciones, se transforman automáticamente manteniendo sincronizado el `<select>` nativo y sus eventos `change`.
   - Incluir `data-searchable-select="true"` cuando se desee habilitar explícitamente en selectores cortos; usar `data-no-search="true"` únicamente en selectores fijos muy breves (2–3 opciones) donde la búsqueda no aporte valor.

---

## 9. Actualización Obligatoria de Manuales y Documentación Técnica

- **Regla General de Desarrollo**: Todo cambio funcional, de interfaz, de rutas, permisos, modelos o reglas de negocio **DEBE** ir acompañado de la actualización correspondiente en:
  - **Manuales de Usuario** (`docs/manual_usuario/<gerencia>/<modulo>.md`).
  - **Documentación Técnica** (`docs/tecnica/<gerencia>/...` y/o `docs/tecnica/ARQUITECTURA_MODULAR.md`).
- No se considera completo un desarrollo o refactorización hasta que tanto el código como sus manuales y documentación técnica reflejen fielmente el comportamiento actual del sistema.
