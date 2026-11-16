from django.db import migrations
import re
import unicodedata


NO_APLICA = {'', 'NO APLICA', 'N A', 'NA'}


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


def _gerencia_oficial(valor):
    original = (str(valor or '')).strip()
    if not original:
        return ''

    texto = _normalizar_texto(original)
    if texto in NO_APLICA:
        return ''

    tokens = set(texto.split())

    if 'OPERACION' in texto or 'OPERACIONES' in texto or (tokens & {'GO', 'GOP'}):
        return 'Gerencia Operaciones'

    if ('ADMINISTRACION' in texto and ('FINANZA' in texto or 'FINANZAS' in texto)) or (tokens & {'GAF'}):
        return 'Gerencia Administracion y Finanzas'

    if (('DESARROLLO' in texto and ('ORGANIZACION' in texto or 'ORGANIZACIONAL' in texto)) or (tokens & {'GDO'})):
        return 'Gerencia Desarrollo Organizacional'

    if 'COMERCIAL' in texto or (tokens & {'VENTAS', 'VENTA'}):
        return 'Gerencia Comercial'

    if ('ASEGURAMIENTO' in texto and 'CALIDAD' in texto) or 'CALIDAD' in texto or (tokens & {'GAC'}):
        return 'Gerencia Aseguramiento de Calidad'

    if 'TECNICA' in texto or 'TECNICO' in texto or (tokens & {'GT'}):
        return 'Gerencia Tecnica'

    if 'ADM' in texto and 'FIN' in texto:
        return 'Gerencia Administracion y Finanzas'

    return original


def normalizar_gerencias(apps, schema_editor):
    Colaborador = apps.get_model('dotacion', 'Colaborador')
    PerfilCargo = apps.get_model('dotacion', 'PerfilCargo')

    for colaborador in Colaborador.objects.all().only('rut', 'area').iterator(chunk_size=500):
        area_nueva = _gerencia_oficial(colaborador.area) or None
        if colaborador.area != area_nueva:
            colaborador.area = area_nueva
            colaborador.save(update_fields=['area'])

    for perfil in PerfilCargo.objects.all().only('id', 'gerencia').iterator(chunk_size=500):
        gerencia_nueva = _gerencia_oficial(perfil.gerencia)
        if perfil.gerencia != gerencia_nueva:
            perfil.gerencia = gerencia_nueva
            perfil.save(update_fields=['gerencia'])


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0011_perfilcargo_origen'),
    ]

    operations = [
        migrations.RunPython(normalizar_gerencias, migrations.RunPython.noop),
    ]
