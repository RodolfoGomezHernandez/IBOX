# Manual de Usuario: Notificaciones, Solicitudes de Tareas y Chat Corporativo

Esta guía describe el uso diario de las herramientas transversales de colaboración en tiempo real de **BOPS ERP**.

---

## 1. Notificaciones en Tiempo Real
- **Campana superior**: Muestra el contador real de alertas sin leer. Al hacer clic, despliega las notificaciones recientes y permite marcarlas como leídas individualmente o todas a la vez (**Marcar leídas**).
- **Alertas instantáneas (Toast)**: Cuando recibes una nueva solicitud de tarea, actualización de estado, comentario o invitación a un canal grupal, aparece un aviso discreto en pantalla sin recargar la página.
- **Centro de Notificaciones (`/notificaciones/`)**: Permite filtrar el historial completo por estado (*Todas* / *No leídas*), módulo (*Solicitudes de Tareas*, *Chat Corporativo*, *Dotación*, *Asistencia*, etc.) o búsqueda por texto.

---

## 2. Solicitudes de Tareas Inter-Áreas (`/solicitudes/`)
Permite enviar y gestionar requerimientos operativos o administrativos entre cuentas individuales, Gerencias/Áreas o Secciones.

### Crear una solicitud
1. Haz clic en **Nueva Solicitud**.
2. Completa **Título**, **Prioridad** (`Baja`, `Media`, `Alta`, `Urgente`), **Fecha límite (SLA opcional)** y **Descripción**.
3. Selecciona el destino:
   - **Cuenta específica**: La solicitud se asigna directamente al usuario elegido.
   - **Gerencia / Área / Sección**: La solicitud queda visible para los integrantes de esa área para que la tomen o su jefatura la asigne.
4. Opcionalmente adjunta documentos o imágenes (**PDF, PNG, JPG, WEBP, DOCX, XLSX**, máximo 10 MB por archivo).

### Seguimiento y estados
- **Bandejas**: *Recibidas*, *Enviadas*, *De mi Área* y *Todas* (según permisos).
- **Estados**: `Pendiente` → `En Proceso` → `Completada`, además de `Rechazada` y `Cancelada`.
- **Acciones en detalle**: Tomar la solicitud, reasignar responsable, actualizar estado (con nota/motivo opcional) y publicar comentarios con evidencia adjunta.

---

## 3. Chat Corporativo (`/chat/` y Widget Inferior Derecho)
- **Widget flotante colapsable**: Disponible en la esquina inferior derecha de todas las pantallas del ERP. Muestra un contador rojo de mensajes sin leer y permite abrir/cerrar conversaciones rápidas sin salir de tu pantalla actual.
- **Vista completa (`/chat/`)**: Accesible desde el menú lateral **Colaboración → Chat Corporativo** o mediante el botón de expandir en la cabecera del widget.
- **Mensajes directos (1 a 1)**: Cualquier usuario activo puede iniciar una conversación directa buscando a un colaborador.
- **Canales grupales**: Los usuarios con permiso `chat.crear_grupos` (jefaturas y administradores) pueden crear canales grupales para coordinar equipos o áreas.
- **Indicadores en vivo**: Presencia básica (*En línea*), indicador de *«Escribiendo...»*, conteo de no leídos y envío de archivos seguros.
