from datetime import date, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.administracion_finanzas.rrhh.models import Colaborador, Turno

from .models import (
    CierreMensualAsistencia,
    IncidenciaAsistencia,
    MarcajeAsistencia,
    PerfilBiometricoColaborador,
    ReglaAsistencia,
)
from .services import (
    generar_cierre_mensual,
    generar_hash_biometrico_local,
    registrar_marcaje_biometrico_local,
)

User = get_user_model()


class AsistenciaModuloTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admin_asistencia',
            email='admin@nimbus.cl',
            password='PasswordTest123!',
        )
        self.turno = Turno.objects.create(
            nombre_turno='DIURNO TEST',
            entrada_teorica=time(8, 0),
            salida_teorica=time(17, 30),
            minutos_colacion=60,
            holgura_atraso=10,
        )
        self.colaborador = Colaborador.objects.create(
            rut='12345678-9',
            nombre_completo='Juan Perez Test',
            turno='DIURNO TEST',
            estado=Colaborador.Estado.VIGENTE,
        )

    def test_sincronizacion_turno_crea_regla_asistencia(self):
        regla = ReglaAsistencia.objects.filter(nombre_turno='DIURNO TEST').first()
        self.assertIsNotNone(regla)
        self.assertEqual(regla.entrada_teorica, time(8, 0))

    def test_marcaje_biometrico_local_y_calculo_atraso(self):
        codigo = 'BIO-9001'
        PerfilBiometricoColaborador.objects.create(
            colaborador=self.colaborador,
            codigo_reloj=codigo,
            enrolado_huella=True,
            template_hash=generar_hash_biometrico_local(self.colaborador, codigo),
        )
        marcaje = registrar_marcaje_biometrico_local(
            codigo_reloj=codigo,
            tipo=MarcajeAsistencia.TipoMarcaje.ENTRADA,
            fecha=date(2026, 11, 25),
            hora=time(8, 25),
            registrado_por=self.user,
        )
        self.assertEqual(marcaje.minutos_atraso, 25)
        self.assertEqual(len(marcaje.hash_integridad), 64)

    def test_cierre_mensual_descuenta_ausencias_y_suma_horas_extra(self):
        IncidenciaAsistencia.objects.create(
            colaborador=self.colaborador,
            tipo=IncidenciaAsistencia.TipoIncidencia.PERMISO_SIN_GOCE,
            fecha_inicio=date(2026, 11, 10),
            fecha_fin=date(2026, 11, 11),
            estado=IncidenciaAsistencia.EstadoIncidencia.APROBADA,
        )
        IncidenciaAsistencia.objects.create(
            colaborador=self.colaborador,
            tipo=IncidenciaAsistencia.TipoIncidencia.HORAS_EXTRA,
            fecha_inicio=date(2026, 11, 12),
            fecha_fin=date(2026, 11, 12),
            horas_extra=Decimal('3.50'),
            estado=IncidenciaAsistencia.EstadoIncidencia.APROBADA,
        )
        resultados = generar_cierre_mensual(2026, 11, usuario=self.user, cerrar_definitivo=True)
        self.assertEqual(len(resultados), 1)
        cierre = CierreMensualAsistencia.objects.get(anio=2026, mes=11, colaborador=self.colaborador)
        self.assertEqual(cierre.dias_ausencia_sin_goce, 2)
        self.assertEqual(cierre.dias_trabajados, 28)
        self.assertEqual(cierre.horas_extra_aprobadas, Decimal('3.50'))
        self.assertTrue(cierre.cerrado)

    def test_vistas_asistencia_responden_200(self):
        client = Client(HTTP_HOST='127.0.0.1:8000')
        client.force_login(self.user)
        for url_name in [
            'asistencia_index',
            'asistencia_biometria_local',
            'asistencia_incidencias',
            'asistencia_cierre_mensual',
            'asistencia_cierre_exportar_csv',
        ]:
            resp = client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, f'Falló {url_name}')
