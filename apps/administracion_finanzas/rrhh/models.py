import re
import unicodedata
import uuid
from datetime import date
from functools import lru_cache

from django.apps import apps
from django.contrib.auth.models import User
from django.db import models

from .rut import formatear_rut, rut_variantes


NO_APLICA_NORMALIZADO = 'NO APLICA'
GERENCIAS_OFICIALES = (
    'Gerencia Operaciones',
    'Gerencia Administracion y Finanzas',
    'Gerencia Desarrollo Organizacional',
    'Gerencia Comercial',
    'Gerencia Aseguramiento de Calidad',
    'Gerencia Tecnica',
)


@lru_cache(maxsize=4096)
def normalizar_texto_match(valor):
    if valor is None:
        return ''
    texto = str(valor).strip()
    if not texto:
        return ''
    texto = unicodedata.normalize('NFKD', texto)
    texto = texto.encode('ascii', 'ignore').decode('ascii')
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip().upper()


class GerenciaArea(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    nombre_normalizado = models.CharField(max_length=150, unique=True, db_index=True)
    codigo = models.CharField(max_length=30, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    orden = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_gerencia_area.cache_clear()
        normalizar_gerencia_oficial.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_gerencia_area.cache_clear()
        normalizar_gerencia_oficial.cache_clear()

    def __str__(self):
        return self.nombre

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Gerencia / Área'
        verbose_name_plural = 'Gerencias / Áreas'


class Seccion(models.Model):
    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, db_index=True)
    gerencia = models.ForeignKey(
        GerenciaArea,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='secciones',
    )
    codigo = models.CharField(max_length=30, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_seccion_estandar.cache_clear()
        normalizar_seccion_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_seccion_estandar.cache_clear()
        normalizar_seccion_estandar.cache_clear()

    def __str__(self):
        if self.gerencia:
            return f'{self.nombre} ({self.gerencia.nombre})'
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Sección'
        verbose_name_plural = 'Secciones'
        unique_together = ('nombre_normalizado', 'gerencia')


class Turno(models.Model):
    nombre_turno = models.CharField(max_length=100, unique=True)
    nombre_normalizado = models.CharField(max_length=100, unique=True, db_index=True)
    entrada_teorica = models.TimeField()
    salida_teorica = models.TimeField()
    minutos_colacion = models.PositiveIntegerField(default=60)
    holgura_atraso = models.PositiveIntegerField(default=5)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre_turno = (self.nombre_turno or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre_turno)
        super().save(*args, **kwargs)
        if apps.is_installed('apps.administracion_finanzas.rrhh.asistencia'):
            try:
                from apps.administracion_finanzas.rrhh.asistencia.models import ReglaAsistencia
                ReglaAsistencia.objects.update_or_create(
                    nombre_turno=self.nombre_turno,
                    defaults={
                        'entrada_teorica': self.entrada_teorica,
                        'salida_teorica': self.salida_teorica,
                        'minutos_colacion': self.minutos_colacion,
                        'holgura_atraso': self.holgura_atraso,
                    },
                )
            except Exception:
                pass
        resolver_turno_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        if apps.is_installed('apps.administracion_finanzas.rrhh.asistencia'):
            try:
                from apps.administracion_finanzas.rrhh.asistencia.models import ReglaAsistencia
                ReglaAsistencia.objects.filter(nombre_turno=self.nombre_turno).delete()
            except Exception:
                pass
        super().delete(*args, **kwargs)
        resolver_turno_estandar.cache_clear()

    def __str__(self):
        return f'{self.nombre_turno} ({self.entrada_teorica.strftime("%H:%M")} - {self.salida_teorica.strftime("%H:%M")})'

    class Meta:
        ordering = ['nombre_turno']
        verbose_name = 'Turno'
        verbose_name_plural = 'Turnos'


class CentroCosto(models.Model):
    codigo = models.CharField(max_length=50, unique=True, db_index=True)
    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, db_index=True)
    gerencias = models.ManyToManyField(
        GerenciaArea,
        blank=True,
        related_name='centros_costo',
    )
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def gerencias_texto(self):
        """Retorna los nombres de las gerencias asociadas concatenados."""
        return ", ".join(self.gerencias.values_list('nombre', flat=True))

    def _propagar_cambio_codigo(self, codigo_anterior, nuevo_codigo):
        """
        Propaga atómicamente el cambio de código a los colaboradores y solicitudes
        de dotación asociados al código anterior.
        """
        if not codigo_anterior or not nuevo_codigo or codigo_anterior == nuevo_codigo:
            return

        import logging
        from django.apps import apps
        from django.db import transaction
        logger = logging.getLogger(__name__)

        try:
            with transaction.atomic():
                filtro_cc = (
                    models.Q(centro_costo__iexact=codigo_anterior) |
                    models.Q(centro_costo__istartswith=f"{codigo_anterior} -") |
                    models.Q(centro_costo__istartswith=f"{codigo_anterior}-")
                )

                Colaborador = apps.get_model('dotacion', 'Colaborador')
                total_colabs = Colaborador.objects.filter(filtro_cc).update(centro_costo=nuevo_codigo)

                total_sols = 0
                try:
                    SolicitudDotacion = apps.get_model('reclutamiento', 'SolicitudDotacion')
                    total_sols = SolicitudDotacion.objects.filter(filtro_cc).update(centro_costo=nuevo_codigo)
                except Exception as err_sols:
                    logger.warning("No se pudo propagar centro de costo a SolicitudDotacion: %s", err_sols)

                logger.info(
                    "Propagación exitosa de Centro de Costo de '%s' a '%s' (Colaboradores: %d, Solicitudes: %d).",
                    codigo_anterior, nuevo_codigo, total_colabs, total_sols
                )
        except Exception as e:
            logger.error(
                "Error propagando cambio de código de Centro de Costo de '%s' a '%s': %s",
                codigo_anterior, nuevo_codigo, e
            )
            raise

    def save(self, *args, **kwargs):
        self.codigo = (self.codigo or '').strip().upper()
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)

        codigo_anterior = None
        if self.pk:
            viejo = CentroCosto.objects.filter(pk=self.pk).values('codigo').first()
            if viejo and viejo.get('codigo') and viejo['codigo'] != self.codigo:
                codigo_anterior = viejo['codigo']

        super().save(*args, **kwargs)
        resolver_centro_costo_estandar.cache_clear()

        if codigo_anterior:
            self._propagar_cambio_codigo(codigo_anterior, self.codigo)

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_centro_costo_estandar.cache_clear()

    def __str__(self):
        return f'{self.codigo} - {self.nombre}' if self.codigo else self.nombre

    class Meta:
        ordering = ['codigo', 'nombre']
        verbose_name = 'Centro de Costo'
        verbose_name_plural = 'Centros de Costo'


class CargoEstandar(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    nombre_normalizado = models.CharField(max_length=150, unique=True, db_index=True)
    seccion = models.ForeignKey(
        'Seccion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cargos',
        help_text='Sección organizacional a la que pertenece este cargo',
    )
    aliases = models.TextField(
        blank=True,
        help_text='Lista de alias separados por coma o salto de linea.',
    )
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_cargo_estandar.cache_clear()
        normalizar_gerencia_oficial.cache_clear()
        normalizar_seccion_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_cargo_estandar.cache_clear()
        normalizar_gerencia_oficial.cache_clear()
        normalizar_seccion_estandar.cache_clear()

    def aliases_normalizados(self):
        partes = re.split(r'[\n,;]+', self.aliases or '')
        return {normalizar_texto_match(alias) for alias in partes if normalizar_texto_match(alias)}

    def __str__(self):
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Cargo Estandar'
        verbose_name_plural = 'Cargos Estandar'


class TipoContrato(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    nombre_normalizado = models.CharField(max_length=100, unique=True, db_index=True)
    codigo = models.CharField(max_length=20, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_tipo_contrato_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_tipo_contrato_estandar.cache_clear()

    def __str__(self):
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Tipo de Contrato'
        verbose_name_plural = 'Tipos de Contrato'


class Faena(models.Model):
    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.CASCADE,
        related_name='faenas',
        verbose_name='Temporada / Campaña'
    )
    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, db_index=True)
    codigo = models.CharField(max_length=30, blank=True, null=True)
    descripcion = models.CharField(max_length=255, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    orden = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.temporada_id:
            from apps.administracion_finanzas.personas.models import Temporada
            temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
            if not temp_def:
                from datetime import date
                temp_def = Temporada.objects.create(
                    nombre='TEMPORADA BASE',
                    fecha_inicio=date.today(),
                    estado='EN_CURSO',
                    es_vigente_defecto=True
                )
            self.temporada = temp_def
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_faena_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_faena_estandar.cache_clear()

    def __str__(self):
        return f'{self.codigo} - {self.nombre}' if self.codigo else self.nombre

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Faena'
        verbose_name_plural = 'Faenas'
        constraints = [
            models.UniqueConstraint(fields=['temporada', 'nombre'], name='faena_unica_por_temporada'),
            models.UniqueConstraint(fields=['temporada', 'nombre_normalizado'], name='faena_normalizada_unica_por_temporada'),
        ]


class Region(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    nombre_normalizado = models.CharField(max_length=150, unique=True, db_index=True)
    codigo = models.CharField(max_length=20, blank=True, null=True, help_text='Código o número romano (ej: X, RM, 10)')
    orden = models.PositiveIntegerField(default=100)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_region_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_region_estandar.cache_clear()

    def __str__(self):
        if self.codigo:
            return f'{self.nombre} ({self.codigo})'
        return self.nombre

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Región'
        verbose_name_plural = 'Regiones'


class Ciudad(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    nombre_normalizado = models.CharField(max_length=100, unique=True, db_index=True)
    region = models.ForeignKey(
        Region,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ciudades',
    )
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_ciudad_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_ciudad_estandar.cache_clear()

    def __str__(self):
        if self.region:
            return f'{self.nombre} ({self.region.nombre})'
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Ciudad'
        verbose_name_plural = 'Ciudades'


class Comuna(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    nombre_normalizado = models.CharField(max_length=100, unique=True, db_index=True)
    ciudad = models.ForeignKey(
        Ciudad,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='comunas',
    )
    codigo = models.CharField(max_length=20, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def region(self):
        if self.ciudad and self.ciudad.region:
            return self.ciudad.region
        return None

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_comuna_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_comuna_estandar.cache_clear()

    def __str__(self):
        if self.ciudad:
            return f'{self.nombre} ({self.ciudad.nombre})'
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Comuna'
        verbose_name_plural = 'Comunas'


class Sector(models.Model):
    nombre = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, db_index=True)
    comuna = models.ForeignKey(
        Comuna,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sectores',
    )
    codigo = models.CharField(max_length=30, blank=True, null=True)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def ciudad(self):
        if self.comuna and self.comuna.ciudad:
            return self.comuna.ciudad
        return None

    @property
    def region(self):
        if self.comuna and self.comuna.region:
            return self.comuna.region
        return None

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_sector_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_sector_estandar.cache_clear()

    def __str__(self):
        if self.comuna:
            return f'{self.nombre} ({self.comuna.nombre})'
        return self.nombre

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Sector'
        verbose_name_plural = 'Sectores'
        unique_together = ('nombre_normalizado', 'comuna')


class TallaRopa(models.Model):
    nombre = models.CharField(max_length=50, unique=True)
    nombre_normalizado = models.CharField(max_length=50, unique=True, db_index=True)
    orden = models.PositiveIntegerField(default=100)
    activo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre = (self.nombre or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre)
        super().save(*args, **kwargs)
        resolver_talla_ropa_estandar.cache_clear()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        resolver_talla_ropa_estandar.cache_clear()

    def __str__(self):
        return self.nombre

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Talla de Ropa'
        verbose_name_plural = 'Tallas de Ropa'


class SemillaCatalogo(models.Model):
    """
    Deja constancia de que un catalogo base ya fue sembrado alguna vez.

    Sin esta marca, `asegurar_configuraciones_base` volvia a crear los registros
    oficiales cada vez que el usuario vaciaba por completo un catalogo desde la
    configuracion organizacional, dando la impresion de que las acciones de
    eliminacion masiva no funcionaban.
    """

    clave = models.CharField(max_length=60, unique=True, db_index=True)
    aplicada_en = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.clave

    class Meta:
        verbose_name = 'Semilla de Catálogo'
        verbose_name_plural = 'Semillas de Catálogos'


CLAVES_SEMILLA_BASE = ('gerencias', 'turnos', 'contratos', 'regiones', 'ciudades', 'sectores', 'tallas', 'faenas', 'centros_costo')


def _debe_sembrar(clave, modelo, pendientes):
    """
    Indica si corresponde sembrar el catalogo identificado por `clave`.

    Se siembra solo la primera vez que se evalua la clave y siempre que el
    catalogo este vacio. Una vez registrada la marca, el catalogo queda bajo
    control exclusivo del usuario: si lo vacia, no se vuelve a repoblar.
    """
    if clave not in pendientes:
        return False
    SemillaCatalogo.objects.get_or_create(clave=clave)
    return not modelo.objects.exists()


class CargoPendienteHomologacion(models.Model):
    nombre_original = models.CharField(max_length=150)
    nombre_normalizado = models.CharField(max_length=150, unique=True, db_index=True)
    ultimo_origen = models.CharField(max_length=80, blank=True)
    veces_visto = models.PositiveIntegerField(default=1)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.nombre_original = (self.nombre_original or '').strip().upper()
        self.nombre_normalizado = normalizar_texto_match(self.nombre_original)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nombre_original} ({self.veces_visto})'

    class Meta:
        ordering = ['-last_seen_at']
        verbose_name = 'Cargo Pendiente de Homologacion'
        verbose_name_plural = 'Cargos Pendientes de Homologacion'


@lru_cache(maxsize=1024)
def resolver_cargo_estandar(nombre_cargo):
    cargo_normalizado = normalizar_texto_match(nombre_cargo)
    if not cargo_normalizado:
        return None

    exacto = CargoEstandar.objects.filter(nombre_normalizado=cargo_normalizado, activo=True).first()
    if exacto:
        return exacto

    for cargo in CargoEstandar.objects.filter(activo=True):
        if cargo_normalizado in cargo.aliases_normalizados():
            return cargo
    return None


@lru_cache(maxsize=1024)
def resolver_gerencia_area(valor):
    norm = normalizar_texto_match(valor)
    if not norm:
        return None
    # Intento 1: match directo por nombre o código en base de datos
    g = GerenciaArea.objects.filter(models.Q(nombre_normalizado=norm) | models.Q(codigo__iexact=norm), activo=True).first()
    if g:
        return g
    # Intento 2: normalización heurística oficial
    oficial = normalizar_gerencia_oficial(valor)
    if oficial:
        oficial_norm = normalizar_texto_match(oficial)
        g = GerenciaArea.objects.filter(nombre_normalizado=oficial_norm, activo=True).first()
        if g:
            return g
    return None


@lru_cache(maxsize=1024)
def resolver_seccion_estandar(nombre_seccion, gerencia=None):
    norm = normalizar_texto_match(nombre_seccion)
    if not norm:
        return None
    qs = Seccion.objects.filter(nombre_normalizado=norm, activo=True)
    if gerencia:
        if isinstance(gerencia, GerenciaArea):
            qs_g = qs.filter(gerencia=gerencia)
            if qs_g.exists():
                return qs_g.first()
        elif isinstance(gerencia, str):
            g_obj = resolver_gerencia_area(gerencia)
            if g_obj:
                qs_g = qs.filter(gerencia=g_obj)
                if qs_g.exists():
                    return qs_g.first()
    return qs.first()


@lru_cache(maxsize=1024)
def resolver_turno_estandar(nombre_turno):
    norm = normalizar_texto_match(nombre_turno)
    if not norm:
        return None
    return Turno.objects.filter(nombre_normalizado=norm, activo=True).first()


@lru_cache(maxsize=1024)
def resolver_centro_costo_estandar(valor_o_codigo):
    norm = normalizar_texto_match(valor_o_codigo)
    if not norm:
        return None
    cc = CentroCosto.objects.filter(models.Q(codigo__iexact=norm) | models.Q(nombre_normalizado=norm), activo=True).first()
    if cc:
        return cc
    # Buscar si el string contiene el código o nombre
    for item in CentroCosto.objects.filter(activo=True):
        if item.codigo and item.codigo in norm:
            return item
        if item.nombre_normalizado and item.nombre_normalizado in norm:
            return item
    return None


def registrar_cargo_pendiente(nombre_cargo, origen=''):
    cargo_normalizado = normalizar_texto_match(nombre_cargo)
    if not cargo_normalizado:
        return
    pendiente = CargoPendienteHomologacion.objects.filter(nombre_normalizado=cargo_normalizado).first()
    if pendiente:
        pendiente.veces_visto += 1
        if origen:
            pendiente.ultimo_origen = origen[:80]
        pendiente.save(update_fields=['veces_visto', 'ultimo_origen', 'last_seen_at'])
        return
    CargoPendienteHomologacion.objects.create(
        nombre_original=nombre_cargo,
        nombre_normalizado=cargo_normalizado,
        ultimo_origen=(origen or '')[:80],
    )


@lru_cache(maxsize=1024)
def resolver_tipo_contrato_estandar(nombre):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    return TipoContrato.objects.filter(models.Q(nombre_normalizado=norm) | models.Q(codigo__iexact=norm), activo=True).first()


@lru_cache(maxsize=1024)
def resolver_region_estandar(valor):
    norm = normalizar_texto_match(valor)
    if not norm:
        return None
    reg = Region.objects.filter(models.Q(nombre_normalizado=norm) | models.Q(codigo__iexact=norm), activo=True).first()
    if reg:
        return reg

    mapeo_aliases = {
        'REGION DE OHIGGINS': 'VI',
        'REGION DE O HIGGINS': 'VI',
        'OHIGGINS': 'VI',
        'O HIGGINS': 'VI',
        'LIBERTADOR BERNARDO OHIGGINS': 'VI',
        'REGION DEL LIBERTADOR GENERAL BERNARDO OHIGGINS': 'VI',
        'REGION DE AYSEN': 'XI',
        'AYSEN': 'XI',
        'REGION DE MAGALLANES': 'XII',
        'MAGALLANES': 'XII',
        'REGION METROPOLITANA': 'RM',
        'METROPOLITANA': 'RM',
        'SANTIAGO': 'RM',
        'REGION DE ÑUBLE': 'XVI',
        'REGION DE NUBLE': 'XVI',
        'NUBLE': 'XVI',
        'REGION DEL BIOBIO': 'VIII',
        'BIOBIO': 'VIII',
        'REGION DE LA ARAUCANIA': 'IX',
        'ARAUCANIA': 'IX',
        'REGION DE LOS RIOS': 'XIV',
        'LOS RIOS': 'XIV',
        'REGION DE LOS LAGOS': 'X',
        'LOS LAGOS': 'X',
        'REGION DE COQUIMBO': 'IV',
        'COQUIMBO': 'IV',
        'REGION DE VALPARAISO': 'V',
        'VALPARAISO': 'V',
        'REGION DE ATACAMA': 'III',
        'ATACAMA': 'III',
        'REGION DE ANTOFAGASTA': 'II',
        'ANTOFAGASTA': 'II',
        'REGION DE TARAPACA': 'I',
        'TARAPACA': 'I',
        'REGION DE ARICA Y PARINACOTA': 'XV',
        'ARICA': 'XV',
    }
    cod = mapeo_aliases.get(norm)
    if cod:
        reg = Region.objects.filter(codigo=cod, activo=True).first()
        if reg:
            return reg

    # Búsqueda parcial de coincidencias comunes
    for r in Region.objects.filter(activo=True):
        if r.codigo and r.codigo.upper() == norm:
            return r
        if r.nombre_normalizado in norm or norm in r.nombre_normalizado:
            return r
    return None


@lru_cache(maxsize=1024)
def resolver_ciudad_estandar(nombre, region=None):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    qs = Ciudad.objects.filter(nombre_normalizado=norm, activo=True)
    if region:
        if isinstance(region, Region):
            qs_r = qs.filter(region=region)
            if qs_r.exists():
                return qs_r.first()
        elif isinstance(region, str):
            r_obj = resolver_region_estandar(region)
            if r_obj:
                qs_r = qs.filter(region=r_obj)
                if qs_r.exists():
                    return qs_r.first()
    return qs.first()


@lru_cache(maxsize=1024)
def resolver_comuna_estandar(nombre, ciudad=None, region=None):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    qs = Comuna.objects.filter(nombre_normalizado=norm, activo=True)
    if ciudad:
        if isinstance(ciudad, Ciudad):
            qs_c = qs.filter(ciudad=ciudad)
            if qs_c.exists():
                return qs_c.first()
        elif isinstance(ciudad, str):
            c_obj = resolver_ciudad_estandar(ciudad, region=region)
            if c_obj:
                qs_c = qs.filter(ciudad=c_obj)
                if qs_c.exists():
                    return qs_c.first()
    if region:
        if isinstance(region, Region):
            qs_r = qs.filter(ciudad__region=region)
            if qs_r.exists():
                return qs_r.first()
        elif isinstance(region, str):
            r_obj = resolver_region_estandar(region)
            if r_obj:
                qs_r = qs.filter(ciudad__region=r_obj)
                if qs_r.exists():
                    return qs_r.first()
    return qs.first()


@lru_cache(maxsize=1024)
def resolver_sector_estandar(nombre, comuna=None):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    qs = Sector.objects.filter(nombre_normalizado=norm, activo=True)
    if comuna:
        if isinstance(comuna, Comuna):
            qs_c = qs.filter(comuna=comuna)
            if qs_c.exists():
                return qs_c.first()
        elif isinstance(comuna, str):
            c_obj = resolver_comuna_estandar(comuna)
            if c_obj:
                qs_c = qs.filter(comuna=c_obj)
                if qs_c.exists():
                    return qs_c.first()
    return qs.first()


@lru_cache(maxsize=1024)
def resolver_talla_ropa_estandar(nombre):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    return TallaRopa.objects.filter(nombre_normalizado=norm, activo=True).first()


@lru_cache(maxsize=1024)
def resolver_faena_estandar(nombre, temporada_id=None):
    norm = normalizar_texto_match(nombre)
    if not norm:
        return None
    qs = Faena.objects.filter(models.Q(nombre_normalizado=norm) | models.Q(codigo__iexact=norm), activo=True)
    if temporada_id:
        qs = qs.filter(temporada_id=temporada_id)
    return qs.first()


def asegurar_configuraciones_base():
    """
    Siembra las configuraciones organizacionales base la primera vez que se ejecuta.

    Cada bloque se siembra una sola vez en la vida de la instalacion: si el
    usuario elimina registros (incluso todos) desde la configuracion
    organizacional, no vuelven a recrearse en la siguiente carga de la pagina.
    """
    pendientes = set(CLAVES_SEMILLA_BASE) - set(
        SemillaCatalogo.objects.filter(clave__in=CLAVES_SEMILLA_BASE).values_list('clave', flat=True)
    )

    # 1. Gerencias oficiales
    if _debe_sembrar('gerencias', GerenciaArea, pendientes):
        for orden, nombre_g in enumerate(GERENCIAS_OFICIALES, start=1):
            GerenciaArea.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(nombre_g),
                defaults={'nombre': nombre_g, 'orden': orden, 'activo': True}
            )

    # 2. Turnos sincronizados desde ReglaAsistencia o estándar
    if _debe_sembrar('turnos', Turno, pendientes) or not Turno.objects.exists():
        sembrado_asistencia = False
        if apps.is_installed('apps.administracion_finanzas.rrhh.asistencia'):
            try:
                from apps.administracion_finanzas.rrhh.asistencia.models import ReglaAsistencia
                if ReglaAsistencia.objects.exists():
                    for regla in ReglaAsistencia.objects.all():
                        Turno.objects.get_or_create(
                            nombre_normalizado=normalizar_texto_match(regla.nombre_turno),
                            defaults={
                                'nombre_turno': regla.nombre_turno,
                                'entrada_teorica': regla.entrada_teorica,
                                'salida_teorica': regla.salida_teorica,
                                'minutos_colacion': regla.minutos_colacion,
                                'holgura_atraso': regla.holgura_atraso,
                                'activo': True,
                            }
                        )
                    sembrado_asistencia = True
            except Exception:
                pass
        if not sembrado_asistencia and not Turno.objects.exists():
            from datetime import time
            turnos_base = [
                ('TURNO MAÑANA', time(7, 0), time(15, 30), 45, 5),
                ('TURNO TARDE', time(15, 0), time(23, 30), 45, 5),
                ('TURNO NOCHE', time(23, 0), time(7, 30), 45, 5),
                ('TURNO ADMINISTRATIVO', time(8, 30), time(18, 0), 60, 10),
                ('TURNO CENTRAL', time(8, 0), time(17, 30), 60, 10),
                ('TURNO 4X4 ROTATIVO', time(8, 0), time(20, 0), 60, 10),
            ]
            for nom_t, ent_t, sal_t, min_col, holg in turnos_base:
                Turno.objects.get_or_create(
                    nombre_normalizado=normalizar_texto_match(nom_t),
                    defaults={
                        'nombre_turno': nom_t,
                        'entrada_teorica': ent_t,
                        'salida_teorica': sal_t,
                        'minutos_colacion': min_col,
                        'holgura_atraso': holg,
                        'activo': True,
                    }
                )

    # 3. Tipos de Contrato estándar
    if _debe_sembrar('contratos', TipoContrato, pendientes):
        tipos_contrato_base = [
            ('INDEFINIDO', 'IND'),
            ('PLAZO FIJO', 'PF'),
            ('OBRA O FAENA', 'OF'),
            ('PART TIME', 'PT'),
            ('PRACTICA PROFESIONAL', 'PRAC'),
            ('APRENDIZAJE', 'APR'),
        ]
        for nombre_tc, cod_tc in tipos_contrato_base:
            TipoContrato.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(nombre_tc),
                defaults={'nombre': nombre_tc, 'codigo': cod_tc, 'activo': True}
            )

    # 4. Regiones oficiales de Chile (16 regiones ordenadas de norte a sur)
    regiones_map = {}
    if _debe_sembrar('regiones', Region, pendientes):
        regiones_data = [
            ('REGION DE ARICA Y PARINACOTA', 'XV', 1),
            ('REGION DE TARAPACA', 'I', 2),
            ('REGION DE ANTOFAGASTA', 'II', 3),
            ('REGION DE ATACAMA', 'III', 4),
            ('REGION DE COQUIMBO', 'IV', 5),
            ('REGION DE VALPARAISO', 'V', 6),
            ('REGION METROPOLITANA DE SANTIAGO', 'RM', 7),
            ('REGION DEL LIBERTADOR GENERAL BERNARDO OHIGGINS', 'VI', 8),
            ('REGION DEL MAULE', 'VII', 9),
            ('REGION DE ÑUBLE', 'XVI', 10),
            ('REGION DEL BIOBIO', 'VIII', 11),
            ('REGION DE LA ARAUCANIA', 'IX', 12),
            ('REGION DE LOS RIOS', 'XIV', 13),
            ('REGION DE LOS LAGOS', 'X', 14),
            ('REGION DE AYSEN DEL GENERAL CARLOS IBAÑEZ DEL CAMPO', 'XI', 15),
            ('REGION DE MAGALLANES Y DE LA ANTARTICA CHILENA', 'XII', 16),
        ]
        
        for nombre_reg, cod_reg, orden_reg in regiones_data:
            norm_reg = normalizar_texto_match(nombre_reg)
            reg_obj, _ = Region.objects.get_or_create(
                nombre_normalizado=norm_reg,
                defaults={'nombre': nombre_reg, 'codigo': cod_reg, 'orden': orden_reg, 'activo': True}
            )
            regiones_map[norm_reg] = reg_obj
            if cod_reg:
                regiones_map[cod_reg.upper()] = reg_obj

    # Mapeos abreviados convenientes y mapa completo de regiones activas
    for r in Region.objects.filter(activo=True):
        regiones_map[r.nombre_normalizado] = r
        if r.codigo:
            regiones_map[r.codigo.upper()] = r

    mapeo_regiones_aliases = {
        'REGION METROPOLITANA': 'REGION METROPOLITANA DE SANTIAGO',
        'REGION DE OHIGGINS': 'REGION DEL LIBERTADOR GENERAL BERNARDO OHIGGINS',
        'REGION DE AYSEN': 'REGION DE AYSEN DEL GENERAL CARLOS IBAÑEZ DEL CAMPO',
        'REGION DE MAGALLANES': 'REGION DE MAGALLANES Y DE LA ANTARTICA CHILENA',
    }
    for alias_k, destino_v in mapeo_regiones_aliases.items():
        regiones_map[normalizar_texto_match(alias_k)] = regiones_map.get(normalizar_texto_match(destino_v))

    # 5. Ciudades y Comunas principales de Chile vinculadas a Región
    comunas_map = {}
    ciudades_data = {
        'SANTIAGO': ('REGION METROPOLITANA DE SANTIAGO', [
            'SANTIAGO', 'PUDAHUEL', 'MAIPU', 'PUENTE ALTO', 'SAN BERNARDO', 'LAS CONDES',
            'PROVIDENCIA', 'QUILICURA', 'LAMPA', 'COLINA', 'ESTACION CENTRAL', 'RENCA',
            'CERRILLOS', 'QUINTA NORMAL', 'CONCHALI', 'HUECHURABA', 'RECOLETA', 'INDEPENDENCIA',
            'ÑUÑOA', 'MACUL', 'PEÑALOLEN', 'LA FLORIDA', 'LA CISTERNA', 'SAN MIGUEL',
            'LA GRANJA', 'EL BOSQUE', 'PEDRO AGUIRRE CERDA', 'LO ESPEJO', 'LO PRADO', 'CERRO NAVIA',
            'MELIPILLA', 'TALAGANTE', 'BUIN', 'PAINE', 'PEÑAFLOR', 'ISLA DE MAIPO', 'PADRE HURTADO',
        ]),
        'PUERTO MONTT': ('REGION DE LOS LAGOS', [
            'PUERTO MONTT', 'PUERTO VARAS', 'LLANQUIHUE', 'FRUTILLAR', 'CALBUCO', 'FRESIA', 'LOS MUERMOS', 'MAULLIN', 'COCHAMO'
        ]),
        'OSORNO': ('REGION DE LOS LAGOS', [
            'OSORNO', 'PUYEHUE', 'PURRANQUE', 'RIO NEGRO', 'SAN JUAN DE LA COSTA', 'SAN PABLO'
        ]),
        'CASTRO': ('REGION DE LOS LAGOS', [
            'CASTRO', 'ANCUD', 'CHONCHI', 'CURACO DE VELEZ', 'DALCAHUE', 'PUQUELDON', 'QUEILEN', 'QUELLON', 'QUEMCHI', 'QUINCHAO'
        ]),
        'VALDIVIA': ('REGION DE LOS RIOS', [
            'VALDIVIA', 'CORRAL', 'LANCO', 'LOS LAGOS', 'MAFIL', 'MARIQUINA', 'PAILLACO', 'PANGUIPULLI', 'LA UNION', 'RIO BUENO'
        ]),
        'CONCEPCION': ('REGION DEL BIOBIO', [
            'CONCEPCION', 'CORONEL', 'CHIGUAYANTE', 'FLORIDA', 'HUALQUI', 'LOTA', 'PENCO', 'SAN PEDRO DE LA PAZ', 'SANTA JUANA', 'TALCAHUANO', 'TOME', 'HUALPEN'
        ]),
        'TEMUCO': ('REGION DE LA ARAUCANIA', [
            'TEMUCO', 'CARAHUE', 'CUNCO', 'CURARREHUE', 'FREIRE', 'GALVARINO', 'GORBEA', 'LAUTARO', 'LONCOCHE', 'MELIPEUCO', 'NUEVA IMPERIAL', 'PADRE LAS CASAS', 'PERQUENCO', 'PITRUFQUEN', 'PUCON', 'SAAVEDRA', 'TEODORO SCHMIDT', 'TOLTEN', 'VILCUN', 'VILLARRICA', 'CHOLCHOL'
        ]),
        'VALPARAISO': ('REGION DE VALPARAISO', [
            'VALPARAISO', 'VIÑA DEL MAR', 'CONCON', 'QUILPUE', 'VILLA ALEMANA', 'CASABLANCA', 'QUINTERO', 'PUCHUNCAVI', 'SAN ANTONIO', 'QUILLOTA'
        ]),
        'RANCAGUA': ('REGION DEL LIBERTADOR GENERAL BERNARDO OHIGGINS', ['RANCAGUA', 'MACHALI', 'GRANEROS', 'SAN VICENTE', 'RENGO', 'SAN FERNANDO']),
        'TALCA': ('REGION DEL MAULE', ['TALCA', 'CURICO', 'LINARES', 'CONSTITUCION', 'MOLINA', 'SAN JAVIER']),
        'CHILLAN': ('REGION DE ÑUBLE', ['CHILLAN', 'CHILLAN VIEJO', 'SAN CARLOS', 'BULNES', 'YUNGAY']),
        'LA SERENA': ('REGION DE COQUIMBO', ['LA SERENA', 'COQUIMBO', 'OVALLE', 'VICUÑA', 'ILLAPEL']),
        'ANTOFAGASTA': ('REGION DE ANTOFAGASTA', ['ANTOFAGASTA', 'CALAMA', 'TOCOPILLA', 'MEJILLONES', 'TALTAL']),
        'IQUIQUE': ('REGION DE TARAPACA', ['IQUIQUE', 'ALTO HOSPICIO', 'POZO ALMONTE']),
        'COYHAIQUE': ('REGION DE AYSEN DEL GENERAL CARLOS IBAÑEZ DEL CAMPO', ['COYHAIQUE', 'AYSEN', 'CHILE CHICO', 'CISNES']),
        'PUNTA ARENAS': ('REGION DE MAGALLANES Y DE LA ANTARTICA CHILENA', ['PUNTA ARENAS', 'PUERTO NATALES', 'PORVENIR']),
    }

    if _debe_sembrar('ciudades', Ciudad, pendientes):
        for nombre_ciudad, (region_nombre, comunas_lista) in ciudades_data.items():
            reg_obj = regiones_map.get(normalizar_texto_match(region_nombre)) or resolver_region_estandar(region_nombre)
            ciudad_obj, _ = Ciudad.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(nombre_ciudad),
                defaults={'nombre': nombre_ciudad, 'region': reg_obj, 'activo': True}
            )
            if reg_obj and not ciudad_obj.region:
                ciudad_obj.region = reg_obj
                ciudad_obj.save(update_fields=['region'])

            for nombre_comuna in comunas_lista:
                comuna_obj, _ = Comuna.objects.get_or_create(
                    nombre_normalizado=normalizar_texto_match(nombre_comuna),
                    defaults={'nombre': nombre_comuna, 'ciudad': ciudad_obj, 'activo': True}
                )
                if ciudad_obj and not comuna_obj.ciudad:
                    comuna_obj.ciudad = ciudad_obj
                    comuna_obj.save(update_fields=['ciudad'])
                comunas_map[normalizar_texto_match(nombre_comuna)] = comuna_obj

    # Asegura que cualquier ciudad existente tenga su región correctamente enlazada
    for ciu in Ciudad.objects.filter(region__isnull=True):
        reg_c = resolver_region_estandar(ciu.nombre)
        if not reg_c and ciu.nombre_normalizado == 'RANCAGUA':
            reg_c = resolver_region_estandar('VI')
        if reg_c:
            ciu.region = reg_c
            ciu.save(update_fields=['region'])

    # 6. Sectores representativos para zonas operacionales clave de todas las ciudades vigentes
    if _debe_sembrar('sectores', Sector, pendientes) or Sector.objects.count() < 120:
        sectores_data = {
            # Región de Tarapacá (I) - Iquique
            'IQUIQUE': ['CENTRO', 'PLAYA BRAVA', 'CAVANCHA', 'EL MORRO', 'ZOFRI', 'BAJO MOLLE', 'HUANTALAJAYA'],
            'ALTO HOSPICIO': ['CENTRO', 'LA TORTUGA', 'SANTA ROSA', 'EL BORO', 'LA NEGRA'],
            'POZO ALMONTE': ['CENTRO', 'LA TIRANA', 'MAMIÑA'],

            # Región de Antofagasta (II) - Antofagasta
            'ANTOFAGASTA': ['CENTRO', 'COVADONGA', 'LA FLORIDA', 'PLAYA BLANCA', 'HUASCAR', 'SALAR DEL CARMEN', 'JARDINES DEL SUR', 'NUEVA ANTOFAGASTA'],
            'CALAMA': ['CENTRO', 'TOPATER', 'TIERRA DE TU PERMANENCIA', 'VILLA CASPANA', 'CHIU CHIU'],
            'MEJILLONES': ['CENTRO', 'ZONA INDUSTRIAL / PUERTO', 'FERNANDO DE ARAGON'],
            'TOCOPILLA': ['CENTRO', 'LA PORTADA', 'SECTOR SUR'],
            'TALTAL': ['CENTRO', 'CALETA CIRO'],

            # Región de Coquimbo (IV) - La Serena
            'LA SERENA': ['CENTRO', 'CUATRO ESQUINAS', 'LA FLORIDA', 'SAN JOAQUIN', 'EL MILAGRO', 'LA PAMPA', 'COLINA EL PINO', 'CALETA SAN PEDRO'],
            'COQUIMBO': ['CENTRO', 'TIERRAS BLANCAS', 'LA CANTERA', 'PEÑUELAS', 'GUAYACAN', 'SINDEMPART', 'BAQUEDANO'],
            'OVALLE': ['CENTRO', 'VILLALON', 'SECTOR CARMEN'],
            'VICUÑA': ['CENTRO', 'VILLASECA'],
            'ILLAPEL': ['CENTRO', 'CUZ CUZ'],

            # Región de Valparaíso (V) - Valparaíso
            'VALPARAISO': ['PLAN / PUERTO', 'PLAYA ANCHA', 'CERRO ALEGRE', 'CERRO CONCEPCION', 'PLACILLA', 'CURAUMA', 'CERRO BELLAVISTA', 'CERRO BARON', 'RODELILLO'],
            'VIÑA DEL MAR': ['CENTRO', 'REÑACA', 'JARDIN DEL MAR', 'PLANTA MIRAFLORES', 'ACHUPALLAS', 'GOMEZ CARREÑO', 'POBLACION VERGARA', 'CHORRILLOS', 'FORESTAL'],
            'CONCON': ['CENTRO', 'BOSQUES DE MONTEMAR', 'LA ISLA'],
            'QUILPUE': ['CENTRO', 'EL BELLOTO 2000', 'LOS PINOS', 'PASO HONDO'],
            'VILLA ALEMANA': ['CENTRO', 'PEÑABLANCA', 'TRONCOS VIEJOS'],
            'CASABLANCA': ['CENTRO', 'LAS DICHAS', 'TAPIHUE'],
            'SAN ANTONIO': ['CENTRO / PUERTO', 'BARRANCAS', 'LLOLLEO', 'BELLAVISTA'],
            'QUILLOTA': ['CENTRO', 'SAN PEDRO'],

            # Región Metropolitana (RM) - Santiago
            'SANTIAGO': ['CENTRO', 'BARRIO BRASIL', 'BARRIO YUNGAY', 'PATRONATO', 'BARRIO BELLA VISTA'],
            'PUDAHUEL': ['PUDAHUEL NORTE', 'PUDAHUEL SUR', 'ENEA', 'NOVECIADO', 'CIUDAD DE LOS VALLES'],
            'MAIPU': ['CENTRO', 'CIUDAD SATELITE', 'EL ABRAZO', 'LOS PAJARITOS', 'RINCONADA'],
            'PROVIDENCIA': ['CENTRO', 'PEDRO DE VALDIVIA NORTE', 'LOS LEONES', 'BARRIO ITALIA', 'MANUEL MONTT'],
            'LAS CONDES': ['CENTRO', 'EL GOLF', 'ALCANTARA', 'SAN CARLOS DE APOQUINDO', 'LOS DOMINICOS', 'MANQUEHUE'],
            'PUENTE ALTO': ['CENTRO', 'BAJOS DE MENA', 'LAS VIZCACHAS', 'PLAZA DE PUENTE ALTO', 'CIUDAD DEL SOL'],
            'SAN BERNARDO': ['CENTRO', 'NOS', 'LOS MORROS', 'PORTAL DE SAN BERNARDO'],
            'QUILICURA': ['CENTRO', 'VALLE GRANDE', 'PARQUE INDUSTRIAL', 'LO MARCOLETA'],
            'ÑUÑOA': ['PLAZA ÑUÑOA', 'BARRIO SUAREZ MUJICA', 'VILLA FREI', 'ESTADIO NACIONAL'],

            # Región del Libertador Bernardo O'Higgins (VI) - Rancagua
            'RANCAGUA': ['CENTRO', 'MANZANAL', 'BAQUEDANO', 'PARQUE KENNEDY', 'LA CRUZ', 'VILLA TRIANA', 'ISABEL RIQUELME'],
            'MACHALI': ['CENTRO', 'EL POLO', 'NOGALES', 'COYA'],
            'GRANEROS': ['CENTRO', 'LA COMPAÑIA'],
            'SAN VICENTE': ['CENTRO', 'TAGUA TAGUA'],
            'RENGO': ['CENTRO', 'ESMERALDA', 'ROSARIO'],
            'SAN FERNANDO': ['CENTRO', 'ANGEL GABRIEL', 'TALCAREHUE'],

            # Región del Maule (VII) - Talca
            'TALCA': ['CENTRO', 'LAS RASTRAS', 'LA FLORIDA', 'SAN MIGUEL', 'CRECES', 'PARQUE INDUSTRIAL', 'PANGUILLEMO'],
            'CURICO': ['CENTRO', 'ZAPALLAR', 'SANTA FE', 'LOS NICHOS', 'SARMIENTO'],
            'LINARES': ['CENTRO', 'VILLA SAN AMBROSIO', 'SECTOR ORIENTE'],
            'CONSTITUCION': ['CENTRO', 'PUTU', 'CERRO ALTO'],
            'MOLINA': ['CENTRO', 'LONTUE'],
            'SAN JAVIER': ['CENTRO', 'BOBADILLA'],

            # Región de Ñuble (XVI) - Chillán
            'CHILLAN': ['CENTRO', 'LOS VOLCANES', 'VICENTE PEREZ ROSALES', 'QUILAMAPU', 'PARQUE LANTANAS', 'ULTIMA HORA'],
            'CHILLAN VIEJO': ['CENTRO', 'RUCAPEQUEN', 'VILLA DON GABRIEL'],
            'SAN CARLOS': ['CENTRO', 'CACHAPOAL', 'VILLA ILUSION'],
            'BULNES': ['CENTRO', 'SANTA CLARA'],
            'YUNGAY': ['CENTRO', 'CAMPANARIO'],

            # Región del Biobío (VIII) - Concepción
            'CONCEPCION': ['CENTRO', 'BARRIO UNIVERSITARIO', 'LORENZO ARENAS', 'PEDRO DE VALDIVIA', 'COLLEO'],
            'TALCAHUANO': ['CENTRO / PUERTO', 'MEDIO CAMINO', 'SAN VICENTE', 'LAS SALINAS', 'BRISAS DEL SOL'],
            'SAN PEDRO DE LA PAZ': ['HUERTOS FAMILIARES', 'VILLA SAN PEDRO', 'MICHIMALONCO', 'LOMAS COLORADAS', 'ANDALUE'],
            'CHIGUAYANTE': ['CENTRO', 'LONCO', 'VILLUCO', 'CHIGUAYANTE SUR'],
            'CORONEL': ['CENTRO', 'LAGUNILLAS', 'CAMILO OLAVARRIA', 'ISLA SANTA MARIA'],
            'HUALPEN': ['CENTRO', 'LAN 94', 'PARQUE CENTRAL', 'CALETA LENGA'],

            # Región de La Araucanía (IX) - Temuco
            'TEMUCO': ['CENTRO', 'AMANECER', 'LABRANZA', 'PUEBLO NUEVO', 'PEDRO DE VALDIVIA', 'PORTAL DE SAN FRANCISCO', 'AVENIDA ALEMANIA', 'FUNDO EL CARMEN', 'SANTA ROSA'],
            'PADRE LAS CASAS': ['CENTRO', 'PULMAHUE', 'SAN RAMON', 'METRENCO'],
            'VILLARRICA': ['CENTRO', 'SECTOR SEGUNDA FAJA', 'ÑANCUL', 'LICAN RAY'],
            'PUCON': ['CENTRO', 'CABURGUA', 'LOS ARRAYANES'],
            'LAUTARO': ['CENTRO', 'VILLA ESMERALDA'],

            # Región de Los Ríos (XIV) - Valdivia
            'VALDIVIA': ['CENTRO', 'ISLA TEJA', 'LAS ANIMAS', 'NIEBLA', 'CORVI', 'COLICO'],
            'LA UNION': ['CENTRO', 'SAN SEBASTIAN', 'PUERTO NUEVO'],
            'RIO BUENO': ['CENTRO', 'CRUCERO'],
            'PANGUIPULLI': ['CENTRO', 'COÑARIPE', 'NELTUME'],

            # Región de Los Lagos (X) - Osorno, Puerto Montt, Castro
            'OSORNO': ['CENTRO', 'RAHUE ALTO', 'RAHUE BAJO', 'FRANCKE', 'OVEJERIA', 'KOLBE', 'PILAUCO'],
            'PURRANQUE': ['CENTRO', 'CORTE ALTO'],
            'PUYEHUE': ['ENTRE LAGOS', 'TERMAS DE PUYEHUE'],
            'PUERTO MONTT': [
                'ALERCE', 'ALERCE HISTORICO', 'ALERCE NORTE', 'ALERCE SUR', 'MIRASOL',
                'CARDONAL', 'CHAMIZA', 'VALLE VOLCANES', 'PELLUCO', 'CHINQUIHUE',
                'TRAPEN', 'LAGUNITAS', 'PICHIPELLUCO', 'ANGELMO', 'CENTRO', 'PUERTA SUR',
                'PANITAO', 'CHINQUIHUE ALTO', 'ISLA TENGLO', 'METRENQUEN', 'COLONIA ALERCE',
            ],
            'PUERTO VARAS': ['CENTRO', 'NUEVA BRAUNAU', 'ENSENADA', 'RALUN', 'PUERTO CHICO'],
            'CALBUCO': ['CENTRO', 'SAN RAFAEL', 'ISLA PULUQUI', 'PARGUA', 'CHACAO', 'ISLA HUAR'],
            'LLANQUIHUE': ['CENTRO', 'LONCOTORO', 'LOS PELLINES', 'COLEGUIAL'],
            'FRUTILLAR': ['FRUTILLAR ALTO', 'FRUTILLAR BAJO', 'CASMA', 'PEDERNALES'],
            'CASTRO': ['CENTRO', 'GAMBOA', 'NERCON', 'RILAN', 'LLAU LLAO', 'TEN TEN'],
            'ANCUD': ['CENTRO', 'FATIMA', 'LECHAGUA', 'CHACAO', 'PUDETO'],
            'QUELLON': ['CENTRO', 'SAN ANTONIO', 'YALDAD', 'COMPU'],

            # Región de Aysén (XI) - Coyhaique
            'COYHAIQUE': ['CENTRO', 'EL CLARO', 'VICTORIA', 'SECTOR TEJAS VERDES', 'BALMACEDA', 'VALLE SIMPSON', 'SECTOR ALTO'],
            'AYSEN': ['PUERTO CHACABUCO', 'PUERTO AYSEN CENTRO', 'RIBERA SUR', 'ISLAS HUICHAS'],
            'CHILE CHICO': ['CENTRO', 'PUERTO GUADAL'],
            'CISNES': ['PUERTO CISNES CENTRO', 'PUYUHUAPI'],

            # Región de Magallanes (XII) - Punta Arenas
            'PUNTA ARENAS': ['CENTRO', 'PLAYA NORTE', 'BARRIO PRAT', 'BARRANCO AMARILLO', 'AGUA FRESCA', 'PUERTO DEL SUR', 'VILLA LAS NIEVES', 'RIO SECO'],
            'PUERTO NATALES': ['CENTRO', 'DUMESTRE', 'PUERTO BORIES', 'HUERTO FAMILIAR'],
            'PORVENIR': ['CENTRO', 'BAHIA CHILOTA'],
        }

        for comuna_ref, lista_sectores in sectores_data.items():
            com_obj = comunas_map.get(normalizar_texto_match(comuna_ref)) or resolver_comuna_estandar(comuna_ref)
            if com_obj:
                for nombre_sec in lista_sectores:
                    Sector.objects.get_or_create(
                        nombre_normalizado=normalizar_texto_match(nombre_sec),
                        comuna=com_obj,
                        defaults={'nombre': nombre_sec, 'activo': True}
                    )

    # 7. Tallas de Ropa estándar
    if _debe_sembrar('tallas', TallaRopa, pendientes):
        tallas_base = [
            ('XS', 1), ('S', 2), ('M', 3), ('L', 4), ('XL', 5), ('XXL', 6), ('XXXL', 7),
            ('38', 10), ('40', 11), ('42', 12), ('44', 13), ('46', 14), ('48', 15),
            ('50', 16), ('52', 17), ('54', 18),
        ]
        for nombre_t, ord_t in tallas_base:
            TallaRopa.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(nombre_t),
                defaults={'nombre': nombre_t, 'orden': ord_t, 'activo': True}
            )

    # 8. Faenas estándar
    if _debe_sembrar('faenas', Faena, pendientes):
        from apps.administracion_finanzas.personas.models import Temporada
        from datetime import date
        temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
        if not temp_def:
            temp_def = Temporada.objects.create(
                nombre='TEMPORADA BASE',
                fecha_inicio=date.today(),
                estado='EN_CURSO',
                es_vigente_defecto=True
            )
        faenas_base = [
            ('PLANTA CENTRAL', 'PC', 'Planta y faena principal de procesos', 1),
            ('PLANTA PACKING', 'PP', 'Planta de packing y embalaje', 2),
            ('FAENA CAMPO', 'FC', 'Faena agrícola y de cosecha en terreno', 3),
        ]
        for nom_f, cod_f, desc_f, ord_f in faenas_base:
            Faena.objects.get_or_create(
                temporada=temp_def,
                nombre_normalizado=normalizar_texto_match(nom_f),
                defaults={'nombre': nom_f, 'codigo': cod_f, 'descripcion': desc_f, 'orden': ord_f, 'activo': True}
            )

    # 9. Centros de Costo estándar
    if _debe_sembrar('centros_costo', CentroCosto, pendientes) or not CentroCosto.objects.exists():
        centros_base = [
            ('CC-101', 'OPERACIONES PLANTA PROCESOS', 'Gerencia Operaciones'),
            ('CC-102', 'PACKING Y EMBALAJE', 'Gerencia Operaciones'),
            ('CC-103', 'MANTENIMIENTO Y TALLERES', 'Gerencia Operaciones'),
            ('CC-201', 'ADMINISTRACIÓN CENTRAL', 'Gerencia Administracion y Finanzas'),
            ('CC-202', 'CONTABILIDAD Y FINANZAS', 'Gerencia Administracion y Finanzas'),
            ('CC-301', 'VENTAS NACIONALES', 'Gerencia Comercial'),
            ('CC-302', 'EXPORTACIONES Y COMEX', 'Gerencia Comercial'),
            ('CC-401', 'GESTIÓN DE PERSONAS Y RRHH', 'GERENCIA DE PERSONAS Y DESARROLLO'),
            ('CC-501', 'DIRECCIÓN Y GERENCIA GENERAL', 'GERENCIA GENERAL'),
        ]
        for cod_cc, nom_cc, nom_ger in centros_base:
            cc_obj, _ = CentroCosto.objects.get_or_create(
                codigo=cod_cc,
                defaults={
                    'nombre': nom_cc,
                    'nombre_normalizado': normalizar_texto_match(nom_cc),
                    'activo': True,
                }
            )
            ger_obj = resolver_gerencia_area(nom_ger)
            if ger_obj:
                cc_obj.gerencias.add(ger_obj)


@lru_cache(maxsize=1024)
def normalizar_seccion_estandar(valor):
    """
    Estandariza texto de seccion/subgerencia:
    - elimina acentos
    - elimina espacios duplicados
    - convierte a MAYUSCULAS
    """
    return normalizar_texto_match(valor)


@lru_cache(maxsize=1024)
def normalizar_gerencia_oficial(valor):
    """
    Mapea variantes de nombre de gerencia a las 6 gerencias oficiales.
    Si no encuentra una coincidencia razonable, devuelve el valor original limpio.
    """
    gerencia_original = (str(valor or '')).strip()
    if not gerencia_original:
        return ''

    gerencia_normalizada = normalizar_texto_match(gerencia_original)
    if gerencia_normalizada in {'', NO_APLICA_NORMALIZADO, 'N A', 'NA'}:
        return ''

    tokens = set(gerencia_normalizada.split())

    def tiene(*fragments):
        return all(fragment in gerencia_normalizada for fragment in fragments)

    if (
        'OPERACION' in gerencia_normalizada
        or 'OPERACIONES' in gerencia_normalizada
        or tokens & {'GO', 'GOP'}
    ):
        return 'Gerencia Operaciones'

    if (
        'ADMINISTRACION' in gerencia_normalizada and ('FINANZA' in gerencia_normalizada or 'FINANZAS' in gerencia_normalizada)
    ) or tokens & {'GAF'}:
        return 'Gerencia Administracion y Finanzas'

    if (
        ('DESARROLLO' in gerencia_normalizada and ('ORGANIZACION' in gerencia_normalizada or 'ORGANIZACIONAL' in gerencia_normalizada))
        or tokens & {'GDO'}
    ):
        return 'Gerencia Desarrollo Organizacional'

    if 'COMERCIAL' in gerencia_normalizada or tokens & {'VENTAS', 'VENTA'}:
        return 'Gerencia Comercial'

    if (
        'ASEGURAMIENTO' in gerencia_normalizada and 'CALIDAD' in gerencia_normalizada
    ) or 'CALIDAD' in gerencia_normalizada or tokens & {'GAC'}:
        return 'Gerencia Aseguramiento de Calidad'

    if 'TECNICA' in gerencia_normalizada or 'TECNICO' in gerencia_normalizada or tokens & {'GT'}:
        return 'Gerencia Tecnica'

    if tiene('ADM', 'FIN'):
        return 'Gerencia Administracion y Finanzas'

    return gerencia_original


def derivar_area_clave_asignacion(area, gerencia=None):
    area_limpia = (str(area or '')).strip()
    gerencia_limpia = (str(gerencia or '')).strip()
    area_normalizada = normalizar_texto_match(area_limpia)

    if area_normalizada in {'', NO_APLICA_NORMALIZADO, 'N A', 'NA'}:
        return gerencia_limpia or area_limpia
    return area_limpia


def resolver_perfil_cargo_activo(cargo, area, seccion=None, queryset=None):
    cargo_ref = resolver_cargo_estandar(cargo)
    cargo_normalizado = normalizar_texto_match(cargo_ref.nombre if cargo_ref else cargo)
    area_normalizada = normalizar_texto_match(normalizar_gerencia_oficial(area))
    seccion_normalizada = normalizar_seccion_estandar(seccion)

    if not cargo_normalizado:
        return None

    if queryset is None:
        queryset = PerfilCargo.objects.filter(activo=True).select_related('cargo_estandar')

    perfiles = list(queryset)
    coincidencias_cargo_area_seccion = []
    coincidencias_cargo_area = []
    coincidencias_por_cargo = []

    for perfil in perfiles:
        perfil_normalizado = normalizar_texto_match(
            perfil.cargo_estandar.nombre if perfil.cargo_estandar_id else perfil.nombre_cargo
        )
        if perfil_normalizado != cargo_normalizado:
            continue

        coincidencias_por_cargo.append(perfil)
        if area_normalizada and normalizar_texto_match(normalizar_gerencia_oficial(perfil.gerencia)) == area_normalizada:
            coincidencias_cargo_area.append(perfil)
            if seccion_normalizada and normalizar_seccion_estandar(perfil.area) == seccion_normalizada:
                coincidencias_cargo_area_seccion.append(perfil)

    if len(coincidencias_cargo_area_seccion) == 1:
        return coincidencias_cargo_area_seccion[0]
    if coincidencias_cargo_area_seccion:
        return None
    if len(coincidencias_cargo_area) == 1:
        return coincidencias_cargo_area[0]
    if coincidencias_cargo_area:
        return None
    if len(coincidencias_por_cargo) == 1:
        return coincidencias_por_cargo[0]
    return None


class PerfilCargo(models.Model):
    nombre_cargo = models.CharField(max_length=150)
    cargo_estandar = models.ForeignKey(
        CargoEstandar,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='perfiles',
    )
    gerencia = models.CharField(max_length=150, blank=True)
    area = models.CharField(max_length=150, blank=True, verbose_name='Subgerencia / Area')
    area_clave_asignacion = models.CharField(
        max_length=150,
        help_text='Campo interno para vinculo automatico con dotacion.',
    )
    codigo_documento = models.CharField(max_length=50, blank=True)
    version_documento = models.CharField(max_length=20, blank=True)
    fecha_descriptor = models.DateField(null=True, blank=True)
    ocupantes = models.PositiveIntegerField(null=True, blank=True)
    activo = models.BooleanField(default=True, db_index=True)
    jefatura_colaborador = models.ForeignKey(
        'Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='perfiles_como_jefatura',
    )
    colaboradores_a_cargo = models.ManyToManyField(
        'Colaborador',
        blank=True,
        related_name='perfiles_que_supervisan',
    )

    depende_de = models.CharField(max_length=150, blank=True, verbose_name='Depende directamente de')
    n_supervisados_directos = models.PositiveIntegerField(null=True, blank=True)
    total_personal_supervisado = models.PositiveIntegerField(null=True, blank=True)
    supervision_jerarquica = models.PositiveIntegerField(null=True, blank=True)
    supervision_funcional = models.PositiveIntegerField(null=True, blank=True)

    objetivo_cargo = models.TextField(blank=True)
    estructura_area = models.TextField(blank=True)

    nivel_estudios_valor = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel_estudios_descripcion = models.TextField(blank=True)
    formacion_academica = models.TextField(blank=True)
    conocimientos_especificos = models.TextField(blank=True)
    nivel_ingles_valor = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel_ingles_descripcion = models.TextField(blank=True)
    observaciones_requisitos = models.TextField(blank=True)
    experiencia_total_valor = models.PositiveSmallIntegerField(null=True, blank=True)
    experiencia_total_descripcion = models.TextField(blank=True)
    experiencia_area_valor = models.PositiveSmallIntegerField(null=True, blank=True)
    experiencia_cargo_valor = models.PositiveSmallIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def etiqueta_area(self):
        area = self.gerencia or 'Sin area'
        if self.area:
            return f'{area} / {self.area}'
        return area

    @property
    def area_dotacion(self):
        return self.gerencia

    @property
    def seccion_dotacion(self):
        return self.area

    def save(self, *args, **kwargs):
        cargo_ref = resolver_cargo_estandar(self.nombre_cargo)
        if cargo_ref:
            self.cargo_estandar = cargo_ref
            self.nombre_cargo = cargo_ref.nombre
        self.gerencia = normalizar_gerencia_oficial(self.gerencia)
        self.area = normalizar_seccion_estandar(self.area)
        if self.jefatura_colaborador_id:
            self.depende_de = self.jefatura_colaborador.cargo or self.jefatura_colaborador.nombre_completo
        self.area_clave_asignacion = (
            derivar_area_clave_asignacion(self.gerencia, self.gerencia)
            if normalizar_texto_match(self.area_clave_asignacion) in {'', NO_APLICA_NORMALIZADO, 'N A', 'NA'}
            else (self.area_clave_asignacion or '').strip()
        )
        if not self.area_clave_asignacion:
            self.area_clave_asignacion = derivar_area_clave_asignacion(self.gerencia, self.gerencia)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nombre_cargo} | {self.etiqueta_area}'

    class Meta:
        ordering = ['nombre_cargo', 'gerencia', 'area']
        constraints = [
            models.UniqueConstraint(
                fields=['nombre_cargo', 'gerencia', 'area'],
                name='uniq_perfil_cargo_area_seccion',
            )
        ]
        verbose_name = 'Perfil de Cargo'
        verbose_name_plural = 'Perfiles de Cargo'


class PerfilCargoObjetivoEspecifico(models.Model):
    perfil = models.ForeignKey(PerfilCargo, on_delete=models.CASCADE, related_name='objetivos_especificos')
    accion = models.TextField()
    resultado_esperado = models.TextField(blank=True)
    orden = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['orden', 'id']
        verbose_name = 'Objetivo especifico de perfil'
        verbose_name_plural = 'Objetivos especificos de perfil'


class PerfilCargoFuncionPrincipal(models.Model):
    perfil = models.ForeignKey(PerfilCargo, on_delete=models.CASCADE, related_name='funciones_principales')
    descripcion = models.TextField()
    orden = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['orden', 'id']
        verbose_name = 'Funcion principal de perfil'
        verbose_name_plural = 'Funciones principales de perfil'


class PerfilCargoRelacion(models.Model):
    class Tipo(models.TextChoices):
        SUBROGANTE = 'SUBROGANTE', 'Subrogante'
        SUPERVISADO = 'SUPERVISADO', 'Supervisado'

    perfil = models.ForeignKey(PerfilCargo, on_delete=models.CASCADE, related_name='relaciones')
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    nombre_cargo = models.CharField(max_length=150)
    orden = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['tipo', 'orden', 'id']
        verbose_name = 'Relacion de perfil'
        verbose_name_plural = 'Relaciones de perfil'


class PerfilCargoSistemaGestionItem(models.Model):
    perfil = models.ForeignKey(PerfilCargo, on_delete=models.CASCADE, related_name='sistema_gestion_items')
    nombre = models.CharField(max_length=120)
    orden = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['orden', 'id']
        verbose_name = 'Item de sistema de gestion'
        verbose_name_plural = 'Items de sistema de gestion'


class PerfilCargoCompetencia(models.Model):
    perfil = models.ForeignKey(PerfilCargo, on_delete=models.CASCADE, related_name='competencias')
    categoria = models.CharField(max_length=150)
    criterio = models.TextField()
    nivel_esperado = models.PositiveSmallIntegerField(null=True, blank=True)
    descripcion_nivel = models.TextField(blank=True)
    orden = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['orden', 'id']
        verbose_name = 'Competencia de perfil'
        verbose_name_plural = 'Competencias de perfil'


class ColaboradorQuerySet(models.QuerySet):
    """
    Consultas de dotacion que respetan el bloqueo.

    El bloqueo dejo de vivir dentro de `estado`, asi que ya no basta con
    filtrar por VIGENTE para dejar fuera a una persona bloqueada: hay que
    pedirlo explicitamente. `vigentes()` es el reemplazo directo del antiguo
    filter(estado='VIGENTE') y conserva ese comportamiento.
    """

    def con_bloqueo(self):
        """
        Precalcula la pertenencia a la lista negra en una sola consulta.

        Usarlo antes de recorrer muchas fichas leyendo `esta_bloqueado` o
        `estado_visible`: sin esto, cada ficha no bloqueada dispara su propia
        consulta a la lista negra.
        """
        return self.annotate(
            _en_lista_negra=models.Exists(
                PersonaBloqueada.objects.filter(rut=models.OuterRef('rut'), activo=True)
            )
        )

    def no_bloqueados(self):
        # Dos redes: la bandera denormalizada (que mantienen las funciones de
        # sincronizacion de dotacion/views.py) y la lista negra, que es la
        # fuente original y puede tener gente que aun no existe como ficha.
        ruts_en_lista_negra = PersonaBloqueada.objects.filter(activo=True).values('rut')
        return self.filter(bloqueado=False).exclude(rut__in=models.Subquery(ruts_en_lista_negra))

    def bloqueados(self):
        ruts_en_lista_negra = PersonaBloqueada.objects.filter(activo=True).values('rut')
        return self.filter(
            models.Q(bloqueado=True) | models.Q(rut__in=models.Subquery(ruts_en_lista_negra))
        )

    def vigentes(self):
        """Personas trabajando hoy: vigentes y no bloqueadas."""
        return self.filter(estado=Colaborador.Estado.VIGENTE).no_bloqueados()


class Colaborador(models.Model):
    class Estado(models.TextChoices):
        # El bloqueo NO es un estado: es una condicion aparte (campo
        # `bloqueado`). Antes vivia aqui y bloquear a alguien le pisaba el
        # FINIQUITADO, perdiendo el dato de que ya no trabajaba en la empresa.
        VIGENTE = 'VIGENTE', 'Vigente'
        FINIQUITADO = 'FINIQUITADO', 'Finiquitado'

    class ModoAsignacionPerfil(models.TextChoices):
        AUTO = 'AUTO', 'Automatico'
        MANUAL = 'MANUAL', 'Manual'

    class Sexo(models.TextChoices):
        MASCULINO = 'MASCULINO', 'Masculino'
        FEMENINO = 'FEMENINO', 'Femenino'
        OTRO = 'OTRO', 'Otro'

    class EstadoCivil(models.TextChoices):
        SOLTERO = 'SOLTERO', 'Soltero(a)'
        CASADO = 'CASADO', 'Casado(a)'
        DIVORCIADO = 'DIVORCIADO', 'Divorciado(a)'
        VIUDO = 'VIUDO', 'Viudo(a)'
        CONVIVIENTE_CIVIL = 'CONVIVIENTE_CIVIL', 'Conviviente Civil'

    class Nacionalidad(models.TextChoices):
        CHILENA = 'CHILENA', 'Chilena'
        VENEZOLANA = 'VENEZOLANA', 'Venezolana'
        COLOMBIANA = 'COLOMBIANA', 'Colombiana'
        PERUANA = 'PERUANA', 'Peruana'
        HAITIANA = 'HAITIANA', 'Haitiana'
        BOLIVIANA = 'BOLIVIANA', 'Boliviana'
        ECUATORIANA = 'ECUATORIANA', 'Ecuatoriana'
        BRASILENA = 'BRASILEÑA', 'Brasileña'
        ARGENTINA = 'ARGENTINA', 'Argentina'
        PARAGUAYA = 'PARAGUAYA', 'Paraguaya'
        URUGUAYA = 'URUGUAYA', 'Uruguaya'
        CUBANA = 'CUBANA', 'Cubana'
        DOMINICANA = 'DOMINICANA', 'Dominicana'
        ESPANOLA = 'ESPAÑOLA', 'Española'
        RUSA = 'RUSA', 'Rusa'
        SUDAFRICANA = 'SUDAFRICANA', 'Sudafricana'
        OTRA = 'OTRA', 'Otra'

    class SistemaSalud(models.TextChoices):
        FONASA = 'FONASA', 'FONASA'
        ISAPRE = 'ISAPRE', 'ISAPRE'

    class Isapre(models.TextChoices):
        BANMEDICA = 'BANMEDICA', 'Banmédica'
        COLMENA = 'COLMENA', 'Colmena'
        CONSALUD = 'CONSALUD', 'Consalud'
        CRUZBLANCA = 'CRUZBLANCA', 'CruzBlanca'
        NUEVA_MASVIDA = 'NUEVA_MASVIDA', 'Nueva Masvida'
        VIDA_TRES = 'VIDA_TRES', 'Vida Tres'
        ESENCIAL = 'ESENCIAL', 'Esencial'
        DIPRECA = 'DIPRECA', 'Dipreca'

    class AFP(models.TextChoices):
        CAPITAL = 'CAPITAL', 'Capital'
        CUPRUM = 'CUPRUM', 'Cuprum'
        HABITAT = 'HABITAT', 'Habitat'
        MODELO = 'MODELO', 'Modelo'
        PLANVITAL = 'PLANVITAL', 'PlanVital'
        PROVIDA = 'PROVIDA', 'ProVida'
        UNO = 'UNO', 'UNO'
        NO_COTIZA = 'NO_COTIZA', 'No Cotiza (Pensionado)'

    class TipoPension(models.TextChoices):
        NO = 'NO', 'No es pensionado'
        VEJEZ = 'VEJEZ', 'Pensionado por Vejez'
        INVALIDEZ_TOTAL = 'INVALIDEZ_TOTAL', 'Pensionado por Invalidez Total'
        INVALIDEZ_PARCIAL = 'INVALIDEZ_PARCIAL', 'Pensionado por Invalidez Parcial'
        SOBREVIVENCIA = 'SOBREVIVENCIA', 'Pensionado por Sobrevivencia'

    class TipoDiscapacidad(models.TextChoices):
        NO = 'NO', 'No posee discapacidad'
        SI_RND = 'SI_RND', 'Sí, con credencial RND / COMPIN'
        SI_PENSION_INVALIDEZ = 'SI_PENSION_INVALIDEZ', 'Sí, con pensión de invalidez'
        SI_EN_TRAMITE = 'SI_EN_TRAMITE', 'Sí, en trámite / otro'

    class TipoCuentaBanco(models.TextChoices):
        CORRIENTE = 'CORRIENTE', 'Cuenta Corriente'
        VISTA = 'VISTA', 'Cuenta Vista'
        RUT = 'RUT', 'Cuenta RUT'
        AHORRO = 'AHORRO', 'Cuenta de Ahorro'

    class Banco(models.TextChoices):
        BANCO_ESTADO = 'BANCO_ESTADO', 'BancoEstado'
        BANCO_CHILE = 'BANCO_CHILE', 'Banco de Chile / Edwards'
        BCI = 'BCI', 'BCI / Mach'
        SANTANDER = 'SANTANDER', 'Santander'
        SCOTIABANK = 'SCOTIABANK', 'Scotiabank'
        ITAU = 'ITAU', 'Itaú'
        FALABELLA = 'FALABELLA', 'Banco Falabella'
        RIPLEY = 'RIPLEY', 'Banco Ripley'
        SECURITY = 'SECURITY', 'Banco Security'
        BICE = 'BICE', 'Banco BICE'
        CONSORCIO = 'CONSORCIO', 'Banco Consorcio'
        TENPO = 'TENPO', 'Tenpo / Prepago'
        MERCADO_PAGO = 'MERCADO_PAGO', 'Mercado Pago'
        # Pago presencial: no lleva tipo ni número de cuenta
        SERVIPAG = 'SERVIPAG', 'Servipag'

    class FormaPago(models.TextChoices):
        TRANSFERENCIA = 'TRANSFERENCIA', 'Transferencia Electrónica'
        VALE_VISTA = 'VALE_VISTA', 'Vale Vista'
        CHEQUE = 'CHEQUE', 'Cheque'

    # Valor que usan los filtros de la UI para pedir "solo bloqueados". No es
    # un estado almacenable, por eso vive fuera de Estado.choices.
    FILTRO_BLOQUEADO = 'BLOQUEADO'

    ESTADO_CHOICES = Estado.choices
    ESTADO_CHOICES_FILTRO = Estado.choices + [(FILTRO_BLOQUEADO, 'Bloqueado')]

    objects = ColaboradorQuerySet.as_manager()

    # 1. Identificación y Datos Personales
    rut = models.CharField(max_length=20, primary_key=True, unique=True, verbose_name='RUT')
    nombres = models.CharField(max_length=100, null=True, blank=True)
    primer_apellido = models.CharField(max_length=100, null=True, blank=True)
    segundo_apellido = models.CharField(max_length=100, null=True, blank=True)
    nombre_completo = models.CharField(max_length=255)
    codigo_ficha = models.CharField(max_length=20, null=True, blank=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)
    sexo = models.CharField(max_length=20, choices=Sexo.choices, null=True, blank=True)
    estado_civil = models.CharField(max_length=30, choices=EstadoCivil.choices, null=True, blank=True)
    nacionalidad = models.CharField(max_length=50, choices=Nacionalidad.choices, default=Nacionalidad.CHILENA, null=True, blank=True)
    escolaridad = models.CharField(max_length=100, null=True, blank=True)
    titulo_profesional = models.CharField(max_length=150, null=True, blank=True)
    talla_ropa = models.CharField(max_length=10, null=True, blank=True, help_text='Talla uniforme / EPP (XS, S, M, L, XL, XXL, etc.)')
    numero_calzado = models.CharField(max_length=10, null=True, blank=True, help_text='Nº de calzado / zapatos de seguridad')

    # 2. Contacto y Emergencia
    email = models.EmailField(null=True, blank=True, verbose_name='Email personal')
    correo_institucional = models.EmailField(null=True, blank=True, verbose_name='Correo institucional')
    telefono = models.CharField(max_length=50, null=True, blank=True, help_text='Teléfono de contacto / WhatsApp')
    direccion = models.CharField(max_length=255, null=True, blank=True)
    region = models.CharField(max_length=100, null=True, blank=True)
    ciudad = models.CharField(max_length=50, null=True, blank=True)
    comuna = models.CharField(max_length=50, null=True, blank=True)
    sector = models.CharField(max_length=150, null=True, blank=True)
    contacto_emergencia_nombre = models.CharField(max_length=200, null=True, blank=True)
    contacto_emergencia_parentesco = models.CharField(max_length=50, null=True, blank=True)
    contacto_emergencia_telefono = models.CharField(max_length=50, null=True, blank=True)

    # 3. Datos Laborales y Organizacionales
    cargo = models.CharField(max_length=100, null=True, blank=True)
    cargo_estandar = models.ForeignKey(
        CargoEstandar,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='colaboradores',
    )
    centro_costo = models.CharField(max_length=100, null=True, blank=True)
    area = models.CharField(max_length=100, null=True, blank=True)
    seccion = models.CharField(max_length=100, null=True, blank=True)
    turno = models.CharField(max_length=150, null=True, blank=True)
    tipo_contrato = models.CharField(max_length=50, null=True, blank=True)
    temporada = models.ForeignKey(
        'reclutamiento.Temporada',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='colaboradores',
        verbose_name='Temporada / Campaña',
        help_text='Temporada o campaña estacional en que fue contratado.',
    )
    faena = models.ForeignKey(
        'dotacion.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='colaboradores',
        verbose_name='Faena / Planta',
        help_text='Faena, campo o planta asignada al colaborador.',
    )
    fecha_ingreso = models.DateField(null=True, blank=True)
    fecha_termino_contrato = models.DateField(null=True, blank=True)
    fecha_renovacion_contrato = models.DateField(null=True, blank=True)
    supervisor_rut = models.CharField(max_length=20, null=True, blank=True)
    supervisor_nombre = models.CharField(max_length=200, null=True, blank=True)
    numero_casillero = models.CharField(max_length=50, null=True, blank=True)
    numero_tarjeta = models.CharField(max_length=50, null=True, blank=True)
    perfil_cargo = models.ForeignKey(
        PerfilCargo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='colaboradores',
    )
    modo_asignacion_perfil = models.CharField(
        max_length=10,
        choices=ModoAsignacionPerfil.choices,
        default=ModoAsignacionPerfil.AUTO,
        db_index=True,
    )
    rol_privado = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Si esta activo, la ficha se mantiene solo por gestion manual y no cambia en cargas masivas.',
    )
    acceso_intranet_habilitado = models.BooleanField(
        default=True,
        db_index=True,
        help_text='Permite habilitar o deshabilitar manualmente el ingreso a la intranet.',
    )

    # 4. Previsión, Salud e Imponibles
    afp = models.CharField(max_length=30, choices=AFP.choices, null=True, blank=True)
    sistema_salud = models.CharField(max_length=20, choices=SistemaSalud.choices, null=True, blank=True)
    isapre = models.CharField(max_length=50, choices=Isapre.choices, null=True, blank=True)
    es_pensionado = models.BooleanField(default=False)
    tipo_pension = models.CharField(max_length=30, choices=TipoPension.choices, default=TipoPension.NO, blank=True)
    tiene_discapacidad = models.BooleanField(default=False)
    tipo_discapacidad = models.CharField(max_length=30, choices=TipoDiscapacidad.choices, default=TipoDiscapacidad.NO, blank=True)
    seguro_cesantia = models.BooleanField(default=True, help_text='Cotiza Seguro de Cesantía AFC')
    trabajo_pesado = models.BooleanField(default=False, help_text='Aplica cotización por trabajo pesado')

    # 5. Datos Bancarios y Pago
    banco = models.CharField(max_length=50, choices=Banco.choices, null=True, blank=True)
    tipo_cuenta = models.CharField(max_length=30, choices=TipoCuentaBanco.choices, null=True, blank=True)
    numero_cuenta = models.CharField(max_length=50, null=True, blank=True)
    forma_pago = models.CharField(max_length=30, choices=FormaPago.choices, default=FormaPago.TRANSFERENCIA, blank=True)

    # 6. Fueros, Sindicato y Bloqueos
    sindicato = models.CharField(max_length=150, null=True, blank=True)
    tiene_fuero = models.BooleanField(default=False)
    motivo_fuero = models.CharField(max_length=150, null=True, blank=True)
    inicio_fuero = models.DateField(null=True, blank=True)
    termino_fuero = models.DateField(null=True, blank=True)

    foto = models.ImageField(
        upload_to='colaboradores/fotos/',
        null=True,
        blank=True,
        help_text='Fotografia del colaborador para visualizaciones internas (directorio y organigrama).',
    )

    # Estado y Bloqueo
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.VIGENTE, db_index=True)
    bloqueado = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Impide el ingreso y la recontratacion. Es independiente del estado: '
                  'una persona puede estar finiquitada y ademas bloqueada.',
    )
    motivo_bloqueo = models.TextField(null=True, blank=True)
    fecha_bloqueo = models.DateField(
        null=True,
        blank=True,
        help_text='Fecha en que la persona fue bloqueada / marcada como no recomendable.',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def _resolver_perfil_auto(self):
        return resolver_perfil_cargo_activo(self.cargo, self.area, self.seccion)

    def _aplicar_asignacion_perfil(self):
        if self.modo_asignacion_perfil == self.ModoAsignacionPerfil.MANUAL:
            return set()

        perfil_resuelto = self._resolver_perfil_auto()
        if self.perfil_cargo_id == getattr(perfil_resuelto, 'id', None):
            return set()

        self.perfil_cargo = perfil_resuelto
        return {'perfil_cargo'}

    def save(self, *args, **kwargs):
        cargo_ref = resolver_cargo_estandar(self.cargo)
        if cargo_ref:
            self.cargo_estandar = cargo_ref
            self.cargo = cargo_ref.nombre
        self.area = normalizar_gerencia_oficial(self.area) or None
        self.seccion = normalizar_seccion_estandar(self.seccion) or None
        update_fields = kwargs.get('update_fields')
        campos_perfil = self._aplicar_asignacion_perfil()

        if update_fields is not None:
            update_fields_set = set(update_fields)
            if campos_perfil:
                update_fields_set |= campos_perfil
            if 'area' not in update_fields_set:
                update_fields_set.add('area')
            if 'seccion' not in update_fields_set:
                update_fields_set.add('seccion')
            kwargs['update_fields'] = list(update_fields_set)

        super().save(*args, **kwargs)

    # ── Bloqueo ──────────────────────────────────────────
    @property
    def esta_bloqueado(self):
        """
        Fuente unica de verdad del bloqueo.

        Nadie debe deducirlo comparando `estado`: el bloqueo dejo de vivir
        ahi. Revisa la bandera propia y, como respaldo, la lista negra: una
        persona puede entrar a la lista negra antes de tener ficha, y en ese
        caso la bandera todavia no esta puesta.
        """
        if self.bloqueado:
            return True
        # Si el queryset venía de con_bloqueo(), el dato ya está resuelto.
        en_lista_negra = getattr(self, '_en_lista_negra', None)
        if en_lista_negra is not None:
            return en_lista_negra
        return PersonaBloqueada.objects.filter(
            rut__in=rut_variantes(self.rut), activo=True
        ).exists()

    @property
    def es_recomendable(self):
        """
        Compatibilidad: `es_recomendable` era un segundo booleano que decia lo
        mismo que el bloqueo y habia que mantener sincronizado a mano. Ahora se
        deriva. Es solo de lectura a proposito: escribirlo falla en vez de
        dejar a alguien bloqueado a medias.
        """
        return not self.esta_bloqueado

    def registrar_transicion_estado(self, estado_anterior, motivo, usuario=None, fecha_termino_previa=None):
        """
        Deja constancia de un cambio real de `estado`.

        El historial solo acepta estados que existen (VIGENTE/FINIQUITADO); el
        antiguo 'BLOQUEADO' sobrevive en las choices para no invalidar filas
        viejas, pero ya no se escribe.
        """
        if not self.pk or estado_anterior == self.estado:
            return None
        return HistorialEstado.objects.create(
            colaborador=self,
            estado_anterior=estado_anterior,
            estado_nuevo=self.estado,
            motivo=motivo,
            cambiado_por=usuario,
            fecha_termino_previa=fecha_termino_previa,
        )

    def marcar_no_recomendable(self, motivo, usuario=None, fecha_termino=None, fecha_bloqueo=None, guardar=True):
        """
        Marca la ficha como NO RECOMENDABLE y la finiquita en el acto.

        Bloquear es una desvinculacion: nadie sigue trabajando mientras esta
        bloqueado. El bloqueo y el estado siguen siendo datos separados (uno
        dice si es recontratable, el otro si trabaja hoy), pero marcar el
        bloqueo arrastra el estado a FINIQUITADO. Desbloquear no lo revierte:
        un finiquito es un hecho consumado.

        Con `guardar=False` solo deja la instancia lista y no persiste ni
        historia nada; quien llame se encarga de guardar y de invocar
        `registrar_transicion_estado` con el estado previo.

        Devuelve True si la ficha paso a FINIQUITADO en esta llamada.
        """
        campos = {'bloqueado', 'motivo_bloqueo', 'fecha_bloqueo', 'updated_at'}
        estado_anterior = self.estado
        finiquito_aplicado = estado_anterior != self.Estado.FINIQUITADO

        self.bloqueado = True
        self.motivo_bloqueo = motivo
        self.fecha_bloqueo = fecha_bloqueo or self.fecha_bloqueo or date.today()

        if finiquito_aplicado:
            self.estado = self.Estado.FINIQUITADO
            campos.add('estado')
            if self.fecha_termino_contrato is None:
                self.fecha_termino_contrato = fecha_termino or date.today()
                campos.add('fecha_termino_contrato')

        if guardar:
            self.save(update_fields=sorted(campos))
            self.registrar_transicion_estado(estado_anterior, motivo, usuario=usuario)

        return finiquito_aplicado

    def quitar_no_recomendable(self, guardar=True):
        """
        Levanta el bloqueo y deja la ficha recontratable.

        No toca `estado` a proposito: la persona sigue finiquitada hasta que
        una nueva contratacion la vuelva a dejar vigente. Antes desbloquear
        inventaba un VIGENTE que nadie habia autorizado.
        """
        if not self.bloqueado:
            return False

        self.bloqueado = False
        self.motivo_bloqueo = ''
        self.fecha_bloqueo = None
        if guardar:
            self.save(update_fields=['bloqueado', 'motivo_bloqueo', 'fecha_bloqueo', 'updated_at'])
        return True

    @property
    def estado_visible(self):
        """
        Estado para mostrar y exportar. El bloqueo manda sobre el resto,
        que es lo que esperan porteria y las planillas.
        """
        if self.esta_bloqueado:
            return self.FILTRO_BLOQUEADO
        return self.estado

    # ── Compatibilidad con código existente ──────────────
    @property
    def activo(self):
        # Un bloqueado nunca cuenta como activo. Antes esto salia gratis
        # porque bloquear escribia estado='BLOQUEADO'.
        return self.estado == self.Estado.VIGENTE and not self.esta_bloqueado

    @property
    def rut_formateado(self):
        return formatear_rut(self.rut) or self.rut

    @property
    def edad(self):
        if not self.fecha_nacimiento:
            return None
        today = date.today()
        return today.year - self.fecha_nacimiento.year - (
            (today.month, today.day) < (self.fecha_nacimiento.month, self.fecha_nacimiento.day)
        )

    @property
    def meses_permanencia(self):
        if not self.fecha_ingreso:
            return None
        fin = date.today() if self.activo else (self.fecha_termino_contrato or date.today())
        delta = (fin.year - self.fecha_ingreso.year) * 12 + (fin.month - self.fecha_ingreso.month)
        return max(delta, 0)

    def __str__(self):
        return f'{self.nombre_completo} ({self.rut_formateado})'

    class Meta:
        verbose_name = 'Colaborador'
        verbose_name_plural = 'Dotación Completa'


class ModificacionLaboral(models.Model):
    """
    Registra traslados de faena, cambios de turno, ascensos, cambios de cargo,
    area, centro de costo o condiciones contractuales de un colaborador.
    Permite trazabilidad historica sin necesidad de finiquitar y recontratar,
    sirviendo como respaldo para Anexos de Contrato.
    """
    class Concepto(models.TextChoices):
        FAENA = 'FAENA', 'Faena / Planta'
        TURNO = 'TURNO', 'Turno'
        AREA_SECCION = 'AREA_SECCION', 'Área / Sección'
        CENTRO_COSTO = 'CENTRO_COSTO', 'Centro de Costo'
        CARGO = 'CARGO', 'Cargo / Puesto'
        SUPERVISOR = 'SUPERVISOR', 'Supervisor Directo'
        TIPO_CONTRATO = 'TIPO_CONTRATO', 'Tipo de Contrato'
        FECHA_TERMINO = 'FECHA_TERMINO', 'Fecha Término / Prórroga'
        FECHA_RENOVACION = 'FECHA_RENOVACION', 'Fecha Renovación Contrato'
        TEMPORADA = 'TEMPORADA', 'Temporada / Campaña'
        MULTIPLE = 'MULTIPLE', 'Modificación Múltiple / General'

    colaborador = models.ForeignKey(
        Colaborador,
        on_delete=models.CASCADE,
        related_name='modificaciones_laborales',
    )
    lote_id = models.UUIDField(default=uuid.uuid4, db_index=True, help_text='Identificador único del lote masivo o individual')
    concepto = models.CharField(max_length=50, choices=Concepto.choices, default=Concepto.FAENA, db_index=True)
    campo_modificado = models.CharField(max_length=100, blank=True, null=True)
    valor_anterior = models.CharField(max_length=255, blank=True, null=True)
    valor_nuevo = models.CharField(max_length=255, blank=True, null=True)
    fecha_aplicacion = models.DateField(default=date.today, help_text='Fecha desde la cual rige el cambio / anexo')
    motivo = models.TextField(blank=True, default='', help_text='Motivo o justificación operacional / contractual')
    genera_anexo = models.BooleanField(default=True, help_text='Indica si constituye formalmente un anexo de contrato')

    modificado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='modificaciones_laborales_registradas',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def resumen_cambio(self):
        de_str = self.valor_anterior or 'Sin asignar'
        a_str = self.valor_nuevo or 'Sin asignar'
        return f'{de_str} → {a_str}'

    def __str__(self):
        return f'{self.colaborador.rut} | {self.get_concepto_display()} ({self.resumen_cambio}) | {self.fecha_aplicacion.strftime("%d/%m/%Y")}'

    class Meta:
        ordering = ['-fecha_aplicacion', '-created_at']
        verbose_name = 'Modificación Laboral / Anexo'
        verbose_name_plural = 'Modificaciones Laborales / Anexos'


class HistorialEstado(models.Model):
    ESTADO_CHOICES = [
        ('VIGENTE', 'Vigente'),
        ('FINIQUITADO', 'Finiquitado'),
        ('BLOQUEADO', 'Bloqueado'),
    ]

    colaborador = models.ForeignKey(
        Colaborador,
        on_delete=models.CASCADE,
        related_name='historial_estados',
    )

    # Transición
    estado_anterior = models.CharField(max_length=20, choices=ESTADO_CHOICES)
    estado_nuevo = models.CharField(max_length=20, choices=ESTADO_CHOICES)
    motivo = models.TextField(help_text='Obligatorio al bloquear')
    # En una recontratacion (FINIQUITADO -> VIGENTE) la ficha pierde su fecha de
    # termino; aca queda la del finiquito que se cerro, para que siga contando
    # en los finiquitos de su mes.
    fecha_termino_previa = models.DateField(
        null=True, blank=True,
        verbose_name='Fecha del finiquito previo',
        help_text='Solo en recontrataciones: fecha de termino del contrato anterior.',
    )

    # Auditoría
    cambiado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='cambios_estado_realizados',
    )
    fecha = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.colaborador.rut} | {self.estado_anterior} → {self.estado_nuevo} | {self.fecha.strftime("%d/%m/%Y")}'

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Historial de Estado'
        verbose_name_plural = 'Historial de Estados'


class PersonaBloqueada(models.Model):
    """
    Lista negra independiente de dotación.
    Personas que no pueden ingresar aunque no estén en GREX.
    """

    rut = models.CharField(max_length=20, unique=True)
    nombre_completo = models.CharField(max_length=255)
    motivo = models.TextField()
    foto = models.ImageField(upload_to='bloqueados/', null=True, blank=True)
    fecha_bloqueo = models.DateField(auto_now_add=True)
    bloqueado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='personas_bloqueadas_registradas',
    )
    activo = models.BooleanField(default=True)  # False = desbloqueado
    responsable_solicitud = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='Responsable de la Solicitud',
        help_text='Nombre y cargo de quien solicita el bloqueo (ej. Supervisor, Jefatura)'
    )

    @property
    def rut_formateado(self):
        return formatear_rut(self.rut) or self.rut

    @property
    def lista_imagenes(self):
        """
        Retorna la lista de URLs de todas las evidencias e imágenes de respaldo.
        """
        urls = []
        for adj in self.adjuntos.all():
            u = adj.imagen_url
            if u and u not in urls:
                urls.append(u)
        if not urls and self.foto and hasattr(self.foto, 'name') and self.foto.name:
            try:
                urls.append(self.foto.url)
            except Exception:
                pass
        return urls

    def __str__(self):
        return f'{self.nombre_completo} ({self.rut_formateado})'

    def save(self, *args, **kwargs):
        self.rut = formatear_rut(self.rut) or self.rut
        if self.nombre_completo:
            self.nombre_completo = self.nombre_completo.strip().upper()
        if self.responsable_solicitud:
            self.responsable_solicitud = self.responsable_solicitud.strip().upper()
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['-fecha_bloqueo']
        verbose_name = 'Persona Bloqueada'
        verbose_name_plural = 'Lista de Bloqueados'


class AdjuntoPersonaBloqueada(models.Model):
    """
    Imágenes de respaldo y evidencias asociadas al registro de bloqueo de una persona.
    """
    persona_bloqueada = models.ForeignKey(
        PersonaBloqueada,
        on_delete=models.CASCADE,
        related_name='adjuntos',
        verbose_name='Persona Bloqueada'
    )
    imagen = models.ImageField(
        upload_to='bloqueados/evidencias/%Y/%m/',
        verbose_name='Imagen de Respaldo'
    )
    nombre_original = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='Nombre del Archivo'
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Adjunto de Bloqueo'
        verbose_name_plural = 'Adjuntos de Bloqueos'
        ordering = ['id']

    @property
    def imagen_url(self):
        if self.imagen and hasattr(self.imagen, 'name') and self.imagen.name:
            try:
                return self.imagen.url
            except Exception:
                return None
        return None

    def __str__(self):
        return f'Respaldo #{self.pk} de {self.persona_bloqueada.nombre_completo}'


class RotacionMensual(models.Model):
    anio = models.PositiveIntegerField(db_index=True)
    mes = models.PositiveSmallIntegerField(db_index=True)
    porcentaje = models.DecimalField(max_digits=6, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    MESES = {
        1: 'Enero',
        2: 'Febrero',
        3: 'Marzo',
        4: 'Abril',
        5: 'Mayo',
        6: 'Junio',
        7: 'Julio',
        8: 'Agosto',
        9: 'Septiembre',
        10: 'Octubre',
        11: 'Noviembre',
        12: 'Diciembre',
    }

    @property
    def mes_nombre(self):
        return self.MESES.get(self.mes, str(self.mes))

    @property
    def periodo_label(self):
        return f'{self.mes_nombre} {self.anio}'

    def __str__(self):
        return f'{self.periodo_label}: {self.porcentaje}%'

    class Meta:
        ordering = ['anio', 'mes']
        constraints = [
            models.UniqueConstraint(
                fields=['anio', 'mes'],
                name='uniq_rotacion_mensual_periodo',
            )
        ]
        verbose_name = 'Rotacion Mensual'
        verbose_name_plural = 'Rotacion Mensual'
