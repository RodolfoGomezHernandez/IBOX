from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.administracion_finanzas.personas.views import VARIABLES_PLANTILLA_CITACION


class Command(BaseCommand):
    help = (
        "Muestra el contenido de la plantilla de citación configurada en "
        "TWILIO_CONTENT_SID: su cuerpo, sus variables y su estado de aprobación. "
        "Sirve para confirmar que el orden de VARIABLES_PLANTILLA_CITACION "
        "coincide con las variables {{1}}, {{2}}... del cuerpo aprobado."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--sid',
            default='',
            help='SID (HX...) de la plantilla. Por defecto usa TWILIO_CONTENT_SID del .env.',
        )
        parser.add_argument(
            '--listar',
            action='store_true',
            help='Lista todas las plantillas de la cuenta en vez de inspeccionar una.',
        )

    def handle(self, *args, **options):
        cuenta = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
        token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        if not cuenta or not token:
            raise CommandError('Faltan TWILIO_ACCOUNT_SID y TWILIO_AUTH_TOKEN en el .env.')

        from twilio.rest import Client
        cliente = Client(cuenta, token)

        if options['listar']:
            self._listar(cliente)
            return

        sid = options['sid'] or getattr(settings, 'TWILIO_CONTENT_SID', '')
        if not sid:
            raise CommandError(
                'No hay plantilla configurada. Define TWILIO_CONTENT_SID en el .env '
                'o pasa --sid HXxxxxxxxx. Usa --listar para ver las disponibles.'
            )

        contenido = cliente.content.v1.contents(sid).fetch()

        self.stdout.write(self.style.MIGRATE_HEADING(f"Plantilla {sid}"))
        self.stdout.write(f"  Nombre : {contenido.friendly_name}")
        self.stdout.write(f"  Idioma : {contenido.language}")

        cuerpo = self._extraer_cuerpo(contenido.types or {})
        if cuerpo:
            self.stdout.write("\n  Cuerpo aprobado:")
            for linea in cuerpo.splitlines():
                self.stdout.write(f"    {linea}")

        variables = contenido.variables or {}
        self.stdout.write(f"\n  Variables declaradas: {len(variables)}")
        for clave in sorted(variables, key=lambda k: int(k) if str(k).isdigit() else 0):
            esperada = self._nombre_esperado(clave)
            self.stdout.write(f"    {{{{{clave}}}}} = ejemplo {variables[clave]!r}  ->  el sistema envía: {esperada}")

        self._mostrar_botones(contenido.types or {})
        self._advertir_desalineacion(variables)
        self._mostrar_aprobacion(cliente, sid)

    def _listar(self, cliente):
        self.stdout.write(self.style.MIGRATE_HEADING('Plantillas de la cuenta'))
        for contenido in cliente.content.v1.contents.list(limit=50):
            self.stdout.write(f"  {contenido.sid}  {contenido.language:5}  {contenido.friendly_name}")

    def _extraer_cuerpo(self, tipos):
        for definicion in (tipos or {}).values():
            if isinstance(definicion, dict) and definicion.get('body'):
                return definicion['body']
        return ''

    def _mostrar_botones(self, tipos):
        """
        Un botón "Visit website" con URL fija manda a todos los candidatos al
        mismo enlace, sin token, y el formulario no abre. La URL tiene que
        terminar en la variable del token.
        """
        from django.urls import reverse

        acciones = []
        for definicion in (tipos or {}).values():
            if isinstance(definicion, dict):
                acciones.extend(definicion.get('actions') or [])

        if not acciones:
            return

        self.stdout.write("\n  Botones:")
        for accion in acciones:
            tipo = accion.get('type', '?')
            titulo = accion.get('title', '')
            url = accion.get('url', '')
            self.stdout.write(f"    [{tipo}] {titulo!r} -> {url or '(sin URL)'}")

            if str(tipo).upper() != 'URL':
                continue

            if '{{' not in str(url):
                self.stdout.write(self.style.ERROR(
                    '      URL FIJA: le falta la variable del token al final. Todos los '
                    'candidatos reciben el mismo enlace y el formulario no abre.'
                ))

        ruta = reverse('subir_postulacion', kwargs={'token': 'TOKEN'})
        self.stdout.write(f"\n  La ruta que espera la app es: {ruta}")
        self.stdout.write(
            "  La URL del botón debe ser esa misma base terminada en la variable del token."
        )

    def _nombre_esperado(self, clave):
        try:
            posicion = int(clave) - 1
        except (TypeError, ValueError):
            return '(sin correspondencia)'
        if 0 <= posicion < len(VARIABLES_PLANTILLA_CITACION):
            return VARIABLES_PLANTILLA_CITACION[posicion]
        return '(sin correspondencia: el sistema no manda esta variable)'

    def _advertir_desalineacion(self, variables):
        if len(variables) == len(VARIABLES_PLANTILLA_CITACION):
            return
        self.stdout.write(self.style.ERROR(
            f"\n  ATENCIÓN: la plantilla declara {len(variables)} variable(s) y el sistema "
            f"envía {len(VARIABLES_PLANTILLA_CITACION)}. WhatsApp rechazará el mensaje "
            f"(error 63028). Ajusta VARIABLES_PLANTILLA_CITACION en reclutamiento/views.py."
        ))

    def _mostrar_aprobacion(self, cliente, sid):
        try:
            aprobacion = cliente.content.v1.contents(sid).approval_fetch().fetch()
        except Exception as e:
            self.stdout.write(self.style.WARNING(f"\n  No se pudo leer el estado de aprobación: {e}"))
            return

        datos = aprobacion.whatsapp or {}

        estado = datos.get('status', 'desconocido')
        estilo = self.style.SUCCESS if str(estado).lower() == 'approved' else self.style.ERROR
        self.stdout.write(estilo(f"\n  Estado en WhatsApp: {estado}"))

        # La categoría la decide Meta, no quien crea la plantilla: puede
        # recategorizar una UTILITY a MARKETING si estima que el mensaje no
        # responde a una gestión que la persona ya pidió. No afecta la ventana
        # de 24 h (cualquier plantilla aprobada la abre), pero sí el precio y
        # la exigencia de opt-in previo.
        categoria = datos.get('category')
        if categoria:
            self.stdout.write(f"  Categoría asignada por Meta: {categoria}")

        motivo = datos.get('rejection_reason')
        if motivo and str(motivo).lower() not in ('', 'none'):
            self.stdout.write(self.style.ERROR(f"  Motivo de rechazo: {motivo}"))
