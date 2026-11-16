from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_intranetannouncement_intranetconfig_intranetresource_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='MicrosoftEntraAccount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('oid', models.CharField(max_length=100)),
                ('tenant_id', models.CharField(max_length=100)),
                ('preferred_username', models.CharField(blank=True, max_length=255)),
                ('email', models.EmailField(blank=True, max_length=254)),
                ('display_name', models.CharField(blank=True, max_length=255)),
                ('last_login_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='microsoft_entra_account', to='auth.user')),
            ],
            options={
                'verbose_name': 'Cuenta Microsoft Entra',
                'verbose_name_plural': 'Cuentas Microsoft Entra',
            },
        ),
        migrations.AddConstraint(
            model_name='microsoftentraaccount',
            constraint=models.UniqueConstraint(fields=('oid', 'tenant_id'), name='core_ms_entra_oid_tenant_unique'),
        ),
    ]
