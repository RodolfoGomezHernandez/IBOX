# Manual de Usuario: Dotación y Prescindibles — Nimbus ERP

## 1. Objetivo del Módulo
Administrar la dotación vigente e histórica de colaboradores de **Nimbus Enterprise ERP**, centralizando fichas contractuales, cargas masivas desde Excel, gestión de fotografías, modificaciones laborales con trazabilidad, control de acceso a intranet y registro confidencial de personas prescindibles.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Consulta RRHH / Jefatura | `dotacion.ver` | Ver indicadores, gráficos demográficos, directorio y fichas de solo lectura |
| Auditoría Prescindibles | `dotacion.ver_bloqueados` | Consultar el listado confidencial de personas prescindibles |
| Analista de Dotación | `dotacion.crear` / `dotacion.editar` | Crear colaboradores, editar fichas y ejecutar modificaciones masivas |
| Encargado de Bajas | `dotacion.finiquitar` / `dotacion.bloquear` | Finiquitar contratos, anular contrataciones y bloquear/desbloquear personas |
| Operador Masivo | `dotacion.cargar_fichas` / `dotacion.subir_fotos` / `dotacion.exportar` | Importar Excel de fichas, cargar fotos ZIP y exportar reportes |
| Administrador RRHH | `dotacion.configurar` | Habilitar/deshabilitar acceso a intranet y sincronizar cuentas |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Directorio, Cards Interactivas y Gráficos
- **Ruta de acceso:** Menú lateral `RRHH > Directorio Colaboradores` (`/administracion-finanzas/rrhh/`).
- **Cards clicables:** Haz clic sobre **Vigentes Actuales**, cualquier **Tipo de Contrato**, **Rol Privado** o **Finiquitados Mes** para filtrar automáticamente la tabla hacia ese grupo.
- **Gráficos:** Cambia a la pestaña de análisis para revisar distribución por género, contrato, comuna y nacionalidad normalizada.

### 3.2 Carga Masiva de Fichas (Excel)
- **Paso 1:** Presiona **Cargas** (icono `upload-cloud`) y descarga la **Plantilla** oficial (`.xlsx`).
- **Paso 2:** Completa los datos desde la fila 11 (obligatorios: `Rut`, `Nombres`, `Primer Apellido`) usando los valores del Maestro Organizacional. Si la columna `Faena` queda vacía, el sistema asigna automáticamente la faena activa de la temporada vigente.
- **Paso 3:** Selecciona el archivo y presiona procesar. Verás la pantalla de carga por etapas y luego el **Resumen de Carga** (`Creados`, `Actualizados`, `Auto-finiquitados`, `Omitidos` y detalle de rechazos).

### 3.3 Barra Flotante de Acciones y Menú `...`
- Al marcar filas en la tabla aparece una barra flotante compacta en la parte inferior:
  - **1 ficha marcada:** muestra **Ver**, **Editar**, acción contextual (**Finiquitar** o **Reactivar**) y el menú **`...`** (`Ficha PDF`, `Fotos ZIP`, `Intranet`, `Bloquear`, `Anular contratación`, `Eliminar`).
  - **2 o más fichas marcadas:** reemplaza las acciones individuales por **Modificar** (Modificación Masiva / Anexos) además de las acciones contextuales y el menú **`...`**.
- Desde el menú **`...` de la cabecera del directorio** también puedes abrir **Modificación Masiva / Anexos**, **Carga masiva de fotos**, descargas Excel/PDF y acceder a **Prescindibles**.

## 4. Casos Borde y Errores Comunes
- **"Cargué el Excel sin errores pero no veo las fichas en el directorio":** Verifica el filtro **Estado** (`Vigente` vs `Finiquitado`) y el selector de **Temporada** superior. El personal de *Obra o Faena* o *Plazo Fijo* solo se muestra si pertenece a la temporada activa seleccionada.
- **Fichas rechazadas por incompatibilidad:** Ocurre cuando el `Centro Costo`, `Turno`, `Cargo` o `Sección` del Excel no coincide con los catálogos activos del Maestro Organizacional. Regulariza primero el catálogo en Configuración ERP y vuelve a cargar.
- **Rol Privado:** Las fichas marcadas como `Rol Privado` quedan protegidas y no se actualizan ni auto-finiquitan mediante cargas masivas.

## 5. Glosario
- **Cargo Estándar:** Denominación oficial homologada del puesto dentro del Maestro Organizacional (única entidad de cargo utilizada en fichas y solicitudes).
- **Modificación Masiva:** Cambio en lote de faena, turno, cargo, centro de costo, área o sección que deja registro histórico en `ModificacionLaboral`.
- **Prescindible:** Persona bloqueada en `PersonaBloqueada` que no puede ser recontratada hasta ser desbloqueada explícitamente por un usuario autorizado.
