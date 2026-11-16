(function () {
    'use strict';

    const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
    let dateProxyCounter = 0;

    function isRealDate(year, month, day) {
        const y = Number(year);
        const m = Number(month);
        const d = Number(day);
        if (!Number.isInteger(y) || !Number.isInteger(m) || !Number.isInteger(d)) {
            return false;
        }
        if (y < 1000 || y > 9999 || m < 1 || m > 12 || d < 1 || d > 31) {
            return false;
        }
        const date = new Date(y, m - 1, d);
        return (
            date.getFullYear() === y &&
            date.getMonth() === (m - 1) &&
            date.getDate() === d
        );
    }

    function isoToDisplay(isoDate) {
        if (!ISO_DATE_RE.test(String(isoDate || ''))) {
            return '';
        }
        const [year, month, day] = String(isoDate).split('-');
        return day + '/' + month + '/' + year;
    }

    function displayToIso(displayDate) {
        const value = String(displayDate || '');
        const complete = /^\d{2}\/\d{2}\/\d{4}$/.test(value);
        if (!complete) {
            return { complete: false, valid: false, iso: '' };
        }

        const [day, month, year] = value.split('/');
        if (!isRealDate(year, month, day)) {
            return { complete: true, valid: false, iso: '' };
        }

        return {
            complete: true,
            valid: true,
            iso: year + '-' + month + '-' + day,
        };
    }

    function countDigits(text) {
        const matches = String(text || '').match(/\d/g);
        return matches ? matches.length : 0;
    }

    function digitsBeforeCaret(text, caretPosition) {
        return countDigits(String(text || '').slice(0, caretPosition));
    }

    function caretFromDigits(maskedText, digitsCount) {
        if (digitsCount <= 0) {
            return 0;
        }

        let digitsSeen = 0;
        for (let i = 0; i < maskedText.length; i += 1) {
            if (/\d/.test(maskedText[i])) {
                digitsSeen += 1;
                if (digitsSeen >= digitsCount) {
                    return i + 1;
                }
            }
        }
        return maskedText.length;
    }

    function maskDisplayDate(value) {
        const digits = String(value || '').replace(/\D/g, '').slice(0, 8);
        if (!digits) {
            return '';
        }
        if (digits.length <= 2) {
            return digits;
        }
        if (digits.length <= 4) {
            return digits.slice(0, 2) + '/' + digits.slice(2);
        }
        return digits.slice(0, 2) + '/' + digits.slice(2, 4) + '/' + digits.slice(4);
    }

    function validateMinMax(sourceInput, proxyInput, isoDate) {
        const min = sourceInput.min && ISO_DATE_RE.test(sourceInput.min) ? sourceInput.min : '';
        const max = sourceInput.max && ISO_DATE_RE.test(sourceInput.max) ? sourceInput.max : '';

        if (min && isoDate < min) {
            proxyInput.setCustomValidity('La fecha no puede ser anterior a ' + isoToDisplay(min) + '.');
            proxyInput.setAttribute('aria-invalid', 'true');
            return false;
        }
        if (max && isoDate > max) {
            proxyInput.setCustomValidity('La fecha no puede ser posterior a ' + isoToDisplay(max) + '.');
            proxyInput.setAttribute('aria-invalid', 'true');
            return false;
        }

        return true;
    }

    function emitSourceChangeIfNeeded(sourceInput, previousValue) {
        if (sourceInput.value !== previousValue) {
            sourceInput.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }

    function syncProxyToSource(proxyInput, sourceInput) {
        const previousValue = sourceInput.value || '';

        if (proxyInput.disabled || sourceInput.disabled) {
            sourceInput.value = sourceInput.value || '';
            proxyInput.setCustomValidity('');
            proxyInput.removeAttribute('aria-invalid');
            emitSourceChangeIfNeeded(sourceInput, previousValue);
            return true;
        }

        const masked = maskDisplayDate(proxyInput.value);
        if (proxyInput.value !== masked) {
            proxyInput.value = masked;
        }

        if (!masked) {
            sourceInput.value = '';
            proxyInput.setCustomValidity('');
            proxyInput.removeAttribute('aria-invalid');
            if (proxyInput.required) {
                proxyInput.setCustomValidity('Ingresa una fecha en formato dd/mm/aaaa.');
                proxyInput.setAttribute('aria-invalid', 'true');
                emitSourceChangeIfNeeded(sourceInput, previousValue);
                return false;
            }
            emitSourceChangeIfNeeded(sourceInput, previousValue);
            return true;
        }

        const parsed = displayToIso(masked);
        if (!parsed.complete) {
            sourceInput.value = '';
            proxyInput.setCustomValidity('Ingresa una fecha en formato dd/mm/aaaa.');
            proxyInput.setAttribute('aria-invalid', 'true');
            emitSourceChangeIfNeeded(sourceInput, previousValue);
            return false;
        }
        if (!parsed.valid) {
            sourceInput.value = '';
            proxyInput.setCustomValidity('Ingresa una fecha valida.');
            proxyInput.setAttribute('aria-invalid', 'true');
            emitSourceChangeIfNeeded(sourceInput, previousValue);
            return false;
        }
        if (!validateMinMax(sourceInput, proxyInput, parsed.iso)) {
            sourceInput.value = '';
            emitSourceChangeIfNeeded(sourceInput, previousValue);
            return false;
        }

        sourceInput.value = parsed.iso;
        proxyInput.setCustomValidity('');
        proxyInput.removeAttribute('aria-invalid');
        emitSourceChangeIfNeeded(sourceInput, previousValue);
        return true;
    }

    function bindFormValidation(form) {
        if (!form || form.dataset.dateProxyValidationBound === 'true') {
            return;
        }
        form.dataset.dateProxyValidationBound = 'true';

        form.addEventListener('submit', function (event) {
            const proxies = form.querySelectorAll('input[data-date-proxy="true"]');
            for (const proxy of proxies) {
                const sourceSelector = proxy.dataset.dateProxySource || '';
                const source = sourceSelector ? document.getElementById(sourceSelector) : null;
                if (!source) {
                    continue;
                }
                const isValid = syncProxyToSource(proxy, source);
                if (!isValid) {
                    event.preventDefault();
                    proxy.reportValidity();
                    proxy.focus();
                    return;
                }
            }
        });

        form.addEventListener('reset', function () {
            setTimeout(function () {
                const proxies = form.querySelectorAll('input[data-date-proxy="true"]');
                proxies.forEach(function (proxy) {
                    const sourceSelector = proxy.dataset.dateProxySource || '';
                    const source = sourceSelector ? document.getElementById(sourceSelector) : null;
                    if (!source) {
                        return;
                    }
                    proxy.value = isoToDisplay(source.value);
                    syncProxyToSource(proxy, source);
                });
            }, 0);
        });
    }

    function rewireLabels(sourceInputId, proxyId, sourceForm) {
        if (!sourceInputId || !proxyId || !window.CSS || typeof window.CSS.escape !== 'function') {
            return;
        }

        const selector = 'label[for="' + window.CSS.escape(sourceInputId) + '"]';
        document.querySelectorAll(selector).forEach(function (label) {
            const labelForm = label.closest('form');
            if (!sourceForm || !labelForm || labelForm === sourceForm) {
                label.setAttribute('for', proxyId);
            }
        });
    }

    function bindDateInput(sourceInput) {
        if (!sourceInput || sourceInput.dataset.dateProxyBound === 'true') {
            return;
        }
        if (String(sourceInput.type || '').toLowerCase() !== 'date') {
            return;
        }
        if (sourceInput.dataset.dateNative === 'true') {
            return;
        }

        sourceInput.dataset.dateProxyBound = 'true';

        if (typeof window.flatpickr !== 'undefined') {
            sourceInput.type = 'text';
            const esLocale = (window.flatpickr.l10ns && window.flatpickr.l10ns.es) ? window.flatpickr.l10ns.es : 'default';
            const fpOptions = {
                locale: esLocale,
                altInput: true,
                altFormat: 'd/m/Y',
                dateFormat: 'Y-m-d',
                allowInput: true,
                monthSelectorType: 'dropdown',
                altInputClass: sourceInput.className,
                disableMobile: true,
                onReady: function(selectedDates, dateStr, instance) {
                    if (instance.calendarContainer) {
                        instance.calendarContainer.setAttribute('data-searchable-ignore', 'true');
                        instance.calendarContainer.querySelectorAll('select').forEach(function(s) {
                            s.setAttribute('data-searchable-ignore', 'true');
                            s.setAttribute('data-no-search', 'true');
                            s.classList.add('no-search');
                        });
                    }
                },
            };
            if (sourceInput.min) fpOptions.minDate = sourceInput.min;
            if (sourceInput.max) fpOptions.maxDate = sourceInput.max;

            window.flatpickr(sourceInput, fpOptions);
            return;
        }

        if (!sourceInput.id) {
            dateProxyCounter += 1;
            sourceInput.id = 'dateInput_' + dateProxyCounter;
        }

        const proxyInput = document.createElement('input');
        proxyInput.type = 'text';
        proxyInput.id = sourceInput.id + '_display';
        proxyInput.className = sourceInput.className;
        proxyInput.placeholder = 'dd/mm/aaaa';
        proxyInput.inputMode = 'numeric';
        proxyInput.autocomplete = 'off';
        proxyInput.dataset.dateProxy = 'true';
        proxyInput.dataset.dateProxySource = sourceInput.id;
        proxyInput.required = sourceInput.required;
        proxyInput.disabled = sourceInput.disabled;
        proxyInput.readOnly = sourceInput.readOnly;
        proxyInput.value = isoToDisplay(sourceInput.value);

        const describedBy = sourceInput.getAttribute('aria-describedby');
        if (describedBy) {
            proxyInput.setAttribute('aria-describedby', describedBy);
        }

        sourceInput.insertAdjacentElement('afterend', proxyInput);

        sourceInput.type = 'hidden';
        sourceInput.required = false;
        sourceInput.setAttribute('aria-hidden', 'true');

        rewireLabels(sourceInput.id, proxyInput.id, sourceInput.form);

        function preserveCaretAndMask() {
            const previous = proxyInput.value;
            const previousCaret = proxyInput.selectionStart || 0;
            const digitsCount = digitsBeforeCaret(previous, previousCaret);
            const masked = maskDisplayDate(previous);

            if (masked !== previous) {
                proxyInput.value = masked;
                const newCaret = caretFromDigits(masked, digitsCount);
                proxyInput.setSelectionRange(newCaret, newCaret);
            }
        }

        proxyInput.addEventListener('input', function () {
            preserveCaretAndMask();
            syncProxyToSource(proxyInput, sourceInput);
        });

        proxyInput.addEventListener('blur', function () {
            syncProxyToSource(proxyInput, sourceInput);
            if (sourceInput.value) {
                proxyInput.value = isoToDisplay(sourceInput.value);
            }
        });

        sourceInput.addEventListener('change', function () {
            proxyInput.value = isoToDisplay(sourceInput.value);
            syncProxyToSource(proxyInput, sourceInput);
        });

        syncProxyToSource(proxyInput, sourceInput);
        bindFormValidation(sourceInput.form);
    }

    function bindAllDateInputs(root) {
        const scope = root || document;
        scope.querySelectorAll('input[type="date"]').forEach(bindDateInput);
    }

    window.DateClUtils = {
        bindAll: bindAllDateInputs,
        bindInput: bindDateInput,
        displayToIso: displayToIso,
        isoToDisplay: isoToDisplay,
    };

    document.addEventListener('DOMContentLoaded', function () {
        bindAllDateInputs(document);
    });
})();
