import sys
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.administracion_finanzas.rrhh.models import Colaborador, normalizar_texto_match

class Command(BaseCommand):
    help = 'Estandariza los datos de texto de todos los colaboradores existentes (mayusculas, sin acentos ni caracteres especiales).'

    def handle(self, *args, **options):
        colaboradores = Colaborador.objects.all()
        total = colaboradores.count()
        actualizados = 0

        self.stdout.write(f"Iniciando estandarizacion de {total} colaboradores...")

        # Lista de campos de texto a normalizar
        campos_texto = [
            'nombre_completo',
            'sexo',
            'tipo_contrato',
            'estado_civil',
            'nacionalidad',
            'comuna',
            'ciudad',
            'direccion',
            'escolaridad',
            'turno',
            'centro_costo',
            'codigo_ficha',
            'seccion',
        ]

        with transaction.atomic():
            for colaborador in colaboradores:
                cambiado = False
                for campo in campos_texto:
                    valor_actual = getattr(colaborador, campo)
                    if valor_actual:
                        valor_normalizado = normalizar_texto_match(valor_actual)
                        if valor_actual != valor_normalizado:
                            setattr(colaborador, campo, valor_normalizado)
                            cambiado = True
                
                if cambiado:
                    # Guardamos el colaborador, update_fields puede ayudar a la velocidad
                    # pero como 'save' en Colaborador procesa otros campos como area, cargo, 
                    # lo llamamos completo para que mantenga toda su logica.
                    colaborador.save()
                    actualizados += 1
                    
                    if actualizados % 100 == 0:
                        self.stdout.write(f"Procesados {actualizados} registros modificados...")

        self.stdout.write(self.style.SUCCESS(f"Proceso finalizado. Se estandarizaron {actualizados} registros de {total} totales."))
