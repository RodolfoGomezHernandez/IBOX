from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import CentroCosto, Turno
from apps.operaciones.faenas.models import Cuadrilla, Faena
from apps.operaciones.inventario.models import Bodega, CategoriaProducto, MovimientoInventario, Producto
from apps.operaciones.inventario.services.inventario_service import registrar_movimiento
from apps.operaciones.produccion.models import LineaPacking, OrdenMantenimientoPacking, OrdenTrabajoPacking, PalletPacking
from apps.operaciones.produccion.services.produccion_service import (
    registrar_consumo_adicional_parte,
    registrar_pallet_packing,
    registrar_parte_diario_y_consumos,
)


class ProduccionPackingTests(TestCase):
    """Pruebas de Producción orientada a Packing: OT, Partes Diarios y Consumo de Insumos."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='jefe_packing', password='secret', email='p@nimbus.cl')
        self.temporada = Temporada.objects.create(nombre='CEREZA 2026', fecha_inicio=date(2026, 11, 1), es_vigente_defecto=True)
        self.cc = CentroCosto.objects.create(codigo='CC-102', nombre='PACKING')
        self.turno = Turno.objects.create(nombre_turno='TURNO DIA', entrada_teorica='08:00', salida_teorica='18:00')
        self.faena = Faena.objects.create(temporada=self.temporada, nombre='PLANTA PACKING NORTE', codigo='PPN', centro_costo=self.cc)
        self.cuadrilla = Cuadrilla.objects.create(faena=self.faena, nombre='CUADRILLA L1', turno=self.turno, dotacion_objetivo=20)
        self.linea = LineaPacking.objects.create(faena=self.faena, codigo='L1', nombre='CALIBRADORA 1', especie_principal='CEREZA', capacidad_cajas_hora=600)
        self.bodega = Bodega.objects.create(codigo='BOD-P1', nombre='BODEGA LINEA 1', tipo=Bodega.TipoBodega.PACKING, faena=self.faena)
        self.cat = CategoriaProducto.objects.create(codigo='PACK', nombre='CAJAS')
        self.caja = Producto.objects.create(sku='CAJ-CER-5K', nombre='CAJA CEREZA 5 KG', categoria=self.cat)
        registrar_movimiento(
            tipo=MovimientoInventario.TipoMovimiento.AJUSTE_POSITIVO,
            producto=self.caja,
            bodega_destino=self.bodega,
            cantidad=Decimal('500'),
            costo_unitario=Decimal('900'),
            usuario=self.user,
        )

    def test_parte_diario_packing_calcula_kpis_y_descuenta_insumos(self):
        ot = OrdenTrabajoPacking.objects.create(
            temporada=self.temporada,
            faena=self.faena,
            linea=self.linea,
            centro_costo=self.cc,
            turno=self.turno,
            especie='CEREZA',
            variedad='SANTINA',
            formato_caja='CAJA 5 KG',
            calibre_objetivo='2J',
            meta_cajas=1000,
        )
        parte = registrar_parte_diario_y_consumos(
            orden_trabajo=ot,
            cuadrilla=self.cuadrilla,
            fecha=date(2026, 11, 25),
            dotacion_presente=20,
            horas_trabajadas=Decimal('8.00'),
            kilos_ingresados=Decimal('2500.00'),
            cajas_producidas=400,
            kilos_embalados=Decimal('2000.00'),
            kilos_descarte=Decimal('500.00'),
            pallets_armados=4,
            consumos=[{'bodega': self.bodega, 'producto': self.caja, 'cantidad': Decimal('400')}],
            usuario=self.user,
        )
        ot.refresh_from_db()
        self.caja.refresh_from_db()
        self.assertEqual(ot.estado, OrdenTrabajoPacking.Estado.EN_PROCESO)
        self.assertEqual(ot.total_cajas_producidas, 400)
        self.assertEqual(ot.porcentaje_avance, Decimal('40.0'))
        self.assertEqual(parte.rendimiento_porcentaje, Decimal('80.0'))
        self.assertEqual(parte.cajas_por_hh, Decimal('2.50'))
        self.assertEqual(self.caja.stock_actual, Decimal('100.000'))

    def test_hub_y_vista_produccion_packing(self):
        self.client.force_login(self.user)
        resp_hub = self.client.get(reverse('operaciones:hub'))
        resp_prod = self.client.get(reverse('operaciones:operaciones_produccion:index'))
        self.assertEqual(resp_hub.status_code, 200)
        self.assertEqual(resp_prod.status_code, 200)
        self.assertContains(resp_hub, 'Gerencia de Operaciones')
        self.assertContains(resp_prod, 'Programar OT de Packing')

    def test_pallets_mantenimiento_consumo_adicional_y_excel(self):
        ot = OrdenTrabajoPacking.objects.create(
            temporada=self.temporada,
            faena=self.faena,
            linea=self.linea,
            centro_costo=self.cc,
            especie='CEREZA',
            formato_caja='CAJA 5 KG',
            meta_cajas=500,
        )
        parte = registrar_parte_diario_y_consumos(
            orden_trabajo=ot,
            cuadrilla=self.cuadrilla,
            cajas_producidas=100,
            kilos_ingresados=Decimal('600'),
            kilos_embalados=Decimal('500'),
            usuario=self.user,
        )
        registrar_consumo_adicional_parte(parte_diario=parte, bodega=self.bodega, producto=self.caja, cantidad=Decimal('100'), usuario=self.user)
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.stock_actual, Decimal('400.000'))

        pallet = registrar_pallet_packing(orden_trabajo=ot, cantidad_cajas=100, kilos_netos=Decimal('500.00'), calibre='2J', usuario=self.user)
        self.assertEqual(pallet.estado, PalletPacking.Estado.ARMADO)

        mt = OrdenMantenimientoPacking.objects.create(
            faena=self.faena,
            linea=self.linea,
            equipo='CALIBRADORA 1',
            descripcion_trabajo='Cambio de correa',
        )
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('operaciones:operaciones_produccion:detalle_ot', args=[ot.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('operaciones:operaciones_produccion:exportar_partes')).status_code, 200)
        resp_mt = self.client.post(reverse('operaciones:operaciones_produccion:cerrar_mantencion', args=[mt.pk]))
        self.assertEqual(resp_mt.status_code, 302)
        mt.refresh_from_db()
        self.assertEqual(mt.estado, OrdenMantenimientoPacking.Estado.CERRADA)
