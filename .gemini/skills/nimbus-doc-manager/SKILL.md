---
name: nimbus-doc-manager
description: Gestiona, genera y sincroniza la documentación técnica y los manuales de usuario de Nimbus ERP. Activar siempre que el usuario pida documentar un módulo, generar o actualizar manuales de usuario, actualizar la arquitectura técnica, o al finalizar una nueva feature o integración entre gerencias.
---

# Nimbus Doc Manager — Protocolo de Documentación y Manuales

Esta skill estandariza la creación, estructuración y actualización continua de la documentación operativa (`docs/manual_usuario/`) y técnica (`docs/tecnica/`) de **Nimbus Enterprise ERP**, asegurando total coherencia con el código fuente, el sistema de diseño Duralux y las directivas de `AGENTS.md`.

---

## 1. Directivas Estrictas de Marca y Arquitectura

Toda documentación generada o actualizada **DEBE** cumplir sin excepción las siguientes reglas:

1. **Identidad de Marca Oficial:**
   - Utilizar exclusivamente **Nimbus ERP** o **Nimbus Enterprise ERP**.
   - **Prohibición Total:** Nunca mencionar, citar ni conservar referencias a *"Aurora"*, *"Aurora Australis"*, *"Aurora HR"* o *"People Analytics"* en títulos, textos, diagramas, rutas de ejemplo ni capturas.
   - Al referenciar elementos visuales de interfaz, respetar la nomenclatura oficial de `DESIGN_SYSTEM.md` (componentes Bootstrap 5.3 / Duralux e iconografía **Feather Icons**).

2. **Organización Estricta por Gerencia:**
   Todo documento debe respetar la taxonomía modular bajo `apps/<gerencia>/` y el núcleo `core/`:
   - **RRHH / Personas (`rrhh/`, `apps/administracion_finanzas/rrhh/`, `apps/administracion_finanzas/personas/`):** Dotación, Prescindibles, Asistencia, Reclutamiento y Selección, Catálogos Organizacionales.
   - **Operaciones (`apps/operaciones/`):** Hub de Operaciones, `faenas/` (Faenas y Cuadrillas), `inventario/` (Bodegas, Kardex y EPP), `compras/` (Proveedores, Requisiciones y OC), `produccion/` (Líneas de Packing, OTs y Partes Diarios).
   - **Finanzas (`finanzas/`):** Contabilidad, Tesorería, Facturación SII, Presupuestos.
   - **Comercial (`comercial/`):** CRM, Ventas.
   - **Núcleo Transversal (`core/`):** Autenticación, Jerarquía Delegada, Matriz de Permisos RBAC, Auditoría Global y Multi-empresa.

3. **Integridad y Seguridad Documental:**
   - **Prohibido inventar:** Documentar únicamente rutas, modelos, permisos, campos y comportamientos verificados directamente en `urls.py`, `models.py`, `views/`, `forms/` y `core/permissions.py`.
   - **Cero secretos:** Nunca incluir contraseñas reales, tokens, llaves privadas, `SECRET_KEY` ni datos personales reales (RUTs, teléfonos o correos reales de colaboradores) en ejemplos o capturas; usar datos ficticios claramente identificados.

---

## 2. Protocolo para Manuales de Usuario (`docs/manual_usuario/`)

### Ubicación y Nomenclatura
- Índice general: `docs/manual_usuario/README.md`
- Por gerencia y módulo: `docs/manual_usuario/<gerencia>/<modulo>.md` (ej.: `docs/manual_usuario/operaciones/faenas.md`, `docs/manual_usuario/rrhh/dotacion.md`).

### Estilo y Público Objetivo
- Redacción en **español claro, directo y accionable**.
- Orientado a **usuarios operativos** (digitadores, bodegueros, reclutadores, supervisores) y **jefaturas por rol** (aprobadores, administradores de gerencia).
- Explicar el *para qué* y el *cómo* dentro de la interfaz web sin exponer jerga técnica innecesaria (como nombres de clases Python o tablas SQL), salvo que se indique una referencia de apoyo.

### Estructura Estándar Obligatoria por Módulo

Cada archivo en `docs/manual_usuario/<gerencia>/<modulo>.md` debe contener exactamente estas 5 secciones:

```markdown
# Manual de Usuario: <Nombre del Módulo> — Nimbus ERP

## 1. Objetivo del Módulo
Descripción breve del propósito de negocio del módulo, qué problema resuelve y qué roles interactúan con él.

## 2. Permisos Necesarios
Tabla con los roles/perfiles y permisos funcionales requeridos para operar el módulo:
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Ej: Operador / Supervisor | `<modulo>.ver` | Consultar listados e indicadores |
| Ej: Jefatura de Área | `<modulo>.gestionar` / `<modulo>.aprobar` | Crear, editar o aprobar registros |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)
Instrucciones numeradas por cada caso de uso principal:
- **Ruta de acceso:** Menú lateral (`<Gerencia> > <Submódulo>`) y URL relativa (ej. `/operaciones/faenas/`).
- **Controles UI:** Nombre exacto del botón/pestaña y su icono Feather de referencia (ej. botón **Nuevo**, icono `plus` / `user-plus`).
- **Capturas / Evidencia visual:** Referenciar capturas almacenadas en `docs/manual_usuario/assets/<gerencia>/` usando rutas relativas, o describir el estado esperado en pantalla cuando no exista captura.

## 4. Casos Borde y Errores Comunes
Lista de situaciones frecuentes, validaciones de negocio y cómo resolverlas:
- **Situación / Mensaje en pantalla:** Qué ve el usuario (ej. solicitud cerrada, RUT inválido, stock insuficiente, conflicto entre solicitudes).
- **Causa y Acción correctiva:** Qué debe verificar o corregir el usuario paso a paso.

## 5. Glosario
Definición breve en lenguaje de negocio de los términos clave del módulo (ej. *Prescindible*, *Faena*, *Cuadrilla*, *Kardex*, *OT de Packing*).
```

---

## 3. Protocolo para Documentación Técnica (`docs/tecnica/`)

### Ubicación y Nomenclatura
- Arquitectura general e integración: `docs/tecnica/ARQUITECTURA_MODULAR.md`
- Por gerencia y módulo: `docs/tecnica/<gerencia>/<modulo>.md` (ej.: `docs/tecnica/operaciones/faenas.md`, `docs/tecnica/rrhh/dotacion.md`).

### Contenido Obligatorio

1. **Diagramas Mermaid de Relaciones Intermodulares y Flujo de Datos:**
   - Usar bloques ```` ```mermaid ```` (`flowchart TD` / `flowchart LR`, `erDiagram` o `sequenceDiagram`).
   - Explicitar los límites entre gerencias y cómo se comunican sin acoplamiento rígido (por ejemplo, referencias por string `'app_label.Modelo'`, `apps.get_model()` o capa `services/`).
   - Evitar HTML dentro de etiquetas Mermaid y encerrar entre comillas las etiquetas con paréntesis o corchetes (`id["Etiqueta (Detalle)"]`).

2. **Matriz de Permisos RBAC Duralux:**
   - Sincronizada directamente con `CATALOGO_PERMISOS` en `core/permissions.py`.
   - Columnas obligatorias: `Módulo`, `Categoría (VER / HACER)`, `Codename`, `Nombre`, `Grupos por Defecto`.

3. **Catálogo de Endpoints y Servicios Transaccionales:**
   - **Endpoints (`urls.py`):** Ruta URL, `url_name`, método HTTP (`GET`/`POST`), vista controladora, decoradores de seguridad (`@login_required`, `@group_required`, permisos granulares).
   - **Servicios (`services/`):** Nombre de la función/clase, archivo de origen, responsabilidad transaccional (`@transaction.atomic`), validaciones críticas y eventos registrados en auditoría.
   - **Modelos y Migraciones:** Entidades principales, claves foráneas intermodulares y restricciones (`UniqueConstraint`, `unique_together`).

---

## 4. Procedimiento de Sincronización Automática

Al finalizar **cualquier nueva feature, corrección relevante o integración entre ramas**, el agente debe ejecutar este procedimiento antes de dar por cerrada la documentación:

1. **Identificar el Alcance del Cambio:**
   - Revisar `git diff --stat` o los archivos modificados para detectar qué gerencia (`apps/<gerencia>/`) y qué submódulos fueron impactados.
   - Verificar si se agregaron o modificaron:
     - Modelos o relaciones intermodulares (`models.py`, `migrations/`).
     - Rutas y vistas (`urls.py`, `views/`).
     - Permisos (`core/permissions.py`) o ítems del menú lateral (`core/templates/core/base.html`).
     - Servicios transaccionales (`services/`, `services.py`) o reglas de validación (`forms/`).

2. **Actualizar la Documentación Técnica (`docs/tecnica/`):**
   - Actualizar el diagrama Mermaid si cambiaron relaciones entre modelos o flujos entre gerencias.
   - Agregar o ajustar entradas en la **Matriz de Permisos RBAC** contrastando contra `core/permissions.py`.
   - Actualizar el **Catálogo de Endpoints y Servicios** contrastando contra `urls.py` y `services/`.

3. **Actualizar el Manual de Usuario (`docs/manual_usuario/`):**
   - Si cambió una ruta, nombre de pestaña, botón, modal o regla de validación visible para el usuario (por ejemplo, integración de *Prescindibles* dentro de *Dotación*, o nuevos flujos de *Carga Masiva*), actualizar inmediatamente la sección **Paso a Paso** y **Casos Borde** del módulo correspondiente.
   - Confirmar que los permisos descritos en el manual coincidan con los permisos reales exigidos por la vista.

4. **Verificación Final de Calidad Documental:**
   - Comprobar que todos los enlaces internos entre documentos `docs/` apunten a archivos existentes.
   - Ejecutar una búsqueda rápida de términos prohibidos (*"Aurora"*, *"People Analytics"*) sobre los archivos modificados en `docs/` para garantizar 0 remanentes.
   - Confirmar que no queden archivos temporales ni borradores huérfanos en el repositorio.
