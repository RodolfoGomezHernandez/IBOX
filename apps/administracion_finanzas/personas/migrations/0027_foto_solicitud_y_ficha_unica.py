"""
Una ficha por persona, y el histórico de cada solicitud congelado en una foto.

Hasta acá había una ficha de candidato por solicitud más otra en la Base
General. Esa duplicación existía solo para que una solicitud conservara su
histórico, y salía cara: el estado de una misma persona podía contradecirse
entre copias (finiquitada en una fila, contratada en otra).

La migración hace tres cosas, en este orden y sin poder separarse:

1. Fotografía cada solicitud CERRADA. Es su registro definitivo y hay que
   sacarlo ANTES de tocar las fichas, o se pierde al consolidar.
2. Quita las restricciones viejas, que estorban para consolidar.
3. Consolida los duplicados dejando una ficha por RUT.

La restricción de unicidad se aplica en 0028, no acá: ver el comentario al
final de `operations`.

La consolidación borra filas. Deja en el log qué conservó y qué descartó, con
el prefijo [CONSOLIDACION], para poder auditarlo después del despliegue.
"""

import logging
import re

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

logger = logging.getLogger(__name__)

# Campos de identidad que se completan desde las fichas descartadas si la
# ganadora los tiene vacíos: la información no se pierde al fusionar.
CAMPOS_A_RELLENAR = [
    'nombres', 'primer_apellido', 'segundo_apellido', 'nombre_completo',
    'fecha_nacimiento', 'sexo', 'estado_civil', 'nacionalidad',
    'telefono', 'email', 'ciudad', 'comuna', 'sector', 'direccion', 'numero',
    'afp', 'prevision_salud', 'isapre', 'tipo_pension', 'tipo_discapacidad',
    'talla_ropa', 'numero_calzado', 'banco', 'tipo_cuenta', 'numero_cuenta',
    'contacto_emergencia_nombre', 'contacto_emergencia_parentesco',
    'contacto_emergencia_telefono',
]


def fotografiar_solicitudes_cerradas(apps, schema_editor):
    Candidato = apps.get_model('reclutamiento', 'Candidato')
    FotoSolicitud = apps.get_model('reclutamiento', 'FotoSolicitud')
    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')

    total = 0
    for solicitud in SolicitudDotacion.objects.filter(estado='CERRADA'):
        vistos = set()
        for candidato in Candidato.objects.filter(solicitud_asociada=solicitud):
            if candidato.rut in vistos:
                continue
            vistos.add(candidato.rut)

            if candidato.estado == 'CONTRATADO':
                estado_final = 'CONTRATADO'
            elif candidato.estado == 'DESCARTADO':
                estado_final = 'DESCARTADO'
            else:
                estado_final = 'NO_CONTRATADO'

            FotoSolicitud.objects.create(
                solicitud=solicitud,
                rut=candidato.rut,
                nombre_completo=candidato.nombre_completo or '',
                telefono=candidato.telefono or '',
                origen_postulacion=candidato.origen_postulacion or '',
                fue_llamado=candidato.fue_llamado,
                confirmo_asistencia=candidato.confirmo_asistencia,
                se_presento=candidato.se_presento,
                estado_final=estado_final,
            )
            total += 1

    logger.info('[CONSOLIDACION] Se fotografiaron %s participaciones en solicitudes cerradas.', total)


def elegir_ficha_ganadora(fichas):
    """
    De varias fichas de la misma persona, cuál sobrevive.

    Manda la que está en una solicitud viva: es donde la persona participa
    hoy y perderla la sacaría de un proceso en curso. Entre iguales, la más
    reciente.
    """
    def prioridad(ficha):
        en_proceso_vivo = (
            ficha.solicitud_asociada is not None
            and ficha.solicitud_asociada.estado != 'CERRADA'
        )
        return (
            0 if en_proceso_vivo else 1,
            0 if ficha.estado == 'CONTRATADO' else 1,
            -(ficha.id or 0),
        )

    return sorted(fichas, key=prioridad)[0]


def clave_rut(rut_raw):
    """
    RUT reducido a solo dígitos y K, para agrupar.

    Se agrupa por esto y no por el texto crudo porque la misma persona puede
    estar guardada como '16.123.456-7', '16123456-7' o '161234567', y esas
    tres son la misma. Agrupar por el texto tal cual dejaría duplicados vivos
    y haría fallar la restricción de 0028.

    La lógica está copiada a propósito en vez de importar dotacion.rut: una
    migración tiene que seguir corriendo igual aunque ese módulo cambie.
    """
    if rut_raw is None:
        return ''
    texto = str(rut_raw).strip().upper()
    if texto.endswith('.0'):
        texto = texto[:-2]
    return re.sub(r'[^0-9K]', '', texto)


def formato_canonico(rut_raw):
    """Mismo formato con puntos y guión que usa el resto del sistema."""
    limpio = clave_rut(rut_raw)
    if len(limpio) < 2:
        return ''
    cuerpo, dv = limpio[:-1], limpio[-1]
    try:
        cuerpo_formateado = f"{int(cuerpo):,}".replace(',', '.')
    except ValueError:
        return ''
    return f'{cuerpo_formateado}-{dv}'


def consolidar_fichas_duplicadas(apps, schema_editor):
    Candidato = apps.get_model('reclutamiento', 'Candidato')

    # Agrupar en Python: la equivalencia entre formatos de RUT no se puede
    # expresar como un GROUP BY sobre la columna tal cual está guardada.
    grupos = {}
    for ficha in Candidato.objects.select_related('solicitud_asociada'):
        clave = clave_rut(ficha.rut)
        if not clave:
            continue
        grupos.setdefault(clave, []).append(ficha)

    personas = 0
    borradas = 0

    for clave, fichas in grupos.items():
        if len(fichas) < 2:
            continue
        rut = fichas[0].rut

        ganadora = elegir_ficha_ganadora(fichas)
        perdedoras = [f for f in fichas if f.pk != ganadora.pk]

        # Completar lo que la ganadora no tenga, desde las descartadas.
        for perdedora in perdedoras:
            for campo in CAMPOS_A_RELLENAR:
                if not getattr(ganadora, campo, None) and getattr(perdedora, campo, None):
                    setattr(ganadora, campo, getattr(perdedora, campo))

            # Un "no recomendable" en cualquier copia manda sobre el resto.
            if not perdedora.recomendable:
                ganadora.recomendable = False
                ganadora.motivo_bloqueo = ganadora.motivo_bloqueo or perdedora.motivo_bloqueo

            # Las experiencias declaradas se acumulan.
            ganadora.experiencias.add(*perdedora.experiencias.all())

        # Con una sola ficha por persona ya no hay motivo para conservar
        # variantes de formato.
        canonico = formato_canonico(ganadora.rut)
        if canonico:
            ganadora.rut = canonico

        ganadora.save()

        logger.info(
            '[CONSOLIDACION] RUT %s: se conserva la ficha #%s (solicitud %s) y '
            'se descartan %s: %s',
            rut, ganadora.pk, ganadora.solicitud_asociada_id or 'BASE GENERAL',
            len(perdedoras), [f.pk for f in perdedoras],
        )

        for perdedora in perdedoras:
            perdedora.delete()
            borradas += 1
        personas += 1

    logger.info(
        '[CONSOLIDACION] Terminado: %s personas consolidadas, %s fichas duplicadas eliminadas.',
        personas, borradas,
    )


def sin_reversa(apps, schema_editor):
    """
    Las fichas duplicadas eliminadas no se pueden reconstruir. Revertir esta
    migración solo devuelve el esquema, no los datos: para eso está el
    respaldo previo al despliegue.
    """
    return


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0026_solo_whatsapp_twilio'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='FotoSolicitud',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('rut', models.CharField(max_length=12)),
                ('nombre_completo', models.CharField(blank=True, default='', max_length=200)),
                ('telefono', models.CharField(blank=True, default='', max_length=20)),
                ('origen_postulacion', models.CharField(blank=True, default='', max_length=20)),
                ('fue_llamado', models.BooleanField(default=False)),
                ('confirmo_asistencia', models.BooleanField(default=False)),
                ('se_presento', models.BooleanField(default=False)),
                ('estado_final', models.CharField(choices=[('CONTRATADO', 'Contratado'), ('DESCARTADO', 'Descartado'), ('NO_CONTRATADO', 'No contratado')], default='NO_CONTRATADO', max_length=20)),
                ('fecha_foto', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Foto de solicitud',
                'verbose_name_plural': 'Fotos de solicitudes',
                'ordering': ['estado_final', 'nombre_completo', 'rut'],
            },
        ),
        migrations.AddField(
            model_name='fotosolicitud',
            name='solicitud',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='fotos', to='reclutamiento.solicituddotacion'),
        ),
        migrations.AddConstraint(
            model_name='fotosolicitud',
            constraint=models.UniqueConstraint(fields=('solicitud', 'rut'), name='foto_unica_por_persona_y_solicitud'),
        ),

        # 1. El registro para el área, antes de tocar ninguna ficha.
        migrations.RunPython(fotografiar_solicitudes_cerradas, sin_reversa),

        # 2. Las restricciones viejas estorban para consolidar.
        migrations.RemoveConstraint(
            model_name='candidato',
            name='candidato_unico_por_solicitud',
        ),
        migrations.RemoveConstraint(
            model_name='candidato',
            name='candidato_unico_en_base_general',
        ),

        # 3. Una ficha por persona.
        #
        # La restriccion NO se aplica aca, sino en 0028. En PostgreSQL, borrar
        # filas deja verificaciones de llave foranea diferidas pendientes sobre
        # la tabla (aca, desde la intermedia de `experiencias`), y mientras las
        # haya se niega a hacerle ALTER TABLE:
        #     cannot ALTER TABLE ... because it has pending trigger events
        # Esas verificaciones se descargan al cerrar la transaccion, y Django
        # le da su propia transaccion a cada migracion. Por eso van separadas.
        migrations.RunPython(consolidar_fichas_duplicadas, sin_reversa),
    ]
