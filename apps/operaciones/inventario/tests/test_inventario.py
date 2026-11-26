from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.operaciones.faenas.models import Faena
from apps.operaciones.inventario.models import Bodega, CategoriaProducto, MovimientoInventario, Producto
from apps.operaciones.inventario.services.inventario_service import registrar_entrega_epp, registrar_movimiento


class InventarioYEppTests(TestCase):
    """Pruebas de Kardex PMP, control de stock y entrega de EPP conectado a RRHH."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='bodeguero', password='secret', email='b@nimbus.cl')
        self.temporada = Temporada.objects.create(nombre='TEMP 2026', fecha_inicio=date(2026, 10, 1), es_vigente_defecto=True)
        self.faena = Faena.objects.create(temporada=self.temporada, nombre='PACKING SUR', codigo='PS')
        self.bodega = Bodega.objects.create(codigo='BOD-EPP', nombre='PAÑOL EPP', tipo=Bodega.TipoBodega.EPP, faena=self.faena)
        self.cat_epp = CategoriaProducto.objects.create(codigo='EPP', nombre='SEGURIDAD Y CALZADO', es_epp=True)
        self.zapato = Producto.objects.create(
            sku='EPP-ZAP-42',
            nombre='ZAPATO DE SEGURIDAD DIELECTRICO',
            categoria=self.cat_epp,
            unidad_medida=Producto.UnidadMedida.PAR,
            stock_minimo=Decimal('5.000'),
        )
        self.colab = Colaborador.objects.create(
            rut='15999888-7',
            nombre_completo='JUAN CARLOS DIAZ',
            estado=Colaborador.Estado.VIGENTE,
            talla_ropa='L',
            numero_calzado='42',
            faena=self.faena,
        )

    def test_entrega_epp_resuelve_calzado_rrhh_y_descuenta_stock(self):
        registrar_movimiento(
            tipo=MovimientoInventario.TipoMovimiento.AJUSTE_POSITIVO,
            producto=self.zapato,
            bodega_destino=self.bodega,
            cantidad=Decimal('10'),
            costo_unitario=Decimal('25000'),
            usuario=self.user,
        )
        entrega = registrar_entrega_epp(
            colaborador=self.colab,
            producto=self.zapato,
            bodega=self.bodega,
            cantidad=Decimal('1'),
            usuario=self.user,
        )
        self.zapato.refresh_from_db()
        self.assertEqual(entrega.talla_entregada, '42')
        self.assertEqual(entrega.faena, self.faena)
        self.assertEqual(self.zapato.stock_actual, Decimal('9.000'))
        self.assertEqual(self.zapato.costo_promedio, Decimal('25000.00'))

    def test_bloquea_entrega_sin_stock_suficiente(self):
        with self.assertRaises(ValidationError):
            registrar_entrega_epp(
                colaborador=self.colab,
                producto=self.zapato,
                bodega=self.bodega,
                cantidad=Decimal('1'),
                usuario=self.user,
            )

    def test_vista_inventario_epp(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse('operaciones:operaciones_inventario:index') + '?tab=epp')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Registrar Entrega EPP / Ropa (RRHH)')

    def test_api_tallas_ficha_epp_reposicion_y_excel(self):
        self.client.force_login(self.user)
        resp_api = self.client.get(reverse('operaciones:operaciones_inventario:api_colaborador_tallas', args=[self.colab.rut]))
        self.assertEqual(resp_api.status_code, 200)
        self.assertEqual(resp_api.json()['numero_calzado'], '42')

        resp_ficha = self.client.get(reverse('operaciones:operaciones_inventario:ficha_epp_colaborador', args=[self.colab.rut]))
        self.assertEqual(resp_ficha.status_code, 200)
        self.assertContains(resp_ficha, 'JUAN CARLOS DIAZ')

        resp_rep = self.client.post(reverse('operaciones:operaciones_inventario:reponer_producto', args=[self.zapato.pk]))
        self.assertEqual(resp_rep.status_code, 302)

        resp_xlsx = self.client.get(reverse('operaciones:operaciones_inventario:exportar_stock'))
        self.assertEqual(resp_xlsx.status_code, 200)
        self.assertIn('spreadsheetml', resp_xlsx['Content-Type'])
