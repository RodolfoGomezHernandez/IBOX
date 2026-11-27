# Manual de Usuario: Producción Packing — Nimbus ERP

## 1. Objetivo del Módulo
Planificar y controlar la operación diaria de las líneas de packing: apertura de Órdenes de Trabajo (OT), registro de partes diarios de producción por cuadrilla, consumo de insumos desde bodega, trazabilidad de pallets y órdenes de mantención de líneas.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Visualizador Packing | `produccion.ver` | Consultar tablero de producción, OTs, partes diarios y pallets |
| Supervisor / Digitador Packing | `produccion.gestionar` | Crear líneas, OTs, partes diarios, registrar consumos/pallets y gestionar mantenciones |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Configurar Líneas y Órdenes de Trabajo (OT)
- **Ruta de acceso:** Menú lateral `Operaciones > Producción Packing` (`/operaciones/produccion/`).
- **Flujo:**
  1. Crea las **Líneas de Packing** asociadas a cada faena (`/operaciones/produccion/lineas/crear/`).
  2. Abre una **Orden de Trabajo (OT)** (`/operaciones/produccion/ot/crear/`) indicando temporada, faena, línea, centro de costo, turno y responsable.

### 3.2 Partes Diarios, Consumos y Pallets
- **Parte Diario (`/operaciones/produccion/partes/registrar/`):** Registra la producción de una OT asociando cuadrilla y turno, junto con los insumos consumidos desde bodega.
- **Consumos adicionales (`/operaciones/produccion/partes/<id>/consumo/`):** Descuenta insumos extras directamente del stock de bodega generando el movimiento correspondiente en Kardex.
- **Pallets (`/operaciones/produccion/pallets/crear/`):** Registra pallets terminados y actualiza su estado operativo.
- **Mantención (`/operaciones/produccion/mantenimiento/crear/`):** Registra y cierra órdenes de mantención preventiva o correctiva por línea.

## 4. Casos Borde y Errores Comunes
- **Stock insuficiente en bodega al registrar consumo:** Si la bodega seleccionada no cuenta con saldo suficiente del insumo, el servicio transaccional rechaza el consumo para proteger la integridad del Kardex.
- **OT cerrada:** No se deben registrar nuevos partes sobre una OT marcada como cerrada.

## 5. Glosario
- **OT de Packing:** Orden de Trabajo que autoriza y agrupa la producción de una línea en una faena y temporada.
- **Parte Diario:** Registro operativo del rendimiento, cuadrilla y consumo de insumos de una jornada/turno.
- **Pallet:** Unidad logística de producto terminado trazada desde su parte diario hasta despacho.
