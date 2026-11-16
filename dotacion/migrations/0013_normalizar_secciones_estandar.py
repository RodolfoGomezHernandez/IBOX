from django.db import migrations
import re
import unicodedata


def _normalizar_seccion(valor):
    if valor is None:
        return ''
    texto = str(valor).strip()
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip().upper()


def normalizar_secciones(apps, schema_editor):
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    PerfilCargo = apps.get_model('dotacion', 'PerfilCargo')

    for colaborador in Colaborador.objects.all().only('rut', 'seccion').iterator(chunk_size=500):
        seccion_nueva = _normalizar_seccion(colaborador.seccion) or None
        if colaborador.seccion != seccion_nueva:
            colaborador.seccion = seccion_nueva
            colaborador.save(update_fields=['seccion'])

    for perfil in PerfilCargo.objects.all().only('id', 'area').iterator(chunk_size=500):
        area_nueva = _normalizar_seccion(perfil.area)
        if perfil.area != area_nueva:
            perfil.area = area_nueva
            perfil.save(update_fields=['area'])


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0012_normalizar_gerencias_oficiales'),
    ]

    operations = [
        migrations.RunPython(normalizar_secciones, migrations.RunPython.noop),
    ]
