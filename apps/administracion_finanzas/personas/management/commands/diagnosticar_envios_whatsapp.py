from collections import Counter, defaultdict
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.administracion_finanzas.personas.limite_whatsapp import ESTADOS_SALIDOS, leer_mensajes_salientes, numero_destino
from apps.administracion_finanzas.personas.views import describir_error_twilio

# Dos mensajes al mismo número con menos de esta separación se consideran
# "seguidos": es el patrón que WhatsApp frena con 63018 por destinatario.
SEGUNDOS_SEGUIDOS = 60


class Command(BaseCommand):
    help = (
        "Diagnóstico de solo lectura de los envíos de WhatsApp en Twilio. "
        "Separa las dos causas del error 63018: el límite diario de "
        "conversaciones nuevas de la cuenta (muchos destinatarios distintos) "
        "y los mensajes seguidos al mismo número. No envía ni modifica nada."
    )

    def add_arguments(self, parser):
        parser.add_argument('--horas', type=int, default=24,
                            help='Ventana a revisar hacia atrás (por defecto 24 h, la del límite de Meta).')
        parser.add_argument('--numero', default='',
                            help='Muestra el historial completo de un número (ej. 56956081997).')
        parser.add_argument('--maximo', type=int, default=5000,
                            help='Tope de mensajes a leer desde Twilio (por defecto 5000).')

    def handle(self, *args, **opciones):
        cuenta = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
        token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        if not cuenta or not token:
            raise CommandError('Faltan TWILIO_ACCOUNT_SID y TWILIO_AUTH_TOKEN en el .env.')

        from twilio.rest import Client
        cliente = Client(cuenta, token)

        desde = timezone.now() - timedelta(hours=opciones['horas'])
        mensajes = leer_mensajes_salientes(cliente, desde, maximo=opciones['maximo'])
        if len(mensajes) >= opciones['maximo']:
            self.stdout.write(self.style.WARNING(
                f"Se alcanzó el tope de {opciones['maximo']} mensajes: el resumen puede quedar incompleto."
            ))

        if opciones['numero']:
            self._historial_numero(mensajes, opciones['numero'])
            return

        self._resumen(mensajes, opciones['horas'])

    def _numero(self, msg):
        return numero_destino(msg)

    def _hora(self, fecha):
        return timezone.localtime(fecha).strftime('%d-%m %H:%M:%S') if fecha else '-'

    # ------------------------------------------------------------------
    def _resumen(self, mensajes, horas):
        self.stdout.write(self.style.MIGRATE_HEADING(f"Envíos de WhatsApp de las últimas {horas} h"))
        if not mensajes:
            self.stdout.write("  No hay mensajes salientes en la ventana.")
            return

        destinatarios = {self._numero(m) for m in mensajes}
        self.stdout.write(f"  Mensajes salientes     : {len(mensajes)}")
        self.stdout.write(f"  Destinatarios distintos: {len(destinatarios)}")
        self.stdout.write(f"  Desde {self._hora(mensajes[0].date_created)} hasta {self._hora(mensajes[-1].date_created)}")

        self.stdout.write("\n  Por estado:")
        for estado, n in Counter((m.status or '?') for m in mensajes).most_common():
            self.stdout.write(f"    {estado:12} {n}")

        errores = Counter(m.error_code for m in mensajes if m.error_code)
        if errores:
            self.stdout.write("\n  Por código de error:")
            for codigo, n in errores.most_common():
                self.stdout.write(f"    [{codigo}] x{n}  {describir_error_twilio(codigo)}")

        repetidos = self._repetidos(mensajes)
        self._analizar_63018(mensajes, repetidos)

    def _repetidos(self, mensajes):
        """Números que recibieron 2+ mensajes, con la menor separación entre ellos."""
        por_numero = defaultdict(list)
        for m in mensajes:
            por_numero[self._numero(m)].append(m)

        repetidos = {}
        for numero, lista in por_numero.items():
            if len(lista) < 2:
                continue
            separaciones = [
                (b.date_created - a.date_created).total_seconds()
                for a, b in zip(lista, lista[1:])
            ]
            repetidos[numero] = (lista, min(separaciones))
        return repetidos

    def _analizar_63018(self, mensajes, repetidos):
        frenados = [m for m in mensajes if m.error_code and int(m.error_code) == 63018]

        if repetidos:
            seguidos = {n: d for n, d in repetidos.items() if d[1] < SEGUNDOS_SEGUIDOS}
            self.stdout.write(
                f"\n  Números con más de un mensaje: {len(repetidos)} "
                f"(seguidos, < {SEGUNDOS_SEGUIDOS} s: {len(seguidos)})"
            )
            for numero, (lista, minimo) in sorted(repetidos.items(), key=lambda x: x[1][1])[:20]:
                estados = ', '.join(f"{self._hora(m.date_created)} {m.status}" for m in lista)
                self.stdout.write(f"    +{numero}  x{len(lista)}  mín. {minimo:.0f} s  [{estados}]")

        self.stdout.write(self.style.MIGRATE_HEADING("\nError 63018"))
        if not frenados:
            self.stdout.write(self.style.SUCCESS("  No hubo mensajes frenados por 63018 en la ventana."))
            return

        numeros_frenados = {self._numero(m) for m in frenados}
        primero = frenados[0]

        # Un 63018 es por destinatario solo si ese número había recibido otro
        # mensaje justo antes. Que el número aparezca repetido no basta: si
        # el reclutador reintentó una hora después de que el primero fallara,
        # la repetición es consecuencia del rechazo y no su causa.
        anteriores = defaultdict(list)
        por_destinatario = []
        for m in mensajes:
            numero = self._numero(m)
            if m.error_code and int(m.error_code) == 63018 and any(
                (m.date_created - previo).total_seconds() < SEGUNDOS_SEGUIDOS
                for previo in anteriores[numero]
            ):
                por_destinatario.append(m)
            anteriores[numero].append(m.date_created)

        # Destinatarios distintos a los que sí les salió el mensaje antes del
        # primer 63018: aproxima el tope diario que Meta le tiene asignado a
        # la cuenta en este momento.
        salidos_antes = {
            self._numero(m) for m in mensajes
            if m.date_created <= primero.date_created and (m.status or '') in ESTADOS_SALIDOS
        }

        self.stdout.write(f"  Mensajes frenados         : {len(frenados)} ({len(numeros_frenados)} números distintos)")
        self.stdout.write(f"  Primer 63018              : {self._hora(primero.date_created)} -> +{self._numero(primero)}")
        self.stdout.write(f"  Último 63018              : {self._hora(frenados[-1].date_created)}")
        self.stdout.write(f"  Salidos OK antes del 1er  : {len(salidos_antes)} destinatarios distintos")
        self.stdout.write(
            f"  Por mensajes seguidos     : {len(por_destinatario)} "
            f"(mismo número con menos de {SEGUNDOS_SEGUIDOS} s de diferencia)"
        )

        self.stdout.write(self.style.MIGRATE_HEADING("\nConclusión"))
        if len(por_destinatario) >= len(frenados) / 2:
            self.stdout.write(self.style.WARNING(
                "  La mayoría de los 63018 son a números que acababan de recibir otro mensaje: "
                "es el límite por destinatario. Revisar teléfonos compartidos y reenvíos seguidos."
            ))
            return

        self.stdout.write(self.style.WARNING(
            "  Es el LÍMITE DIARIO DE CONVERSACIONES NUEVAS de la cuenta de WhatsApp (Meta). "
            f"El tope actual ronda los {len(salidos_antes)} destinatarios en 24 h. Cada cupo se "
            "libera 24 h después de la conversación que lo ocupó. El tope sube solo con volumen "
            "sostenido y buena calificación de calidad (ver WhatsApp Manager de Meta). "
            "Reintentar antes de que se liberen cupos no sirve: vuelve a fallar."
        ))
        self._calendario_liberacion(mensajes)

    def _calendario_liberacion(self, mensajes):
        """
        Cuándo vuelve a haber cupo: cada destinatario al que se le entregó un
        mensaje ocupa su cupo 24 h desde el primer envío dentro de la ventana.
        """
        primer_envio = {}
        for m in mensajes:
            if (m.status or '') in ESTADOS_SALIDOS:
                primer_envio.setdefault(self._numero(m), m.date_created)

        ahora = timezone.now()
        por_hora = Counter()
        for fecha in primer_envio.values():
            libera = timezone.localtime(fecha + timedelta(hours=24))
            if libera > ahora:
                por_hora[libera.replace(minute=0, second=0, microsecond=0)] += 1

        self.stdout.write(self.style.MIGRATE_HEADING("\nCalendario de liberación de cupos (estimado)"))
        if not por_hora:
            self.stdout.write(self.style.SUCCESS("  Ya no quedan cupos ocupados en la ventana: se puede enviar."))
            return

        acumulado = 0
        for hora in sorted(por_hora):
            acumulado += por_hora[hora]
            self.stdout.write(
                f"  {hora.strftime('%d-%m %H:00')}  +{por_hora[hora]:<4} cupos  (acumulado: {acumulado})"
            )

    def _historial_numero(self, mensajes, numero):
        buscado = ''.join(c for c in numero if c.isdigit())
        propios = [m for m in mensajes if self._numero(m).endswith(buscado[-9:])]
        self.stdout.write(self.style.MIGRATE_HEADING(f"Historial de +{buscado}"))
        if not propios:
            self.stdout.write("  Sin mensajes en la ventana.")
            return
        for m in propios:
            error = f"  [{m.error_code}] {describir_error_twilio(m.error_code, m.error_message)}" if m.error_code else ''
            self.stdout.write(f"  {self._hora(m.date_created)}  {m.sid}  {m.status}{error}")
