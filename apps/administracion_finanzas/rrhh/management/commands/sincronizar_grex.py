"""
Sincroniza cargo, turno, seccion y faena de los vigentes de la intranet con el
"Reporte Fichas" de GREX, que es la fuente de verdad.

Uso:
    python manage.py sincronizar_grex <reporte_fichas.xlsx>              # simulacion
    python manage.py sincronizar_grex <reporte_fichas.xlsx> --aplicar    # aplica

Reglas para que sea preciso y no rompa nada:
- Solo se tocan personas VIGENTES en ambos sistemas. Nunca rol privado.
- Solo se aplica un valor de GREX si existe EXACTO en el catalogo de la
  intranet (cargos, turnos, secciones, faenas). Lo que no tiene equivalencia
  no se aplica: se informa para crearlo en el catalogo y volver a correr.
- Un valor vacio en GREX nunca borra el dato de la intranet.
- Los cambios pasan por la Modificacion Masiva, que deja registro por persona
  (ModificacionLaboral) y verifica releyendo la ficha.
- Sin --aplicar no se escribe nada. Con --aplicar se pide confirmacion escrita.
"""
import os
from collections import Counter, defaultdict
from datetime import datetime

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.operaciones.faenas.services.faenas_service import resolver_faena_estandar
from apps.administracion_finanzas.rrhh.models import (
    Colaborador,
    normalizar_texto_match,
    resolver_cargo_estandar,
    resolver_seccion_estandar,
    resolver_turno_estandar,
)
from apps.administracion_finanzas.rrhh.rut import formatear_rut, limpiar_rut
from apps.administracion_finanzas.rrhh.services import aplicar_modificacion_masiva_colaboradores

CAMPOS = ('cargo', 'turno', 'seccion', 'faena')
ETIQUETAS = {'cargo': 'CARGO', 'turno': 'TURNO', 'seccion': 'SECCION', 'faena': 'FAENA'}


def _leer_filas(ruta):
    """Devuelve (encabezados_normalizados, filas) del reporte de GREX."""
    extension = os.path.splitext(ruta)[1].lower()
    if extension == '.xlsx':
        libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
        filas = [list(f) for f in libro.worksheets[0].iter_rows(values_only=True)]
    elif extension == '.xls':
        try:
            import xlrd
        except ImportError:
            raise CommandError('El archivo es .xls: abralo en Excel y guardelo como .xlsx (Libro de Excel).')
        hoja = xlrd.open_workbook(ruta, ignore_workbook_corruption=True).sheet_by_index(0)
        filas = [hoja.row_values(i) for i in range(hoja.nrows)]
    else:
        raise CommandError('El reporte debe ser .xlsx.')

    for indice, fila in enumerate(filas[:30]):
        encabezados = [normalizar_texto_match(c) for c in fila]
        if 'RUT' in encabezados and 'ESTADO FICHA' in encabezados:
            datos = []
            for fila_datos in filas[indice + 1:]:
                registro = {}
                for encabezado, valor in zip(encabezados, fila_datos):
                    if encabezado and encabezado not in registro:
                        registro[encabezado] = '' if valor is None else str(valor).strip()
                if registro.get('RUT'):
                    datos.append(registro)
            return encabezados, datos
    raise CommandError('No se encontro la fila de encabezados (RUT y ESTADO FICHA) del Reporte Fichas de GREX.')


def _clave_rut(valor):
    return limpiar_rut(valor) or ''


class Command(BaseCommand):
    help = 'Sincroniza cargo, turno, seccion y faena de los vigentes con el Reporte Fichas de GREX.'

    def add_arguments(self, parser):
        parser.add_argument('archivo', help='Reporte Fichas de GREX en .xlsx')
        parser.add_argument('--aplicar', action='store_true', help='Aplica los cambios (sin esto solo simula).')
        parser.add_argument('--campos', default=','.join(CAMPOS),
                            help='Campos a sincronizar, separados por coma: cargo,turno,seccion,faena')
        parser.add_argument('--usuario', default='', help='Usuario que queda registrado como autor de los cambios.')
        parser.add_argument('--con-anexo', action='store_true',
                            help='Marca los cambios como generadores de anexo de contrato (por defecto no).')
        parser.add_argument('--reporte', default='', help='Ruta del Excel de resultado.')
        parser.add_argument('--sin-confirmar', action='store_true', help='No pide confirmacion escrita al aplicar.')

    def handle(self, *args, **opciones):
        ruta = opciones['archivo']
        if not os.path.isfile(ruta):
            raise CommandError(f'No existe el archivo: {ruta}')
        campos = [c.strip().lower() for c in opciones['campos'].split(',') if c.strip()]
        invalidos = [c for c in campos if c not in CAMPOS]
        if invalidos:
            raise CommandError(f'Campos no validos: {", ".join(invalidos)}. Use: {", ".join(CAMPOS)}')

        usuario = None
        if opciones['usuario']:
            usuario = get_user_model().objects.filter(username=opciones['usuario']).first()
            if usuario is None:
                raise CommandError(f'No existe el usuario {opciones["usuario"]}.')

        encabezados, filas_grex = _leer_filas(ruta)
        for campo in campos:
            if ETIQUETAS[campo] not in encabezados:
                raise CommandError(f'El reporte no trae la columna {ETIQUETAS[campo]}.')

        # 1. GREX vigentes por RUT (un RUT repetido entre vigentes no se toca).
        vigentes_grex = defaultdict(list)
        for fila in filas_grex:
            if normalizar_texto_match(fila.get('ESTADO FICHA')) == 'VIGENTE':
                vigentes_grex[_clave_rut(fila['RUT'])].append(fila)

        # 2. Vigentes de la intranet por RUT.
        intranet = {}
        for colab in Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).select_related('faena', 'cargo_estandar'):
            intranet[_clave_rut(colab.rut)] = colab

        cambios = []       # (colab, fila_grex, campo, antes, despues)
        sin_equivalencia = defaultdict(list)  # (campo, valor_grex) -> [rut]
        omitidos = []      # (rut, nombre, motivo)
        grupos = defaultdict(list)  # datos_modificacion congelado -> [rut]

        for clave, filas in vigentes_grex.items():
            fila = filas[0]
            nombre = (fila.get('NOMBRES', ''), fila.get('PRIMER APELLIDO', ''), fila.get('SEGUNDO APELLIDO', ''))
            if len(filas) > 1:
                omitidos.append((fila['RUT'], nombre, 'RUT repetido entre los vigentes de GREX'))
                continue
            if normalizar_texto_match(fila.get('ROL PRIVADO')) in ('SI', 'S'):
                omitidos.append((fila['RUT'], nombre, 'Rol privado en GREX'))
                continue
            colab = intranet.get(clave)
            if colab is None:
                omitidos.append((fila['RUT'], nombre, 'No esta vigente en la intranet'))
                continue
            if colab.rol_privado:
                omitidos.append((colab.rut, nombre, 'Rol privado en la intranet'))
                continue

            datos = {}
            for campo in campos:
                valor = fila.get(ETIQUETAS[campo], '')
                if not valor:
                    continue  # un vacio en GREX nunca borra el dato de la intranet
                resultado = self._comparar(campo, colab, valor)
                if resultado is None:
                    continue
                if resultado == 'SIN EQUIVALENCIA':
                    sin_equivalencia[(campo, valor)].append(colab.rut)
                    continue
                clave_dato, valor_nuevo, antes, despues = resultado
                datos[clave_dato] = valor_nuevo
                cambios.append((colab, campo, antes, despues))
            if datos:
                grupos[tuple(sorted(datos.items()))].append(colab.rut)

        no_en_grex = [c for k, c in intranet.items() if k not in vigentes_grex and not c.rol_privado]
        for colab in no_en_grex:
            omitidos.append((colab.rut, (colab.nombres or '', colab.primer_apellido or '', colab.segundo_apellido or ''),
                             'Vigente en la intranet pero no en GREX (no se toca)'))

        personas = len({c.pk for c, *_ in cambios})
        self.stdout.write(self.style.MIGRATE_HEADING('Sincronizacion con GREX'))
        self.stdout.write(f'  Archivo: {ruta}')
        self.stdout.write(f'  Vigentes GREX: {len(vigentes_grex)} | vigentes intranet: {len(intranet)}')
        conteo = Counter(campo for _, campo, *_ in cambios)
        for campo in campos:
            sin_eq = sum(len(v) for (c, _), v in sin_equivalencia.items() if c == campo)
            self.stdout.write(f'  {ETIQUETAS[campo]:<8} cambios: {conteo[campo]:>4} | sin equivalencia en catalogo: {sin_eq}')
        self.stdout.write(f'  Personas con cambios: {personas} | omitidos: {len(omitidos)}')
        if sin_equivalencia:
            self.stdout.write(self.style.WARNING('  Valores de GREX que no existen en el catalogo (no se aplican):'))
            for (campo, valor), ruts in sorted(sin_equivalencia.items(), key=lambda x: -len(x[1])):
                self.stdout.write(f'    {ETIQUETAS[campo]:<8} {len(ruts):>4}  {valor}')

        resultados = {}
        if opciones['aplicar'] and cambios:
            if not opciones['sin_confirmar']:
                respuesta = input(f'\nSe modificaran {personas} fichas ({len(cambios)} cambios). Escriba SI para aplicar: ')
                if respuesta.strip().upper() != 'SI':
                    raise CommandError('Cancelado: no se aplico ningun cambio.')
            motivo = f'Sincronizacion con GREX ({os.path.basename(ruta)})'
            for datos_congelados, ruts in grupos.items():
                respuesta = aplicar_modificacion_masiva_colaboradores(
                    ruts, dict(datos_congelados), usuario=usuario, motivo=motivo,
                    genera_anexo=opciones['con_anexo'],
                )
                for fila_det in respuesta.get('detalle', []):
                    resultados[_clave_rut(fila_det['rut'])] = (fila_det['resultado'], fila_det.get('detalle', ''))
            resumen = Counter(r for r, _ in resultados.values())
            estilo = self.style.SUCCESS if not resumen.get('ERROR') else self.style.ERROR
            self.stdout.write(estilo(f'\nAplicado: {dict(resumen)}'))
        elif not opciones['aplicar']:
            self.stdout.write(self.style.NOTICE('\nSimulacion: no se modifico nada. Revise el reporte y vuelva a correr con --aplicar.'))

        ruta_reporte = opciones['reporte'] or os.path.join(
            os.path.dirname(os.path.abspath(ruta)),
            f'sincronizacion_grex_{datetime.now():%Y%m%d_%H%M%S}.xlsx',
        )
        self._escribir_reporte(ruta_reporte, cambios, sin_equivalencia, omitidos, resultados, opciones['aplicar'])
        self.stdout.write(f'Reporte: {ruta_reporte}')

    def _comparar(self, campo, colab, valor_grex):
        """
        Devuelve None si no hay cambio, 'SIN EQUIVALENCIA' si el valor de GREX
        no existe en el catalogo, o (clave, valor_nuevo, antes, despues).
        """
        if campo == 'cargo':
            destino = resolver_cargo_estandar(valor_grex)
            if destino is None:
                return 'SIN EQUIVALENCIA'
            actual = colab.cargo_estandar or resolver_cargo_estandar(colab.cargo)
            if actual is not None and actual.pk == destino.pk:
                return None
            if normalizar_texto_match(colab.cargo) == destino.nombre_normalizado:
                return None
            return 'cargo', destino.nombre, colab.cargo or '', destino.nombre
        if campo == 'turno':
            destino = resolver_turno_estandar(valor_grex)
            if destino is None:
                return 'SIN EQUIVALENCIA'
            if normalizar_texto_match(colab.turno) == destino.nombre_normalizado:
                return None
            return 'turno', destino.nombre_turno, colab.turno or '', destino.nombre_turno
        if campo == 'seccion':
            destino = resolver_seccion_estandar(valor_grex)
            if destino is None:
                return 'SIN EQUIVALENCIA'
            if normalizar_texto_match(colab.seccion) == destino.nombre_normalizado:
                return None
            return 'seccion', destino.nombre, colab.seccion or '', destino.nombre
        if campo == 'faena':
            destino = resolver_faena_estandar(valor_grex, colab.temporada_id) or resolver_faena_estandar(valor_grex)
            if destino is None:
                return 'SIN EQUIVALENCIA'
            if colab.faena_id == destino.pk:
                return None
            return 'faena_id', str(destino.pk), str(colab.faena) if colab.faena else '', destino.nombre
        return None

    def _escribir_reporte(self, ruta, cambios, sin_equivalencia, omitidos, resultados, aplicado):
        libro = openpyxl.Workbook()
        relleno = PatternFill('solid', fgColor='001E3D')
        fuente = Font(bold=True, color='FFFFFF')

        def hoja(titulo, encabezados, anchos):
            ws = libro.create_sheet(titulo)
            ws.append(encabezados)
            for celda in ws[1]:
                celda.fill = relleno
                celda.font = fuente
                celda.alignment = Alignment(vertical='center', wrap_text=True)
            for indice, ancho in enumerate(anchos):
                ws.column_dimensions[openpyxl.utils.get_column_letter(indice + 1)].width = ancho
            ws.freeze_panes = 'A2'
            return ws

        libro.remove(libro.active)
        ws = hoja('Cambios', ['RUT', 'NOMBRES', 'APELLIDO PATERNO', 'APELLIDO MATERNO', 'CAMPO',
                              'INTRANET (ANTES)', 'GREX (DESPUES)', 'RESULTADO', 'DETALLE'],
                  (13, 24, 18, 18, 10, 40, 40, 14, 40))
        for colab, campo, antes, despues in sorted(cambios, key=lambda c: (c[1], c[2], c[3], c[0].primer_apellido or '')):
            resultado, detalle = resultados.get(_clave_rut(colab.rut), ('SIMULADO', '')) if aplicado else ('SIMULADO', '')
            ws.append([formatear_rut(colab.rut) or colab.rut, colab.nombres or '', colab.primer_apellido or '',
                       colab.segundo_apellido or '', ETIQUETAS[campo], antes, despues, resultado, detalle])
        ws.auto_filter.ref = ws.dimensions

        ws = hoja('Sin equivalencia', ['CAMPO', 'VALOR EN GREX', 'PERSONAS', 'RUTS'], (10, 60, 10, 80))
        for (campo, valor), ruts in sorted(sin_equivalencia.items(), key=lambda x: (x[0][0], -len(x[1]))):
            ws.append([ETIQUETAS[campo], valor, len(ruts), ', '.join(ruts)])

        ws = hoja('Omitidos', ['RUT', 'NOMBRES', 'APELLIDO PATERNO', 'APELLIDO MATERNO', 'MOTIVO'], (13, 24, 18, 18, 55))
        for rut, (nombres, paterno, materno), motivo in omitidos:
            ws.append([rut, nombres, paterno, materno, motivo])
        libro.save(ruta)
