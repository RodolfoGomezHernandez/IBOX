"""
Comando para sincronizar y enriquecer los datos de Colaboradores de Dotación
hacia los registros de Candidatos de Reclutamiento (tanto postulantes como candidatos).

Garantiza que toda información previa (bancaria, previsión, tallas, contacto de
emergencia y fotografías) esté disponible en las fichas del mantenedor.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.rrhh.rut import rut_variantes
from apps.administracion_finanzas.personas.models import Candidato
from apps.administracion_finanzas.personas.servicios import sincronizar_datos_colaborador_en_candidato


class Command(BaseCommand):
    help = 'Sincroniza y traslada datos históricos de Colaborador a Candidato'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Iniciando sincronización de Colaboradores hacia Candidatos..."))

        total_colaboradores = Colaborador.objects.count()
        actualizados = 0
        creados = 0

        with transaction.atomic():
            for colab in Colaborador.objects.all():
                variantes = rut_variantes(colab.rut)
                candidato = Candidato.objects.filter(rut__in=variantes).first()

                if candidato:
                    modificado = sincronizar_datos_colaborador_en_candidato(candidato, colab, guardar=True)
                    if modificado:
                        actualizados += 1
                else:
                    estado_ficha = 'VIGENTE' if colab.estado == Colaborador.Estado.VIGENTE else 'FINIQUITADO'
                    estado_proceso = 'CONTRATADO' if colab.estado == Colaborador.Estado.VIGENTE else 'NUEVO'
                    
                    nuevo_candidato = Candidato(
                        rut=colab.rut,
                        origen_postulacion='FINIQUITADO' if estado_ficha == 'FINIQUITADO' else 'MANUAL',
                        estado_ficha=estado_ficha,
                        estado=estado_proceso,
                        solicitud_asociada=None,
                        recomendable=not colab.bloqueado,
                        motivo_bloqueo=colab.motivo_bloqueo or '',
                    )
                    nuevo_candidato.save()
                    sincronizar_datos_colaborador_en_candidato(nuevo_candidato, colab, guardar=True)
                    creados += 1

        self.stdout.write(self.style.SUCCESS(
            f"Sincronización finalizada exitosamente:\n"
            f" - Total colaboradores procesados: {total_colaboradores}\n"
            f" - Candidatos/Postulantes existentes actualizados con datos: {actualizados}\n"
            f" - Nuevas fichas creadas en Base General desde colaboradores históricos: {creados}"
        ))
