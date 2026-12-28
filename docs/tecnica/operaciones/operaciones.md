
# Documentación Técnica: Gerencia de Operaciones — BOPS ERP

## 1. Arquitectura de Dominio y Relaciones Intermodulares

La Gerencia de Operaciones (`apps/operaciones/`) agrupa cinco módulos propietarios (`temporadas`, `faenas`, `inventario`, `compras`, `produccion`) que consumen entidades maestras de `dotacion` y `reclutamiento` sin duplicarlas.

```mermaid
flowchart TD
    DOT_COL["dotacion.Colaborador"]
    DOT_CC["dotacion.CentroCosto"]
    DOT_TUR["dotacion.Turno"]
    REC_TEM["reclutamiento.Temporada"]

    FAE["faenas.Faena"]
    CUA["faenas.Cuadrilla & AsignacionCuadrilla"]
    BOD["inventario.Bodega & StockBodega"]
    MOV["inventario.MovimientoInventario"]
    EPP["inventario.EntregaEPP"]
    REQ["compras.RequisicionCompra"]
    OC["compras.OrdenCompra & RecepcionCompra"]
    LIN["produccion.LineaPacking"]
    OT["produccion.OrdenTrabajoPacking"]
    PAR["produccion.ParteDiarioPacking & PalletPacking"]
    CON["produccion.ConsumoInsumoPacking"]

    REC_TEM --> FAE
    REC_TEM --> REQ
    REC_TEM --> OT
    DOT_CC --> FAE
    DOT_CC --> MOV
    DOT_CC --> REQ
    DOT_CC --> OC
    DOT_CC --> OT
    DOT_COL -->|"Responsable / Supervisor / Integrante"| CUA
    DOT_COL -->|"Tallas y Receptor"| EPP
    DOT_TUR --> CUA
    DOT_TUR --> OT
    DOT_TUR --> PAR

    FAE --> CUA
    FAE --> BOD
    FAE --> OT
    CUA --> PAR
    LIN --> OT
    OT --> PAR
    PAR --> CON
    BOD --> MOV
    MOV --> EPP
    REQ -->|"convertir_requisicion_a_oc"| OC
    OC -->|"registrar_recepcion_orden_compra"| MOV
    BOD --> CON
    CON --> MOV
```

---

## 2. Modelos y Restricciones por Submódulo

### 2.0 Temporadas y Campañas (`apps/operaciones/temporadas/models.py`)
- `HistorialAperturaTemporada`: trazabilidad de apertura de cada temporada, campaña origen, colaboradores permanentes heredados y faenas/cuadrillas clonadas.
- Integración con `dotacion.TipoContrato.hereda_a_nueva_temporada` y `dotacion.DotacionTemporada` para preservar la foto histórica de cada campaña y permitir comparativos inter-temporada.

### 2.1 Faenas (`apps/operaciones/faenas/models.py`)
- `Faena`: FK `temporada` (`reclutamiento.Temporada`), `centro_costo` (`dotacion.CentroCosto`), `responsable` (`dotacion.Colaborador`).
- `Cuadrilla`: FK `faena`, `turno` (`dotacion.Turno`), `supervisor` (`dotacion.Colaborador`).
- `AsignacionCuadrilla`: FK `cuadrilla`, `colaborador` (`dotacion.Colaborador`).

### 2.2 Inventario y EPP (`apps/operaciones/inventario/models.py`)
- `Bodega`, `CategoriaProducto`, `Producto`, `StockBodega`.
- `MovimientoInventario`: trazabilidad de entradas, salidas y traspasos con vínculo opcional a `compras.OrdenCompra`, `dotacion.CentroCosto`, `faenas.Faena` y `dotacion.Colaborador`.
- `EntregaEPP`: registra entrega de vestuario/EPP vinculada al `MovimientoInventario` descontado en bodega.

### 2.3 Compras (`apps/operaciones/compras/models.py`)
- `Proveedor`.
- `RequisicionCompra` y `RequisicionItem`: flujo de solicitud interna y aprobación (`aprobado_por`).
- `OrdenCompra`, `OrdenCompraItem` y `RecepcionCompra`: recepción impacta automáticamente el stock de `bodega_destino`.

### 2.4 Producción Packing (`apps/operaciones/produccion/models.py`)
- `LineaPacking` y `OrdenMantenimientoPacking`.
- `OrdenTrabajoPacking`: vinculada a `Temporada`, `Faena`, `LineaPacking`, `CentroCosto`, `Turno` y responsable.
- `ParteDiarioPacking`, `ConsumoInsumoPacking` (descuenta stock en `inventario.Bodega`) y `PalletPacking`.

---

## 3. Catálogo de Endpoints y Servicios Transaccionales

### 3.0 Temporadas (`/operaciones/temporadas/`)
| Ruta | `url_name` | Vista | Servicio Principal (`temporadas_service.py`) |
| :--- | :--- | :--- | :--- |
| `/operaciones/temporadas/` | `operaciones_temporadas:index` | `temporadas_index_view` | Listado de campañas, historial de aperturas y comparativo |
| `/operaciones/temporadas/abrir/` | `operaciones_temporadas:abrir` | `abrir_temporada_view` | `abrir_nueva_temporada()` (herencia de indefinidos + clonación de faenas) |
| `/operaciones/temporadas/<int:temporada_id>/estado/` | `operaciones_temporadas:cambiar_estado` | `cambiar_estado_temporada_view` | `cerrar_temporada()` / activación / reapertura |

### 3.1 Hub y Faenas (`/operaciones/` y `/operaciones/faenas/`)
| Ruta | `url_name` | Vista | Servicio Principal (`faenas_service.py`) |
| :--- | :--- | :--- | :--- |
| `/operaciones/` | `operaciones:hub` | `operaciones_hub_view` | Resumen transversal y auditoría (`registrar_auditoria_operaciones`) |
| `/operaciones/faenas/` | `operaciones_faenas:index` | `faenas_index_view` | Listado de faenas y cuadrillas |
| `/operaciones/faenas/crear/` | `operaciones_faenas:crear_faena` | `crear_faena_view` | Alta de faena |
| `/operaciones/faenas/<int:faena_id>/` | `operaciones_faenas:detalle_faena` | `faena_detalle_view` | Detalle, cuadrillas y personal asignado |
| `/operaciones/faenas/cuadrillas/crear/` | `operaciones_faenas:crear_cuadrilla` | `crear_cuadrilla_view` | Creación de cuadrilla |
| `/operaciones/faenas/asignaciones/crear/` | `operaciones_faenas:asignar_cuadrilla` | `asignar_cuadrilla_view` | `asignar_colaborador_a_cuadrilla()` |
| `/operaciones/faenas/asignaciones/<int:asignacion_id>/desasignar/` | `operaciones_faenas:desasignar_cuadrilla` | `desasignar_cuadrilla_view` | `desasignar_colaborador_cuadrilla()` |

### 3.2 Inventario y EPP (`/operaciones/inventario/`)
| Ruta | `url_name` | Vista | Servicio (`inventario_service.py`) |
| :--- | :--- | :--- | :--- |
| `/operaciones/inventario/` | `operaciones_inventario:index` | `inventario_index_view` | Dashboard de bodegas y stock |
| `/operaciones/inventario/movimientos/registrar/` | `operaciones_inventario:registrar_movimiento` | `registrar_movimiento_view` | `registrar_movimiento()` |
| `/operaciones/inventario/epp/entregar/` | `operaciones_inventario:entregar_epp` | `entregar_epp_view` | `registrar_entrega_epp()` |
| `/operaciones/inventario/epp/colaborador/<str:rut>/` | `operaciones_inventario:ficha_epp_colaborador` | `ficha_epp_colaborador_view` | `obtener_resumen_epp_colaborador()` |
| `/operaciones/inventario/exportar/stock/` | `operaciones_inventario:exportar_stock` | `exportar_stock_excel_view` | `exportar_stock_xlsx()` |
| `/operaciones/inventario/exportar/kardex/` | `operaciones_inventario:exportar_kardex` | `exportar_kardex_excel_view` | `exportar_kardex_xlsx()` |

### 3.3 Compras (`/operaciones/compras/`)
| Ruta | `url_name` | Vista | Servicio (`compras_service.py`) |
| :--- | :--- | :--- | :--- |
| `/operaciones/compras/` | `operaciones_compras:index` | `compras_index_view` | Tablero de proveedores, requisiciones y OC |
| `/operaciones/compras/requisiciones/<int:requisicion_id>/resolver/` | `operaciones_compras:resolver_requisicion` | `resolver_requisicion_view` | `resolver_requisicion()` |
| `/operaciones/compras/requisiciones/<int:requisicion_id>/convertir-oc/` | `operaciones_compras:convertir_requisicion_oc` | `convertir_requisicion_oc_view` | `convertir_requisicion_a_oc()` |
| `/operaciones/compras/oc/<int:oc_id>/recepcionar/` | `operaciones_compras:recepcionar_oc` | `recepcionar_oc_view` | `registrar_recepcion_orden_compra()` |
| `/operaciones/compras/oc/<int:oc_id>/anular/` | `operaciones_compras:anular_oc` | `anular_oc_view` | `anular_orden_compra()` |

### 3.4 Producción Packing (`/operaciones/produccion/`)
| Ruta | `url_name` | Vista | Servicio (`produccion_service.py`) |
| :--- | :--- | :--- | :--- |
| `/operaciones/produccion/` | `operaciones_produccion:index` | `produccion_index_view` | Tablero de líneas, OTs, partes y pallets |
| `/operaciones/produccion/ot/crear/` | `operaciones_produccion:crear_ot` | `crear_ot_packing_view` | Apertura de Orden de Trabajo |
| `/operaciones/produccion/partes/registrar/` | `operaciones_produccion:registrar_parte` | `registrar_parte_packing_view` | `registrar_parte_diario_y_consumos()` |
| `/operaciones/produccion/partes/<int:parte_id>/consumo/` | `operaciones_produccion:agregar_consumo_parte` | `agregar_consumo_parte_view` | `registrar_consumo_adicional_parte()` |
| `/operaciones/produccion/pallets/crear/` | `operaciones_produccion:crear_pallet` | `crear_pallet_packing_view` | `registrar_pallet_packing()` |
| `/operaciones/produccion/exportar/partes/` | `operaciones_produccion:exportar_partes` | `exportar_partes_excel_view` | `exportar_partes_packing_xlsx()` |
