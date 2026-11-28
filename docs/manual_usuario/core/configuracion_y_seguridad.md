# Manual de Usuario: Configuración ERP y Seguridad — Nimbus ERP

## 1. Objetivo del Módulo
Centralizar la configuración estructural de **Nimbus Enterprise ERP**: catálogos del Maestro Organizacional (cargos estándar, gerencias, secciones, turnos, centros de costo, contratos, geografía y tallas), gestión de campañas/temporadas, permisos granulares de usuarios, jerarquía delegada y auditoría global.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Administrador de Organización / RRHH | `configuracion.ver_organizacion` | Consultar, crear, editar e importar catálogos del Maestro Organizacional |
| Administrador de Campañas | `configuracion.ver_temporadas` | Administrar temporadas activas y métricas de campaña |
| Administrador de Apariencia | `configuracion.ver_ornamentacion` | Configurar temática visual del sistema |
| Superusuario | `configuracion.administrar_permisos` / `configuracion.ver_auditoria` | Asignar permisos por usuario, gestionar jerarquía delegada, auditar accesos y cerrar sesiones |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Configurar el Maestro Organizacional
- **Ruta de acceso:** Menú lateral `Sistema > Configuración ERP > Maestro Organizacional` (`/administracion-finanzas/rrhh/configuracion/` o `/configuracion/organizacion/`).
- **Paso 1:** Selecciona la pestaña del catálogo que deseas administrar (`Cargos`, `Gerencias`, `Secciones`, `Turnos`, `Centros`, `Contratos`, `Regiones`, `Ciudades`, `Comunas`, `Sectores`, `Tallas`).
- **Paso 2 (Individual):** Haz clic en el botón primario **+ Nuevo** (icono `plus`) para crear un registro.
- **Paso 3 (Carga Masiva Excel o Pegado Rápido):**
  1. Haz clic en **Plantilla Excel** para descargar la plantilla multi-hoja (`.xlsx`).
  2. Completa solo las hojas necesarias.
  3. Haz clic en **Carga Masiva**, elige **1. Archivo Excel (.xlsx)** o **2. Pegado Rápido (Texto)** y presiona **Procesar Archivo Excel**.
  4. Durante el procesamiento verás el indicador de etapas bloqueando la pantalla hasta finalizar.

### 3.2 Administrar Campañas y Temporadas
- **Ruta de acceso:** `Sistema > Configuración ERP > Campañas & Temporadas` (`/configuracion/temporadas/`).
- **Acción:** Crea o marca como vigente por defecto la temporada operativa actual. Esta temporada filtra automáticamente al personal de *Obra o Faena* y *Plazo Fijo* en Dotación y habilita las faenas en Operaciones.

### 3.3 Permisos de Usuario, Jerarquía y Auditoría
- **Permisos (`/configuracion/permisos/`):** Asigna roles o permisos individuales de lectura (`VER`) y operación (`HACER`) por módulo.
- **Jerarquía y Delegación (`/configuracion/jerarquia/`):** Visualiza el árbol de usuarios delegados, crea usuarios subordinados o bloquea accesos.
- **Auditoría SU (`/configuracion/auditoria/`):** Revisa historial de inicios de sesión, páginas visitadas y actividad crítica; permite ejecutar cierre de sesiones activas.

## 4. Casos Borde y Errores Comunes
- **Sección sin Gerencia o Cargo sin Sección:** Si creas una sección sin gerencia asociada o un cargo sin sección, quedarán marcados como jerarquía incompleta y no aparecerán en solicitudes de selección hasta regularizarlos.
- **Importación masiva con filas omitidas:** Revisa las alertas superiores tras cargar el Excel; las filas con errores de formato o referencias inexistentes se reportan indicando hoja y fila exacta sin detener los registros válidos.

## 5. Glosario
- **Maestro Organizacional:** Base única de verdad para catálogos transversales consumidos por Dotación, Reclutamiento, Asistencia y Operaciones.
- **Temporada Vigente:** Campaña activa por defecto que contextualiza vacantes, faenas, contratos temporales y tableros KPI.
- **Jerarquía Delegada:** Estructura de administración en cascada que permite a jefaturas crear y supervisar cuentas de su propia gerencia o sección.
