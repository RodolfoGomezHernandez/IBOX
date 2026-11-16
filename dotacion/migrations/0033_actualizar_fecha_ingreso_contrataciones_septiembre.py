from datetime import date
from django.db import migrations

RUTS_CONTRATACIONES_SEPTIEMBRE = [
    '10.321.483-1',
    '11.538.045-1',
    '11.953.030-K',
    '12.726.972-6',
    '12.997.142-8',
    '13.351.997-1',
    '13.652.893-9',
    '14.014.909-8',
    '14.051.637-6',
    '14.248.851-5',
    '14.295.747-7',
    '15.132.320-0',
    '15.441.467-3',
    '15.631.615-6',
    '16.157.983-1',
    '16.289.931-7',
    '16.373.029-4',
    '16.858.625-6',
    '17.154.873-K',
    '17.442.657-0',
    '17.868.002-1',
    '17.895.524-1',
    '18.252.912-5',
    '18.253.392-0',
    '18.253.727-6',
    '18.402.398-9',
    '18.560.986-3',
    '18.576.727-2',
    '18.588.309-4',
    '18.594.790-4',
    '18.806.710-7',
    '18.884.747-1',
    '18.884.836-2',
    '19.007.343-2',
    '19.008.559-7',
    '19.129.128-K',
    '19.129.477-7',
    '19.307.666-1',
    '19.446.533-5',
    '19.521.870-6',
    '19.611.164-6',
    '19.837.981-6',
    '20.025.524-0',
    '20.109.139-K',
    '20.268.599-4',
    '20.360.431-9',
    '20.536.871-K',
    '20.573.686-7',
    '20.662.818-9',
    '20.786.954-6',
    '20.815.220-3',
    '20270265-1',
    '21.035.222-8',
    '21.521.758-2',
    '21.541.101-K',
    '21.789.953-2',
    '21.791.950-9',
    '21.795.423-1',
    '21.990.368-5',
    '22.105.872-0',
    '22.307.871-0',
    '22.316.941-4',
    '22.419.204-5',
    '27.029.306-9',
    '27.052.127-4',
    '9.743.891-9',
]


def actualizar_fecha_ingreso_septiembre(apps, schema_editor):
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    nueva_fecha = date(2026, 9, 1)

    # 1. Actualizar los 66 colaboradores de la tanda
    Colaborador.objects.filter(rut__in=RUTS_CONTRATACIONES_SEPTIEMBRE).update(
        fecha_ingreso=nueva_fecha
    )

    # 2. Por seguridad en produccion, cualquier contratacion registrada en 2026-08-31
    Colaborador.objects.filter(fecha_ingreso=date(2026, 8, 31)).update(
        fecha_ingreso=nueva_fecha
    )


def revertir_fecha_ingreso_septiembre(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0032_vincular_perfiles_cargos_estandar'),
    ]

    operations = [
        migrations.RunPython(
            actualizar_fecha_ingreso_septiembre,
            reverse_code=revertir_fecha_ingreso_septiembre,
        ),
    ]
