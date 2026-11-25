"""
Módulo de generación de PDF: Ficha para Contratación.
Reproduce fielmente el formato oficial de Nimbus ERP para fichas de contratación,
incluyendo logotipo corporativo, casillas de RUT, datos personales, escolaridad,
datos de pago, previsionales y firmas legales.
"""

import html
import os
import re
from io import BytesIO

from django.conf import settings
from django.contrib.staticfiles import finders
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.graphics.shapes import Drawing, Rect, Line, Group
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

pt = 1.0

_TURNOS_CACHE = None

def _obtener_turnos_cache():
    """Retorna los turnos del sistema cacheados en memoria para evitar N+1 queries masivas."""
    global _TURNOS_CACHE
    if _TURNOS_CACHE is None:
        try:
            from apps.administracion_finanzas.rrhh.models import Turno
            _TURNOS_CACHE = list(Turno.objects.all())
        except Exception:
            _TURNOS_CACHE = []
    return _TURNOS_CACHE


def _obtener_ruta_logo():
    """Busca la ruta del logotipo oficial corporativo en staticfiles o BASE_DIR (formato PNG compatible con ReportLab)."""
    for nombre in ('core/img/nimbus_logo.png', 'core/img/nimbus_logo_full.png'):
        ruta_encontrada = finders.find(nombre)
        if ruta_encontrada and os.path.exists(ruta_encontrada):
            return ruta_encontrada

    base_dir = getattr(settings, 'BASE_DIR', None)
    if base_dir:
        import pathlib
        bdir = pathlib.Path(base_dir)
        if bdir.name in ('nimbus_project', 'aurora_project'):
            bdir = bdir.parent
        for nombre in ('nimbus_logo.png', 'nimbus_logo_full.png'):
            candidata = os.path.join(str(bdir), 'core', 'static', 'core', 'img', nombre)
            if os.path.exists(candidata):
                return candidata

    return None


def _dibujar_checkbox(marcado=False, tamano=9):
    """Genera un dibujo vectorial de una casilla de verificación [ ] o [X]."""
    d = Drawing(tamano, tamano)
    d.add(Rect(
        0, 0, tamano, tamano,
        fillColor=colors.white,
        strokeColor=colors.HexColor('#222222'),
        strokeWidth=0.8,
        rx=1, ry=1
    ))
    if marcado:
        pad = 1.8
        d.add(Line(
            pad, pad, tamano - pad, tamano - pad,
            strokeColor=colors.HexColor('#000000'),
            strokeWidth=1.4
        ))
        d.add(Line(
            pad, tamano - pad, tamano - pad, pad,
            strokeColor=colors.HexColor('#000000'),
            strokeWidth=1.4
        ))
    return d


def _desglosar_digitos_rut(rut_str):
    """
    Desglosa el RUT en 8 dígitos corporales (alineados a la derecha) y 1 dígito verificador.
    Ejemplo: '12.345.678-9' -> ['1', '2', '3', '4', '5', '6', '7', '8'], '9'
             '9.876.543-K'  -> ['', '9', '8', '7', '6', '5', '4', '3'], 'K'
    """
    limpio = re.sub(r'[^0-9kK]', '', str(rut_str or ''))
    if len(limpio) >= 2:
        dv = limpio[-1].upper()
        cuerpo = limpio[:-1]
        if len(cuerpo) < 8:
            digitos = [''] * (8 - len(cuerpo)) + list(cuerpo)
        else:
            digitos = list(cuerpo[:8])
        return digitos, dv
    return [''] * 8, ''


def _crear_tabla_casillas_rut(rut_str):
    """
    Crea la tabla visual de casillas de RUT:
    RUT [ ][ ] . [ ][ ][ ] . [ ][ ][ ] - [ ]
    """
    digitos, dv = _desglosar_digitos_rut(rut_str)

    label_style = ParagraphStyle(
        'RutLabel',
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=10,
        alignment=2,
        textColor=colors.HexColor('#111111')
    )
    digito_style = ParagraphStyle(
        'RutDigito',
        fontName='Helvetica-Bold',
        fontSize=10.0,
        leading=12.0,
        alignment=1,
        textColor=colors.HexColor('#000000')
    )
    separador_style = ParagraphStyle(
        'RutSep',
        fontName='Helvetica-Bold',
        fontSize=10.0,
        leading=12.0,
        alignment=1,
        textColor=colors.HexColor('#222222')
    )

    fila_datos = [
        Paragraph("RUT", label_style),
        Paragraph(digitos[0], digito_style),
        Paragraph(digitos[1], digito_style),
        Paragraph(".", separador_style),
        Paragraph(digitos[2], digito_style),
        Paragraph(digitos[3], digito_style),
        Paragraph(digitos[4], digito_style),
        Paragraph(".", separador_style),
        Paragraph(digitos[5], digito_style),
        Paragraph(digitos[6], digito_style),
        Paragraph(digitos[7], digito_style),
        Paragraph("-", separador_style),
        Paragraph(dv, digito_style),
    ]

    col_w_box = 13.0 * pt
    col_w_sep = 5.0 * pt
    col_w_lbl = 28.0 * pt

    col_widths = [
        col_w_lbl,
        col_w_box, col_w_box,
        col_w_sep,
        col_w_box, col_w_box, col_w_box,
        col_w_sep,
        col_w_box, col_w_box, col_w_box,
        col_w_sep,
        col_w_box
    ]

    t = Table([fila_datos], colWidths=col_widths, rowHeights=[17.0 * pt])

    indices_cajas = [1, 2, 4, 5, 6, 8, 9, 10, 12]
    estilos = [
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]
    for idx in indices_cajas:
        estilos.append(('BOX', (idx, 0), (idx, 0), 0.8, colors.HexColor('#222222')))
        estilos.append(('BACKGROUND', (idx, 0), (idx, 0), colors.white))

    t.setStyle(TableStyle(estilos))
    return t


def _resolver_horario_citacion(candidato, asignacion=None):
    """
    Resuelve el horario de citación para la ficha de contratación.
    Prioriza la configuración del turno en la faena (entrada_teórica del modelo Turno),
    tal como está configurado en el catálogo operativo de la planta.
    Si no existe o no tiene hora definida, recurre al horario de la asignación de charla
    o a la configuración de reclutamiento de la solicitud asociada.
    """
    hora_str = ''

    # 1. Resolver la solicitud o cargo asociado
    sol = getattr(candidato, 'solicitud_asociada', None) or getattr(candidato, 'solicitud_origen', None)
    if not sol and asignacion and getattr(asignacion, 'solicitud', None):
        sol = asignacion.solicitud

    if not sol and getattr(candidato, 'rut', None):
        try:
            from apps.administracion_finanzas.personas.models import Candidato
            cand_db = Candidato.objects.filter(rut=candidato.rut).select_related('solicitud_asociada', 'solicitud_origen').first()
            if cand_db:
                sol = cand_db.solicitud_asociada or cand_db.solicitud_origen
        except Exception:
            pass

    # 2. Nombre del turno configurado en la solicitud o en el candidato/colaborador
    turno_nombre = None
    if sol and getattr(sol, 'turno', None):
        turno_nombre = sol.turno
    if not turno_nombre and getattr(candidato, 'turno', None):
        turno_nombre = candidato.turno

    # 3. Consultar la configuración del turno en la faena (entrada_teorica del modelo Turno en caché)
    if turno_nombre:
        try:
            from apps.administracion_finanzas.rrhh.models import normalizar_texto_match
            norm = normalizar_texto_match(str(turno_nombre))
            turnos = _obtener_turnos_cache()
            turno_obj = None
            if norm:
                for t in turnos:
                    if getattr(t, 'nombre_normalizado', None) == norm and getattr(t, 'activo', True):
                        turno_obj = t
                        break
                if not turno_obj:
                    for t in turnos:
                        if getattr(t, 'nombre_normalizado', None) == norm:
                            turno_obj = t
                            break
            if not turno_obj:
                tn_strip = str(turno_nombre).strip().lower()
                for t in turnos:
                    if str(t.nombre_turno or '').strip().lower() == tn_strip and getattr(t, 'activo', True):
                        turno_obj = t
                        break
                if not turno_obj:
                    for t in turnos:
                        if str(t.nombre_turno or '').strip().lower() == tn_strip:
                            turno_obj = t
                            break

            if turno_obj and getattr(turno_obj, 'entrada_teorica', None):
                hora_str = turno_obj.entrada_teorica.strftime('%H:%M')
        except Exception:
            pass

        # Si el turno es una cadena con horario explícito (ej: "08:00 A 17:00")
        if not hora_str:
            try:
                from apps.administracion_finanzas.personas.validaciones import normalizar_hora_citacion
                norm_h = normalizar_hora_citacion(str(turno_nombre))
                if norm_h and norm_h != str(turno_nombre):
                    hora_str = norm_h
            except Exception:
                pass

    # 4. Fallback: Horario de la asignación de charla
    if not hora_str and asignacion and getattr(asignacion, 'hora', None):
        try:
            from apps.administracion_finanzas.personas.validaciones import normalizar_hora_citacion
            hora_str = normalizar_hora_citacion(asignacion.hora)
        except Exception:
            hora_str = str(asignacion.hora).strip()

    # 5. Fallback: Horario en la configuración de la solicitud
    if not hora_str and sol:
        try:
            from apps.administracion_finanzas.personas.servicios import obtener_configuracion
            from apps.administracion_finanzas.personas.validaciones import normalizar_hora_citacion
            cfg = obtener_configuracion(sol)
            if cfg and getattr(cfg, 'hora_citacion', None):
                hora_str = normalizar_hora_citacion(cfg.hora_citacion)
        except Exception:
            pass

    return hora_str


def _resolver_datos_candidato(candidato):
    """
    Prepara y normaliza los datos del candidato para el formulario.
    Si faltan escolaridad o título profesional, intenta consultar si existe un
    registro histórico correspondiente en Dotación (Colaborador).
    """
    nombres = candidato.nombres or ''
    p_apellido = candidato.primer_apellido or ''
    s_apellido = candidato.segundo_apellido or ''

    if not p_apellido and candidato.nombre_completo:
        partes = candidato.nombre_completo.strip().split()
        if len(partes) == 1:
            nombres = partes[0]
        elif len(partes) == 2:
            nombres = partes[0]
            p_apellido = partes[1]
        elif len(partes) == 3:
            nombres = partes[0]
            p_apellido = partes[1]
            s_apellido = partes[2]
        elif len(partes) >= 4:
            nombres = " ".join(partes[:-2])
            p_apellido = partes[-2]
            s_apellido = partes[-1]

    fecha_nac_str = ""
    if candidato.fecha_nacimiento:
        fecha_nac_str = candidato.fecha_nacimiento.strftime('%d / %m / %Y')

    sexo_val = str(candidato.sexo or '').upper()
    es_masculino = (sexo_val == 'MASCULINO')
    es_femenino = (sexo_val == 'FEMENINO')

    estado_civil_display = candidato.get_estado_civil_display() if hasattr(candidato, 'get_estado_civil_display') else (candidato.estado_civil or '')

    dir_partes = []
    if getattr(candidato, 'direccion', None):
        dir_partes.append(str(candidato.direccion).strip())
    if getattr(candidato, 'numero', None):
        dir_partes.append(str(candidato.numero).strip())
    direccion_str = " ".join(dir_partes)
    comuna_str = getattr(candidato, 'comuna', '') or ''

    emergencia_nom = getattr(candidato, 'contacto_emergencia_nombre', '') or ''
    if getattr(candidato, 'contacto_emergencia_parentesco', None):
        emergencia_nom += f" ({candidato.contacto_emergencia_parentesco})"
    emergencia_tel = getattr(candidato, 'contacto_emergencia_telefono', '') or ''

    escolaridad = getattr(candidato, 'escolaridad', '') or ''
    titulo_profesional = getattr(candidato, 'titulo_profesional', '') or ''

    if not escolaridad or not titulo_profesional:
        try:
            from apps.administracion_finanzas.rrhh.models import Colaborador
            from apps.administracion_finanzas.personas.models import Candidato
            if isinstance(candidato, Colaborador):
                cand = Candidato.objects.filter(rut=candidato.rut).first()
                if cand:
                    if not escolaridad and cand.escolaridad:
                        escolaridad = cand.escolaridad
                    if not titulo_profesional and cand.titulo_profesional:
                        titulo_profesional = cand.titulo_profesional
            else:
                colab = getattr(candidato, '_colab_obj', None)
                if colab is None and not hasattr(candidato, '_colab_obj'):
                    colab = Colaborador.objects.filter(rut=candidato.rut).first()
                    candidato._colab_obj = colab
                if colab:
                    if not escolaridad and colab.escolaridad:
                        escolaridad = colab.escolaridad
                    if not titulo_profesional and colab.titulo_profesional:
                        titulo_profesional = colab.titulo_profesional
        except Exception:
            pass

    esc_upper = str(escolaridad).upper().replace('Á', 'A').replace('É', 'E').replace('Í', 'I').replace('Ó', 'O').replace('Ú', 'U')

    tipo_cuenta = str(getattr(candidato, 'tipo_cuenta', '') or '').upper()
    if tipo_cuenta in ('NONE', 'NULL', ''):
        tipo_cuenta = ''
    banco = candidato.get_banco_display() if hasattr(candidato, 'get_banco_display') else (getattr(candidato, 'banco', '') or '')
    if str(banco).upper() in ('NONE', 'NULL', ''):
        banco = ''
    nro_cuenta = getattr(candidato, 'numero_cuenta', '') or ''
    if str(nro_cuenta).upper() in ('NONE', 'NULL', ''):
        nro_cuenta = ''

    es_servipag = str(getattr(candidato, 'banco', '') or '').upper() == 'SERVIPAG'
    if es_servipag:
        # Pago presencial: sin banco, tipo ni número de cuenta en la ficha
        banco = ''
        tipo_cuenta = ''
        nro_cuenta = ''
    es_cuenta_rut = ('CUENTA RUT' in tipo_cuenta or tipo_cuenta == 'RUT' or tipo_cuenta == 'VISTA_RUT' or ('RUT' in tipo_cuenta and 'VISTA' not in tipo_cuenta))
    es_deposito = bool((tipo_cuenta or banco or nro_cuenta) and not es_cuenta_rut)

    es_pensionado = bool(getattr(candidato, 'es_pensionado', False) or (str(getattr(candidato, 'tipo_pension', 'NO')).upper() not in ('NO', 'NONE', '')))
    afp_val = candidato.get_afp_display() if hasattr(candidato, 'get_afp_display') else (getattr(candidato, 'afp', '') or '')
    if str(afp_val).upper() in ('NONE', 'NULL', ''):
        afp_val = ''

    cotiza_afp_si = bool(afp_val and not es_pensionado)
    cotiza_afp_no = bool(not afp_val and not es_pensionado)
    cotiza_afp_pensionado = es_pensionado

    sistema_prevision_afp = bool(afp_val or not es_pensionado)
    sistema_prevision_antiguo = False

    prev_salud = str(getattr(candidato, 'prevision_salud', None) or getattr(candidato, 'sistema_salud', None) or '').upper()
    es_fonasa = ('FONASA' in prev_salud)
    es_isapre = ('ISAPRE' in prev_salud)
    isapre_nombre = candidato.get_isapre_display() if hasattr(candidato, 'get_isapre_display') else (getattr(candidato, 'isapre', '') or '')
    if str(isapre_nombre).upper() in ('NONE', 'NULL', ''):
        isapre_nombre = ''

    tiene_disc = bool(getattr(candidato, 'tiene_discapacidad', False) or (str(getattr(candidato, 'tipo_discapacidad', 'NO')).upper() not in ('NO', 'NONE', '')))

    tipo_pens = str(getattr(candidato, 'tipo_pension', '')).upper()
    tipo_disc_str = str(getattr(candidato, 'tipo_discapacidad', '')).upper()
    recibe_invalidez = ('INVALIDEZ' in tipo_pens or 'INVALIDEZ' in tipo_disc_str)

    # Resolución de nombre completo consolidado
    nom_completo = getattr(candidato, 'nombre_completo', '') or f"{nombres} {p_apellido} {s_apellido}".strip()
    if not nom_completo:
        nom_completo = f"{nombres} {p_apellido}".strip()

    # Resolución de datos operativos (área, sección, cargo)
    cargo_val = getattr(candidato, 'cargo', '') or ''
    area_val = getattr(candidato, 'area', '') or ''
    seccion_val = getattr(candidato, 'seccion', '') or ''
    if getattr(candidato, 'solicitud_asociada', None):
        sol = candidato.solicitud_asociada
        if not cargo_val and getattr(sol, 'cargo', None):
            cargo_val = sol.cargo
        if not area_val and getattr(sol, 'area', None):
            area_val = sol.area
        if not seccion_val and getattr(sol, 'seccion', None):
            seccion_val = sol.seccion

    # Cálculo de edad
    edad_num = getattr(candidato, 'edad', None)
    if edad_num is None and getattr(candidato, 'fecha_nacimiento', None):
        from datetime import date
        today = date.today()
        fn = candidato.fecha_nacimiento
        edad_num = today.year - fn.year - ((today.month, today.day) < (fn.month, fn.day))
    edad_str = f"{edad_num} AÑOS" if edad_num is not None else ""

    # Responsable de la charla / inducción
    responsable_charla_nom = ""
    resp_obj = getattr(candidato, 'responsable_charla_efectivo', None)
    if resp_obj:
        responsable_charla_nom = resp_obj.nombre
    elif getattr(candidato, 'solicitud_asociada', None) and getattr(candidato.solicitud_asociada, 'responsable_charla', None):
        responsable_charla_nom = candidato.solicitud_asociada.responsable_charla.nombre
    elif isinstance(candidato, Candidato):
        if candidato.responsable_charla_efectivo:
            responsable_charla_nom = candidato.responsable_charla_efectivo.nombre
    else:
        try:
            from apps.administracion_finanzas.personas.models import Candidato
            cand_rel = Candidato.objects.filter(rut=candidato.rut).first()
            if cand_rel and cand_rel.responsable_charla_efectivo:
                responsable_charla_nom = cand_rel.responsable_charla_efectivo.nombre
        except Exception:
            pass

    # Resolución de fecha de ingreso requerida / fecha de ingreso
    fecha_ingreso_dt = None
    if getattr(candidato, 'solicitud_asociada', None) and getattr(candidato.solicitud_asociada, 'fecha_necesidad', None):
        fecha_ingreso_dt = candidato.solicitud_asociada.fecha_necesidad
    elif getattr(candidato, 'solicitud_origen', None) and getattr(candidato.solicitud_origen, 'fecha_necesidad', None):
        fecha_ingreso_dt = candidato.solicitud_origen.fecha_necesidad
    elif getattr(candidato, 'fecha_ingreso', None):
        fecha_ingreso_dt = candidato.fecha_ingreso

    if not fecha_ingreso_dt and getattr(candidato, 'rut', None):
        try:
            from apps.administracion_finanzas.rrhh.models import Colaborador
            from apps.administracion_finanzas.personas.models import Candidato, FotoSolicitud
            if isinstance(candidato, Colaborador):
                cand_db = Candidato.objects.filter(rut=candidato.rut).first()
                if cand_db:
                    if cand_db.solicitud_asociada and cand_db.solicitud_asociada.fecha_necesidad:
                        fecha_ingreso_dt = cand_db.solicitud_asociada.fecha_necesidad
                    elif cand_db.solicitud_origen and cand_db.solicitud_origen.fecha_necesidad:
                        fecha_ingreso_dt = cand_db.solicitud_origen.fecha_necesidad
                if not fecha_ingreso_dt:
                    foto_sol = FotoSolicitud.objects.filter(rut=candidato.rut).select_related('solicitud').first()
                    if foto_sol and foto_sol.solicitud and foto_sol.solicitud.fecha_necesidad:
                        fecha_ingreso_dt = foto_sol.solicitud.fecha_necesidad
            else:
                colab_db = Colaborador.objects.filter(rut=candidato.rut).first()
                if colab_db and colab_db.fecha_ingreso:
                    fecha_ingreso_dt = colab_db.fecha_ingreso
                if not fecha_ingreso_dt:
                    foto_sol = FotoSolicitud.objects.filter(rut=candidato.rut).select_related('solicitud').first()
                    if foto_sol and foto_sol.solicitud and foto_sol.solicitud.fecha_necesidad:
                        fecha_ingreso_dt = foto_sol.solicitud.fecha_necesidad
        except Exception:
            pass

    from django.utils import timezone
    if fecha_ingreso_dt:
        if hasattr(fecha_ingreso_dt, 'strftime'):
            fecha_ingreso_formateada = fecha_ingreso_dt.strftime('%d / %m / %Y')
        else:
            fecha_ingreso_formateada = str(fecha_ingreso_dt)
    else:
        fecha_ingreso_formateada = timezone.localtime(timezone.now()).strftime('%d / %m / %Y')

    fecha_emision = fecha_ingreso_formateada

    # Charla y silla de inducción (solo candidatos que confirmaron citación;
    # los colaboradores rescatados desde Dotación no tienen asignación).
    asignacion = getattr(candidato, '_asignacion_charla', None)
    if not asignacion and not hasattr(candidato, '_asignacion_charla') and getattr(candidato, 'rut', None):
        try:
            from apps.administracion_finanzas.personas.models import AsignacionCharla
            c_id = getattr(candidato, 'id', None)
            c_rut = getattr(candidato, 'rut', None)
            if c_id:
                asignacion = AsignacionCharla.objects.filter(candidato_id=c_id).order_by('-fecha').first()
            elif c_rut:
                asignacion = AsignacionCharla.objects.filter(candidato__rut=c_rut).order_by('-fecha').first()
        except Exception:
            asignacion = None

    hora_citacion = _resolver_horario_citacion(candidato, asignacion)

    return {
        'charla': asignacion.numero_charla if asignacion else None,
        'silla': asignacion.numero_silla if asignacion else None,
        'hora_charla': asignacion.hora if asignacion else '',
        'hora_citacion': hora_citacion,
        'fecha_charla': asignacion.fecha.strftime('%d/%m/%Y') if asignacion else '',
        'rut': candidato.rut or '',
        'nombres': str(nombres or '').upper(),
        'primer_apellido': str(p_apellido or '').upper(),
        'segundo_apellido': str(s_apellido or '').upper(),
        'nombre_completo': str(nom_completo or '').upper(),
        'cargo': str(cargo_val or '').upper(),
        'area': str(area_val or '').upper(),
        'seccion': str(seccion_val or '').upper(),
        'edad_str': edad_str,
        'responsable_charla_nom': str(responsable_charla_nom or '').upper(),
        'fecha_ingreso': fecha_ingreso_formateada,
        'fecha_emision': fecha_emision,
        'fecha_nacimiento': fecha_nac_str,
        'es_masculino': es_masculino,
        'es_femenino': es_femenino,
        'estado_civil': str(estado_civil_display or '').upper(),
        'telefono': candidato.telefono or '',
        'email': candidato.email or '',
        'nacionalidad': str(candidato.nacionalidad or 'CHILENA').upper(),
        'direccion': str(direccion_str or '').upper(),
        'comuna': str(comuna_str or '').upper(),
        'emergencia_nombre': str(emergencia_nom or '').upper(),
        'emergencia_telefono': emergencia_tel,
        'escolaridad_raw': esc_upper,
        'titulo_profesional': str(titulo_profesional or '').upper(),
        'es_servipag': es_servipag,
        'es_deposito': es_deposito,
        'es_cuenta_rut': es_cuenta_rut,
        'banco': str(banco or '').upper(),
        'tipo_cuenta': str(candidato.get_tipo_cuenta_display() if hasattr(candidato, 'get_tipo_cuenta_display') else tipo_cuenta).upper(),
        'nro_cuenta': nro_cuenta,
        'cotiza_afp_si': cotiza_afp_si,
        'cotiza_afp_no': cotiza_afp_no,
        'cotiza_afp_pensionado': cotiza_afp_pensionado,
        'sistema_prevision_afp': sistema_prevision_afp,
        'sistema_prevision_antiguo': sistema_prevision_antiguo,
        'afp_nombre': str(afp_val or '').upper(),
        'es_fonasa': es_fonasa,
        'es_isapre': es_isapre,
        'isapre_nombre': str(isapre_nombre or '').upper(),
        'tiene_discapacidad': tiene_disc,
        'recibe_invalidez': recibe_invalidez,
    }


def _crear_campo_con_caja(label_texto, valor_texto, ancho_total, alto_caja=23.0 * pt):
    """
    Crea un bloque compuesto por:
    1. Etiqueta superior en texto legible y nítido.
    2. Caja rectangular con borde nítido conteniendo el valor o vacía.
    """
    style_lbl = ParagraphStyle(
        f'Lbl_{label_texto[:6]}',
        fontName='Helvetica-Bold',
        fontSize=8.8,
        leading=10.2,
        textColor=colors.HexColor('#222222')
    )
    style_val = ParagraphStyle(
        f'Val_{label_texto[:6]}',
        fontName='Helvetica-Bold',
        fontSize=9.5,
        leading=11.5,
        textColor=colors.HexColor('#000000')
    )

    p_lbl = Paragraph(label_texto, style_lbl)
    p_val = Paragraph(valor_texto if valor_texto else "&nbsp;", style_val)

    t_box = Table([[p_val]], colWidths=[ancho_total], rowHeights=[alto_caja])
    t_box.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
    ]))

    t_todo = Table([[p_lbl], [t_box]], colWidths=[ancho_total], rowHeights=[11.0 * pt, alto_caja])
    t_todo.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    return t_todo


def _construir_pagina_ficha(d, logo_path):
    """
    Construye la lista de Flowables de ReportLab que componen la ficha completa de 1 página.
    d: Diccionario con los datos resueltos del candidato.
    logo_path: Ruta al archivo PNG del logotipo oficial.
    """
    elementos = []
    ancho_total = 560 * pt

    style_sec_titulo = ParagraphStyle(
        'SecTitulo',
        fontName='Helvetica-Bold',
        fontSize=11.0,
        leading=13.0,
        textColor=colors.HexColor('#111111'),
        spaceAfter=3 * pt,
        spaceBefore=2 * pt
    )
    style_cb_label = ParagraphStyle(
        'CBLabel',
        fontName='Helvetica',
        fontSize=8.5,
        leading=10.0,
        textColor=colors.HexColor('#222222')
    )

    # =========================================================================
    # 1. ENCABEZADO: TÍTULO, LOGO Y RUT
    # =========================================================================
    tabla_rut = _crear_tabla_casillas_rut(d['rut'])

    titulo_p = Paragraph(
        "<b>FICHA PARA CONTRATACIÓN</b>",
        ParagraphStyle(
            'DocTitle',
            fontName='Helvetica-Bold',
            fontSize=17.5,
            leading=20,
            textColor=colors.HexColor('#111111')
        )
    )

    if logo_path and os.path.exists(logo_path):
        logo_img = Image(logo_path, width=130 * pt, height=36 * pt, kind='proportional')
        logo_img.hAlign = 'RIGHT'
        der_elementos = [logo_img, Spacer(1, 3 * pt), tabla_rut]
    else:
        der_elementos = [
            Paragraph("<b>NIMBUS ERP</b>", ParagraphStyle('AltLogo', fontName='Helvetica-Bold', fontSize=14, alignment=2)),
            Spacer(1, 3 * pt),
            tabla_rut
        ]

    # Charla y silla en la esquina superior: permite ordenar la pila de fichas.
    if d.get('charla'):
        hora_cit = d.get('hora_citacion') or d.get('hora_charla') or ''
        hora_badge = ""
        if hora_cit:
            texto_hora = f"{hora_cit} hrs" if not any(k in str(hora_cit).lower() for k in ('hrs', 'horas', 'am', 'pm')) else str(hora_cit)
            hora_badge = f" <font size='8' color='#CBD5E1'>· {html.escape(texto_hora)}</font>"
        sub_fecha = d.get('fecha_charla') or ''
        sub_linea = f"<br/><font size='7' color='#CBD5E1'>{html.escape(sub_fecha)}</font>" if sub_fecha else ""

        insignia = Table(
            [[Paragraph(
                f"<font color='#FF5500'><b>CHARLA {d['charla']} · SILLA {d['silla']}</b></font>{hora_badge}"
                f"{sub_linea}",
                ParagraphStyle('InsigniaCharla', fontName='Helvetica-Bold', fontSize=10.5, leading=12,
                               alignment=2, textColor=colors.white),
            )]],
            colWidths=[180 * pt],
        )
        insignia.hAlign = 'RIGHT'
        insignia.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#001E3D')),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        der_elementos = [insignia, Spacer(1, 3 * pt)] + der_elementos

    header_table = Table(
        [[titulo_p, der_elementos]],
        colWidths=[320 * pt, 240 * pt]
    )
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(header_table)
    elementos.append(Spacer(1, 4 * pt))

    # =========================================================================
    # 2. DATOS PERSONALES
    # =========================================================================
    elementos.append(Paragraph("<b>DATOS PERSONALES</b>", style_sec_titulo))

    # Fila 1: NOMBRES | APELLIDO PATERNO | APELLIDO MATERNO
    c_nombres = _crear_campo_con_caja("NOMBRES", d['nombres'], 182 * pt)
    c_p_ap = _crear_campo_con_caja("APELLIDO PATERNO", d['primer_apellido'], 182 * pt)
    c_s_ap = _crear_campo_con_caja("APELLIDO MATERNO", d['segundo_apellido'], 182 * pt)

    t_f1 = Table([[c_nombres, "", c_p_ap, "", c_s_ap]], colWidths=[182 * pt, 7 * pt, 182 * pt, 7 * pt, 182 * pt])
    t_f1.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_f1)
    elementos.append(Spacer(1, 3.5 * pt))

    # Fila 2: FECHA DE NACIMIENTO | GENERO | ESTADO CIVIL
    val_f_nac = d['fecha_nacimiento'] if d['fecha_nacimiento'] else "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;/&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;/&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;"
    c_fnac = _crear_campo_con_caja("FECHA DE NACIMIENTO", val_f_nac, 150 * pt)

    # Bloque Género: Label arriba, caja con MASCULINO [ ]  FEMENINO [ ] (con ancho amplio para que no se corte)
    cb_masc = _dibujar_checkbox(d['es_masculino'], tamano=9.5)
    cb_fem = _dibujar_checkbox(d['es_femenino'], tamano=9.5)
    t_genero_inner = Table([
        [
            Paragraph("MASCULINO", style_cb_label), cb_masc,
            Paragraph("FEMENINO", style_cb_label), cb_fem
        ]
    ], colWidths=[65 * pt, 15 * pt, 65 * pt, 15 * pt], rowHeights=[23.0 * pt])
    t_genero_inner.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 5 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    p_gen_lbl = Paragraph("GENERO", ParagraphStyle('GenLbl', fontName='Helvetica-Bold', fontSize=8.2, leading=9.5))
    c_genero = Table([[p_gen_lbl], [t_genero_inner]], colWidths=[175 * pt], rowHeights=[10.0 * pt, 23.0 * pt])
    c_genero.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    c_est_civil = _crear_campo_con_caja("ESTADO CIVIL", d['estado_civil'], 221 * pt)

    t_f2 = Table([[c_fnac, "", c_genero, "", c_est_civil]], colWidths=[150 * pt, 7 * pt, 175 * pt, 7 * pt, 221 * pt])
    t_f2.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_f2)
    elementos.append(Spacer(1, 3.5 * pt))

    # Fila 3: TELÉFONO | CORREO ELECTRÓNICO | NACIONALIDAD
    c_tel = _crear_campo_con_caja("TELÉFONO", d['telefono'], 140 * pt)
    c_email = _crear_campo_con_caja("CORREO ELECTRÓNICO", d['email'], 240 * pt)
    c_nac = _crear_campo_con_caja("NACIONALIDAD", d['nacionalidad'], 166 * pt)

    t_f3 = Table([[c_tel, "", c_email, "", c_nac]], colWidths=[140 * pt, 7 * pt, 240 * pt, 7 * pt, 166 * pt])
    t_f3.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_f3)
    elementos.append(Spacer(1, 3.5 * pt))

    # Fila 4: DIRECCIÓN | COMUNA
    c_dir = _crear_campo_con_caja("DIRECCIÓN", d['direccion'], 375 * pt)
    c_com = _crear_campo_con_caja("COMUNA", d['comuna'], 178 * pt)

    t_f4 = Table([[c_dir, "", c_com]], colWidths=[375 * pt, 7 * pt, 178 * pt])
    t_f4.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_f4)
    elementos.append(Spacer(1, 3.5 * pt))

    # Fila 5: EN CASO DE EMERGENCIA AVISAR A | TELÉFONO EMERGENCIA
    c_em_nom = _crear_campo_con_caja("EN CASO DE EMERGENCIA AVISAR A", d['emergencia_nombre'], 375 * pt)
    c_em_tel = _crear_campo_con_caja("TELÉFONO EMERGENCIA", d['emergencia_telefono'], 178 * pt)

    t_f5 = Table([[c_em_nom, "", c_em_tel]], colWidths=[375 * pt, 7 * pt, 178 * pt])
    t_f5.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_f5)
    elementos.append(Spacer(1, 4.0 * pt))

    # Fila 6: NIVEL DE ESCOLARIDAD (Grilla 3 columnas de checkboxes)
    raw_esc = d['escolaridad_raw']
    c_b_inc = ('BASICA_INCOMPLETA' in raw_esc or ('BASICA' in raw_esc and 'INCOMPLETA' in raw_esc))
    c_b_com = ('BASICA_COMPLETA' in raw_esc or ('BASICA' in raw_esc and 'COMPLETA' in raw_esc and not c_b_inc))
    c_m_inc = ('MEDIA_INCOMPLETA' in raw_esc or ('MEDIA' in raw_esc and 'INCOMPLETA' in raw_esc))
    c_m_com = ('MEDIA_COMPLETA' in raw_esc or ('MEDIA' in raw_esc and 'COMPLETA' in raw_esc and not c_m_inc))
    c_tec = ('TECNICO' in raw_esc or 'TECNICA' in raw_esc)
    c_prof = ('PROFESIONAL' in raw_esc or 'LICENCIADO' in raw_esc or 'UNIVERSITARIA' in raw_esc)
    c_mag = ('MAGISTER' in raw_esc or 'MASTER' in raw_esc)
    c_doc = ('DOCTOR' in raw_esc)
    c_otro = ('OTRO' in raw_esc or (raw_esc and not any([c_b_inc, c_b_com, c_m_inc, c_m_com, c_tec, c_prof, c_mag, c_doc])))

    tabla_checkboxes_esc = Table([
        [
            _dibujar_checkbox(c_b_inc, tamano=9.5), Paragraph("Ed. Básica incompleta", style_cb_label),
            _dibujar_checkbox(c_m_com, tamano=9.5), Paragraph("Ed. Media completa", style_cb_label),
            _dibujar_checkbox(c_mag, tamano=9.5), Paragraph("Magíster", style_cb_label),
        ],
        [
            _dibujar_checkbox(c_b_com, tamano=9.5), Paragraph("Ed. Básica completa", style_cb_label),
            _dibujar_checkbox(c_tec, tamano=9.5), Paragraph("Técnico nivel superior", style_cb_label),
            _dibujar_checkbox(c_doc, tamano=9.5), Paragraph("Doctorado", style_cb_label),
        ],
        [
            _dibujar_checkbox(c_m_inc, tamano=9.5), Paragraph("Ed. Media incompleta", style_cb_label),
            _dibujar_checkbox(c_prof, tamano=9.5), Paragraph("Título profesional y/o licenciado", style_cb_label),
            _dibujar_checkbox(c_otro, tamano=9.5), Paragraph("Otro", style_cb_label),
        ],
    ], colWidths=[14 * pt, 134 * pt, 14 * pt, 154 * pt, 14 * pt, 125 * pt], rowHeights=[14.0 * pt, 14.0 * pt, 14.0 * pt])
    tabla_checkboxes_esc.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0.5 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0.5 * pt),
    ]))

    tabla_esc_bloque = Table([
        [
            Paragraph("NIVEL DE<br/>ESCOLARIDAD", ParagraphStyle('EscLabel', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0, textColor=colors.HexColor('#222222'))),
            tabla_checkboxes_esc
        ]
    ], colWidths=[95 * pt, 465 * pt])
    tabla_esc_bloque.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
    ]))
    elementos.append(tabla_esc_bloque)
    elementos.append(Spacer(1, 3.5 * pt))

    # Fila 7: EN CASO DE POSEER, INDICAR TÍTULO PROFESIONAL
    tit_esc = html.escape(str(d['titulo_profesional'])) if d['titulo_profesional'] else ''
    t_titulo_prof = Table([
        [
            Paragraph("EN CASO DE POSEER,<br/>INDICAR TÍTULO PROFESIONAL", ParagraphStyle('TitLabel', fontName='Helvetica-Bold', fontSize=8.2, leading=9.8, textColor=colors.HexColor('#222222'))),
            Paragraph(f"<b>{tit_esc}</b>" if tit_esc else "&nbsp;", ParagraphStyle('TitVal', fontName='Helvetica-Bold', fontSize=9.5, leading=11.5, textColor=colors.HexColor('#000000')))
        ]
    ], colWidths=[155 * pt, 405 * pt], rowHeights=[23.0 * pt])
    t_titulo_prof.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (1, 0), (1, 0), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (1, 0), (1, 0), colors.white),
        ('LEFTPADDING', (0, 0), (0, 0), 0),
        ('LEFTPADDING', (1, 0), (1, 0), 6 * pt),
        ('RIGHTPADDING', (1, 0), (1, 0), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
    ]))
    elementos.append(t_titulo_prof)
    elementos.append(Spacer(1, 5 * pt))

    # Línea divisoria de sección
    d_sep1 = Drawing(ancho_total, 2 * pt)
    d_sep1.add(Line(0, 1 * pt, ancho_total, 1 * pt, strokeColor=colors.HexColor('#222222'), strokeWidth=0.9))
    elementos.append(d_sep1)

    # =========================================================================
    # 3. DATOS DE PAGO
    # =========================================================================
    elementos.append(Paragraph("<b>DATOS DE PAGO</b>", style_sec_titulo))

    # Columna izquierda: FORMA DE PAGO
    t_forma_pago_cbs = Table([
        [
            _dibujar_checkbox(d['es_servipag'], tamano=9.5), Paragraph("Servipag", style_cb_label),
            _dibujar_checkbox(d['es_deposito'], tamano=9.5), Paragraph("Depósito", style_cb_label),
            _dibujar_checkbox(d['es_cuenta_rut'], tamano=9.5), Paragraph("Cuenta RUT", style_cb_label),
        ]
    ], colWidths=[14 * pt, 52 * pt, 14 * pt, 54 * pt, 14 * pt, 64 * pt])
    t_forma_pago_cbs.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    t_box_forma_pago = Table([
        [t_forma_pago_cbs]
    ], colWidths=[220 * pt], rowHeights=[44 * pt])
    t_box_forma_pago.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4 * pt),
    ]))

    bloque_izq_pago = [
        Paragraph("FORMA DE PAGO", ParagraphStyle('FPLbl', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)),
        Spacer(1, 2 * pt),
        t_box_forma_pago
    ]

    # Columna derecha: OTRO MEDIO DE PAGO (Diseñado con 330pt para no cortar "CUENTA CORRIENTE")
    txt_banco = d['banco'] if d['banco'] and str(d['banco']).upper() not in ('NONE', 'NULL', '') else "_______________________"
    txt_tcta = d['tipo_cuenta'] if d['tipo_cuenta'] and str(d['tipo_cuenta']).upper() not in ('NONE', 'NULL', '') else "_______________________"
    txt_ncta = d['nro_cuenta'] if d['nro_cuenta'] and str(d['nro_cuenta']).upper() not in ('NONE', 'NULL', '') else "_______________________"

    t_otro_pago_campos = Table([
        [
            Paragraph(f"Banco: <b>{txt_banco}</b>", style_cb_label),
            Paragraph(f"Tipo cuenta: <b>{txt_tcta}</b>", style_cb_label),
        ],
        [
            Paragraph(f"N° cuenta: <b>{txt_ncta}</b>", style_cb_label),
            Paragraph("", style_cb_label),
        ]
    ], colWidths=[135 * pt, 190 * pt], rowHeights=[20 * pt, 20 * pt])
    t_otro_pago_campos.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    t_box_otro_pago = Table([
        [t_otro_pago_campos]
    ], colWidths=[330 * pt], rowHeights=[44 * pt])
    t_box_otro_pago.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 2 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))

    bloque_der_pago = [
        Paragraph("OTRO MEDIO DE PAGO", ParagraphStyle('OPLbl', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)),
        Spacer(1, 2 * pt),
        t_box_otro_pago
    ]

    t_pago_seccion = Table([
        [bloque_izq_pago, "", bloque_der_pago]
    ], colWidths=[220 * pt, 10 * pt, 330 * pt])
    t_pago_seccion.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_pago_seccion)
    elementos.append(Spacer(1, 5 * pt))

    # Línea divisoria de sección
    d_sep2 = Drawing(ancho_total, 2 * pt)
    d_sep2.add(Line(0, 1 * pt, ancho_total, 1 * pt, strokeColor=colors.HexColor('#222222'), strokeWidth=0.9))
    elementos.append(d_sep2)

    # =========================================================================
    # 4. DATOS PREVISIONALES
    # =========================================================================
    elementos.append(Paragraph("<b>DATOS PREVISIONALES</b>", style_sec_titulo))

    # Fila Previsión 1: COTIZA EN AFP | SISTEMA DE PREVISIÓN | ¿CUÁL ES SU AFP?
    t_cotiza_afp = Table([
        [_dibujar_checkbox(d['cotiza_afp_si'], tamano=9.0), Paragraph("SI", style_cb_label)],
        [_dibujar_checkbox(d['cotiza_afp_no'], tamano=9.0), Paragraph("NO", style_cb_label)],
        [_dibujar_checkbox(d['cotiza_afp_pensionado'], tamano=9.0), Paragraph("PENSIONADO", style_cb_label)],
    ], colWidths=[14 * pt, 80 * pt], rowHeights=[13.0 * pt, 13.0 * pt, 13.0 * pt])
    t_cotiza_afp.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    t_sistema_prev = Table([
        [_dibujar_checkbox(d['sistema_prevision_afp'], tamano=9.0), Paragraph("AFP", style_cb_label)],
        [_dibujar_checkbox(d['sistema_prevision_antiguo'], tamano=9.0), Paragraph("SISTEMA ANTIGUO", style_cb_label)],
    ], colWidths=[14 * pt, 125 * pt], rowHeights=[15.0 * pt, 15.0 * pt])
    t_sistema_prev.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    afp_texto = d['afp_nombre'] if d['afp_nombre'] else ""
    p_afp = Paragraph(f"<b>{afp_texto}</b>" if afp_texto else "<font color='#999999'>_____________________________________</font>", ParagraphStyle(
        'AfpVal', fontName='Helvetica-Bold', fontSize=10.5, leading=12.5, alignment=1, textColor=colors.HexColor('#000000')
    ))

    t_fila_prev1 = Table([
        [
            [Paragraph("COTIZA EN AFP", ParagraphStyle('PLbl1', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)), Spacer(1, 2 * pt), t_cotiza_afp],
            "",
            [Paragraph("SISTEMA DE PREVISIÓN", ParagraphStyle('PLbl2', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)), Spacer(1, 3 * pt), t_sistema_prev],
            "",
            [Paragraph("¿CUÁL ES SU AFP?", ParagraphStyle('PLbl3', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)), Spacer(1, 10 * pt), p_afp],
        ]
    ], colWidths=[110 * pt, 7 * pt, 160 * pt, 7 * pt, 276 * pt], rowHeights=[52 * pt])
    t_fila_prev1.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BOX', (0, 0), (0, 0), 0.7, colors.HexColor('#333333')),
        ('BOX', (2, 0), (2, 0), 0.7, colors.HexColor('#333333')),
        ('BOX', (4, 0), (4, 0), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (0, 0), colors.white),
        ('BACKGROUND', (2, 0), (2, 0), colors.white),
        ('BACKGROUND', (4, 0), (4, 0), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 3 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3 * pt),
    ]))
    elementos.append(t_fila_prev1)
    elementos.append(Spacer(1, 4 * pt))

    # Fila Previsión 2: SISTEMA DE SALUD | TIENE CREDENCIAL DE DISCAPACIDAD | RECIBE PENSIÓN POR INVALIDEZ
    isapre_linea = f"<b>{d['isapre_nombre']}</b>" if d['isapre_nombre'] else "__________________________"
    t_salud_cbs = Table([
        [_dibujar_checkbox(d['es_fonasa'], tamano=9.0), Paragraph("FONASA", style_cb_label)],
        [_dibujar_checkbox(d['es_isapre'], tamano=9.0), Paragraph("ISAPRE", style_cb_label)],
        ["", Paragraph(isapre_linea, ParagraphStyle('IsLine', fontName='Helvetica-Bold', fontSize=7.8, leading=9.0))],
    ], colWidths=[14 * pt, 135 * pt], rowHeights=[12 * pt, 12 * pt, 13 * pt])
    t_salud_cbs.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    # Discapacidad: Checkboxes arriba, SI y NO abajo
    cb_disc_si = _dibujar_checkbox(d['tiene_discapacidad'], tamano=10.0)
    cb_disc_no = _dibujar_checkbox(not d['tiene_discapacidad'], tamano=10.0)
    t_disc_cbs = Table([
        [cb_disc_si, cb_disc_no],
        [Paragraph("SI", style_cb_label), Paragraph("NO", style_cb_label)]
    ], colWidths=[45 * pt, 45 * pt], rowHeights=[14 * pt, 10 * pt])
    t_disc_cbs.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    # Invalidez: Checkboxes arriba, SI y NO abajo
    cb_inv_si = _dibujar_checkbox(d['recibe_invalidez'], tamano=10.0)
    cb_inv_no = _dibujar_checkbox(not d['recibe_invalidez'], tamano=10.0)
    t_inv_cbs = Table([
        [cb_inv_si, cb_inv_no],
        [Paragraph("SI", style_cb_label), Paragraph("NO", style_cb_label)]
    ], colWidths=[45 * pt, 45 * pt], rowHeights=[14 * pt, 10 * pt])
    t_inv_cbs.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))

    t_fila_prev2 = Table([
        [
            [Paragraph("SISTEMA DE SALUD", ParagraphStyle('SLbl1', fontName='Helvetica-Bold', fontSize=8.5, leading=10.0)), Spacer(1, 1 * pt), t_salud_cbs],
            "",
            [Paragraph("TIENE CREDENCIAL DE DISCAPACIDAD", ParagraphStyle('SLbl2', fontName='Helvetica-Bold', fontSize=7.8, leading=9.2)), Spacer(1, 3 * pt), t_disc_cbs],
            "",
            [Paragraph("RECIBE PENSIÓN POR INVALIDEZ", ParagraphStyle('SLbl3', fontName='Helvetica-Bold', fontSize=7.8, leading=9.2)), Spacer(1, 3 * pt), t_inv_cbs],
        ]
    ], colWidths=[175 * pt, 7 * pt, 185 * pt, 7 * pt, 186 * pt], rowHeights=[52 * pt])
    t_fila_prev2.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BOX', (0, 0), (0, 0), 0.7, colors.HexColor('#333333')),
        ('BOX', (2, 0), (2, 0), 0.7, colors.HexColor('#333333')),
        ('BOX', (4, 0), (4, 0), 0.7, colors.HexColor('#333333')),
        ('BACKGROUND', (0, 0), (0, 0), colors.white),
        ('BACKGROUND', (2, 0), (2, 0), colors.white),
        ('BACKGROUND', (4, 0), (4, 0), colors.white),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5 * pt),
    ]))
    elementos.append(t_fila_prev2)
    elementos.append(Spacer(1, 6 * pt))

    # Línea divisoria de sección
    d_sep3 = Drawing(ancho_total, 2 * pt)
    d_sep3.add(Line(0, 1 * pt, ancho_total, 1 * pt, strokeColor=colors.HexColor('#222222'), strokeWidth=0.9))
    elementos.append(d_sep3)

    # Espaciado generoso para ubicar las firmas ABAJO en el formato carta
    elementos.append(Spacer(1, 65 * pt))

    # =========================================================================
    # 5. PIE DE PÁGINA: FIRMAS Y AUTORIZACIÓN LEGAL (Abajo del todo)
    # =========================================================================
    fecha_str = d.get('fecha_ingreso') or d.get('fecha_emision') or ''
    t_firmas = Table([
        ["", "", ""],
        [
            Paragraph("<b>Firma del Trabajador</b>", ParagraphStyle('LblF', fontName='Helvetica-Bold', fontSize=9.0, alignment=1)),
            "",
            Paragraph(f"<b>Fecha: {fecha_str}</b>", ParagraphStyle('LblD', fontName='Helvetica-Bold', fontSize=9.0, alignment=1)),
        ]
    ], colWidths=[240 * pt, 80 * pt, 240 * pt], rowHeights=[14 * pt, 14 * pt])
    t_firmas.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (0, 0), 0.8, colors.black),
        ('LINEABOVE', (2, 0), (2, 0), 0.8, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_firmas)
    elementos.append(Spacer(1, 14 * pt))

    # Declaración Legal de Asistencia de Ingreso
    p_autorizacion = Paragraph(
        "MEDIANTE LA PRESENTE FICHA, AUTORIZO A LA EMPRESA A REALIZAR MI MARCA DE ASISTENCIA DE INGRESO",
        ParagraphStyle(
            'AuthLeg',
            fontName='Helvetica-Bold',
            fontSize=8.0,
            leading=10.0,
            alignment=1,
            textColor=colors.HexColor('#111111')
        )
    )
    elementos.append(p_autorizacion)

    return elementos


def _construir_pagina_induccion_sgi(d, logo_path):
    """
    Hoja 2: Inducción de Sistema de Gestión Integrado (SGI).
    Incluye datos del trabajador, relator de inducción, test V/F, preguntas de inocuidad y firmas abajo.
    """
    elementos = []

    # 1. Encabezado en recuadro oficial
    if logo_path and os.path.exists(logo_path):
        logo_img = Image(logo_path, width=130 * pt, height=36 * pt, kind='proportional')
    else:
        logo_img = Paragraph("<b>NIMBUS ERP</b>", ParagraphStyle('SGILogo', fontName='Helvetica-Bold', fontSize=12, alignment=1))

    p_titulo = Paragraph(
        "<b>INDUCCIÓN DE SISTEMA DE GESTIÓN INTEGRADO</b>",
        ParagraphStyle('SGITitulo', fontName='Helvetica-Bold', fontSize=13, leading=16, alignment=1, textColor=colors.HexColor('#111111'))
    )

    t_header = Table([[logo_img, p_titulo]], colWidths=[135 * pt, 425 * pt], rowHeights=[42 * pt])
    t_header.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
        ('INNERGRID', (0, 0), (-1, -1), 0.8, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
    ]))
    elementos.append(t_header)
    elementos.append(Spacer(1, 10 * pt))

    # 2. Sub-barra DATOS DEL TRABAJADOR CAPACITADO / Fecha
    fecha_str = d.get('fecha_ingreso') or d.get('fecha_emision') or ''
    t_subbar = Table([
        [
            Paragraph("<b>DATOS DEL TRABAJADOR CAPACITADO</b>", ParagraphStyle('SGISub1', fontName='Helvetica-Bold', fontSize=10.5, textColor=colors.HexColor('#111111'))),
            Paragraph(f"Fecha: <b>{fecha_str}</b>", ParagraphStyle('SGISub2', fontName='Helvetica-Bold', fontSize=10.0, alignment=2, textColor=colors.HexColor('#222222')))
        ]
    ], colWidths=[300 * pt, 260 * pt])
    t_subbar.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_subbar)

    # 3. Tabla de datos capacitado oficial (con firma y relator en su sitio reglamentario)
    st_lbl = ParagraphStyle('SGILbl', fontName='Helvetica-Bold', fontSize=9.2, leading=11.5, textColor=colors.HexColor('#111111'))
    st_val = ParagraphStyle('SGIVal', fontName='Helvetica', fontSize=10.0, leading=12, textColor=colors.black)
    st_rel = ParagraphStyle('SGIRel', fontName='Helvetica', fontSize=9.2, leading=12.0, textColor=colors.black)

    nombre_candidato = d.get('nombre_completo', '')
    rut_candidato = d.get('rut', '')
    area_candidato = d.get('area', '')
    cargo_candidato = d.get('cargo', '')
    relator_nom = d.get('responsable_charla_nom', '')

    datos_tabla = [
        [
            Paragraph("NOMBRE", st_lbl),
            Paragraph(nombre_candidato, st_val),
            Paragraph("RUN", st_lbl),
            Paragraph(rut_candidato, st_val)
        ],
        [
            Paragraph("ÁREA", st_lbl),
            Paragraph(area_candidato, st_val),
            Paragraph("CARGO", st_lbl),
            Paragraph(cargo_candidato, st_val)
        ],
        [
            Paragraph("Firma<br/>trabajador(a)", st_lbl),
            "",
            Paragraph(f"Inducción realizada por:<br/><b>{relator_nom}</b>", st_rel),
            ""
        ]
    ]

    t_datos = Table(datos_tabla, colWidths=[75 * pt, 205 * pt, 80 * pt, 200 * pt], rowHeights=[24 * pt, 24 * pt, 52 * pt])
    t_datos.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#222222')),
        ('SPAN', (2, 2), (3, 2)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 2 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_datos)
    elementos.append(Spacer(1, 20 * pt))

    # 4. TEST DE EVALUACIÓN
    p_test_title = Paragraph(
        "<u><b>TEST DE EVALUACIÓN</b></u>",
        ParagraphStyle('SGITestTitle', fontName='Helvetica-Bold', fontSize=13.5, leading=16.5, alignment=1, textColor=colors.black)
    )
    elementos.append(p_test_title)
    elementos.append(Spacer(1, 16 * pt))

    # Sección V o F
    elementos.append(Paragraph("<b>Responde con V o F las siguientes oraciones:</b>", ParagraphStyle('SGIVFHeader', fontName='Helvetica-Bold', fontSize=11.5, leading=14.5)))
    elementos.append(Spacer(1, 10 * pt))

    st_item_vf = ParagraphStyle('SGIItemVF', fontName='Helvetica', fontSize=11.0, leading=16.5, textColor=colors.HexColor('#111111'))
    elementos.append(Paragraph("1_______  Frutos secos, huevos, leche, son considerados los principales alérgenos alimentarios.", st_item_vf))
    elementos.append(Spacer(1, 12 * pt))
    elementos.append(Paragraph("2_______  Cuando me dirijo a comer al casino, puedo ir con mi uniforme de trabajo.", st_item_vf))
    elementos.append(Spacer(1, 12 * pt))
    elementos.append(Paragraph("3_______  Está prohibido el uso de joyas, relojes, maquillaje, accesorios al ingresar al área de proceso.", st_item_vf))
    elementos.append(Spacer(1, 24 * pt))

    # Sección Preguntas Selección
    elementos.append(Paragraph("<b>PREGUNTAS (marque con un círculo la alternativa que usted crea correcta):</b>", ParagraphStyle('SGIPregHeader', fontName='Helvetica-Bold', fontSize=11.5, leading=14.5)))
    elementos.append(Spacer(1, 12 * pt))

    st_preg_tit = ParagraphStyle('SGIPregTit', fontName='Helvetica-Bold', fontSize=11.0, leading=14.5, textColor=colors.HexColor('#111111'))
    st_preg_alt = ParagraphStyle('SGIPregAlt', fontName='Helvetica', fontSize=10.5, leading=15.0, textColor=colors.HexColor('#222222'), leftIndent=16 * pt)

    elementos.append(Paragraph("1.- ¿Qué es la Cultura de Inocuidad?", st_preg_tit))
    elementos.append(Spacer(1, 5 * pt))
    elementos.append(Paragraph("A.- Actitudes, valores y prácticas relacionadas con la inocuidad de los alimentos.", st_preg_alt))
    elementos.append(Paragraph("B.- Lugares de trabajo limpios.", st_preg_alt))
    elementos.append(Paragraph("C.- Buenas prácticas higiénicas.", st_preg_alt))
    elementos.append(Paragraph("D.- Ninguna de las anteriores.", st_preg_alt))
    elementos.append(Spacer(1, 18 * pt))

    elementos.append(Paragraph("2.- ¿Cuáles son las principales medidas de seguridad de la inocuidad del producto?", st_preg_tit))
    elementos.append(Spacer(1, 5 * pt))
    elementos.append(Paragraph("A.- Informar al supervisor la presencia de roedores o personas extrañas al proceso.", st_preg_alt))
    elementos.append(Paragraph("B.- Informar al supervisor sobre la posible adulteración de puertas, chapas, candados o ventanas.", st_preg_alt))
    elementos.append(Paragraph("C.- Informar al supervisor ante cualquier situación que ponga en riesgo la inocuidad de la fruta.", st_preg_alt))
    elementos.append(Paragraph("D.- Todas las anteriores.", st_preg_alt))

    return elementos


def _construir_pagina_induccion_prevencion_riesgos(d, logo_path):
    """
    Hoja 4: Inducción de Prevención de Riesgos - Información de los Riesgos Laborales.
    Incluye datos del trabajador, test de evaluación y firmas abajo.
    """
    elementos = []

    # 1. Encabezado
    if logo_path and os.path.exists(logo_path):
        logo_img = Image(logo_path, width=130 * pt, height=36 * pt, kind='proportional')
    else:
        logo_img = Paragraph("<b>NIMBUS ERP</b>", ParagraphStyle('PRLogo', fontName='Helvetica-Bold', fontSize=12, alignment=1))

    p_titulo = Paragraph(
        "<b>INDUCCIÓN DE PREVENCIÓN DE RIESGOS<br/>INFORMACIÓN DE LOS RIESGOS LABORALES</b>",
        ParagraphStyle('PRTitulo', fontName='Helvetica-Bold', fontSize=12, leading=14.5, alignment=1, textColor=colors.HexColor('#111111'))
    )

    t_header = Table([[logo_img, p_titulo]], colWidths=[135 * pt, 425 * pt], rowHeights=[40 * pt])
    t_header.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
        ('INNERGRID', (0, 0), (-1, -1), 0.8, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
    ]))
    elementos.append(t_header)
    elementos.append(Spacer(1, 8 * pt))

    # 2. Sub-barra
    fecha_str = d.get('fecha_ingreso') or d.get('fecha_emision') or ''
    t_subbar = Table([
        [
            Paragraph("<b>DATOS DEL TRABAJADOR CAPACITADO</b>", ParagraphStyle('PRSub1', fontName='Helvetica-Bold', fontSize=10.5, textColor=colors.HexColor('#111111'))),
            Paragraph(f"Fecha: <b>{fecha_str}</b>", ParagraphStyle('PRSub2', fontName='Helvetica-Bold', fontSize=10.0, alignment=2, textColor=colors.HexColor('#222222')))
        ]
    ], colWidths=[300 * pt, 260 * pt])
    t_subbar.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_subbar)

    # 3. Tabla datos capacitado oficial (con firmas y procedimientos en su posición reglamentaria)
    st_lbl = ParagraphStyle('PRLbl', fontName='Helvetica-Bold', fontSize=9.2, leading=11.5, textColor=colors.HexColor('#111111'))
    st_lbl_proc = ParagraphStyle('PRLblProc', fontName='Helvetica-Bold', fontSize=8.5, leading=10.2, textColor=colors.HexColor('#111111'))
    st_val = ParagraphStyle('PRVal', fontName='Helvetica', fontSize=9.8, leading=12, textColor=colors.black)
    st_rel = ParagraphStyle('PRRel', fontName='Helvetica', fontSize=9.2, leading=12.0, textColor=colors.black)

    nombre_candidato = d.get('nombre_completo', '')
    rut_candidato = d.get('rut', '')
    area_candidato = d.get('area', '')
    cargo_candidato = d.get('cargo', '')
    relator_nom = d.get('responsable_charla_nom', '')

    datos_tabla = [
        [
            Paragraph("NOMBRE", st_lbl),
            Paragraph(nombre_candidato, st_val),
            Paragraph("RUN", st_lbl),
            Paragraph(rut_candidato, st_val)
        ],
        [
            Paragraph("ÁREA", st_lbl),
            Paragraph(area_candidato, st_val),
            Paragraph("CARGO", st_lbl),
            Paragraph(cargo_candidato, st_val)
        ],
        [
            Paragraph("Firma<br/>trabajador(a)", st_lbl),
            "",
            Paragraph(f"Inducción realizada por:<br/><b>{relator_nom}</b>", st_rel),
            ""
        ],
        [
            Paragraph("Procedimientos<br/>por cargo", st_lbl_proc),
            Paragraph(cargo_candidato, st_val),
            "",
            ""
        ]
    ]

    t_datos = Table(datos_tabla, colWidths=[85 * pt, 195 * pt, 80 * pt, 200 * pt], rowHeights=[21 * pt, 21 * pt, 38 * pt, 22 * pt])
    t_datos.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#222222')),
        ('SPAN', (2, 2), (3, 2)),
        ('SPAN', (1, 3), (3, 3)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 2 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_datos)
    elementos.append(Spacer(1, 10 * pt))

    # 4. TEST DE EVALUACIÓN
    p_test_title = Paragraph(
        "<u><b>TEST DE EVALUACIÓN</b></u>",
        ParagraphStyle('PRTestTitle', fontName='Helvetica-Bold', fontSize=13.5, leading=17, alignment=1, textColor=colors.black)
    )
    elementos.append(p_test_title)
    elementos.append(Spacer(1, 8 * pt))

    # Sección I
    elementos.append(Paragraph("<b>I. Encierre en un círculo la alternativa correcta:</b>", ParagraphStyle('PRSecI', fontName='Helvetica-Bold', fontSize=11.5, leading=15)))
    elementos.append(Spacer(1, 6 * pt))

    st_q_tit = ParagraphStyle('PRQTit', fontName='Helvetica-Bold', fontSize=11.0, leading=14.5, textColor=colors.HexColor('#111111'))
    st_q_alt = ParagraphStyle('PRQAlt', fontName='Helvetica', fontSize=10.5, leading=14.0, textColor=colors.HexColor('#222222'), leftIndent=14 * pt)

    elementos.append(Paragraph("1) ¿Quién tiene la preferencia en un cruce peatonal al interior de la planta?", st_q_tit))
    elementos.append(Paragraph("a) Los vehículos y maquinarias (grúas horquillas, camiones, buses, etc.)", st_q_alt))
    elementos.append(Paragraph("b) Los peatones.", st_q_alt))
    elementos.append(Spacer(1, 5 * pt))

    elementos.append(Paragraph("2) ¿Debo mantener distancia de vehículos y maquinarias en operación?", st_q_tit))
    elementos.append(Paragraph("a) Sí, debo mantener distancia de 5 metros como mínimo.", st_q_alt))
    elementos.append(Paragraph("b) No, no es necesario mantener distancia.", st_q_alt))
    elementos.append(Spacer(1, 5 * pt))

    elementos.append(Paragraph("3) ¿Puedo intervenir equipos o partes en movimiento?", st_q_tit))
    elementos.append(Paragraph("a) No, por ningún motivo, porque existe riesgo de atrapamiento.", st_q_alt))
    elementos.append(Paragraph("b) Sí, si tengo que sacar algo que se me cayó cerca de partes en movimiento, lo saco con cuidado.", st_q_alt))
    elementos.append(Spacer(1, 5 * pt))

    elementos.append(Paragraph("4) ¿Puedo intervenir equipos energizados?", st_q_tit))
    elementos.append(Paragraph("a) No, por ningún motivo, porque existe riesgo de contacto eléctrico.", st_q_alt))
    elementos.append(Paragraph("b) Sí, pero solo si el trabajo me lo exige y es urgente.", st_q_alt))
    elementos.append(Spacer(1, 10 * pt))

    # Sección II: Tabla V o F
    elementos.append(Paragraph("<b>II. Responda Verdadero (V) o Falso (F):</b>", ParagraphStyle('PRSecII', fontName='Helvetica-Bold', fontSize=11.5, leading=15)))
    elementos.append(Spacer(1, 6 * pt))

    st_vf_txt = ParagraphStyle('PRVFTxt', fontName='Helvetica', fontSize=10.5, leading=14.0, textColor=colors.HexColor('#111111'))
    oraciones_vf = [
        "No debo correr, saltar, empujar o realizar acciones que puedan provocar un accidente.",
        "Al transitar por escaleras, debo hacerlo con precaución y usando siempre pasamanos.",
        "En un cruce peatonal, debo detenerme y mirar hacia ambos lados antes de cruzar.",
        "Debo usar siempre pasamanos al acceder por cualquier rampa o escalera.",
        "Nunca debo intervenir un equipo en movimiento.",
        "Debo transitar solo por lugares autorizados y con máxima precaución.",
        "Nunca puedo usar audífonos para escuchar música en las áreas de operación.",
        "Nunca debo operar un equipo o maquinaria sin capacitación o autorización previa.",
    ]

    filas_vf = []
    for oracion in oraciones_vf:
        filas_vf.append([
            "",
            Paragraph(oracion, st_vf_txt)
        ])

    t_vf = Table(filas_vf, colWidths=[45 * pt, 515 * pt], rowHeights=[21.0 * pt] * 8)
    t_vf.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#333333')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (1, 0), (1, -1), 8 * pt),
        ('RIGHTPADDING', (1, 0), (1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 2 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_vf)

    return elementos


def _construir_pagina_declaracion_salud(d, logo_path):
    """
    Hoja 3: Sistema de Gestión Integrado - Declaración de Salud (POES01-R11).
    """
    elementos = []

    # 1. Encabezado de 3 columnas
    if logo_path and os.path.exists(logo_path):
        logo_img = Image(logo_path, width=105 * pt, height=28 * pt, kind='proportional')
        col1_content = [
            logo_img,
            Spacer(1, 2 * pt),
            Paragraph("Lote A-B Hijuela 3 Potrero<br/>Guadalupe S/N", ParagraphStyle('DSAddr', fontName='Helvetica', fontSize=6.0, leading=7.5, alignment=1))
        ]
    else:
        col1_content = [
            Paragraph("<b>NIMBUS ERP</b>", ParagraphStyle('DSAltLogo', fontName='Helvetica-Bold', fontSize=10, alignment=1)),
            Paragraph("Lote A-B Hijuela 3 Potrero Guadalupe S/N", ParagraphStyle('DSAddr', fontName='Helvetica', fontSize=6.0, leading=7.5, alignment=1))
        ]

    col2_content = [
        Paragraph("<b>SISTEMA DE GESTION INTEGRADO</b>", ParagraphStyle('DSTit1', fontName='Helvetica-Bold', fontSize=11, leading=13, alignment=1)),
        Spacer(1, 3 * pt),
        Paragraph("<b>DECLARACION DE SALUD</b>", ParagraphStyle('DSTit2', fontName='Helvetica-Bold', fontSize=10.5, leading=12.5, alignment=1))
    ]

    col3_content = [
        Paragraph("Código : POES01-R11", ParagraphStyle('DSMeta', fontName='Helvetica', fontSize=8.0, leading=10)),
        Paragraph("Fecha : Octubre 2022", ParagraphStyle('DSMeta', fontName='Helvetica', fontSize=8.0, leading=10)),
        Paragraph("Versión : 06", ParagraphStyle('DSMeta', fontName='Helvetica', fontSize=8.0, leading=10))
    ]

    t_header = Table([[col1_content, col2_content, col3_content]], colWidths=[130 * pt, 305 * pt, 125 * pt], rowHeights=[45 * pt])
    t_header.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.8, colors.black),
        ('INNERGRID', (0, 0), (-1, -1), 0.8, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 2 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2 * pt),
    ]))
    elementos.append(t_header)
    elementos.append(Spacer(1, 7 * pt))

    st_sec_tit = ParagraphStyle('DSSecTit', fontName='Helvetica-Bold', fontSize=10.2, leading=12.5, textColor=colors.black)
    st_tbl_lbl = ParagraphStyle('DSTblLbl', fontName='Helvetica', fontSize=9.2, leading=11.5, textColor=colors.black)
    st_tbl_val = ParagraphStyle('DSTblVal', fontName='Helvetica-Bold', fontSize=9.5, leading=11.5, textColor=colors.black)

    # 2. Sección 1: Antecedentes personales
    elementos.append(Paragraph("<b>1. Antecedentes personales</b>", st_sec_tit))
    elementos.append(Spacer(1, 4 * pt))

    t_pers = Table([
        [Paragraph("Nombre completo", st_tbl_lbl), Paragraph(d.get('nombre_completo', ''), st_tbl_val)],
        [Paragraph("RUT", st_tbl_lbl), Paragraph(d.get('rut', ''), st_tbl_val)],
        [Paragraph("Edad", st_tbl_lbl), Paragraph(d.get('edad_str', ''), st_tbl_val)],
    ], colWidths=[130 * pt, 430 * pt], rowHeights=[21 * pt, 21 * pt, 21 * pt])
    t_pers.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.6, colors.HexColor('#333333')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
    ]))
    elementos.append(t_pers)
    elementos.append(Spacer(1, 10 * pt))

    # 3. Sección 2: Cuestionario médico general
    elementos.append(Paragraph("<b>2. Cuestionario médico general (marque con una X si ha sentido estos síntomas las últimas semanas):</b>", st_sec_tit))
    elementos.append(Spacer(1, 4 * pt))

    st_th = ParagraphStyle('DSTh', fontName='Helvetica-Bold', fontSize=9.2, leading=11.5, textColor=colors.black)
    st_td = ParagraphStyle('DSTd', fontName='Helvetica', fontSize=9.0, leading=11.5, textColor=colors.black)

    filas_sintomas = [
        [Paragraph("ITEM", st_th), Paragraph("SI", st_th), Paragraph("NO", st_th), Paragraph("Observaciones", st_th)],
        [Paragraph("Fiebre (temperatura corporal de 37.8°C o más)", st_td), "", "", ""],
        [Paragraph("Colitis", st_td), "", "", ""],
        [Paragraph("Gripe o Resfríos", st_td), "", "", ""],
        [Paragraph("Amigdalitis", st_td), "", "", ""],
        [Paragraph("Conjuntivitis", st_td), "", "", ""],
        [Paragraph("Náuseas o vómitos", st_td), "", "", ""],
        [Paragraph("Debilidad general, fatiga o cansancio", st_td), "", "", ""],
        [Paragraph("Tos", st_td), "", "", ""],
        [Paragraph("Aumento de la frecuencia respiratoria", st_td), "", "", ""],
        [Paragraph("En las manos:", st_th), "", "", ""],
        [Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;Heridas", st_td), "", "", ""],
        [Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;Dermatitis", st_td), "", "", ""],
    ]

    t_sintomas = Table(filas_sintomas, colWidths=[240 * pt, 35 * pt, 35 * pt, 250 * pt], rowHeights=[17.5 * pt] * 13)
    t_sintomas.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.6, colors.HexColor('#333333')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (1, 0), (2, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
    ]))
    elementos.append(t_sintomas)
    elementos.append(Spacer(1, 10 * pt))

    # 4. Sección 3: Indicaciones de enfermedades crónicas
    elementos.append(Paragraph("<b>3. Indicaciones de enfermedades crónicas:</b>", st_sec_tit))
    elementos.append(Spacer(1, 4 * pt))

    filas_cronicas = [
        [Paragraph("ITEM", st_th), Paragraph("SI", st_th), Paragraph("NO", st_th), Paragraph("Observaciones", st_th)],
        [Paragraph("Sufre de alguna enfermedad crónica", st_td), "", "", Paragraph("Indique cuál o cuáles:", st_td)],
        [Paragraph('Utiliza lentes ópticos (marque con una "X")', st_td), "", "", ""],
        [Paragraph('Alérgico(a) a algún alimento (marque con una "X")', st_td), "", "", ""],
        [Paragraph("Indique tratamiento para el control de medicamentos personales.", st_td), "", "", ""],
        [Paragraph("Indique si es alérgico(a) a algún medicamento.", st_td), "", "", ""],
    ]

    t_cronicas = Table(filas_cronicas, colWidths=[240 * pt, 35 * pt, 35 * pt, 250 * pt], rowHeights=[17.5 * pt, 17.5 * pt, 17.5 * pt, 17.5 * pt, 24.0 * pt, 24.0 * pt])
    t_cronicas.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.6, colors.HexColor('#333333')),
        ('SPAN', (0, 4), (3, 4)),
        ('SPAN', (0, 5), (3, 5)),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (1, 0), (2, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6 * pt),
        ('TOPPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1 * pt),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
    ]))
    elementos.append(t_cronicas)
    elementos.append(Spacer(1, 55 * pt))

    # 5. Firma trabajador (abajo)
    t_firma_ds = Table([
        ["", Paragraph("____________________________________________<br/><b>Nombre y firma trabajador</b>", ParagraphStyle('DSFirma', fontName='Helvetica-Bold', fontSize=10.0, leading=13.5, alignment=1))]
    ], colWidths=[300 * pt, 260 * pt])
    t_firma_ds.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('ALIGN', (1, 0), (1, 0), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    elementos.append(t_firma_ds)

    return elementos


def _construir_pagina_comprobante_riohs(d, logo_path):
    """
    Hoja 5: Comprobante de Recepción Reglamento Interno de Orden, Higiene y Seguridad (RIOHS) - Copia Empresa.
    """
    elementos = []

    # 1. Título principal
    p_titulo = Paragraph(
        "<u><b>COMPROBANTE DE RECEPCIÓN REGLAMENTO INTERNO DE ORDEN HIGIENE Y SEGURIDAD</b></u>",
        ParagraphStyle('RIOHSTit', fontName='Helvetica-Bold', fontSize=13.0, leading=16.0, alignment=1, textColor=colors.black)
    )
    elementos.append(p_titulo)
    elementos.append(Spacer(1, 6 * pt))

    p_sub = Paragraph(
        "<u><b>Copia Empresa</b></u>",
        ParagraphStyle('RIOHSSub', fontName='Helvetica-Bold', fontSize=11.0, leading=13.5, alignment=1, textColor=colors.black)
    )
    elementos.append(p_sub)
    elementos.append(Spacer(1, 14 * pt))

    # 2. Textos Legales Oficiales
    st_leg = ParagraphStyle('RIOHSLeg', fontName='Helvetica', fontSize=10.2, leading=14.8, alignment=4, textColor=colors.HexColor('#111111'))

    p1 = (
        'En conformidad a lo establecido en el Título III del "Código del Trabajo", Artículo 156, y el Artículo 67 de la Ley '
        'N° 16.744 "Accidentes del Trabajo y Enfermedades Profesionales", y lo indicado en nuestra Política de Prevención de '
        'Riesgos, la Empresa deja constancia en el presente documento de la entrega de un ejemplar del '
        '"Reglamento Interno de Orden, Higiene y Seguridad" al Trabajador que se indica, quien se compromete a Respetar y Cumplir.'
    )
    elementos.append(Paragraph(p1, st_leg))
    elementos.append(Spacer(1, 8 * pt))

    p2 = (
        'La Empresa considera a sus Trabajadores como fuente de primer orden para su progreso y desarrollo; '
        'las normas, recomendaciones y sugerencias emitidas a través de este Reglamento, reflejan la voluntad de la Empresa '
        'para la Prevención de Riesgos que puedan ocasionar Accidentes de Trabajo y/o Enfermedades Profesionales; su mayor '
        'interés es preservar, promocionar, mantener y mejorar la Integridad Física y la Salud Individual y colectiva de los '
        'Trabajadores, a la vez mantener las instalaciones, materiales, herramientas, y equipos en óptimas condiciones de '
        'funcionamiento logrando así, un mejor bienestar social y una mayor productividad.'
    )
    elementos.append(Paragraph(p2, st_leg))
    elementos.append(Spacer(1, 8 * pt))

    p3 = (
        'Crear y mantener un ambiente de trabajo libre de Riesgos de accidentes y Enfermedades Profesionales, para hacer de '
        'nuestra organización una Empresa Líder en seguridad y calidad.'
    )
    elementos.append(Paragraph(p3, st_leg))
    elementos.append(Spacer(1, 8 * pt))

    p4 = (
        'Asumo mi responsabilidad de dar lectura a su contenido y dar cumplimiento a las obligaciones, prohibiciones, '
        'normas de Orden, Higiene y Seguridad que en él están escritas, como así también a las disposiciones y '
        'procedimientos que en forma posterior se emitan y/o se modifiquen y que formen parte integral de este o que '
        'expresamente lo indique.'
    )
    elementos.append(Paragraph(p4, st_leg))
    elementos.append(Spacer(1, 8 * pt))

    p5 = (
        'Declaro haber recibido en forma gratuita una copia del Reglamento Interno de Orden, Higiene y Seguridad de '
        'la Empresa de acuerdo con lo establecido en el artículo 156 inciso 2 del Código del Trabajo, artículo 14 del '
        'Decreto Supremo N° 40 de 1969 del Ministerio del Trabajo y Previsión Social, publicado en el Diario Oficial del '
        '07 de marzo de 1969 como Reglamento de la Ley 16.744 de 1968.'
    )
    elementos.append(Paragraph(p5, st_leg))
    elementos.append(Spacer(1, 18 * pt))

    # 3. Campos con datos y subrayado continuo a todo el ancho de la página (560 pt)
    st_field = ParagraphStyle('RIOHSField', fontName='Helvetica', fontSize=10.5, leading=14.5, textColor=colors.black)
    nom_val = d.get('nombre_completo', '')
    rut_val = d.get('rut', '')
    cargo_val = d.get('cargo', '')
    sec_val = d.get('seccion', '') or d.get('area', '')
    fecha_val = d.get('fecha_ingreso') or d.get('fecha_emision', '')

    filas_campos = [
        [Paragraph(f"Nombre: <b>{nom_val}</b>", st_field)],
        [Paragraph(f"RUT: <b>{rut_val}</b>", st_field)],
        [Paragraph(f"Cargo: <b>{cargo_val}</b>", st_field)],
        [Paragraph(f"Sección: <b>{sec_val}</b>", st_field)],
        [Paragraph(f"Fecha de recepción: <b>{fecha_val}</b>", st_field)],
    ]

    t_campos = Table(filas_campos, colWidths=[560 * pt], rowHeights=[27 * pt] * 5)
    t_campos.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3 * pt),
        ('LINEBELOW', (0, 0), (-1, -1), 0.8, colors.HexColor('#222222')),
    ]))
    elementos.append(t_campos)
    elementos.append(Spacer(1, 50 * pt))

    # 4. Firma (abajo)
    p_firma = Paragraph(
        "________________________________________________<br/><b>FIRMA TRABAJADOR(A)</b>",
        ParagraphStyle('RIOHSFirma', fontName='Helvetica-Bold', fontSize=10.5, leading=14.5, alignment=1, textColor=colors.black)
    )
    elementos.append(p_firma)

    return elementos


def _ordenar_por_charla_y_silla(candidatos):
    """
    Deja en cada candidato/colaborador su asignación de charla (`_asignacion_charla`) y
    ordena las fichas estrictamente por fecha de charla, número de charla y número de silla,
    para que la pila impresa salga en el orden físico exacto de la inducción.
    Los registros sin asignación de charla quedan al final de la pila, ordenados
    alfabéticamente por apellidos y nombres.

    Si una persona tiene varias asignaciones históricas, se prioriza la que coincida
    con la fecha de necesidad de su solicitud o, en su defecto, la más reciente.
    """
    from datetime import date
    from .models import AsignacionCharla, Candidato

    ids_candidatos = [c.id for c in candidatos if isinstance(c, Candidato) and getattr(c, 'id', None)]
    ruts = [c.rut for c in candidatos if getattr(c, 'rut', None)]

    por_candidato_id = {}
    por_rut = {}

    qs_asignaciones = AsignacionCharla.objects.filter(
        candidato_id__in=ids_candidatos
    ).select_related('candidato', 'solicitud').order_by('-fecha')

    for asignacion in qs_asignaciones:
        por_candidato_id.setdefault(asignacion.candidato_id, []).append(asignacion)
        if asignacion.candidato and asignacion.candidato.rut:
            por_rut.setdefault(asignacion.candidato.rut, []).append(asignacion)

    # Si hay personas sin id de candidato (ej: Colaboradores de Dotación), buscar por RUT
    ruts_faltantes = [r for r in ruts if r not in por_rut]
    if ruts_faltantes:
        qs_extra = AsignacionCharla.objects.filter(
            candidato__rut__in=ruts_faltantes
        ).select_related('candidato', 'solicitud').order_by('-fecha')
        for asignacion in qs_extra:
            if asignacion.candidato and asignacion.candidato.rut:
                por_rut.setdefault(asignacion.candidato.rut, []).append(asignacion)

    for c in candidatos:
        asignaciones = []
        c_id = getattr(c, 'id', None)
        c_rut = getattr(c, 'rut', None)

        if isinstance(c, Candidato) and c_id in por_candidato_id:
            asignaciones = por_candidato_id[c_id]
        elif c_rut and c_rut in por_rut:
            asignaciones = por_rut[c_rut]

        elegida = None
        solicitud = getattr(c, 'solicitud_asociada', None) or getattr(c, 'solicitud_origen', None)
        if solicitud is not None and getattr(solicitud, 'fecha_necesidad', None):
            elegida = next((a for a in asignaciones if a.fecha == solicitud.fecha_necesidad), None)

        c._asignacion_charla = elegida or (asignaciones[0] if asignaciones else None)

    def clave_orden(c):
        a = getattr(c, '_asignacion_charla', None)
        p_ape = (getattr(c, 'primer_apellido', '') or '').strip().upper()
        s_ape = (getattr(c, 'segundo_apellido', '') or '').strip().upper()
        nom = (getattr(c, 'nombres', '') or getattr(c, 'nombre_completo', '') or '').strip().upper()

        if a is not None and a.fecha is not None:
            # Con asignación: primero por fecha, luego horario, luego charla, luego silla, luego alfabético
            return (0, a.fecha, a.hora or '', a.numero_charla, a.numero_silla, p_ape, s_ape, nom)
        # Sin asignación: al final de la pila, ordenados alfabéticamente
        return (1, date.max, 999999, 999999, p_ape, s_ape, nom)

    return sorted(candidatos, key=clave_orden)


def generar_pdf_fichas_contratacion(candidatos, output_stream=None):
    """
    Punto de entrada principal para generar el PDF de fichas de contratación.
    Genera por cada ficha 5 páginas oficiales:
    1. Ficha para Contratación
    2. Inducción de Sistema de Gestión Integrado
    3. Declaración de Salud POES01-R11
    4. Inducción de Prevención de Riesgos (Información de Riesgos Laborales)
    5. Comprobante de Recepción RIOHS
    """
    buffer = output_stream or BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=26 * pt,
        rightMargin=26 * pt,
        topMargin=20 * pt,
        bottomMargin=18 * pt,
    )

    logo_path = _obtener_ruta_logo()
    story = []

    lista_candidatos = _ordenar_por_charla_y_silla(list(candidatos))
    total = len(lista_candidatos)

    # Precargar colaboradores en una sola query para evitar N+1 queries al resolver escolaridad/título
    try:
        from apps.administracion_finanzas.rrhh.models import Colaborador
        ruts_cands = [c.rut for c in lista_candidatos if getattr(c, 'rut', None)]
        colabs_bulk = {col.rut: col for col in Colaborador.objects.filter(rut__in=ruts_cands)}
        for c in lista_candidatos:
            if not hasattr(c, '_colab_obj'):
                c._colab_obj = colabs_bulk.get(getattr(c, 'rut', None))
    except Exception:
        pass

    for i, cand in enumerate(lista_candidatos):
        datos_resueltos = _resolver_datos_candidato(cand)

        # Hoja 1: Ficha para Contratación
        story.extend(_construir_pagina_ficha(datos_resueltos, logo_path))
        story.append(PageBreak())

        # Hoja 2: Inducción SGI
        story.extend(_construir_pagina_induccion_sgi(datos_resueltos, logo_path))
        story.append(PageBreak())

        # Hoja 3: Declaración de Salud POES01-R11
        story.extend(_construir_pagina_declaracion_salud(datos_resueltos, logo_path))
        story.append(PageBreak())

        # Hoja 4: Inducción Prevención de Riesgos
        story.extend(_construir_pagina_induccion_prevencion_riesgos(datos_resueltos, logo_path))
        story.append(PageBreak())

        # Hoja 5: Comprobante RIOHS
        story.extend(_construir_pagina_comprobante_riohs(datos_resueltos, logo_path))

        if i < total - 1:
            story.append(PageBreak())

    doc.build(story)

    if output_stream is None:
        buffer.seek(0)
    return buffer
