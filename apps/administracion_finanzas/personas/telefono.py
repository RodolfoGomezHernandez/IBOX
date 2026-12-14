import re

# Chile: WhatsApp siempre usa celular. Formato final: '56' + '9' + 8 dígitos
# (11 dígitos en total, sin '+', sin espacios).
CELULAR_CHILE_REGEX = re.compile(r'^569\d{8}$')


def limpiar_telefono(telefono_raw):
    """Extrae solo los dígitos de un texto, sin normalizar longitud ni prefijo."""
    if telefono_raw is None:
        return ''
    texto = str(telefono_raw).strip()
    if texto.endswith('.0'):
        texto = texto[:-2]
    return re.sub(r'\D', '', texto)


def normalizar_telefono_chile(telefono_raw):
    """
    Normaliza un teléfono chileno al formato usado para WhatsApp: '56XXXXXXXXX'.

    Tolera espacios, guiones, '+', un '0' de larga distancia inicial y texto
    mezclado (ej. 'CEL 9 1234 / WSP 9 5678'), en cuyo caso prioriza el número
    marcado como WhatsApp/WSP.

    Retorna '' si no logra determinar un único celular chileno válido de 9
    dígitos: se prefiere devolver vacío antes que adivinar y contactar al
    número equivocado.
    """
    if not telefono_raw:
        return ''

    texto = str(telefono_raw).strip().upper()
    if not texto or texto == 'NONE':
        return ''

    # Si el texto trae varios números mezclados, priorizar el marcado como WhatsApp.
    partes = re.split(r'[/,]|\bY\b', texto)
    if len(partes) > 1:
        con_wsp = [p for p in partes if 'WSP' in p or 'WHATSAPP' in p]
        texto = con_wsp[0] if con_wsp else partes[0]

    digitos = limpiar_telefono(texto)
    if not digitos:
        return ''

    # Manejar prefijo internacional con cero: '5609XXXXXXXX' -> '569XXXXXXXX'
    if digitos.startswith('560'):
        digitos = '56' + digitos[3:]

    # Quitar un '0' de larga distancia inicial (ej. '09XXXXXXXX')
    if digitos.startswith('0'):
        digitos = digitos[1:]

    # Falta el código de país: '9XXXXXXXX' (9 dígitos) -> anteponer '56'
    if len(digitos) == 9 and digitos.startswith('9'):
        digitos = '56' + digitos

    return digitos if CELULAR_CHILE_REGEX.match(digitos) else ''


def es_telefono_valido(telefono_raw):
    return bool(normalizar_telefono_chile(telefono_raw))


def buscar_duplicado_telefono(telefono_raw, excluir_rut=None):
    """
    Busca si un número de teléfono ya se encuentra registrado en el sistema
    para otra persona diferente (según su RUT).

    Verifica de manera exhaustiva en:
    1. Base General de Postulantes y Candidatos (Candidato).
    2. Colaboradores de Dotación (activos e históricos).
    3. Trabajadores Contratistas de Servicios Externos.

    Argumentos:
        telefono_raw: Teléfono ingresado en cualquier formato.
        excluir_rut: RUT de la persona actual para excluir sus propios registros
                     y permitir actualizaciones legítimas de datos personales.

    Retorna:
        dict con {'existe': True, 'tipo': ..., 'rut': ..., 'nombre': ..., 'estado': ..., 'origen': ...}
        o None si el teléfono no está duplicado.
    """
    if not telefono_raw:
        return None

    tel_norm = normalizar_telefono_chile(telefono_raw)
    tel_limpio = limpiar_telefono(telefono_raw)
    if not tel_limpio or len(tel_limpio) < 8:
        return None

    # En Chile, el número de celular consta de 9 dígitos (9XXXXXXXX).
    # Se obtienen las variantes representativas para búsqueda rápida y precisa.
    ultimos_9 = tel_norm[-9:] if tel_norm else (tel_limpio[-9:] if len(tel_limpio) >= 9 else '9' + tel_limpio[-8:])
    variantes = [
        ultimos_9,
        f'56{ultimos_9}',
        f'+56{ultimos_9}',
        f'0{ultimos_9}',
        f'+56 9 {ultimos_9[1:5]} {ultimos_9[5:]}',
    ]

    from django.db.models import Q
    from core.crypto import blind_index_telefono

    tel_hash = blind_index_telefono(ultimos_9)
    q_tel = Q(telefono__endswith=ultimos_9) | Q(telefono__in=variantes)
    q_tel_hash = (Q(telefono_hash=tel_hash) | q_tel) if tel_hash else q_tel

    ruts_excluir = set()
    if excluir_rut:
        from apps.administracion_finanzas.rrhh.rut import rut_variantes, limpiar_rut
        rut_str = str(excluir_rut).strip().upper()
        ruts_excluir.update(rut_variantes(rut_str))
        ruts_excluir.add(limpiar_rut(rut_str))
        ruts_excluir.add(rut_str)

    # 1. Base General de Candidatos / Postulantes
    from apps.administracion_finanzas.personas.models import Candidato
    qs_cand = Candidato.objects.filter(q_tel_hash).exclude(estado_ficha='ANONIMIZADO')
    if ruts_excluir:
        qs_cand = qs_cand.exclude(rut__in=ruts_excluir)
    cand_match = qs_cand.order_by('-fecha_postulacion', '-id').first()
    if cand_match:
        nom = cand_match.nombre_completo or f"{cand_match.nombres or ''} {cand_match.primer_apellido or ''}".strip()
        return {
            'existe': True,
            'tipo': 'Candidato',
            'rut': cand_match.rut,
            'nombre': nom or 'Sin nombre registrado',
            'estado': cand_match.estado_ficha_label,
            'origen': 'Base de Postulantes',
            'ficha_id': cand_match.id,
        }

    # 2. Colaboradores de Dotación
    from apps.administracion_finanzas.rrhh.models import Colaborador
    qs_colab = Colaborador.objects.filter(q_tel_hash)
    if ruts_excluir:
        qs_colab = qs_colab.exclude(rut__in=ruts_excluir)
    colab_match = qs_colab.first()
    if colab_match:
        nom = colab_match.nombre_completo or f"{colab_match.nombres} {colab_match.apellido_paterno}".strip()
        estado_label = colab_match.get_estado_display() if hasattr(colab_match, 'get_estado_display') else str(colab_match.estado)
        return {
            'existe': True,
            'tipo': 'Colaborador',
            'rut': colab_match.rut,
            'nombre': nom or 'Colaborador de Dotación',
            'estado': estado_label,
            'origen': 'Dotación Activa' if colab_match.estado == Colaborador.Estado.VIGENTE else 'Dotación Histórica',
            'ficha_id': colab_match.pk,
        }

    # 3. Trabajadores Contratistas
    try:
        from servicios_externos.models import TrabajadorContratista
        qs_tc = TrabajadorContratista.objects.filter(q_tel)
        if ruts_excluir:
            qs_tc = qs_tc.exclude(rut__in=ruts_excluir)
        tc_match = qs_tc.select_related('empresa').first()
        if tc_match:
            nom_empresa = tc_match.empresa.razon_social if tc_match.empresa else 'Empresa Externa'
            estado_tc = tc_match.get_estado_display() if hasattr(tc_match, 'get_estado_display') else str(tc_match.estado)
            return {
                'existe': True,
                'tipo': 'Contratista',
                'rut': tc_match.rut,
                'nombre': tc_match.nombre_completo,
                'estado': estado_tc,
                'origen': f'Contratista ({nom_empresa})',
                'ficha_id': tc_match.id,
            }
    except Exception:
        pass

    return None
