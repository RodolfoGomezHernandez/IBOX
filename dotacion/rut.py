import re

RUT_REGEX = re.compile(r'^\d{7,8}[0-9K]$')


def limpiar_rut(rut_raw):
    if rut_raw is None:
        return ''
    texto = str(rut_raw).strip().upper()
    if texto.endswith('.0'):
        texto = texto[:-2]
    return re.sub(r'[^0-9K]', '', texto)


def calcular_dv(cuerpo):
    cuerpo = str(cuerpo or '').strip()
    if not cuerpo.isdigit():
        return ''

    suma = 0
    multiplo = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * multiplo
        multiplo = multiplo + 1 if multiplo < 7 else 2

    resto = 11 - (suma % 11)
    if resto == 11:
        return '0'
    if resto == 10:
        return 'K'
    return str(resto)


def es_rut_valido(rut_raw):
    rut = limpiar_rut(rut_raw)
    if not RUT_REGEX.match(rut):
        return False

    cuerpo, dv = rut[:-1], rut[-1]
    return calcular_dv(cuerpo) == dv


def formatear_rut(rut_raw, validar=False):
    rut = limpiar_rut(rut_raw)
    if len(rut) < 2:
        return ''
    if validar and not es_rut_valido(rut):
        return ''

    cuerpo, dv = rut[:-1], rut[-1]
    try:
        cuerpo_formateado = f"{int(cuerpo):,}".replace(',', '.')
    except ValueError:
        return ''
    return f'{cuerpo_formateado}-{dv}'


def rut_variantes(rut_raw):
    rut_limpio = limpiar_rut(rut_raw)
    rut_formateado = formatear_rut(rut_raw)
    variantes = {rut_limpio}
    if rut_limpio:
        variantes.add(f'{rut_limpio[:-1]}-{rut_limpio[-1]}')
    if rut_formateado:
        variantes.add(rut_formateado)
    return {rut for rut in variantes if rut}


def extraer_cuerpo_rut(rut_raw):
    """
    Extrae unicamente los digitos del cuerpo del RUT chileno, sin puntos,
    sin guion y sin digito verificador (utilizado para Cuenta RUT BancoEstado).
    Ejemplos:
      '22.316.558-3' -> '22316558'
      '18.681.549-K' -> '18681549'
      '223165583'    -> '22316558'
    """
    if not rut_raw:
        return ''
    r = str(rut_raw).strip()
    if '-' in r:
        return re.sub(r'\D', '', r.split('-')[0])
    limpio = re.sub(r'[^0-9Kk]', '', r).upper()
    if len(limpio) >= 2:
        return re.sub(r'\D', '', limpio[:-1])
    return re.sub(r'\D', '', limpio)
