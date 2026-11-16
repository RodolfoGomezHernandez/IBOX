document.addEventListener('DOMContentLoaded', function() {
    const rutInputs = document.querySelectorAll('input[name="rut"], input[id*="rut"], input[placeholder*="RUT" i]');

    function formatRUT(value) {
        // Remove all non-alphanumeric characters except K
        let cleaned = value.replace(/[^0-9kK]/g, '').toUpperCase();
        if (cleaned.length === 0) return '';
        
        let rut = cleaned.slice(0, -1);
        let dv = cleaned.slice(-1);
        
        if (cleaned.length === 1) return cleaned;

        // Add dots
        let formattedRut = '';
        for (let i = rut.length - 1, j = 0; i >= 0; i--, j++) {
            formattedRut = rut.charAt(i) + formattedRut;
            if (j === 2 && i !== 0) {
                formattedRut = '.' + formattedRut;
                j = -1;
            }
        }
        
        return formattedRut + '-' + dv;
    }

    function validateRUT(rut) {
        if (!/^[0-9.]+-[0-9kK]{1}$/.test(rut)) return false;
        let cleaned = rut.replace(/[^0-9kK]/g, '').toUpperCase();
        let body = cleaned.slice(0, -1);
        let dv = cleaned.slice(-1);
        
        let sum = 0;
        let multiplier = 2;
        
        for (let i = body.length - 1; i >= 0; i--) {
            sum += parseInt(body.charAt(i)) * multiplier;
            multiplier = multiplier === 7 ? 2 : multiplier + 1;
        }
        
        let expectedDv = 11 - (sum % 11);
        let calculatedDv = expectedDv === 11 ? '0' : expectedDv === 10 ? 'K' : expectedDv.toString();
        
        return dv === calculatedDv;
    }

    rutInputs.forEach(input => {
        // Formatear mientras se escribe
        input.addEventListener('input', function(e) {
            let cursorPosition = this.selectionStart;
            let oldLength = this.value.length;
            
            this.value = formatRUT(this.value);
            
            // Intentar mantener la posición del cursor
            if (cursorPosition !== null) {
                let newLength = this.value.length;
                let diff = newLength - oldLength;
                let newPos = cursorPosition + diff;
                try { this.setSelectionRange(newPos, newPos); } catch (e) {}
            }
            
            // Remover error si empieza a tipear
            this.classList.remove('border-red-500', 'focus:ring-red-500', 'bg-red-50');
            let errorMsg = this.parentNode.querySelector('.rut-error-msg');
            if (errorMsg) errorMsg.remove();
        });

        // Validar al perder el foco
        input.addEventListener('blur', function(e) {
            if (this.value === '') return;
            
            if (!validateRUT(this.value)) {
                this.classList.add('border-red-500', 'focus:ring-red-500', 'bg-red-50');
                
                // Mostrar mensaje de error
                if (!this.parentNode.querySelector('.rut-error-msg')) {
                    let errorMsg = document.createElement('p');
                    errorMsg.className = 'rut-error-msg text-red-500 text-xs font-bold mt-1';
                    errorMsg.innerHTML = '<i class="fa-solid fa-triangle-exclamation"></i> RUT inválido';
                    this.parentNode.appendChild(errorMsg);
                }
            } else {
                this.classList.remove('border-red-500', 'focus:ring-red-500', 'bg-red-50');
                let errorMsg = this.parentNode.querySelector('.rut-error-msg');
                if (errorMsg) errorMsg.remove();
            }
        });
        
        // Formateo inicial por si trae algún valor de la base de datos
        if (input.value) {
            input.value = formatRUT(input.value);
        }
    });
});
