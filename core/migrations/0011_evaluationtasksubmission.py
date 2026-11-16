from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0010_evaluationassignmentconfig'),
        ('dotacion', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='EvaluationTaskSubmission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('answers_payload', models.JSONField(blank=True, default=dict)),
                ('completed_at', models.DateTimeField(auto_now_add=True)),
                ('evaluated_colaborador', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='evaluation_task_submissions', to='dotacion.colaborador')),
                ('evaluation_form', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='task_submissions', to='core.evaluationform')),
                ('evaluator_user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='evaluation_task_submissions', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Entrega de tarea de evaluacion',
                'verbose_name_plural': 'Entregas de tareas de evaluacion',
            },
        ),
        migrations.AddConstraint(
            model_name='evaluationtasksubmission',
            constraint=models.UniqueConstraint(fields=('evaluation_form', 'evaluator_user', 'evaluated_colaborador'), name='core_eval_task_unique_submission'),
        ),
    ]
