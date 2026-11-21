/**
 * notificaciones.js
 * Cliente SSE y gestor interactivo del Sistema de Notificaciones de Nimbus ERP.
 * Integra:
 *  - EventSource (Server-Sent Events) en tiempo real
 *  - Contador badge dinámico en la campana
 *  - Desplegable con historial reciente
 *  - Toasts emergentes reactivos al recibir nuevas alertas
 *  - Marcado de notificaciones como leídas
 */

(function () {
    'use strict';

    const config = window.NIMBUS_NOTIFICACIONES_CONFIG || window.AURORA_NOTIFICACIONES_CONFIG || {};
    if (!config.resumenUrl) {
        return;
    }

    let panelAbierto = false;

    // Elementos del DOM
    const btnCampana = document.getElementById('btnNotificacionesCampana');
    const badgeConteo = document.getElementById('badgeNotificacionesConteo');
    const panelDesplegable = document.getElementById('panelNotificacionesDesplegable');
    const listaDesplegable = document.getElementById('listaNotificacionesDesplegable');
    const btnMarcarTodas = document.getElementById('btnMarcarTodasLeidas');
    const contenedorToasts = document.getElementById('toastNotificationsContainer');

    // ── GESTIÓN DEL BADGE ────────────────────────────────────────────────────────
    function actualizarBadge(conteo) {
        if (!badgeConteo) return;
        const num = parseInt(conteo, 10) || 0;
        if (num > 0) {
            badgeConteo.textContent = num > 99 ? '99+' : num;
            badgeConteo.classList.remove('hidden');
        } else {
            badgeConteo.textContent = '0';
            badgeConteo.classList.add('hidden');
        }
    }

    // ── RENDERIZADO DE ITEMS EN DESPLEGABLE ─────────────────────────────────────
    function generarAvatarHTML(emisor) {
        if (emisor && emisor.foto) {
            return `<img src="${emisor.foto}" alt="${emisor.nombre || ''}" class="w-8 h-8 rounded-full object-cover shrink-0 ring-1 ring-slate-200">`;
        }
        const iniciales = (emisor && emisor.iniciales) ? emisor.iniciales : 'AU';
        return `<div class="w-8 h-8 rounded-full bg-[var(--aurora-navy)] text-white text-[11px] font-bold flex items-center justify-center shrink-0 ring-1 ring-white/50">${iniciales}</div>`;
    }

    function renderizarItemNotificacion(notif) {
        const item = document.createElement('div');
        item.className = `p-3 transition cursor-pointer flex gap-3 items-start relative group ${notif.leida ? 'bg-white hover:bg-slate-50' : 'bg-orange-50/40 hover:bg-orange-50/70 border-l-2 border-[#FF5500]'}`;
        item.setAttribute('data-id', notif.id);

        const avatar = generarAvatarHTML(notif.emisor);
        const dotNoLeida = notif.leida ? '' : `<span class="w-2 h-2 rounded-full bg-[#FF5500] shrink-0 mt-1" title="No leída"></span>`;

        item.innerHTML = `
            ${avatar}
            <div class="flex-1 min-w-0">
                <div class="flex items-center justify-between gap-1 mb-0.5">
                    <span class="text-[10px] font-bold uppercase tracking-wider text-[var(--aurora-sky)]">${notif.modulo_display || notif.modulo}</span>
                    <span class="text-[10px] text-slate-400 whitespace-nowrap">${notif.tiempo_relativo || ''}</span>
                </div>
                <h4 class="text-xs font-semibold text-slate-900 truncate">${notif.titulo}</h4>
                <p class="text-xs text-slate-500 line-clamp-2 mt-0.5 leading-snug">${notif.mensaje}</p>
            </div>
            ${dotNoLeida}
        `;

        item.addEventListener('click', function (e) {
            e.preventDefault();
            marcarLeida(notif.id, notif.enlace);
        });

        return item;
    }

    function cargarNotificacionesEnPanel(notificaciones) {
        if (!listaDesplegable) return;
        listaDesplegable.innerHTML = '';

        if (!notificaciones || notificaciones.length === 0) {
            listaDesplegable.innerHTML = `
                <div class="p-6 text-center text-xs text-slate-400">
                    <i class="fa-regular fa-bell-slash text-2xl text-slate-300 mb-2 block"></i>
                    No tienes notificaciones pendientes
                </div>
            `;
            return;
        }

        notificaciones.forEach(notif => {
            const item = renderizarItemNotificacion(notif);
            listaDesplegable.appendChild(item);
        });
    }

    // ── TOASTS EMERGENTES (TIEMPO REAL) ─────────────────────────────────────────
    function mostrarToast(notif) {
        if (!contenedorToasts) return;

        const toast = document.createElement('div');
        toast.className = 'pointer-events-auto transform transition-all duration-300 ease-out translate-x-full opacity-0 flex items-start gap-3 p-3.5 rounded-xl border border-slate-200/80 bg-white/95 backdrop-blur shadow-2xl relative overflow-hidden group cursor-pointer';
        toast.style.borderLeft = '4px solid #FF5500';

        const avatar = generarAvatarHTML(notif.emisor);

        toast.innerHTML = `
            ${avatar}
            <div class="flex-1 min-w-0 pr-4">
                <div class="flex items-center justify-between mb-0.5">
                    <span class="text-[10px] font-bold uppercase tracking-wider text-[var(--aurora-orange)]">${notif.modulo_display || notif.modulo}</span>
                    <span class="text-[10px] text-slate-400">Ahora</span>
                </div>
                <h4 class="text-xs font-bold text-[var(--aurora-charcoal)] truncate">${notif.titulo}</h4>
                <p class="text-xs text-slate-600 line-clamp-2 mt-0.5 leading-snug">${notif.mensaje}</p>
            </div>
            <button type="button" class="absolute top-2 right-2 text-slate-400 hover:text-slate-700 transition p-1 text-xs" title="Cerrar">
                <i class="fa-solid fa-xmark"></i>
            </button>
        `;

        // Clic en el botón cerrar
        const btnCerrar = toast.querySelector('button');
        if (btnCerrar) {
            btnCerrar.addEventListener('click', (e) => {
                e.stopPropagation();
                cerrarToast(toast);
            });
        }

        // Clic en el toast para abrir enlace
        toast.addEventListener('click', () => {
            marcarLeida(notif.id, notif.enlace);
            cerrarToast(toast);
        });

        contenedorToasts.appendChild(toast);

        // Animación de entrada
        requestAnimationFrame(() => {
            toast.classList.remove('translate-x-full', 'opacity-0');
        });

        // Auto cierre a los 6 segundos
        setTimeout(() => {
            cerrarToast(toast);
        }, 6000);
    }

    function cerrarToast(toast) {
        if (!toast || !toast.parentNode) return;
        toast.classList.add('translate-x-full', 'opacity-0');
        setTimeout(() => {
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }, 300);
    }

    // ── ACCIONES: MARCAR LEÍDA Y LEER TODAS ──────────────────────────────────────
    function marcarLeida(id, enlaceDestino) {
        const url = `${config.leerUrlBase}${id}/leer/`;
        fetch(url, {
            method: 'POST',
            headers: {
                'X-CSRFToken': config.csrfToken,
                'Content-Type': 'application/json'
            }
        })
        .then(res => res.json())
        .then(data => {
            if (data.ok) {
                actualizarBadge(data.unread_count);
                // Marcar visualmente el item en el panel
                if (listaDesplegable) {
                    const itemEl = listaDesplegable.querySelector(`[data-id="${id}"]`);
                    if (itemEl) {
                        itemEl.classList.remove('bg-orange-50/40', 'hover:bg-orange-50/70', 'border-l-2', 'border-[#FF5500]');
                        itemEl.classList.add('bg-white', 'hover:bg-slate-50');
                        const dot = itemEl.querySelector('.bg-\\[\\#FF5500\\]');
                        if (dot) dot.remove();
                    }
                }
            }
            if (enlaceDestino && enlaceDestino.trim() !== '') {
                window.location.href = enlaceDestino;
            }
        })
        .catch(err => {
            console.error('Error al marcar notificación leída:', err);
            if (enlaceDestino && enlaceDestino.trim() !== '') {
                window.location.href = enlaceDestino;
            }
        });
    }

    function marcarTodasLeidas() {
        if (!config.leerTodasUrl) return;
        fetch(config.leerTodasUrl, {
            method: 'POST',
            headers: {
                'X-CSRFToken': config.csrfToken,
                'Content-Type': 'application/json'
            }
        })
        .then(res => res.json())
        .then(data => {
            if (data.ok) {
                actualizarBadge(0);
                if (listaDesplegable) {
                    listaDesplegable.querySelectorAll('[data-id]').forEach(itemEl => {
                        itemEl.classList.remove('bg-orange-50/40', 'hover:bg-orange-50/70', 'border-l-2', 'border-[#FF5500]');
                        itemEl.classList.add('bg-white', 'hover:bg-slate-50');
                        const dot = itemEl.querySelector('.bg-\\[\\#FF5500\\]');
                        if (dot) dot.remove();
                    });
                }
            }
        })
        .catch(err => console.error('Error al marcar todas leídas:', err));
    }

    // ── GESTIÓN DE CONSULTA PERIÓDICA (POLLING INTELIGENTE) ───────────────────
    let inicializado = false;
    let ultimoIdVisto = 0;
    const idsNotificadosToast = new Set();
    let intervaloPolling = null;
    let ultimaConsulta = Date.now();
    const FRECUENCIA_POLLING_MS = 35000; // 35 segundos

    function consultarResumen(callback) {
        if (!config.resumenUrl) return;
        fetch(config.resumenUrl, {
            headers: {
                'X-Requested-With': 'XMLHttpRequest'
            }
        })
            .then(res => res.json())
            .then(data => {
                if (data.ok) {
                    actualizarBadge(data.unread_count);
                    cargarNotificacionesEnPanel(data.notificaciones);

                    if (data.notificaciones && data.notificaciones.length > 0) {
                        const maxId = Math.max(...data.notificaciones.map(n => n.id));

                        if (inicializado) {
                            // Detectar notificaciones nuevas no leídas que no se hayan alertado previamente
                            const nuevas = data.notificaciones.filter(n => !n.leida && n.id > ultimoIdVisto && !idsNotificadosToast.has(n.id));
                            nuevas.reverse().forEach(notif => {
                                idsNotificadosToast.add(notif.id);
                                mostrarToast(notif);
                                if (btnCampana) {
                                    btnCampana.classList.add('ring-2', 'ring-[var(--aurora-orange)]');
                                    setTimeout(() => btnCampana.classList.remove('ring-2', 'ring-[var(--aurora-orange)]'), 1200);
                                }
                            });
                        } else {
                            // En la primera carga, registrar IDs existentes sin disparar toasts retroactivos
                            data.notificaciones.forEach(n => idsNotificadosToast.add(n.id));
                            inicializado = true;
                        }

                        if (maxId > ultimoIdVisto) {
                            ultimoIdVisto = maxId;
                        }
                    } else {
                        inicializado = true;
                    }

                    if (callback) callback(data);
                }
            })
            .catch(err => console.error('Error al consultar resumen de notificaciones:', err));
    }

    function iniciarPolling() {
        if (intervaloPolling) clearInterval(intervaloPolling);
        intervaloPolling = setInterval(() => {
            if (!document.hidden) {
                ultimaConsulta = Date.now();
                consultarResumen();
            }
        }, FRECUENCIA_POLLING_MS);

        // Cuando el usuario regresa a la pestaña, refrescar si pasaron más de 30 segundos
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && (Date.now() - ultimaConsulta > 30000)) {
                ultimaConsulta = Date.now();
                consultarResumen();
            }
        });
    }

    // ── TOGGLE Y CONTROL DEL DESPLEGABLE ────────────────────────────────────────
    function abrirPanel() {
        if (!panelDesplegable) return;
        panelDesplegable.classList.remove('hidden');
        requestAnimationFrame(() => {
            panelDesplegable.classList.remove('opacity-0', 'scale-95');
            panelDesplegable.classList.add('opacity-100', 'scale-100');
        });
        panelAbierto = true;
        if (btnCampana) btnCampana.setAttribute('aria-expanded', 'true');
        // Refrescar listado inmediatamente al abrir
        consultarResumen();
    }

    function cerrarPanel() {
        if (!panelDesplegable) return;
        panelDesplegable.classList.remove('opacity-100', 'scale-100');
        panelDesplegable.classList.add('opacity-0', 'scale-95');
        setTimeout(() => {
            panelDesplegable.classList.add('hidden');
        }, 150);
        panelAbierto = false;
        if (btnCampana) btnCampana.setAttribute('aria-expanded', 'false');
    }

    function togglePanel() {
        if (panelAbierto) {
            cerrarPanel();
        } else {
            abrirPanel();
        }
    }

    // ── INICIALIZACIÓN ─────────────────────────────────────────────────────────
    document.addEventListener('DOMContentLoaded', function () {
        if (btnCampana) {
            btnCampana.addEventListener('click', function (e) {
                e.stopPropagation();
                togglePanel();
            });
        }

        if (btnMarcarTodas) {
            btnMarcarTodas.addEventListener('click', function (e) {
                e.stopPropagation();
                marcarTodasLeidas();
            });
        }

        // Cerrar al hacer clic fuera
        document.addEventListener('click', function (e) {
            if (panelAbierto && panelDesplegable && !panelDesplegable.contains(e.target) && !btnCampana.contains(e.target)) {
                cerrarPanel();
            }
        });

        // Consulta inicial al cargar la página
        consultarResumen();

        // Iniciar polling ligero periódico
        iniciarPolling();
    });

})();
