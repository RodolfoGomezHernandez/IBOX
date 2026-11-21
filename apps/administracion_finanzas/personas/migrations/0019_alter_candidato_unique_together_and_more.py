"""
Normaliza la identidad de los candidatos y aplica la unicidad de verdad.

Hasta ahora el RUT se guardaba tal como lo escribiera cada quien, así que
'12.345.678-5', '12345678-5' y '123456785' eran tres personas distintas
para la base. Y unique_together no protegía la Base General, porque en SQL
NULL != NULL: el mismo RUT podía repetirse sin límite sin solicitud
asociada.

Esta migración, en orden:
  1. Normaliza los RUTs al formato canónico de Dotación y los textos al
     estándar ETL (MAYÚSCULAS, sin tildes ni caracteres especiales).
  2. Fusiona las fichas que quedan duplicadas, conservando la más completa.
  3. Recién entonces crea las restricciones, que ya no pueden fallar.
"""

from django.conf import settings
from django.db import migrations, models

from apps.administracion_finanzas.rrhh.rut import es_rut_valido, formatear_rut


CAMPOS_TEXTO_ETL = [
    'nombres', 'primer_apellido', 'segundo_apellido', 'nombre_completo',
    'ciudad', 'comuna', 'direccion', 'numero', 'nacionalidad',
    'turno', 'area', 'seccion',
]


def _riqueza(candidato):
    """
    Cuántos datos útiles tiene una ficha. Al fusionar duplicados se
    conserva la más completa; a igualdad, la más reciente.
    """
    campos = CAMPOS_TEXTO_ETL + ['telefono', 'email', 'fecha_nacimiento', 'sexo',
                                 'estado_civil', 'prevision_salud', 'afp',
                                 'foto_cedula_frente', 'foto_cedula_dorso', 'foto_selfie']
    puntos = sum(1 for campo in campos if getattr(candidato, campo, None))
    # El avance del seguimiento es trabajo hecho: pesa más que un dato suelto.
    puntos += sum(3 for campo in ('fue_llamado', 'confirmo_asistencia', 'se_presento')
                  if getattr(candidato, campo, False))
    return puntos


def normalizar_y_fusionar(apps, schema_editor):
    from django.db.models import Q

    Candidato = apps.get_model('reclutamiento', 'Candidato')

    # --- 1. Normalizar RUT y textos ---
    normalizados = 0
    for candidato in Candidato.objects.all().iterator():
        cambios = []

        if candidato.rut and es_rut_valido(candidato.rut):
            canonico = formatear_rut(candidato.rut)
            if canonico and canonico != candidato.rut:
                candidato.rut = canonico
                cambios.append('rut')

        for campo in CAMPOS_TEXTO_ETL:
            valor = getattr(candidato, campo, None)
            if not valor:
                continue
            limpio = _etl(valor)
            if limpio != valor:
                setattr(candidato, campo, limpio)
                cambios.append(campo)

        if cambios:
            # save() del modelo histórico no lleva la lógica nueva, así que
            # el update explícito es lo correcto aquí.
            Candidato.objects.filter(pk=candidato.pk).update(
                **{campo: getattr(candidato, campo) for campo in cambios}
            )
            normalizados += 1

    # --- 2. Fusionar duplicados por (rut, solicitud) ---
    eliminados = 0
    vistos = {}
    for candidato in Candidato.objects.all().order_by('rut', 'solicitud_asociada_id', '-fecha_postulacion'):
        clave = (candidato.rut, candidato.solicitud_asociada_id)
        if clave not in vistos:
            vistos[clave] = candidato
            continue

        conservado = vistos[clave]
        if _riqueza(candidato) > _riqueza(conservado):
            vistos[clave] = candidato
            candidato, conservado = conservado, candidato

        candidato.delete()
        eliminados += 1

    print(f'\n  [reclutamiento] RUTs/textos normalizados: {normalizados} | '
          f'fichas duplicadas fusionadas: {eliminados}')


def _etl(texto):
    """Copia local de normalizar_texto_etl: las migraciones no deben
    depender del código de la app, que puede cambiar más adelante."""
    import re
    import unicodedata

    if not texto:
        return ''
    texto = str(texto).upper().replace('Ñ', '\x00')
    texto = ''.join(c for c in unicodedata.normalize('NFD', texto)
                    if unicodedata.category(c) != 'Mn')
    texto = texto.replace('\x00', 'Ñ')
    return ' '.join(re.sub(r'[^A-Z0-9Ñ ]', ' ', texto).split())


def sin_reversa(apps, schema_editor):
    """La normalización no se puede deshacer: no se guarda el valor previo."""


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0018_candidato_itd_message_uuid_candidato_whatsapp_status_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='candidato',
            unique_together=set(),
        ),
        migrations.AddField(
            model_name='candidato',
            name='motivo_bloqueo',
            field=models.CharField(blank=True, default='', help_text='Motivo INTERNO por el que la persona no es recomendable. Nunca se muestra en el portal público al postulante.', max_length=255),
        ),
        migrations.AlterField(
            model_name='candidato',
            name='origen_postulacion',
            field=models.CharField(choices=[('WEB', 'Portal Web'), ('MANUAL', 'Ingreso Manual'), ('MASIVA', 'Carga Masiva Excel'), ('RUTS', 'Carga por RUTs'), ('FINIQUITADO', 'Ex Colaborador (Dotación)'), ('BOT', 'Bot WhatsApp')], default='MANUAL', max_length=20),
        ),
        migrations.AlterField(
            model_name='configuracionreclutamiento',
            name='mensaje_whatsapp',
            field=models.TextField(default='Hola {nombre}, te saludamos del equipo de Reclutamiento de Aurora Australis.\n\nTe citamos el {fecha} a las {hora} en {lugar}.\n\nAntes de asistir, confirma tu asistencia y completa tus datos en el siguiente enlace: {link}\n\n¡Te esperamos!', help_text='Solo para el envío MANUAL por WhatsApp Web. Usa {nombre}, {fecha}, {hora}, {lugar} y {link} como variables.'),
        ),
        # La limpieza va ANTES de las restricciones: con duplicados en la
        # base, crearlas fallaría.
        migrations.RunPython(normalizar_y_fusionar, sin_reversa),
        migrations.AddConstraint(
            model_name='candidato',
            constraint=models.UniqueConstraint(fields=('rut', 'solicitud_asociada'), name='candidato_unico_por_solicitud'),
        ),
        migrations.AddConstraint(
            model_name='candidato',
            constraint=models.UniqueConstraint(condition=models.Q(('solicitud_asociada__isnull', True)), fields=('rut',), name='candidato_unico_en_base_general'),
        ),
    ]
