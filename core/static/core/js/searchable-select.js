/**
 * People Analytics - Componente Universal de Select Buscable (Searchable Combobox)
 *
 * Características clave:
 * 1. Campo de texto interactivo: Muestra con total claridad la palabra que el usuario escribe en tiempo real.
 * 2. Filtrado reactivo de opciones: Despliega al instante las opciones coincidentes resaltando la palabra buscada.
 * 3. Optimización para listados grandes: Límite inteligente de renderizado (hasta 80 items con contador)
 *    para mantener 60 FPS incluso con miles de opciones.
 * 4. Botón rápido de limpieza (✕) para iniciar una nueva búsqueda con un solo clic.
 * 5. Navegación por teclado completa (↑, ↓, Enter, Escape, Tab) con auto-scroll a la opción activa.
 * 6. Validación estricta según AGENTS.md: No admite datos arbitrarios; al desenfocar o confirmar,
 *    solo se aceptan opciones válidas, revirtiendo a la última opción seleccionada o vacío si no coincide.
 * 7. Sincronización bidireccional total con el <select> de Django (eventos 'change' e 'input').
 * 8. Soporte de MutationObserver para selects dinámicos (cascadas de Región -> Ciudad -> Comuna -> Sector).
 */
(function () {
    'use strict';

    function esDispositivoMovil() {
        // 1. Detección por User Agent (teléfonos y tablets: iPhone, iPad, Android, etc.)
        const esUAMovil = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);

        // 2. Detección por pantalla táctil (coarse pointer: dedos en pantalla)
        const esTactil = (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) ||
                         ('ontouchstart' in window) ||
                         (navigator.maxTouchPoints > 0);

        // 3. Detección por ancho de pantalla responsive (< 768px estándar móvil Tailwind 'md')
        const esAnchoMovil = window.innerWidth < 768;

        // Si es un dispositivo móvil real (UA), o táctil con ancho no de escritorio (< 1024px), o ancho móvil
        return esUAMovil || (esTactil && window.innerWidth < 1024) || esAnchoMovil;
    }

    function normalizarTexto(texto) {
        if (!texto) return '';
        return String(texto)
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .trim();
    }

    function escaparHTML(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function escaparRegExp(str) {
        return str.replace(/[-[\]{}()*+?.,\\^$|#\s]/g, '\\$&');
    }

    class SearchableSelect {
        constructor(selectElement) {
            this.select = selectElement;
            if (
                this.select.dataset.searchableInitialized === 'true' ||
                this.select.closest('.flatpickr-calendar') ||
                this.select.classList.contains('flatpickr-monthDropdown-months') ||
                this.select.closest('[data-searchable-ignore]') ||
                this.select.hasAttribute('data-no-search') ||
                this.select.classList.contains('no-search')
            ) {
                return;
            }

            // En dispositivos móviles se preserva 100% el selector nativo original
            // para que el sistema operativo despliegue su selector a pantalla completa con toda la lista
            if (esDispositivoMovil()) {
                return;
            }

            this.select.dataset.searchableInitialized = 'true';
            this.select._searchableInstance = this;

            this.activeIndex = -1;
            this.isOpen = false;
            this.options = [];
            this.itemsVisibles = [];
            this.estaEscribiendo = false;

            // Manejador vinculado para scroll y resize
            this.onScrollOrResize = () => {
                if (this.isOpen) {
                    this.posicionarDropdown();
                }
            };

            this.init();
        }

        init() {
            this.leerOpciones();
            this.crearDOM();
            this.aplicarModoDispositivo();
            this.vincularEventos();
            this.observarMutaciones();
            this.actualizarDesdeSelect();
        }

        leerOpciones() {
            this.options = [];
            const selectOptions = Array.from(this.select.options);
            selectOptions.forEach((opt, index) => {
                const text = opt.text ? opt.text.trim() : '';
                this.options.push({
                    index: index,
                    value: opt.value,
                    text: text,
                    normText: normalizarTexto(text),
                    disabled: opt.disabled,
                    selected: opt.selected,
                    isPlaceholder: opt.value === '' && (index === 0 || text.toLowerCase().startsWith('selecciona')),
                });
            });
        }

        crearDOM() {
            // Contenedor ancla en el formulario
            this.wrapper = document.createElement('div');
            this.wrapper.className = 'searchable-select-wrapper relative w-full inline-block select-none';

            // Caja de entrada
            this.inputGroup = document.createElement('div');
            this.inputGroup.className = 'relative flex items-center w-full';

            // Campo visible
            this.input = document.createElement('input');
            this.input.type = 'text';
            this.input.autocomplete = 'off';
            this.input.spellcheck = false;

            let clasesInput = 'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm ' +
                              'focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200 ' +
                              'bg-white text-slate-800 font-medium transition pr-16 truncate shadow-sm';

            if (this.select.classList.contains('bg-slate-100') || this.select.disabled) {
                clasesInput += ' bg-slate-100 cursor-not-allowed opacity-75';
            }
            this.input.className = clasesInput;
            this.input.disabled = this.select.disabled;
            this.input.required = this.select.required && !this.select.value;

            // Botón limpiar búsqueda (✕)
            this.clearBtn = document.createElement('button');
            this.clearBtn.type = 'button';
            this.clearBtn.className = 'searchable-select-clear hidden absolute right-8 top-1/2 -translate-y-1/2 ' +
                                      'w-5 h-5 flex items-center justify-center rounded-full text-slate-400 ' +
                                      'hover:text-rose-500 hover:bg-slate-100 transition-colors text-xs focus:outline-none';
            this.clearBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
            this.clearBtn.title = 'Limpiar campo';

            // Icono de flecha (chevron)
            this.arrow = document.createElement('span');
            this.arrow.className = 'searchable-select-arrow absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none transition-transform duration-200';
            this.arrow.innerHTML = '<i class="fa-solid fa-chevron-down text-xs"></i>';

            this.inputGroup.appendChild(this.input);
            this.inputGroup.appendChild(this.clearBtn);
            this.inputGroup.appendChild(this.arrow);

            // Menú desplegable flotante MONTADO EN EL BODY (Portal)
            // Esto evita que modales con overflow-hidden o tamaños reducidos lo recorten
            this.dropdown = document.createElement('div');
            this.dropdown.className = 'searchable-select-dropdown hidden fixed z-[99999] ' +
                                     'bg-white border border-slate-200 rounded-xl shadow-2xl py-1 text-sm flex flex-col divide-y divide-slate-100 transition-opacity';

            // Cabecera del dropdown
            this.dropdownHeader = document.createElement('div');
            this.dropdownHeader.className = 'px-3 py-1.5 bg-slate-50 flex items-center justify-between text-[11px] font-semibold text-slate-500 uppercase tracking-wider select-none';
            
            this.conteoEl = document.createElement('span');
            this.conteoEl.className = 'resultado-conteo';
            this.conteoEl.textContent = 'Opciones';

            this.desktopHint = document.createElement('span');
            this.desktopHint.className = 'desktop-hint text-slate-400 font-normal lowercase';
            this.desktopHint.textContent = '↑↓ enter';

            this.dropdownHeader.appendChild(this.conteoEl);
            this.dropdownHeader.appendChild(this.desktopHint);
            this.dropdown.appendChild(this.dropdownHeader);

            // Lista deslizable de opciones con scroll táctil suave
            this.optionsList = document.createElement('div');
            this.optionsList.className = 'overflow-y-auto divide-y divide-slate-50 py-0.5 touch-pan-y overscroll-contain';
            this.dropdown.appendChild(this.optionsList);

            // Insertar wrapper en el DOM como hermano previo al select nativo
            this.select.parentNode.insertBefore(this.wrapper, this.select);
            this.wrapper.appendChild(this.inputGroup);

            // Montar menú flotante directamente en document.body para desacoplar de cualquier overflow
            document.body.appendChild(this.dropdown);
        }

        /**
         * Aplica la configuración según el tipo de dispositivo (Móvil vs. Escritorio).
         * En móvil: se restaura el select nativo puro para que el sistema operativo despliegue
         *           su selector a pantalla completa con toda la lista, tal como estaba anteriormente.
         * En escritorio: se activa el combobox buscable con portal flotante y atajos de teclado.
         */
        aplicarModoDispositivo() {
            if (esDispositivoMovil()) {
                this.destruir();
                return;
            }

            // Modo Escritorio: Combobox buscable interactivo con portal flotante en document.body
            this.select.style.position = 'absolute';
            this.select.style.opacity = '0';
            this.select.style.pointerEvents = 'none';
            this.select.style.height = '0';
            this.select.style.width = '0';
            this.select.style.display = 'none';
            this.select.tabIndex = -1;
            this.select.setAttribute('aria-hidden', 'true');

            if (this.wrapper) this.wrapper.style.display = '';
            this.input.readOnly = false;
            this.input.removeAttribute('inputmode');
            this.input.classList.remove('cursor-pointer');
            this.input.style.caretColor = '';
            if (this.desktopHint) this.desktopHint.classList.remove('hidden');
            this.actualizarBotonLimpiar();
            this.actualizarDesdeSelect();
        }

        vincularEventos() {
            let focoRecienteTimestamp = 0;

            // Evento Foco (solo escritorio, para evitar conflicto focus->click en dispositivos táctiles)
            this.input.addEventListener('focus', () => {
                if (esDispositivoMovil()) return;
                this.estaEscribiendo = false;
                focoRecienteTimestamp = Date.now();
                if (!this.isOpen) {
                    this.abrirDropdown();
                }
                setTimeout(() => {
                    if (this.input.value && !this.input.readOnly) {
                        this.input.select();
                    }
                }, 30);
            });

            // Evento Clic unificado en todo el inputGroup (input, flecha y contenedor)
            this.inputGroup.addEventListener('click', (e) => {
                if (this.select.disabled) return;
                if (e.target === this.clearBtn || this.clearBtn.contains(e.target)) return;

                // Si se acaba de abrir por el foco en los últimos 350ms (mismo clic del ratón),
                // no debemos invertir la acción y cerrarlo inmediatamente.
                if (Date.now() - focoRecienteTimestamp < 350) {
                    if (!this.isOpen) {
                        this.abrirDropdown();
                    }
                    return;
                }

                if (this.isOpen) {
                    this.cerrarDropdown();
                } else {
                    this.abrirDropdown();
                }
            });

            // Escritura en tiempo real (exclusivo para escritorio)
            this.input.addEventListener('input', () => {
                if (esDispositivoMovil()) return;
                this.estaEscribiendo = true;
                this.actualizarBotonLimpiar();
                if (!this.isOpen) {
                    this.abrirDropdown();
                }
                this.filtrarOpciones(this.input.value);
            });

            // Botón Limpiar
            this.clearBtn.addEventListener('mousedown', (e) => {
                e.preventDefault();
                this.input.value = '';
                this.estaEscribiendo = true;
                this.actualizarBotonLimpiar();
                this.filtrarOpciones('');
                this.input.focus();
            });

            // Control por Teclado en Escritorio
            this.input.addEventListener('keydown', (e) => {
                if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    if (!this.isOpen) {
                        this.abrirDropdown();
                    } else {
                        this.moverSeleccionTeclado(1);
                    }
                } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    if (!this.isOpen) {
                        this.abrirDropdown();
                    } else {
                        this.moverSeleccionTeclado(-1);
                    }
                } else if (e.key === 'Enter') {
                    if (this.isOpen) {
                        e.preventDefault();
                        this.confirmarSeleccionActual();
                    }
                } else if (e.key === 'Escape') {
                    if (this.isOpen) {
                        e.preventDefault();
                        this.revertirASeleccionValida();
                        this.cerrarDropdown();
                    }
                } else if (e.key === 'Tab') {
                    if (this.isOpen) {
                        this.confirmarSeleccionActual();
                        this.cerrarDropdown();
                    }
                }
            });

            // Desenfocar (blur)
            this.input.addEventListener('blur', () => {
                setTimeout(() => {
                    const elemActivo = document.activeElement;
                    if (!this.wrapper.contains(elemActivo) && !this.dropdown.contains(elemActivo)) {
                        this.validarTextoIngresado();
                        this.cerrarDropdown();
                    }
                }, 160);
            });

            // Sincronizar si el select subyacente cambia externamente
            this.select.addEventListener('change', () => {
                this.actualizarDesdeSelect();
            });

            if (this.select.form) {
                this.select.form.addEventListener('reset', () => {
                    setTimeout(() => this.actualizarDesdeSelect(), 0);
                });
            }

            // Cerrar si se hace clic fuera del componente o del dropdown en el portal
            document.addEventListener('click', (e) => {
                if (this.isOpen && !this.wrapper.contains(e.target) && !this.dropdown.contains(e.target)) {
                    this.validarTextoIngresado();
                    this.cerrarDropdown();
                }
            });

            // Reaccionar a cambios de tamaño de pantalla (ej. giro de dispositivo móvil)
            window.addEventListener('resize', () => {
                this.aplicarModoDispositivo();
            });
        }

        observarMutaciones() {
            // Observer para cambios en las opciones del select nativo (ej. cascadas de localidades)
            this.observer = new MutationObserver((mutations) => {
                let optionsChanged = false;
                for (const m of mutations) {
                    if (m.type === 'childList') {
                        optionsChanged = true;
                        break;
                    }
                }
                if (optionsChanged) {
                    this.leerOpciones();
                    this.actualizarDesdeSelect();
                    if (this.isOpen) {
                        this.filtrarOpciones(this.input.value);
                    }
                }
            });

            this.observer.observe(this.select, {
                childList: true,
                subtree: true,
            });

            // Observer para cambios en disabled o required
            this.attrObserver = new MutationObserver(() => {
                const isDisabled = this.select.disabled;
                this.input.disabled = isDisabled;
                this.input.classList.toggle('bg-slate-100', isDisabled);
                this.input.classList.toggle('cursor-not-allowed', isDisabled);
                this.input.classList.toggle('opacity-75', isDisabled);
            });

            this.attrObserver.observe(this.select, {
                attributes: true,
                attributeFilter: ['disabled', 'required'],
            });
        }

        actualizarBotonLimpiar() {
            if (esDispositivoMovil()) {
                this.clearBtn.classList.add('hidden');
                return;
            }
            if (this.input.value && !this.select.disabled) {
                this.clearBtn.classList.remove('hidden');
            } else {
                this.clearBtn.classList.add('hidden');
            }
        }

        actualizarDesdeSelect() {
            const selectedOpt = this.select.options[this.select.selectedIndex];
            if (selectedOpt) {
                if (selectedOpt.value === '' || (this.options.length > 0 && this.options[0].isPlaceholder && this.select.selectedIndex === 0)) {
                    this.input.value = '';
                    this.input.placeholder = selectedOpt.text || 'Selecciona una opción';
                } else {
                    this.input.value = selectedOpt.text ? selectedOpt.text.trim() : '';
                    this.input.placeholder = '';
                }
            } else {
                this.input.value = '';
                this.input.placeholder = 'Selecciona una opción';
            }
            // Los nombres largos (turnos, cargos) no caben en el campo: el
            // texto completo queda disponible al pasar el cursor.
            this.input.title = this.input.value || '';
            this.actualizarBotonLimpiar();
        }

        /**
         * Calcula y aplica la posición fija flotante del menú con respecto al inputGroup.
         * Aplica 'Smart Flip' si el espacio inferior es reducido (muy común en modales de escritorio).
         */
        posicionarDropdown() {
            if (!this.isOpen || !this.wrapper.isConnected) return;

            const rect = this.inputGroup.getBoundingClientRect();

            // Si el elemento quedó oculto o fuera del viewport por scroll de un modal/página
            if (rect.bottom < 0 || rect.top > window.innerHeight) {
                this.cerrarDropdown();
                return;
            }

            const viewportHeight = window.innerHeight;
            const viewportWidth = window.innerWidth;
            const spaceBelow = viewportHeight - rect.bottom;
            const spaceAbove = rect.top;

            const esMovil = esDispositivoMovil();
            const minHeight = 120;
            const preferredHeight = esMovil ? 220 : 280;

            // Apertura hacia arriba (Smart Flip) si falta espacio abajo y sobra arriba
            const abrirHaciaArriba = spaceBelow < preferredHeight && spaceAbove > spaceBelow;

            // En móvil: el ancho calza exactamente con el inputGroup.
            // En escritorio: al menos el ancho del campo (mínimo 240px) y, si
            // las opciones son más largas, crece hasta 560px para que se lean
            // completas; lo que exceda ese tope se muestra en varias líneas.
            let dropdownWidth = esMovil ? rect.width : Math.max(rect.width, 240);
            if (!esMovil) {
                // Ancho natural de la opción más larga sin partir líneas.
                this.dropdown.style.width = 'max-content';
                const anchoContenido = Math.ceil(this.dropdown.offsetWidth) + 4;
                dropdownWidth = Math.max(dropdownWidth, Math.min(anchoContenido, 560, viewportWidth - 16));
            }
            
            // Garantizar que no se desborde fuera de los márgenes laterales del viewport
            let left = rect.left;
            if (left + dropdownWidth > viewportWidth - 8) {
                left = Math.max(8, viewportWidth - dropdownWidth - 8);
            }
            if (left < 8) {
                left = 8;
                dropdownWidth = Math.min(dropdownWidth, viewportWidth - 16);
            }

            this.dropdown.style.left = `${left}px`;
            this.dropdown.style.width = `${dropdownWidth}px`;

            if (abrirHaciaArriba) {
                this.dropdown.style.top = 'auto';
                this.dropdown.style.bottom = `${viewportHeight - rect.top + 4}px`;
                const maxH = Math.min(preferredHeight, Math.max(minHeight, spaceAbove - 20));
                this.optionsList.style.maxHeight = `${maxH}px`;
            } else {
                this.dropdown.style.top = `${rect.bottom + 4}px`;
                this.dropdown.style.bottom = 'auto';
                const maxH = Math.min(preferredHeight, Math.max(minHeight, spaceBelow - 20));
                this.optionsList.style.maxHeight = `${maxH}px`;
            }
        }

        abrirDropdown() {
            if (this.select.disabled || !this.wrapper.isConnected) return;

            this.isOpen = true;
            this.dropdown.classList.remove('hidden');
            this.arrow.classList.add('rotate-180');

            // En móvil siempre mostramos la lista completa sin filtro de escritura
            if (esDispositivoMovil()) {
                this.filtrarOpciones('');
            } else {
                this.filtrarOpciones(this.estaEscribiendo ? this.input.value : '');
            }

            this.posicionarDropdown();

            // Auto-scroll hacia la opción seleccionada si existe
            setTimeout(() => {
                const opcionSeleccionadaEl = this.optionsList.querySelector('[data-selected="true"]');
                if (opcionSeleccionadaEl) {
                    opcionSeleccionadaEl.scrollIntoView({ block: 'nearest' });
                }
            }, 10);

            // Escuchar desplazamientos en cualquier ancestro con scroll (modales, tablas, ventana)
            window.addEventListener('scroll', this.onScrollOrResize, { capture: true, passive: true });
            window.addEventListener('resize', this.onScrollOrResize, { passive: true });
        }

        cerrarDropdown() {
            if (!this.isOpen) return;

            this.dropdown.classList.add('hidden');
            this.arrow.classList.remove('rotate-180');
            this.isOpen = false;
            this.activeIndex = -1;
            this.estaEscribiendo = false;

            window.removeEventListener('scroll', this.onScrollOrResize, { capture: true });
            window.removeEventListener('resize', this.onScrollOrResize);
        }

        filtrarOpciones(query) {
            const esMovil = esDispositivoMovil();
            // En móvil nunca filtramos por texto
            const qNorm = esMovil ? '' : normalizarTexto(query);

            this.optionsList.innerHTML = '';
            this.itemsVisibles = [];

            // Filtrar opciones excluyendo placeholders vacíos iniciales a menos que esté vacío
            const opcionesFiltrables = this.options.filter(opt => !opt.isPlaceholder || (!qNorm && opt.value === ''));

            let resultados = [];
            if (!qNorm) {
                resultados = opcionesFiltrables;
            } else {
                resultados = opcionesFiltrables.filter(opt => opt.normText.includes(qNorm));
            }

            const conteoTotal = resultados.length;
            const conteoEl = this.dropdownHeader.querySelector('.resultado-conteo');

            // En móvil permitimos scroll cómodo de hasta 150 items; en escritorio hasta 80 items con aviso
            const LIMITE_RENDER = esMovil ? 150 : 80;
            const itemsAMostrar = resultados.slice(0, LIMITE_RENDER);

            if (conteoEl) {
                if (conteoTotal === 0) {
                    conteoEl.textContent = 'Sin coincidencias';
                } else if (conteoTotal > LIMITE_RENDER && !esMovil) {
                    conteoEl.textContent = `Mostrando ${LIMITE_RENDER} de ${conteoTotal} opciones`;
                } else {
                    conteoEl.textContent = `${conteoTotal} opcion${conteoTotal === 1 ? '' : 'es'}`;
                }
            }

            if (conteoTotal === 0) {
                const sinResultados = document.createElement('div');
                sinResultados.className = 'px-4 py-4 text-xs text-slate-400 italic text-center';
                sinResultados.innerHTML = '<i class="fa-solid fa-magnifying-glass mr-1.5 opacity-50"></i>No se encontraron opciones coincidentes';
                this.optionsList.appendChild(sinResultados);
                this.activeIndex = -1;
                return;
            }

            itemsAMostrar.forEach((opt) => {
                const item = document.createElement('div');
                const esSeleccionado = opt.value === this.select.value;
                if (esSeleccionado) {
                    item.dataset.selected = 'true';
                }

                // Estilo amigable para pantalla táctil en móvil (mayor espaciado py-2.5) y escritorio
                item.className = 'searchable-select-option px-3.5 ' + (esMovil ? 'py-2.5' : 'py-2') +
                                ' cursor-pointer transition-colors flex items-center justify-between text-xs md:text-sm ' +
                                (esSeleccionado ? 'bg-indigo-50/90 font-bold text-indigo-700' : 'text-slate-700 hover:bg-slate-50 active:bg-slate-100');
                item.dataset.index = opt.index;
                item.dataset.value = opt.value;
                item.title = opt.text;

                // Destacar la subcadena coincidente en modo escritorio
                if (qNorm && opt.normText.includes(qNorm)) {
                    const regex = new RegExp(`(${escaparRegExp(query.trim())})`, 'gi');
                    const textoEscapado = escaparHTML(opt.text);
                    const htmlDestacado = textoEscapado.replace(regex, '<mark class="bg-amber-100 text-indigo-800 font-bold px-0.5 rounded shadow-sm">$1</mark>');
                    item.innerHTML = `<span class="opcion-texto pr-2 whitespace-normal break-words leading-snug">${htmlDestacado}</span>`;
                } else {
                    item.innerHTML = `<span class="opcion-texto pr-2 whitespace-normal break-words leading-snug">${escaparHTML(opt.text || '(Vacío)')}</span>`;
                }

                if (esSeleccionado) {
                    item.innerHTML += '<i class="fa-solid fa-check text-indigo-600 text-xs shrink-0"></i>';
                }

                const confirmarSeleccionItem = (e) => {
                    e.preventDefault();
                    this.seleccionarOpcion(opt.index);
                    this.cerrarDropdown();
                };

                item.addEventListener('mousedown', confirmarSeleccionItem);
                item.addEventListener('click', confirmarSeleccionItem);

                this.optionsList.appendChild(item);
                this.itemsVisibles.push(item);
            });

            // Si hay más opciones que el límite en escritorio, agregar aviso
            if (conteoTotal > LIMITE_RENDER && !esMovil) {
                const masItems = document.createElement('div');
                masItems.className = 'px-3 py-1.5 text-[11px] text-center bg-slate-50 text-slate-500 font-medium italic border-t border-slate-100';
                masItems.textContent = `Escribe una palabra más específica para afinar (${conteoTotal - LIMITE_RENDER} restantes)...`;
                this.optionsList.appendChild(masItems);
            }

            // Seleccionar por defecto la primera opción si el usuario está tipeando en escritorio
            this.activeIndex = qNorm && this.itemsVisibles.length > 0 ? 0 : -1;
            if (this.activeIndex === 0) {
                this.itemsVisibles[0].classList.add('bg-indigo-100', 'text-indigo-900');
            }
        }

        moverSeleccionTeclado(direccion) {
            if (!this.itemsVisibles || this.itemsVisibles.length === 0) return;

            // Desmarcar actual
            if (this.activeIndex >= 0 && this.activeIndex < this.itemsVisibles.length) {
                this.itemsVisibles[this.activeIndex].classList.remove('bg-indigo-100', 'text-indigo-900');
            }

            this.activeIndex += direccion;
            if (this.activeIndex < 0) {
                this.activeIndex = this.itemsVisibles.length - 1;
            } else if (this.activeIndex >= this.itemsVisibles.length) {
                this.activeIndex = 0;
            }

            const itemActivo = this.itemsVisibles[this.activeIndex];
            if (itemActivo) {
                itemActivo.classList.add('bg-indigo-100', 'text-indigo-900');
                itemActivo.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }
        }

        confirmarSeleccionActual() {
            if (this.activeIndex >= 0 && this.itemsVisibles && this.itemsVisibles[this.activeIndex]) {
                const optIndex = parseInt(this.itemsVisibles[this.activeIndex].dataset.index, 10);
                this.seleccionarOpcion(optIndex);
                this.cerrarDropdown();
            } else {
                this.validarTextoIngresado();
                this.cerrarDropdown();
            }
        }

        seleccionarOpcion(optIndex) {
            const opt = this.options[optIndex];
            if (!opt) return;

            this.select.selectedIndex = opt.index;
            this.actualizarDesdeSelect();

            // Disparar eventos nativos para que cualquier listener JS reaccione
            this.select.dispatchEvent(new Event('change', { bubbles: true }));
            this.select.dispatchEvent(new Event('input', { bubbles: true }));
        }

        /**
         * REGLA ESTRICTA UNIVERSAL (AGENTS.md):
         * No se permite el ingreso de datos arbitrarios.
         * Si lo escrito coincide con una opción existente, se asigna esa opción.
         * Si no coincide, se revierte automáticamente a la última opción seleccionada o a vacío.
         */
        validarTextoIngresado() {
            if (esDispositivoMovil()) {
                // En móvil no hay digitación; el valor siempre proviene de la selección en la lista
                return;
            }

            const texto = normalizarTexto(this.input.value);
            if (!texto) {
                const optVacia = this.options.find(o => o.value === '');
                if (optVacia) {
                    this.seleccionarOpcion(optVacia.index);
                } else {
                    this.revertirASeleccionValida();
                }
                return;
            }

            // 1. Coincidencia exacta normalizada
            const matchExacto = this.options.find(o => !o.isPlaceholder && o.normText === texto);
            if (matchExacto) {
                this.seleccionarOpcion(matchExacto.index);
                return;
            }

            // 2. Coincidencia única por prefijo
            const matchesPrefijo = this.options.filter(o => !o.isPlaceholder && o.normText.startsWith(texto));
            if (matchesPrefijo.length === 1) {
                this.seleccionarOpcion(matchesPrefijo[0].index);
                return;
            }

            // 3. Coincidencia única contenida
            const matchesContiene = this.options.filter(o => !o.isPlaceholder && o.normText.includes(texto));
            if (matchesContiene.length === 1) {
                this.seleccionarOpcion(matchesContiene[0].index);
                return;
            }

            // 4. Si hay múltiples coincidencias y una está activa en el teclado
            if (this.activeIndex >= 0 && this.itemsVisibles && this.itemsVisibles[this.activeIndex]) {
                const optIndex = parseInt(this.itemsVisibles[this.activeIndex].dataset.index, 10);
                this.seleccionarOpcion(optIndex);
                return;
            }

            // 5. De lo contrario, REVERTIR a la última opción seleccionada válida
            this.revertirASeleccionValida();
        }

        revertirASeleccionValida() {
            this.actualizarDesdeSelect();
        }

        destruir() {
            this.cerrarDropdown();
            if (this.dropdown && this.dropdown.parentNode) {
                this.dropdown.parentNode.removeChild(this.dropdown);
            }
            if (this.wrapper && this.wrapper.parentNode) {
                this.wrapper.parentNode.removeChild(this.wrapper);
            }
            this.select.style.position = '';
            this.select.style.opacity = '';
            this.select.style.pointerEvents = '';
            this.select.style.height = '';
            this.select.style.width = '';
            this.select.style.display = '';
            this.select.tabIndex = 0;
            this.select.removeAttribute('aria-hidden');
            if (this.observer) this.observer.disconnect();
            if (this.attrObserver) this.attrObserver.disconnect();
            this.select.dataset.searchableInitialized = 'false';
            delete this.select._searchableInstance;
        }
    }

    let resizeTimer = null;
    let modoActual = null; // 'movil' | 'escritorio'

    /**
     * Sincroniza el modo de operación global (Móvil vs. Escritorio).
     * En móvil: se destruyen los comboboxes para restaurar 100% el selector nativo a pantalla completa.
     * En escritorio: se inicializan los comboboxes interactivos con portal flotante y atajos de teclado.
     */
    function actualizarModo() {
        const esMovil = esDispositivoMovil();
        const nuevoModo = esMovil ? 'movil' : 'escritorio';

        if (nuevoModo === modoActual) return;
        modoActual = nuevoModo;

        if (esMovil) {
            // En móvil: destruir comboboxes existentes para restaurar los selects nativos de pantalla completa
            const selects = document.querySelectorAll('select[data-searchable-initialized="true"]');
            selects.forEach((sel) => {
                if (sel._searchableInstance) {
                    sel._searchableInstance.destruir();
                }
            });
        } else {
            // En escritorio: inicializar combobox buscable con portal
            inicializarSelectsBuscables(document);
        }
    }

    // Inicializador global de selects buscables (solo activo en entorno de escritorio)
    function inicializarSelectsBuscables(root = document) {
        if (esDispositivoMovil()) {
            // En dispositivos móviles no se altera el select nativo de HTML
            return;
        }

        const selects = root.querySelectorAll('select:not([multiple]):not([data-no-search="true"]):not(.no-search)');
        selects.forEach((sel) => {
            if (
                sel.closest('.flatpickr-calendar') ||
                sel.classList.contains('flatpickr-monthDropdown-months') ||
                sel.closest('[data-searchable-ignore]') ||
                sel.dataset.searchableInitialized === 'true'
            ) {
                return;
            }
            new SearchableSelect(sel);
        });
    }

    // Exponer API global
    window.SearchableSelect = SearchableSelect;
    window.inicializarSelectsBuscables = inicializarSelectsBuscables;
    window.actualizarModoSelects = actualizarModo;

    // Auto-inicialización reactiva
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => actualizarModo());
    } else {
        actualizarModo();
    }

    // Adaptación a giros de pantalla y cambios de resolución
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(actualizarModo, 150);
    });
})();
