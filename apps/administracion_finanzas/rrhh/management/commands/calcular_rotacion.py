# pyrefly: ignore [missing-import]
from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.administracion_finanzas.rrhh.models import Colaborador, RotacionMensual
from datetime import date, timedelta
import calendar

class Command(BaseCommand):
    help = 'Calcula y guarda la rotacion mensual automaticamente'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, help='Año para el calculo')
        parser.add_argument('--month', type=int, help='Mes para el calculo')

    def handle(self, *args, **options):
        # Determinar el mes a calcular (por defecto, el mes pasado si es principio de mes, o el actual si es fin de mes)
        # Como dicen "a fin de mes a las 18:00", el calculo es sobre el mes ACTUAL.
        hoy = timezone.now().date()
        year = options.get('year') or hoy.year
        month = options.get('month') or hoy.month

        # Fechas del mes
        _, last_day = calendar.monthrange(year, month)
        fecha_inicio_mes = date(year, month, 1)
        fecha_fin_mes = date(year, month, last_day)

        # 1. Desvinculaciones (Finiquitados en este mes)
        # Asumiendo que se actualiza el estado y fecha_termino_contrato
        desvinculados = Colaborador.objects.filter(
            estado='FINIQUITADO',
            fecha_termino_contrato__year=year,
            fecha_termino_contrato__month=month
        ).count()

        # 2. Dotacion a inicio de mes: Vigentes ingresados antes del inicio del mes, 
        #    más los que fueron finiquitados durante o despues de este mes
        dotacion_inicio = Colaborador.objects.filter(
            fecha_ingreso__lt=fecha_inicio_mes
        ).exclude(
            estado='FINIQUITADO', 
            fecha_termino_contrato__lt=fecha_inicio_mes
        ).count()

        # 3. Dotacion a fin de mes
        dotacion_fin = Colaborador.objects.filter(
            fecha_ingreso__lte=fecha_fin_mes
        ).exclude(
            estado='FINIQUITADO', 
            fecha_termino_contrato__lte=fecha_fin_mes
        ).count()

        # Evitar division por cero
        promedio_dotacion = (dotacion_inicio + dotacion_fin) / 2.0
        
        if promedio_dotacion > 0:
            porcentaje_rotacion = (desvinculados / promedio_dotacion) * 100
        else:
            porcentaje_rotacion = 0.0

        # Guardar en base de datos
        rotacion, created = RotacionMensual.objects.update_or_create(
            anio=year,
            mes=month,
            defaults={'porcentaje': round(porcentaje_rotacion, 2)}
        )

        accion = "Creado" if created else "Actualizado"
        mensaje = f"{accion} registro de Rotacion Mensual para {month}/{year}: {round(porcentaje_rotacion, 2)}% (Desvinculados: {desvinculados}, Promedio: {promedio_dotacion})"
        
        self.stdout.write(self.style.SUCCESS(mensaje))
