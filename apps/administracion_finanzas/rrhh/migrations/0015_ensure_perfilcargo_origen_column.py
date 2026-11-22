from django.db import migrations


def _column_exists(schema_editor, table_name, column_name):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table_name)
    return any(getattr(column, "name", None) == column_name for column in description)


def ensure_origen_column(apps, schema_editor):
    table_name = "dotacion_perfilcargo"
    column_name = "origen"

    if _column_exists(schema_editor, table_name, column_name):
        return

    qn = schema_editor.quote_name
    schema_editor.execute(
        f"ALTER TABLE {qn(table_name)} "
        f"ADD COLUMN {qn(column_name)} varchar(20) NOT NULL DEFAULT 'MANUAL'"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("dotacion", "0014_colaborador_acceso_intranet_habilitado"),
    ]

    operations = [
        migrations.RunPython(ensure_origen_column, migrations.RunPython.noop),
    ]
