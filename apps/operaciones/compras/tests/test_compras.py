from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import CentroCosto
from apps.operaciones.compras.models import (
    OrdenCompra,
    OrdenCompraItem,
    Proveedor,
    RequisicionCompra,
    RequisicionItem,
)
from apps.operaciones.compras.services.compras_service import (
    anular_orden_compra,
    convertir_requisicion_a_oc,
    registrar_recepcion_orden_compra,
    resolver_requisicion,
)
from apps.operaciones.faenas.models import Faena
from apps.operaciones.inventario.models import Bodega, CategoriaProducto, Producto, StockBodega


class ComprasAbastecimientoTests(TestCase):
    """Pruebas del flujo Requisición -> Aprobación -> OC -> Recepción en Bodega (PMP)."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='comprador', password='secret', email='c@nimbus.cl')
        self.temporada = Temporada.objects.create(nombre='TEMP CEREZA', fecha_inicio=date(2026, 11, 1), es_vigente_defecto=True)
        self.cc = CentroCosto.objects.create(codigo='CC-102', nombre='PACKING')
        self.faena = Faena.objects.create(temporada=self.temporada, nombre='PACKING CENTRAL', codigo='PC', centro_costo=self.cc)
        self.bodega = Bodega.objects.create(codigo='BOD-PACK', nombre='BODEGA PACKING', faena=self.faena)
        self.cat = CategoriaProducto.objects.create(codigo='PACK', nombre='MATERIALES PACKING')
        self.caja = Producto.objects.create(sku='CAJ-5KG', nombre='CAJA CARTON EXPORT 5KG', categoria=self.cat)
        self.proveedor = Proveedor.objects.create(rut='76.555.444-3', razon_social='ENVASES DEL SUR SPA')

    def test_flujo_completo_compra_a_inventario_pmp(self):
        req = RequisicionCompra.objects.create(
            solicitante=self.user,
            temporada=self.temporada,
            faena=self.faena,
            centro_costo=self.cc,
            justificacion='Stock inicio campaña cereza',
        )
        RequisicionItem.objects.create(requisicion=req, producto=self.caja, cantidad_solicitada=Decimal('1000'))
        resolver_requisicion(req, aprobar=True, usuario=self.user)
        self.assertEqual(req.estado, RequisicionCompra.Estado.APROBADA)

        oc = OrdenCompra.objects.create(
            proveedor=self.proveedor,
            requisicion=req,
            faena=self.faena,
            centro_costo=self.cc,
            bodega_destino=self.bodega,
            creado_por=self.user,
        )
        item = OrdenCompraItem.objects.create(
            orden_compra=oc,
            producto=self.caja,
            cantidad_pedida=Decimal('1000'),
            precio_unitario_neto=Decimal('850'),
        )
        oc.recalcular_total()
        self.assertEqual(oc.total_neto, Decimal('850000.00'))

        registrar_recepcion_orden_compra(
            orden_compra=oc,
            numero_documento='GD-10452',
            cantidades_por_item={item.pk: Decimal('400')},
            usuario=self.user,
        )
        oc.refresh_from_db()
        self.caja.refresh_from_db()
        self.assertEqual(oc.estado, OrdenCompra.Estado.RECEPCION_PARCIAL)
        self.assertEqual(self.caja.stock_actual, Decimal('400.000'))
        self.assertEqual(self.caja.costo_promedio, Decimal('850.00'))

        registrar_recepcion_orden_compra(
            orden_compra=oc,
            numero_documento='GD-10499',
            cantidades_por_item={item.pk: Decimal('600')},
            usuario=self.user,
        )
        oc.refresh_from_db()
        sb = StockBodega.objects.get(bodega=self.bodega, producto=self.caja)
        self.assertEqual(oc.estado, OrdenCompra.Estado.RECIBIDA)
        self.assertEqual(sb.cantidad, Decimal('1000.000'))

    def test_vista_compras(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse('operaciones:operaciones_compras:index'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Emitir Orden de Compra')

    def test_convertir_requisicion_a_oc_detalle_anulacion_y_excel(self):
        req = RequisicionCompra.objects.create(solicitante=self.user, faena=self.faena, centro_costo=self.cc)
        it_req = RequisicionItem.objects.create(requisicion=req, producto=self.caja, cantidad_solicitada=Decimal('250'))
        resolver_requisicion(req, aprobar=True, usuario=self.user)

        oc = convertir_requisicion_a_oc(
            requisicion=req,
            proveedor=self.proveedor,
            bodega_destino=self.bodega,
            precios_por_item={it_req.pk: Decimal('900')},
            usuario=self.user,
        )
        req.refresh_from_db()
        self.assertEqual(req.estado, RequisicionCompra.Estado.CONVERTIDA_OC)
        self.assertEqual(oc.total_neto, Decimal('225000.00'))

        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('operaciones:operaciones_compras:detalle_requisicion', args=[req.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('operaciones:operaciones_compras:detalle_oc', args=[oc.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('operaciones:operaciones_compras:exportar_ocs')).status_code, 200)

        anular_orden_compra(oc, usuario=self.user)
        oc.refresh_from_db()
        self.assertEqual(oc.estado, OrdenCompra.Estado.ANULADA)
