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
- **Widget flotante colapsable con persistencia**: Disponible en la esquina inferior derecha de todas las pantallas del ERP. Muestra un contador rojo de mensajes sin leer y **recuerda si estaba abierto, la conversación activa y el texto en borrador** incluso al navegar entre distintos módulos de la web.
- **Vista completa (`/chat/`)**: Accesible desde el menú lateral **Colaboración → Chat Corporativo** o mediante el botón de expandir en la cabecera del widget (que abre directamente la misma conversación).
- **Mensajes directos (1 a 1)**: Cualquier usuario activo puede iniciar una conversación directa buscando a un colaborador.
- **Canales grupales**: Los usuarios con permiso `chat.crear_grupos` (jefaturas y administradores) pueden crear canales grupales para coordinar equipos o áreas.
- **Emojis**: Selector integrado por categorías (caritas, gestos, oficina/operación y estados) disponible tanto en el widget como en la vista completa.
- **Visor integrado de imágenes y PDF**: Al hacer clic en una imagen o documento PDF enviado en el chat, se abre un visor modal dentro de la misma web con zoom para imágenes, vista embebida para PDF y acceso rápido a abrir en pestaña nueva o descargar.
- **Confirmación de lectura (Vistos)**: Los mensajes enviados muestran un check simple (`✓`) cuando han sido enviados y doble check (`✓✓`) en tiempo real cuando son leídos por el destinatario o integrantes del canal (pasa el cursor sobre el icono para ver quién lo leyó).
- **Sonido de mensajes nuevos**: Reproduce un aviso sonoro discreto al recibir mensajes de otros colaboradores; puede silenciarse o reactivarse desde el botón de volumen en la cabecera del chat.
- **Indicadores en vivo**: Presencia básica (*En línea*), indicador de *«Escribiendo...»*, conteo de no leídos y envío de archivos seguros.
