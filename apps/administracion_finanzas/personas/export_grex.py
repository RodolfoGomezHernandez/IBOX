"""
Módulo de exportación para Carga Masiva GREX en Nimbus ERP.

Define el esquema y validaciones requeridas por el formato de importación de GREX:
1. Sexo: Solo 'M' o 'F'.
2. Teléfono: Solo los últimos 9 dígitos numéricos.
3. CIUDAD: Texto en MAYÚSCULAS con tildes oficiales.
4. Comuna: Primera letra en mayúscula (Title Case) con tildes oficiales.
5. Dirección: Concatenación 'sector, dirección'.
6. Fecha Nacimiento: Formato DD-MM-AAAA con guiones.
7. Estado Civil: Inicial en mayúscula ('S', 'C', 'V', 'D').
8. Tipo de Pago: Inicial en mayúscula ('D', 'E', 'C', 'S', 'V').
9. Banco: Nombres canónicos exactos según catálogo GREX / Chile.
10. Nro Cuenta: Si es Banco Estado Y Cuenta RUT, RUT chileno sin puntos ni DV (ej. 18681549).
11. Centro de Costos: Solo códigos (ej. 02-01-04).
12. Fecha de Ingreso: Fecha de requerimiento en la intranet. Todas las fechas de la hoja van en DD-MM-AAAA.
13. Faena: Comuna Faena = 'Teno', Calle Faena = 'LT A Y B HIJUELA 3 0 ', Numero Faena = 0.
14. Área: Nombre exacto del catálogo GREX sin el código, en mayúsculas y sin tildes (ej. GERENCIA ADMINISTRACION Y FINANZAS, GERENCIA ASEGURAMIENTO CALIDAD).
15. Sección: Mayúsculas/minúsculas y tildes oficiales respetadas (ej. Frigorífico, Mantención, Recepción), conservando siglas en mayúscula (ej. SAG).
16. Turno: Todo en MAYÚSCULAS.
17. Grupo: 'Grupo 1' siempre.
18. AFP: Coincidencia exacta con catálogo GREX (Capital, Cuprum, Habitat, PlanVital, ProVida, Modelo, IPS ex INP, Uno, Sin AFP).
19. Tipo Trabajador: Opciones oficiales GREX ANP (Activo No Pensionado), PYC (Pensionado y Cotiza), PNC (Pensionado y No Cotiza).
20. Afecto Seguro: 'SI'.
21. Sistema de Salud: En MAYÚSCULAS.
22. Cargo: En MAYÚSCULAS.
23. Columnas finales fijas: Monto_Porc=7, Monto$=0, MontoUF=0, Periodo Pago=Mensual, Fecha Pago=5, Anticipo=Quincenal, Gratificación=GCTM (Gratificación con tope mensual por defecto), Período Gratificación=Mensual.
24. Ficha extendida: Escolaridad (opción exacta del catálogo GREX), Nivel de Título, Talla de Ropa, Número de Calzado y contacto
    de emergencia (Avisar a, Teléfono de Emergencia con los últimos 8 dígitos, Parentesco).
    Plan de Cuenta = 001 y subase_E = 1 por defecto.
"""

import datetime
import re
from django.utils import timezone
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# Encabezados exactos según especificación de Carga Masiva GREX
HEADERS_GREX = [
    "Tipo",
    "Fecha de la Postulación",
    "Cargo Postulante",
    "RUT_Empleado",
    "Nombre_Empleado",
    "Apellido_Paterno",
    "Apellido_Materno",
    "Fecha_Nacimiento",
    "Sexo",
    "Telefono",
    "Email",
    "Ciudad",
    "Comuna",
    "Direccion",
    "Numero",
    "Departamento",
    "Estado_Civil",
    "Nacionalidad",
    "Tipo_pago",
    "Tipo_Cuenta",
    "Banco",
    "Nro_Cuenta_Banco",
    "Tipo_Contrato",
    "Lugar de Trabajo",
    "CentroCosto",
    "Fecha_Ingreso",
    "Fecha_Termino_Contrato",
    "Comuna Faena",
    "Calle Faena",
    "Numero Faena",
    "Dpto Faena",
    "Area",
    "Seccion",
    "Turno",
    "Grupo",
    "AFP",
    "Tipo_Trabajador",
    "Afecto_Seguro_Cesantia",
    "Sistema_Salud",
    "Monto_Porc",
    "Monto$",
    "MontoUF",
    "Periodo Pago Remuneracion",
    "Fecha Pago Remuneracion",
    "Periodo Anticipo Remuneracion",
    "Cargo",
    "Tipo_Gratificacion",
    "Período Pago Gratificación",
    "Escolaridad",
    "Nivel de Titulo Alcanzado",
    "Talla de Ropa",
    "Número de Calzado",
    "Avisar a:",
    "Teléfono de Emergencia",
    "Parentesco",
    "Plan de Cuenta",
    "subase_E",
]

# Catálogo canónico con tildes para ciudades y comunas de Chile
CANONICAL_LOCATIONS = {
    "CURICO": ("CURICÓ", "Curicó"),
    "CONCEPCION": ("CONCEPCIÓN", "Concepción"),
    "CHILLAN": ("CHILLÁN", "Chillán"),
    "VALPARAISO": ("VALPARAÍSO", "Valparaíso"),
    "VINA DEL MAR": ("VIÑA DEL MAR", "Viña del Mar"),
    "VIÑA DEL MAR": ("VIÑA DEL MAR", "Viña del Mar"),
    "MAIPU": ("MAIPÚ", "Maipú"),
    "NUNOA": ("ÑUÑOA", "Ñuñoa"),
    "ÑUÑOA": ("ÑUÑOA", "Ñuñoa"),
    "PENALOLEN": ("PEÑALOLÉN", "Peñalolén"),
    "PEÑALOLEN": ("PEÑALOLÉN", "Peñalolén"),
    "ESTACION CENTRAL": ("ESTACIÓN CENTRAL", "Estación Central"),
    "SAN JOAQUIN": ("SAN JOAQUÍN", "San Joaquín"),
    "SAN RAMON": ("SAN RAMÓN", "San Ramón"),
    "PUCON": ("PUCÓN", "Pucón"),
    "CONSTITUCION": ("CONSTITUCIÓN", "Constitución"),
    "CANETE": ("CAÑETE", "Cañete"),
    "CAÑETE": ("CAÑETE", "Cañete"),
    "COPIAPO": ("COPIAPÓ", "Copiapó"),
    "QUILPUE": ("QUILPUÉ", "Quilpué"),
    "MACHALI": ("MACHALÍ", "Machalí"),
    "REQUINOA": ("REQUÍNOA", "Requínoa"),
    "CHEPICA": ("CHÉPICA", "Chépica"),
    "HUALANE": ("HUALAÑÉ", "Hualañé"),
    "HUALAÑE": ("HUALAÑÉ", "Hualañé"),
    "LICANTEN": ("LICANTÉN", "Licantén"),
    "VICHUQUEN": ("VICHUQUÉN", "Vichuquén"),
    "COLBUN": ("COLBÚN", "Colbún"),
    "LONGAVI": ("LONGAVÍ", "Longaví"),
    "SAN JOSE DE MAIPO": ("SAN JOSÉ DE MAIPO", "San José de Maipo"),
    "ALHUE": ("ALHUÉ", "Alhué"),
    "CURACAVI": ("CURACAVÍ", "Curacaví"),
    "MARIA PINTO": ("MARÍA PINTO", "María Pinto"),
    "PENAFLOR": ("PEÑAFLOR", "Peñaflor"),
    "PEÑAFLOR": ("PEÑAFLOR", "Peñaflor"),
    "DONIHUE": ("DOÑIHUE", "Doñihue"),
    "DOÑIHUE": ("DOÑIHUE", "Doñihue"),
    "MARCHIGUE": ("MARCHIGÜE", "Marchigüe"),
    "MARCHIHUE": ("MARCHIGÜE", "Marchigüe"),
    "RIO CLARO": ("RÍO CLARO", "Río Claro"),
    "CHILLAN VIEJO": ("CHILLÁN VIEJO", "Chillán Viejo"),
    "NIQUEN": ("ÑIQUÉN", "Ñiquén"),
    "ÑIQUEN": ("ÑIQUÉN", "Ñiquén"),
    "QUILLON": ("QUILLÓN", "Quillón"),
    "RANQUIL": ("RÁNQUIL", "Ránquil"),
    "SAN FABIAN": ("SAN FABIÁN", "San Fabián"),
    "SAN NICOLAS": ("SAN NICOLÁS", "San Nicolás"),
    "TOME": ("TOMÉ", "Tomé"),
    "HUALPEN": ("HUALPÉN", "Hualpén"),
    "LOS ANGELES": ("LOS ÁNGELES", "Los Ángeles"),
    "PITRUFQUEN": ("PITRUFQUÉN", "Pitrufquén"),
    "MAFIL": ("MÁFIL", "Máfil"),
    "LA UNION": ("LA UNIÓN", "La Unión"),
    "RIO BUENO": ("RÍO BUENO", "Río Bueno"),
    "RIO NEGRO": ("RÍO NEGRO", "Río Negro"),
    "COCHAMO": ("COCHAMÓ", "Cochamó"),
    "QUEILEN": ("QUEILÉN", "Queilén"),
    "QUELLON": ("QUELLÓN", "Quellón"),
    "PUQUELDON": ("PUQUELDÓN", "Puqueldón"),
    "CURACO DE VELEZ": ("CURACO DE VÉLEZ", "Curaco de Vélez"),
    "CHAITEN": ("CHAITÉN", "Chaitén"),
    "FUTALEUFU": ("FUTALEUFÚ", "Futaleufú"),
    "HUALAIHUE": ("HUALAIHUÉ", "Hualaihué"),
    "AYSEN": ("AYSÉN", "Aysén"),
    "ANTARTICA": ("ANTÁRTICA", "Antártica"),
    "SANTIAGO": ("SANTIAGO", "Santiago"),
    "TALCA": ("TALCA", "Talca"),
    "TENO": ("TENO", "Teno"),
    "MOLINA": ("MOLINA", "Molina"),
    "RAUCO": ("RAUCO", "Rauco"),
    "ROMERAL": ("ROMERAL", "Romeral"),
    "SAGRADA FAMILIA": ("SAGRADA FAMILIA", "Sagrada Familia"),
    "RANCAGUA": ("RANCAGUA", "Rancagua"),
    "SAN FERNANDO": ("SAN FERNANDO", "San Fernando"),
    "LINARES": ("LINARES", "Linares"),
    "PARRAL": ("PARRAL", "Parral"),
    "RETIRO": ("RETIRO", "Retiro"),
    "SAN JAVIER": ("SAN JAVIER", "San Javier"),
    "VILLA ALEGRE": ("VILLA ALEGRE", "Villa Alegre"),
    "YERBAS BUENAS": ("YERBAS BUENAS", "Yerbas Buenas"),
    "CAUQUENES": ("CAUQUENES", "Cauquenes"),
    "CHANCO": ("CHANCO", "Chanco"),
    "PELLUHUE": ("PELLUHUE", "Pelluhue"),
    "CUREPTO": ("CUREPTO", "Curepto"),
    "PELARCO": ("PELARCO", "Pelarco"),
    "PENCAHUE": ("PENCAHUE", "Pencahue"),
    "SAN CLEMENTE": ("SAN CLEMENTE", "San Clemente"),
    "SAN RAFAEL": ("SAN RAFAEL", "San Rafael"),
    "MAULE": ("MAULE", "Maule"),
    "EMPEDRADO": ("EMPEDRADO", "Empedrado"),
    "PUERTO MONTT": ("PUERTO MONTT", "Puerto Montt"),
    "PUERTO VARAS": ("PUERTO VARAS", "Puerto Varas"),
    "OSORNO": ("OSORNO", "Osorno"),
    "CASTRO": ("CASTRO", "Castro"),
    "VALDIVIA": ("VALDIVIA", "Valdivia"),
    "TEMUCO": ("TEMUCO", "Temuco"),
    "LA SERENA": ("LA SERENA", "La Serena"),
    "COQUIMBO": ("COQUIMBO", "Coquimbo"),
    "ANTOFAGASTA": ("ANTOFAGASTA", "Antofagasta"),
    "CALAMA": ("CALAMA", "Calama"),
    "IQUIQUE": ("IQUIQUE", "Iquique"),
    "ARICA": ("ARICA", "Arica"),
    "PUNTA ARENAS": ("PUNTA ARENAS", "Punta Arenas"),
    "COYHAIQUE": ("COYHAIQUE", "Coyhaique"),
    "LA MONTANA": ("LA MONTAÑA", "La Montaña"),
    "LA MONTAÑA": ("LA MONTAÑA", "La Montaña"),
    "MONTANA": ("MONTAÑA", "Montaña"),
    "MONTAÑA": ("MONTAÑA", "Montaña"),
    "SEPTIMA REGION": ("SÉPTIMA REGIÓN", "Séptima Región"),
    "CURICO SARMIENTO": ("CURICÓ SARMIENTO", "Curicó Sarmiento"),
    "NANCAGUA": ("NANCAGUA", "Nancagua"),
    "COLTAUCO": ("COLTAUCO", "Coltauco"),
    "PLACILLA": ("PLACILLA", "Placilla"),
    "SAN VICENTE": ("SAN VICENTE", "San Vicente"),
    "SANTA CRUZ": ("SANTA CRUZ", "Santa Cruz"),
    "VICTORIA": ("VICTORIA", "Victoria"),
    "VILLARRICA": ("VILLARRICA", "Villarrica"),
    "ISLA DE MARCHANT": ("ISLA DE MARCHANT", "Isla de Marchant"),
    "MORZA": ("MORZA", "Morza"),
    "LA FLORIDA": ("LA FLORIDA", "La Florida"),
    "CHIMBARONGO": ("CHIMBARONGO", "Chimbarongo"),
    "PUENTE ALTO": ("PUENTE ALTO", "Puente Alto"),
}

# Catálogo canónico de Secciones en GREX (con tildes oficiales y siglas respetadas)
MAPEO_SECCIONES_CANONICAS = {
    'FRIGORIFICO': 'Frigorífico',
    'FRIGORÍFICO': 'Frigorífico',
    'MANTENCION': 'Mantención',
    'MANTENCIÓN': 'Mantención',
    'RECEPCION': 'Recepción',
    'RECEPCIÓN': 'Recepción',
    'DEPARTAMENTO AGRONOMICO': 'Departamento Agronómico',
    'DEPARTAMENTO AGRONÓMICO': 'Departamento Agronómico',
    'PREVENCION DE RIESGOS': 'Prevención de Riesgos',
    'PREVENCIÓN DE RIESGOS': 'Prevención de Riesgos',
    'ADMINISTRACION GENERAL': 'Administración General',
    'ADMINISTRACIÓN GENERAL': 'Administración General',
    'ADMINISTRACION Y FINANZAS': 'Administración y Finanzas',
    'ADMINISTRACIÓN Y FINANZAS': 'Administración y Finanzas',
    'ADMINISTRACION': 'Administración',
    'ADMINISTRACIÓN': 'Administración',
    'SALA DE MAQUINAS': 'Sala de Máquinas',
    'SALA DE MÁQUINAS': 'Sala de Máquinas',
    'TESORERIA': 'Tesorería',
    'TESORERÍA': 'Tesorería',
    'ADQUISICIONES': 'Adquisiciones',
    'ASEGURAMIENTO CALIDAD': 'Aseguramiento Calidad',
    'ASEGURAMIENTO DE CALIDAD': 'Aseguramiento de Calidad',
    'BODEGA': 'Bodega',
    'COMEX': 'COMEX',
    'CONTABILIDAD': 'Contabilidad',
    'OPERACIONES': 'Operaciones',
    'PACKING': 'Packing',
    'PERSONAS': 'Personas',
    'REMUNERACIONES': 'Remuneraciones',
    'SERVICIOS GENERALES': 'Servicios Generales',
    'SAG': 'SAG',
    'TI': 'TI',
    'RRHH': 'RRHH',
    'QA': 'QA',
    'COMPIN': 'COMPIN',
    'SST': 'SST',
    'HACCP': 'HACCP',
    'BPA': 'BPA',
    'GTIME': 'GTIME',
}

# Cargos que el listado de GREX escribe con un texto exacto distinto al guardado
# (la normalización ETL quita símbolos como el °). Clave: cargo sin símbolos.
MAPEO_CARGOS_GREX = {
    'CONTROL CALIDAD T Y DESPACHO': 'CONTROL CALIDAD T° Y DESPACHO',
    'CONTROL CALIDAD T Y DESPACH': 'CONTROL CALIDAD T° Y DESPACHO',
}


def normalizar_cargo_grex(cargo):
    """Cargo en MAYÚSCULAS, o el texto exacto del listado de GREX si difiere."""
    cargo_upper = ' '.join(str(cargo or '').strip().upper().split())
    clave = ' '.join(re.sub(r'[^A-Z0-9Ñ ]', ' ', _remover_acentos(cargo_upper)).split())
    return MAPEO_CARGOS_GREX.get(clave, cargo_upper)


# Palabras que deben llevar tilde al formatear secciones y cargos en GREX
PALABRAS_CON_TILDE = {
    'FRIGORIFICO': 'Frigorífico',
    'MANTENCION': 'Mantención',
    'RECEPCION': 'Recepción',
    'AGRONOMICO': 'Agronómico',
    'AGRONOMICA': 'Agronómica',
    'PREVENCION': 'Prevención',
    'ADMINISTRACION': 'Administración',
    'MAQUINAS': 'Máquinas',
    'MAQUINA': 'Máquina',
    'TESORERIA': 'Tesorería',
    'TECNICA': 'Técnica',
    'TECNICO': 'Técnico',
    'PRODUCCION': 'Producción',
    'MECANICO': 'Mecánico',
    'MECANICA': 'Mecánica',
    'LOGISTICA': 'Logística',
    'INFORMATICA': 'Informática',
    'GESTION': 'Gestión',
    'DIRECCION': 'Dirección',
    'OPERACION': 'Operación',
    'SECCION': 'Sección',
    'AREA': 'Área',
}

# Catálogo de Áreas de GREX: el nombre exacto (sin el código "01 - ") que
# ofrece el selector de Área en GREX, en mayúsculas y sin tildes. Las claves
# son variantes ya sin tildes y en mayúsculas.
MAPEO_AREAS_CANONICAS = {
    'GERENCIA ADMINISTRACION Y FINANZAS': 'GERENCIA ADMINISTRACION Y FINANZAS',
    'GERENCIA ASEGURAMIENTO CALIDAD': 'GERENCIA ASEGURAMIENTO CALIDAD',
    'GERENCIA ASEGURAMIENTO DE CALIDAD': 'GERENCIA ASEGURAMIENTO CALIDAD',
    'GERENCIA DESARROLLO ORGANIZACIONAL': 'GERENCIA DESARROLLO ORGANIZACIONAL',
    'GERENCIA OPERACIONES': 'GERENCIA OPERACIONES',
    'GERENCIA TECNICA': 'GERENCIA TECNICA',
    'GERENCIA COMERCIAL': 'GERENCIA COMERCIAL',
    'OPERACIONES': 'GERENCIA OPERACIONES',
    'PACKING': 'GERENCIA OPERACIONES',
}

# Catálogo canónico de bancos según GREX e instituciones en Chile
MAPEO_BANCOS_GREX = {
    'BANCO_ESTADO': 'Banco del Estado de Chile',
    'BANCOESTADO': 'Banco del Estado de Chile',
    'BANCO DEL ESTADO': 'Banco del Estado de Chile',
    'BANCO DEL ESTADO DE CHILE': 'Banco del Estado de Chile',
    'ESTADO': 'Banco del Estado de Chile',

    'BANCO_CHILE': 'Banco de Chile',
    'BANCO DE CHILE': 'Banco de Chile',
    'BANCO DE CHILE / EDWARDS': 'Banco de Chile',
    'BANCO EDWARDS': 'Banco de Chile',
    'CHILE': 'Banco de Chile',
    'EDWARDS': 'Banco de Chile',

    'BCI': 'Banco BCI',
    'BANCO BCI': 'Banco BCI',
    'BCI / MACH': 'Banco BCI',
    'MACH': 'Banco BCI',

    'CONSORCIO': 'Banco Consorcio',
    'BANCO CONSORCIO': 'Banco Consorcio',

    'FALABELLA': 'Banco Falabella',
    'BANCO FALABELLA': 'Banco Falabella',

    'SANTANDER': 'Banco Santander',
    'BANCO SANTANDER': 'Banco Santander',
    'SANTANDER-SANTIAGO': 'Banco Santander',

    'SCOTIABANK': 'Banco Scotiabank Chile',
    'BANCO SCOTIABANK': 'Banco Scotiabank Chile',
    'BANCO SCOTIABANK CHILE': 'Banco Scotiabank Chile',
    'SCOTIABANK AZUL': 'Banco Scotiabank Chile',

    'CORPBANCA': 'Banco Corpbanca',
    'BANCO CORPBANCA': 'Banco Corpbanca',

    'PENTA': 'Banco Penta',
    'BANCO PENTA': 'Banco Penta',

    'SECURITY': 'Banco Security',
    'BANCO SECURITY': 'Banco Security',

    'DESARROLLO': 'Banco del Desarrollo',
    'BANCO DEL DESARROLLO': 'Banco del Desarrollo',

    'ITAU': 'Banco ITAÚ',
    'ITAÚ': 'Banco ITAÚ',
    'BANCO ITAU': 'Banco ITAÚ',
    'BANCO ITAÚ': 'Banco ITAÚ',
    'ITAU CORPBANCA': 'Banco ITAÚ',

    'INTERNACIONAL': 'Banco Internacional',
    'BANCO INTERNACIONAL': 'Banco Internacional',

    'PARIS': 'Banco Paris',
    'BANCO PARIS': 'Banco Paris',

    'RIPLEY': 'Banco Ripley',
    'BANCO RIPLEY': 'Banco Ripley',

    'BICE': 'Banco Bice',
    'BANCO BICE': 'Banco Bice',

    'BTG': 'Banco BTG Pactual Chile',
    'BTG PACTUAL': 'Banco BTG Pactual Chile',
    'BANCO BTG PACTUAL CHILE': 'Banco BTG Pactual Chile',
    'COOPEUCH': 'Coopeuch',
    'TENPO': 'Prepago Tenpo',
    'PREPAGO TENPO': 'Prepago Tenpo',
    'TENPO PREPAGO': 'Prepago Tenpo',
    'TENPO / PREPAGO': 'Prepago Tenpo',
    'MERCADO PAGO': 'Mercado Pago',
    'MERCADO_PAGO': 'Mercado Pago',
    'MERCADOPAGO': 'Mercado Pago',
}

MAPEO_TIPO_CUENTA_GREX = {
    'CORRIENTE': 'Cuenta Corriente',
    'CUENTA CORRIENTE': 'Cuenta Corriente',
    'VISTA': 'Cuenta Vista',
    'CUENTA VISTA': 'Cuenta Vista',
    'RUT': 'Cuenta Rut',
    'CUENTA RUT': 'Cuenta Rut',
    'CHEQUERA': 'Chequera Electrónica BECH',
    'CHEQUERA ELECTRONICA': 'Chequera Electrónica BECH',
    'CHEQUERA ELECTRÓNICA BECH': 'Chequera Electrónica BECH',
    'CREDICHILE': 'CrediChile',
    'AHORRO': 'Cuenta Vista',
}

# Catálogo canónico de AFP según desplegable GREX
MAPEO_AFP_GREX = {
    'CAPITAL': 'Capital',
    'CUPRUM': 'Cuprum',
    'HABITAT': 'Habitat',
    'PLANVITAL': 'PlanVital',
    'PLAN VITAL': 'PlanVital',
    'PROVIDA': 'ProVida',
    'PRO VIDA': 'ProVida',
    'MODELO': 'Modelo',
    'UNO': 'Uno',
    'IPS': 'IPS ex INP',
    'INP': 'IPS ex INP',
    'IPS EX INP': 'IPS ex INP',
    'SIN AFP': 'Sin AFP',
    'SIN_AFP': 'Sin AFP',
    'NO_COTIZA': 'Sin AFP',
    'NO COTIZA': 'Sin AFP',
}

# Catálogo de Escolaridad del desplegable GREX (texto exacto, incluidas sus tildes)
# a partir de Candidato.ESCOLARIDAD_OPCIONES. 'Otro' no tiene equivalente en GREX
# y se envía vacío para no generar excepciones.
MAPEO_ESCOLARIDAD_GREX = {
    'BASICA_INCOMPLETA': 'Básica Incompleta',
    'BASICA_COMPLETA': 'Básica Completa',
    'MEDIA_INCOMPLETA': 'Media Incompleta',
    'MEDIA_COMPLETA': 'Media Completa',
    'TECNICO_SUPERIOR': 'Tecnico Completa',
    'PROFESIONAL_LICENCIADO': 'Universitaria Completa',
    'MAGISTER': 'Magíster',
    'DOCTORADO': 'Post Grado',
}

ABREVIACIONES_SECCION = {'SAG', 'RRHH', 'TI', 'QA', 'EPP', 'RND', 'COMPIN', 'SST', 'HACCP', 'BPA', 'GTIME'}


def normalizar_escolaridad_grex(escolaridad):
    """Traduce el código de escolaridad de la ficha a la opción exacta del catálogo GREX."""
    if not escolaridad:
        return ''
    return MAPEO_ESCOLARIDAD_GREX.get(str(escolaridad).strip().upper(), '')


def normalizar_sexo_grex(sexo):
    """Solo puede ser M o F."""
    if not sexo:
        return ''
    s = str(sexo).strip().upper()
    if s.startswith('F') or s == 'FEMENINO':
        return 'F'
    if s.startswith('M') or s == 'MASCULINO':
        return 'M'
    return s[:1] if s in ('M', 'F') else ''


def normalizar_telefono_grex(telefono, digitos_finales=9):
    """Solo debe contener los últimos `digitos_finales` números (9 por defecto)."""
    if not telefono:
        return ''
    digitos = re.sub(r'\D', '', str(telefono))
    if len(digitos) >= digitos_finales:
        return digitos[-digitos_finales:]
    return digitos


def _texto_grex(valor):
    """Texto libre de la ficha en MAYÚSCULAS, vacío si no hay dato o es un marcador nulo."""
    t = " ".join(str(valor or '').strip().split()).upper()
    return '' if t in ('-', 'NONE', 'NULL') else t


def _remover_acentos(texto):
    """Remueve acentos para búsqueda en catálogos."""
    return str(texto or '').upper().replace('Á', 'A').replace('É', 'E').replace('Í', 'I').replace('Ó', 'O').replace('Ú', 'U')


def normalizar_ciudad_grex(ciudad):
    """Texto en MAYÚSCULAS con tildes."""
    if not ciudad:
        return ''
    c_limpio = " ".join(str(ciudad).strip().split())
    c_norm = _remover_acentos(c_limpio)
    if c_norm in CANONICAL_LOCATIONS:
        return CANONICAL_LOCATIONS[c_norm][0]
    return c_limpio.upper()


def normalizar_comuna_grex(comuna):
    """Formato: La primera letra en mayúscula y se utilizan tildes."""
    if not comuna:
        return ''
    c_limpio = " ".join(str(comuna).strip().split())
    c_norm = _remover_acentos(c_limpio)
    if c_norm in CANONICAL_LOCATIONS:
        return CANONICAL_LOCATIONS[c_norm][1]

    conectores = {'de', 'del', 'la', 'las', 'los', 'y'}
    palabras = c_limpio.split()
    resultado = []
    for i, p in enumerate(palabras):
        p_lower = p.lower()
        if i > 0 and p_lower in conectores:
            resultado.append(p_lower)
        else:
            resultado.append(p.capitalize())
    return " ".join(resultado)


def normalizar_direccion_grex(sector, direccion):
    """Une sector y dirección: sector + ', ' + dirección."""
    s = str(sector or '').strip()
    d = str(direccion or '').strip()
    if s and d:
        if d.upper().startswith(s.upper() + ','):
            return d
        if d.upper().startswith(s.upper() + ' '):
            resto = d[len(s):].strip()
            return f"{s}, {resto}" if resto else s
        return f"{s}, {d}"
    return s or d or ''


def normalizar_nacionalidad_grex(nacionalidad):
    """
    Nacionalidad en MAYÚSCULAS, salvo las que el catálogo de GREX exige con un
    texto exacto (ej. Brasileña, tal como aparece en su lista de carga).
    """
    nac = str(nacionalidad or 'CHILENA').strip().upper()
    if _remover_acentos(nac).replace('Ñ', 'N').startswith('BRASIL'):
        return 'Brasileña'
    return nac


def normalizar_estado_civil_grex(estado_civil):
    """Inicial en mayúscula para los estados civiles vigentes en Chile (S, C, V, D)."""
    if not estado_civil:
        return ''
    ec = str(estado_civil).strip().upper()
    if ec.startswith('SOLTER') or ec == 'S':
        return 'S'
    if ec.startswith('CASAD') or ec == 'C':
        return 'C'
    if ec.startswith('VIUD') or ec == 'V':
        return 'V'
    if ec.startswith('DIVORCI') or ec == 'D':
        return 'D'
    if 'CONVIVIENTE' in ec or 'UNION_CIVIL' in ec or 'AUC' in ec:
        return 'C'
    return ec[:1] if ec else ''


def normalizar_tipo_pago_grex(candidato):
    """
    Inicial en mayúscula del tipo de pago:
    Efectivo -> E
    Cheque -> C
    Depósito -> D
    ServiPag -> S
    Vale Vista -> V
    """
    if str(getattr(candidato, 'banco', '') or '').strip().upper() == 'SERVIPAG':
        return 'S'
    fp = getattr(candidato, 'forma_pago', None) or ''
    fp_str = str(fp).strip().upper()
    if 'VALE' in fp_str or 'VISTA' in fp_str:
        return 'V'
    if 'CHEQUE' in fp_str:
        return 'C'
    if 'EFECTIVO' in fp_str:
        return 'E'
    if 'SERVI' in fp_str:
        return 'S'
    if 'DEP' in fp_str or 'TRANSFERENCIA' in fp_str:
        return 'D'
    return 'D'


def normalizar_tipo_cuenta_grex(tipo_cuenta):
    """Mapea a las opciones exactas del desplegable GREX."""
    if not tipo_cuenta:
        return ''
    tc_norm = str(tipo_cuenta).strip().upper()
    return MAPEO_TIPO_CUENTA_GREX.get(tc_norm, tipo_cuenta)


def normalizar_banco_grex(banco):
    """Mapea al nombre exacto de la entidad en GREX / Chile."""
    if not banco:
        return ''
    b_limpio = str(banco).strip()
    b_norm = _remover_acentos(b_limpio)
    # Servipag (pago presencial): Tipo_pago 'S' y la columna Banco con el texto exacto de GREX
    if b_norm.replace(' ', '') == 'SERVIPAG':
        return 'ServiPag'
    if b_norm in MAPEO_BANCOS_GREX:
        return MAPEO_BANCOS_GREX[b_norm]

    for clave, valor in MAPEO_BANCOS_GREX.items():
        if clave in b_norm:
            return valor
    return b_limpio


def extraer_cuerpo_rut(rut_str):
    """Extrae el cuerpo del RUT chileno sin puntos ni dígito verificador."""
    if not rut_str:
        return ''
    r = str(rut_str).strip().replace('.', '').replace(' ', '')
    if '-' in r:
        cuerpo = r.split('-')[0]
    else:
        cuerpo = r[:-1] if len(r) >= 2 else r
    return re.sub(r'\D', '', cuerpo)


def normalizar_nro_cuenta_grex(candidato, banco_grex, tipo_cuenta_grex):
    """
    Número de cuenta bancaria.
    REGLA: Si el banco es Banco Estado Y la cuenta es Cuenta RUT, se utiliza
    el formato chileno oficial: el cuerpo del RUT sin dígito verificador (ej. 18.681.549-1 -> 18681549).
    Solo cuando se cumplen ambas condiciones. En los demás casos se exporta
    el número registrado dejando solo dígitos (ej. '123-456 78' -> '12345678').
    """
    banco_str = str(banco_grex or '').upper()
    cuenta_str = str(tipo_cuenta_grex or '').upper()

    es_banco_estado = ('ESTADO' in banco_str)
    es_cuenta_rut = ('RUT' in cuenta_str)

    if es_banco_estado and es_cuenta_rut:
        return extraer_cuerpo_rut(getattr(candidato, 'rut', ''))

    # Si no se cumplen ambas condiciones, usar el número de cuenta registrado
    nro = str(getattr(candidato, 'numero_cuenta', '') or '').strip()
    if nro.upper() in ('NONE', 'NULL'):
        return ''
    if nro.endswith('.0'):
        nro = nro[:-2]
    # GREX solo acepta dígitos: se quitan espacios, guiones, puntos y otros separadores
    return re.sub(r'\D', '', nro)


def normalizar_centro_costo_grex(centro_costo):
    """Solo utiliza los códigos (ej. 02-01-04)."""
    if not centro_costo or centro_costo == '-':
        return ''
    cc = str(centro_costo).strip()
    # Buscar patrón de código estándar XX-XX-XX o XX.XX.XX
    match = re.search(r'\b\d{2}[-.\s]\d{2}[-.\s]\d{2}\b', cc)
    if match:
        return match.group(0).replace(' ', '-').replace('.', '-')
    # Si viene formato "02-01-04 - PACKING"
    if ' - ' in cc:
        return cc.split(' - ')[0].strip()
    return cc


def normalizar_area_grex(area):
    """
    Devuelve el Área tal como la nombra el catálogo de GREX, sin el código
    (ej. GERENCIA ADMINISTRACION Y FINANZAS, GERENCIA ASEGURAMIENTO CALIDAD).
    Un área que no corresponde a ninguna gerencia del catálogo se entrega en
    mayúsculas y sin tildes.
    """
    if not area or area == '-':
        return ''
    a_limpio = " ".join(str(area).strip().split())
    a_norm = _remover_acentos(a_limpio)

    if a_norm in MAPEO_AREAS_CANONICAS:
        return MAPEO_AREAS_CANONICAS[a_norm]

    from apps.administracion_finanzas.rrhh.models import normalizar_gerencia_oficial
    g_norm = _remover_acentos(normalizar_gerencia_oficial(a_limpio))
    return MAPEO_AREAS_CANONICAS.get(g_norm, a_norm)


def normalizar_seccion_grex(seccion):
    """
    Formatea respetando mayúsculas, minúsculas y tildes oficiales
    (ej. Frigorífico, Mantención, Recepción), conservando siglas en mayúscula (ej. SAG, TI, COMEX).
    """
    if not seccion or seccion == '-':
        return ''
    s_limpio = " ".join(str(seccion).strip().split())
    s_norm = _remover_acentos(s_limpio)

    if s_norm in MAPEO_SECCIONES_CANONICAS:
        return MAPEO_SECCIONES_CANONICAS[s_norm]

    palabras = s_limpio.split()
    conectores = {'de', 'del', 'la', 'las', 'los', 'y', 'en', 'para', 'con'}
    resultado = []
    for i, p in enumerate(palabras):
        p_norm = _remover_acentos(p)
        if p_norm in ABREVIACIONES_SECCION:
            resultado.append(p_norm)
        elif p_norm in PALABRAS_CON_TILDE:
            resultado.append(PALABRAS_CON_TILDE[p_norm])
        elif i > 0 and p.lower() in conectores:
            resultado.append(p.lower())
        else:
            if len(p) > 1:
                resultado.append(p[0].upper() + p[1:].lower())
            else:
                resultado.append(p.upper())
    return " ".join(resultado)


def normalizar_fecha_grex(fecha):
    """
    Formato obligatorio GREX para todas las fechas de la hoja: DD-MM-AAAA (ej. 15-05-1990).
    Las fechas con hora y zona horaria se llevan a la hora local antes de formatear,
    para no desplazar el día en registros nocturnos.
    """
    if not fecha:
        return ""
    if isinstance(fecha, datetime.datetime) and timezone.is_aware(fecha):
        fecha = timezone.localtime(fecha)
    if hasattr(fecha, 'strftime'):
        return fecha.strftime('%d-%m-%Y')
    s = str(fecha).strip()
    m_iso = re.match(r'^(\d{4})[-/](\d{2})[-/](\d{2})', s)
    if m_iso:
        return f"{m_iso.group(3)}-{m_iso.group(2)}-{m_iso.group(1)}"
    m_slash = re.match(r'^(\d{2})[/](\d{2})[/](\d{4})', s)
    if m_slash:
        return f"{m_slash.group(1)}-{m_slash.group(2)}-{m_slash.group(3)}"
    return s


def determinar_tipo_trabajador_grex(cand, colab_info=None):
    """
    Determina el código de Tipo Trabajador exigido por GREX:
    - ANP = ACTIVO NO PENSIONADO
    - PYC = PENSIONADO Y COTIZA (o PENSIONADA Y COTIZA)
    - PNC = PENSIONADO Y NO COTIZA

    Interpretación según la intranet:
    1. Si no es pensionado (es_pensionado=False y tipo_pension in ('NO', '', None)) -> ANP.
    2. Si es pensionado:
       - Si no cotiza en AFP (afp es 'NO_COTIZA', 'SIN_AFP', vacía o Sin AFP) -> PNC.
       - Si cotiza en AFP (tiene asignada una AFP válida de cotización) -> PYC.
    """
    es_pensionado = bool(getattr(cand, 'es_pensionado', False))
    tipo_pension = str(getattr(cand, 'tipo_pension', '') or '').strip().upper()
    if tipo_pension not in ('', 'NO', 'NONE', 'NULL'):
        es_pensionado = True

    colab_afp = None
    if colab_info is not None:
        c_es_pens, c_tipo_pens, colab_afp = colab_info
        if not es_pensionado and (c_es_pens or (c_tipo_pens and c_tipo_pens not in ('', 'NO', 'NONE', 'NULL'))):
            es_pensionado = True
    else:
        rut_cand = getattr(cand, 'rut', None)
        if rut_cand and not es_pensionado:
            try:
                from apps.administracion_finanzas.rrhh.models import Colaborador
                from apps.administracion_finanzas.rrhh.rut import rut_variantes, limpiar_rut
                rut_limpio = limpiar_rut(rut_cand)
                if rut_limpio:
                    colab = Colaborador.objects.filter(rut__in=rut_variantes(rut_limpio)).first()
                    if colab:
                        colab_afp = colab.afp
                        if colab.es_pensionado or (colab.tipo_pension and str(colab.tipo_pension).upper() not in ('', 'NO')):
                            es_pensionado = True
            except Exception:
                pass

    if not es_pensionado:
        return 'ANP'

    # Es pensionado: evaluar si cotiza o no en AFP
    afp_val = str(getattr(cand, 'afp', '') or '').strip().upper()
    if not afp_val and hasattr(cand, 'get_afp_display'):
        afp_val = str(cand.get_afp_display() or '').strip().upper()

    if not afp_val and colab_afp:
        afp_val = str(colab_afp).strip().upper()

    # Si no tiene AFP o explícitamente es NO_COTIZA / SIN_AFP
    if not afp_val or afp_val in ('NO_COTIZA', 'NO COTIZA', 'SIN_AFP', 'SIN AFP', 'NONE', 'NULL', '-'):
        return 'PNC'

    return 'PYC'


def normalizar_tipo_gratificacion_grex(candidato=None, sol_obj=None):
    """
    Código exigido por GREX para Tipo de Gratificación (Columna AU):
    Opciones válidas: GCTA, GCTM, GST, GA47, SG.
    Por defecto siempre será GCTM (Gratificación con tope mensual).
    """
    return 'GCTM'


def normalizar_ubicacion_grex(faena=None):
    """
    Columna Lugar de Trabajo en GREX: solo el nombre, sin el código numérico.
    Valor por defecto oficial según catálogo GREX.
    """
    if faena and hasattr(faena, 'nombre') and faena.nombre:
        f_nom = str(faena.nombre).strip()
        m_codigo = re.match(r'^\d{3}\s*-\s*(.+)$', f_nom)
        if m_codigo:
            return m_codigo.group(1).strip()
        return f_nom
    return "Nimbus ERP"


def normalizar_afp_grex(afp_val):
    """Coincidencia exacta con el catálogo GREX (imagen adjunta)."""
    if not afp_val:
        return 'Sin AFP'
    a_norm = _remover_acentos(str(afp_val).strip())
    if a_norm in MAPEO_AFP_GREX:
        return MAPEO_AFP_GREX[a_norm]
    for k, v in MAPEO_AFP_GREX.items():
        if k in a_norm:
            return v
    return str(afp_val).strip().capitalize()


def generar_fila_candidato_grex(cand, sol_obj, asignacion=None, colab_info=None):
    """Construye las 57 columnas del registro para GREX con todas sus validaciones."""
    from .validaciones import partir_nombre

    nombres = cand.nombres or ''
    ap_paterno = cand.primer_apellido or ''
    ap_materno = cand.segundo_apellido or ''
    if not nombres and not ap_paterno and cand.nombre_completo:
        nombres, ap_paterno, ap_materno = partir_nombre(cand.nombre_completo)

    # Cargo y datos organizacionales en MAYÚSCULAS
    cargo_raw = (sol_obj.cargo if (sol_obj and sol_obj.cargo) else None) or getattr(cand, 'cargo', None) or ''
    if cargo_raw == '-':
        cargo_raw = ''
    cargo_upper = normalizar_cargo_grex(cargo_raw)

    centro_costo_raw = (sol_obj.centro_costo if (sol_obj and sol_obj.centro_costo) else None) or getattr(cand, 'centro_costo', None) or ''
    centro_costo_grex = normalizar_centro_costo_grex(centro_costo_raw)

    area_raw = (sol_obj.area if (sol_obj and sol_obj.area) else None) or getattr(cand, 'area', None) or ''
    area_grex = normalizar_area_grex(area_raw)

    seccion_raw = (sol_obj.seccion if (sol_obj and sol_obj.seccion) else None) or getattr(cand, 'seccion', None) or ''
    seccion_grex = normalizar_seccion_grex(seccion_raw)

    turno_raw = (sol_obj.turno if (sol_obj and sol_obj.turno) else None) or getattr(cand, 'turno', None) or ''
    if turno_raw == '-':
        turno_raw = ''
    turno_upper = str(turno_raw).strip().upper()

    # Ubicación y Faena especificada
    faena_obj = getattr(sol_obj, 'faena', None) if sol_obj else None
    ubicacion = normalizar_ubicacion_grex(faena_obj)
    comuna_faena = "Teno"
    calle_faena = "LT A Y B HIJUELA 3 0 "
    numero_faena = 0

    # Tipo de cuenta y banco con validación
    tipo_cuenta_grex = normalizar_tipo_cuenta_grex(cand.tipo_cuenta)
    banco_grex = normalizar_banco_grex(cand.banco)
    nro_cuenta_grex = normalizar_nro_cuenta_grex(cand, banco_grex, tipo_cuenta_grex)

    # Fechas (todas en DD-MM-AAAA)
    fecha_postulacion_str = normalizar_fecha_grex(cand.fecha_postulacion)
    fecha_nacimiento_str = normalizar_fecha_grex(cand.fecha_nacimiento)

    # Fecha de ingreso = Fecha de requerimiento en la intranet
    if sol_obj and sol_obj.fecha_necesidad:
        fecha_ingreso_str = normalizar_fecha_grex(sol_obj.fecha_necesidad)
    else:
        fecha_ingreso_str = fecha_postulacion_str

    # AFP y Previsión según imagen
    afp_display = cand.get_afp_display() if hasattr(cand, 'get_afp_display') else (getattr(cand, 'afp', '') or '')
    afp_grex = normalizar_afp_grex(afp_display)

    sistema_salud = cand.get_prevision_salud_display() if hasattr(cand, 'get_prevision_salud_display') else (getattr(cand, 'prevision_salud', '') or 'FONASA')
    sistema_salud_upper = str(sistema_salud or 'FONASA').strip().upper()
    if sistema_salud_upper in ('NONE', 'NULL', '-'):
        sistema_salud_upper = 'FONASA'

    return [
        "P",                                                        # Tipo (P = Postulante)
        fecha_postulacion_str,                                      # Fecha de la Postulación
        cargo_upper,                                                # Cargo Postulante (en mayúsculas)
        cand.rut or '',                                             # RUT_Empleado
        (nombres or '').upper(),                                    # Nombre_Empleado
        (ap_paterno or '').upper(),                                 # Apellido_Paterno
        (ap_materno or '').strip().upper() or 'XXX',                # Apellido_Materno (GREX lo exige: 'XXX' si no tiene)
        fecha_nacimiento_str,                                       # Fecha_Nacimiento
        normalizar_sexo_grex(cand.sexo),                            # Sexo (M o F)
        normalizar_telefono_grex(cand.telefono),                    # Telefono (últimos 9 dígitos)
        cand.email or '',                                           # Email
        normalizar_ciudad_grex(cand.ciudad),                        # Ciudad (MAYÚSCULAS con tildes)
        normalizar_comuna_grex(cand.comuna),                        # Comuna (Title Case con tildes)
        normalizar_direccion_grex(cand.sector, cand.direccion),      # Direccion (sector, dirección)
        cand.numero or '',                                          # Numero
        '',                                                         # Departamento
        normalizar_estado_civil_grex(cand.estado_civil),            # Estado_Civil (S, C, V, D)
        normalizar_nacionalidad_grex(cand.nacionalidad),            # Nacionalidad
        normalizar_tipo_pago_grex(cand),                            # Tipo_pago (D, E, C, S, V)
        tipo_cuenta_grex,                                           # Tipo_Cuenta
        banco_grex,                                                 # Banco
        nro_cuenta_grex,                                            # Nro_Cuenta_Banco
        getattr(sol_obj, 'tipo_contrato', '') or '',                # Tipo_Contrato
        ubicacion,                                                  # Lugar de Trabajo
        centro_costo_grex,                                          # CentroCosto (solo código ej. 02-01-04)
        fecha_ingreso_str,                                          # Fecha_Ingreso (fecha requerimiento)
        '',                                                         # Fecha_Termino_Contrato
        comuna_faena,                                               # Comuna Faena (Teno)
        calle_faena,                                                # Calle Faena (LT A Y B HIJUELA 3 0 )
        numero_faena,                                               # Numero Faena (0)
        '',                                                         # Dpto Faena
        area_grex,                                                  # Area (Gerencia Operaciones)
        seccion_grex,                                               # Seccion (SAG)
        turno_upper,                                                # Turno (todo en mayúsculas)
        "Grupo 1",                                                  # Grupo (siempre Grupo 1)
        afp_grex,                                                   # AFP (según imagen)
        determinar_tipo_trabajador_grex(cand, colab_info=colab_info), # Tipo_Trabajador (ANP, PYC, PNC)
        "SI",                                                       # Afecto_Seguro_Cesantia (SI)
        sistema_salud_upper,                                        # Sistema_Salud (en mayúsculas)
        7,                                                          # Monto_Porc
        0,                                                          # Monto$
        0,                                                          # MontoUF
        "Mensual",                                                  # Periodo Pago Remuneracion
        5,                                                          # Fecha Pago Remuneracion
        "Quincenal",                                                # Periodo Anticipo Remuneracion
        cargo_upper,                                                # Cargo (en mayúsculas)
        normalizar_tipo_gratificacion_grex(cand, sol_obj),           # Tipo_Gratificacion (Columna AU, siempre GCTM)
        "Mensual",                                                  # Período Pago Gratificación
        normalizar_escolaridad_grex(getattr(cand, 'escolaridad', None)),  # Escolaridad (catálogo GREX)
        _texto_grex(getattr(cand, 'titulo_profesional', None)),     # Nivel de Titulo Alcanzado
        _texto_grex(getattr(cand, 'talla_ropa', None)),             # Talla de Ropa
        _texto_grex(getattr(cand, 'numero_calzado', None)),         # Número de Calzado
        _texto_grex(getattr(cand, 'contacto_emergencia_nombre', None)),     # Avisar a:
        normalizar_telefono_grex(getattr(cand, 'contacto_emergencia_telefono', None), digitos_finales=8),  # Teléfono de Emergencia (últimos 8 dígitos)
        _texto_grex(getattr(cand, 'contacto_emergencia_parentesco', None)), # Parentesco
        "001",                                                      # Plan de Cuenta (siempre 001, como texto para conservar ceros)
        1,                                                          # subase_E (siempre 1)
    ]


def agregar_hoja_carga_masiva_grex(wb, candidatos, asignaciones_por_candidato=None, colabs_info_map=None):
    """
    Crea la hoja 'carga masiva GREX' en el Workbook con la estructura y validaciones correspondientes.
    Optimizado para alto rendimiento: utiliza append() y precarga masiva en memoria.
    """
    ws = wb.create_sheet(title="carga masiva GREX")
    ws.views.sheetView[0].showGridLines = True

    # Estilos oficiales Nimbus ERP
    navy_dark = '001E3D'
    font_header = Font(name='Segoe UI', size=10, bold=True, color='FFFFFF')
    fill_header = PatternFill(start_color=navy_dark, end_color=navy_dark, fill_type='solid')
    thin_border = Border(
        left=Side(border_style='thin', color='E2E8F0'),
        right=Side(border_style='thin', color='E2E8F0'),
        top=Side(border_style='thin', color='E2E8F0'),
        bottom=Side(border_style='thin', color='E2E8F0')
    )

    # Fila 1: Encabezados GREX
    ws.append(HEADERS_GREX)
    for col_idx in range(1, len(HEADERS_GREX) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin_border
    ws.row_dimensions[1].height = 24

    # Precarga masiva en memoria de información previsional de colaboradores para evitar N+1 queries
    from apps.administracion_finanzas.rrhh.rut import limpiar_rut
    if colabs_info_map is None:
        colabs_info_map = {}
        try:
            from apps.administracion_finanzas.rrhh.models import Colaborador
            for col in Colaborador.objects.all().only('rut', 'es_pensionado', 'tipo_pension', 'afp'):
                lr = limpiar_rut(col.rut)
                if lr:
                    colabs_info_map[lr] = (col.es_pensionado, str(col.tipo_pension or '').strip().upper(), col.afp)
        except Exception:
            colabs_info_map = {}

    # Fila 2+: Registros de candidatos con ws.append ultra-rápido
    asignaciones_map = asignaciones_por_candidato or {}
    for cand in candidatos:
        sol_export = getattr(cand, '_solicitud_export', None) or cand.solicitud_asociada
        sol_obj = sol_export or getattr(cand, 'solicitud_origen', None)

        asignaciones = asignaciones_map.get(cand.id, [])
        asignacion = next((a for a in asignaciones if sol_obj and a.fecha == sol_obj.fecha_necesidad), None)
        asignacion = asignacion or (asignaciones[0] if asignaciones else None)

        lr = limpiar_rut(cand.rut) if getattr(cand, 'rut', None) else None
        colab_info = colabs_info_map.get(lr) if lr else None

        row_data = generar_fila_candidato_grex(cand, sol_obj, asignacion=asignacion, colab_info=colab_info)
        ws.append(row_data)

    # Autoajuste de ancho de columnas muestreando primeras filas (ultra rápido)
    for col_idx, header in enumerate(HEADERS_GREX, 1):
        col_letter = get_column_letter(col_idx)
        max_len = len(str(header or ''))
        for r in range(1, min(ws.max_row + 1, 52)):
            val = ws.cell(row=r, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 10), 35)

    return ws
