from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from core.auth_backends import resolver_usuario_por_identificador
from core.mobile_auth import roles_movil
from apps.administracion_finanzas.rrhh.rut import es_rut_valido, formatear_rut, rut_variantes


class Command(BaseCommand):
    help = (
        'Muestra, para un RUT, la cuenta con la que inicia sesión en la app BOPS Móvil, '
        'el perfil que verá (chofer, guardia, gestión, colaborador) y su estado en el '
        'reconocimiento facial. Solo lee datos; no modifica nada.'
    )

    def add_arguments(self, parser):
        parser.add_argument('rut', help='RUT de la persona, con o sin puntos y guión.')

    def handle(self, *args, **options):
        rut = options['rut'].strip()
        if not es_rut_valido(rut):
            raise CommandError(f'El RUT {rut} no es válido.')
        variantes = rut_variantes(rut)
        self._titulo(f'Diagnóstico app móvil para {formatear_rut(rut)}')

        self._cuenta(rut, variantes)
        self._conductor(variantes)
        self._facial(variantes)

    def _titulo(self, texto):
        self.stdout.write(self.style.MIGRATE_HEADING(f'\n{texto}'))

    def _cuenta(self, rut, variantes):
        self._titulo('1. Cuenta de usuario')
        cuenta = resolver_usuario_por_identificador(rut)
        if not cuenta:
            self.stdout.write(self.style.ERROR('No existe una cuenta para este RUT: no puede iniciar sesión en la app.'))
            return

        self.stdout.write(f'Inicia sesión con: id={cuenta.id} usuario={cuenta.username} activo={self._si_no(cuenta.is_active)}')
        if cuenta.username not in variantes:
            self.stdout.write(self.style.WARNING('El nombre de usuario no es su RUT (la cuenta se resolvió por correo o nombre).'))

        for otra in User.objects.filter(username__in=variantes).exclude(pk=cuenta.pk):
            grupos = ', '.join(otra.groups.values_list('name', flat=True)) or 'ninguno'
            self.stdout.write(self.style.WARNING(f'Cuenta duplicada con el mismo RUT: id={otra.id} usuario={otra.username} grupos={grupos}'))

        perfil_seguridad = getattr(cuenta, 'security_profile', None)
        if perfil_seguridad and perfil_seguridad.usar_permisos_personalizados:
            self.stdout.write('Permisos: personalizados (no se heredan de los grupos).')

        roles = roles_movil(cuenta)
        self.stdout.write(f"Grupos: {', '.join(roles['grupos']) or 'ninguno'}")
        self.stdout.write(
            f"Chofer: {self._si_no(roles['esChofer'])} | Guardia: {self._si_no(roles['esGuardia'])} | "
            f"Gestión: {self._si_no(roles['esAdministrativo'])} | Contenido intranet: {self._si_no(roles['tieneApp'])}"
        )
        self.stdout.write(f"Módulos: {', '.join(roles['modulosDisponibles']) or 'ninguno'}")
        self.stdout.write(self.style.SUCCESS(f'Vista en la app: {self._vista(roles)}'))

    def _conductor(self, variantes):
        self._titulo('2. Registro de Conductor (módulo Transporte)')
        from transporte.models import Conductor
        conductores = Conductor.objects.filter(rut__in=variantes)
        if not conductores:
            self.stdout.write('No está registrado como Conductor.')
        for c in conductores:
            self.stdout.write(f'Conductor id={c.id} rut={c.rut} nombre={c.nombre} activo={self._si_no(c.activo)}')

    def _facial(self, variantes):
        self._titulo('3. Reconocimiento facial')
        from accesos import facial_engine
        for ruta in (facial_engine.PATH_MODELO_DETECTOR, facial_engine.PATH_MODELO_RECONOCEDOR):
            self.stdout.write(f"Modelo {ruta.name}: {'OK' if ruta.exists() else 'FALTA'}")

        cache = facial_engine._leer_cache_disco()
        self.stdout.write(f"Rostros enrolados en el servidor: {len(cache['embeddings'])}")
        if not cache['embeddings']:
            self.stdout.write(self.style.WARNING('El caché está vacío: ejecute "python manage.py sincronizar_rostros".'))

        if any(r in cache['embeddings'] for r in variantes):
            self.stdout.write(self.style.SUCCESS('Esta persona está enrolada: puede ser reconocida.'))
        elif any(r in cache['fallidos'] for r in variantes):
            self.stdout.write(self.style.WARNING('Su foto no tiene un rostro detectable: hay que reemplazarla.'))
        else:
            self.stdout.write(self.style.WARNING('No está enrolada (sin foto en su ficha o falta sincronizar).'))

    @staticmethod
    def _si_no(valor):
        return 'sí' if valor else 'no'

    @staticmethod
    def _vista(roles):
        operativo_exclusivo = (roles['esChofer'] or roles['esGuardia']) and not roles['tieneApp']
        if operativo_exclusivo and roles['esGuardia']:
            return 'Garita y Portería (guardia exclusivo)'
        if operativo_exclusivo and roles['esChofer']:
            return 'Panel Conductor (chofer exclusivo): puede iniciar recorridos'
        if roles['esChofer']:
            return 'Intranet completa + pestaña Recorridos en modo Panel Chofer: puede iniciar recorridos'
        if roles['esAdministrativo']:
            return 'Intranet completa + pestaña Módulos (gestión)'
        return 'Colaborador: Minuta, Noticias y Recorridos como pasajero (NO puede iniciar recorridos)'
