import json
from django.test import TestCase
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError

from core.models import UserSecurityProfile, ActivityLog
from apps.administracion_finanzas.rrhh.models import GerenciaArea
from core.services.jerarquia import (
    obtener_perfil_seguridad,
    crear_usuario_jerarquico,
    actualizar_usuario_jerarquico,
    construir_arbol_jerarquico,
    validar_facultades_delegacion
)


class JerarquiaUsuariosTestCase(TestCase):
    def setUp(self):
        # Crear Gerencias de prueba
        self.gerencia_ops = GerenciaArea.objects.create(nombre='Gerencia Operaciones', orden=1)
        self.gerencia_rrhh = GerenciaArea.objects.create(nombre='Gerencia Personas', orden=2)

        # Superusuario Global (Nivel 0)
        self.root_user = User.objects.create_superuser(
            username='root_admin',
            email='root@nimbus.cl',
            password='Password123!',
            first_name='Super',
            last_name='Admin'
        )
        self.root_profile = obtener_perfil_seguridad(self.root_user)

        # Administrador Gerencial de Operaciones (Nivel 1)
        self.admin_ops = User.objects.create_user(
            username='admin_ops',
            email='ops@nimbus.cl',
            password='Password123!',
            first_name='Admin',
            last_name='Operaciones'
        )
        self.admin_ops_profile = obtener_perfil_seguridad(self.admin_ops)
        self.admin_ops_profile.nivel_jerarquico = UserSecurityProfile.NivelJerarquico.ADMIN_GERENCIAL
        self.admin_ops_profile.gerencia_asignada = self.gerencia_ops
        self.admin_ops_profile.puede_crear_usuarios = True
        self.admin_ops_profile.save()

    def test_root_puede_crear_admin_gerencial(self):
        """El Superusuario puede crear administradores gerenciales en cualquier gerencia."""
        nuevo_user = crear_usuario_jerarquico(
            creador=self.root_user,
            username='admin_rrhh',
            email='rrhh@nimbus.cl',
            first_name='Admin',
            last_name='RRHH',
            password='Password123!',
            nivel_jerarquico=UserSecurityProfile.NivelJerarquico.ADMIN_GERENCIAL,
            gerencia_id=self.gerencia_rrhh.id,
            puede_crear_usuarios=True
        )
        self.assertEqual(nuevo_user.username, 'admin_rrhh')
        self.assertEqual(nuevo_user.security_profile.nivel_jerarquico, UserSecurityProfile.NivelJerarquico.ADMIN_GERENCIAL)
        self.assertEqual(nuevo_user.security_profile.gerencia_asignada, self.gerencia_rrhh)
        self.assertTrue(nuevo_user.security_profile.puede_crear_usuarios)

        # Verificar ActivityLog
        log = ActivityLog.objects.filter(model_name='Usuario Jerárquico', action='CREATE').last()
        self.assertIsNotNone(log)
        self.assertIn('admin_rrhh', log.object_repr)

    def test_admin_gerencial_puede_crear_jefatura_en_su_gerencia(self):
        """El Admin Gerencial puede crear subordinados de nivel inferior dentro de su gerencia."""
        jefe = crear_usuario_jerarquico(
            creador=self.admin_ops,
            username='jefe_faena',
            email='jefe@nimbus.cl',
            first_name='Jefe',
            last_name='Faena',
            password='Password123!',
            nivel_jerarquico=UserSecurityProfile.NivelJerarquico.JEFATURA,
            gerencia_id=self.gerencia_ops.id,
            puede_crear_usuarios=True
        )
        self.assertEqual(jefe.security_profile.nivel_jerarquico, UserSecurityProfile.NivelJerarquico.JEFATURA)
        self.assertEqual(jefe.security_profile.gerencia_asignada, self.gerencia_ops)
        self.assertEqual(jefe.security_profile.administrador_padre, self.admin_ops)

    def test_admin_gerencial_no_puede_crear_fuera_de_su_gerencia(self):
        """El Admin Gerencial es rechazado si intenta crear un usuario en otra gerencia."""
        with self.assertRaises(PermissionDenied):
            crear_usuario_jerarquico(
                creador=self.admin_ops,
                username='infiltrado',
                email='inf@nimbus.cl',
                first_name='Test',
                last_name='Test',
                password='Password123!',
                nivel_jerarquico=UserSecurityProfile.NivelJerarquico.OPERATIVO,
                gerencia_id=self.gerencia_rrhh.id
            )

    def test_admin_gerencial_no_puede_crear_nivel_igual_o_superior(self):
        """El Admin Gerencial no puede crear otro Admin Gerencial (mismo nivel 1) ni Superusuario (nivel 0)."""
        with self.assertRaises(PermissionDenied):
            crear_usuario_jerarquico(
                creador=self.admin_ops,
                username='escalador_su',
                email='su@nimbus.cl',
                first_name='Test',
                last_name='Test',
                password='Password123!',
                nivel_jerarquico=UserSecurityProfile.NivelJerarquico.SUPERUSUARIO,
                gerencia_id=self.gerencia_ops.id
            )

        with self.assertRaises(PermissionDenied):
            crear_usuario_jerarquico(
                creador=self.admin_ops,
                username='escalador_admin',
                email='admin2@nimbus.cl',
                first_name='Test',
                last_name='Test',
                password='Password123!',
                nivel_jerarquico=UserSecurityProfile.NivelJerarquico.ADMIN_GERENCIAL,
                gerencia_id=self.gerencia_ops.id
            )

    def test_construir_arbol_jerarquico(self):
        """Verifica que el árbol conecte recursivamente a los usuarios con sus subordinados."""
        # Crear jefe y operador
        jefe = crear_usuario_jerarquico(
            creador=self.admin_ops,
            username='jefe_turno',
            email='turno@nimbus.cl',
            first_name='Jefe',
            last_name='Turno',
            password='Password123!',
            nivel_jerarquico=UserSecurityProfile.NivelJerarquico.JEFATURA,
            gerencia_id=self.gerencia_ops.id,
            puede_crear_usuarios=True
        )

        operador = crear_usuario_jerarquico(
            creador=jefe,
            username='operador_1',
            email='op1@nimbus.cl',
            first_name='Juan',
            last_name='Perez',
            password='Password123!',
            nivel_jerarquico=UserSecurityProfile.NivelJerarquico.OPERATIVO,
            gerencia_id=self.gerencia_ops.id,
            puede_crear_usuarios=False
        )

        # Consultar árbol como Superusuario
        arbol = construir_arbol_jerarquico(usuario_consultor=self.root_user)
        self.assertGreater(len(arbol), 0)

        # Verificar que jefe tenga como hijo a operador
        admin_nodo = next((n for n in arbol if n['username'] == 'admin_ops'), None)
        self.assertIsNotNone(admin_nodo)
        self.assertEqual(len(admin_nodo['children']), 1)
        self.assertEqual(admin_nodo['children'][0]['username'], 'jefe_turno')
        self.assertEqual(len(admin_nodo['children'][0]['children']), 1)
        self.assertEqual(admin_nodo['children'][0]['children'][0]['username'], 'operador_1')

    def test_api_arbol_jerarquico(self):
        """Prueba endpoint GET api_arbol_jerarquico."""
        self.client.force_login(self.root_user)
        res = self.client.get('/configuracion/jerarquia/api/arbol/')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'ok')
        self.assertTrue(data['es_superusuario'])
        self.assertIsInstance(data['arbol'], list)

    def test_api_crear_usuario_delegado(self):
        """Prueba endpoint POST api_crear_usuario_delegado."""
        self.client.force_login(self.admin_ops)
        payload = {
            'username': 'nuevo_supervisor',
            'email': 'sup@nimbus.cl',
            'first_name': 'Supervisor',
            'last_name': 'Turno',
            'password': 'Password123!',
            'nivel_jerarquico': UserSecurityProfile.NivelJerarquico.SUPERVISOR,
            'gerencia_id': self.gerencia_ops.id,
            'puede_crear_usuarios': True,
        }
        res = self.client.post(
            '/configuracion/jerarquia/api/crear-delegado/',
            data=json.dumps(payload),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['nodo']['username'], 'nuevo_supervisor')

    def test_api_bloquear_usuario_jerarquico(self):
        """Prueba endpoint POST api_bloquear_usuario_jerarquico."""
        sub = crear_usuario_jerarquico(
            creador=self.admin_ops,
            username='user_a_bloquear',
            email='bloq@nimbus.cl',
            first_name='Bloqueo',
            last_name='Test',
            password='Password123!',
            nivel_jerarquico=UserSecurityProfile.NivelJerarquico.OPERATIVO,
            gerencia_id=self.gerencia_ops.id
        )

        self.client.force_login(self.admin_ops)
        res = self.client.post(
            '/configuracion/jerarquia/api/bloquear-usuario/',
            data=json.dumps({'user_id': sub.id, 'accion': 'bloquear', 'dias': 15}),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'ok')
        self.assertFalse(data['is_active'])
        self.assertTrue(data['is_blocked'])
