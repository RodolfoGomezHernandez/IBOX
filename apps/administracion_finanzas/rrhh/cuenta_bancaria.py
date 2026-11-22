"""
Reglas comunes para los datos bancarios de pago de remuneraciones.

Se aplican igual en Reclutamiento (portal, citación y mantenedor) y en Dotación,
para que el número de cuenta quede siempre guardado de la misma forma.
"""

import re

from apps.administracion_finanzas.rrhh.rut import extraer_cuerpo_rut

# Tipos de cuenta cuyo número corresponde al RUT del titular (BancoEstado)
TIPOS_CUENTA_RUT = ('RUT', 'VISTA_RUT')

# Medios de pago sin cuenta bancaria: el tipo y el número de cuenta quedan vacíos
BANCOS_SIN_CUENTA = ('SERVIPAG',)


def limpiar_numero_cuenta(numero):
    """Quita todos los espacios del número de cuenta (ej. '12 345 678' -> '12345678')."""
    if not numero:
        return numero
    return re.sub(r'\s+', '', str(numero))


def aplicar_reglas_cuenta_bancaria(datos, rut='', exigir=False):
    """
    Normaliza banco, tipo de cuenta y número de cuenta en `datos` (cleaned_data)
    y retorna la lista de errores como pares (campo, mensaje).

    - El número de cuenta se guarda sin espacios.
    - Cuenta RUT: el número es el cuerpo del RUT sin dígito verificador y el banco
      es siempre BancoEstado.
    - Servipag es pago presencial: el tipo y el número de cuenta se guardan vacíos.
    - Si `exigir` es True los tres datos son obligatorios. Si no, solo se exigen
      el tipo y el número cuando la persona eligió un banco.
    """
    if datos.get('banco') in BANCOS_SIN_CUENTA:
        datos['tipo_cuenta'] = None
        datos['numero_cuenta'] = None
        return []

    if 'numero_cuenta' in datos:
        datos['numero_cuenta'] = limpiar_numero_cuenta(datos.get('numero_cuenta'))

    if datos.get('tipo_cuenta') in TIPOS_CUENTA_RUT:
        if rut:
            datos['numero_cuenta'] = extraer_cuerpo_rut(rut)
        elif datos.get('numero_cuenta'):
            datos['numero_cuenta'] = extraer_cuerpo_rut(datos['numero_cuenta'])
        datos['banco'] = 'BANCO_ESTADO'

    errores = []
    if exigir or datos.get('banco'):
        if exigir and not datos.get('banco'):
            errores.append(('banco', 'Debe seleccionar el banco de su cuenta.'))
        if not datos.get('tipo_cuenta'):
            errores.append(('tipo_cuenta', 'Debe seleccionar el tipo de cuenta.'))
        if not datos.get('numero_cuenta'):
            errores.append(('numero_cuenta', 'Debe ingresar el número de cuenta.'))
    return errores
