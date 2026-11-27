# Manual de Usuario: Compras y Abastecimiento — Nimbus ERP

## 1. Objetivo del Módulo
Gestionar el ciclo completo de abastecimiento de **Nimbus ERP**: mantención de proveedores, creación y aprobación de requisiciones internas, emisión de Órdenes de Compra (OC) y recepción en bodega con impacto automático en el inventario.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Solicitante / Consulta | `compras.ver` | Consultar proveedores, requisiciones y órdenes de compra |
| Comprador / Abastecimiento | `compras.gestionar` | Crear proveedores, crear requisiciones, emitir OCs, recepcionar y exportar Excel |
| Jefatura de Operaciones | `compras.aprobar` | Aprobar o rechazar requisiciones de compra |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Proveedores y Requisiciones de Compra
- **Ruta de acceso:** Menú lateral `Operaciones > Compras y Abastec.` (`/operaciones/compras/`).
- **Flujo:**
  1. Registra o habilita proveedores (`/operaciones/compras/proveedores/crear/`).
  2. Crea una **Requisición** (`/operaciones/compras/requisiciones/crear/`) indicando temporada, faena, centro de costo y los ítems requeridos.
  3. La jefatura aprueba o rechaza la requisición (`/operaciones/compras/requisiciones/<id>/resolver/`).

### 3.2 Órdenes de Compra (OC) y Recepción en Bodega
- **Flujo:**
  1. Convierte una requisición aprobada en OC (`/operaciones/compras/requisiciones/<id>/convertir-oc/`) o crea una OC directa (`/operaciones/compras/oc/crear/`).
  2. Agrega los ítems con precios unitarios y revisa el detalle (`/operaciones/compras/oc/<id>/`).
  3. Al llegar la mercadería, ejecuta **Recepcionar** (`/operaciones/compras/oc/<id>/recepcionar/`): esto ingresa automáticamente las unidades a la `bodega_destino` y registra el movimiento en el Kardex de Inventario.
  4. Exporta el listado de OCs a Excel (`/operaciones/compras/exportar/oc/`) o anula una OC no recepcionada (`/operaciones/compras/oc/<id>/anular/`).

## 4. Casos Borde y Errores Comunes
- **Convertir requisición no aprobada:** Solo las requisiciones aprobadas por una jefatura con permiso `compras.aprobar` pueden convertirse en Orden de Compra.
- **Anulación de OC ya recepcionada:** Si la OC ya generó ingresos a bodega, debe revisarse el movimiento de inventario antes de anular.

## 5. Glosario
- **Requisición de Compra:** Solicitud interna de materiales o insumos sujeta a aprobación de jefatura.
- **Orden de Compra (OC):** Documento formal emitido al proveedor que detalla productos, precios y bodega de destino.
- **Recepción de Compra:** Acto de conformidad física en bodega que incrementa el stock en Inventario.
