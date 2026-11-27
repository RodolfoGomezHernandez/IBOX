"""
Catalogo canonico y normalizador de nacionalidades para Dotacion y Reclutamiento.
"""

import unicodedata


NACIONALIDADES_OFICIALES = (
    ('CHILENA', 'Chilena'),
    ('VENEZOLANA', 'Venezolana'),
    ('COLOMBIANA', 'Colombiana'),
    ('PERUANA', 'Peruana'),
    ('HAITIANA', 'Haitiana'),
    ('BOLIVIANA', 'Boliviana'),
    ('ECUATORIANA', 'Ecuatoriana'),
    ('BRASILEÑA', 'Brasileña'),
    ('ARGENTINA', 'Argentina'),
    ('PARAGUAYA', 'Paraguaya'),
    ('URUGUAYA', 'Uruguaya'),
    ('CUBANA', 'Cubana'),
    ('DOMINICANA', 'Dominicana'),
    ('ESPAÑOLA', 'Española'),
    ('MEXICANA', 'Mexicana'),
    ('SALVADOREÑA', 'Salvadoreña'),
    ('GUATEMALTECA', 'Guatemalteca'),
    ('HONDUREÑA', 'Hondureña'),
    ('NICARAGUENSE', 'Nicaragüense'),
    ('COSTARRICENSE', 'Costarricense'),
    ('PANAMEÑA', 'Panameña'),
    ('ESTADOUNIDENSE', 'Estadounidense'),
    ('CANADIENSE', 'Canadiense'),
    ('RUSA', 'Rusa'),
    ('SUDAFRICANA', 'Sudafricana'),
    ('FRANCESA', 'Francesa'),
    ('ALEMANA', 'Alemana'),
    ('ITALIANA', 'Italiana'),
    ('PORTUGUESA', 'Portuguesa'),
    ('CHINA', 'China'),
    ('OTRA', 'Otra'),
)

_VARIANTES_POR_CANONICA = {
    'CHILENA': ('CHILENA', 'CHILENO', 'CHILE', 'CHL', 'CL'),
    'VENEZOLANA': ('VENEZOLANA', 'VENEZOLANO', 'VENEZUELA', 'VEN', 'VE'),
    'COLOMBIANA': ('COLOMBIANA', 'COLOMBIANO', 'COLOMBIA', 'COL', 'CO'),
    'PERUANA': ('PERUANA', 'PERUANO', 'PERU', 'PER', 'PE'),
    'HAITIANA': ('HAITIANA', 'HAITIANO', 'HAITI', 'HTI', 'HT'),
    'BOLIVIANA': ('BOLIVIANA', 'BOLIVIANO', 'BOLIVIA', 'BOL', 'BO'),
    'ECUATORIANA': ('ECUATORIANA', 'ECUATORIANO', 'ECUADOR', 'ECU', 'EC'),
    'BRASILEÑA': ('BRASILEÑA', 'BRASILENA', 'BRASILEÑO', 'BRASILENO', 'BRASILERO', 'BRASILERA', 'BRASIL', 'BRAZIL', 'BRA', 'BR'),
    'ARGENTINA': ('ARGENTINA', 'ARGENTINO', 'ARG', 'AR'),
    'PARAGUAYA': ('PARAGUAYA', 'PARAGUAYO', 'PARAGUAY', 'PRY', 'PY'),
    'URUGUAYA': ('URUGUAYA', 'URUGUAYO', 'URUGUAY', 'URY', 'UY'),
    'CUBANA': ('CUBANA', 'CUBANO', 'CUBA', 'CUB', 'CU'),
    'DOMINICANA': ('DOMINICANA', 'DOMINICANO', 'REPUBLICA DOMINICANA', 'REP DOMINICANA', 'DOM', 'DO'),
    'ESPAÑOLA': ('ESPAÑOLA', 'ESPANOLA', 'ESPAÑOL', 'ESPANOL', 'ESPAÑA', 'ESPANA', 'ESP', 'ES'),
    'MEXICANA': ('MEXICANA', 'MEXICANO', 'MEXICO', 'MEJICANA', 'MEJICANO', 'MEX', 'MX'),
    'SALVADOREÑA': ('SALVADOREÑA', 'SALVADORENA', 'SALVADOREÑO', 'SALVADORENO', 'EL SALVADOR', 'SALVADOR', 'SLV', 'SV'),
    'GUATEMALTECA': ('GUATEMALTECA', 'GUATEMALTECO', 'GUATEMALA', 'GTM', 'GT'),
    'HONDUREÑA': ('HONDUREÑA', 'HONDURENA', 'HONDUREÑO', 'HONDURENO', 'HONDURAS', 'HND', 'HN'),
    'NICARAGUENSE': ('NICARAGUENSE', 'NICARAGÜENSE', 'NICARAGUA', 'NIC', 'NI'),
    'COSTARRICENSE': ('COSTARRICENSE', 'COSTA RICA', 'TICA', 'TICO', 'CRI', 'CR'),
    'PANAMEÑA': ('PANAMEÑA', 'PANAMENA', 'PANAMEÑO', 'PANAMENO', 'PANAMA', 'PAN', 'PA'),
    'ESTADOUNIDENSE': ('ESTADOUNIDENSE', 'NORTEAMERICANA', 'NORTEAMERICANO', 'AMERICANA', 'AMERICANO', 'ESTADOS UNIDOS', 'EEUU', 'USA', 'US'),
    'CANADIENSE': ('CANADIENSE', 'CANADA', 'CAN', 'CA'),
    'RUSA': ('RUSA', 'RUSO', 'RUSIA', 'RUS', 'RU'),
    'SUDAFRICANA': ('SUDAFRICANA', 'SUDAFRICANO', 'SUDAFRICA', 'ZAF', 'ZA'),
    'FRANCESA': ('FRANCESA', 'FRANCES', 'FRANCIA', 'FRA', 'FR'),
    'ALEMANA': ('ALEMANA', 'ALEMAN', 'ALEMANIA', 'DEU', 'DE'),
    'ITALIANA': ('ITALIANA', 'ITALIANO', 'ITALIA', 'ITA', 'IT'),
    'PORTUGUESA': ('PORTUGUESA', 'PORTUGUES', 'PORTUGAL', 'PRT', 'PT'),
    'CHINA': ('CHINA', 'CHINO', 'CHINOS', 'CHN', 'CN'),
    'OTRA': ('OTRA', 'OTRO', 'OTRAS', 'OTROS', 'EXTRANJERA', 'EXTRANJERO'),
}


def _clave_limpia(texto):
    s = str(texto or '').strip().upper()
    if not s:
        return ''
    s = ''.join(
        c for c in unicodedata.normalize('NFKD', s)
        if not unicodedata.combining(c)
    )
    return ' '.join(s.replace('.', ' ').replace('-', ' ').split())


NACIONALIDADES_MAP = {}
for _canonica, _variantes in _VARIANTES_POR_CANONICA.items():
    NACIONALIDADES_MAP[_clave_limpia(_canonica)] = _canonica
    for _var in _variantes:
        NACIONALIDADES_MAP[_clave_limpia(_var)] = _canonica


def normalizar_nacionalidad(valor, default=None):
    """
    Normaliza cualquier gentilicio o pais al codigo canonico de NACIONALIDADES_OFICIALES.
    """
    clave = _clave_limpia(valor)
    if not clave:
        return default
    if clave in NACIONALIDADES_MAP:
        return NACIONALIDADES_MAP[clave]
    return 'OTRA'
