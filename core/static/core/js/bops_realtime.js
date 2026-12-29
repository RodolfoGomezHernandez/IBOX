/**
 * BOPS ERP - Cliente de Tiempo Real (Notificaciones, Presencia y Chat Corporativo)
 * Conecta con Django Channels WebSockets y sincroniza el header, widget inferior derecho y vista completa.
 * Incluye: emojis, visor integrado de imágenes/PDF, persistencia entre páginas, vistos en tiempo real y sonido.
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

    function getCurrentUserId() {
        const el = document.getElementById('bopsRealtimeToasts');
        const uid = el ? Number(el.getAttribute('data-user-id')) : 0;
        return Number.isFinite(uid) && uid > 0 ? uid : 0;
    }

    function formatBytes(bytes) {
        const n = Number(bytes) || 0;
        if (n <= 0) return '';
        if (n < 1024) return `${n} B`;
        if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
        return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    }

    // =========================================================================
    // 0A. SONIDO DE CHAT (WEB AUDIO API SIN DEPENDENCIAS EXTERNAS)
    // =========================================================================
    const SOUND_STORAGE_KEY = 'bops_chat_sound_muted';
    const ChatSound = (function () {
        let audioCtx = null;
        const playedIds = new Set();

        function isMuted() {
            try {
                return localStorage.getItem(SOUND_STORAGE_KEY) === '1';
            } catch (_) {
                return false;
            }
        }

        function setMuted(muted) {
            try {
                localStorage.setItem(SOUND_STORAGE_KEY, muted ? '1' : '0');
            } catch (_) {}
            syncButtons();
        }

        function toggleMute() {
            const next = !isMuted();
            setMuted(next);
            if (!next) {
                unlock();
                playTone();
            }
        }

        function ensureContext() {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) return null;
            if (!audioCtx) {
                try {
                    audioCtx = new Ctx();
                } catch (_) {
                    return null;
                }
            }
            if (audioCtx && audioCtx.state === 'suspended') {
                audioCtx.resume().catch(() => {});
            }
            return audioCtx;
        }

        function unlock() {
            ensureContext();
        }

        function playTone() {
            const ctx = ensureContext();
            if (!ctx || ctx.state === 'suspended') return;
            try {
                const now = ctx.currentTime;
                const notes = [
                    { freq: 783.99, start: 0, dur: 0.11 },     // G5
                    { freq: 1046.5, start: 0.085, dur: 0.16 }, // C6
                ];
                notes.forEach((n) => {
                    const osc = ctx.createOscillator();
                    const gain = ctx.createGain();
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(n.freq, now + n.start);
                    gain.gain.setValueAtTime(0.0001, now + n.start);
                    gain.gain.exponentialRampToValueAtTime(0.11, now + n.start + 0.015);
                    gain.gain.exponentialRampToValueAtTime(0.0001, now + n.start + n.dur);
                    osc.connect(gain);
                    gain.connect(ctx.destination);
                    osc.start(now + n.start);
                    osc.stop(now + n.start + n.dur + 0.02);
                });
            } catch (_) {}
        }

        function playForMessage(msg) {
            if (isMuted()) return;
            if (!msg) return;
            const myId = getCurrentUserId();
            if (msg.es_propio || (myId && msg.emisor && Number(msg.emisor.id) === myId)) {
                return;
            }
            if (msg.id) {
                if (playedIds.has(msg.id)) return;
                playedIds.add(msg.id);
                if (playedIds.size > 150) {
                    const first = playedIds.values().next().value;
                    playedIds.delete(first);
                }
            }
            playTone();
        }

        function syncButtons() {
            const muted = isMuted();
            document.querySelectorAll('.bops-chat-sound-toggle').forEach((btn) => {
                btn.setAttribute('title', muted ? 'Activar sonido del chat' : 'Silenciar sonido del chat');
                btn.setAttribute('aria-pressed', muted ? 'true' : 'false');
                btn.innerHTML = `<i data-feather="${muted ? 'volume-x' : 'volume-2'}" style="width: 15px; height: 15px;"></i>`;
            });
            refreshIcons();
        }

        function init() {
            ['pointerdown', 'keydown'].forEach((evt) => {
                document.addEventListener(evt, unlock, { once: true, passive: true });
            });
            document.addEventListener('click', (e) => {
                const btn = e.target.closest('.bops-chat-sound-toggle');
                if (!btn) return;
                e.preventDefault();
                toggleMute();
            });
            syncButtons();
        }

        return { init, playForMessage, syncButtons };
    })();

    // =========================================================================
    // 0B. VISOR INTEGRADO DE IMÁGENES Y ARCHIVOS PDF
    // =========================================================================
    const MediaViewer = (function () {
        let currentZoom = 1;
        let currentImgEl = null;

        function updateZoomUI() {
            const resetBtn = document.getElementById('bopsMediaZoomReset');
            if (resetBtn) resetBtn.textContent = `${Math.round(currentZoom * 100)}%`;
            if (currentImgEl) {
                currentImgEl.style.transform = `scale(${currentZoom})`;
                currentImgEl.style.transformOrigin = 'center center';
            }
        }

        function open(opts) {
            const modalEl = document.getElementById('bopsMediaViewerModal');
            if (!modalEl || !window.bootstrap) {
                if (opts && opts.previewUrl) window.open(opts.previewUrl, '_blank', 'noopener');
                return;
            }

            const titleEl = document.getElementById('bopsMediaViewerTitle');
            const metaEl = document.getElementById('bopsMediaViewerMeta');
            const iconEl = document.getElementById('bopsMediaViewerIcon');
            const bodyEl = document.getElementById('bopsMediaViewerBody');
            const zoomEl = document.getElementById('bopsMediaZoomControls');
            const openTabEl = document.getElementById('bopsMediaOpenTab');
            const downloadEl = document.getElementById('bopsMediaDownloadBtn');

            const isPdf = opts.type === 'pdf';
            const sizeLabel = formatBytes(opts.size);

            if (titleEl) titleEl.textContent = opts.name || (isPdf ? 'Documento PDF' : 'Imagen');
            if (metaEl) metaEl.textContent = `${isPdf ? 'Documento PDF' : 'Imagen'}${sizeLabel ? ' · ' + sizeLabel : ''}`;
            if (iconEl) {
                iconEl.innerHTML = `<i data-feather="${isPdf ? 'file-text' : 'image'}" style="width: 15px; height: 15px;"></i>`;
            }
            if (openTabEl) openTabEl.href = opts.previewUrl || opts.downloadUrl || '#';
            if (downloadEl) downloadEl.href = opts.downloadUrl || opts.previewUrl || '#';

            currentZoom = 1;
            currentImgEl = null;

            if (isPdf) {
                if (zoomEl) zoomEl.classList.add('d-none');
                bodyEl.style.backgroundColor = '#1e293b';
                bodyEl.innerHTML = `
                    <iframe
                        src="${escapeHtml(opts.previewUrl)}"
                        title="${escapeHtml(opts.name || 'PDF')}"
                        class="w-100 border-0 d-block"
                        style="height: 76vh; background: #ffffff;"
                    ></iframe>
                `;
            } else {
                if (zoomEl) zoomEl.classList.remove('d-none');
                bodyEl.style.backgroundColor = '#0f172a';
                bodyEl.innerHTML = `
                    <div class="p-3 d-flex align-items-center justify-content-center w-100 h-100" style="min-height: 60vh;">
                        <img
                            id="bopsMediaViewerImg"
                            src="${escapeHtml(opts.previewUrl)}"
                            alt="${escapeHtml(opts.name || 'Imagen')}"
                            class="rounded shadow"
                            style="max-height: 74vh; max-width: 100%; object-fit: contain; transition: transform 0.15s ease;"
                        >
                    </div>
                `;
                currentImgEl = document.getElementById('bopsMediaViewerImg');
                updateZoomUI();
            }

            refreshIcons();
            const modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
            modal.show();
        }

        function init() {
            const modalEl = document.getElementById('bopsMediaViewerModal');
            if (!modalEl) return;

            const zoomIn = document.getElementById('bopsMediaZoomIn');
            const zoomOut = document.getElementById('bopsMediaZoomOut');
            const zoomReset = document.getElementById('bopsMediaZoomReset');

            if (zoomIn) {
                zoomIn.addEventListener('click', () => {
                    currentZoom = Math.min(2.5, +(currentZoom + 0.25).toFixed(2));
                    updateZoomUI();
                });
            }
            if (zoomOut) {
                zoomOut.addEventListener('click', () => {
                    currentZoom = Math.max(0.5, +(currentZoom - 0.25).toFixed(2));
                    updateZoomUI();
                });
            }
            if (zoomReset) {
                zoomReset.addEventListener('click', () => {
                    currentZoom = 1;
                    updateZoomUI();
                });
            }

            modalEl.addEventListener('hidden.bs.modal', () => {
                const bodyEl = document.getElementById('bopsMediaViewerBody');
                if (bodyEl) bodyEl.innerHTML = '';
                currentImgEl = null;
                currentZoom = 1;
            });

            document.addEventListener('click', (e) => {
                const trigger = e.target.closest('.bops-media-preview-trigger');
                if (!trigger) return;
                e.preventDefault();
                open({
                    type: trigger.getAttribute('data-media-type') || 'image',
                    name: trigger.getAttribute('data-media-name') || '',
                    previewUrl: trigger.getAttribute('data-media-preview') || '',
                    downloadUrl: trigger.getAttribute('data-media-download') || '',
                    size: trigger.getAttribute('data-media-size') || '0',
                });
            });
        }

        return { init, open };
    })();

    // =========================================================================
    // 0C. SELECTOR DE EMOJIS COMPACTO (WIDGET Y VISTA COMPLETA)
    // =========================================================================
    const EMOJI_CATEGORIES = [
        {
            id: 'caras',
            icon: '😀',
            title: 'Caritas y reacciones',
            emojis: [
                '😀', '😄', '😁', '😊', '🙂', '😉', '😍', '🥰',
                '😎', '🤩', '🥳', '🤔', '🤨', '😐', '😅', '😂',
                '🤣', '😇', '🙃', '😬', '😮', '😯', '😢', '😭',
                '😤', '😡', '🤯', '😴', '🤒', '🤗', '🤭', '🫡',
            ],
        },
        {
            id: 'gestos',
            icon: '👍',
            title: 'Gestos y personas',
            emojis: [
                '👍', '👎', '👏', '🙌', '🤝', '🙏', '👌', '✌️',
                '🤞', '💪', '👋', '🤚', '☝️', '👉', '👈', '👇',
                '✍️', '👀', '🧠', '💼', '👷', '👩‍💻', '👨‍💻', '🧑‍🔧',
            ],
        },
        {
            id: 'trabajo',
            icon: '📋',
            title: 'Oficina y operación',
            emojis: [
                '📋', '📌', '📎', '📄', '📊', '📈', '📉', '📁',
                '🗓️', '⏰', '🔔', '📢', '💬', '📧', '📞', '💻',
                '🖥️', '🖨️', '🔧', '⚙️', '📦', '🚚', '🏭', '☕',
            ],
        },
        {
            id: 'simbolos',
            icon: '✅',
            title: 'Estados y símbolos',
            emojis: [
                '✅', '❌', '⚠️', '🚨', '❗', '❓', '💯', '🔥',
                '⭐', '🌟', '💡', '🎯', '🚀', '🎉', '🏆', '❤️',
                '💙', '💚', '💛', '🧡', '🟣', '🟢', '🔴', '🟡',
            ],
        },
    ];

    function attachEmojiPicker(btnEl, popoverEl, inputEl) {
        if (!btnEl || !popoverEl || !inputEl) return;
        let activeCategory = EMOJI_CATEGORIES[0].id;

        function insertAtCursor(emoji) {
            const start = typeof inputEl.selectionStart === 'number' ? inputEl.selectionStart : inputEl.value.length;
            const end = typeof inputEl.selectionEnd === 'number' ? inputEl.selectionEnd : inputEl.value.length;
            const val = inputEl.value;
            inputEl.value = val.slice(0, start) + emoji + val.slice(end);
            const nextPos = start + emoji.length;
            inputEl.focus();
            try {
                inputEl.setSelectionRange(nextPos, nextPos);
            } catch (_) {}
            inputEl.dispatchEvent(new Event('input', { bubbles: true }));
        }

        function renderPopover() {
            const cat = EMOJI_CATEGORIES.find((c) => c.id === activeCategory) || EMOJI_CATEGORIES[0];
            const tabsHtml = EMOJI_CATEGORIES.map((c) => `
                <button type="button" class="bops-emoji-tab ${c.id === cat.id ? 'active' : ''}" data-emoji-cat="${c.id}" title="${escapeHtml(c.title)}">${c.icon}</button>
            `).join('');
            const gridHtml = cat.emojis.map((em) => `
                <button type="button" class="bops-emoji-btn" data-emoji-val="${em}">${em}</button>
            `).join('');
            popoverEl.innerHTML = `
                <div class="bops-emoji-tabs">${tabsHtml}</div>
                <div class="bops-emoji-grid">${gridHtml}</div>
            `;
        }

        function closePopover() {
            popoverEl.classList.add('d-none');
        }

        popoverEl.addEventListener('click', (e) => {
            e.stopPropagation();
            const tab = e.target.closest('[data-emoji-cat]');
            if (tab) {
                activeCategory = tab.getAttribute('data-emoji-cat');
                renderPopover();
                return;
            }
            const emBtn = e.target.closest('[data-emoji-val]');
            if (emBtn) {
                insertAtCursor(emBtn.getAttribute('data-emoji-val'));
            }
        });

        btnEl.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const isHidden = popoverEl.classList.contains('d-none');
            document.querySelectorAll('.bops-emoji-popover').forEach((p) => p.classList.add('d-none'));
            if (isHidden) {
                renderPopover();
                popoverEl.classList.remove('d-none');
            }
        });

        document.addEventListener('click', (e) => {
            if (!popoverEl.classList.contains('d-none') && !popoverEl.contains(e.target) && !btnEl.contains(e.target)) {
                closePopover();
            }
        });

        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && !popoverEl.classList.contains('d-none')) {
                closePopover();
            }
        });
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
                if (data.mensaje) {
                    ChatSound.playForMessage(data.mensaje);
                }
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
    // 2. HELPERS COMPARTIDOS PARA RENDER DE MENSAJES, VISTOS Y SALAS DE CHAT
    // =========================================================================
    function buildReceiptInfo(vistoPor, totalDestinatarios) {
        const count = Array.isArray(vistoPor) ? vistoPor.length : 0;
        const total = Number(totalDestinatarios) || 0;
        const visto = count > 0;
        const vistoPorTodos = total > 0 && count >= total;

        let tooltip = 'Enviado';
        if (visto) {
            if (total <= 1) {
                tooltip = vistoPor[0] ? `Visto por ${vistoPor[0]}` : 'Visto';
            } else if (vistoPorTodos) {
                tooltip = `Visto por todos (${vistoPor.join(', ')})`;
            } else {
                tooltip = `Visto por ${count} de ${total}: ${vistoPor.join(', ')}`;
            }
        }
        return { visto, vistoPorTodos, tooltip };
    }

    function renderReceiptSvg(visto, vistoPorTodos, tooltip, variant) {
        const isList = variant === 'list';
        const titleAttr = escapeHtml(tooltip || (visto ? 'Visto' : 'Enviado'));
        if (!visto) {
            const color = isList ? '#94a3b8' : 'rgba(255,255,255,0.68)';
            return `<span class="bops-chat-receipt" title="${titleAttr}" aria-label="${titleAttr}"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg></span>`;
        }
        const color = isList
            ? '#3454d1'
            : (vistoPorTodos ? '#7dd3fc' : 'rgba(255,255,255,0.92)');
        return `<span class="bops-chat-receipt" title="${titleAttr}" aria-label="${titleAttr}"><svg width="16" height="14" viewBox="0 0 28 24" fill="none" stroke="${color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="19 6 8 17 3 12"></polyline><polyline points="26 6 15 17 12.5 14.5"></polyline></svg></span>`;
    }

    function renderMensajeHtml(msg) {
        const align = msg.es_propio ? 'align-self-end' : 'align-self-start';
        const bubbleStyle = msg.es_propio
            ? 'background-color: #3454d1; color: #ffffff; border-radius: 12px 12px 2px 12px;'
            : 'background-color: #ffffff; color: #0f172a; border: 1px solid #e6ebf2; border-radius: 12px 12px 12px 2px;';
        const metaClass = msg.es_propio ? 'text-white-50' : 'text-muted';

        let adjHtml = '';
        if (msg.adjuntos && msg.adjuntos.length) {
            adjHtml = '<div class="mt-2 d-flex flex-column gap-1">' + msg.adjuntos.map((a) => {
                const previewUrl = a.url_preview || a.url;
                const downloadUrl = a.url_descarga || a.url;
                if (a.es_imagen) {
                    return `
                        <a href="${escapeHtml(previewUrl)}"
                           class="d-inline-block bops-media-preview-trigger"
                           data-media-type="image"
                           data-media-name="${escapeHtml(a.nombre)}"
                           data-media-preview="${escapeHtml(previewUrl)}"
                           data-media-download="${escapeHtml(downloadUrl)}"
                           data-media-size="${Number(a.tamano_bytes) || 0}"
                           title="Ver imagen">
                            <img src="${escapeHtml(previewUrl)}" alt="${escapeHtml(a.nombre)}" class="img-fluid rounded bops-chat-img-thumb" style="max-height: 180px;">
                        </a>
                    `;
                }
                if (a.es_pdf) {
                    const cardVariant = msg.es_propio ? 'is-own' : 'is-other';
                    const sizeTxt = formatBytes(a.tamano_bytes);
                    return `
                        <a href="${escapeHtml(previewUrl)}"
                           class="bops-chat-pdf-card ${cardVariant} bops-media-preview-trigger"
                           data-media-type="pdf"
                           data-media-name="${escapeHtml(a.nombre)}"
                           data-media-preview="${escapeHtml(previewUrl)}"
                           data-media-download="${escapeHtml(downloadUrl)}"
                           data-media-size="${Number(a.tamano_bytes) || 0}"
                           title="Ver PDF en pantalla">
                            <i data-feather="file-text" style="width: 16px; height: 16px; flex-shrink: 0;"></i>
                            <div class="overflow-hidden">
                                <div class="fs-11 fw-semibold text-truncate" style="max-width: 190px;">${escapeHtml(a.nombre)}</div>
                                <div class="fs-10 opacity-75">PDF${sizeTxt ? ' · ' + escapeHtml(sizeTxt) : ''} · Clic para ver</div>
                            </div>
                        </a>
                    `;
                }
                const linkClass = msg.es_propio ? 'text-white text-decoration-underline' : 'text-primary text-decoration-none';
                return `<a href="${escapeHtml(downloadUrl)}" class="fs-11 d-inline-flex align-items-center gap-1 ${linkClass}"><i data-feather="paperclip" style="width: 12px; height: 12px;"></i>${escapeHtml(a.nombre)}</a>`;
            }).join('') + '</div>';
        }

        const autorHtml = !msg.es_propio
            ? `<div class="fs-10 fw-bold text-primary mb-1">${escapeHtml(msg.emisor && msg.emisor.nombre)}</div>`
            : '';
        const cuerpoHtml = msg.contenido
            ? `<div class="fs-13" style="white-space: pre-wrap; word-break: break-word;">${escapeHtml(msg.contenido)}</div>`
            : '';

        let receiptHtml = '';
        if (msg.es_propio) {
            const info = buildReceiptInfo(msg.visto_por || [], msg.total_destinatarios || 0);
            const visto = typeof msg.visto === 'boolean' ? msg.visto : info.visto;
            const vistoTodos = typeof msg.visto_por_todos === 'boolean' ? msg.visto_por_todos : info.vistoPorTodos;
            receiptHtml = `<span class="bops-msg-receipt-slot">${renderReceiptSvg(visto, vistoTodos, info.tooltip)}</span>`;
        }

        return `
            <div class="d-flex flex-column ${align}" style="max-width: 82%;" data-msg-id="${msg.id}" data-msg-own="${msg.es_propio ? '1' : '0'}" data-msg-time="${escapeHtml(msg.fecha_envio || '')}">
                <div class="px-3 py-2 shadow-xs" style="${bubbleStyle}">
                    ${autorHtml}
                    ${cuerpoHtml}
                    ${adjHtml}
                    <div class="fs-10 ${metaClass} text-end mt-1 d-flex align-items-center justify-content-end gap-1">
                        <span>${escapeHtml(msg.hora)}</span>
                        ${receiptHtml}
                    </div>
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
        const previewCheck = (sala.ultimo_es_propio && sala.ultimo_mensaje)
            ? renderReceiptSvg(Boolean(sala.ultimo_visto), Boolean(sala.ultimo_visto), sala.ultimo_visto ? 'Visto' : 'Enviado', 'list')
            : '';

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
                    <div class="d-flex justify-content-between align-items-center gap-1">
                        <span class="fs-11 text-muted text-truncate d-inline-flex align-items-center gap-1">${previewCheck}<span class="text-truncate">${escapeHtml(sala.ultimo_mensaje || 'Sin mensajes aún')}</span></span>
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
        const roomLecturas = new Map();

        function isControllerVisible() {
            if (document.hidden) return false;
            return typeof cfg.isVisible === 'function' ? Boolean(cfg.isVisible()) : true;
        }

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

        function sendMarkRead() {
            if (!activeSalaId || !isControllerVisible()) return;
            if (roomSocket && roomSocket.readyState === WebSocket.OPEN) {
                roomSocket.send(JSON.stringify({ action: 'leer' }));
            }
        }

        function refreshRenderedReceipts() {
            if (!cfg.messagesEl) return;
            const myId = getCurrentUserId();
            const otros = [];
            roomLecturas.forEach((p) => {
                if (Number(p.usuario_id) !== myId) {
                    otros.push(p);
                }
            });
            const totalDest = otros.length;

            cfg.messagesEl.querySelectorAll('[data-msg-own="1"]').forEach((msgEl) => {
                const slot = msgEl.querySelector('.bops-msg-receipt-slot');
                if (!slot) return;
                const msgTimeStr = msgEl.getAttribute('data-msg-time');
                const msgTime = msgTimeStr ? Date.parse(msgTimeStr) : NaN;
                const vistoPor = [];
                if (!Number.isNaN(msgTime)) {
                    otros.forEach((p) => {
                        if (p.ultimo_leido_en) {
                            const readTime = Date.parse(p.ultimo_leido_en);
                            if (!Number.isNaN(readTime) && readTime >= msgTime) {
                                vistoPor.push(p.nombre || 'Usuario');
                            }
                        }
                    });
                }
                const info = buildReceiptInfo(vistoPor, totalDest);
                slot.innerHTML = renderReceiptSvg(info.visto, info.vistoPorTodos, info.tooltip);
            });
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
                    if (!data || !data.ok) return [];
                    salas = data.salas || [];
                    updateChatBadge(data.total_no_leidos);
                    (data.online_users || []).forEach((id) => onlineUsers.add(Number(id)));
                    renderSalasList();
                    return salas;
                })
                .catch(() => []);
        }

        function appendMessage(msg) {
            if (!cfg.messagesEl) return;
            if (cfg.messagesEl.querySelector(`[data-msg-id="${msg.id}"]`)) return;
            const emptyState = cfg.messagesEl.querySelector('.bops-chat-empty-state');
            if (emptyState) emptyState.remove();
            cfg.messagesEl.insertAdjacentHTML('beforeend', renderMensajeHtml(msg));
            cfg.messagesEl.scrollTop = cfg.messagesEl.scrollHeight;
            refreshIcons();
            if (msg.es_propio) {
                refreshRenderedReceipts();
            }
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
                    if (!data.mensaje.es_propio) {
                        ChatSound.playForMessage(data.mensaje);
                        if (isControllerVisible() && roomSocket && roomSocket.readyState === WebSocket.OPEN) {
                            roomSocket.send(JSON.stringify({ action: 'leer' }));
                        }
                    }
                } else if (data.event === 'chat_typing') {
                    setTyping(data.escribiendo ? `${data.nombre} está escribiendo...` : '');
                } else if (data.event === 'chat_leido') {
                    const uid = Number(data.usuario_id);
                    const prev = roomLecturas.get(uid) || {};
                    roomLecturas.set(uid, {
                        usuario_id: uid,
                        nombre: data.nombre || prev.nombre || 'Usuario',
                        ultimo_leido_en: data.leido_en,
                    });
                    refreshRenderedReceipts();
                    const s = salas.find((item) => Number(item.id) === Number(activeSalaId));
                    if (s && s.ultimo_es_propio && uid !== getCurrentUserId()) {
                        s.ultimo_visto = true;
                        renderSalasList();
                    }
                }
            };
        }

        function openSala(salaId) {
            activeSalaId = salaId;
            roomLecturas.clear();
            const sala = salas.find((s) => Number(s.id) === Number(salaId));
            if (cfg.onOpenSala) cfg.onOpenSala(sala, salaId);
            if (cfg.formEl) cfg.formEl.classList.remove('d-none');
            if (cfg.messagesEl) cfg.messagesEl.innerHTML = '<div class="text-center text-muted py-4 fs-12">Cargando mensajes...</div>';
            setTyping('');
            renderSalasList();

            fetch(`/chat/api/salas/${salaId}/mensajes/?marcar_leido=1`)
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (!data || !data.ok) return;
                    if (Number(activeSalaId) !== Number(salaId)) return;
                    updateChatBadge(data.total_no_leidos);
                    roomLecturas.clear();
                    (data.lecturas || []).forEach((p) => {
                        roomLecturas.set(Number(p.usuario_id), p);
                    });
                    if (!cfg.messagesEl) return;
                    if (!data.mensajes.length) {
                        cfg.messagesEl.innerHTML = '<div class="text-center text-muted my-auto fs-12 bops-chat-empty-state">Envía el primer mensaje para comenzar.</div>';
                    } else {
                        cfg.messagesEl.innerHTML = data.mensajes.map(renderMensajeHtml).join('');
                        cfg.messagesEl.scrollTop = cfg.messagesEl.scrollHeight;
                        refreshIcons();
                        refreshRenderedReceipts();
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
            if (cfg.emojiPopoverEl) cfg.emojiPopoverEl.classList.add('d-none');
            if (typeof cfg.onMessageSent === 'function') cfg.onMessageSent(activeSalaId);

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
        if (cfg.emojiBtnEl && cfg.emojiPopoverEl && cfg.inputEl) {
            attachEmojiPicker(cfg.emojiBtnEl, cfg.emojiPopoverEl, cfg.inputEl);
        }
        if (cfg.inputEl) {
            cfg.inputEl.addEventListener('input', () => {
                if (typeof cfg.onDraftChange === 'function' && activeSalaId) {
                    cfg.onDraftChange(activeSalaId, cfg.inputEl.value);
                }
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
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) sendMarkRead();
        });

        return {
            loadSalas,
            openSala,
            closeRoomSocket,
            sendMarkRead,
            getSalas: () => salas,
            getActiveSalaId: () => activeSalaId,
            clearActiveSala: () => {
                activeSalaId = null;
                roomLecturas.clear();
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
    // 4. WIDGET FLOTANTE ESQUINA INFERIOR DERECHA (CON PERSISTENCIA ENTRE PÁGINAS)
    // =========================================================================
    function initChatWidget() {
        const root = document.getElementById('bopsChatWidgetRoot');
        if (!root) return;

        const panel = document.getElementById('bopsChatWidgetPanel');
        const toggleBtn = document.getElementById('bopsChatWidgetToggle');
        const closeBtn = document.getElementById('bopsChatWidgetClose');
        const backBtn = document.getElementById('bopsChatWidgetBack');
        const newBtn = document.getElementById('bopsChatWidgetNewBtn');
        const expandLink = document.getElementById('bopsChatWidgetExpand');
        const titleEl = document.getElementById('bopsChatWidgetTitle');
        const subtitleEl = document.getElementById('bopsChatWidgetSubtitle');
        const viewSalas = document.getElementById('bopsChatWidgetViewSalas');
        const viewNuevo = document.getElementById('bopsChatWidgetViewNuevo');
        const viewMensajes = document.getElementById('bopsChatWidgetViewMensajes');
        const userSearch = document.getElementById('bopsChatWidgetUserSearch');
        const usersList = document.getElementById('bopsChatWidgetUsersList');
        const inputEl = document.getElementById('bopsChatWidgetInput');
        const baseExpandHref = expandLink ? expandLink.getAttribute('href') : '/chat/';

        const STATE_KEY = `bops_chat_widget_state_u${getCurrentUserId() || '0'}`;

        function loadState() {
            try {
                const raw = sessionStorage.getItem(STATE_KEY);
                if (!raw) return { open: false, view: 'salas', salaId: null, drafts: {} };
                const parsed = JSON.parse(raw);
                return {
                    open: Boolean(parsed.open),
                    view: parsed.view || 'salas',
                    salaId: parsed.salaId ? Number(parsed.salaId) : null,
                    drafts: parsed.drafts && typeof parsed.drafts === 'object' ? parsed.drafts : {},
                };
            } catch (_) {
                return { open: false, view: 'salas', salaId: null, drafts: {} };
            }
        }

        function saveState(patch) {
            const current = loadState();
            const next = Object.assign({}, current, patch);
            try {
                sessionStorage.setItem(STATE_KEY, JSON.stringify(next));
            } catch (_) {}
            return next;
        }

        function saveDraft(salaId, text) {
            if (!salaId) return;
            const current = loadState();
            const drafts = Object.assign({}, current.drafts);
            if (text) drafts[String(salaId)] = text;
            else delete drafts[String(salaId)];
            saveState({ drafts });
        }

        function updateExpandHref(salaId) {
            if (!expandLink) return;
            expandLink.setAttribute('href', salaId ? `${baseExpandHref}?sala=${salaId}` : baseExpandHref);
        }

        const ctrl = createChatController({
            salasListEl: document.getElementById('bopsChatWidgetSalasList'),
            searchInputEl: document.getElementById('bopsChatWidgetSearch'),
            messagesEl: document.getElementById('bopsChatWidgetMessages'),
            typingEl: document.getElementById('bopsChatWidgetTyping'),
            formEl: document.getElementById('bopsChatWidgetForm'),
            inputEl: inputEl,
            fileInputEl: document.getElementById('bopsChatWidgetFileInput'),
            filesPreviewEl: document.getElementById('bopsChatWidgetFilesPreview'),
            emojiBtnEl: document.getElementById('bopsChatWidgetEmojiBtn'),
            emojiPopoverEl: document.getElementById('bopsChatWidgetEmojiPopover'),
            isVisible: () => !panel.classList.contains('d-none') && !viewMensajes.classList.contains('d-none'),
            onDraftChange: (salaId, val) => saveDraft(salaId, val),
            onMessageSent: (salaId) => saveDraft(salaId, ''),
            onOpenSala: (sala, salaId) => {
                showView('mensajes', false);
                saveState({ open: true, view: 'mensajes', salaId: salaId || (sala && sala.id) || null });
                updateExpandHref(salaId || (sala && sala.id));
                if (sala) {
                    titleEl.textContent = sala.nombre;
                    subtitleEl.textContent = sala.tipo === 'GRUPO'
                        ? `${sala.total_participantes} participantes`
                        : (sala.otro_usuario && onlineUsers.has(Number(sala.otro_usuario.id)) ? 'En línea' : 'Chat directo');
                }
                if (inputEl) {
                    const st = loadState();
                    const draft = st.drafts[String(salaId || (sala && sala.id) || '')] || '';
                    inputEl.value = draft;
                }
            },
        });

        function showView(name, persist) {
            viewSalas.classList.toggle('d-none', name !== 'salas');
            viewNuevo.classList.toggle('d-none', name !== 'nuevo');
            viewMensajes.classList.toggle('d-none', name !== 'mensajes');
            backBtn.classList.toggle('d-none', name === 'salas');
            if (name === 'salas') {
                titleEl.textContent = 'Chat Corporativo';
                subtitleEl.textContent = 'Mensajería interna BOPS';
                ctrl.clearActiveSala();
                updateExpandHref(null);
                if (persist !== false) saveState({ view: 'salas', salaId: null });
            } else if (name === 'nuevo') {
                titleEl.textContent = 'Nuevo Chat Directo';
                subtitleEl.textContent = 'Selecciona un colaborador';
                updateExpandHref(null);
                if (persist !== false) saveState({ view: 'nuevo', salaId: null });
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
            saveState({ open: opening });
            if (opening) {
                ctrl.loadSalas().then(() => {
                    if (ctrl.getActiveSalaId()) {
                        ctrl.sendMarkRead();
                    }
                });
                refreshIcons();
            }
        });
        closeBtn.addEventListener('click', () => {
            panel.classList.add('d-none');
            saveState({ open: false });
        });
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

        // Restaurar estado persistido al navegar por la web
        const saved = loadState();
        if (saved.open) {
            panel.classList.remove('d-none');
            if (saved.view === 'nuevo') {
                showView('nuevo', false);
                loadUsersForWidget('');
            } else if (saved.view === 'mensajes' && saved.salaId) {
                showView('mensajes', false);
            }
            refreshIcons();
        }

        ctrl.loadSalas().then((loadedSalas) => {
            if (saved.open && saved.view === 'mensajes' && saved.salaId) {
                const exists = (loadedSalas || []).some((s) => Number(s.id) === Number(saved.salaId));
                if (exists) {
                    ctrl.openSala(saved.salaId);
                } else {
                    showView('salas');
                }
            }
        });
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
                emojiBtnEl: document.getElementById('chatFullEmojiBtn'),
                emojiPopoverEl: document.getElementById('chatFullEmojiPopover'),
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
        ChatSound.init();
        MediaViewer.init();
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
