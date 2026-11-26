from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import CentroCosto, Colaborador, Turno
from apps.operaciones.faenas.models import AsignacionCuadrilla, Cuadrilla, Faena
from apps.operaciones.faenas.services.faenas_service import (
    asignar_colaborador_a_cuadrilla,
    resolver_faena_estandar,
)


class FaenasOperacionesTests(TestCase):
    """Pruebas de dominio exclusivo de Faena en Operaciones y comunicación con RRHH."""

    def setUp(self):
        self.temporada = Temporada.objects.create(
            nombre='CEREZA 2026-2027',
            fecha_inicio=date(2026, 11, 1),
            estado='EN_CURSO',
            es_vigente_defecto=True,
        )
        self.cc = CentroCosto.objects.create(codigo='CC-102', nombre='PACKING Y EMBALAJE')
        self.turno = Turno.objects.create(
            nombre_turno='TURNO A PACKING',
            entrada_teorica='08:00',
            salida_teorica='17:30',
        )
        self.faena = Faena.objects.create(
            temporada=self.temporada,
            nombre='PLANTA PACKING CURICO',
            codigo='PPC',
            tipo=Faena.TipoFaena.PLANTA_PACKING,
            centro_costo=self.cc,
            capacidad_diaria_cajas=12000,
        )
        self.colab = Colaborador.objects.create(
            rut='12345678-9',
            nombre_completo='MARIA PEREZ SOTO',
            estado=Colaborador.Estado.VIGENTE,
            talla_ropa='M',
            numero_calzado='38',
        )

    def test_faena_exclusiva_operaciones_y_resolver(self):
        self.assertEqual(Faena._meta.app_label, 'faenas')
        self.assertEqual(resolver_faena_estandar('ppc', self.temporada.pk), self.faena)

    def test_asignacion_cuadrilla_sincroniza_faena_en_rrhh(self):
        cuadrilla = Cuadrilla.objects.create(
            faena=self.faena,
            nombre='CUADRILLA EMBALAJE 1',
            codigo='CE-01',
            linea_packing='LINEA 1',
            turno=self.turno,
            dotacion_objetivo=25,
        )
        asignacion = asignar_colaborador_a_cuadrilla(
            cuadrilla=cuadrilla,
            colaborador=self.colab,
            rol_en_cuadrilla=AsignacionCuadrilla.RolCuadrilla.EMBALADOR,
            fecha_inicio=date(2026, 11, 15),
        )
        self.colab.refresh_from_db()
        self.assertTrue(asignacion.activo)
        self.assertEqual(self.colab.faena, self.faena)

    def test_permisos_y_vista_faenas(self):
        user_sin_perm = User.objects.create_user(username='operario', password='secret')
        self.client.force_login(user_sin_perm)
        resp_denied = self.client.get(reverse('operaciones:operaciones_faenas:index'))
        self.assertEqual(resp_denied.status_code, 302)

        admin_user = User.objects.create_superuser(username='admin_op', password='secret', email='a@nimbus.cl')
        self.client.force_login(admin_user)
        resp_ok = self.client.get(reverse('operaciones:operaciones_faenas:index'))
        self.assertEqual(resp_ok.status_code, 200)
        self.assertContains(resp_ok, 'PLANTA PACKING CURICO')

        resp_det = self.client.get(reverse('operaciones:operaciones_faenas:detalle_faena', args=[self.faena.pk]))
        self.assertEqual(resp_det.status_code, 200)
        self.assertContains(resp_det, 'Configuración de Faena')

    def test_desasignar_cuadrilla_vía_post(self):
        admin_user = User.objects.create_superuser(username='admin_op2', password='secret', email='a2@nimbus.cl')
        self.client.force_login(admin_user)
        cuadrilla = Cuadrilla.objects.create(faena=self.faena, nombre='CUADRILLA L2')
        asig = asignar_colaborador_a_cuadrilla(cuadrilla, self.colab, AsignacionCuadrilla.RolCuadrilla.SELECCIONADOR, date(2026, 11, 15))
        resp = self.client.post(reverse('operaciones:operaciones_faenas:desasignar_cuadrilla', args=[asig.pk]))
        self.assertEqual(resp.status_code, 302)
        asig.refresh_from_db()
        self.assertFalse(asig.activo)
