from django.db import migrations

GRUPO_ANTIGUO = 'herramientas'
GRUPO_NUEVO = 'APP'
GRUPO_CHOFER = 'Chofer'


def reemplazar_herramientas_por_app(apps, schema_editor):
    """
    El grupo 'herramientas' fue reemplazado por 'APP'. Sus miembros pasan a 'APP' y el
    grupo se elimina. Los choferes no reciben 'APP' (regla vigente: su intranet está
    deshabilitada). Los permisos que tuviera 'herramientas' no se copian a 'APP', porque
    se extenderían a todos los colaboradores.
    """
    Group = apps.get_model('auth', 'Group')
    User = apps.get_model('auth', 'User')
    herramientas = Group.objects.filter(name=GRUPO_ANTIGUO).first()
    if herramientas is None:
        return

    grupo_app, _ = Group.objects.get_or_create(name=GRUPO_NUEVO)
    miembros = (
        User.objects.filter(groups=herramientas)
        .exclude(groups__name=GRUPO_CHOFER)
        .values_list('pk', flat=True)
    )
    Relacion = User.groups.through
    Relacion.objects.bulk_create(
        [Relacion(user_id=pk, group_id=grupo_app.pk) for pk in miembros],
        ignore_conflicts=True,
    )
    herramientas.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0036_announcement_internal_questions_no_gdo'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        # Sin reversa: tras unir los grupos ya no se puede saber quién estaba en cada uno
        migrations.RunPython(reemplazar_herramientas_por_app, migrations.RunPython.noop),
    ]
