from django.db import migrations, models


def enable_weighting_for_existing_forms(apps, schema_editor):
    EvaluationForm = apps.get_model('core', 'EvaluationForm')
    EvaluationForm.objects.all().update(use_weighting=True)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0014_assign_default_items_to_existing_questions'),
    ]

    operations = [
        migrations.AddField(
            model_name='evaluationform',
            name='use_weighting',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(enable_weighting_for_existing_forms, reverse_code=noop_reverse),
    ]
