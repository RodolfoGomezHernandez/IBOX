import uuid
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User

from core.crypto import (
    EncryptedCharField,
    EncryptedDateField,
    EncryptedEmailField,
    EncryptedTextField,
    blind_index_telefono,
    encrypted_media_storage,
)

from apps.administracion_finanzas.rrhh.nacionalidades import NACIONALIDADES_OFICIALES, normalizar_nacionalidad
from apps.administracion_finanzas.rrhh.rut import es_rut_valido, formatear_rut

class ResponsableCharla(models.Model):
    """
    Catálogo de relatores o personas responsables de la inducción y charlas de capacitación.
    """
    nombre = models.CharField(max_length=150, verbose_name="Nombre Completo")
    cargo = models.CharField(max_length=100, blank=True, null=True, verbose_name="Cargo")
    rut = models.CharField(max_length=12, blank=True, null=True, verbose_name="RUT")
    activo = models.BooleanField(default=True, verbose_name="Activo")
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de Creación")

    class Meta:
        verbose_name = "Responsable de Charla"
        verbose_name_plural = "Responsables de Charla"
        ordering = ['nombre']

    def save(self, *args, **kwargs):
        from .validaciones import normalizar_texto_etl
        if self.nombre:
            self.nombre = normalizar_texto_etl(self.nombre)
        if self.cargo:
            self.cargo = normalizar_texto_etl(self.cargo)
        if self.rut and es_rut_valido(self.rut):
            self.rut = formatear_rut(self.rut)
        super().save(*args, **kwargs)

    def __str__(self):
        if self.cargo:
            return f"{self.nombre} ({self.cargo})"
        return self.nombre


class Temporada(models.Model):
    """
    Campaña de fruta o ciclo productivo estacional (ej: Cereza 2024-2025, Ciruela 2025).
    Permite acotar solicitudes, participaciones y KPIs sin mezclar métricas históricas.
    """
    ESTADOS = [
        ('PLANIFICADA', 'Planificada'),
        ('EN_CURSO', 'En Curso / Activa'),
        ('FINALIZADA', 'Finalizada / Cerrada'),
    ]

    nombre = models.CharField(max_length=150, unique=True, verbose_name="Nombre de la Temporada")
    fruta = models.CharField(max_length=50, blank=True, default='', verbose_name="Fruta / Especie", help_text="Ej: CEREZA, CIRUELA, MANZANA, ARANDANO, UVA (Opcional)")
    fecha_inicio = models.DateField(verbose_name="Fecha de Inicio")
    fecha_fin = models.DateField(blank=True, null=True, verbose_name="Fecha de Término Estimada/Real")
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PLANIFICADA', verbose_name="Estado de la Temporada")
    es_vigente_defecto = models.BooleanField(
        default=False,
        verbose_name="Es la Temporada Vigente por Defecto",
        help_text="Si está activo, las postulaciones del portal público general se asociarán a esta temporada."
    )
    slug = models.SlugField(max_length=100, unique=True, blank=True, verbose_name="Identificador URL / Campaña", help_text="Autogenerado automáticamente si se omite")
    descripcion = models.TextField(blank=True, default='', verbose_name="Descripción / Notas")
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Temporada"
        verbose_name_plural = "Temporadas"
        ordering = ['-fecha_inicio', 'nombre']

    def save(self, *args, **kwargs):
        from .validaciones import normalizar_texto_etl
        if self.nombre:
            self.nombre = normalizar_texto_etl(self.nombre, permitir_guion_punto=True)
        if self.fruta:
            self.fruta = normalizar_texto_etl(self.fruta)
        if not self.slug and self.nombre:
            from django.utils.text import slugify
            base_slug = slugify(self.nombre) or 'temporada'
            slug = base_slug
            idx = 1
            while Temporada.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = f"{base_slug}-{idx}"
                idx += 1
            self.slug = slug
        if self.es_vigente_defecto:
            Temporada.objects.exclude(pk=self.pk).filter(es_vigente_defecto=True).update(es_vigente_defecto=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombre} ({self.get_estado_display()})"


class SolicitudSeccion(models.Model):
    """
    Solicitud de personal de una sección: el mandante del requerimiento.

    Agrupa los cargos que pide una sección (cada uno es una `SolicitudDotacion`
    con sus vacantes y su link de postulación). Los datos comunes viven aquí
    y se copian a cada cargo con `propagar_a_cargos()`: el resto del sistema
    (portal, KPIs, fotos, contratación, exportaciones) sigue leyéndolos desde
    el cargo sin conocer esta entidad.
    """
    ESTADOS = [
        ('PENDIENTE', 'Pendiente de Aprobación'),
        ('ABIERTA', 'Buscando Candidatos'),
        ('CERRADA', 'Completada'),
        ('RECHAZADA', 'Rechazada'),
    ]
    ESTADOS_ACTIVOS = ('ABIERTA', 'PENDIENTE')

    # Campos que la sección comparte con todos sus cargos
    CAMPOS_COMPARTIDOS = (
        'temporada', 'faena', 'area', 'seccion', 'solicitante',
        'fecha_necesidad', 'motivo', 'responsable_charla',
    )

    solicitante = models.CharField(max_length=100, help_text="Nombre del Jefe/Gerente")
    temporada = models.ForeignKey(
        'Temporada', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='solicitudes_seccion', verbose_name='Temporada / Campaña',
    )
    faena = models.ForeignKey(
        'faenas.Faena', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='solicitudes_seccion', verbose_name='Faena / Planta',
    )
    area = models.CharField(max_length=100)
    seccion = models.CharField(max_length=100, blank=True, null=True)
    fecha_necesidad = models.DateField(help_text="¿Para cuándo se necesita?")
    motivo = models.TextField(blank=True, help_text="Ej: Reemplazo, Aumento de temporada")
    responsable_charla = models.ForeignKey(
        'ResponsableCharla', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='solicitudes_seccion', verbose_name='Responsable de la Charla',
    )
    # Reclutador a cargo de todos los postulantes de la sección.
    reclutador = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='solicitudes_seccion_a_cargo', verbose_name='Reclutador Responsable',
    )

    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE')
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    # Cierre y Auditoría Histórica
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='solicitudes_seccion_cerradas',
    )
    motivo_cierre = models.CharField(max_length=30, blank=True, default='')
    observaciones_cierre = models.TextField(blank=True, default='')

    class Meta:
        verbose_name = 'Solicitud de Sección'
        verbose_name_plural = 'Solicitudes de Sección'
        ordering = ['seccion', 'area', '-fecha_creacion']

    def __str__(self):
        return f"Sección {self.seccion or 'SIN SECCIÓN'} - {self.area}"

    @property
    def esta_activa(self):
        return self.estado in self.ESTADOS_ACTIVOS

    def cargos_lista(self):
        """Cargos de la sección; usa el prefetch si la vista lo cargó."""
        return list(self.cargos.all())

    @property
    def vacantes(self):
        """Personas que realmente necesita la sección (requerido real de cada cargo)."""
        return sum(c.requeridos for c in self.cargos_lista())

    @property
    def cupo_citacion(self):
        """Suma de los cupos de citación de sus cargos (puede superar las vacantes)."""
        return sum(c.cantidad or 0 for c in self.cargos_lista())

    @property
    def citados(self):
        return sum(c.llamados_count for c in self.cargos_lista())

    @property
    def confirmaron(self):
        return sum(c.checkeados_count for c in self.cargos_lista())

    @property
    def asistieron(self):
        return sum(c.asistentes_count for c in self.cargos_lista())

    @property
    def contratados(self):
        return sum(c.contratados_count for c in self.cargos_lista())

    @property
    def porcentaje_cumplimiento(self):
        vacantes = self.vacantes
        if vacantes > 0:
            return min(100, round(self.contratados / vacantes * 100))
        return 0

    def propagar_a_cargos(self):
        """Copia los datos comunes de la sección a todos sus cargos."""
        datos = {}
        for campo in self.CAMPOS_COMPARTIDOS:
            atributo = self._meta.get_field(campo).attname  # 'temporada' -> 'temporada_id'
            datos[atributo] = getattr(self, atributo)
        return self.cargos.update(**datos)

    def actualizar_estado_por_cargos(self, usuario=None):
        """
        Cierra la sección cuando ya no le quedan cargos abiertos.

        Un cargo se puede cerrar por separado (por ejemplo, porque ya se
        cubrió); la sección sigue viva mientras quede alguno buscando gente.
        """
        if not self.esta_activa:
            return False
        if self.cargos.filter(estado__in=self.ESTADOS_ACTIVOS).exists():
            return False
        if not self.cargos.exists():
            return False
        self.estado = 'CERRADA'
        self.fecha_cierre = timezone.now()
        if usuario is not None:
            self.cerrado_por = usuario
        self.save(update_fields=['estado', 'fecha_cierre', 'cerrado_por'])
        return True

    def save(self, *args, **kwargs):
        if self.estado == 'CERRADA' and not self.fecha_cierre:
            self.fecha_cierre = timezone.now()
        super().save(*args, **kwargs)


class SolicitudDotacion(models.Model):
    ESTADOS = [
        ('PENDIENTE', 'Pendiente de Aprobación'),
        ('ABIERTA', 'Buscando Candidatos'),
        ('CERRADA', 'Completada'),
        ('RECHAZADA', 'Rechazada'),
    ]

    MOTIVOS_CIERRE = [
        ('COMPLETA', 'Completada (Cupos cubiertos)'),
        ('PARCIAL', 'Cierre Parcial (Menos contratados que lo solicitado)'),
        ('CANCELADA', 'Cancelada por el Área / Solicitante'),
        ('VENCIDA', 'Vencida / Fuera de Plazo'),
        ('OTRO', 'Otro motivo'),
    ]
    
    # Sección mandante. Los datos comunes (temporada, faena, área, sección,
    # fecha, motivo, responsable) se copian desde ella; el cargo los conserva
    # para que portal, KPIs, fotos y contratación sigan leyéndolos aquí.
    # PROTECT: una sección solo se borra eliminando antes sus cargos con
    # `eliminar_solicitud_dotacion`, que devuelve a su gente a la Base General.
    solicitud_seccion = models.ForeignKey(
        'SolicitudSeccion',
        on_delete=models.PROTECT,
        blank=True,
        related_name='cargos',
        verbose_name='Solicitud de Sección',
    )

    # ¿Quién pide? (Idealmente el usuario logueado, por ahora texto libre)
    solicitante = models.CharField(max_length=100, help_text="Nombre del Jefe/Gerente")
    temporada = models.ForeignKey(
        'Temporada',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='solicitudes',
        verbose_name='Temporada / Campaña',
        help_text='Temporada o campaña de fruta a la que pertenece esta solicitud',
    )
    faena = models.ForeignKey(
        'faenas.Faena',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='solicitudes',
        verbose_name='Faena / Planta',
        help_text='Faena o centro de trabajo donde se requiere el personal',
    )
    area = models.CharField(max_length=100)
    seccion = models.CharField(max_length=100, blank=True, null=True)
    cargo = models.CharField(max_length=100)
    turno = models.CharField(max_length=150, blank=True, null=True)
    # Estos dos campos existen porque la ficha que nace al contratar los
    # necesita y nadie mas se los puede dar: el candidato no los trae y la
    # carga masiva de fichas recien los aporta en la siguiente pasada. Sin
    # ellos la persona entra a Dotacion sin tipo de contrato ni centro de
    # costo, y desaparece de los KPI de dotacion hasta que alguien lo note.
    tipo_contrato = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name='Tipo de Contrato',
        help_text='Tipo de contrato con el que se incorporara la persona (ej: Obra o Faena).',
    )
    centro_costo = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name='Centro de Costo',
        help_text='Centro de costo al que se imputara la persona contratada.',
    )
    # Cupo de citación: cuántas personas se pueden citar y confirmar. Suele
    # ser mayor a lo que de verdad se necesita, para cubrir inasistencias.
    cantidad = models.IntegerField(default=1, verbose_name='Cupo de citación')
    # Lo que de verdad necesita el área. Es la meta del cumplimiento y de las
    # vacantes en los KPI; si queda vacío se usa el cupo (ver `requeridos`).
    cantidad_requerida = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name='Requerido real',
        help_text='Personas que realmente necesita el área. El cupo puede ser mayor para cubrir inasistencias.',
    )
    fecha_necesidad = models.DateField(help_text="¿Para cuándo se necesita?")
    motivo = models.TextField(blank=True, help_text="Ej: Reemplazo, Aumento de temporada")
    # Observaciones propias del cargo. A diferencia de `motivo`, que se copia
    # desde la sección a todos sus cargos, esta nota es solo de este cargo.
    observaciones = models.TextField(blank=True, default='', verbose_name='Observaciones del cargo')
    responsable_charla = models.ForeignKey(
        'ResponsableCharla',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='solicitudes',
        verbose_name='Responsable de la Charla',
        help_text='Persona encargada de realizar la inducción y charla a los postulantes de esta solicitud',
    )
    
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE')
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    # Cierre y Auditoría Histórica
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='solicitudes_cerradas')
    motivo_cierre = models.CharField(max_length=30, choices=MOTIVOS_CIERRE, default='COMPLETA', blank=True)
    observaciones_cierre = models.TextField(blank=True, default='')

    def _contar_candidatos(self, **criterio):
        """
        Cuenta las fichas vivas de la solicitud que cumplen `criterio`.

        Si la vista ya precargó `candidato_set` se cuenta en memoria: el
        dashboard pinta decenas de cargos y cada conteo por consulta lo hacía
        lento (seis consultas por cargo en cada carga).
        """
        if 'candidato_set' in getattr(self, '_prefetched_objects_cache', {}):
            return sum(
                1 for c in self.candidato_set.all()
                if all(getattr(c, campo) == valor for campo, valor in criterio.items())
            )
        return self.candidato_set.filter(**criterio).count()

    @property
    def contratados_count(self):
        if self.tiene_foto:
            return sum(1 for f in self.fotos.all() if f.estado_final == 'CONTRATADO')
        return self._contar_candidatos(estado='CONTRATADO')

    @property
    def tiene_foto(self):
        """
        Si la solicitud ya fue fotografiada, sus cifras salen de ahí.

        Una solicitud cerrada libera a su gente a la Base General, así que
        contar sobre `candidato_set` daría cero: la foto es su registro y es
        lo único que sigue siendo cierto sobre ese proceso.
        """
        return self.fotos.exists()

    @property
    def postulantes_count(self):
        if self.tiene_foto:
            return len(self.fotos.all())
        return self._contar_candidatos()

    @property
    def llamados_count(self):
        if self.tiene_foto:
            return sum(1 for f in self.fotos.all() if f.fue_llamado)
        return self._contar_candidatos(fue_llamado=True)

    @property
    def checkeados_count(self):
        if self.tiene_foto:
            return sum(1 for f in self.fotos.all() if f.confirmo_asistencia)
        return self._contar_candidatos(confirmo_asistencia=True)

    @property
    def asistentes_count(self):
        if self.tiene_foto:
            return sum(1 for f in self.fotos.all() if f.se_presento)
        return self._contar_candidatos(se_presento=True)

    @property
    def requeridos(self):
        """
        Meta real de contratación del cargo.

        Es el requerido real cuando se informó; si no, el cupo de citación,
        que es lo que se usaba antes de existir el campo.
        """
        return self.cantidad_requerida or self.cantidad or 0

    @property
    def tiene_holgura(self):
        """True si el cupo de citación supera lo que realmente se necesita."""
        return bool(self.cantidad_requerida) and (self.cantidad or 0) > self.cantidad_requerida

    @property
    def porcentaje_cumplimiento(self):
        requeridos = self.requeridos
        if requeridos > 0:
            return min(100, round((self.contratados_count / requeridos) * 100))
        return 0

    @property
    def tasa_asistencia(self):
        confirmados = self.checkeados_count
        if confirmados > 0:
            return round((self.asistentes_count / confirmados) * 100)
        return 0

    @property
    def dias_proceso(self):
        fin = self.fecha_cierre or timezone.now()
        if self.fecha_creacion:
            return max(0, (fin.date() - self.fecha_creacion.date()).days)
        return 0

    def save(self, *args, **kwargs):
        if self.estado == 'CERRADA' and not self.fecha_cierre:
            self.fecha_cierre = timezone.now()
        # Todo cargo pertenece a una sección mandante. El flujo normal la crea
        # antes (crear_solicitud); cualquier otra vía (admin, cargas, tests)
        # recibe aquí una sección propia con sus mismos datos, para que el
        # listado, los cierres y la citación nunca encuentren un cargo suelto.
        if not self.solicitud_seccion_id:
            self.solicitud_seccion = SolicitudSeccion.objects.create(
                solicitante=self.solicitante or '',
                temporada_id=self.temporada_id,
                faena_id=self.faena_id,
                area=self.area or '',
                seccion=self.seccion,
                fecha_necesidad=self.fecha_necesidad,
                motivo=self.motivo or '',
                responsable_charla_id=self.responsable_charla_id,
                estado=self.estado,
                fecha_cierre=self.fecha_cierre,
            )
        es_edicion = bool(self.pk)
        super().save(*args, **kwargs)
        if es_edicion:
            # Sincronizar de inmediato el turno, área y sección en los candidatos vivos asociados
            actualizaciones = {}
            if self.turno:
                actualizaciones['turno'] = self.turno
            if self.area:
                actualizaciones['area'] = self.area
            if self.seccion:
                actualizaciones['seccion'] = self.seccion
            if actualizaciones:
                self.candidato_set.update(**actualizaciones)

    def __str__(self):
        return f"#{self.id} - {self.cargo} ({self.cantidad}) - {self.area}"

class Candidato(models.Model):
    ESTADOS_PROCESO = [
        ('NUEVO', 'Recién llegado (Bot)'),
        ('REVISION', 'En revisión de documentos'),
        ('APTO', 'Aprobado para entrevista'),
        ('CONTRATADO', 'Contratado (Enviar a Grex)'),
        ('DESCARTADO', 'Descartado'),
    ]

    SEXO_OPCIONES = [
        ('MASCULINO', 'Masculino'),
        ('FEMENINO', 'Femenino'),
        ('OTRO', 'Otro')
    ]

    ESTADO_CIVIL_OPCIONES = [
        ('SOLTERO', 'Soltero(a)'),
        ('CASADO', 'Casado(a)'),
        ('VIUDO', 'Viudo(a)'),
        ('DIVORCIADO', 'Divorciado(a)'),
        ('CONVIVIENTE_CIVIL', 'Conviviente Civil')
    ]

    PREVISION_OPCIONES = [
        ('FONASA', 'FONASA'),
        ('ISAPRE', 'ISAPRE')
    ]

    ISAPRE_OPCIONES = [
        ('BANMEDICA', 'Banmédica'),
        ('COLMENA', 'Colmena'),
        ('CONSALUD', 'Consalud'),
        ('CRUZBLANCA', 'CruzBlanca'),
        ('NUEVA_MASVIDA', 'Nueva Masvida'),
        ('VIDA_TRES', 'Vida Tres'),
        ('ESENCIAL', 'Esencial'),
        ('DIPRECA', 'Dipreca'),
    ]

    AFP_OPCIONES = [
        ('CUPRUM', 'Cuprum'),
        ('HABITAT', 'Habitat'),
        ('MODELO', 'Modelo'),
        ('PLANVITAL', 'PlanVital'),
        ('PROVIDA', 'ProVida'),
        ('UNO', 'UNO'),
        ('CAPITAL', 'Capital')
    ]

    TIPO_PENSION_OPCIONES = [
        ('NO', 'No es pensionado'),
        ('VEJEZ', 'Pensionado por Vejez'),
        ('INVALIDEZ_TOTAL', 'Pensionado por Invalidez Total'),
        ('INVALIDEZ_PARCIAL', 'Pensionado por Invalidez Parcial'),
        ('SOBREVIVENCIA', 'Pensionado por Sobrevivencia'),
    ]

    TIPO_DISCAPACIDAD_OPCIONES = [
        ('NO', 'No posee discapacidad'),
        ('SI_RND', 'Sí, con credencial RND / COMPIN'),
        ('SI_PENSION_INVALIDEZ', 'Sí, con pensión de invalidez'),
        ('SI_EN_TRAMITE', 'Sí, en trámite / otro'),
    ]

    BANCO_OPCIONES = [
        ('BANCO_ESTADO', 'BancoEstado'),
        ('BANCO_CHILE', 'Banco de Chile / Edwards'),
        ('BCI', 'BCI / Mach'),
        ('SANTANDER', 'Santander'),
        ('SCOTIABANK', 'Scotiabank'),
        ('ITAU', 'Itaú'),
        ('FALABELLA', 'Banco Falabella'),
        ('RIPLEY', 'Banco Ripley'),
        ('SECURITY', 'Banco Security'),
        ('BICE', 'Banco BICE'),
        ('CONSORCIO', 'Banco Consorcio'),
        ('TENPO', 'Tenpo / Prepago'),
        ('MERCADO_PAGO', 'Mercado Pago'),
        # Pago presencial: no lleva tipo ni número de cuenta
        ('SERVIPAG', 'Servipag'),
    ]

    TIPO_CUENTA_OPCIONES = [
        ('CORRIENTE', 'Cuenta Corriente'),
        ('VISTA', 'Cuenta Vista'),
        ('RUT', 'Cuenta RUT'),
        ('AHORRO', 'Cuenta de Ahorro'),
    ]

    ORIGEN_OPCIONES = [
        ('WEB', 'Portal Web'),
        ('MANUAL', 'Ingreso Manual'),
        ('MASIVA', 'Solicitud de Ingreso'),
        ('RUTS', 'Carga por RUTs'),
        ('FINIQUITADO', 'Ex Colaborador (Dotación)'),
        ('BOT', 'Bot WhatsApp'),
        ('TELEFONO', 'Llamado Telefónico'),
    ]

    # Datos Personales
    rut = models.CharField(max_length=12)
    nombres = models.CharField(max_length=100, blank=True, null=True)
    primer_apellido = models.CharField(max_length=100, blank=True, null=True)
    segundo_apellido = models.CharField(max_length=100, blank=True, null=True)
    
    nombre_completo = models.CharField(max_length=200, blank=True, null=True)

    fecha_nacimiento = EncryptedDateField(blank=True, null=True)
    sexo = models.CharField(max_length=20, choices=SEXO_OPCIONES, blank=True, null=True)
    talla_ropa = models.CharField(max_length=10, blank=True, null=True)
    numero_calzado = models.CharField(max_length=10, blank=True, null=True)
    
    # Contacto y Emergencia
    telefono = EncryptedCharField(max_length=20, help_text="Número de celular/WhatsApp")
    telefono_hash = models.CharField(max_length=64, blank=True, default='', db_index=True, editable=False)
    email = EncryptedEmailField(blank=True, null=True)
    contacto_emergencia_nombre = EncryptedCharField(max_length=200, blank=True, null=True)
    contacto_emergencia_parentesco = EncryptedCharField(max_length=50, blank=True, null=True)
    contacto_emergencia_telefono = EncryptedCharField(max_length=50, blank=True, null=True)
    
    # Dirección
    ciudad = models.CharField(max_length=100, blank=True, null=True)
    comuna = models.CharField(max_length=100, blank=True, null=True)
    sector = EncryptedCharField(max_length=150, blank=True, null=True)
    direccion = EncryptedCharField(max_length=200, blank=True, null=True)
    numero = EncryptedCharField(max_length=20, blank=True, null=True)
    
    ESTADO_FICHA_OPCIONES = [
        ('POSTULANTE', 'Postulante Nuevo'),
        ('FINIQUITADO', 'Ex Colaborador'),
        ('CANDIDATO', 'Candidato'),
        ('VIGENTE', 'Ficha Vigente'),
        ('BLOQUEADO', 'No recomendable / Bloqueado'),
        ('DESCARTADO', 'Descartado'),
        ('ANONIMIZADO', 'Ficha Anonimizada (Ley 21.719)'),
    ]

    ESCOLARIDAD_OPCIONES = [
        ('BASICA_INCOMPLETA', 'Ed. Básica incompleta'),
        ('BASICA_COMPLETA', 'Ed. Básica completa'),
        ('MEDIA_INCOMPLETA', 'Ed. Media incompleta'),
        ('MEDIA_COMPLETA', 'Ed. Media completa'),
        ('TECNICO_SUPERIOR', 'Técnico nivel superior'),
        ('PROFESIONAL_LICENCIADO', 'Título profesional y/o licenciado'),
        ('MAGISTER', 'Magíster'),
        ('DOCTORADO', 'Doctorado'),
        ('OTRO', 'Otro'),
    ]

    NACIONALIDAD_OPCIONES = list(NACIONALIDADES_OFICIALES)

    # Otros datos
    estado_civil = models.CharField(max_length=30, choices=ESTADO_CIVIL_OPCIONES, blank=True, null=True)
    nacionalidad = models.CharField(max_length=50, choices=NACIONALIDAD_OPCIONES, blank=True, null=True)
    escolaridad = models.CharField(max_length=50, choices=ESCOLARIDAD_OPCIONES, blank=True, null=True, verbose_name='Nivel de Escolaridad')
    titulo_profesional = EncryptedCharField(max_length=150, blank=True, null=True, verbose_name='Título Profesional')
    estado_ficha = models.CharField(
        max_length=50,
        choices=ESTADO_FICHA_OPCIONES,
        default='POSTULANTE',
        blank=True,
        null=True,
        verbose_name='Estado de la Ficha'
    )
    cantidad_temporadas = models.PositiveIntegerField(
        default=0,
        verbose_name="Cantidad de Temporadas",
        help_text="Número de temporadas históricas trabajadas en la empresa"
    )

    # Preferencia de Turno
    PREFERENCIA_TURNO_OPCIONES = [
        ('MANANA', 'Mañana'),
        ('TARDE_NOCHE', 'Tarde/Noche'),
        ('INDIFERENTE', 'Indiferente'),
    ]
    preferencia_turno = models.CharField(
        max_length=20,
        choices=PREFERENCIA_TURNO_OPCIONES,
        default='INDIFERENTE',
        blank=True,
        null=True,
        verbose_name="Preferencia de Turno"
    )

    # Datos Operativos
    turno = models.CharField(max_length=100, blank=True, null=True)
    area = models.CharField(max_length=100, blank=True, null=True)
    seccion = models.CharField(max_length=100, blank=True, null=True)

    # Previsión y Salud
    prevision_salud = EncryptedCharField(max_length=20, choices=PREVISION_OPCIONES, blank=True, null=True)
    isapre = EncryptedCharField(max_length=50, choices=ISAPRE_OPCIONES, blank=True, null=True)
    afp = EncryptedCharField(max_length=20, choices=AFP_OPCIONES, blank=True, null=True)
    es_pensionado = models.BooleanField(default=False)
    tipo_pension = EncryptedCharField(max_length=30, choices=TIPO_PENSION_OPCIONES, default='NO', blank=True, null=True)
    tiene_discapacidad = models.BooleanField(default=False)
    tipo_discapacidad = EncryptedCharField(max_length=30, choices=TIPO_DISCAPACIDAD_OPCIONES, default='NO', blank=True, null=True)

    # Datos Bancarios
    banco = EncryptedCharField(max_length=50, choices=BANCO_OPCIONES, blank=True, null=True)
    tipo_cuenta = EncryptedCharField(max_length=30, choices=TIPO_CUENTA_OPCIONES, blank=True, null=True)
    numero_cuenta = EncryptedCharField(max_length=50, blank=True, null=True)

    # Documentos (Fotos)
    foto_cedula_frente = models.ImageField(upload_to='candidatos/cedulas/', storage=encrypted_media_storage, blank=True, null=True)
    foto_cedula_dorso = models.ImageField(upload_to='candidatos/cedulas/', storage=encrypted_media_storage, blank=True, null=True)
    foto_selfie = models.ImageField(upload_to='candidatos/selfies/', storage=encrypted_media_storage, blank=True, null=True)
    foto_reconocimiento_facial = models.ImageField(upload_to='candidatos/rostros/', storage=encrypted_media_storage, blank=True, null=True)
    rechaza_fotos = models.BooleanField(default=False, help_text="Indica si el candidato se negó a subir fotos")
    link_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, help_text="Token único para el enlace de subida de fotos")
    link_usado = models.BooleanField(default=False, help_text="Se marca True cuando el candidato ya usó su enlace")
    asignado_a = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='candidatos_asignados', limit_choices_to={'groups__name': 'Reclutamiento'}, verbose_name="Reclutador Asignado")
    
    # Gestión
    solicitud_asociada = models.ForeignKey(SolicitudDotacion, on_delete=models.SET_NULL, null=True, blank=True)
    responsable_charla = models.ForeignKey(
        'ResponsableCharla',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='candidatos',
        verbose_name='Responsable de la Charla',
        help_text='Responsable de la inducción para este candidato (por defecto el de la solicitud)'
    )
    estado = models.CharField(max_length=20, choices=ESTADOS_PROCESO, default='NUEVO')
    fecha_postulacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True, verbose_name="Última Actualización")
    recomendable = models.BooleanField(default=True, help_text="Indica si es recomendable o está bloqueado")
    motivo_bloqueo = EncryptedCharField(
        max_length=255, blank=True, default='',
        help_text="Motivo INTERNO por el que la persona no es recomendable. "
                  "Nunca se muestra en el portal público al postulante."
    )
    responsable_bloqueo = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='Responsable de la Solicitud de Bloqueo',
        help_text='Nombre y cargo del solicitante del bloqueo'
    )
    origen_postulacion = models.CharField(max_length=20, choices=ORIGEN_OPCIONES, default='MANUAL')
    # De qué solicitud viene la ficha al ser traspasada. Va aparte de
    # `origen_postulacion` a propósito: ese dice CÓMO entró la persona al
    # sistema (portal, carga masiva, ex colaborador) y es un dato que no
    # cambia. Este dice DE DÓNDE llega a su proceso actual, y se reescribe en
    # cada traspaso. Pisar uno con el otro perdería la trazabilidad de origen.
    solicitud_origen = models.ForeignKey(
        'SolicitudDotacion', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='fichas_cedidas',
        verbose_name='Solicitud de procedencia',
        help_text='Solicitud desde la cual se traspasó esta ficha.',
    )
    canal_origen = models.ForeignKey(
        'OrigenInscripcionCatalogo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='candidatos',
        verbose_name='Punto de Captación / Origen Manual',
        help_text='Lugar o canal donde se inscribió presencial o manualmente.'
    )
    
    # Seguimiento de Contacto
    fue_llamado = models.BooleanField(default=False)
    twilio_message_sid = models.CharField(max_length=60, blank=True, default='', help_text="SID (SM...) del mensaje devuelto por Twilio al enviar. Se usa para consultar su estado real de entrega.")
    whatsapp_status = models.CharField(max_length=30, blank=True, default='', help_text="Último estado conocido en Twilio: QUEUED, SENT, DELIVERED, READ, FAILED, UNDELIVERED")
    mensaje_recibido = models.BooleanField(default=False, help_text="Se marca cuando Twilio confirma que el mensaje fue ENTREGADO (o leído) al WhatsApp del candidato, independiente de si responde")
    confirmo_asistencia = models.BooleanField(default=False)
    se_presento = models.BooleanField(default=False)
    
    # Experiencias Laborales / Habilidades Declaradas
    experiencias = models.ManyToManyField(
        'ExperienciaLaboralCatalogo',
        blank=True,
        related_name='candidatos',
        verbose_name="Experiencias / Oficios"
    )

    # Consentimiento Legal de Tratamiento de Datos Personales (Ley N° 21.719 / Ley N° 19.628)
    acepta_politica_privacidad = models.BooleanField(
        default=False,
        verbose_name="Acepta política de privacidad"
    )
    fecha_consentimiento_privacidad = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de consentimiento"
    )
    version_politica_privacidad = models.CharField(
        max_length=20,
        default='v1.0',
        verbose_name="Versión de política"
    )

    # Campo para IA futura
    observacion_ia = EncryptedTextField(blank=True, null=True)
    stage = models.CharField(max_length=50, default='INICIO')

    class Meta:
        constraints = [
            # Una ficha por persona, y punto. Antes había una copia por
            # solicitud más otra en la Base General, y con eso el estado de
            # una misma persona podía contradecirse entre sí: finiquitada en
            # una fila y contratada en otra. El paso de una persona por una
            # solicitud ya cerrada vive en FotoSolicitud, que es un registro
            # congelado y no depende de mantener fichas duplicadas.
            models.UniqueConstraint(
                fields=['rut'],
                name='candidato_unico_por_persona',
            ),
        ]

    @property
    def es_ex_colaborador(self):
        return (
            (self.cantidad_temporadas and self.cantidad_temporadas > 0) or
            self.estado_ficha == 'FINIQUITADO' or
            self.origen_postulacion == 'FINIQUITADO'
        )

    @property
    def origen_visible(self):
        """
        Indica el canal por el cual se inscribió la persona en el sistema.
        Únicamente: PORTAL WEB, CONTROL DE ACCESO, FERIAS LABORALES (configuradas en el mantenedor),
        SOLICITUD DE ÁREA o TELÉFONO.
        """
        if self.canal_origen:
            return self.canal_origen.nombre
        if self.solicitud_origen_id or self.solicitud_asociada_id:
            return 'SOLICITUD DE ÁREA'
        origen_upper = (self.origen_postulacion or '').strip().upper()
        if 'MASIVA' in origen_upper or 'SOLICITUD DE INGRESO' in origen_upper:
            return 'SOLICITUD DE INGRESO'
        if 'WEB' in origen_upper or 'PORTAL' in origen_upper:
            return 'PORTAL WEB'
        if self.cantidad_temporadas > 0 or 'FINIQUITADO' in origen_upper or 'COLABORADOR' in origen_upper:
            return 'EX COLABORADOR'
        if 'TELEFONO' in origen_upper or 'LLAMADA' in origen_upper:
            return 'LLAMADO TELEFÓNICO'
        if 'CONTROL' in origen_upper or 'ACCESO' in origen_upper:
            return 'CONTROL DE ACCESO'
        if 'FERIA' in origen_upper:
            return 'FERIA LABORAL'
        return 'PORTAL WEB'

    @property
    def estado_ficha_calculado(self):
        """
        Calcula el estado global de la ficha única de forma determinista:
        - BLOQUEADO: Si no es recomendable o está en lista negra.
        - VIGENTE: Si está contratado y activo en Dotación.
        - CANDIDATO: Si está asignado a una solicitud activa de selección.
        - FINIQUITADO: Si es un ex-colaborador disponible en Base General.
        - POSTULANTE: Si es un postulante nuevo disponible en Base General.
        """
        if not self.recomendable:
            return 'BLOQUEADO'
        if self.estado == 'CONTRATADO':
            return 'VIGENTE'
        if self.solicitud_asociada_id:
            return 'CANDIDATO'
        if self.estado == 'DESCARTADO':
            return 'DESCARTADO'

        # En Base General, el estado explícito de la ficha manda
        val_estado = (self.estado_ficha or '').strip().upper()
        if val_estado == 'DESCARTADO':
            return 'DESCARTADO'
        if val_estado == 'ANONIMIZADO':
            return 'ANONIMIZADO'
        if val_estado == 'FINIQUITADO' or (self.cantidad_temporadas and self.cantidad_temporadas > 0):
            return 'FINIQUITADO'
        if val_estado == 'POSTULANTE':
            return 'POSTULANTE'
        if val_estado == 'VIGENTE':
            return 'VIGENTE'
        if val_estado == 'BLOQUEADO':
            return 'BLOQUEADO'

        # Respaldo histórico si el campo estado_ficha viniera vacío
        if self.origen_postulacion == 'FINIQUITADO':
            return 'FINIQUITADO'
        return 'POSTULANTE'

    @property
    def clasificacion_base(self):
        """
        Qué es la persona, independiente de si hoy está en una solicitud:
        ex colaborador o postulante nuevo. "Candidato" (estar dentro de una
        solicitud) es un concepto interno del proceso y no se muestra como
        estado de la ficha.
        """
        return 'FINIQUITADO' if self.es_ex_colaborador else 'POSTULANTE'

    @property
    def estado_ficha_label(self):
        labels = {
            'POSTULANTE': 'Postulante Nuevo',
            'FINIQUITADO': 'Ex Colaborador',
            'VIGENTE': 'Ficha Vigente',
            'BLOQUEADO': 'No recomendable',
            'DESCARTADO': 'Descartado',
            'ANONIMIZADO': 'Anonimizada (Ley 21.719)',
        }
        estado = self.estado_ficha_calculado
        if estado == 'CANDIDATO':
            estado = self.clasificacion_base
        return labels.get(estado, 'Postulante Nuevo')

    def reactivar_como_postulante(self, usuario=None):
        """
        Reabre o reactiva una ficha en estado FINIQUITADO o DESCARTADO para que pase
        a ser POSTULANTE activo en la Base General.
        """
        self.estado_ficha = 'POSTULANTE'
        if self.estado != 'CONTRATADO':
            self.estado = 'NUEVO'
        self.save(update_fields=['estado_ficha', 'estado', 'fecha_actualizacion'])

    @property
    def responsable_charla_efectivo(self):
        if self.responsable_charla:
            return self.responsable_charla
        if self.solicitud_asociada and self.solicitud_asociada.responsable_charla:
            return self.solicitud_asociada.responsable_charla
        return None

    @property
    def edad(self):
        if self.fecha_nacimiento:
            from datetime import date
            today = date.today()
            calc = today.year - self.fecha_nacimiento.year - ((today.month, today.day) < (self.fecha_nacimiento.month, self.fecha_nacimiento.day))
            if 0 <= calc <= 120:
                return calc
        return None

    @property
    def es_menor_de_edad(self):
        # Misma regla por mes que el formulario de postulación
        from .validaciones import cumple_mayoria_edad_por_mes
        if self.edad is None:
            return False
        return not cumple_mayoria_edad_por_mes(self.fecha_nacimiento)

    @property
    def foto_efectiva_url(self):
        """
        Retorna la URL de la fotografía de perfil. Si no posee foto_selfie,
        busca y devuelve la fotografía histórica de Colaborador en Dotación si existe.
        """
        if self.foto_selfie and self.foto_selfie.name:
            try:
                return self.foto_selfie.url
            except Exception:
                pass
        from apps.administracion_finanzas.rrhh.models import Colaborador
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
        colab = Colaborador.objects.filter(rut__in=rut_variantes(self.rut)).first()
        if colab and colab.foto and colab.foto.name:
            try:
                return colab.foto.url
            except Exception:
                pass
        return None


    # Texto libre que se guarda en formato ETL (MAYÚSCULAS, sin tildes ni
    # caracteres especiales). Se excluyen email, teléfono y los campos con
    # choices, que ya vienen con un valor normalizado.
    CAMPOS_TEXTO_ETL = [
        'nombres', 'primer_apellido', 'segundo_apellido', 'ciudad', 'comuna',
        'sector', 'direccion', 'numero', 'nacionalidad', 'turno', 'area', 'seccion',
    ]

    def save(self, *args, **kwargs):
        from .validaciones import normalizar_texto_etl

        # Reclutamiento y Dotación comparten personas: el RUT se guarda
        # siempre en el mismo formato canónico para poder cruzarlas.
        if self.rut and es_rut_valido(self.rut):
            self.rut = formatear_rut(self.rut)

        for campo in self.CAMPOS_TEXTO_ETL:
            valor = getattr(self, campo, None)
            if valor:
                setattr(self, campo, normalizar_texto_etl(valor))

        if self.nacionalidad:
            from apps.administracion_finanzas.rrhh.nacionalidades import normalizar_nacionalidad
            self.nacionalidad = normalizar_nacionalidad(self.nacionalidad)

        if self.nombres and self.primer_apellido:
            self.nombre_completo = f"{self.nombres} {self.primer_apellido} {self.segundo_apellido or ''}".strip()
        elif self.nombre_completo:
            self.nombre_completo = normalizar_texto_etl(self.nombre_completo)
        elif self.nombres:
            self.nombre_completo = normalizar_texto_etl(self.nombres)

        if self.solicitud_asociada_id:
            try:
                sol = self.solicitud_asociada
                if sol:
                    if sol.turno:
                        self.turno = sol.turno
                    if sol.area:
                        self.area = sol.area
                    if sol.seccion:
                        self.seccion = sol.seccion
                    if sol.responsable_charla and not self.responsable_charla:
                        self.responsable_charla = sol.responsable_charla
                    # El reclutador responsable lo fija la sección mandante
                    # para todos sus postulantes.
                    if sol.solicitud_seccion_id and sol.solicitud_seccion.reclutador_id:
                        self.asignado_a_id = sol.solicitud_seccion.reclutador_id
            except Exception:
                pass

        self.telefono_hash = blind_index_telefono(self.telefono)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            uf = set(update_fields)
            if 'telefono' in uf:
                uf.add('telefono_hash')
                kwargs['update_fields'] = list(uf)

        super().save(*args, **kwargs)

    def __str__(self):
        nombre = self.nombre_completo or "Sin nombre"
        return f"{nombre} ({self.rut})"

class FotoSolicitud(models.Model):
    """
    Registro congelado del paso de una persona por una solicitud.

    Una solicitud cerrada ya cumplió su objetivo: lo único que se le pide
    después es servir de registro para el área. Antes ese histórico se
    sostenía manteniendo viva una ficha de candidato por solicitud, lo que
    obligaba a duplicar personas y permitía que su estado se contradijera
    entre copias. Acá los datos se guardan como texto, sin llave foránea a la
    ficha, para que sobrevivan a cualquier cosa que le pase a la persona
    después: recontratación, finiquito o incluso el borrado de su ficha.
    """

    ESTADOS_FINALES = [
        ('CONTRATADO', 'Contratado'),
        ('DESCARTADO', 'Descartado'),
        ('NO_CONTRATADO', 'No contratado'),
    ]

    solicitud = models.ForeignKey(
        'SolicitudDotacion', on_delete=models.CASCADE, related_name='fotos'
    )

    rut = models.CharField(max_length=12)
    nombre_completo = models.CharField(max_length=200, blank=True, default='')
    telefono = EncryptedCharField(max_length=20, blank=True, default='')
    origen_postulacion = models.CharField(max_length=20, blank=True, default='')

    # El embudo tal como quedó al cerrar.
    fue_llamado = models.BooleanField(default=False)
    confirmo_asistencia = models.BooleanField(default=False)
    se_presento = models.BooleanField(default=False)
    estado_final = models.CharField(
        max_length=20, choices=ESTADOS_FINALES, default='NO_CONTRATADO'
    )

    fecha_foto = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Foto de solicitud'
        verbose_name_plural = 'Fotos de solicitudes'
        ordering = ['estado_final', 'nombre_completo', 'rut']
        constraints = [
            models.UniqueConstraint(
                fields=['solicitud', 'rut'],
                name='foto_unica_por_persona_y_solicitud',
            ),
        ]

    def __str__(self):
        return f'{self.rut} en solicitud #{self.solicitud_id} ({self.estado_final})'


class EventoCandidato(models.Model):
    """
    Registra eventos manuales, bitácora y observaciones en el historial de la ficha del candidato,
    con soporte para adjuntar imágenes (visualizables en visor embebido dentro del navegador).
    """
    TIPOS_EVENTO = [
        ('LLAMADO', 'Llamado'),
        ('SIN_RESPUESTA', 'Sin respuesta'),
        ('CITADO_ENTREVISTA', 'Citado a entrevista'),
        ('RECHAZA_OFERTA', 'Rechaza oferta'),
        ('CONFIRMACION', 'Confirmó Asistencia'),
        ('ASISTENCIA', 'Se Presentó a Entrevista'),
        ('CONTACTO_WHATSAPP', 'Contacto por WhatsApp'),
        ('OBSERVACION', 'Observación / Comentario'),
        ('DESCARTE', 'Descarte / No Califica'),
        ('BLOQUEO', 'Bloqueo / No Recomendable'),
        ('DESBLOQUEO', 'Desbloqueo / Rehabilitación'),
        ('REINCORPORACION', 'Reincorporación de Descartado'),
        ('OTRO', 'Otro Evento'),
    ]

    candidato = models.ForeignKey(
        'Candidato',
        on_delete=models.CASCADE,
        related_name='eventos_historial',
        verbose_name='Candidato'
    )
    rut = models.CharField(
        max_length=12,
        db_index=True,
        blank=True,
        default='',
        verbose_name='RUT'
    )
    tipo_evento = models.CharField(
        max_length=50,
        choices=TIPOS_EVENTO,
        default='LLAMADO',
        verbose_name='Tipo de Evento'
    )
    titulo = models.CharField(
        max_length=150,
        blank=True,
        default='',
        verbose_name='Título / Resumen'
    )
    descripcion = EncryptedTextField(
        verbose_name='Comentarios u Observaciones',
        help_text='Detalle del evento, observación o nota del reclutador'
    )
    imagen = models.ImageField(
        upload_to='candidatos/observaciones/%Y/%m/',
        storage=encrypted_media_storage,
        blank=True,
        null=True,
        verbose_name='Imagen Adjunta',
        help_text='Captura, certificado o comprobante en imagen'
    )
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos_candidato_registrados',
        verbose_name='Registrado por'
    )
    fecha_evento = models.DateTimeField(
        default=timezone.now,
        verbose_name='Fecha y Hora del Evento'
    )
    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha de Registro en Sistema'
    )

    class Meta:
        verbose_name = 'Evento de Candidato'
        verbose_name_plural = 'Eventos de Candidatos'
        ordering = ['-fecha_evento', '-fecha_creacion']

    def save(self, *args, **kwargs):
        if self.candidato and not self.rut:
            self.rut = self.candidato.rut
        if not self.titulo:
            self.titulo = dict(self.TIPOS_EVENTO).get(self.tipo_evento, self.tipo_evento)
        if self.descripcion:
            from .validaciones import normalizar_texto_etl
            self.descripcion = normalizar_texto_etl(self.descripcion, permitir_guion_punto=True)
        super().save(*args, **kwargs)

    @property
    def imagen_url(self):
        """
        Retorna la URL segura de Django para visualizar la imagen principal o primera evidencia.
        """
        if self.imagen and hasattr(self.imagen, 'name') and self.imagen.name:
            if self.pk:
                from django.urls import reverse
                try:
                    return reverse('descargar_imagen_evento_candidato', kwargs={'pk': self.pk})
                except Exception:
                    pass
            try:
                return self.imagen.url
            except Exception:
                return None
        primero = self.adjuntos.first() if hasattr(self, 'adjuntos') else None
        if primero:
            return primero.imagen_url
        return None

    @property
    def lista_imagenes(self):
        """
        Retorna la lista de URLs de todas las evidencias fotográficas adjuntas al evento.
        """
        urls = []
        if hasattr(self, 'adjuntos'):
            for adj in self.adjuntos.all():
                u = adj.imagen_url
                if u and u not in urls:
                    urls.append(u)
        if not urls and self.imagen and hasattr(self.imagen, 'name') and self.imagen.name:
            u = self.imagen_url
            if u:
                urls.append(u)
        return urls

    def __str__(self):
        fecha_local = timezone.localtime(self.fecha_evento) if timezone.is_aware(self.fecha_evento) else self.fecha_evento
        return f'{self.get_tipo_evento_display()} - {self.rut} ({fecha_local.strftime("%d/%m/%Y %H:%M")})'


class AdjuntoEventoCandidato(models.Model):
    """
    Almacena múltiples imágenes y fotografías de evidencia asociadas a un EventoCandidato.
    """
    evento = models.ForeignKey(
        'EventoCandidato',
        on_delete=models.CASCADE,
        related_name='adjuntos',
        verbose_name='Evento'
    )
    imagen = models.ImageField(
        upload_to='candidatos/observaciones/%Y/%m/',
        storage=encrypted_media_storage,
        verbose_name='Imagen de Evidencia',
        help_text='Captura, certificado o comprobante en imagen'
    )
    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha de Carga'
    )

    class Meta:
        verbose_name = 'Adjunto de Evidencia de Evento'
        verbose_name_plural = 'Adjuntos de Evidencias de Eventos'
        ordering = ['id']

    @property
    def imagen_url(self):
        if self.imagen and hasattr(self.imagen, 'name') and self.imagen.name:
            if self.pk:
                from django.urls import reverse
                try:
                    return reverse('descargar_adjunto_evento_candidato', kwargs={'pk': self.pk})
                except Exception:
                    pass
            try:
                return self.imagen.url
            except Exception:
                return None
        return None

    def __str__(self):
        return f'Evidencia #{self.pk} de evento {self.evento_id}'


class ParticipacionTemporada(models.Model):
    """
    Registro histórico e inmutable del paso de un candidato por una temporada específica.
    Garantiza que las métricas y el embudo de una fruta (ej. Cereza) no se sobreescriban
    cuando la persona es convocada a una nueva temporada (ej. Ciruela).
    Soporta anonimización disociada según la Ley N° 21.719 para postulantes no contratados.
    """
    ESTADOS_PROCESO = [
        ('POSTULANTE', 'Postulante Inscrito'),
        ('CITADO', 'Citado / Llamado'),
        ('CONFIRMADO', 'Confirmó Asistencia'),
        ('ASISTIO', 'Asistió a Inducción'),
        ('CONTRATADO', 'Contratado'),
        ('FINIQUITADO', 'Finiquitado'),
        ('DESCARTADO', 'Descartado'),
        ('NO_CONTRATADO', 'No Contratado'),
    ]

    ORIGEN_OPCIONES = [
        ('WEB', 'Portal Web'),
        ('MANUAL', 'Ingreso Manual'),
        ('MASIVA', 'Solicitud de Ingreso'),
        ('RUTS', 'Carga por RUTs'),
        ('RECONVOCATORIA_INTERNA', 'Re-convocatoria Interna (Base General)'),
        ('BOT', 'Bot WhatsApp'),
        ('TELEFONO', 'Llamado Telefónico'),
    ]

    candidato = models.ForeignKey(
        'Candidato',
        on_delete=models.CASCADE,
        related_name='participaciones_temporada',
        verbose_name='Candidato / Persona'
    )
    temporada = models.ForeignKey(
        'Temporada',
        on_delete=models.CASCADE,
        related_name='participaciones',
        verbose_name='Temporada'
    )
    solicitud = models.ForeignKey(
        'SolicitudDotacion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='participaciones',
        verbose_name='Solicitud Asociada'
    )
    fecha_postulacion = models.DateTimeField(
        default=timezone.now,
        verbose_name='Fecha de Entrada a la Temporada'
    )
    origen_postulacion = models.CharField(
        max_length=30,
        choices=ORIGEN_OPCIONES,
        default='WEB',
        verbose_name='Vía de Captación'
    )
    canal_origen = models.ForeignKey(
        'OrigenInscripcionCatalogo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='participaciones_temporada',
        verbose_name='Punto de Captación'
    )

    # Embudo de Selección en esta Temporada
    estado_proceso = models.CharField(
        max_length=25,
        choices=ESTADOS_PROCESO,
        default='POSTULANTE',
        verbose_name='Estado en la Temporada'
    )
    fue_llamado = models.BooleanField(default=False, verbose_name='Fue Contactado')
    confirmo_asistencia = models.BooleanField(default=False, verbose_name='Confirmó Citación')
    se_presento = models.BooleanField(default=False, verbose_name='Se Presentó')

    # Trazabilidad Laboral y Fidelización
    es_recontratacion = models.BooleanField(
        default=False,
        verbose_name='Es Recontratación',
        help_text='Indica si el colaborador ya trabajó en temporadas anteriores de la empresa'
    )
    fecha_contratacion = models.DateField(null=True, blank=True, verbose_name='Fecha de Contratación')
    fecha_termino = models.DateField(null=True, blank=True, verbose_name='Fecha de Término / Finiquito')
    motivo_termino = EncryptedCharField(max_length=150, blank=True, default='', verbose_name='Motivo de Término')

    # Cumplimiento Ley 21.719 (Protección de Datos Personales)
    es_anonimizado = models.BooleanField(
        default=False,
        verbose_name='Registro Anonimizado',
        help_text='Marcado True cuando los datos identificatorios del postulante fueron disociados por vencimiento de plazo legal'
    )

    # Snapshot estadístico para garantizar preservación de KPIs tras anonimización
    snapshot_comuna = models.CharField(max_length=100, blank=True, default='')
    snapshot_sexo = models.CharField(max_length=20, blank=True, default='')
    snapshot_edad_al_postular = models.PositiveIntegerField(null=True, blank=True)
    snapshot_canal_nombre = models.CharField(
        max_length=100,
        blank=True,
        default='',
        verbose_name='Snapshot Canal Origen',
        help_text='Nombre del canal o punto de captación congelado para analítica permanente.',
    )

    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Participación en Temporada'
        verbose_name_plural = 'Participaciones en Temporadas'
        ordering = ['-fecha_postulacion']
        constraints = [
            models.UniqueConstraint(
                fields=['candidato', 'temporada'],
                name='participacion_unica_por_candidato_y_temporada'
            ),
        ]

    def __str__(self):
        nombre = self.candidato.nombre_completo or self.candidato.rut
        return f"{nombre} en {self.temporada.nombre} ({self.estado_proceso})"


PLANTILLA_MENSAJE_WHATSAPP = (
    "Hola {nombre}, te saludamos del equipo de Reclutamiento de Nimbus ERP.\n\n"
    "Te citamos el {fecha} a las {hora} en {lugar}.\n\n"
    "Antes de asistir, confirma tu asistencia y completa tus datos en el "
    "siguiente enlace: {link}\n\n"
    "¡Te esperamos!"
)


class ConfiguracionReclutamiento(models.Model):
    """
    Configuración de citación de UN cargo (SolicitudDotacion).

    Cada cargo configura su propio mensaje, fecha, hora y lugar de citación,
    permitiendo que distintas vacantes tengan citaciones independientes.
    """

    solicitud = models.OneToOneField(
        'SolicitudDotacion',
        on_delete=models.CASCADE,
        related_name='configuracion_whatsapp',
        null=True,
        blank=True,
        verbose_name='Cargo / Solicitud de Dotación'
    )
    mensaje_whatsapp = models.TextField(
        default=PLANTILLA_MENSAJE_WHATSAPP,
        help_text="Solo para el envío MANUAL por WhatsApp Web. Usa {nombre}, "
                  "{fecha}, {hora}, {lugar} y {link} como variables."
    )
    fecha_citacion = models.CharField(max_length=100, default="", help_text="Ej: Lunes 15 de Octubre")
    hora_citacion = models.CharField(max_length=50, default="", help_text="Ej: 10:00 AM")
    lugar_citacion = models.CharField(max_length=200, default="", help_text="Ej: Oficina central")
    archivo_recorrido = models.FileField(upload_to='reclutamiento/recorridos/', blank=True, null=True, help_text="Opcional. Sube una imagen (JPG/PNG) o un documento (PDF). Se mostrará al candidato.")

    class Meta:
        verbose_name = "Configuración de Reclutamiento"
        verbose_name_plural = "Configuraciones de Reclutamiento"

    def save(self, *args, **kwargs):
        from .validaciones import normalizar_hora_citacion
        if self.hora_citacion:
            self.hora_citacion = normalizar_hora_citacion(self.hora_citacion)
        super().save(*args, **kwargs)

    def __str__(self):
        if self.solicitud_id:
            return f"Citación del cargo #{self.solicitud_id} ({self.solicitud})"
        return f"Configuración huérfana #{self.id}"

    def construir_mensaje(self, candidato, url_subida='', asignacion=None):
        """
        Arma el mensaje de citación reemplazando todas las variables.

        Es la única forma de generar este texto: el envío manual, el envío
        masivo y el resumen que ve el candidato al confirmar deben decir
        exactamente lo mismo. {charla} y {silla} solo existen una vez que el
        candidato confirmó; antes quedan vacías.
        """
        from .validaciones import obtener_nombre_saludo

        mensaje = (self.mensaje_whatsapp or PLANTILLA_MENSAJE_WHATSAPP)
        mensaje = (mensaje
                   .replace('{nombre}', obtener_nombre_saludo(candidato))
                   .replace('{fecha}', self.fecha_citacion or '')
                   .replace('{hora}', self.hora_citacion or '')
                   .replace('{lugar}', self.lugar_citacion or '')
                   .replace('{charla}', str(asignacion.numero_charla) if asignacion else '')
                   .replace('{silla}', str(asignacion.numero_silla) if asignacion else '')
                   .replace('{link}', url_subida))

        # Sin enlace queda un espacio colgando donde estaba {link}.
        return '\n'.join(' '.join(linea.split()) for linea in mensaje.splitlines()).strip()


class OrigenInscripcionCatalogo(models.Model):
    """
    Catálogo administrable de orígenes o puntos de captación presencial / manual
    (ej: Feria Laboral, Control de Acceso, Referido).
    Configurable desde el módulo de configuración de Base General.
    """
    nombre = models.CharField(max_length=100, unique=True, verbose_name="Nombre del Origen / Punto de Captación")
    descripcion = models.CharField(max_length=255, blank=True, default='', verbose_name="Descripción")
    activo = models.BooleanField(default=True, verbose_name="Activo")
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden de despliegue")

    class Meta:
        verbose_name = "Origen de Inscripción"
        verbose_name_plural = "Catálogo de Orígenes de Inscripción"
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre


class ExperienciaLaboralCatalogo(models.Model):
    """
    Catálogo administrable de oficios, habilidades y experiencias buscadas
    para que los postulantes seleccionen en el formulario público.
    """
    nombre = models.CharField(max_length=100, unique=True, verbose_name="Nombre del Oficio / Experiencia")
    descripcion = models.CharField(max_length=255, blank=True, default='')
    activo = models.BooleanField(default=True, verbose_name="Activo")
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden de despliegue")

    class Meta:
        verbose_name = "Experiencia Laboral"
        verbose_name_plural = "Catálogo de Experiencias Laborales"
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre


class ConfiguracionGeneralReclutamiento(models.Model):
    """
    Configuración global del módulo de Reclutamiento y portales públicos.
    """
    portal_publico_abierto = models.BooleanField(
        default=True,
        verbose_name="Portal Público Abierto",
        help_text="Permite habilitar o deshabilitar el formulario general de postulación abierta a la Base General."
    )
    mensaje_portal_desactivado = models.TextField(
        default="En este momento el portal de postulaciones abiertas no está recibiendo nuevos registros. Por favor vuelve a consultar próximamente.",
        verbose_name="Mensaje cuando el portal está cerrado"
    )
    imagen_fondo = models.ImageField(
        upload_to='reclutamiento/fondos/',
        blank=True,
        null=True,
        verbose_name="Imagen de Fondo del Portal",
        help_text="Imagen de fondo personalizada para el portal público de postulación."
    )

    # Cumplimiento Ley N° 21.719 (Protección de Datos Personales)
    dias_retencion_postulantes = models.PositiveIntegerField(
        default=365,
        verbose_name="Días de retención postulantes no contratados",
        help_text="Plazo máximo en días para conservar datos personales de postulantes que no fueron contratados."
    )
    anos_retencion_colaboradores = models.PositiveIntegerField(
        default=5,
        verbose_name="Años de retención colaboradores contratados",
        help_text="Plazo de conservación legal de antecedentes para trabajadores contratados (prescripción laboral/tributaria)."
    )
    anonimizar_al_finalizar_temporada = models.BooleanField(
        default=True,
        verbose_name="Anonimizar no contratados al finalizar temporada",
        help_text="Si está activo, al marcar una temporada como FINALIZADA se anonimizan automáticamente sus postulantes no contratados."
    )
    sillas_por_charla = models.PositiveIntegerField(
        default=40,
        verbose_name="Sillas por charla",
        help_text="Cupo de cada charla de inducción. Al llenarse una charla, los siguientes confirmados del día pasan a la siguiente."
    )

    class Meta:
        verbose_name = "Configuración General de Reclutamiento"
        verbose_name_plural = "Configuraciones Generales de Reclutamiento"

    def __str__(self):
        estado = "Activo" if self.portal_publico_abierto else "Desactivado"
        return f"Configuración General (Portal: {estado})"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(id=1)
        return obj


class ImagenFondoPortal(models.Model):
    """
    Imágenes de fondo para el formulario público de postulación.
    Permite subir y gestionar múltiples fotografías (faenas, packing, campos Nimbus ERP)
    que se muestran con transiciones suaves en el portal público bajo la capa covertora.
    """
    titulo = models.CharField(
        max_length=150,
        blank=True,
        verbose_name="Título o descripción",
        help_text="Descripción referencial de la fotografía (ej: Cosecha en Huerto, Packing Central)."
    )
    imagen = models.ImageField(
        upload_to='reclutamiento/fondos/',
        verbose_name="Imagen de Fondo",
        help_text="Fotografía en alta resolución para el fondo del formulario público."
    )
    activo = models.BooleanField(
        default=True,
        verbose_name="Activa",
        help_text="Determina si esta imagen se incluirá en el carrusel de fondos del portal público."
    )
    orden = models.PositiveIntegerField(
        default=0,
        verbose_name="Orden de visualización",
        help_text="Prioridad de aparición (menor número se muestra primero)."
    )
    creado_el = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha de subida"
    )

    class Meta:
        verbose_name = "Imagen de Fondo del Portal"
        verbose_name_plural = "Imágenes de Fondo del Portal"
        ordering = ['orden', '-creado_el']

    def __str__(self):
        return self.titulo or f"Fondo #{self.id}"



class ContadorCharlaDiaria(models.Model):
    """
    Último correlativo de sillas asignado en una fecha de requerimiento y horario.

    Se bloquea con select_for_update al asignar, para que dos confirmaciones
    simultáneas nunca reciban la misma silla. Cada combinación de fecha y horario
    de citación parte de cero: la numeración de charlas y sillas es independiente por horario.
    """
    fecha = models.DateField(help_text='Fecha de requerimiento (día de la charla)')
    hora = models.CharField(max_length=10, default='', blank=True, help_text='Horario de citación normalizado (HH:MM)')
    ultimo_correlativo = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Contador de charlas por día y horario'
        verbose_name_plural = 'Contadores de charlas por día y horario'
        constraints = [
            models.UniqueConstraint(fields=['fecha', 'hora'], name='contador_unico_por_fecha_y_hora'),
        ]

    def __str__(self):
        hora_txt = f" {self.hora}" if self.hora else ""
        return f'{self.fecha}{hora_txt}: {self.ultimo_correlativo} sillas asignadas'


class AsignacionCharla(models.Model):
    """
    Charla y silla de un candidato para la inducción de una fecha de requerimiento y horario.

    Se asigna al confirmar la citación, en orden de confirmación. Las sillas no
    se reutilizan dentro del mismo horario: si alguien se descarta, su número queda reservado
    y cada número es único en ese día y horario.
    """
    candidato = models.ForeignKey('Candidato', on_delete=models.CASCADE, related_name='asignaciones_charla')
    solicitud = models.ForeignKey(
        'SolicitudDotacion', on_delete=models.SET_NULL, null=True, blank=True, related_name='asignaciones_charla',
    )
    fecha = models.DateField(help_text='Fecha de requerimiento (día de la charla)')
    hora = models.CharField(max_length=10, default='', blank=True, help_text='Horario de citación normalizado (HH:MM)')
    correlativo = models.PositiveIntegerField()
    numero_charla = models.PositiveIntegerField()
    numero_silla = models.PositiveIntegerField()
    creada_en = models.DateTimeField(auto_now_add=True)
    correo_enviado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Asignación de charla'
        verbose_name_plural = 'Asignaciones de charla'
        ordering = ['fecha', 'hora', 'numero_charla', 'numero_silla']
        constraints = [
            models.UniqueConstraint(fields=['fecha', 'hora', 'correlativo'], name='silla_unica_por_fecha_y_hora'),
            models.UniqueConstraint(fields=['candidato', 'fecha'], name='una_silla_por_candidato_y_dia'),
        ]

    def __str__(self):
        hora_txt = f" {self.hora}" if self.hora else ""
        return f'{self.fecha}{hora_txt} · Charla {self.numero_charla} · Silla {self.numero_silla}'

    @property
    def etiqueta(self):
        hora_txt = f" ({self.hora})" if self.hora else ""
        return f'Charla {self.numero_charla} · Silla {self.numero_silla}{hora_txt}'


class RegistroCorreo(models.Model):
    """
    Bitácora de correos enviados por reclutamiento.

    Controla el tope diario (para no caer en spam ni superar los límites del
    proveedor SMTP) y deja trazabilidad de lo que no salió.
    """
    ESTADOS = [
        ('ENVIADO', 'Enviado'),
        ('OMITIDO_TOPE', 'Omitido por tope diario'),
        ('ERROR', 'Error de envío'),
    ]
    TIPOS = [
        ('CITACION', 'Confirmación de citación'),
        ('REORGANIZACION', 'Actualización de charla y silla'),
    ]

    fecha = models.DateTimeField(auto_now_add=True)
    destinatario = models.EmailField()
    tipo = models.CharField(max_length=20, choices=TIPOS, default='CITACION')
    estado = models.CharField(max_length=20, choices=ESTADOS)
    candidato = models.ForeignKey('Candidato', on_delete=models.SET_NULL, null=True, blank=True, related_name='correos')
    asignacion = models.ForeignKey(
        'AsignacionCharla', on_delete=models.SET_NULL, null=True, blank=True, related_name='correos',
    )
    detalle = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Registro de correo'
        verbose_name_plural = 'Registros de correos'
        ordering = ['-fecha']

    def __str__(self):
        return f'{self.get_tipo_display()} a {self.destinatario} ({self.estado})'
