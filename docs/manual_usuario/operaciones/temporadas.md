# Manual de Usuario — Temporadas Operativas (Gerencia de Operaciones)

## 1. Propósito del Módulo

En **BOPS ERP**, cada **Temporada** funciona como una caja contenedora que agrupa la información operativa, de dotación, reclutamiento, compras, producción y análisis de una campaña específica, permitiendo cambiar libremente de temporada y realizar comparativos históricos entre campañas.

---

## 2. Selector Global de Temporada y Semana Actual (Banner Superior)

En la barra superior del sistema, junto al título de la pantalla actual, se encuentra el **Selector de Temporada Activa** acompañado del indicador informativo **Semana ISO actual** (`Semana N`):

1. Haga clic sobre el botón con el nombre de la temporada vigente.
2. Seleccione cualquiera de las temporadas registradas o **Todas las Temporadas (Histórico)**.
3. El contexto del ERP se actualizará automáticamente manteniendo la pantalla actual.
4. Si selecciona una temporada **Finalizada**, aparecerá una barra informativa indicando que está consultando una temporada cerrada en modo histórico.

---

## 3. Apertura de una Nueva Temporada con Herencia

Desde **Gerencia de Operaciones → Temporadas**:

1. Haga clic en **Abrir Nueva Temporada**.
2. Complete el nombre, especie/fruta (opcional), fechas de inicio y término estimado, y el estado inicial.
3. En **Reglas de Herencia desde Temporada Anterior**:
   - Seleccione la **Temporada de Origen** (opcional).
   - Mantenga activa la opción **Heredar colaboradores con contrato permanente (Indefinido)** para incorporar automáticamente a los colaboradores vigentes cuyo tipo de contrato esté configurado como heredable, sin perder su registro histórico en la temporada anterior.
   - Opcionalmente active **Clonar Faenas operativas activas** (y **Cuadrillas base** sin integrantes).
4. Confirme con **Crear Temporada**. El sistema registrará la trazabilidad completa en la tabla **Últimas Aperturas y Herencias Ejecutadas**.

---

## 4. Comparativo entre Temporadas y Calendario Principal

- En la pestaña **Comparativo entre Temporadas** de `/operaciones/temporadas/`, seleccione dos campañas para contrastar dotación, contratos heredados, faenas, solicitudes de reclutamiento, órdenes de compra, monto neto de compras, OTs y cajas embaladas.
- En el **Dashboard Principal**, el **Calendario Operacional** muestra de forma visual los hitos de inicio/término de temporadas, órdenes de trabajo de packing y solicitudes de dotación correspondientes a la temporada activa.
