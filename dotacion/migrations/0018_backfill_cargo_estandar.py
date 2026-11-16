import re
import unicodedata

from django.db import migrations


def _normalizar(valor):
    if valor is None:
        return ''
    texto = str(valor).strip()
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip().upper()


def backfill_cargos(apps, schema_editor):
    CargoEstandar = apps.get_model('dotacion', 'CargoEstandar')
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    PerfilCargo = apps.get_model('dotacion', 'PerfilCargo')

    mapa = {}

    for nombre_cargo in PerfilCargo.objects.exclude(nombre_cargo__isnull=True).exclude(nombre_cargo='').values_list('nombre_cargo', flat=True).distinct():
        normalizado = _normalizar(nombre_cargo)
        if not normalizado:
            continue
        cargo, _ = CargoEstandar.objects.get_or_create(
            nombre_normalizado=normalizado,
            defaults={'nombre': normalizado},
        )
        mapa[normalizado] = cargo.id

    for nombre_cargo in Colaborador.objects.exclude(cargo__isnull=True).exclude(cargo='').values_list('cargo', flat=True).distinct():
        normalizado = _normalizar(nombre_cargo)
        if not normalizado:
            continue
        cargo, _ = CargoEstandar.objects.get_or_create(
            nombre_normalizado=normalizado,
            defaults={'nombre': normalizado},
        )
        mapa[normalizado] = cargo.id

    for perfil in PerfilCargo.objects.all().only('id', 'nombre_cargo'):
        normalizado = _normalizar(perfil.nombre_cargo)
        cargo_id = mapa.get(normalizado)
        if cargo_id:
            PerfilCargo.objects.filter(pk=perfil.pk).update(cargo_estandar_id=cargo_id, nombre_cargo=normalizado)

    for colaborador in Colaborador.objects.all().only('rut', 'cargo'):
        normalizado = _normalizar(colaborador.cargo)
        cargo_id = mapa.get(normalizado)
        if cargo_id:
            Colaborador.objects.filter(pk=colaborador.pk).update(cargo_estandar_id=cargo_id, cargo=normalizado)


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0017_cargoestandar_cargopendientehomologacion_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_cargos, migrations.RunPython.noop),
    ]

