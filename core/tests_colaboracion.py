"""
Suite formal de pruebas para Notificaciones en Tiempo Real, Solicitudes de Tareas y Chat Corporativo.
"""

import io
import json
import zipfile
from django.apps import apps
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from core.models import ChatSala, Notificacion, SolicitudTarea, UserSecurityProfile
from core.services.adjuntos import validar_adjunto_seguro
from core.services.chat import (
    enviar_mensaje_chat,
    marcar_sala_leida,
    obtener_o_crear_sala_directa,
    obtener_total_mensajes_no_leidos,
)
from core.services.solicitudes import cambiar_estado_solicitud, crear_solicitud


def _crear_ooxml_minimo(carpeta_interna: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        zf.writestr('[Content_Types].xml', '<Types></Types>')
        zf.writestr(f'{carpeta_interna}/document.xml', '<doc/>')
    return buf.getvalue()


class AdjuntosSegurosTests(TestCase):
    def test_pdf_valido_pasa(self):
        archivo = SimpleUploadedFile('reporte.pdf', b'%PDF-1.4\ncontenido', content_type='application/pdf')
        nombre, mime, tamano = validar_adjunto_seguro(archivo)
        self.assertEqual(nombre, 'reporte.pdf')
        self.assertEqual(mime, 'application/pdf')
        self.assertGreater(tamano, 0)

    def test_pdf_falsificado_rechazado(self):
        archivo = SimpleUploadedFile('malicioso.pdf', b'<script>alert(1)</script>', content_type='application/pdf')
        with self.assertRaises(ValidationError):
            validar_adjunto_seguro(archivo)

    def test_extension_ejecutable_rechazada(self):
        archivo = SimpleUploadedFile('script.py', b'print("hola")', content_type='text/plain')
        with self.assertRaises(ValidationError):
            validar_adjunto_seguro(archivo)

    def test_docx_valido_y_zip_falso(self):
        valido = SimpleUploadedFile('contrato.docx', _crear_ooxml_minimo('word'))
        nombre, mime, _ = validar_adjunto_seguro(valido)
        self.assertEqual(nombre, 'contrato.docx')
        self.assertIn('wordprocessingml', mime)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('evil.exe', b'MZ...')
        falso = SimpleUploadedFile('falso.docx', buf.getvalue())
        with self.assertRaises(ValidationError):
            validar_adjunto_seguro(falso)


class SolicitudesYChatTests(TestCase):
    def setUp(self):
        self.u_solicitante = User.objects.create_user(username='solicitante', password='Password123!', first_name='Ana', last_name='Soto')
        self.u_destino = User.objects.create_user(username='destino', password='Password123!', first_name='Luis', last_name='Rojas')
        self.u_externo = User.objects.create_user(username='externo', password='Password123!', first_name='Pedro', last_name='Diaz')
        self.u_admin = User.objects.create_superuser(username='admin_test', email='admin@bops.cl', password='Password123!')

        GerenciaArea = apps.get_model('dotacion', 'GerenciaArea')
        self.gerencia = GerenciaArea.objects.create(nombre='Operaciones Test')
        UserSecurityProfile.objects.update_or_create(
            user=self.u_destino,
            defaults={'gerencia_asignada': self.gerencia, 'debe_cambiar_clave': False},
        )
        UserSecurityProfile.objects.update_or_create(
            user=self.u_solicitante,
            defaults={'debe_cambiar_clave': False},
        )
        UserSecurityProfile.objects.update_or_create(
            user=self.u_externo,
            defaults={'debe_cambiar_clave': False},
        )
        UserSecurityProfile.objects.update_or_create(
            user=self.u_admin,
            defaults={'debe_cambiar_clave': False},
        )

    def test_flujo_solicitud_notificacion_y_anti_idor(self):
        sol = crear_solicitud(
            solicitante=self.u_solicitante,
            titulo='Revisar dotación semanal',
            descripcion='Favor validar turnos vigentes.',
            destinatario_usuario=self.u_destino,
            prioridad=SolicitudTarea.Prioridad.ALTA,
        )
        self.assertTrue(sol.codigo.startswith('SOL-'))
        self.assertEqual(
            Notificacion.objects.filter(
                usuario_destino=self.u_destino,
                modulo=Notificacion.Modulo.SOLICITUDES,
                leida=False,
            ).count(),
            1,
        )

        # Anti-IDOR: usuario externo no puede ver el detalle
        client = Client()
        client.force_login(self.u_externo)
        resp_forbidden = client.get(reverse('solicitud_detalle', kwargs={'solicitud_id': sol.pk}))
        self.assertEqual(resp_forbidden.status_code, 403)

        # Destinatario sí puede ver y completar
        client.force_login(self.u_destino)
        resp_ok = client.get(reverse('solicitud_detalle', kwargs={'solicitud_id': sol.pk}))
        self.assertEqual(resp_ok.status_code, 200)

        cambiar_estado_solicitud(solicitud=sol, actor=self.u_destino, nuevo_estado=SolicitudTarea.Estado.EN_PROCESO)
        sol.refresh_from_db()
        self.assertEqual(sol.estado, SolicitudTarea.Estado.EN_PROCESO)

        cambiar_estado_solicitud(solicitud=sol, actor=self.u_destino, nuevo_estado=SolicitudTarea.Estado.COMPLETADA, motivo='Listo')
        sol.refresh_from_db()
        self.assertEqual(sol.estado, SolicitudTarea.Estado.COMPLETADA)
        self.assertIsNotNone(sol.fecha_cierre)

    def test_solicitud_dirigida_a_gerencia_notifica_miembros(self):
        sol = crear_solicitud(
            solicitante=self.u_solicitante,
            titulo='Soporte en planta',
            descripcion='Se requiere apoyo de operaciones.',
            destinatario_gerencia=self.gerencia,
        )
        self.assertEqual(sol.destinatario_gerencia, self.gerencia)
        self.assertEqual(
            Notificacion.objects.filter(usuario_destino=self.u_destino, modulo=Notificacion.Modulo.SOLICITUDES).count(),
            1,
        )

    def test_chat_directo_mensajes_no_leidos_y_anti_idor(self):
        sala1 = obtener_o_crear_sala_directa(self.u_solicitante, self.u_destino)
        sala2 = obtener_o_crear_sala_directa(self.u_destino, self.u_solicitante)
        self.assertEqual(sala1.pk, sala2.pk)
        self.assertEqual(ChatSala.objects.filter(tipo=ChatSala.Tipo.DIRECTO).count(), 1)

        enviar_mensaje_chat(usuario=self.u_solicitante, sala_id=sala1.pk, contenido='Hola Luis, ¿tienes un minuto?')
        self.assertEqual(obtener_total_mensajes_no_leidos(self.u_destino), 1)
        self.assertEqual(obtener_total_mensajes_no_leidos(self.u_solicitante), 0)

        # Anti-IDOR: usuario externo no puede leer ni enviar en esta sala
        client = Client()
        client.force_login(self.u_externo)
        resp = client.get(reverse('chat_mensajes_api', kwargs={'sala_id': sala1.pk}))
        self.assertEqual(resp.status_code, 403)

        # Marcar como leída
        marcar_sala_leida(self.u_destino, sala1.pk)
        self.assertEqual(obtener_total_mensajes_no_leidos(self.u_destino), 0)

    def test_chat_crear_grupo_respeta_permiso(self):
        client = Client()
        client.force_login(self.u_externo)
        resp_denied = client.post(
            reverse('chat_crear_grupo_api'),
            data=json.dumps({'nombre': 'Grupo No Autorizado', 'participantes_ids': [self.u_destino.pk]}),
            content_type='application/json',
        )
        self.assertEqual(resp_denied.status_code, 403)

        client.force_login(self.u_admin)
        resp_ok = client.post(
            reverse('chat_crear_grupo_api'),
            data=json.dumps({'nombre': 'Coordinación General', 'participantes_ids': [self.u_destino.pk, self.u_solicitante.pk]}),
            content_type='application/json',
        )
        self.assertEqual(resp_ok.status_code, 200)
        payload = resp_ok.json()
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['sala']['tipo'], ChatSala.Tipo.GRUPO)

    def test_chat_vistos_y_emojis(self):
        sala = obtener_o_crear_sala_directa(self.u_solicitante, self.u_destino)
        enviar_mensaje_chat(usuario=self.u_solicitante, sala_id=sala.pk, contenido='¡Listo el informe! 📊✅')

        client = Client()
        client.force_login(self.u_solicitante)
        resp_antes = client.get(reverse('chat_mensajes_api', kwargs={'sala_id': sala.pk}))
        self.assertEqual(resp_antes.status_code, 200)
        data_antes = resp_antes.json()
        self.assertEqual(data_antes['mensajes'][0]['contenido'], '¡Listo el informe! 📊✅')
        self.assertFalse(data_antes['mensajes'][0]['visto'])
        self.assertEqual(data_antes['mensajes'][0]['visto_por'], [])
        self.assertTrue(len(data_antes['lecturas']) >= 2)

        # Destinatario lee la sala
        marcar_sala_leida(self.u_destino, sala.pk)

        resp_despues = client.get(reverse('chat_mensajes_api', kwargs={'sala_id': sala.pk}))
        data_despues = resp_despues.json()
        self.assertTrue(data_despues['mensajes'][0]['visto'])
        self.assertTrue(data_despues['mensajes'][0]['visto_por_todos'])
        self.assertEqual(len(data_despues['mensajes'][0]['visto_por']), 1)

    def test_chat_visor_inline_pdf_y_sameorigin(self):
        sala = obtener_o_crear_sala_directa(self.u_solicitante, self.u_destino)
        pdf = SimpleUploadedFile('guia.pdf', b'%PDF-1.4\n%test', content_type='application/pdf')
        msg = enviar_mensaje_chat(usuario=self.u_solicitante, sala_id=sala.pk, contenido='Adjunto PDF', archivos=[pdf])
        adj = msg.adjuntos.first()
        self.assertIsNotNone(adj)

        client = Client()
        client.force_login(self.u_destino)
        url = reverse('chat_descargar_adjunto', kwargs={'adjunto_id': adj.pk})

        resp_inline = client.get(f'{url}?inline=1')
        self.assertEqual(resp_inline.status_code, 200)
        self.assertEqual(resp_inline.headers.get('X-Frame-Options'), 'SAMEORIGIN')
        self.assertIn('inline', resp_inline.headers.get('Content-Disposition', '').lower())
        resp_inline.close()

        resp_dl = client.get(f'{url}?download=1')
        self.assertEqual(resp_dl.status_code, 200)
        self.assertIn('attachment', resp_dl.headers.get('Content-Disposition', '').lower())
        resp_dl.close()

        # Limpiar archivo temporal creado por la prueba
        if adj.archivo:
            adj.archivo.delete(save=False)
