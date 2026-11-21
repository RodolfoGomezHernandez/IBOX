import re
import unicodedata
from django.db import migrations


def _normalizar_texto(valor):
    if valor is None:
        return ''
    texto = str(valor).strip()
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip().upper()


def vincular_perfiles_y_cargos(apps, schema_editor):
    CargoEstandar = apps.get_model('dotacion', 'CargoEstandar')
    PerfilCargo = apps.get_model('dotacion', 'PerfilCargo')
    Seccion = apps.get_model('dotacion', 'Seccion')
    Colaborador = apps.get_model('dotacion', 'Colaborador')

    # 1. Mapa en memoria de cargos estándar existentes
    mapa_cargos = {
        cargo.nombre_normalizado: cargo
        for cargo in CargoEstandar.objects.all()
    }

    # 2. Recorrer todos los perfiles de cargo
    for perfil in PerfilCargo.objects.all():
        nombre_norm = _normalizar_texto(perfil.nombre_cargo)
        if not nombre_norm:
            continue

        cargo = mapa_cargos.get(nombre_norm)
        if not cargo:
            cargo, _ = CargoEstandar.objects.get_or_create(
                nombre_normalizado=nombre_norm,
                defaults={'nombre': nombre_norm, 'activo': perfil.activo},
            )
            mapa_cargos[nombre_norm] = cargo

        # Si el cargo no tiene sección y el perfil tiene área/sección, vincularla
        if not cargo.seccion_id and perfil.area:
            seccion_norm = _normalizar_texto(perfil.area)
            seccion = Seccion.objects.filter(nombre_normalizado=seccion_norm).first()
            if seccion:
                cargo.seccion_id = seccion.id
                cargo.save(update_fields=['seccion'])

        if perfil.cargo_estandar_id != cargo.id:
            PerfilCargo.objects.filter(pk=perfil.pk).update(
                cargo_estandar_id=cargo.id,
                nombre_cargo=nombre_norm,
            )

    # 3. Recorrer colaboradores sin cargo estándar
    for colaborador in Colaborador.objects.filter(cargo_estandar__isnull=True).exclude(cargo__isnull=True).exclude(cargo=''):
        cargo_norm = _normalizar_texto(colaborador.cargo)
        if not cargo_norm:
            continue
        cargo = mapa_cargos.get(cargo_norm)
        if cargo:
            Colaborador.objects.filter(pk=colaborador.pk).update(cargo_estandar_id=cargo.id)


def revertir_vinculacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0031_faena'),
    ]

    operations = [
        migrations.RunPython(vincular_perfiles_y_cargos, revertir_vinculacion),
    ]
