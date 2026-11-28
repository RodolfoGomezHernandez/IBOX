import re
import unicodedata

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


def clean_etl_text(text: str) -> str:
    """
    Normaliza el texto ingresado según regla ETL de AGENTS.md:
    MAYÚSCULAS, remueve caracteres especiales/acentos exceptuando la 'Ñ' y los espacios.
    """
    if not text:
        return ""
    text = str(text).upper()
    text = text.replace('Ñ', '___N_TILDE___')
    normalized = unicodedata.normalize('NFD', text)
    without_accents = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')
    restored = without_accents.replace('___N_TILDE___', 'Ñ')
    clean = re.sub(r'[^A-Z0-9\sÑ\[\]\(\)\-\:\/\.\,]', '', restored)
    return re.sub(r'\s+', ' ', clean).strip()


class CargaInformacion(models.Model):
    TIPOS_ARCHIVO = [
        ('DOTACION', 'Archivo de Fichas (Dotacion)'),
        ('ASISTENCIA', 'Archivo de Asistencia (Estadia)'),
    ]

    tipo = models.CharField(max_length=20, choices=TIPOS_ARCHIVO)
    archivo = models.FileField(upload_to='cargas/%Y/%m/')
    usuario = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True)

    fecha_carga = models.DateTimeField(auto_now_add=True)
    procesado = models.BooleanField(default=False)
    log_errores = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.fecha_carga.strftime('%d/%m/%Y')}"

    class Meta:
        verbose_name = 'Carga de Informacion'
        verbose_name_plural = 'Cargas de Informacion'



class BiometricProfile(models.Model):
    ACTIVITY_LEVEL_CHOICES = (
        ('sedentario', 'Sedentario (Poco o ningún ejercicio)'),
        ('ligero', 'Ligero (Ejercicio 1-3 días/semana)'),
        ('moderado', 'Moderado (Ejercicio 3-5 días/semana)'),
        ('activo', 'Activo (Ejercicio 6-7 días/semana)'),
        ('muy_activo', 'Muy Activo (Ejercicio intenso todos los días)'),
    )
    
    GOAL_CHOICES = (
        ('deficit', 'Déficit (Perder peso)'),
        ('mantenimiento', 'Mantenimiento (Mantener peso actual)'),
        ('superavit', 'Superávit (Ganar masa muscular)'),
    )
    
    GENDER_CHOICES = (
        ('M', 'Masculino'),
        ('F', 'Femenino'),
    )

    user = models.OneToOneField('auth.User', on_delete=models.CASCADE, related_name='biometric_profile')
    birth_date = models.DateField(verbose_name='Fecha de nacimiento')
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, verbose_name='Sexo biológico')
    height_cm = models.PositiveIntegerField(verbose_name='Altura (cm)')
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1, verbose_name='Peso actual (kg)')
    activity_level = models.CharField(max_length=20, choices=ACTIVITY_LEVEL_CHOICES, default='sedentario')
    goal = models.CharField(max_length=20, choices=GOAL_CHOICES, default='mantenimiento')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def age(self):
        from datetime import date
        today = date.today()
        return today.year - self.birth_date.year - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def bmr(self):
        """Basal Metabolic Rate usando Mifflin-St Jeor"""
        # Mifflin-St Jeor:
        # Hombres: (10 × peso en kg) + (6.25 × altura en cm) - (5 × edad en años) + 5
        # Mujeres: (10 × peso en kg) + (6.25 × altura en cm) - (5 × edad en años) - 161
        base = (10 * float(self.weight_kg)) + (6.25 * self.height_cm) - (5 * self.age)
        if self.gender == 'M':
            return base + 5
        return base - 161

    @property
    def tdee(self):
        """Total Daily Energy Expenditure"""
        multipliers = {
            'sedentario': 1.2,
            'ligero': 1.375,
            'moderado': 1.55,
            'activo': 1.725,
            'muy_activo': 1.9
        }
        return self.bmr * multipliers.get(self.activity_level, 1.2)

    @property
    def daily_calorie_goal(self):
        tdee = self.tdee
        if self.goal == 'deficit':
            return tdee - 500  # -500 kcal para perder ~0.5kg por semana
        elif self.goal == 'superavit':
            return tdee + 300  # +300 kcal para ganar masa magra
        return tdee

    def __str__(self):
        return f"Perfil Biométrico: {self.user.username}"

    class Meta:
        verbose_name = 'Perfil Biométrico'
        verbose_name_plural = 'Perfiles Biométricos'


class LoginLog(models.Model):
    user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='login_logs',
        verbose_name='Usuario'
    )
    username_attempted = models.CharField(max_length=255, verbose_name='Usuario intentado')
    user_rut = models.CharField(max_length=50, null=True, blank=True, db_index=True, verbose_name='RUT Usuario')
    user_nombre = models.CharField(max_length=255, null=True, blank=True, db_index=True, verbose_name='Nombre Usuario')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='Direccion IP')
    is_success = models.BooleanField(default=False, verbose_name='Es exitoso')
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora', db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Registro de Login'
        verbose_name_plural = 'Registros de Login'

    def __str__(self):
        estado = "Exitoso" if self.is_success else "Fallido"
        nombre = self.user_nombre or self.username_attempted
        rut_str = f" ({self.user_rut})" if self.user_rut else ""
        return f"{nombre}{rut_str} - {estado} - {self.timestamp.strftime('%d/%m/%Y %H:%M')}"


class ActivityLog(models.Model):
    class ActionChoices(models.TextChoices):
        CREATE = 'CREATE', 'Creacion'
        UPDATE = 'UPDATE', 'Modificacion'
        DELETE = 'DELETE', 'Eliminacion'

    user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        verbose_name='Usuario'
    )
    user_rut = models.CharField(max_length=50, null=True, blank=True, db_index=True, verbose_name='RUT Usuario')
    user_nombre = models.CharField(max_length=255, null=True, blank=True, db_index=True, verbose_name='Nombre Usuario')
    action = models.CharField(max_length=10, choices=ActionChoices.choices, verbose_name='Accion')
    model_name = models.CharField(max_length=100, verbose_name='Modelo afectado')
    object_id = models.CharField(max_length=255, verbose_name='ID del Objeto', null=True, blank=True)
    object_repr = models.CharField(max_length=255, verbose_name='Representacion del Objeto')
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora', db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Registro de Actividad'
        verbose_name_plural = 'Registros de Actividad'

    def __str__(self):
        nombre = self.user_nombre or (self.user.username if self.user else "Sistema")
        return f"[{self.get_action_display()}] {self.model_name}: {self.object_repr} por {nombre}"


class PageVisitLog(models.Model):
    class ActionType(models.TextChoices):
        VISITA = 'VISITA', 'Visualización / Lectura'
        EXPORTACION = 'EXPORTACION', 'Exportación / Descarga'
        CREACION = 'CREACION', 'Creación'
        MODIFICACION = 'MODIFICACION', 'Modificación'
        ELIMINACION = 'ELIMINACION', 'Eliminación'
        AUTENTICACION = 'AUTENTICACION', 'Autenticación'

    user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='page_visit_logs',
        verbose_name='Usuario'
    )
    user_rut = models.CharField(max_length=50, null=True, blank=True, db_index=True, verbose_name='RUT Usuario')
    user_nombre = models.CharField(max_length=255, null=True, blank=True, db_index=True, verbose_name='Nombre Usuario')
    action_type = models.CharField(
        max_length=20, 
        choices=ActionType.choices, 
        default=ActionType.VISITA, 
        db_index=True, 
        verbose_name='Tipo de Acción'
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='Dirección IP')
    method = models.CharField(max_length=10, default='GET', verbose_name='Método HTTP')
    path = models.CharField(max_length=500, verbose_name='Ruta / URL')
    module = models.CharField(max_length=100, db_index=True, blank=True, verbose_name='Módulo')
    page_name = models.CharField(max_length=255, blank=True, verbose_name='Nombre de Página')
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora', db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Registro de Navegación'
        verbose_name_plural = 'Registros de Navegación'

    def __str__(self):
        nombre = self.user_nombre or (self.user.username if self.user else "Anónimo")
        return f"[{self.module} - {self.get_action_type_display()}] {self.page_name or self.path} - {nombre}"


class IPBloqueada(models.Model):
    ip_address = models.GenericIPAddressField(unique=True, verbose_name='Dirección IP')
    razon = models.CharField(max_length=500, verbose_name='Razón del bloqueo')
    intentos_fallidos = models.PositiveIntegerField(default=0, verbose_name='Intentos fallidos acumulados')
    bloqueada_en = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de bloqueo')
    expira_en = models.DateTimeField(null=True, blank=True, verbose_name='Expira en')
    es_permanente = models.BooleanField(default=False, verbose_name='Bloqueo permanente')
    activa = models.BooleanField(default=True, db_index=True, verbose_name='Activa')

    class Meta:
        ordering = ['-bloqueada_en']
        verbose_name = 'IP Bloqueada'
        verbose_name_plural = 'IPs Bloqueadas'

    def __str__(self):
        estado = "PERMANENTE" if self.es_permanente else f"hasta {self.expira_en}"
        return f"{self.ip_address} — {self.razon} ({estado})"


class UserSecurityProfile(models.Model):
    class NivelJerarquico(models.IntegerChoices):
        SUPERUSUARIO = 0, 'Superusuario Global (Root)'
        ADMIN_GERENCIAL = 1, 'Administrador Gerencial'
        JEFATURA = 2, 'Jefatura / Subadministrador'
        SUPERVISOR = 3, 'Supervisor / Coordinador'
        OPERATIVO = 4, 'Usuario Operativo / Colaborador'

    user = models.OneToOneField('auth.User', on_delete=models.CASCADE, related_name='security_profile')
    force_password_change = models.BooleanField(
        default=True, 
        verbose_name='Forzar cambio de contraseña',
        help_text='Si está activo, el usuario deberá cambiar su contraseña en el próximo inicio de sesión.'
    )
    bloqueado_hasta = models.DateTimeField(
        null=True, 
        blank=True, 
        verbose_name='Bloqueado hasta',
        help_text='Fecha y hora hasta la cual el acceso del usuario está bloqueado por intentos fallidos.'
    )
    intentos_fallidos = models.PositiveIntegerField(
        default=0, 
        verbose_name='Intentos fallidos acumulados'
    )
    usar_permisos_personalizados = models.BooleanField(
        default=False,
        verbose_name='Usar permisos personalizados',
        help_text='Si está activo, se aplican los permisos granulares específicos en lugar del rol estándar por grupo.'
    )
    permisos_personalizados = models.JSONField(
        default=dict,
        blank=True,
        verbose_name='Permisos granulares configurados',
        help_text='Diccionario de codenames de permisos asignados o revocados.'
    )
    nivel_jerarquico = models.PositiveSmallIntegerField(
        choices=NivelJerarquico.choices,
        default=NivelJerarquico.OPERATIVO,
        verbose_name='Nivel Jerárquico',
        db_index=True,
        help_text='Define la posición en el árbol y el techo de facultades delegables.'
    )
    administrador_padre = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='subordinados_seguridad',
        verbose_name='Administrador / Supervisor Asignado',
        help_text='Usuario de nivel jerárquico superior responsable o creador de este perfil.'
    )
    gerencia_asignada = models.ForeignKey(
        'dotacion.GerenciaArea',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='usuarios_seguridad',
        verbose_name='Gerencia / Área Asignada',
        help_text='Gerencia organizacional que delimita el alcance de la administración delegada.'
    )
    seccion_asignada = models.ForeignKey(
        'dotacion.Seccion',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='usuarios_seguridad',
        verbose_name='Sección Asignada',
        help_text='Sección específica de la gerencia que delimita la jefatura o supervisión.'
    )
    puede_crear_usuarios = models.BooleanField(
        default=False,
        verbose_name='Puede crear usuarios',
        help_text='Permite crear y delegar cuentas a usuarios con nivel jerárquico estrictamente inferior dentro de su gerencia.'
    )

    class Meta:
        verbose_name = 'Perfil de Seguridad de Usuario'
        verbose_name_plural = 'Perfiles de Seguridad de Usuarios'

    def __str__(self):
        return f"Seguridad de {self.user.username} (Nivel {self.get_nivel_jerarquico_display()})"

    @property
    def es_superusuario_global(self):
        return bool(self.user.is_superuser or self.nivel_jerarquico == self.NivelJerarquico.SUPERUSUARIO)

    def puede_administrar_a(self, target_user):
        """
        Determina si este usuario tiene jerarquía y competencia organizacional
        para administrar al usuario destino.
        """
        if self.es_superusuario_global:
            return True
        if not self.puede_crear_usuarios:
            return False
        
        target_profile = getattr(target_user, 'security_profile', None)
        if not target_profile:
            return False
        
        # Debe tener nivel estrictamente menor en rango (número mayor en jerarquía numérica)
        if target_profile.nivel_jerarquico <= self.nivel_jerarquico:
            return False
        
        # Si tiene gerencia asignada, el administrado debe pertenecer a la misma
        if self.gerencia_asignada_id:
            if target_profile.gerencia_asignada_id != self.gerencia_asignada_id:
                return False
        
        return True

    def puede_asignar_nivel(self, nivel):
        """
        Valida si este usuario puede otorgar el nivel especificado.
        """
        if self.es_superusuario_global:
            return True
        if not self.puede_crear_usuarios:
            return False
        try:
            nivel = int(nivel)
        except (ValueError, TypeError):
            return False
        return nivel > self.nivel_jerarquico

    def esta_bloqueado(self):
        from django.utils import timezone
        if self.bloqueado_hasta and self.bloqueado_hasta > timezone.now():
            return True
        return False

    def minutos_restantes_bloqueo(self):
        from django.utils import timezone
        import math
        if self.esta_bloqueado():
            delta = self.bloqueado_hasta - timezone.now()
            return max(1, math.ceil(delta.total_seconds() / 60))
        return 0


class Notificacion(models.Model):
    class Modulo(models.TextChoices):
        PROYECTOS = 'PROYECTOS', 'Proyectos'
        EVALUACIONES = 'EVALUACIONES', 'Evaluaciones'
        ASISTENCIA = 'ASISTENCIA', 'Asistencia'
        CASINO = 'CASINO', 'Casino'
        DOTACION = 'DOTACION', 'Dotación'
        RECLUTAMIENTO = 'RECLUTAMIENTO', 'Reclutamiento'
        SISTEMA = 'SISTEMA', 'Sistema'

    class Nivel(models.TextChoices):
        INFO = 'INFO', 'Información'
        EXITO = 'EXITO', 'Éxito'
        ALERTA = 'ALERTA', 'Alerta'
        PELIGRO = 'PELIGRO', 'Peligro'

    usuario_destino = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='notificaciones_recibidas',
        verbose_name='Usuario destino'
    )
    emisor = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificaciones_emitidas',
        verbose_name='Usuario emisor'
    )
    modulo = models.CharField(
        max_length=30,
        choices=Modulo.choices,
        default=Modulo.SISTEMA,
        verbose_name='Módulo de origen'
    )
    nivel = models.CharField(
        max_length=15,
        choices=Nivel.choices,
        default=Nivel.INFO,
        verbose_name='Nivel'
    )
    titulo = models.CharField(
        max_length=200,
        verbose_name='Título'
    )
    mensaje = models.TextField(
        verbose_name='Mensaje'
    )
    enlace = models.CharField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='Enlace de redirección'
    )
    leida = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name='Leída'
    )
    fecha_creacion = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name='Fecha de creación'
    )
    fecha_leida = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Fecha de lectura'
    )

    class Meta:
        verbose_name = 'Notificación'
        verbose_name_plural = 'Notificaciones'
        ordering = ['-fecha_creacion']
        indexes = [
            models.Index(fields=['usuario_destino', 'leida', '-fecha_creacion']),
        ]

    def __str__(self):
        return f"[{self.modulo}] {self.titulo} -> {self.usuario_destino.username}"

    def marcar_como_leida(self):
        if not self.leida:
            from django.utils import timezone
            self.leida = True
            self.fecha_leida = timezone.now()
            self.save(update_fields=['leida', 'fecha_leida'])


