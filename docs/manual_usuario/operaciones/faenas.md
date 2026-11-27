# Manual de Usuario: Faenas y Cuadrillas — Nimbus ERP

## 1. Objetivo del Módulo
Administrar las faenas operativas de cada temporada y organizar al personal vigente en cuadrillas de trabajo con turno y supervisor asignado, sirviendo como eje para Producción, Inventario y Compras.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Consulta Operaciones | `operaciones.ver` / `faenas.ver` | Ver Hub de Operaciones, faenas activas y conformación de cuadrillas |
| Jefe de Operaciones / Supervisor | `faenas.gestionar` | Crear y editar faenas, activar/desactivar faenas, crear cuadrillas y asignar/desasignar colaboradores |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Crear y Administrar Faenas
- **Ruta de acceso:** Menú lateral `Operaciones > Faenas y Cuadrillas` (`/operaciones/faenas/`).
- **Flujo:**
  1. Haz clic en **Nueva Faena** (`/operaciones/faenas/crear/`).
  2. Define temporada, nombre, código, centro de costo y colaborador responsable.
  3. Desde el listado puedes abrir el detalle de la faena (`/operaciones/faenas/<id>/`) o alternar su estado activo/inactivo.

### 3.2 Organizar Cuadrillas y Asignar Personal
- **Flujo dentro del detalle de Faena:**
  1. Crea una cuadrilla (`/operaciones/faenas/cuadrillas/crear/`) indicando turno y supervisor.
  2. Asigna colaboradores vigentes de Dotación (`/operaciones/faenas/asignaciones/crear/`) o desasígnalos cuando cambien de frente de trabajo.

## 4. Casos Borde y Errores Comunes
- **Faena inactiva en Dotación:** Si desactivas una faena, dejará de seleccionarse como faena activa por defecto en cargas masivas y formularios nuevos.
- **Asignación duplicada:** Evita asignar simultáneamente al mismo colaborador en dos cuadrillas activas del mismo turno.

## 5. Glosario
- **Faena:** Centro operativo o proceso productivo vinculado a una temporada y centro de costo (ej. planta o frente de cosecha/packing).
- **Cuadrilla:** Equipo operativo de colaboradores agrupados bajo un turno y un supervisor responsable.
