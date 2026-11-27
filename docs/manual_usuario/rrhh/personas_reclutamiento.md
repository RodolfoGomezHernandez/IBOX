# Manual de Usuario: Personas (Reclutamiento y Selección) — Nimbus ERP

## 1. Objetivo del Módulo
Gestionar todo el ciclo de atracción, selección y contratación de personal por temporada: solicitudes de vacantes por gerencia y sección, captación mediante formulario público, base general de postulantes, citaciones a charla, validación preventiva contra prescindibles y paso automático a Dotación.

## 2. Permisos Necesarios
| Perfil / Rol Sugerido | Permiso en Nimbus ERP | Acciones Habilitadas |
| :--- | :--- | :--- |
| Consultor / Jefatura | `reclutamiento.ver` / `reclutamiento.ver_postulantes` | Consultar solicitudes de vacantes, base de postulantes y fichas |
| Analista de Reportes | `reclutamiento.ver_reportes` / `reclutamiento.exportar` | Ver métricas históricas de temporada y exportar Excel/PDF |
| Reclutador | `reclutamiento.crear_solicitud` / `reclutamiento.editar_solicitud` / `reclutamiento.gestionar_etapas` | Crear/editar solicitudes, asignar responsables, citar postulantes y mover etapas |
| Encargado de Contratación | `reclutamiento.contratar` | Contratar postulantes aprobados hacia el módulo de Dotación |

## 3. Paso a Paso (Flujo Operativo y Rutas UI)

### 3.1 Solicitudes de Selección
- **Ruta de acceso:** Menú lateral `Personas > Solicitudes de Selección` (`/personas/solicitudes/`).
- **Flujo:**
  1. Haz clic en **Nueva Solicitud** para definir temporada, faena, gerencia, sección, cargo estándar y cupos requeridos.
  2. Asigna reclutador y responsable de charla desde las acciones de sección o solicitud.
  3. Descarga el reporte histórico o cierra/reabre solicitudes en lote cuando se completen los cupos.

### 3.2 Base General de Postulantes y Citaciones
- **Ruta de acceso:** `Personas > Base General Postulantes` (`/personas/candidatos/?base_general=1`).
- **Flujo:**
  1. Filtra por RUT (autoformateado `XX.XXX.XXX-X`), estado, campaña o solicitud.
  2. Utiliza las acciones rápidas de seguimiento para asignar reclutador, registrar eventos o enviar enlaces de citación por WhatsApp (`/personas/subir-postulacion/<token>/`).
  3. Para postulaciones externas sin usuario, comparte el enlace del **Portal Público** (`/personas/postular/`).
  4. Una vez aprobada la persona, ejecuta **Contratar** (individual o masivo) para crear o reactivar su ficha en Dotación.

### 3.3 Métricas de Temporada
- **Ruta de acceso:** `Personas > Métricas de Temporada` (`/personas/metricas-temporadas/`).
- Consulta tasas de conversión, canales de origen, cumplimiento de vacantes y anonimización legal de postulantes antiguos.

## 4. Casos Borde y Errores Comunes
- **Postulante en Lista de Prescindibles:** Al ingresar o verificar un RUT en reclutamiento, el sistema consulta automáticamente `PersonaBloqueada` e impide avanzar la contratación mientras la persona siga bloqueada.
- **Nacionalidad o RUT no normalizado:** Tanto el formulario público como el de citación y el mantenedor normalizan automáticamente la nacionalidad al catálogo oficial y el RUT al formato `XX.XXX.XXX-X`.
- **Teléfono duplicado:** Si el número ya existe en otro postulante activo, el sistema alerta antes de guardar para evitar duplicidad de contactos.

## 5. Glosario
- **Solicitud de Selección:** Requerimiento formal de cupos por cargo, faena y temporada.
- **Base General de Postulantes:** Repositorio histórico de candidatos disponibles entre distintas temporadas.
- **Enlace de Citación (Token):** URL única y temporal enviada al candidato para confirmar asistencia, completar datos contractuales y subir fotografías.
