from django.core.management.base import BaseCommand

from apps.administracion_finanzas.personas.models import Candidato
from apps.administracion_finanzas.personas.telefono import normalizar_telefono_chile


class Command(BaseCommand):
    help = (
        "Normaliza los teléfonos de todos los Candidatos al formato de WhatsApp "
        "(56XXXXXXXXX). Los que no se puedan reconocer como celular chileno "
        "quedan listados para corrección manual."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--aplicar',
            action='store_true',
            help='Guarda los cambios en la base de datos. Sin esta bandera solo se simula (dry-run).',
        )

    def handle(self, *args, **options):
        aplicar = options['aplicar']
        candidatos = Candidato.objects.exclude(telefono='').order_by('id')

        corregidos = []
        invalidos = []
        sin_cambios = 0

        for candidato in candidatos:
            normalizado = normalizar_telefono_chile(candidato.telefono)
            if not normalizado:
                invalidos.append(candidato)
                continue
            if normalizado != candidato.telefono:
                corregidos.append((candidato, candidato.telefono, normalizado))
                if aplicar:
                    candidato.telefono = normalizado
                    candidato.save(update_fields=['telefono'])
            else:
                sin_cambios += 1

        self.stdout.write(self.style.SUCCESS(f"Candidatos revisados: {candidatos.count()}"))
        self.stdout.write(f"  Ya en formato correcto: {sin_cambios}")
        self.stdout.write(self.style.WARNING(f"  {'Corregidos' if aplicar else 'A corregir'}: {len(corregidos)}"))
        for candidato, antes, despues in corregidos:
            self.stdout.write(f"    #{candidato.id} {candidato.nombre_completo or candidato.rut}: '{antes}' -> '{despues}'")

        self.stdout.write(self.style.ERROR(f"  Sin poder determinar un celular válido: {len(invalidos)}"))
        for candidato in invalidos:
            self.stdout.write(f"    #{candidato.id} {candidato.nombre_completo or candidato.rut}: '{candidato.telefono}' (revisar manualmente)")

        if not aplicar and corregidos:
            self.stdout.write(self.style.WARNING("\nEsto fue una simulación. Ejecuta con --aplicar para guardar los cambios."))
