# Diagrama Entidad-Relación (ERD) de Base de Datos — Nimbus Enterprise ERP

Documento generado por introspección directa de los modelos Django vigentes en `db.sqlite3` (commit base `8f5d85b`), evidenciando la estructura completa de tablas, claves primarias (`PK`), claves foráneas (`FK`) y relaciones muchos-a-muchos (`M2M`) de **Nimbus ERP**.

---

## 1. Resumen del Esquema Vigente

| Dominio / `app_label` | Tablas / Modelos | Tabla Troncal |
| :--- | :---: | :--- |
| **`auth`** | 3 | `auth_user`, `auth_group`, `auth_permission` |
| **`core`** | 8 | `core_usersecurityprofile`, `core_loginlog`, `core_activitylog`, `core_pagevisitlog` |
| **`dotacion`** (RRHH & Maestro Org.) | 19 | `dotacion_colaborador` (`rut` PK, 67 columnas), `dotacion_cargoestandar`, `dotacion_centrocosto`, `dotacion_turno` |
| **`reclutamiento`** (Personas) | 17 | `reclutamiento_temporada`, `reclutamiento_solicituddotacion`, `reclutamiento_candidato` (70 columnas) |
| **`asistencia`** (RRHH) | 5 | `asistencia_marcajeasistencia`, `asistencia_incidenciaasistencia`, `asistencia_cierremensualasistencia` |
| **`faenas`** (Operaciones) | 3 | `faenas_faena`, `faenas_cuadrilla`, `faenas_asignacioncuadrilla` |
| **`inventario`** (Operaciones) | 6 | `inventario_bodega`, `inventario_producto`, `inventario_stockbodega`, `inventario_movimientoinventario`, `inventario_entregaepp` |
| **`compras`** (Operaciones) | 6 | `compras_proveedor`, `compras_requisicioncompra`, `compras_ordencompra`, `compras_recepcioncompra` |
| **`produccion`** (Operaciones) | 6 | `produccion_lineapacking`, `produccion_ordentrabajopacking`, `produccion_partediariopacking`, `produccion_palletpacking` |
| **Total** | **73 modelos** | *(Incluye 65 modelos de negocio + 3 de `auth`)* |

---

## 2. Diagrama Entidad-Relación Maestro (Relaciones Intermodulares)

```mermaid
erDiagram
    auth_user ||--o| core_usersecurityprofile : "perfil_seguridad"
    dotacion_gerenciaarea ||--o{ dotacion_seccion : "contiene"
    dotacion_seccion ||--o{ dotacion_cargoestandar : "homologa"
    dotacion_gerenciaarea ||--o{ core_usersecurityprofile : "gerencia_asignada"
    dotacion_seccion ||--o{ core_usersecurityprofile : "seccion_asignada"

    reclutamiento_temporada ||--o{ dotacion_colaborador : "temporada"
    reclutamiento_temporada ||--o{ reclutamiento_solicitudseccion : "temporada"
    reclutamiento_temporada ||--o{ reclutamiento_solicituddotacion : "temporada"
    reclutamiento_temporada ||--o{ faenas_faena : "temporada"
    reclutamiento_temporada ||--o{ compras_requisicioncompra : "temporada"
    reclutamiento_temporada ||--o{ produccion_ordentrabajopacking : "temporada"

    dotacion_cargoestandar ||--o{ dotacion_colaborador : "cargo_estandar"
    faenas_faena ||--o{ dotacion_colaborador : "faena"
    dotacion_centrocosto ||--o{ faenas_faena : "centro_costo"
    dotacion_colaborador ||--o{ faenas_faena : "responsable"

    dotacion_colaborador ||--o{ asistencia_marcajeasistencia : "marcajes"
    faenas_faena ||--o{ asistencia_marcajeasistencia : "faena"

    faenas_faena ||--o{ faenas_cuadrilla : "cuadrillas"
    dotacion_turno ||--o{ faenas_cuadrilla : "turno"
    dotacion_colaborador ||--o{ faenas_asignacioncuadrilla : "asignado"
    faenas_cuadrilla ||--o{ faenas_asignacioncuadrilla : "integrantes"

    faenas_faena ||--o{ inventario_bodega : "bodegas"
    faenas_faena ||--o{ produccion_lineapacking : "lineas"
    faenas_faena ||--o{ produccion_ordentrabajopacking : "ots"
    dotacion_colaborador ||--o{ inventario_entregaepp : "recibe_epp"
    inventario_bodega ||--o{ compras_ordencompra : "bodega_destino"
    compras_ordencompra ||--o{ inventario_movimientoinventario : "ingreso_compra"
    produccion_partediariopacking ||--o{ produccion_consumoinsumopacking : "consume"
    inventario_movimientoinventario ||--o| produccion_consumoinsumopacking : "movimiento"
```

---

## 3. Núcleo de Seguridad, Permisos y Auditoría (`auth` + `core`)

```mermaid
erDiagram
    auth_user {
        int id PK
        string username
        string email
        boolean is_superuser
        boolean is_staff
        boolean is_active
    }
    auth_group {
        int id PK
        string name
    }
    auth_permission {
        int id PK
        string codename
        string name
        int content_type_id FK
    }
    core_usersecurityprofile {
        bigint id PK
        int user_id FK
        int administrador_padre_id FK
        bigint gerencia_asignada_id FK
        bigint seccion_asignada_id FK
        smallint nivel_jerarquico
        boolean puede_crear_usuarios
        boolean usar_permisos_personalizados
        json permisos_personalizados
        boolean force_password_change
    }
    core_loginlog {
        bigint id PK
        int user_id FK
        string user_rut
        string ip_address
        boolean is_success
        datetime timestamp
    }
    core_activitylog {
        bigint id PK
        int user_id FK
        string action
        string model_name
        string object_id
        datetime timestamp
    }
    core_pagevisitlog {
        bigint id PK
        int user_id FK
        string method
        string path
        string module
        string page_name
        datetime timestamp
    }
    core_notificacion {
        bigint id PK
        int usuario_destino_id FK
        int emisor_id FK
        string modulo
        string nivel
        string titulo
        boolean leida
    }
    core_ipbloqueada {
        bigint id PK
        string ip_address
        int intentos_fallidos
        boolean es_permanente
        boolean activa
    }

    auth_user }o--o{ auth_group : "groups"
    auth_user }o--o{ auth_permission : "user_permissions"
    auth_group }o--o{ auth_permission : "permissions"
    auth_user ||--o| core_usersecurityprofile : "security_profile"
    auth_user ||--o{ core_usersecurityprofile : "administrador_padre"
    auth_user ||--o{ core_loginlog : "logins"
    auth_user ||--o{ core_activitylog : "actividades"
    auth_user ||--o{ core_pagevisitlog : "visitas"
    auth_user ||--o{ core_notificacion : "destino"
    auth_user ||--o{ core_notificacion : "emisor"
```

---

## 4. Maestro Organizacional y Dotación (`dotacion`)

```mermaid
erDiagram
    dotacion_gerenciaarea {
        bigint id PK
        string nombre
        string nombre_normalizado
        string codigo
        int orden
        boolean activo
    }
    dotacion_seccion {
        bigint id PK
        string nombre
        string nombre_normalizado
        bigint gerencia_id FK
        boolean activo
    }
    dotacion_cargoestandar {
        bigint id PK
        string nombre
        string nombre_normalizado
        bigint seccion_id FK
        text aliases
        boolean activo
    }
    dotacion_centrocosto {
        bigint id PK
        string codigo
        string nombre
        boolean activo
    }
    dotacion_turno {
        bigint id PK
        string nombre_turno
        time entrada_teorica
        time salida_teorica
        int minutos_colacion
        int holgura_atraso
    }
    dotacion_region {
        bigint id PK
        string nombre
        string codigo
        int orden
    }
    dotacion_ciudad {
        bigint id PK
        string nombre
        bigint region_id FK
    }
    dotacion_comuna {
        bigint id PK
        string nombre
        bigint ciudad_id FK
        string codigo
    }
    dotacion_sector {
        bigint id PK
        string nombre
        bigint comuna_id FK
    }
    dotacion_colaborador {
        string rut PK
        string nombre_completo
        string cargo
        bigint cargo_estandar_id FK
        bigint temporada_id FK
        bigint faena_id FK
        string centro_costo
        string area
        string seccion
        string turno
        string tipo_contrato
        string nacionalidad
        string estado
        boolean bloqueado
        boolean rol_privado
    }
    dotacion_modificacionlaboral {
        bigint id PK
        string colaborador_id FK
        uuid lote_id
        string concepto
        string campo_modificado
        string valor_anterior
        string valor_nuevo
        date fecha_aplicacion
        boolean genera_anexo
        int modificado_por_id FK
    }
    dotacion_historialestado {
        bigint id PK
        string colaborador_id FK
        string estado_anterior
        string estado_nuevo
        date fecha_termino_previa
        int cambiado_por_id FK
        datetime fecha
    }
    dotacion_personabloqueada {
        bigint id PK
        string rut
        string nombre_completo
        text motivo
        date fecha_bloqueo
        int bloqueado_por_id FK
        boolean activo
    }
    dotacion_adjuntopersonabloqueada {
        bigint id PK
        bigint persona_bloqueada_id FK
        string nombre_original
    }

    dotacion_gerenciaarea ||--o{ dotacion_seccion : "secciones"
    dotacion_seccion ||--o{ dotacion_cargoestandar : "cargos"
    dotacion_gerenciaarea }o--o{ dotacion_centrocosto : "gerencias"
    dotacion_region ||--o{ dotacion_ciudad : "ciudades"
    dotacion_ciudad ||--o{ dotacion_comuna : "comunas"
    dotacion_comuna ||--o{ dotacion_sector : "sectores"
    dotacion_cargoestandar ||--o{ dotacion_colaborador : "colaboradores"
    dotacion_colaborador ||--o{ dotacion_modificacionlaboral : "modificaciones"
    dotacion_colaborador ||--o{ dotacion_historialestado : "historial_estados"
    dotacion_personabloqueada ||--o{ dotacion_adjuntopersonabloqueada : "adjuntos"
```

*Tablas catálogo complementarias en `dotacion`: `dotacion_tipocontrato`, `dotacion_tallaropa`, `dotacion_semillacatalogo`, `dotacion_cargopendientehomologacion`, `dotacion_rotacionmensual`.*

---

## 5. Personas / Reclutamiento (`reclutamiento`) y Asistencia (`asistencia`)

```mermaid
erDiagram
    reclutamiento_temporada {
        bigint id PK
        string nombre
        string fruta
        date fecha_inicio
        date fecha_fin
        string estado
        boolean es_vigente_defecto
    }
    reclutamiento_solicitudseccion {
        bigint id PK
        bigint temporada_id FK
        bigint faena_id FK
        string area
        string seccion
        bigint responsable_charla_id FK
        int reclutador_id FK
        string estado
    }
    reclutamiento_solicituddotacion {
        bigint id PK
        bigint solicitud_seccion_id FK
        bigint temporada_id FK
        bigint faena_id FK
        string area
        string seccion
        string cargo
        int cantidad
        bigint responsable_charla_id FK
        int cerrado_por_id FK
    }
    reclutamiento_candidato {
        bigint id PK
        string rut
        string nombre_completo
        string nacionalidad
        bigint solicitud_asociada_id FK
        bigint solicitud_origen_id FK
        bigint canal_origen_id FK
        bigint responsable_charla_id FK
        int asignado_a_id FK
        string estado_ficha
    }
    reclutamiento_participaciontemporada {
        bigint id PK
        bigint candidato_id FK
        bigint temporada_id FK
        bigint solicitud_id FK
        bigint canal_origen_id FK
        string estado_proceso
        boolean es_recontratacion
    }
    reclutamiento_asignacioncharla {
        bigint id PK
        bigint candidato_id FK
        bigint solicitud_id FK
        date fecha
        string hora
        int numero_charla
        int numero_silla
    }
    reclutamiento_eventocandidato {
        bigint id PK
        bigint candidato_id FK
        string tipo_evento
        string titulo
        int creado_por_id FK
    }
    asistencia_reglaasistencia {
        bigint id PK
        string nombre_turno
        time entrada_teorica
        time salida_teorica
        int holgura_atraso
    }
    asistencia_perfilbiometricocolaborador {
        bigint id PK
        string colaborador_id FK
        string codigo_reloj
        boolean enrolado_huella
        boolean enrolado_facial
    }
    asistencia_marcajeasistencia {
        bigint id PK
        string colaborador_id FK
        date fecha
        time hora
        string tipo
        bigint regla_turno_id FK
        bigint faena_id FK
        int minutos_atraso
    }
    asistencia_incidenciaasistencia {
        bigint id PK
        string colaborador_id FK
        string tipo
        date fecha_inicio
        date fecha_fin
        string estado
        int aprobado_por_id FK
    }
    asistencia_cierremensualasistencia {
        bigint id PK
        string colaborador_id FK
        int anio
        smallint mes
        smallint dias_trabajados
        boolean cerrado
        int cerrado_por_id FK
    }

    reclutamiento_temporada ||--o{ reclutamiento_solicitudseccion : "secciones"
    reclutamiento_solicitudseccion ||--o{ reclutamiento_solicituddotacion : "requerimientos"
    reclutamiento_solicituddotacion ||--o| reclutamiento_configuracionreclutamiento : "configuracion"
    reclutamiento_solicituddotacion ||--o{ reclutamiento_fotosolicitud : "snapshots"
    reclutamiento_solicituddotacion ||--o{ reclutamiento_candidato : "postulantes"
    reclutamiento_candidato ||--o{ reclutamiento_participaciontemporada : "participaciones"
    reclutamiento_temporada ||--o{ reclutamiento_participaciontemporada : "temporadas"
    reclutamiento_candidato ||--o{ reclutamiento_asignacioncharla : "charlas"
    reclutamiento_candidato ||--o{ reclutamiento_eventocandidato : "eventos"
    reclutamiento_eventocandidato ||--o{ reclutamiento_adjuntoeventocandidato : "adjuntos"
    reclutamiento_asignacioncharla ||--o{ reclutamiento_registrocorreo : "correos"
    asistencia_reglaasistencia ||--o{ asistencia_marcajeasistencia : "regla"
```

---

## 6. Gerencia de Operaciones (`faenas`, `inventario`, `compras`, `produccion`)

```mermaid
erDiagram
    faenas_faena {
        bigint id PK
        bigint temporada_id FK
        string nombre
        string codigo
        string tipo
        bigint centro_costo_id FK
        string responsable_id FK
        boolean activo
    }
    faenas_cuadrilla {
        bigint id PK
        bigint faena_id FK
        string nombre
        bigint turno_id FK
        string supervisor_id FK
        int dotacion_objetivo
    }
    faenas_asignacioncuadrilla {
        bigint id PK
        bigint cuadrilla_id FK
        string colaborador_id FK
        date fecha_inicio
        date fecha_fin
        boolean activo
    }
    inventario_bodega {
        bigint id PK
        string codigo
        string nombre
        bigint faena_id FK
        string responsable_id FK
    }
    inventario_categoriaproducto {
        bigint id PK
        string codigo
        string nombre
        boolean es_epp
    }
    inventario_producto {
        bigint id PK
        string sku
        string nombre
        bigint categoria_id FK
        decimal stock_actual
        decimal stock_minimo
    }
    inventario_stockbodega {
        bigint id PK
        bigint bodega_id FK
        bigint producto_id FK
        decimal cantidad
    }
    inventario_movimientoinventario {
        bigint id PK
        string tipo
        bigint producto_id FK
        bigint bodega_origen_id FK
        bigint bodega_destino_id FK
        bigint faena_id FK
        bigint centro_costo_id FK
        bigint orden_compra_id FK
        string colaborador_id FK
        decimal cantidad
    }
    inventario_entregaepp {
        bigint id PK
        string colaborador_id FK
        bigint producto_id FK
        bigint bodega_id FK
        bigint faena_id FK
        bigint movimiento_id FK
        decimal cantidad
        string talla_entregada
    }
    compras_proveedor {
        bigint id PK
        string rut
        string razon_social
        boolean activo
    }
    compras_requisicioncompra {
        bigint id PK
        string codigo
        int solicitante_id FK
        bigint temporada_id FK
        bigint faena_id FK
        bigint centro_costo_id FK
        string estado
        int aprobado_por_id FK
    }
    compras_requisicionitem {
        bigint id PK
        bigint requisicion_id FK
        bigint producto_id FK
        decimal cantidad_solicitada
    }
    compras_ordencompra {
        bigint id PK
        string numero
        bigint proveedor_id FK
        bigint requisicion_id FK
        bigint faena_id FK
        bigint centro_costo_id FK
        bigint bodega_destino_id FK
        string estado
        decimal total_neto
    }
    compras_ordencompraitem {
        bigint id PK
        bigint orden_compra_id FK
        bigint producto_id FK
        decimal cantidad_pedida
        decimal cantidad_recibida
    }
    compras_recepcioncompra {
        bigint id PK
        bigint orden_compra_id FK
        bigint bodega_id FK
        string numero_documento
        date fecha_recepcion
    }
    produccion_lineapacking {
        bigint id PK
        bigint faena_id FK
        string codigo
        string nombre
        boolean activo
    }
    produccion_ordentrabajopacking {
        bigint id PK
        string numero
        bigint temporada_id FK
        bigint faena_id FK
        bigint linea_id FK
        bigint centro_costo_id FK
        bigint turno_id FK
        string responsable_id FK
    }
    produccion_partediariopacking {
        bigint id PK
        bigint orden_trabajo_id FK
        bigint cuadrilla_id FK
        bigint turno_id FK
        date fecha
        int cajas_producidas
        int pallets_armados
    }
    produccion_consumoinsumopacking {
        bigint id PK
        bigint parte_diario_id FK
        bigint bodega_id FK
        bigint producto_id FK
        bigint movimiento_id FK
        decimal cantidad_consumida
    }
    produccion_palletpacking {
        bigint id PK
        string codigo_pallet
        bigint orden_trabajo_id FK
        bigint parte_diario_id FK
        bigint faena_id FK
        int cantidad_cajas
        string estado
    }
    produccion_ordenmantenimientopacking {
        bigint id PK
        string numero
        bigint faena_id FK
        bigint linea_id FK
        bigint centro_costo_id FK
        string responsable_id FK
        string estado
    }

    faenas_faena ||--o{ faenas_cuadrilla : "cuadrillas"
    faenas_cuadrilla ||--o{ faenas_asignacioncuadrilla : "asignaciones"
    inventario_categoriaproducto ||--o{ inventario_producto : "productos"
    inventario_bodega ||--o{ inventario_stockbodega : "stocks"
    inventario_producto ||--o{ inventario_stockbodega : "por_bodega"
    inventario_producto ||--o{ inventario_movimientoinventario : "movimientos"
    inventario_movimientoinventario ||--o| inventario_entregaepp : "respalda_epp"
    compras_requisicioncompra ||--o{ compras_requisicionitem : "items"
    compras_proveedor ||--o{ compras_ordencompra : "ordenes"
    compras_requisicioncompra ||--o{ compras_ordencompra : "origina"
    compras_ordencompra ||--o{ compras_ordencompraitem : "items"
    compras_ordencompra ||--o{ compras_recepcioncompra : "recepciones"
    faenas_faena ||--o{ produccion_lineapacking : "lineas"
    produccion_lineapacking ||--o{ produccion_ordentrabajopacking : "ots"
    produccion_lineapacking ||--o{ produccion_ordenmantenimientopacking : "mantenciones"
    produccion_ordentrabajopacking ||--o{ produccion_partediariopacking : "partes"
    produccion_partediariopacking ||--o{ produccion_consumoinsumopacking : "consumos"
    produccion_partediariopacking ||--o{ produccion_palletpacking : "pallets"
    inventario_movimientoinventario ||--o| produccion_consumoinsumopacking : "descuenta"
```
