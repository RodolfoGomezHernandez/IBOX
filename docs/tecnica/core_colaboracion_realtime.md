# Documentación Técnica: Notificaciones, Solicitudes y Chat Corporativo (`core`)

## 1. Arquitectura ASGI y Tiempo Real (Django Channels)
- **Stack**: `channels`, `daphne`, `channels-redis`.
- **Entrypoint ASGI**: `bops_project/asgi.py` configura `ProtocolTypeRouter` con `http` y `websocket` protegido por `AllowedHostsOriginValidator` + `AuthMiddlewareStack`.
- **Channel Layers**:
  - Desarrollo local (`bops_project/settings/local.py`): `channels.layers.InMemoryChannelLayer`.
  - Producción (`bops_project/settings/production.py`): `channels_redis.core.RedisChannelLayer` cuando `REDIS_URL` está definido en entorno; fallback a `InMemoryChannelLayer`.
- **Rutas WebSocket (`core/routing.py`)**:
  - `ws/notificaciones/` → `core.consumers.NotificacionesConsumer` (grupo personal `user_<id>` + presencia global `bops_presencia`).
  - `ws/chat/sala/<sala_id>/` → `core.consumers.ChatSalaConsumer` (grupo `chat_sala_<id>`, valida pertenencia anti-IDOR al conectar).

## 2. Modelos de Dominio (`core/models.py`)
- **`Notificacion`**: Extendido con módulos `SOLICITUDES` y `CHAT`.
- **Solicitudes de Tareas**:
  - `SolicitudTarea` (`codigo` único `SOL-XXXX`, `solicitante`, `destinatario_usuario`, `destinatario_gerencia`, `destinatario_seccion`, `responsable_actual`, `prioridad`, `estado`, `fecha_limite`, `motivo_cierre`).
  - `SolicitudComentario` (comentarios de usuario y eventos inmutables del sistema).
  - `SolicitudAdjunto` (almacenamiento UUID vía `ruta_adjunto_solicitud`).
- **Chat Corporativo**:
  - `ChatSala` (`DIRECTO` con `clave_directa` canónica `min_id:max_id` para evitar duplicados, o `GRUPO`).
  - `ChatParticipante` (pertenencia única por sala, `es_admin`, `ultimo_leido_en`).
  - `ChatMensaje` y `ChatAdjunto` (almacenamiento UUID vía `ruta_adjunto_chat`).

## 3. Capa de Servicios y Seguridad
- **`core/services/adjuntos.py`**: Valida tamaño máximo (10 MB), lista blanca de extensiones (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.docx`, `.xlsx`), sanitización de nombre y firma real de **bytes mágicos** (incluyendo estructura interna OOXML para `.docx`/`.xlsx`).
- **`core/services/notificaciones.py`**: `crear_notificacion`, `marcar_como_leida` y `marcar_todas_como_leidas` emiten eventos en vivo al grupo `user_<id>`.
- **`core/services/solicitudes.py`**: Control estricto anti-IDOR (`usuario_puede_ver_solicitud`, `usuario_puede_gestionar_solicitud`, `queryset_solicitudes_visibles`), máquina de estados (`TRANSICIONES_VALIDAS`) y notificaciones automáticas.
- **`core/services/chat.py`**: Control de pertenencia (`usuario_es_participante`), creación idempotente de salas 1 a 1, creación de canales grupales controlada por permiso `chat.crear_grupos` y difusión WebSocket por sala y por usuario.

## 4. Permisos Granulares (`core/permissions.py`)
- `solicitudes.gestionar_area`: Gestionar y reasignar solicitudes dirigidas a la gerencia/sección propia.
- `solicitudes.administrar_todas`: Supervisar y reasignar solicitudes de cualquier área.
- `chat.crear_grupos`: Crear y administrar canales grupales en el Chat Corporativo.

## 5. Vistas, APIs y Frontend
- **Solicitudes**: `core/views_solicitudes.py`, `core/urls_solicitudes.py`, plantillas `core/templates/core/solicitudes/index.html` y `detalle.html`.
- **Chat**: `core/views_chat.py`, `core/urls_chat.py`, vista dedicada `core/templates/core/chat/index.html` y widget flotante colapsable inferior derecho `core/templates/core/partials/chat_widget.html`.
  - **Visor inline seguro**: `chat_descargar_adjunto_view` decorada con `@xframe_options_sameorigin` soporta `?inline=1` para vista previa segura de imágenes y PDFs dentro del modal `#bopsMediaViewerModal`, y `?download=1` para descarga forzada, siempre validando pertenencia a la sala.
  - **Confirmación de lectura (Vistos)**: `obtener_lecturas_sala` y `serializar_mensaje_chat` calculan `visto`, `visto_por_todos`, `vistos_count`, `total_destinatarios` y `visto_por` a partir de `ChatParticipante.ultimo_leido_en`, actualizándose en vivo mediante el evento WebSocket `chat_leido`.
- **Cliente JS**: `core/static/core/js/bops_realtime.js` gestiona reconexión WebSocket, campana dinámica del header, toasts in-app, presencia, sincronización entre el widget y la vista completa, selector de emojis sin dependencias externas, visor modal de imágenes/PDF, persistencia del estado del widget por usuario en `sessionStorage`, vistos en tiempo real y aviso sonoro sintetizado vía Web Audio API con control de silencio en `localStorage`.
- **Pruebas**: `core/tests_colaboracion.py`.
