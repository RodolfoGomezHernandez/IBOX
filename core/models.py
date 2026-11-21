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


class IntranetConfig(models.Model):
    site_name = models.CharField(max_length=120, default='Intranet Nimbus ERP')
    welcome_prefix = models.CharField(max_length=80, default='Bienvenido')
    hero_message = models.TextField(
        default=(
            'Portal corporativo para colaboradores de Nimbus ERP. Aqui convergen comunicados, '
            'recursos internos y accesos a herramientas operativas segun tu perfil.'
        )
    )
    hero_status_label = models.CharField(max_length=40, default='Fase activa')
    hero_status_text = models.CharField(max_length=160, default='Base funcional lista para toda la organizacion.')
    hero_background_image = models.ImageField(
        upload_to='intranet/hero/',
        null=True,
        blank=True,
        verbose_name='Imagen de fondo del hero',
        help_text='Imagen de fondo para el hero de la intranet.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.site_name

    class Meta:
        verbose_name = 'Configuracion de Intranet'
        verbose_name_plural = 'Configuracion de Intranet'


class IntranetAnnouncement(models.Model):
    class Category(models.TextChoices):
        COMUNICADO = 'COMUNICADO', 'Comunicado'
        NOTICIA = 'NOTICIA', 'Noticia'
        DESTACADO = 'DESTACADO', 'Destacado'

    class AudienceType(models.TextChoices):
        TODOS = 'TODOS', 'Todos (Público General)'
        SEGMENTADO = 'SEGMENTADO', 'Segmentado por perfil'

    category = models.CharField(max_length=20, choices=Category.choices, default=Category.COMUNICADO)
    title = models.TextField()
    summary = models.TextField()
    hero_image = models.ImageField(
        upload_to='intranet/news/%Y/%m/',
        max_length=500,
        blank=True,
        verbose_name='Imagen del carrusel',
        help_text='Recomendado: formato horizontal de 1600 x 900 px o similar.',
    )
    body = models.TextField(blank=True)
    cta_label = models.TextField(blank=True)
    cta_url = models.TextField(blank=True)
    pinned = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)

    # ── Segmentación de Audiencia (Público Objetivo) ──
    audience_type = models.CharField(
        max_length=20,
        choices=AudienceType.choices,
        default=AudienceType.TODOS,
        verbose_name='Público objetivo',
        help_text='Define si la noticia es visible para toda la organización o solo para perfiles específicos.',
    )
    audience_filters = models.JSONField(
        default=dict,
        blank=True,
        verbose_name='Filtros de audiencia',
        help_text='Estructura JSON con gerencias, secciones, cargos y colaboradores específicos autorizados.',
    )

    # ── Evaluación de Actividad (Opcional) ──
    evaluation_enabled = models.BooleanField(
        default=False,
        verbose_name='Habilitar evaluación de actividad',
        help_text='Si está activo, los lectores podrán responder una encuesta de evaluación sobre esta actividad.',
    )
    evaluation_questions = models.JSONField(
        default=list,
        blank=True,
        verbose_name='Preguntas de evaluación',
        help_text='Preguntas configuradas directamente para evaluar esta actividad (calificación, selección, sí/no, texto libre).',
    )
    evaluation_is_public = models.BooleanField(
        default=False,
        verbose_name='Evaluación pública',
        help_text='Si está activo, cualquier persona puede responder sin necesidad de iniciar sesión (ideal para links externos o QR). Si está inactivo, requiere autenticación.',
    )
    evaluation_title = models.CharField(
        max_length=200,
        blank=True,
        default='Evalúa esta actividad',
        verbose_name='Título / Llamado a la acción de la evaluación',
    )
    evaluation_deadline = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Fecha y hora límite de evaluación',
        help_text='Fecha hasta la cual se recibirán respuestas.',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    @property
    def is_evaluation_open(self):
        """Verifica si la evaluación está habilitada, tiene preguntas y se encuentra vigente."""
        if not self.evaluation_enabled or not self.evaluation_questions:
            return False
        if self.evaluation_deadline:
            from django.utils import timezone
            return timezone.now() <= self.evaluation_deadline
        return True

    @property
    def audience_summary_text(self):
        """Retorna un texto resumen de la audiencia asignada a la noticia."""
        if self.audience_type == self.AudienceType.TODOS:
            return 'Público General'
        filters = self.audience_filters if isinstance(self.audience_filters, dict) else {}
        parts = []
        gerencias = filters.get('gerencias') or []
        if gerencias:
            parts.append(f"{len(gerencias)} área{'s' if len(gerencias) > 1 else ''}")
        secciones = filters.get('secciones') or []
        if secciones:
            parts.append(f"{len(secciones)} sección{'es' if len(secciones) > 1 else ''}")
        cargos = filters.get('cargos') or []
        if cargos:
            parts.append(f"{len(cargos)} cargo{'s' if len(cargos) > 1 else ''}")
        personas = filters.get('personas') or []
        if personas:
            parts.append(f"{len(personas)} persona{'s' if len(personas) > 1 else ''}")
        if parts:
            return f"Segmentado ({', '.join(parts)})"
        return 'Segmentado (Sin filtros definidos)'

    class Meta:
        ordering = ['-published_at', '-created_at']
        verbose_name = 'Comunicado de Intranet'
        verbose_name_plural = 'Comunicados de Intranet'


class IntranetAnnouncementPhoto(models.Model):
    announcement = models.ForeignKey(
        IntranetAnnouncement,
        on_delete=models.CASCADE,
        related_name='album_images',
    )
    image = models.FileField(
        upload_to='intranet/news/%Y/%m/',
        max_length=500,
        verbose_name='Archivo de galería',
        help_text='Foto o video adicional visible al expandir la noticia.',
    )
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_video(self):
        if not self.image:
            return False
        nombre = self.image.name.lower()
        return nombre.endswith(('.mp4', '.webm', '.ogg', '.mov', '.m4v', '.avi', '.mkv'))

    def __str__(self):
        tipo = 'Video' if self.is_video else 'Foto'
        return f'{tipo}: {self.announcement.title}'

    class Meta:
        ordering = ['sort_order', 'created_at', 'id']
        verbose_name = 'Archivo de galería de noticia'
        verbose_name_plural = 'Archivos de galería de noticias'


class IntranetAnnouncementEvaluationSubmission(models.Model):
    announcement = models.ForeignKey(
        IntranetAnnouncement,
        on_delete=models.CASCADE,
        related_name='evaluation_submissions',
        verbose_name='Comunicado / Actividad',
    )
    user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='announcement_evaluation_submissions',
        verbose_name='Usuario evaluador',
    )
    colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='announcement_evaluation_submissions',
        verbose_name='Colaborador evaluador',
    )
    is_public = models.BooleanField(
        default=False,
        verbose_name='Respuesta pública / anónima',
    )
    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name='Dirección IP',
    )
    answers_payload = models.JSONField(
        default=dict,
        blank=True,
        verbose_name='Respuestas recopiladas',
    )
    completed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha y hora de respuesta',
    )

    def __str__(self):
        identificador = 'Público/Anónimo' if self.is_public or not self.user else self.user.username
        return f"{self.announcement.title} | {identificador} ({self.completed_at:%d/%m/%Y %H:%M})"

    class Meta:
        ordering = ['-completed_at']
        verbose_name = 'Respuesta de evaluación de actividad'
        verbose_name_plural = 'Respuestas de evaluación de actividades'
        constraints = [
            models.UniqueConstraint(
                fields=['announcement', 'user'],
                condition=models.Q(user__isnull=False),
                name='core_announcement_eval_unique_user',
            ),
        ]


class IntranetResource(models.Model):
    class Category(models.TextChoices):
        POLITICA = 'POLITICA', 'Politicas'
        BENEFICIO = 'BENEFICIO', 'Beneficios'
        ORGANIGRAMA = 'ORGANIGRAMA', 'Organigrama'
        FORMULARIO = 'FORMULARIO', 'Formularios'
        ENLACE = 'ENLACE', 'Enlaces utiles'

    category = models.CharField(max_length=20, choices=Category.choices, default=Category.ENLACE)
    title = models.CharField(max_length=160)
    description = models.TextField()
    url = models.CharField(max_length=255, blank=True)
    icon = models.CharField(max_length=40, default='fa-link')
    sort_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    open_in_new_tab = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['category', 'sort_order', 'title']
        verbose_name = 'Recurso de Intranet'
        verbose_name_plural = 'Recursos de Intranet'


class IntranetMinute(models.Model):
    meeting_date = models.DateField(verbose_name='Fecha de minuta')
    title = models.CharField(max_length=160)
    summary = models.TextField(blank=True)
    body = models.TextField(verbose_name='Detalle de la minuta', blank=True)
    menu_data = models.JSONField(default=dict, blank=True, verbose_name='Estructura de minuta del casino')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if self.title:
            self.title = clean_etl_text(self.title)
        if self.summary:
            self.summary = clean_etl_text(self.summary)
        if self.body:
            self.body = clean_etl_text(self.body)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.meeting_date:%d/%m/%Y} - {self.title}'

    @property
    def ensaladas(self):
        return self.menu_data.get('ensaladas', [])

    @property
    def sopa(self):
        return self.menu_data.get('sopa', [])

    @property
    def legumbres(self):
        return self.menu_data.get('legumbres', [])

    @property
    def tradicional(self):
        return self.menu_data.get('tradicional', [])

    @property
    def campestre(self):
        return self.menu_data.get('campestre', [])

    @property
    def hipocalorico(self):
        return self.menu_data.get('hipocalorico', [])

    @property
    def postres(self):
        return self.menu_data.get('postres', [])

    class Meta:
        ordering = ['-meeting_date', '-created_at']
        verbose_name = 'Minuta de Intranet'
        verbose_name_plural = 'Minutas de Intranet'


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


class EvaluationCampaign(models.Model):
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Campaña de evaluacion'
        verbose_name_plural = 'Campañas de evaluacion'


class EvaluationDimension(models.Model):
    campaign = models.ForeignKey(EvaluationCampaign, on_delete=models.CASCADE, related_name='dimensions')
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    weight_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    def __str__(self):
        return f'{self.campaign.title} - {self.name}'

    class Meta:
        verbose_name = 'Dimension de evaluacion'
        verbose_name_plural = 'Dimensiones de evaluacion'


class EvaluationSubDimension(models.Model):
    dimension = models.ForeignKey(EvaluationDimension, on_delete=models.CASCADE, related_name='sub_dimensions')
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    weight_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    def __str__(self):
        return f'{self.dimension.name} - {self.name}'

    class Meta:
        verbose_name = 'Sub-dimension de evaluacion'
        verbose_name_plural = 'Sub-dimensiones de evaluacion'


class EvaluationForm(models.Model):
    campaign = models.ForeignKey(
        EvaluationCampaign,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='evaluation_forms',
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    intro_message = models.TextField(blank=True)
    use_weighting = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='evaluation_forms_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['-updated_at', '-id']
        verbose_name = 'Formulario de evaluacion'
        verbose_name_plural = 'Formularios de evaluacion'


class EvaluationSection(models.Model):
    evaluation_form = models.ForeignKey(
        EvaluationForm,
        on_delete=models.CASCADE,
        related_name='sections',
    )
    dimension = models.ForeignKey(
        EvaluationDimension,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sections',
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    weight_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.evaluation_form.title} - {self.title}'

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'Seccion de evaluacion'
        verbose_name_plural = 'Secciones de evaluacion'


class EvaluationSectionItem(models.Model):
    section = models.ForeignKey(
        EvaluationSection,
        on_delete=models.CASCADE,
        related_name='items',
    )
    sub_dimension = models.ForeignKey(
        EvaluationSubDimension,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='items',
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    weight_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.section.title} - {self.title} ({self.weight_percentage}%)'

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'Item de seccion de evaluacion'
        verbose_name_plural = 'Items de seccion de evaluacion'


class EvaluationQuestion(models.Model):
    class QuestionType(models.TextChoices):
        CHOICE = 'CHOICE', 'Opcion multiple'
        TEXT = 'TEXT', 'Texto'
        RATING = 'RATING', 'Calificacion'
        DATE = 'DATE', 'Fecha'
        RANKING = 'RANKING', 'Ordenar'
        LIKERT = 'LIKERT', 'Likert'
        FILE_UPLOAD = 'FILE_UPLOAD', 'Carga de archivo'
        NPS = 'NPS', 'Net Promoter Score (NPS)'

    evaluation_form = models.ForeignKey(
        EvaluationForm,
        on_delete=models.CASCADE,
        related_name='questions',
    )
    section = models.ForeignKey(
        EvaluationSection,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='questions',
    )
    item = models.ForeignKey(
        EvaluationSectionItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='questions',
    )
    prompt = models.TextField()
    description = models.TextField(blank=True)
    weight_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    question_type = models.CharField(max_length=20, choices=QuestionType.choices, default=QuestionType.CHOICE)
    is_required = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.evaluation_form.title} - {self.get_question_type_display()}'

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'Pregunta de evaluacion'
        verbose_name_plural = 'Preguntas de evaluacion'


class EvaluationQuestionOption(models.Model):
    class OptionKind(models.TextChoices):
        OPTION = 'OPTION', 'Opcion'
        ROW = 'ROW', 'Fila'
        COLUMN = 'COLUMN', 'Columna'

    question = models.ForeignKey(
        EvaluationQuestion,
        on_delete=models.CASCADE,
        related_name='options',
    )
    kind = models.CharField(max_length=12, choices=OptionKind.choices, default=OptionKind.OPTION)
    label = models.CharField(max_length=500)
    sort_order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'{self.question_id} - {self.label}'

    class Meta:
        ordering = ['kind', 'sort_order', 'id']
        verbose_name = 'Opcion de pregunta'
        verbose_name_plural = 'Opciones de pregunta'


class EvaluationAssignmentConfig(models.Model):
    evaluation_form = models.OneToOneField(
        EvaluationForm,
        on_delete=models.CASCADE,
        related_name='assignment_config',
    )
    target_filters = models.JSONField(default=dict, blank=True)
    evaluator_filters = models.JSONField(default=dict, blank=True)
    restrict_visibility = models.BooleanField(default=False)
    visible_to_user_ids = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Asignacion manual | {self.evaluation_form.title}'

    class Meta:
        verbose_name = 'Configuracion de asignacion de evaluacion'
        verbose_name_plural = 'Configuraciones de asignacion de evaluacion'


class EvaluationCampaignAssignmentConfig(models.Model):
    campaign = models.OneToOneField(
        EvaluationCampaign,
        on_delete=models.CASCADE,
        related_name='assignment_config',
    )
    target_filters = models.JSONField(default=dict, blank=True)
    evaluator_filters = models.JSONField(default=dict, blank=True)
    restrict_visibility = models.BooleanField(default=False)
    visible_to_user_ids = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Asignacion de campaña | {self.campaign.title}'

    class Meta:
        verbose_name = 'Configuracion de asignacion de campaña'
        verbose_name_plural = 'Configuraciones de asignacion de campaña'


class EvaluationTaskSubmission(models.Model):
    evaluation_form = models.ForeignKey(
        EvaluationForm,
        on_delete=models.CASCADE,
        related_name='task_submissions',
    )
    evaluator_user = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='evaluation_task_submissions',
    )
    evaluated_colaborador = models.ForeignKey(
        'dotacion.Colaborador',
        on_delete=models.CASCADE,
        related_name='evaluation_task_submissions',
    )
    answers_payload = models.JSONField(default=dict, blank=True)
    completed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.evaluation_form.title} | {self.evaluator_user.username} -> {self.evaluated_colaborador_id}'

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['evaluation_form', 'evaluator_user', 'evaluated_colaborador'],
                name='core_eval_task_unique_submission',
            )
        ]
        verbose_name = 'Entrega de tarea de evaluacion'
        verbose_name_plural = 'Entregas de tareas de evaluacion'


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


