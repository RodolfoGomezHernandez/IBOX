"""
Traslada el bloqueo desde `estado` hacia el campo `bloqueado`.

Hasta ahora "estar bloqueado" se podia deducir de tres lugares distintos que
se sincronizaban a mano: estado='BLOQUEADO', es_recomendable=False y la lista
negra (PersonaBloqueada). Esta migracion los funde en la bandera `bloqueado`
sin perder a nadie: si cualquiera de los tres decia que la persona estaba
bloqueada, queda bloqueada.

Ademas recupera informacion que antes se perdia: como estado='BLOQUEADO'
ocupaba el mismo campo que VIGENTE/FINIQUITADO, bloquear a alguien borraba el
dato de si seguia trabajando o no. Se reconstruye desde la fecha de termino
de contrato.
"""

from django.db import migrations

from apps.administracion_finanzas.rrhh.rut import rut_variantes


def backfill_bloqueo(apps, schema_editor):
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    PersonaBloqueada = apps.get_model('dotacion', 'PersonaBloqueada')

    # 1) Los que tenian estado='BLOQUEADO'. Se recupera el estado real: si
    #    tienen fecha de termino, ya habian salido de la empresa.
    Colaborador.objects.filter(
        estado='BLOQUEADO', fecha_termino_contrato__isnull=False
    ).update(bloqueado=True, estado='FINIQUITADO')
    Colaborador.objects.filter(
        estado='BLOQUEADO', fecha_termino_contrato__isnull=True
    ).update(bloqueado=True, estado='VIGENTE')

    # 2) Los "no recomendables". revisar_antecedentes() ya los rechazaba, asi
    #    que dejarlos fuera de la bandera los volveria contratables.
    Colaborador.objects.filter(es_recomendable=False, bloqueado=False).update(bloqueado=True)

    # 3) La lista negra activa. Puede tener gente cuya ficha nunca se
    #    sincronizo, por ejemplo si entro a la lista antes de ser contratada.
    ruts_bloqueados = set()
    for rut in PersonaBloqueada.objects.filter(activo=True).values_list('rut', flat=True):
        ruts_bloqueados.update(rut_variantes(rut))
    if ruts_bloqueados:
        Colaborador.objects.filter(rut__in=ruts_bloqueados, bloqueado=False).update(bloqueado=True)

    # 4) Red de seguridad: ningun estado fuera del nuevo dominio debe sobrevivir.
    Colaborador.objects.exclude(estado__in=['VIGENTE', 'FINIQUITADO']).update(estado='FINIQUITADO')


def revertir_bloqueo(apps, schema_editor):
    """Devuelve el bloqueo al campo `estado`, como estaba antes."""
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    Colaborador.objects.filter(bloqueado=True).update(estado='BLOQUEADO', es_recomendable=False)


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0019_separar_bloqueo_de_estado'),
    ]

    operations = [
        migrations.RunPython(backfill_bloqueo, revertir_bloqueo),
    ]
