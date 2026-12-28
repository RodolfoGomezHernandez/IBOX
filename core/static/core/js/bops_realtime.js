/**
 * BOPS ERP - Cliente de Tiempo Real (Notificaciones, Presencia y Chat Corporativo)
 * Conecta con Django Channels WebSockets y sincroniza el header, widget inferior derecho y vista completa.
 */
(function () {
    'use strict';

    function getCsrf() {
        if (typeof window.getCsrfToken === 'function') {
            return window.getCsrfToken();
        }
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : '';
    }

    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function wsUrl(path) {
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        return `${proto}//${window.location.host}${path}`;
    }

    function refreshIcons() {
        if (window.feather && typeof window.feather.replace === 'function') {
            window.feather.replace();
        }
    }

    // =========================================================================
    // 1. GESTOR GLOBAL DE NOTIFICACIONES, PRESENCIA Y TOASTS
    // =========================================================================
    const onlineUsers = new Set();
    let notifSocket = null;
    let notifReconnectMs = 1500;

    function updateNotifBadge(count) {
        const badge = document.getElementById('bopsNotifBadge');
        if (!badge) return;
        const n = Number(count) || 0;
        badge.textContent = n > 99 ? '99+' : String(n);
        badge.classList.toggle('d-none', n <= 0);
    }

    function updateChatBadge(count) {
        const n = Number(count) || 0;
        const badge = document.getElementById('bopsChatWidgetBadge');
        if (badge) {
            badge.textContent = n > 99 ? '99+' : String(n);
            badge.classList.toggle('d-none', n <= 0);
        }
        const sidebarBadge = document.getElementById('bopsSidebarChatBadge');
        if (sidebarBadge) {
            sidebarBadge.textContent = n > 99 ? '99+' : String(n);
            sidebarBadge.classList.toggle('d-none', n <= 0);
        }
    }

    function renderNotifDropdown(items) {
        const container = document.getElementById('bopsNotifDropdownList');
        if (!container) return;
        if (!items || !items.length) {
            container.innerHTML = '<div class="py-4 px-3 text-center text-muted fs-12">No tienes notificaciones recientes.</div>';
            return;
        }
        container.innerHTML = items.map((n) => {
            const dot = n.leida ? '' : '<span class="rounded-circle bg-primary flex-shrink-0 mt-1" style="width: 7px; height: 7px;"></span>';
            const bg = n.leida ? '' : 'bg-light';
            const href = n.enlace ? escapeHtml(n.enlace) : '/notificaciones/';
            return `
                <a href="${href}" class="d-flex align-items-start gap-2 py-2 px-3 border-bottom text-decoration-none bops-notif-item ${bg}" data-notif-id="${n.id}">
                    ${dot}
                    <div class="overflow-hidden flex-grow-1">
                        <div class="fs-12 fw-semibold text-dark text-truncate">${escapeHtml(n.titulo)}</div>
                        <div class="fs-11 text-muted text-truncate">${escapeHtml(n.mensaje)}</div>
                        <div class="fs-10 text-muted mt-1">${escapeHtml(n.modulo_display)} · ${escapeHtml(n.tiempo_relativo)}</div>
                    </div>
                </a>
            `;
        }).join('');

        container.querySelectorAll('.bops-notif-item').forEach((el) => {
            el.addEventListener('click', () => {
                const nid = el.getAttribute('data-notif-id');
                if (nid) {
                    fetch(`/notificaciones/api/${nid}/leer/`, {
                        method: 'POST',
                        headers: { 'X-CSRFToken': getCsrf() },
                        keepalive: true,
                    }).catch(() => {});
                }
            });
        });
    }

    function fetchNotifResumen() {
        return fetch('/notificaciones/api/resumen/?limite=8')
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (!data || !data.ok) return;
                updateNotifBadge(data.unread_count);
                renderNotifDropdown(data.notificaciones);
            })
            .catch(() => {});
    }

    function showToast(titulo, mensaje, enlace, nivel) {
        const container = document.getElementById('bopsRealtimeToasts');
        if (!container) return;

        const borderClass = nivel === 'PELIGRO'
            ? 'border-danger'
            : nivel === 'ALERTA'
                ? 'border-warning'
                : nivel === 'EXITO'
                    ? 'border-success'
                    : 'border-primary';

        const toast = document.createElement('div');
        toast.className = `card border border-start border-4 ${borderClass} shadow-lg mb-0`;
        toast.style.pointerEvents = 'auto';
        toast.innerHTML = `
            <div class="card-body py-2 px-3">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div class="overflow-hidden">
                        <div class="fs-12 fw-bold text-dark text-truncate">${escapeHtml(titulo)}</div>
                        <div class="fs-11 text-muted mt-1">${escapeHtml(mensaje)}</div>
                        ${enlace ? `<a href="${escapeHtml(enlace)}" class="fs-11 fw-semibold text-primary text-decoration-none d-inline-block mt-1">Abrir detalle</a>` : ''}
                    </div>
                    <button type="button" class="btn-close fs-10" aria-label="Cerrar"></button>
                </div>
            </div>
        `;
        const closeBtn = toast.querySelector('.btn-close');
        if (closeBtn) closeBtn.addEventListener('click', () => toast.remove());
        container.appendChild(toast);
        setTimeout(() => toast.remove(), 6000);
    }

    function connectNotifSocket() {
        if (!document.getElementById('bopsNotifBadge')) return;
        try {
            notifSocket = new WebSocket(wsUrl('/ws/notificaciones/'));
        } catch (_) {
            return;
        }

        notifSocket.onopen = function () {
            notifReconnectMs = 1500;
        };

        notifSocket.onmessage = function (ev) {
            let data;
            try {
                data = JSON.parse(ev.data);
            } catch (_) {
                return;
            }
            if (data.event === 'estado_inicial') {
                updateNotifBadge(data.unread_notifications);
                updateChatBadge(data.unread_chat);
                onlineUsers.clear();
                (data.online_users || []).forEach((id) => onlineUsers.add(Number(id)));
                document.dispatchEvent(new CustomEvent('bops:presencia', { detail: { onlineUsers } }));
            } else if (data.event === 'notificacion_nueva') {
                updateNotifBadge(data.unread_count);
                fetchNotifResumen();
                if (data.notificacion) {
                    showToast(data.notificacion.titulo, data.notificacion.mensaje, data.notificacion.enlace, data.notificacion.nivel);
                }
            } else if (data.event === 'notificacion_conteo') {
                updateNotifBadge(data.unread_count);
                fetchNotifResumen();
            } else if (data.event === 'chat_alerta') {
                updateChatBadge(data.chat_unread_count);
                document.dispatchEvent(new CustomEvent('bops:chat_alerta', { detail: data }));
            } else if (data.event === 'chat_conteo') {
                updateChatBadge(data.chat_unread_count);
            } else if (data.event === 'presencia_cambio') {
                if (data.online) onlineUsers.add(Number(data.usuario_id));
                else onlineUsers.delete(Number(data.usuario_id));
                document.dispatchEvent(new CustomEvent('bops:presencia', { detail: { onlineUsers } }));
            }
        };

        notifSocket.onclose = function () {
            setTimeout(connectNotifSocket, Math.min(notifReconnectMs, 20000));
            notifReconnectMs = Math.min(notifReconnectMs * 1.5, 20000);
        };
    }

    // =========================================================================
    // 2. HELPERS COMPARTIDOS PARA RENDER DE MENSAJES Y SALAS DE CHAT
    // =========================================================================
    function renderMensajeHtml(msg) {
        const align = msg.es_propio ? 'align-self-end' : 'align-self-start';
        const bubbleStyle = msg.es_propio
            ? 'background-color: #3454d1; color: #ffffff; border-radius: 12px 12px 2px 12px;'
            : 'background-color: #ffffff; color: #0f172a; border: 1px solid #e6ebf2; border-radius: 12px 12px 12px 2px;';
        const metaClass = msg.es_propio ? 'text-white-50' : 'text-muted';

        let adjHtml = '';
        if (msg.adjuntos && msg.adjuntos.length) {
            adjHtml = '<div class="mt-2 d-flex flex-column gap-1">' + msg.adjuntos.map((a) => {
                if (a.es_imagen) {
                    return `<a href="${escapeHtml(a.url)}" target="_blank" rel="noopener"><img src="${escapeHtml(a.url)}" alt="${escapeHtml(a.nombre)}" class="img-fluid rounded" style="max-height: 180px;"></a>`;
                }
                const linkClass = msg.es_propio ? 'text-white text-decoration-underline' : 'text-primary text-decoration-none';
                return `<a href="${escapeHtml(a.url)}" class="fs-11 d-inline-flex align-items-center gap-1 ${linkClass}"><i data-feather="paperclip" style="width: 12px; height: 12px;"></i>${escapeHtml(a.nombre)}</a>`;
            }).join('') + '</div>';
        }

        const autorHtml = !msg.es_propio
            ? `<div class="fs-10 fw-bold text-primary mb-1">${escapeHtml(msg.emisor && msg.emisor.nombre)}</div>`
            : '';
        const cuerpoHtml = msg.contenido
            ? `<div class="fs-13" style="white-space: pre-wrap; word-break: break-word;">${escapeHtml(msg.contenido)}</div>`
            : '';

        return `
            <div class="d-flex flex-column ${align}" style="max-width: 82%;" data-msg-id="${msg.id}">
                <div class="px-3 py-2 shadow-xs" style="${bubbleStyle}">
                    ${autorHtml}
                    ${cuerpoHtml}
                    ${adjHtml}
                    <div class="fs-10 ${metaClass} text-end mt-1">${escapeHtml(msg.hora)}</div>
                </div>
            </div>
        `;
    }

    function renderSalaItemHtml(sala, activeId) {
        const isActive = Number(activeId) === Number(sala.id);
        const isOnline = sala.otro_usuario && onlineUsers.has(Number(sala.otro_usuario.id));
        const badge = sala.no_leidos > 0
            ? `<span class="badge bg-primary rounded-pill fs-10">${sala.no_leidos}</span>`
            : '';
        const dot = sala.tipo === 'DIRECTO'
            ? `<span class="position-absolute bottom-0 end-0 rounded-circle border border-white ${isOnline ? 'bg-success' : 'bg-secondary'}" style="width: 9px; height: 9px;"></span>`
            : '';
        const avatarBg = sala.tipo === 'GRUPO' ? 'bg-soft-info text-info' : 'bg-soft-primary text-primary';

        return `
            <button type="button" class="w-100 text-start border-0 border-bottom px-3 py-2 d-flex align-items-center gap-2 ${isActive ? 'bg-light' : 'bg-white'} bops-chat-sala-btn" data-sala-id="${sala.id}">
                <div class="position-relative flex-shrink-0">
                    <div class="avatar-text avatar-md ${avatarBg} fw-bold fs-12">${escapeHtml(sala.iniciales)}</div>
                    ${dot}
                </div>
                <div class="overflow-hidden flex-grow-1">
                    <div class="d-flex justify-content-between align-items-center">
                        <span class="fs-13 fw-semibold text-dark text-truncate">${escapeHtml(sala.nombre)}</span>
                        <span class="fs-10 text-muted flex-shrink-0 ms-1">${escapeHtml(sala.ultimo_hora)}</span>
                    </div>
                    <div class="d-flex justify-content-between align-items-center">
                        <span class="fs-11 text-muted text-truncate">${escapeHtml(sala.ultimo_mensaje || 'Sin mensajes aún')}</span>
                        ${badge}
                    </div>
                </div>
            </button>
        `;
    }

    // =========================================================================
    // 3. CONTROLADOR REUTILIZABLE DE SALA (PARA WIDGET Y VISTA COMPLETA)
    // =========================================================================
    function createChatController(cfg) {
        let salas = [];
        let activeSalaId = null;
        let roomSocket = null;
        let typingTimer = null;

        function setTyping(text) {
            if (!cfg.typingEl) return;
            if (text) {
                cfg.typingEl.textContent = text;
                cfg.typingEl.classList.remove('d-none');
            } else {
                cfg.typingEl.classList.add('d-none');
            }
        }

        function closeRoomSocket() {
            if (roomSocket) {
                try { roomSocket.close(); } catch (_) {}
                roomSocket = null;
            }
        }

        function renderSalasList() {
            if (!cfg.salasListEl) return;
            const q = (cfg.searchInputEl ? cfg.searchInputEl.value : '').trim().toLowerCase();
            const filtradas = q
                ? salas.filter((s) => (s.nombre || '').toLowerCase().includes(q))
                : salas;
            if (!filtradas.length) {
                cfg.salasListEl.innerHTML = '<div class="text-center text-muted py-5 fs-12">No hay conversaciones. Inicia un chat nuevo.</div>';
                return;
            }
            cfg.salasListEl.innerHTML = filtradas.map((s) => renderSalaItemHtml(s, activeSalaId)).join('');
            cfg.salasListEl.querySelectorAll('.bops-chat-sala-btn').forEach((btn) => {
                btn.addEventListener('click', () => {
                    openSala(Number(btn.getAttribute('data-sala-id')));
                });
            });
        }

        function loadSalas() {
            return fetch('/chat/api/salas/')
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (!data || !data.ok) return;
                    salas = data.salas || [];
                    updateChatBadge(data.total_no_leidos);
                    (data.online_users || []).forEach((id) => onlineUsers.add(Number(id)));
                    renderSalasList();
                })
                .catch(() => {});
        }

        function appendMessage(msg) {
            if (!cfg.messagesEl) return;
            if (cfg.messagesEl.querySelector(`[data-msg-id="${msg.id}"]`)) return;
            cfg.messagesEl.insertAdjacentHTML('beforeend', renderMensajeHtml(msg));
            cfg.messagesEl.scrollTop = cfg.messagesEl.scrollHeight;
            refreshIcons();
        }

        function connectRoomSocket(salaId) {
            closeRoomSocket();
            try {
                roomSocket = new WebSocket(wsUrl(`/ws/chat/sala/${salaId}/`));
            } catch (_) {
                return;
            }
            roomSocket.onmessage = function (ev) {
                let data;
                try { data = JSON.parse(ev.data); } catch (_) { return; }
                if (data.event === 'chat_mensaje' && data.mensaje) {
                    appendMessage(data.mensaje);
                    loadSalas();
                    if (!data.mensaje.es_propio && roomSocket && roomSocket.readyState === WebSocket.OPEN) {
                        roomSocket.send(JSON.stringify({ action: 'leer' }));
                    }
                } else if (data.event === 'chat_typing') {
                    setTyping(data.escribiendo ? `${data.nombre} está escribiendo...` : '');
                }
            };
        }

        function openSala(salaId) {
            activeSalaId = salaId;
            const sala = salas.find((s) => Number(s.id) === Number(salaId));
            if (cfg.onOpenSala) cfg.onOpenSala(sala);
            if (cfg.formEl) cfg.formEl.classList.remove('d-none');
            if (cfg.messagesEl) cfg.messagesEl.innerHTML = '<div class="text-center text-muted py-4 fs-12">Cargando mensajes...</div>';
            setTyping('');
            renderSalasList();

            fetch(`/chat/api/salas/${salaId}/mensajes/?marcar_leido=1`)
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (!data || !data.ok) return;
                    updateChatBadge(data.total_no_leidos);
                    if (!cfg.messagesEl) return;
                    if (!data.mensajes.length) {
                        cfg.messagesEl.innerHTML = '<div class="text-center text-muted my-auto fs-12">Envía el primer mensaje para comenzar.</div>';
                    } else {
                        cfg.messagesEl.innerHTML = data.mensajes.map(renderMensajeHtml).join('');
                        cfg.messagesEl.scrollTop = cfg.messagesEl.scrollHeight;
                        refreshIcons();
                    }
                    loadSalas();
                })
                .catch(() => {});

            connectRoomSocket(salaId);
        }

        function sendCurrentMessage(e) {
            e.preventDefault();
            if (!activeSalaId) return;
            const texto = cfg.inputEl ? cfg.inputEl.value.trim() : '';
            const files = cfg.fileInputEl ? Array.from(cfg.fileInputEl.files || []) : [];
            if (!texto && !files.length) return;

            const fd = new FormData();
            fd.append('contenido', texto);
            files.forEach((f) => fd.append('adjuntos', f));

            if (cfg.inputEl) cfg.inputEl.value = '';
            if (cfg.fileInputEl) cfg.fileInputEl.value = '';
            if (cfg.filesPreviewEl) {
                cfg.filesPreviewEl.innerHTML = '';
                cfg.filesPreviewEl.classList.add('d-none');
            }

            fetch(`/chat/api/salas/${activeSalaId}/mensajes/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': getCsrf() },
                body: fd,
            })
                .then((r) => r.json())
                .then((data) => {
                    if (!data.ok) {
                        showToast('Error al enviar', data.error || 'No se pudo enviar el mensaje.', '', 'PELIGRO');
                        return;
                    }
                    if (data.mensaje) appendMessage(data.mensaje);
                    loadSalas();
                })
                .catch(() => showToast('Error de red', 'No se pudo enviar el mensaje.', '', 'PELIGRO'));
        }

        if (cfg.formEl) {
            cfg.formEl.addEventListener('submit', sendCurrentMessage);
        }
        if (cfg.inputEl) {
            cfg.inputEl.addEventListener('input', () => {
                if (!roomSocket || roomSocket.readyState !== WebSocket.OPEN) return;
                roomSocket.send(JSON.stringify({ action: 'typing', escribiendo: true }));
                clearTimeout(typingTimer);
                typingTimer = setTimeout(() => {
                    if (roomSocket && roomSocket.readyState === WebSocket.OPEN) {
                        roomSocket.send(JSON.stringify({ action: 'typing', escribiendo: false }));
                    }
                }, 1400);
            });
        }
        if (cfg.fileInputEl && cfg.filesPreviewEl) {
            cfg.fileInputEl.addEventListener('change', () => {
                const files = Array.from(cfg.fileInputEl.files || []);
                if (!files.length) {
                    cfg.filesPreviewEl.innerHTML = '';
                    cfg.filesPreviewEl.classList.add('d-none');
                    return;
                }
                cfg.filesPreviewEl.innerHTML = files.map((f) => `<span class="badge bg-soft-primary text-primary fs-10">${escapeHtml(f.name)}</span>`).join('');
                cfg.filesPreviewEl.classList.remove('d-none');
            });
        }
        if (cfg.searchInputEl) {
            cfg.searchInputEl.addEventListener('input', renderSalasList);
        }

        document.addEventListener('bops:presencia', renderSalasList);
        document.addEventListener('bops:chat_alerta', () => loadSalas());

        return {
            loadSalas,
            openSala,
            closeRoomSocket,
            getActiveSalaId: () => activeSalaId,
            clearActiveSala: () => {
                activeSalaId = null;
                closeRoomSocket();
            },
        };
    }

    function iniciarChatDirecto(usuarioId, onReady) {
        fetch('/chat/api/directo/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrf(),
            },
            body: JSON.stringify({ usuario_id: usuarioId }),
        })
            .then((r) => r.json())
            .then((data) => {
                if (data.ok && data.sala && onReady) onReady(data.sala);
            })
            .catch(() => {});
    }

    // =========================================================================
    // 4. WIDGET FLOTANTE ESQUINA INFERIOR DERECHA
    // =========================================================================
    function initChatWidget() {
        const root = document.getElementById('bopsChatWidgetRoot');
        if (!root) return;

        const panel = document.getElementById('bopsChatWidgetPanel');
        const toggleBtn = document.getElementById('bopsChatWidgetToggle');
        const closeBtn = document.getElementById('bopsChatWidgetClose');
        const backBtn = document.getElementById('bopsChatWidgetBack');
        const newBtn = document.getElementById('bopsChatWidgetNewBtn');
        const titleEl = document.getElementById('bopsChatWidgetTitle');
        const subtitleEl = document.getElementById('bopsChatWidgetSubtitle');
        const viewSalas = document.getElementById('bopsChatWidgetViewSalas');
        const viewNuevo = document.getElementById('bopsChatWidgetViewNuevo');
        const viewMensajes = document.getElementById('bopsChatWidgetViewMensajes');
        const userSearch = document.getElementById('bopsChatWidgetUserSearch');
        const usersList = document.getElementById('bopsChatWidgetUsersList');

        const ctrl = createChatController({
            salasListEl: document.getElementById('bopsChatWidgetSalasList'),
            searchInputEl: document.getElementById('bopsChatWidgetSearch'),
            messagesEl: document.getElementById('bopsChatWidgetMessages'),
            typingEl: document.getElementById('bopsChatWidgetTyping'),
            formEl: document.getElementById('bopsChatWidgetForm'),
            inputEl: document.getElementById('bopsChatWidgetInput'),
            fileInputEl: document.getElementById('bopsChatWidgetFileInput'),
            filesPreviewEl: document.getElementById('bopsChatWidgetFilesPreview'),
            onOpenSala: (sala) => {
                showView('mensajes');
                if (sala) {
                    titleEl.textContent = sala.nombre;
                    subtitleEl.textContent = sala.tipo === 'GRUPO'
                        ? `${sala.total_participantes} participantes`
                        : (sala.otro_usuario && onlineUsers.has(Number(sala.otro_usuario.id)) ? 'En línea' : 'Chat directo');
                }
            },
        });

        function showView(name) {
            viewSalas.classList.toggle('d-none', name !== 'salas');
            viewNuevo.classList.toggle('d-none', name !== 'nuevo');
            viewMensajes.classList.toggle('d-none', name !== 'mensajes');
            backBtn.classList.toggle('d-none', name === 'salas');
            if (name === 'salas') {
                titleEl.textContent = 'Chat Corporativo';
                subtitleEl.textContent = 'Mensajería interna BOPS';
                ctrl.clearActiveSala();
            } else if (name === 'nuevo') {
                titleEl.textContent = 'Nuevo Chat Directo';
                subtitleEl.textContent = 'Selecciona un colaborador';
            }
            refreshIcons();
        }

        function loadUsersForWidget(q) {
            fetch(`/chat/api/usuarios/?q=${encodeURIComponent(q || '')}`)
                .then((r) => r.json())
                .then((data) => {
                    if (!data.ok) return;
                    if (!data.usuarios.length) {
                        usersList.innerHTML = '<div class="text-center text-muted py-4 fs-12">Sin resultados.</div>';
                        return;
                    }
                    usersList.innerHTML = data.usuarios.map((u) => `
                        <button type="button" class="w-100 text-start border-0 border-bottom px-3 py-2 bg-white d-flex align-items-center justify-content-between bops-widget-user-pick" data-user-id="${u.id}">
                            <div>
                                <div class="fs-12 fw-semibold text-dark">${escapeHtml(u.nombre)}</div>
                                <div class="fs-11 text-muted">${escapeHtml(u.gerencia || u.username)}</div>
                            </div>
                            <span class="badge ${u.online ? 'bg-soft-success text-success' : 'bg-soft-secondary text-secondary'} fs-10">${u.online ? 'En línea' : 'Offline'}</span>
                        </button>
                    `).join('');
                    usersList.querySelectorAll('.bops-widget-user-pick').forEach((btn) => {
                        btn.addEventListener('click', () => {
                            iniciarChatDirecto(Number(btn.getAttribute('data-user-id')), (sala) => {
                                ctrl.loadSalas().then(() => ctrl.openSala(sala.id));
                            });
                        });
                    });
                })
                .catch(() => {});
        }

        toggleBtn.addEventListener('click', () => {
            const opening = panel.classList.contains('d-none');
            panel.classList.toggle('d-none');
            if (opening) {
                ctrl.loadSalas();
                refreshIcons();
            }
        });
        closeBtn.addEventListener('click', () => panel.classList.add('d-none'));
        backBtn.addEventListener('click', () => {
            showView('salas');
            ctrl.loadSalas();
        });
        newBtn.addEventListener('click', () => {
            showView('nuevo');
            loadUsersForWidget('');
        });
        if (userSearch) {
            userSearch.addEventListener('input', () => loadUsersForWidget(userSearch.value));
        }

        // Cargar conteo inicial de chat
        ctrl.loadSalas();
    }

    // =========================================================================
    // 5. VISTA DEDICADA DE CHAT CORPORATIVO (/chat/)
    // =========================================================================
    window.BopsChatFull = {
        init: function (salaInicialId) {
            const tituloEl = document.getElementById('chatFullTituloSala');
            const subtituloEl = document.getElementById('chatFullSubtituloSala');
            const ctrl = createChatController({
                salasListEl: document.getElementById('chatFullListaSalas'),
                searchInputEl: document.getElementById('chatFullBuscarSala'),
                messagesEl: document.getElementById('chatFullMensajes'),
                typingEl: document.getElementById('chatFullTyping'),
                formEl: document.getElementById('chatFullForm'),
                inputEl: document.getElementById('chatFullInput'),
                fileInputEl: document.getElementById('chatFullFileInput'),
                filesPreviewEl: document.getElementById('chatFullAdjuntosPreview'),
                onOpenSala: (sala) => {
                    if (!sala) return;
                    if (tituloEl) tituloEl.textContent = sala.nombre;
                    if (subtituloEl) {
                        subtituloEl.textContent = sala.tipo === 'GRUPO'
                            ? `${sala.total_participantes} participantes${sala.descripcion ? ' · ' + sala.descripcion : ''}`
                            : (sala.otro_usuario && onlineUsers.has(Number(sala.otro_usuario.id)) ? 'En línea' : 'Conversación directa 1 a 1');
                    }
                },
            });

            ctrl.loadSalas().then(() => {
                if (salaInicialId) ctrl.openSala(salaInicialId);
            });

            // Modal Nuevo Chat Directo
            const modalDirecto = document.getElementById('modalChatNuevoDirecto');
            const buscarUsuario = document.getElementById('chatModalBuscarUsuario');
            const listaUsuarios = document.getElementById('chatModalListaUsuarios');

            function cargarUsuariosDirecto(q) {
                fetch(`/chat/api/usuarios/?q=${encodeURIComponent(q || '')}`)
                    .then((r) => r.json())
                    .then((data) => {
                        if (!data.ok || !listaUsuarios) return;
                        listaUsuarios.innerHTML = data.usuarios.map((u) => `
                            <button type="button" class="list-group-item list-group-item-action d-flex justify-content-between align-items-center bops-full-pick-user" data-user-id="${u.id}">
                                <div>
                                    <div class="fw-semibold fs-13 text-dark">${escapeHtml(u.nombre)}</div>
                                    <div class="fs-11 text-muted">${escapeHtml(u.gerencia || u.username)}</div>
                                </div>
                                <span class="badge ${u.online ? 'bg-soft-success text-success' : 'bg-soft-secondary text-secondary'} fs-10">${u.online ? 'En línea' : 'Offline'}</span>
                            </button>
                        `).join('') || '<div class="text-center text-muted py-3 fs-12">Sin usuarios encontrados.</div>';

                        listaUsuarios.querySelectorAll('.bops-full-pick-user').forEach((btn) => {
                            btn.addEventListener('click', () => {
                                iniciarChatDirecto(Number(btn.getAttribute('data-user-id')), (sala) => {
                                    if (window.bootstrap && modalDirecto) {
                                        const inst = window.bootstrap.Modal.getInstance(modalDirecto);
                                        if (inst) inst.hide();
                                    }
                                    ctrl.loadSalas().then(() => ctrl.openSala(sala.id));
                                });
                            });
                        });
                    });
            }

            if (modalDirecto) {
                modalDirecto.addEventListener('shown.bs.modal', () => cargarUsuariosDirecto(''));
            }
            if (buscarUsuario) {
                buscarUsuario.addEventListener('input', () => cargarUsuariosDirecto(buscarUsuario.value));
            }

            // Modal Nuevo Canal Grupal
            const modalGrupo = document.getElementById('modalChatNuevoGrupo');
            const grupoLista = document.getElementById('chatGrupoListaUsuarios');
            const grupoFiltro = document.getElementById('chatGrupoFiltroUsuarios');
            const formGrupo = document.getElementById('chatFormNuevoGrupo');
            let usuariosGrupoCache = [];

            function renderUsuariosGrupo(q) {
                if (!grupoLista) return;
                const filtro = (q || '').trim().toLowerCase();
                const items = filtro
                    ? usuariosGrupoCache.filter((u) => u.nombre.toLowerCase().includes(filtro) || u.username.toLowerCase().includes(filtro))
                    : usuariosGrupoCache;
                grupoLista.innerHTML = items.map((u) => `
                    <label class="d-flex align-items-center gap-2 py-1 px-2 rounded cursor-pointer">
                        <input type="checkbox" class="form-check-input bops-grupo-member" value="${u.id}">
                        <span class="fs-12 fw-medium text-dark">${escapeHtml(u.nombre)}</span>
                        <span class="fs-11 text-muted ms-auto">${escapeHtml(u.gerencia || '')}</span>
                    </label>
                `).join('') || '<div class="text-muted fs-12 text-center py-2">Sin usuarios.</div>';
            }

            if (modalGrupo) {
                modalGrupo.addEventListener('shown.bs.modal', () => {
                    fetch('/chat/api/usuarios/')
                        .then((r) => r.json())
                        .then((data) => {
                            if (data.ok) {
                                usuariosGrupoCache = data.usuarios || [];
                                renderUsuariosGrupo('');
                            }
                        });
                });
            }
            if (grupoFiltro) {
                grupoFiltro.addEventListener('input', () => renderUsuariosGrupo(grupoFiltro.value));
            }
            if (formGrupo) {
                formGrupo.addEventListener('submit', (e) => {
                    e.preventDefault();
                    const nombre = document.getElementById('chatGrupoNombre').value.trim();
                    const descripcion = document.getElementById('chatGrupoDescripcion').value.trim();
                    const ids = Array.from(document.querySelectorAll('.bops-grupo-member:checked')).map((cb) => Number(cb.value));

                    fetch('/chat/api/grupos/', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrf(),
                        },
                        body: JSON.stringify({ nombre, descripcion, participantes_ids: ids }),
                    })
                        .then((r) => r.json())
                        .then((data) => {
                            if (!data.ok) {
                                showToast('No se pudo crear el canal', data.error || 'Verifica los datos.', '', 'ALERTA');
                                return;
                            }
                            formGrupo.reset();
                            if (window.bootstrap && modalGrupo) {
                                const inst = window.bootstrap.Modal.getInstance(modalGrupo);
                                if (inst) inst.hide();
                            }
                            ctrl.loadSalas().then(() => ctrl.openSala(data.sala.id));
                        });
                });
            }
        },
    };

    // =========================================================================
    // 6. INICIALIZACIÓN GLOBAL
    // =========================================================================
    document.addEventListener('DOMContentLoaded', function () {
        fetchNotifResumen();
        connectNotifSocket();
        initChatWidget();

        const markAllBtn = document.getElementById('bopsNotifMarkAllBtn');
        if (markAllBtn) {
            markAllBtn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                fetch('/notificaciones/api/leer-todas/', {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrf() },
                })
                    .then((r) => r.json())
                    .then((data) => {
                        if (data.ok) {
                            updateNotifBadge(0);
                            fetchNotifResumen();
                        }
                    })
                    .catch(() => {});
            });
        }
    });
})();
