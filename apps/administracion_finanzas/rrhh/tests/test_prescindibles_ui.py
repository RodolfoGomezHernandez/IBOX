from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.rrhh.models import PersonaBloqueada
from core.models import UserSecurityProfile
from core.permissions import actualizar_permisos_usuario

User = get_user_model()


class PrescindiblesIntegracionTests(TestCase):
    def setUp(self):
        self.grupo_dotacion, _ = Group.objects.get_or_create(name='RRHH_Dotacion')
        self.grupo_bloqueados, _ = Group.objects.get_or_create(name='Ver_Lista_Bloqueados')

        self.admin = User.objects.create_superuser(
            username='admin_dotacion_test',
            email='admin_dot@nimbus.cl',
            password='TestUserPass!987',
        )
        UserSecurityProfile.objects.update_or_create(
            user=self.admin,
            defaults={'force_password_change': False},
        )

        self.usuario_sin_prescindibles = User.objects.create_user(
            username='solo_dotacion_test',
            email='solo_dot@nimbus.cl',
            password='TestUserPass!987',
        )
        self.usuario_sin_prescindibles.groups.add(self.grupo_dotacion)
        actualizar_permisos_usuario(
            self.usuario_sin_prescindibles,
            True,
            {'dotacion.ver': True},
            actor=self.admin,
        )
        UserSecurityProfile.objects.filter(user=self.usuario_sin_prescindibles).update(
            force_password_change=False,
        )

        self.usuario_solo_prescindibles = User.objects.create_user(
            username='solo_presc_test',
            email='solo_presc@nimbus.cl',
            password='TestUserPass!987',
        )
        self.usuario_solo_prescindibles.groups.add(self.grupo_bloqueados)
        actualizar_permisos_usuario(
            self.usuario_solo_prescindibles,
            True,
            {'dotacion.ver_bloqueados': True},
            actor=self.admin,
        )
        UserSecurityProfile.objects.filter(user=self.usuario_solo_prescindibles).update(
            force_password_change=False,
        )

    def test_dotacion_oculta_sidebar_bloqueados_y_muestra_prescindibles_en_menu(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('dotacion_index'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn('Lista Bloqueados', html)
        self.assertIn('Prescindibles', html)
        self.assertIn('Filtros avanzados', html)
        self.assertIn('id="panelPrescindibles"', html)

    def test_dashboard_no_expone_acceso_directo_bloqueados(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn(reverse('dotacion_bloqueados'), html)

    def test_usuario_sin_permiso_no_ve_panel_prescindibles(self):
        self.client.force_login(self.usuario_sin_prescindibles)
        resp = self.client.get(reverse('dotacion_index') + '?vista=prescindibles')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn('id="panelPrescindibles"', html)
        self.assertNotIn('Registro de Prescindibles', html)

    def test_vista_prescindibles_integrada_y_alta_desbloqueo(self):
        self.client.force_login(self.admin)
        resp_get = self.client.get(reverse('dotacion_index') + '?vista=prescindibles')
        self.assertEqual(resp_get.status_code, 200)
        html = resp_get.content.decode('utf-8')
        self.assertIn('Registro de Prescindibles', html)
        self.assertIn('Volver al Directorio', html)

        resp_post = self.client.post(
            reverse('dotacion_index'),
            {
                'accion': 'prescindible',
                'rut': '11.111.111-1',
                'nombre': 'PERSONA PRUEBA PRESCINDIBLE',
                'responsable_solicitud': 'SUPERVISOR TEST',
                'motivo': 'MOTIVO DE PRUEBA',
            },
        )
        self.assertRedirects(resp_post, f"{reverse('dotacion_index')}?vista=prescindibles")

        persona = PersonaBloqueada.objects.filter(nombre_completo='PERSONA PRUEBA PRESCINDIBLE', activo=True).first()
        self.assertIsNotNone(persona)

        resp_unblock = self.client.post(
            reverse('dotacion_desbloquear', args=[persona.pk]),
            {'motivo': 'Habilitado por prueba'},
        )
        self.assertEqual(resp_unblock.status_code, 200)
        self.assertTrue(resp_unblock.json()['ok'])
        persona.refresh_from_db()
        self.assertFalse(persona.activo)

    def test_ruta_legacy_bloqueados_redirige_a_dotacion_para_rrhh_y_renderiza_standalone_para_restringido(self):
        self.client.force_login(self.admin)
        resp_admin = self.client.get(reverse('dotacion_bloqueados'))
        self.assertRedirects(resp_admin, f"{reverse('dotacion_index')}?vista=prescindibles")

        self.client.force_login(self.usuario_solo_prescindibles)
        resp_restringido = self.client.get(reverse('dotacion_bloqueados'))
        self.assertEqual(resp_restringido.status_code, 200)
        self.assertIn('Registro de Prescindibles', resp_restringido.content.decode('utf-8'))
