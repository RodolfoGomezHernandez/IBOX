/**
 * Medios de pago sin cuenta bancaria (ej. Servipag, pago presencial).
 *
 * Al elegirlos en el selector de banco, el tipo y el número de cuenta se vacían y
 * se bloquean; al volver a un banco normal se desbloquean con su estado original.
 * El backend (dotacion/cuenta_bancaria.py) aplica la misma regla y los guarda vacíos.
 */
(function () {
    const BANCOS_SIN_CUENTA = ['SERVIPAG'];

    function bloquear(campo) {
        if (campo.dataset.bloqueadoSinCuenta === '1') return;
        campo.dataset.bloqueadoSinCuenta = '1';
        campo.dataset.requeridoOriginal = campo.required ? '1' : '0';
        if (campo.value !== '') {
            campo.value = '';
            campo.dispatchEvent(new Event('change', { bubbles: true }));
        }
        campo.disabled = true;
        campo.required = false;
        campo.classList.add('bg-slate-100', 'cursor-not-allowed');
    }

    function desbloquear(campo) {
        // Solo se libera lo que bloqueó esta regla (no otros bloqueos del formulario)
        if (campo.dataset.bloqueadoSinCuenta !== '1') return;
        delete campo.dataset.bloqueadoSinCuenta;
        campo.disabled = false;
        campo.required = campo.dataset.requeridoOriginal === '1';
        campo.classList.remove('bg-slate-100', 'cursor-not-allowed');
    }

    function vincularBancoSinCuenta(opciones) {
        const { banco, tipoCuenta, numeroCuenta, mensaje, mensajeCuentaRut } = opciones || {};
        if (!banco) return;

        function aplicar() {
            const sinCuenta = BANCOS_SIN_CUENTA.includes(banco.value);
            // El tipo va primero: al vaciarlo, la lógica de Cuenta RUT libera el número
            [tipoCuenta, numeroCuenta].forEach((campo) => {
                if (!campo) return;
                if (sinCuenta) bloquear(campo); else desbloquear(campo);
            });
            if (mensaje) mensaje.classList.toggle('hidden', !sinCuenta);
            if (sinCuenta && mensajeCuentaRut) mensajeCuentaRut.classList.add('hidden');
        }

        banco.addEventListener('change', aplicar);
        aplicar();
    }

    window.BANCOS_SIN_CUENTA = BANCOS_SIN_CUENTA;
    window.vincularBancoSinCuenta = vincularBancoSinCuenta;
})();
