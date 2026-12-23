from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import (
    Colaborador,
    DotacionTemporada,
    TipoContrato,
)
from apps.operaciones.faenas.models import Cuadrilla, Faena
from apps.operaciones.temporadas.models import HistorialAperturaTemporada
from apps.operaciones.temporadas.services import (
    abrir_nueva_temporada,
    cerrar_temporada,
    obtener_metricas_caja_temporada,
)


class TemporadasOperacionesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin_temp',
            email='admin@bops.cl',
            password='PasswordSeguro123!',
        )
        self.tipo_indef = TipoContrato.objects.create(
            nombre='INDEFINIDO',
            hereda_a_nueva_temporada=True,
        )
        self.tipo_plazo = TipoContrato.objects.create(
            nombre='PLAZO FIJO',
            hereda_a_nueva_temporada=False,
        )
        self.temp_anterior = Temporada.objects.create(
            nombre='TEMPORADA 2025-2026',
            fruta='CEREZA',
            fecha_inicio=date(2025, 10, 1),
            fecha_fin=date(2026, 3, 31),
            estado='EN_CURSO',
            es_vigente_defecto=True,
        )
        self.faena_packing = Faena.objects.create(
            temporada=self.temp_anterior,
            nombre='PLANTA CENTRAL',
            codigo='PC-01',
            tipo=Faena.TipoFaena.PLANTA_PACKING,
        )
        self.cuadrilla_base = Cuadrilla.objects.create(
            faena=self.faena_packing,
            nombre='LINEA EMBALAJE 1',
            codigo='EMB-01',
        )
        self.col_indef = Colaborador.objects.create(
            rut='12.345.678-5',
            nombre_completo='MARIA PEREZ',
            tipo_contrato='INDEFINIDO',
            temporada=self.temp_anterior,
            faena=self.faena_packing,
            cargo='JEFE DE LINEA',
            estado=Colaborador.Estado.VIGENTE,
        )
        self.col_plazo = Colaborador.objects.create(
            rut='15.678.901-2',
            nombre_completo='JUAN TEMPORAL',
            tipo_contrato='PLAZO FIJO',
            temporada=self.temp_anterior,
            faena=self.faena_packing,
            cargo='EMBALADOR',
            estado=Colaborador.Estado.VIGENTE,
        )

    def test_abrir_temporada_hereda_indefinidos_y_clona_faenas(self):
        nueva, historial = abrir_nueva_temporada(
            nombre='TEMPORADA 2026-2027',
            fruta='CEREZA',
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2027, 3, 31),
            estado='EN_CURSO',
            es_vigente_defecto=True,
            temporada_origen=self.temp_anterior,
            heredar_indefinidos=True,
            clonar_faenas=True,
            clonar_cuadrillas=True,
            usuario=self.admin,
        )

        self.assertEqual(historial.colaboradores_heredados, 1)
        self.assertEqual(historial.faenas_clonadas, 1)
        self.assertEqual(historial.cuadrillas_clonadas, 1)

        # El contrato Indefinido se hereda; el Plazo Fijo NO
        self.assertTrue(
            DotacionTemporada.objects.filter(
                colaborador=self.col_indef,
                temporada=nueva,
                es_heredado=True,
            ).exists()
        )
        self.assertFalse(
            DotacionTemporada.objects.filter(
                colaborador=self.col_plazo,
                temporada=nueva,
            ).exists()
        )

        # La foto de la temporada anterior queda preservada para comparativos
        self.assertEqual(
            DotacionTemporada.objects.filter(temporada=self.temp_anterior).count(),
            2,
        )
        self.assertEqual(Faena.objects.filter(temporada=nueva).count(), 1)
        self.assertEqual(Cuadrilla.objects.filter(faena__temporada=nueva).count(), 1)
        self.assertEqual(HistorialAperturaTemporada.objects.filter(temporada=nueva).count(), 1)

    def test_cerrar_temporada_congela_estado_y_metricas(self):
        cerrada = cerrar_temporada(self.temp_anterior, usuario=self.admin)
        self.assertEqual(cerrada.estado, 'FINALIZADA')
        self.assertFalse(cerrada.es_vigente_defecto)
        metricas = obtener_metricas_caja_temporada(cerrada)
        self.assertEqual(metricas['dotacion_total'], 2)
        self.assertEqual(metricas['faenas_total'], 1)

    def test_dashboard_muestra_calendario_y_selector_banner_superior(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'headerTemporadaSelector')
        self.assertContains(resp, 'bopsDashboardCalendarCard')
        self.assertContains(resp, 'TEMPORADA 2025-2026')

    def test_cambiar_temporada_activa_en_sesion(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('cambiar_temporada_activa'),
            {'temporada_id': self.temp_anterior.id, 'next': reverse('dashboard')},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.client.session.get('temporada_activa_id'), self.temp_anterior.id)

    def test_vista_temporadas_operaciones_carga_correctamente(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('operaciones:operaciones_temporadas:index'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Gestión de Temporadas Operativas')
        self.assertContains(resp, 'Abrir Nueva Temporada')
