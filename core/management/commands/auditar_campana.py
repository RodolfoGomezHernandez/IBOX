"""Auditoria previa/posterior al deploy de campañas de evaluacion.

Por defecto NO escribe nada: solo reporta el estado. Cada accion de escritura
esta detras de una bandera explicita.

Uso tipico:

    # 1. Antes de migrar / despues de migrar: ver el estado real
    python manage.py auditar_campana

    # 2. Crear la campaña con sus dimensiones (idempotente)
    python manage.py auditar_campana --crear-campana "Evaluacion 2026" --apply

    # 3. Enganchar formularios existentes a la campaña
    python manage.py auditar_campana --campana-id 1 --asignar-formularios 12,13 --apply

    # 4. Proponer/aplicar la dimension de cada seccion segun el nombre
    python manage.py auditar_campana --campana-id 1 --mapear-dimensiones --apply
"""

import unicodedata

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import (
    EvaluationCampaign,
    EvaluationDimension,
    EvaluationForm,
    EvaluationQuestion,
    EvaluationSection,
    EvaluationSectionItem,
    EvaluationTaskSubmission,
)

# Estructura objetivo de la campaña. Debe sumar 100.
DIMENSIONES_OBJETIVO = (
    ('INDICADORES DEL AREA', 40),
    ('INDICADORES INDIVIDUALES', 30),
    ('INDICADORES CORE', 30),
)


def _normalizar(texto):
    """Compara nombres ignorando tildes, mayusculas y espacios repetidos."""
    limpio = unicodedata.normalize('NFKD', str(texto or ''))
    limpio = ''.join(c for c in limpio if not unicodedata.combining(c))
    return ' '.join(limpio.upper().split())


class Command(BaseCommand):
    help = 'Audita (y opcionalmente repara) la organizacion de campañas, dimensiones y sub-dimensiones.'

    def add_arguments(self, parser):
        parser.add_argument('--campana-id', type=int, help='ID de la campaña a auditar.')
        parser.add_argument('--crear-campana', metavar='TITULO', help='Crea la campaña con las dimensiones objetivo.')
        parser.add_argument('--asignar-formularios', metavar='IDS', help='IDs de formularios a enganchar, separados por coma.')
        parser.add_argument('--mapear-dimensiones', action='store_true', help='Asigna dimension a cada seccion segun su titulo.')
        parser.add_argument('--apply', action='store_true', help='Ejecuta los cambios. Sin esto todo es simulacion.')

    # ------------------------------------------------------------------ utils

    def _ok(self, msg):
        self.stdout.write(self.style.SUCCESS(f'  OK   {msg}'))

    def _warn(self, msg):
        self.stdout.write(self.style.WARNING(f'  AVISO {msg}'))

    def _err(self, msg):
        self.stdout.write(self.style.ERROR(f'  ALERTA {msg}'))

    def _titulo(self, msg):
        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING(msg))

    # ------------------------------------------------------------------ main

    def handle(self, *args, **options):
        self.apply = options['apply']
        if not self.apply:
            self.stdout.write(self.style.NOTICE(
                'MODO SIMULACION: no se escribira nada. Agrega --apply para ejecutar.'
            ))

        suma = sum(peso for _n, peso in DIMENSIONES_OBJETIVO)
        if suma != 100:
            raise CommandError(f'DIMENSIONES_OBJETIVO suma {suma}%, deberia sumar 100%.')

        campana = None
        if options['crear_campana']:
            campana = self._crear_campana(options['crear_campana'])
        elif options['campana_id']:
            campana = EvaluationCampaign.objects.filter(pk=options['campana_id']).first()
            if campana is None:
                raise CommandError(f'No existe la campaña {options["campana_id"]}.')

        if options['asignar_formularios']:
            if campana is None:
                raise CommandError('--asignar-formularios requiere --campana-id o --crear-campana.')
            self._asignar_formularios(campana, options['asignar_formularios'])

        if options['mapear_dimensiones']:
            if campana is None:
                raise CommandError('--mapear-dimensiones requiere --campana-id o --crear-campana.')
            self._mapear_dimensiones(campana)

        self._reporte_global(campana)

        if not self.apply:
            self.stdout.write('')
            self.stdout.write(self.style.NOTICE('Fin de la simulacion. Nada fue modificado.'))

    # ------------------------------------------------------------- acciones

    def _crear_campana(self, titulo):
        self._titulo(f'Campaña "{titulo}"')
        campana = EvaluationCampaign.objects.filter(title=titulo).first()
        if campana:
            self._ok(f'Ya existe (id={campana.id}), se reutiliza.')
        else:
            self.stdout.write(f'  -> crear campaña "{titulo}"')
            if self.apply:
                campana = EvaluationCampaign.objects.create(title=titulo)
                self._ok(f'Creada con id={campana.id}.')
            else:
                return None

        for nombre, peso in DIMENSIONES_OBJETIVO:
            existente = next(
                (d for d in campana.dimensions.all() if _normalizar(d.name) == _normalizar(nombre)),
                None,
            )
            if existente:
                if int(existente.weight_percentage) != peso:
                    self.stdout.write(f'  -> ajustar "{existente.name}" de {existente.weight_percentage}% a {peso}%')
                    if self.apply:
                        existente.weight_percentage = peso
                        existente.save(update_fields=['weight_percentage'])
                else:
                    self._ok(f'Dimension "{nombre}" ya existe con {peso}%.')
            else:
                self.stdout.write(f'  -> crear dimension "{nombre}" ({peso}%)')
                if self.apply:
                    EvaluationDimension.objects.create(campaign=campana, name=nombre, weight_percentage=peso)
        return campana

    def _asignar_formularios(self, campana, ids_texto):
        self._titulo('Enganchar formularios a la campaña')
        try:
            ids = [int(x.strip()) for x in ids_texto.split(',') if x.strip()]
        except ValueError:
            raise CommandError('--asignar-formularios espera IDs numericos separados por coma.')

        for form in EvaluationForm.objects.filter(pk__in=ids):
            if form.campaign_id == campana.id:
                self._ok(f'[{form.id}] "{form.title}" ya pertenece a la campaña.')
                continue
            if form.campaign_id:
                self._warn(f'[{form.id}] "{form.title}" ya estaba en la campaña {form.campaign_id}; se movera.')
            self.stdout.write(f'  -> [{form.id}] "{form.title}" --> campaña {campana.id}')
            if self.apply:
                form.campaign = campana
                form.save(update_fields=['campaign'])

        faltantes = set(ids) - set(EvaluationForm.objects.filter(pk__in=ids).values_list('id', flat=True))
        for missing in sorted(faltantes):
            self._err(f'No existe el formulario {missing}.')

    def _mapear_dimensiones(self, campana):
        self._titulo('Mapear secciones -> dimensiones (por nombre)')
        dimensiones = {_normalizar(d.name): d for d in campana.dimensions.all()}
        if not dimensiones:
            self._err('La campaña no tiene dimensiones configuradas.')
            return

        secciones = EvaluationSection.objects.filter(
            evaluation_form__campaign=campana
        ).select_related('evaluation_form', 'dimension')

        for seccion in secciones:
            if seccion.dimension_id:
                self._ok(f'"{seccion.title}" ya apunta a "{seccion.dimension.name}".')
                continue
            match = dimensiones.get(_normalizar(seccion.title))
            if match is None:
                self._warn(
                    f'"{seccion.title}" (form {seccion.evaluation_form_id}) sin coincidencia automatica. '
                    f'Asignala a mano en el constructor.'
                )
                continue
            self.stdout.write(f'  -> "{seccion.title}" --> dimension "{match.name}" ({match.weight_percentage}%)')
            if self.apply:
                seccion.dimension = match
                campos = ['dimension']
                # El peso se hereda solo si el formulario usa ponderacion.
                if seccion.evaluation_form.use_weighting:
                    seccion.weight_percentage = match.weight_percentage
                    campos.append('weight_percentage')
                seccion.save(update_fields=campos)

    # ------------------------------------------------------------- reporte

    def _reporte_global(self, campana):
        self._titulo('Estado general')

        sin_campana = EvaluationForm.objects.filter(campaign__isnull=True).count()
        if sin_campana:
            self._warn(f'{sin_campana} formulario(s) sin campaña asignada.')
        else:
            self._ok('Todos los formularios pertenecen a una campaña.')

        if campana is None:
            self.stdout.write('  (sin campaña objetivo: se omiten las revisiones especificas)')
            self._revisar_integridad_respuestas(None)
            return

        formularios = list(campana.evaluation_forms.all())
        self.stdout.write(f'  Campaña "{campana.title}" (id={campana.id}) con {len(formularios)} formulario(s).')

        # --- Riesgo alto: use_weighting mixto vuelve invisibles a los formularios sin peso
        modos = {bool(f.use_weighting) for f in formularios}
        if len(modos) > 1:
            self._err(
                'use_weighting INCONSISTENTE entre formularios de la campaña. '
                'En modo ponderado los formularios con peso 0 desaparecen del calculo. '
                'Deja todos en el mismo modo antes de publicar resultados:'
            )
            for f in formularios:
                estado = 'ON' if f.use_weighting else 'OFF'
                self.stdout.write(f'      [{f.id}] {f.title}: {estado}')
        elif modos:
            self._ok(f'use_weighting consistente ({"ON" if modos.pop() else "OFF"}) en todos los formularios.')

        # --- Pesos de dimensiones
        total = sum(float(d.weight_percentage) for d in campana.dimensions.all())
        if campana.dimensions.exists() and abs(total - 100) > 0.01:
            self._warn(f'Las dimensiones suman {total}%, no 100%.')
        elif campana.dimensions.exists():
            self._ok('Las dimensiones suman 100%.')

        # --- Cobertura de la estructura
        secciones = EvaluationSection.objects.filter(evaluation_form__campaign=campana)
        sin_dim = secciones.filter(dimension__isnull=True).count()
        if sin_dim:
            self._warn(f'{sin_dim} de {secciones.count()} seccion(es) sin dimension asignada (se agrupan por titulo).')
        else:
            self._ok(f'Las {secciones.count()} seccion(es) tienen dimension.')

        items = EvaluationSectionItem.objects.filter(section__evaluation_form__campaign=campana)
        sin_sub = items.filter(sub_dimension__isnull=True).count()
        if sin_sub:
            self._warn(f'{sin_sub} de {items.count()} item(s) sin sub-dimension asignada.')
        else:
            self._ok(f'Los {items.count()} item(s) tienen sub-dimension.')

        self._revisar_integridad_respuestas(campana)

    def _revisar_integridad_respuestas(self, campana):
        """Detecta respuestas historicas cuya etiqueta ya no existe entre las opciones.

        El puntaje se resuelve emparejando el TEXTO de la opcion guardada en
        answers_payload contra las opciones configuradas. Si alguien renombro una
        opcion, esas respuestas dejan de puntuar en silencio.
        """
        self._titulo('Integridad de respuestas historicas')

        envios = EvaluationTaskSubmission.objects.all()
        if campana is not None:
            envios = envios.filter(evaluation_form__campaign=campana)
        envios = list(envios.only('id', 'answers_payload', 'evaluation_form_id'))

        if not envios:
            self._ok('No hay respuestas registradas todavia.')
            return

        preguntas = {}
        qs = EvaluationQuestion.objects.filter(
            question_type=EvaluationQuestion.QuestionType.CHOICE
        ).prefetch_related('options')
        if campana is not None:
            qs = qs.filter(evaluation_form__campaign=campana)
        for pregunta in qs:
            etiquetas = {_normalizar(o.label) for o in pregunta.options.all()}
            configuradas = pregunta.settings.get('option_scores') if isinstance(pregunta.settings, dict) else None
            if isinstance(configuradas, dict):
                etiquetas |= {_normalizar(k) for k in configuradas.keys()}
            preguntas[pregunta.id] = etiquetas

        huerfanas = []
        for envio in envios:
            payload = envio.answers_payload if isinstance(envio.answers_payload, dict) else {}
            for clave, valor in payload.items():
                if not clave.startswith('q_'):
                    continue
                try:
                    qid = int(clave[2:])
                except ValueError:
                    continue
                validas = preguntas.get(qid)
                if not validas:
                    continue
                elegidas = valor if isinstance(valor, list) else [valor]
                for elegida in elegidas:
                    if not str(elegida or '').strip():
                        continue
                    if _normalizar(elegida) not in validas:
                        huerfanas.append((envio.id, qid, elegida))

        self.stdout.write(f'  Revisados {len(envios)} envio(s) sobre {len(preguntas)} pregunta(s) de opcion multiple.')
        if huerfanas:
            self._err(f'{len(huerfanas)} respuesta(s) ya no coinciden con ninguna opcion configurada:')
            for envio_id, qid, valor in huerfanas[:15]:
                self.stdout.write(f'      envio {envio_id}, pregunta {qid}: "{valor}"')
            if len(huerfanas) > 15:
                self.stdout.write(f'      ... y {len(huerfanas) - 15} mas.')
            self.stdout.write(
                '      Causa habitual: se renombro el texto de una opcion despues de recibir respuestas.'
            )
        else:
            self._ok('Todas las respuestas de opcion multiple siguen emparejando con sus opciones.')
