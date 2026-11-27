# Manual de Usuario: Asistencia — Nimbus ERP

## 1. Objetivo del Módulo
Controlar los marcajes de entrada y salida de los colaboradores vigentes, administrar perfiles biométricos locales, registrar permisos de salida e incidencias, y generar el cierre mensual consolidado para remuneraciones.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Supervisor / Consulta | `asistencia.ver` / `asistencia.ver_reportes` | Consultar marcajes, turnos y reportes de horas perdidas |
| Encargado de Permisos | `asistencia.permisos_ver` / `asistencia.permisos_gestionar` | Revisar, crear y aprobar permisos de salida e incidencias |
| Operador de Asistencia | `asistencia.cargar` / `asistencia.exportar` | Importar archivos CSV de reloj control y exportar cierres |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Marcaciones e Importación
- **Ruta de acceso:** Menú lateral `RRHH > Asistencia > Marcaciones` (`/administracion-finanzas/rrhh/asistencia/`).
- Consulta marcajes filtrados por fecha, faena o colaborador; carga archivos CSV de relojes control para calcular atrasos según `ReglaAsistencia`.

### 3.2 Biometría Local
- **Ruta de acceso:** `RRHH > Asistencia > Biometría` (`/administracion-finanzas/rrhh/asistencia/biometria/`).
- Enrola perfiles biométricos vinculados a la ficha del colaborador y registra marcajes locales en tiempo real.

### 3.3 Incidencias y Cierre Mensual
- **Incidencias (`/administracion-finanzas/rrhh/asistencia/incidencias/`):** Gestiona permisos de salida, inasistencias y justificaciones con flujo de aprobación.
- **Cierre Mensual (`/administracion-finanzas/rrhh/asistencia/cierre-mensual/`):** Consolida días trabajados, atrasos e incidencias del período y exporta el archivo CSV oficial (`/cierre-mensual/exportar/`).

## 4. Casos Borde y Errores Comunes
- **Colaborador sin regla de turno asignada:** Si el turno del colaborador no coincide con una `ReglaAsistencia`, el sistema no podrá calcular minutos de atraso hasta asociar un turno válido.
- **Mes cerrado:** Una vez ejecutado el cierre mensual para un colaborador, los marcajes del período quedan consolidados para evitar alteraciones posteriores.

## 5. Glosario
- **Regla de Asistencia:** Definición de horario de entrada, salida y tolerancia asociada a un turno.
- **Incidencia:** Evento de ausencia, atraso o permiso de salida que requiere revisión o aprobación.
- **Cierre Mensual:** Corte administrativo mensual de asistencia listo para exportación a nómina.
