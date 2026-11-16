(function () {
    'use strict';

    function clean(raw) {
        if (raw === null || raw === undefined) {
            return '';
        }
        return String(raw).toUpperCase().replace(/[^0-9K]/g, '').slice(0, 9);
    }

    function computeDv(body) {
        if (!/^\d+$/.test(body || '')) {
            return '';
        }

        let sum = 0;
        let multiplier = 2;
        for (let i = body.length - 1; i >= 0; i -= 1) {
            sum += Number(body[i]) * multiplier;
            multiplier = multiplier < 7 ? multiplier + 1 : 2;
        }

        const remainder = 11 - (sum % 11);
        if (remainder === 11) return '0';
        if (remainder === 10) return 'K';
        return String(remainder);
    }

    function isValid(raw) {
        const normalized = clean(raw);
        if (!/^\d{7,8}[0-9K]$/.test(normalized)) {
            return false;
        }

        const body = normalized.slice(0, -1);
        const dv = normalized.slice(-1);
        return computeDv(body) === dv;
    }

    function format(raw) {
        const normalized = clean(raw);
        if (!normalized) return '';
        if (normalized.length === 1) return normalized;

        const dv = normalized.slice(-1);
        const body = normalized.slice(0, -1);
        const bodyNumber = Number(body);
        if (Number.isNaN(bodyNumber)) {
            return normalized;
        }

        const bodyFormatted = bodyNumber.toLocaleString('es-CL');
        return bodyFormatted + '-' + dv;
    }

    function countRutChars(text) {
        const match = String(text || '').match(/[0-9K]/g);
        return match ? match.length : 0;
    }

    function rutCharsBeforeCaret(text, caretPosition) {
        return countRutChars(String(text || '').slice(0, caretPosition));
    }

    function caretFromRutChars(formattedText, rutCharCount) {
        if (rutCharCount <= 0) {
            return 0;
        }
        let counted = 0;
        for (let i = 0; i < formattedText.length; i += 1) {
            if (/[0-9K]/.test(formattedText[i])) {
                counted += 1;
                if (counted >= rutCharCount) {
                    return i + 1;
                }
            }
        }
        return formattedText.length;
    }

    function updateValidity(input) {
        if (input.disabled) {
            input.setCustomValidity('');
            input.removeAttribute('aria-invalid');
            return true;
        }

        const normalized = clean(input.value);
        if (!normalized) {
            input.setCustomValidity('');
            input.removeAttribute('aria-invalid');
            return !input.required;
        }

        const valid = isValid(normalized);
        if (!valid) {
            input.setCustomValidity('Ingresa un RUT chileno valido.');
            input.setAttribute('aria-invalid', 'true');
            return false;
        }

        input.setCustomValidity('');
        input.removeAttribute('aria-invalid');
        return true;
    }

    function normalizeAndPreserveCaret(input) {
        const currentValue = input.value || '';
        const currentCaret = input.selectionStart || 0;
        const charsBeforeCaret = rutCharsBeforeCaret(currentValue, currentCaret);
        const formattedValue = format(currentValue);

        input.value = formattedValue;
        if (document.activeElement === input) {
            const newCaret = caretFromRutChars(formattedValue, charsBeforeCaret);
            input.setSelectionRange(newCaret, newCaret);
        }
        updateValidity(input);
    }

    function bindInput(input) {
        if (!input || input.dataset.rutBound === 'true') {
            return;
        }
        input.dataset.rutBound = 'true';

        input.setAttribute('autocomplete', 'off');
        input.addEventListener('input', function () {
            normalizeAndPreserveCaret(input);
        });
        input.addEventListener('blur', function () {
            normalizeAndPreserveCaret(input);
        });

        const form = input.form;
        if (form && !form.dataset.rutValidationBound) {
            form.dataset.rutValidationBound = 'true';
            form.addEventListener('submit', function (event) {
                const rutInputs = form.querySelectorAll('input[data-rut-input]');
                for (const rutInput of rutInputs) {
                    const isInputValid = updateValidity(rutInput);
                    if (!isInputValid) {
                        event.preventDefault();
                        rutInput.reportValidity();
                        rutInput.focus();
                        return;
                    }
                }
            });
        }

        updateValidity(input);
    }

    function bindAll(root) {
        const scope = root || document;
        scope.querySelectorAll('input[data-rut-input]').forEach(bindInput);
    }

    window.RutUtils = {
        bindAll: bindAll,
        bindInput: bindInput,
        clean: clean,
        computeDv: computeDv,
        format: format,
        isValid: isValid,
    };

    document.addEventListener('DOMContentLoaded', function () {
        bindAll(document);
    });
})();
