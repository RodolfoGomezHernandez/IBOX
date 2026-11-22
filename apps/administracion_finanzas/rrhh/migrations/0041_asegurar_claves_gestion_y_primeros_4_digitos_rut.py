from django.db import migrations
from django.contrib.auth.hashers import make_password, is_password_usable


def asegurar_claves_gestion_y_primeros_4_digitos(apps, schema_editor):
    """
    Regla de Seguridad y Acceso:
    1. Las cuentas de gestión (superusuarios, staff o usuarios pertenecientes a grupos
       administrativos como GDO, Administrador, RRHH_Dotacion, RRHH_Asistencia,
       Transporte, Reclutamiento, Guardias, Contratistas) CONSERVAN INTACTAS sus contraseñas
       y nunca son sobreescritas.
    2. Para las cuentas de nuevos colaboradores (Grupo 'APP' exclusivo o colaboradores sin
       clave personalizada configurada), la clave inicial por defecto corresponde a los
       primeros 4 dígitos de su RUT limpio.
    """
    User = apps.get_model('auth', 'User')
    Group = apps.get_model('auth', 'Group')

    # Garantizar que el grupo APP exista
    grupo_app, _ = Group.objects.get_or_create(name='APP')

    grupos_gestion = {
        'GDO',
        'Administrador',
        'RRHH_Dotacion',
        'RRHH_Asistencia',
        'Transporte',
        'Reclutamiento',
        'Guardias',
        'Contratistas',
    }

    # Iterar sobre las cuentas para asegurar la integridad de claves
    for user in User.objects.all():
        nombres_grupos = set(user.groups.values_list('name', flat=True))
        es_gestion = (
            user.is_superuser
            or user.is_staff
            or bool(nombres_grupos.intersection(grupos_gestion))
        )

        # Si es usuario de gestión, sus credenciales corporativas se mantienen estrictamente
        if es_gestion:
            continue

        # Para colaboradores operativos del grupo APP: si no tienen contraseña usable
        # o están recién creados, se inicializa con los primeros 4 dígitos del RUT
        if not user.password or not is_password_usable(user.password):
            rut_limpio = user.username.replace('.', '').replace('-', '').upper().strip()
            if len(rut_limpio) >= 4:
                clave_inicial = rut_limpio[:4]
                user.password = make_password(clave_inicial)
                user.save(update_fields=['password'])


def revertir_migracion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('dotacion', '0040_migrar_vista_rut_a_rut_o_vista'),
    ]

    operations = [
        migrations.RunPython(asegurar_claves_gestion_y_primeros_4_digitos, revertir_migracion),
    ]
