import hashlib
from django.conf import settings
from django.db import models

from core.crypto import EncryptedTextField


class ReglaAsistencia(models.Model):
    """Regla horaria sincronizada con los turnos de RRHH."""

    nombre_turno = models.CharField(max_length=100, unique=True)
    entrada_teorica = models.TimeField()
    salida_teorica = models.TimeField()
    minutos_colacion = models.PositiveIntegerField(default=60)
    holgura_atraso = models.PositiveIntegerField(default=5)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre_turno']
        verbose_name = 'Regla de Asistencia'
        verbose_name_plural = 'Reglas de Asistencia'

    def __str__(self):
        return f'{self.nombre_turno} ({self.entrada_teorica.strftime("%H:%M")} - {self.salida_teorica.strftime("%H:%M")})'


class PerfilBiometricoColaborador(models.Model):
    """Perfil biométrico y credenciales locales de reloj control por colaborador."""

    class Estado(models.TextChoices):
        ACTIVO = 'ACTIVO', 'Activo'
        SUSPENDIDO = 'SUSPENDIDO', 'Suspendido'

    colaborador = models.OneToOneField(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='perfil_biometrico_asistencia',
    )
    codigo_reloj = models.CharField(max_length=32, unique=True, verbose_name='Código Reloj / Terminal')
    enrolado_huella = models.BooleanField(default=False, verbose_name='Huella Enrolada')
    enrolado_facial = models.BooleanField(default=False, verbose_name='Rostro Enrolado')
    template_hash = models.CharField(max_length=64, blank=True, verbose_name='Hash Biométrico (SHA-256)')
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.ACTIVO)
    ultimo_enrolamiento = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['colaborador__nombre_completo']
        verbose_name = 'Perfil Biométrico de Asistencia'
        verbose_name_plural = 'Perfiles Biométricos de Asistencia'

    def __str__(self):
        return f'{self.colaborador.nombre_completo} [{self.codigo_reloj}]'


class MarcajeAsistencia(models.Model):
    """Registro de marcación diaria de entrada/salida con hash de integridad."""

    class TipoMarcaje(models.TextChoices):
        ENTRADA = 'ENTRADA', 'Entrada'
        SALIDA = 'SALIDA', 'Salida'
        INICIO_COLACION = 'INICIO_COLACION', 'Inicio Colación'
        FIN_COLACION = 'FIN_COLACION', 'Fin Colación'

    class OrigenMarcaje(models.TextChoices):
        BIOMETRICO_LOCAL = 'BIOMETRICO_LOCAL', 'Terminal Biométrico Local'
        MANUAL = 'MANUAL', 'Registro Manual'
        IMPORTACION_CSV = 'IMPORTACION_CSV', 'Importación CSV / Reloj'

    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='marcajes_asistencia',
    )
    fecha = models.DateField(db_index=True)
    hora = models.TimeField()
    tipo = models.CharField(max_length=20, choices=TipoMarcaje.choices, default=TipoMarcaje.ENTRADA)
    origen = models.CharField(max_length=25, choices=OrigenMarcaje.choices, default=OrigenMarcaje.BIOMETRICO_LOCAL)
    regla_turno = models.ForeignKey(
        ReglaAsistencia,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marcajes',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marcajes_asistencia',
    )
    minutos_atraso = models.PositiveIntegerField(default=0)
    hash_integridad = models.CharField(max_length=64, blank=True, editable=False)
    observacion = models.CharField(max_length=255, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marcajes_registrados',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-hora', '-id']
        verbose_name = 'Marcaje de Asistencia'
        verbose_name_plural = 'Marcajes de Asistencia'
        indexes = [
            models.Index(fields=['fecha', 'colaborador']),
        ]

    def calcular_hash_integridad(self):
        raw = f'{self.colaborador_id}|{self.fecha}|{self.hora}|{self.tipo}|{self.origen}'
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    def save(self, *args, **kwargs):
        if not self.hash_integridad:
            self.hash_integridad = self.calcular_hash_integridad()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.colaborador_id} - {self.fecha} {self.hora.strftime("%H:%M")} ({self.tipo})'


class IncidenciaAsistencia(models.Model):
    """Licencias médicas, vacaciones, permisos, ausencias y horas extra."""

    class TipoIncidencia(models.TextChoices):
        LICENCIA_MEDICA = 'LICENCIA_MEDICA', 'Licencia Médica'
        VACACIONES = 'VACACIONES', 'Vacaciones Legales'
        PERMISO_CON_GOCE = 'PERMISO_CON_GOCE', 'Permiso con Goce'
        PERMISO_SIN_GOCE = 'PERMISO_SIN_GOCE', 'Permiso sin Goce'
        AUSENCIA = 'AUSENCIA', 'Ausencia Injustificada'
        HORAS_EXTRA = 'HORAS_EXTRA', 'Horas Extra'

    class EstadoIncidencia(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        APROBADA = 'APROBADA', 'Aprobada'
        RECHAZADA = 'RECHAZADA', 'Rechazada'

    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='incidencias_asistencia',
    )
    tipo = models.CharField(max_length=25, choices=TipoIncidencia.choices)
    fecha_inicio = models.DateField(db_index=True)
    fecha_fin = models.DateField(db_index=True)
    horas_extra = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    estado = models.CharField(max_length=15, choices=EstadoIncidencia.choices, default=EstadoIncidencia.APROBADA)
    motivo = EncryptedTextField(blank=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='incidencias_aprobadas',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='incidencias_creadas',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha_inicio', '-id']
        verbose_name = 'Incidencia de Asistencia'
        verbose_name_plural = 'Incidencias de Asistencia'

    def __str__(self):
        return f'{self.colaborador_id} | {self.get_tipo_display()} ({self.fecha_inicio} - {self.fecha_fin})'

    @property
    def dias_totales(self):
        if self.fecha_fin < self.fecha_inicio:
            return 0
        return (self.fecha_fin - self.fecha_inicio).days + 1


class CierreMensualAsistencia(models.Model):
    """Consolidado mensual por colaborador listo para cálculo de remuneraciones."""

    anio = models.PositiveIntegerField()
    mes = models.PositiveSmallIntegerField()
    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='cierres_asistencia',
    )
    dias_trabajados = models.PositiveSmallIntegerField(default=30)
    dias_licencia = models.PositiveSmallIntegerField(default=0)
    dias_vacaciones = models.PositiveSmallIntegerField(default=0)
    dias_ausencia_sin_goce = models.PositiveSmallIntegerField(default=0)
    minutos_atraso_total = models.PositiveIntegerField(default=0)
    horas_extra_aprobadas = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    cerrado = models.BooleanField(default=False)
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cierres_asistencia_realizados',
    )
    cerrado_en = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-anio', '-mes', 'colaborador__nombre_completo']
        verbose_name = 'Cierre Mensual de Asistencia'
        verbose_name_plural = 'Cierres Mensuales de Asistencia'
        constraints = [
            models.UniqueConstraint(
                fields=['anio', 'mes', 'colaborador'],
                name='asistencia_cierre_mensual_unique',
            )
        ]

    def __str__(self):
        return f'{self.colaborador_id} | {self.mes:02d}/{self.anio}'
