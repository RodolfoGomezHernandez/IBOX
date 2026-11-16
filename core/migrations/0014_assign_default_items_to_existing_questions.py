from django.db import migrations


def assign_default_items(apps, schema_editor):
    EvaluationSection = apps.get_model('core', 'EvaluationSection')
    EvaluationSectionItem = apps.get_model('core', 'EvaluationSectionItem')
    EvaluationQuestion = apps.get_model('core', 'EvaluationQuestion')

    for section in EvaluationSection.objects.all().iterator():
        orphan_questions = EvaluationQuestion.objects.filter(section=section, item__isnull=True).order_by('sort_order', 'id')
        if not orphan_questions.exists():
            continue

        default_item = (
            EvaluationSectionItem.objects.filter(section=section).order_by('sort_order', 'id').first()
        )
        if default_item is None:
            default_item = EvaluationSectionItem.objects.create(
                section=section,
                title='Item general',
                description='Item creado automaticamente para preguntas existentes.',
                weight_percentage=100,
                sort_order=0,
            )

        orphan_questions.update(item=default_item)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0013_evaluationquestion_item_and_more'),
    ]

    operations = [
        migrations.RunPython(assign_default_items, reverse_code=noop_reverse),
    ]
