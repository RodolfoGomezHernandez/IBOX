"""
WhatsApp por Twilio queda como canal único de citación: se retira ITD y el SMS.

`itd_message_uuid` se RENOMBRA (no se borra y recrea) para no perder el
identificador de los mensajes ya despachados: sin él no se puede consultar su
estado de entrega.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('reclutamiento', '0025_candidato_fecha_actualizacion_and_more'),
    ]

    operations = [
        migrations.RenameField(
            model_name='candidato',
            old_name='itd_message_uuid',
            new_name='twilio_message_sid',
        ),
        migrations.AlterField(
            model_name='candidato',
            name='twilio_message_sid',
            field=models.CharField(blank=True, default='', help_text='SID (SM...) del mensaje devuelto por Twilio al enviar. Se usa para consultar su estado real de entrega.', max_length=60),
        ),
        migrations.AlterField(
            model_name='candidato',
            name='mensaje_recibido',
            field=models.BooleanField(default=False, help_text='Se marca cuando Twilio confirma que el mensaje fue ENTREGADO (o leído) al WhatsApp del candidato, independiente de si responde'),
        ),
        migrations.AlterField(
            model_name='candidato',
            name='whatsapp_status',
            field=models.CharField(blank=True, default='', help_text='Último estado conocido en Twilio: QUEUED, SENT, DELIVERED, READ, FAILED, UNDELIVERED', max_length=30),
        ),
        migrations.RemoveField(
            model_name='configuracionreclutamiento',
            name='proveedor_envio',
        ),
        migrations.AlterField(
            model_name='configuracionreclutamiento',
            name='mensaje_whatsapp',
            field=models.TextField(default='Hola {nombre}, te saludamos del equipo de Reclutamiento de Aurora Australis.\n\nTe citamos el {fecha} a las {hora} en {lugar}.\n\nAntes de asistir, confirma tu asistencia y completa tus datos en el siguiente enlace: {link}\n\n¡Te esperamos!', help_text='Solo para el envío MANUAL por WhatsApp Web. Usa {nombre}, {fecha}, {hora}, {lugar} y {link} como variables.'),
        ),
    ]
