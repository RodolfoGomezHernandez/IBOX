# Manual de Usuario: Inventario, Kardex y EPP — Nimbus ERP

## 1. Objetivo del Módulo
Controlar el stock físico por bodega, registrar entradas, salidas y traspasos con trazabilidad completa en Kardex, y gestionar la entrega de Elementos de Protección Personal (EPP) y vestuario según las tallas registradas en la ficha de cada colaborador.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Consulta Bodega | `inventario.ver` | Consultar bodegas, stock actual, Kardex e historial de EPP |
| Bodeguero | `inventario.gestionar` | Crear bodegas y productos, editar catálogo y registrar movimientos de inventario |
| Prevención / Bodega EPP | `inventario.entregar_epp` | Registrar entregas de EPP y consultar ficha EPP por colaborador |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Bodegas, Productos y Movimientos
- **Ruta de acceso:** Menú lateral `Operaciones > Inventario y EPP` (`/operaciones/inventario/`).
- **Flujo:**
  1. Crea bodegas asociadas a su faena (`/operaciones/inventario/bodegas/crear/`) y define productos (`/operaciones/inventario/productos/crear/`).
  2. Registra ingresos, salidas o traspasos entre bodegas (`/operaciones/inventario/movimientos/registrar/`).
  3. Exporta el **Stock** (`/operaciones/inventario/exportar/stock/`) o el **Kardex** (`/operaciones/inventario/exportar/kardex/`) a Excel.
  4. Si un producto baja del stock mínimo, utiliza **Reponer** (`/operaciones/inventario/productos/<id>/reponer/`) para generar automáticamente una requisición de compra.

### 3.2 Entrega de EPP a Colaboradores
- **Flujo:**
  1. Ingresa a **Entregar EPP** (`/operaciones/inventario/epp/entregar/`).
  2. Busca al colaborador por RUT (formato `XX.XXX.XXX-X`); el sistema consulta sus tallas de ropa y calzado desde Dotación.
  3. Confirma la entrega: se descuenta automáticamente el stock de la bodega y queda registrada la ficha EPP del colaborador (`/operaciones/inventario/epp/colaborador/<rut>/`).

## 4. Casos Borde y Errores Comunes
- **Stock insuficiente:** No es posible registrar salidas, traspasos ni entregas de EPP por una cantidad mayor al saldo disponible en `StockBodega`.
- **Colaborador sin talla registrada:** Si la ficha en Dotación no tiene talla de ropa o calzado, complétala antes en Dotación para evitar errores de entrega.

## 5. Glosario
- **Kardex:** Registro histórico cronológico e inmutable de todos los movimientos de entrada, salida y traspaso de cada producto y bodega.
- **EPP:** Elementos de Protección Personal y vestuario laboral entregados al trabajador con respaldo de firma/movimiento.
