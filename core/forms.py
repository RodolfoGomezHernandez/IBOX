import os

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models as django_models, transaction

from .models import (
    CargaInformacion,
    EvaluationAssignmentConfig,
    EvaluationCampaign,
    EvaluationForm,
    EvaluationQuestion,
    EvaluationQuestionOption,
    EvaluationSection,
    EvaluationSectionItem,
    IntranetAnnouncement,
    IntranetAnnouncementPhoto,
    IntranetConfig,
    IntranetMinute,
    IntranetResource,
)

FORM_INPUT_CLASS = (
    'w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 '
    'text-sm text-slate-700 shadow-sm outline-none transition focus:border-cyan-500 focus:ring-2 focus:ring-cyan-200'
)
FORM_CHECKBOX_CLASS = 'h-4 w-4 rounded border-slate-300 text-cyan-600 focus:ring-cyan-500'
FORM_TEXTAREA_CLASS = (
    'w-full rounded-xl border border-slate-300 bg-white px-4 py-3 '
    'text-sm text-slate-700 shadow-sm outline-none transition focus:border-cyan-500 focus:ring-2 focus:ring-cyan-200'
)
FORM_MULTISELECT_CLASS = (
    'w-full min-h-[96px] max-h-44 rounded-xl border border-slate-300 bg-white px-3 py-2 '
    'text-sm text-slate-700 shadow-sm outline-none transition focus:border-cyan-500 focus:ring-2 focus:ring-cyan-200'
)

User = get_user_model()


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data if item]
        if not data:
            return []
        return [single_clean(data, initial)]


class CargaArchivoForm(forms.ModelForm):
    class Meta:
        model = CargaInformacion
        fields = ['tipo', 'archivo']
        widgets = {
            'tipo': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'archivo': forms.FileInput(attrs={'class': FORM_INPUT_CLASS}),
        }


class IntranetConfigForm(forms.ModelForm):
    class Meta:
        model = IntranetConfig
        fields = [
            'site_name',
            'welcome_prefix',
            'hero_message',
            'hero_status_label',
            'hero_status_text',
            'hero_background_image',
        ]
        labels = {
            'site_name': 'Nombre de la intranet',
            'welcome_prefix': 'Prefijo de bienvenida',
            'hero_message': 'Mensaje principal',
            'hero_status_label': 'Etiqueta de estado',
            'hero_status_text': 'Texto de estado',
            'hero_background_image': 'Imagen de fondo del hero',
        }
        widgets = {
            'site_name': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'welcome_prefix': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'hero_message': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 4}),
            'hero_status_label': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'hero_status_text': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'hero_background_image': forms.ClearableFileInput(attrs={'class': FORM_INPUT_CLASS, 'accept': 'image/*'}),
        }


class IntranetAnnouncementForm(forms.ModelForm):
    gallery_images = MultipleFileField(
        required=False,
        label='Galería multimedia (fotos y videos)',
        widget=MultipleFileInput(attrs={'class': FORM_INPUT_CLASS, 'accept': 'image/*,video/*', 'multiple': True}),
        help_text='Puedes subir varias fotos o videos adicionales (MP4, WebM, MOV, etc.). La imagen principal seguirá siendo la cabecera del carrusel.',
    )
    remove_gallery_image_ids = forms.MultipleChoiceField(
        required=False,
        label='Eliminar elementos de la galería',
        widget=forms.CheckboxSelectMultiple,
    )
    published_at = forms.DateTimeField(
        required=False,
        label='Fecha de publicación',
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S'],
        widget=forms.DateTimeInput(attrs={'class': FORM_INPUT_CLASS, 'type': 'datetime-local'}),
    )

    # ── Segmentación de Audiencia ──
    audience_gerencias = forms.MultipleChoiceField(
        required=False,
        label='Áreas / Gerencias',
        widget=forms.CheckboxSelectMultiple,
    )
    audience_secciones = forms.MultipleChoiceField(
        required=False,
        label='Secciones',
        widget=forms.CheckboxSelectMultiple,
    )
    audience_cargos = forms.MultipleChoiceField(
        required=False,
        label='Cargos',
        widget=forms.CheckboxSelectMultiple,
    )
    audience_personas = forms.MultipleChoiceField(
        required=False,
        label='Personas específicas',
        widget=forms.CheckboxSelectMultiple,
    )

    # ── Evaluación de Actividad ──
    evaluation_questions = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )
    evaluation_deadline = forms.DateTimeField(
        required=False,
        label='Fecha y hora límite de evaluación',
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S'],
        widget=forms.DateTimeInput(attrs={'class': FORM_INPUT_CLASS, 'type': 'datetime-local'}),
    )

    class Meta:
        model = IntranetAnnouncement
        fields = [
            'category',
            'title',
            'summary',
            'hero_image',
            'gallery_images',
            'body',
            'cta_label',
            'cta_url',
            'pinned',
            'is_published',
            'published_at',
            'remove_gallery_image_ids',
            # Audiencia
            'audience_type',
            'audience_gerencias',
            'audience_secciones',
            'audience_cargos',
            'audience_personas',
            # Evaluación propia de la actividad
            'evaluation_enabled',
            'evaluation_questions',
            'evaluation_is_public',
            'evaluation_title',
            'evaluation_deadline',
        ]
        labels = {
            'category': 'Categoría',
            'title': 'Título',
            'summary': 'Resumen',
            'hero_image': 'Imagen de cabecera',
            'body': 'Contenido',
            'cta_label': 'Texto del botón',
            'cta_url': 'Enlace del botón',
            'pinned': 'Fijar comunicado',
            'is_published': 'Publicar',
            'audience_type': 'Público objetivo',
            'evaluation_enabled': 'Habilitar evaluación / encuesta para esta actividad',
            'evaluation_is_public': 'Evaluación pública (abierta sin requerir inicio de sesión / ideal para QR)',
            'evaluation_title': 'Texto del botón de evaluación',
        }
        widgets = {
            'category': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'summary': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'hero_image': forms.ClearableFileInput(attrs={'class': FORM_INPUT_CLASS, 'accept': 'image/*'}),
            'body': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 8}),
            'cta_label': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'cta_url': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'pinned': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'is_published': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'audience_type': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'evaluation_enabled': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'evaluation_is_public': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'evaluation_title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS, 'placeholder': 'Ej: Evalúa esta actividad'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.gallery_photo_choices = []
        instance = self.instance if getattr(self.instance, 'pk', None) else None
        if instance:
            existing_photos = list(instance.album_images.all())
            self.gallery_photo_choices = [
                {
                    'id': str(photo.pk),
                    'url': photo.image.url,
                    'name': os.path.basename(photo.image.name),
                    'is_video': photo.is_video,
                }
                for photo in existing_photos
            ]
            if existing_photos:
                self.fields['remove_gallery_image_ids'].choices = [
                    (str(photo.pk), os.path.basename(photo.image.name)) for photo in existing_photos
                ]
            else:
                self.fields.pop('remove_gallery_image_ids')
        else:
            self.fields.pop('remove_gallery_image_ids')

        # Cargar opciones de segmentación desde la dotación vigente
        from core.audience_utils import build_audience_choice_map
        choice_map = build_audience_choice_map()
        self.fields['audience_gerencias'].choices = choice_map['gerencias']
        self.fields['audience_secciones'].choices = choice_map['secciones']
        self.fields['audience_cargos'].choices = choice_map['cargos']
        self.fields['audience_personas'].choices = choice_map['personas']

        # Inicializar filtros de audiencia si ya existen
        if instance and instance.pk and isinstance(instance.audience_filters, dict):
            self.initial['audience_gerencias'] = instance.audience_filters.get('gerencias', [])
            self.initial['audience_secciones'] = instance.audience_filters.get('secciones', [])
            self.initial['audience_cargos'] = instance.audience_filters.get('cargos', [])
            self.initial['audience_personas'] = instance.audience_filters.get('personas', [])

        if instance and instance.pk:
            import json
            self.initial['evaluation_questions'] = json.dumps(instance.evaluation_questions or [])

    def clean_evaluation_questions(self):
        data = self.cleaned_data.get('evaluation_questions')
        if not data:
            return []
        if isinstance(data, list):
            return data
        import json
        try:
            parsed = json.loads(data)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    def clean(self):
        cleaned_data = super().clean()
        evaluation_enabled = cleaned_data.get('evaluation_enabled')
        questions = cleaned_data.get('evaluation_questions') or []
        if evaluation_enabled and not questions:
            # Si se activa evaluación pero no se configuraron preguntas, asignar plantilla estándar de satisfacción
            cleaned_data['evaluation_questions'] = [
                {
                    'id': 'q1',
                    'prompt': '¿Cómo calificarías esta actividad en general?',
                    'type': 'RATING',
                    'is_required': True,
                    'options': [],
                },
                {
                    'id': 'q2',
                    'prompt': '¿Qué te pareció la organización y el contenido presentado?',
                    'type': 'CHOICE',
                    'is_required': True,
                    'options': ['Excelente', 'Muy Buena', 'Buena', 'Regular', 'Mala'],
                },
                {
                    'id': 'q3',
                    'prompt': '¿Recomendarías esta actividad a un compañero?',
                    'type': 'YES_NO',
                    'is_required': True,
                    'options': ['Sí', 'No'],
                },
                {
                    'id': 'q4',
                    'prompt': 'Comentarios, sugerencias o aspectos a mejorar',
                    'type': 'TEXT',
                    'is_required': False,
                    'options': [],
                },
            ]
        return cleaned_data

    def clean_gallery_images(self):
        archivos = self.cleaned_data.get('gallery_images') or []
        extensiones_permitidas = {
            # Imágenes
            '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg',
            # Videos
            '.mp4', '.webm', '.ogg', '.mov', '.m4v', '.avi', '.mkv',
        }
        tamano_maximo = 104857600  # 100 MB
        for f in archivos:
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in extensiones_permitidas:
                raise forms.ValidationError(
                    f"El archivo '{f.name}' no tiene un formato permitido. Suba imágenes (JPG, PNG, GIF, WEBP) o videos (MP4, WEBM, MOV, etc.)."
                )
            if f.size > tamano_maximo:
                raise forms.ValidationError(
                    f"El archivo '{f.name}' supera el límite máximo permitido de 100 MB."
                )
        return archivos

    def save_gallery_images(self, announcement):
        remove_field = self.cleaned_data.get('remove_gallery_image_ids') or []
        if remove_field:
            announcement.album_images.filter(pk__in=remove_field).delete()

        existing_count = announcement.album_images.count()
        for index, image in enumerate(self.cleaned_data.get('gallery_images') or []):
            IntranetAnnouncementPhoto.objects.create(
                announcement=announcement,
                image=image,
                sort_order=existing_count + index,
            )

    def save(self, commit=True):
        announcement = super().save(commit=False)
        if announcement.audience_type == IntranetAnnouncement.AudienceType.SEGMENTADO:
            announcement.audience_filters = {
                'gerencias': self.cleaned_data.get('audience_gerencias') or [],
                'secciones': self.cleaned_data.get('audience_secciones') or [],
                'cargos': self.cleaned_data.get('audience_cargos') or [],
                'personas': self.cleaned_data.get('audience_personas') or [],
            }
        else:
            announcement.audience_filters = {}

        announcement.evaluation_questions = self.cleaned_data.get('evaluation_questions') or []

        if commit:
            announcement.save()
            self.save_m2m()
        return announcement


class IntranetResourceForm(forms.ModelForm):
    class Meta:
        model = IntranetResource
        fields = [
            'category',
            'title',
            'description',
            'url',
            'icon',
            'sort_order',
            'is_published',
            'open_in_new_tab',
        ]
        labels = {
            'category': 'Categoria',
            'title': 'Titulo',
            'description': 'Descripcion',
            'url': 'Enlace',
            'icon': 'Icono',
            'sort_order': 'Orden',
            'is_published': 'Publicar',
            'open_in_new_tab': 'Abrir en una nueva pestana',
        }
        widgets = {
            'category': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 4}),
            'url': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'icon': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'sort_order': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0}),
            'is_published': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'open_in_new_tab': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
        }


class IntranetMinuteForm(forms.ModelForm):
    class Meta:
        model = IntranetMinute
        fields = ['meeting_date', 'title', 'summary', 'body', 'is_published']
        labels = {
            'meeting_date': 'Fecha de la minuta',
            'title': 'Titulo',
            'summary': 'Resumen',
            'body': 'Detalle',
            'is_published': 'Publicar',
        }
        widgets = {
            'meeting_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': FORM_INPUT_CLASS, 'type': 'date'}),
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'summary': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'body': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 8}),
            'is_published': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
        }


class UserProfileUpdateForm(forms.Form):
    first_name = forms.CharField(
        required=False,
        max_length=150,
        label='Nombre',
        widget=forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=150,
        label='Apellido',
        widget=forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
    )
    email = forms.EmailField(
        required=True,
        max_length=254,
        label='Correo',
        widget=forms.EmailInput(attrs={'class': FORM_INPUT_CLASS}),
    )
    telefono = forms.CharField(
        required=False,
        max_length=50,
        label='Telefono',
        widget=forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
    )

    def __init__(self, *args, user=None, colaborador=None, **kwargs):
        self.user = user
        self.colaborador = colaborador
        super().__init__(*args, **kwargs)

        if self.user and not self.is_bound:
            self.initial.setdefault('first_name', self.user.first_name)
            self.initial.setdefault('last_name', self.user.last_name)
            self.initial.setdefault('email', self.user.email or self.user.username)
        if self.colaborador and not self.is_bound:
            self.initial.setdefault('telefono', self.colaborador.telefono or '')
            if not self.initial.get('email'):
                self.initial['email'] = self.colaborador.email or ''

    def clean_email(self):
        email = str(self.cleaned_data.get('email') or '').strip().lower()
        if not email:
            raise ValidationError('Debes ingresar un correo valido.')
        if not self.user:
            return email
        conflict_exists = User.objects.exclude(pk=self.user.pk).filter(
            django_models.Q(username__iexact=email) | django_models.Q(email__iexact=email)
        ).exists()
        if conflict_exists:
            raise ValidationError('Este correo ya esta en uso por otra cuenta.')
        return email

    def save(self):
        if not self.user:
            raise ValueError('Se requiere un usuario para actualizar el perfil.')

        email = self.cleaned_data['email']
        self.user.first_name = self.cleaned_data.get('first_name', '').strip()
        self.user.last_name = self.cleaned_data.get('last_name', '').strip()
        self.user.email = email
        self.user.save(update_fields=['first_name', 'last_name', 'email'])

        if self.colaborador:
            self.colaborador.email = email
            self.colaborador.telefono = self.cleaned_data.get('telefono', '').strip() or None
            self.colaborador.save(update_fields=['email', 'telefono', 'updated_at'])

        return self.user


def _parse_lines(raw_value):
    return [line.strip() for line in (raw_value or '').splitlines() if line.strip()]


def _parse_score_pairs(raw_value):
    pairs = {}
    errors = []
    for line in _parse_lines(raw_value):
        if '|' not in line:
            errors.append(f'Formato invalido "{line}". Usa "Etiqueta|Valor".')
            continue
        label, raw_score = line.split('|', 1)
        label = label.strip()
        raw_score = raw_score.strip().replace(',', '.')
        if not label:
            errors.append('Cada configuracion de puntaje debe incluir una etiqueta antes del "|".')
            continue
        try:
            score_value = float(raw_score)
        except (TypeError, ValueError):
            errors.append(f'El valor "{raw_score}" para "{label}" no es numerico.')
            continue
        pairs[label] = score_value
    return pairs, errors


def _can_parse_numeric_labels(labels):
    for label in labels:
        raw_value = str(label or '').strip().replace(',', '.')
        if not raw_value:
            return False
        try:
            float(raw_value)
        except (TypeError, ValueError):
            return False
    return bool(labels)


def _validate_max_length_list(values, max_length, field_label):
    for value in values:
        normalized_value = str(value or '').strip()
        if normalized_value and len(normalized_value) > max_length:
            raise ValidationError(
                f'{field_label} no puede superar {max_length} caracteres: "{normalized_value[:60]}...".'
            )


class EvaluationCampaignForm(forms.ModelForm):
    class Meta:
        model = EvaluationCampaign
        fields = ['title', 'description', 'start_date', 'end_date', 'is_active']
        labels = {
            'title': 'Titulo de la campaÃ±a',
            'description': 'Descripcion',
            'start_date': 'Fecha de inicio (opcional)',
            'end_date': 'Fecha de fin (opcional)',
            'is_active': 'Activa',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS, 'placeholder': 'Ej: Evaluacion de DesempeÃ±o 2026'}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'start_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': FORM_INPUT_CLASS, 'type': 'date'}),
            'end_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': FORM_INPUT_CLASS, 'type': 'date'}),
            'is_active': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
        }


class EvaluationFormConfigForm(forms.ModelForm):
    class Meta:
        model = EvaluationForm
        fields = ['title', 'description', 'intro_message', 'use_weighting', 'is_published']
        labels = {
            'title': 'Titulo de la evaluacion',
            'description': 'Descripcion',
            'intro_message': 'Mensaje de inicio',
            'use_weighting': 'Evaluar con ponderacion',
            'is_published': 'Publicado',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS, 'placeholder': 'Ej: Evaluacion semestral 2026'}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'intro_message': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 4}),
            'use_weighting': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'is_published': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
        }


class EvaluationAssignmentConfigForm(forms.Form):
    restrict_visibility = forms.BooleanField(
        required=False,
        label='Activar privacidad del formulario',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    visibility_allowed_users = forms.MultipleChoiceField(
        required=False,
        label='Cuentas con acceso adicional',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    target_use_advanced_filters = forms.BooleanField(
        required=False,
        label='Usar configuracion avanzada para definir evaluados',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    target_gerencias = forms.MultipleChoiceField(
        required=False,
        label='Gerencias',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    target_secciones = forms.MultipleChoiceField(
        required=False,
        label='Secciones',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    target_cargos = forms.MultipleChoiceField(
        required=False,
        label='Cargos',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    target_personas = forms.MultipleChoiceField(
        required=False,
        label='Personas',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )

    evaluator_gerencias = forms.MultipleChoiceField(
        required=False,
        label='Gerencias',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    evaluator_secciones = forms.MultipleChoiceField(
        required=False,
        label='Secciones',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    evaluator_cargos = forms.MultipleChoiceField(
        required=False,
        label='Cargos',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    evaluator_personas = forms.MultipleChoiceField(
        required=False,
        label='Personas',
        choices=[],
        widget=forms.SelectMultiple(attrs={'class': FORM_MULTISELECT_CLASS}),
    )
    evaluator_include_planta = forms.BooleanField(
        required=False,
        label='Incluir personal de planta',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    evaluator_include_obra_faena = forms.BooleanField(
        required=False,
        label='Incluir obra/faena',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    evaluator_include_rol_privado = forms.BooleanField(
        required=False,
        label='Incluir rol privado',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )

    def __init__(self, *args, choice_map=None, initial_config=None, **kwargs):
        super().__init__(*args, **kwargs)

        choice_map = choice_map or {}
        self.fields['target_gerencias'].choices = choice_map.get('gerencias', [])
        self.fields['target_secciones'].choices = choice_map.get('secciones', [])
        self.fields['target_cargos'].choices = choice_map.get('cargos', [])
        self.fields['target_personas'].choices = choice_map.get('personas', [])
        self.fields['evaluator_gerencias'].choices = choice_map.get('gerencias', [])
        self.fields['evaluator_secciones'].choices = choice_map.get('secciones', [])
        self.fields['evaluator_cargos'].choices = choice_map.get('cargos', [])
        self.fields['evaluator_personas'].choices = choice_map.get('personas', [])
        self.fields['visibility_allowed_users'].choices = choice_map.get('accounts', [])

        initial_config = initial_config or {}
        target_filters = initial_config.get('target_filters') or {}
        evaluator_filters = initial_config.get('evaluator_filters') or {}
        restrict_visibility = bool(initial_config.get('restrict_visibility'))
        visible_to_user_ids = [
            str(value)
            for value in (initial_config.get('visible_to_user_ids') or [])
            if str(value or '').strip().isdigit()
        ]
        target_mode = str(target_filters.get('mode') or '').strip().lower()
        has_target_manual_values = any(
            bool(target_filters.get(key))
            for key in (
                'gerencias',
                'secciones',
                'cargos',
                'personas',
            )
        )
        use_advanced_filters = target_mode in {'manual', 'manual_filters'} or (
            not target_mode and has_target_manual_values
        )

        self.initial.update(
            {
                'restrict_visibility': restrict_visibility,
                'visibility_allowed_users': visible_to_user_ids,
                'target_use_advanced_filters': use_advanced_filters,
                'target_gerencias': target_filters.get('gerencias') or [],
                'target_secciones': target_filters.get('secciones') or [],
                'target_cargos': target_filters.get('cargos') or [],
                'target_personas': target_filters.get('personas') or [],
                'evaluator_gerencias': evaluator_filters.get('gerencias') or [],
                'evaluator_secciones': evaluator_filters.get('secciones') or [],
                'evaluator_cargos': evaluator_filters.get('cargos') or [],
                'evaluator_personas': evaluator_filters.get('personas') or [],
                'evaluator_include_planta': (
                    True if 'include_planta' not in evaluator_filters else bool(evaluator_filters.get('include_planta'))
                ),
                'evaluator_include_obra_faena': (
                    True
                    if 'include_obra_faena' not in evaluator_filters
                    else bool(evaluator_filters.get('include_obra_faena'))
                ),
                'evaluator_include_rol_privado': (
                    True
                    if 'include_rol_privado' not in evaluator_filters
                    else bool(evaluator_filters.get('include_rol_privado'))
                ),
            }
        )

    @staticmethod
    def _clean_text_list(values):
        cleaned_values = []
        seen_values = set()
        for raw_value in values or []:
            value = str(raw_value or '').strip()
            if not value or value in seen_values:
                continue
            seen_values.add(value)
            cleaned_values.append(value)
        return cleaned_values

    @staticmethod
    def _clean_int_list(values):
        cleaned_values = []
        seen_values = set()
        for raw_value in values or []:
            value = str(raw_value or '').strip()
            if not value:
                continue
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                continue
            if parsed <= 0 or parsed in seen_values:
                continue
            seen_values.add(parsed)
            cleaned_values.append(parsed)
        return cleaned_values

    def clean(self):
        cleaned_data = super().clean()
        evaluator_has_selection = any(
            bool(cleaned_data.get(field_name))
            for field_name in (
                'evaluator_gerencias',
                'evaluator_secciones',
                'evaluator_cargos',
                'evaluator_personas',
            )
        )
        if not evaluator_has_selection:
            raise ValidationError(
                'Debes seleccionar al menos un evaluador (persona, cargo, seccion o gerencia).'
            )
        return cleaned_data

    def build_target_filters(self):
        mode = 'manual_filters' if self.cleaned_data.get('target_use_advanced_filters') else 'hierarchy_auto'
        return {
            'mode': mode,
            'gerencias': self._clean_text_list(self.cleaned_data.get('target_gerencias')),
            'secciones': self._clean_text_list(self.cleaned_data.get('target_secciones')),
            'cargos': self._clean_text_list(self.cleaned_data.get('target_cargos')),
            'personas': self._clean_text_list(self.cleaned_data.get('target_personas')),
        }

    def build_evaluator_filters(self):
        return {
            'include_planta': bool(self.cleaned_data.get('evaluator_include_planta')),
            'include_obra_faena': bool(self.cleaned_data.get('evaluator_include_obra_faena')),
            'include_rol_privado': bool(self.cleaned_data.get('evaluator_include_rol_privado')),
            'gerencias': self._clean_text_list(self.cleaned_data.get('evaluator_gerencias')),
            'secciones': self._clean_text_list(self.cleaned_data.get('evaluator_secciones')),
            'cargos': self._clean_text_list(self.cleaned_data.get('evaluator_cargos')),
            'personas': self._clean_text_list(self.cleaned_data.get('evaluator_personas')),
        }

    def save(self, config):
        if not isinstance(config, EvaluationAssignmentConfig):
            raise ValueError('Se requiere una configuracion de asignacion valida.')
        config.target_filters = self.build_target_filters()
        config.evaluator_filters = self.build_evaluator_filters()
        config.restrict_visibility = bool(self.cleaned_data.get('restrict_visibility'))
        config.visible_to_user_ids = self._clean_int_list(self.cleaned_data.get('visibility_allowed_users'))
        config.save()
        return config


class EvaluationSectionForm(forms.ModelForm):
    class Meta:
        model = EvaluationSection
        fields = ['title', 'description', 'dimension', 'weight_percentage', 'sort_order']
        labels = {
            'title': 'Titulo de la seccion',
            'description': 'Descripcion',
            'dimension': 'Dimension',
            'weight_percentage': 'Ponderacion (%)',
            'sort_order': 'Orden',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'dimension': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'weight_percentage': forms.NumberInput(
                attrs={'class': FORM_INPUT_CLASS, 'min': 0, 'max': 100, 'step': '0.01'}
            ),
            'sort_order': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0}),
        }

    def __init__(self, *args, evaluation_form=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sort_order'].required = False
        self.fields['weight_percentage'].required = False
        self.fields['weight_percentage'].localize = False
        self.fields['weight_percentage'].widget.is_localized = False
        if evaluation_form and evaluation_form.campaign:
            self.fields['dimension'].queryset = evaluation_form.campaign.dimensions.all()
        else:
            self.fields['dimension'].queryset = EvaluationDimension.objects.none()

    def clean_weight_percentage(self):
        value = self.cleaned_data.get('weight_percentage')
        if value is None:
            return 0
        if value < 0 or value > 100:
            raise ValidationError('La ponderacion debe estar entre 0 y 100.')
        return value

    def save(self, commit=True):
        section = super().save(commit=False)
        if section.sort_order is None and section.evaluation_form_id:
            max_sort_order = (
                EvaluationSection.objects.filter(evaluation_form=section.evaluation_form)
                .aggregate(max_sort_order=django_models.Max('sort_order'))
                .get('max_sort_order')
            )
            section.sort_order = (max_sort_order or 0) + 1

        if commit:
            section.save()
        return section


class EvaluationSectionItemForm(forms.ModelForm):
    class Meta:
        model = EvaluationSectionItem
        fields = ['title', 'sub_dimension', 'weight_percentage', 'sort_order']
        labels = {
            'title': 'Nombre del item',
            'sub_dimension': 'Sub-dimension',
            'weight_percentage': 'Ponderacion (%)',
            'sort_order': 'Orden',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'sub_dimension': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'weight_percentage': forms.NumberInput(
                attrs={
                    'class': FORM_INPUT_CLASS,
                    'min': 0,
                    'max': 100,
                    'step': '0.01',
                }
            ),
            'sort_order': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0}),
        }

    def __init__(self, *args, section=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sort_order'].required = False
        self.fields['weight_percentage'].required = False
        self.fields['weight_percentage'].localize = False
        self.fields['weight_percentage'].widget.is_localized = False
        
        if section and section.dimension:
            self.fields['sub_dimension'].queryset = section.dimension.sub_dimensions.all()
        elif section and section.evaluation_form and section.evaluation_form.campaign:
            # If the section doesn't have a dimension selected yet, maybe allow all sub-dimensions for the campaign?
            # Or just none. We'll allow all sub-dimensions of the campaign's dimensions.
            from .models import EvaluationSubDimension
            self.fields['sub_dimension'].queryset = EvaluationSubDimension.objects.filter(dimension__campaign=section.evaluation_form.campaign)
        else:
            from .models import EvaluationSubDimension
            self.fields['sub_dimension'].queryset = EvaluationSubDimension.objects.none()

    def clean_weight_percentage(self):
        value = self.cleaned_data.get('weight_percentage')
        if value is None:
            return 0
        if value < 0 or value > 100:
            raise ValidationError('La ponderacion debe estar entre 0 y 100.')
        return value

    def save(self, commit=True):
        item = super().save(commit=False)
        item.description = ''
        if item.sort_order is None and item.section_id:
            max_sort_order = (
                EvaluationSectionItem.objects.filter(section=item.section)
                .aggregate(max_sort_order=django_models.Max('sort_order'))
                .get('max_sort_order')
            )
            item.sort_order = (max_sort_order if max_sort_order is not None else -1) + 1

        if commit:
            item.save()
        return item


class EvaluationQuestionForm(forms.ModelForm):
    class RatingShape(django_models.TextChoices):
        STARS = 'stars', 'Estrellas'
        NUMBERS = 'numbers', 'Numeros'

    class ChoiceScoreMode(django_models.TextChoices):
        # El modo SUMA se elimino: sumaba los puntajes de todas las opciones
        # marcadas contra el techo de una sola, produciendo cumplimientos sobre
        # 100%. Cualquier valor 'sum' que quede en settings cae en AVERAGE.
        AVERAGE = 'average', 'Promedio'
        MAX = 'max', 'Maximo'

    ALLOWED_QUESTION_TYPES = (
        EvaluationQuestion.QuestionType.RATING,
        EvaluationQuestion.QuestionType.CHOICE,
        EvaluationQuestion.QuestionType.LIKERT,
        EvaluationQuestion.QuestionType.TEXT,
    )

    options_text = forms.CharField(
        required=False,
        label='Opciones (una por linea)',
        help_text='Para Opcion multiple y Ordenar.',
        widget=forms.Textarea(
            attrs={
                'class': FORM_TEXTAREA_CLASS,
                'rows': 4,
                'placeholder': 'Siempre\nCasi siempre\nA veces\nNunca',
                'data-list-source': 'true',
            }
        ),
    )
    allow_multiple = forms.BooleanField(
        required=False,
        label='Permite multiples respuestas (Opcion multiple)',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    text_multiline = forms.BooleanField(
        required=False,
        label='Respuesta larga (Text)',
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    rating_shape = forms.ChoiceField(
        required=False,
        label='Estilo de rating',
        choices=RatingShape.choices,
        widget=forms.Select(attrs={'class': FORM_INPUT_CLASS}),
    )
    rating_max = forms.IntegerField(
        required=False,
        min_value=2,
        max_value=10,
        label='Valor maximo de rating',
        initial=5,
        widget=forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 2, 'max': 10}),
    )
    likert_rows = forms.CharField(
        required=False,
        label='Likert - afirmaciones (una por linea)',
        widget=forms.Textarea(
            attrs={
                'class': f'{FORM_TEXTAREA_CLASS} min-h-[150px] leading-6',
                'rows': 6,
                'data-likert-source': 'true',
            }
        ),
    )
    likert_columns = forms.CharField(
        required=False,
        label='Likert - escala (una por linea)',
        widget=forms.Textarea(
            attrs={
                'class': f'{FORM_TEXTAREA_CLASS} min-h-[150px] leading-6',
                'rows': 6,
                'placeholder': 'Muy en desacuerdo\nEn desacuerdo\nNeutral\nDe acuerdo\nMuy de acuerdo',
                'data-likert-source': 'true',
            }
        ),
    )
    file_types = forms.CharField(
        required=False,
        label='File upload - tipos permitidos',
        help_text='Separados por coma. Ej: pdf,docx,xlsx',
        widget=forms.TextInput(
            attrs={
                'class': FORM_INPUT_CLASS,
                'placeholder': 'pdf,docx,xlsx',
                'data-list-source': 'true',
            }
        ),
    )
    file_max_files = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=10,
        label='File upload - maximo de archivos',
        initial=1,
        widget=forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 1, 'max': 10}),
    )
    use_in_score = forms.BooleanField(
        required=False,
        label='Incluir esta pregunta en KPI calculable',
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
    )
    expected_value = forms.DecimalField(
        required=False,
        min_value=0,
        max_value=100,
        decimal_places=2,
        max_digits=5,
        label='Resultado esperado (%)',
        widget=forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0, 'max': 100, 'step': '0.01'}),
        help_text='Meta esperada en escala 0 a 100 para comparar cumplimiento.',
    )
    choice_score_mode = forms.ChoiceField(
        required=False,
        label='Opciones multiples - modo de calculo',
        choices=ChoiceScoreMode.choices,
        initial=ChoiceScoreMode.AVERAGE,
        widget=forms.Select(attrs={'class': FORM_INPUT_CLASS}),
    )
    option_scores_text = forms.CharField(
        required=False,
        label='Puntajes por opcion',
        help_text='Una por linea con formato Etiqueta|Valor. Ej: Siempre|5',
        widget=forms.Textarea(
            attrs={
                'class': FORM_TEXTAREA_CLASS,
                'rows': 4,
                'placeholder': 'Siempre|5\nCasi siempre|4\nA veces|2\nNunca|1',
            }
        ),
    )
    likert_column_scores_text = forms.CharField(
        required=False,
        label='Puntajes de escala Likert',
        help_text='Una por linea con formato Etiqueta|Valor. Ej: Muy de acuerdo|5',
        widget=forms.Textarea(
            attrs={
                'class': FORM_TEXTAREA_CLASS,
                'rows': 4,
                'placeholder': 'Muy en desacuerdo|1\nEn desacuerdo|2\nNeutral|3\nDe acuerdo|4\nMuy de acuerdo|5',
            }
        ),
    )

    class Meta:
        model = EvaluationQuestion
        fields = [
            'question_type',
            'prompt',
            'weight_percentage',
            'is_required',
            'sort_order',
        ]
        labels = {
            'question_type': 'Tipo de pregunta',
            'prompt': 'Pregunta',
            'weight_percentage': 'Ponderacion (%)',
            'is_required': 'Obligatoria',
            'sort_order': 'Orden',
        }
        widgets = {
            'question_type': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'prompt': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'weight_percentage': forms.NumberInput(
                attrs={'class': FORM_INPUT_CLASS, 'min': 0, 'max': 100, 'step': '0.01'}
            ),
            'is_required': forms.CheckboxInput(attrs={'class': FORM_CHECKBOX_CLASS}),
            'sort_order': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0}),
        }

    def __init__(self, *args, evaluation_form=None, section=None, item=None, **kwargs):
        self.evaluation_form = evaluation_form
        self.section = section
        self.item = item
        super().__init__(*args, **kwargs)

        original_type_choices = list(self.fields['question_type'].choices)
        label_by_type = {value: label for value, label in original_type_choices}
        filtered_type_choices = [
            (question_type, label_by_type[question_type])
            for question_type in self.ALLOWED_QUESTION_TYPES
            if question_type in label_by_type
        ]
        current_type = getattr(self.instance, 'question_type', None)
        if current_type and current_type not in self.ALLOWED_QUESTION_TYPES and current_type in label_by_type:
            filtered_type_choices.append((current_type, label_by_type[current_type]))
        self.fields['question_type'].choices = filtered_type_choices

        self.fields['sort_order'].required = False
        self.fields['weight_percentage'].required = False
        self.fields['weight_percentage'].localize = False
        self.fields['weight_percentage'].widget.is_localized = False
        self.fields['expected_value'].localize = False
        self.fields['expected_value'].widget.is_localized = False

    def clean_weight_percentage(self):
        value = self.cleaned_data.get('weight_percentage')
        if value is None:
            return 0
        if value < 0 or value > 100:
            raise ValidationError('La ponderacion debe estar entre 0 y 100.')
        return value

    def clean(self):
        cleaned_data = super().clean()
        question_type = cleaned_data.get('question_type')
        scorable_types = {
            EvaluationQuestion.QuestionType.CHOICE,
            EvaluationQuestion.QuestionType.RATING,
            EvaluationQuestion.QuestionType.NPS,
            EvaluationQuestion.QuestionType.LIKERT,
        }

        options = _parse_lines(cleaned_data.get('options_text'))
        likert_rows = _parse_lines(cleaned_data.get('likert_rows'))
        likert_columns = _parse_lines(cleaned_data.get('likert_columns'))
        option_scores_map, option_score_errors = _parse_score_pairs(cleaned_data.get('option_scores_text'))
        likert_scores_map, likert_score_errors = _parse_score_pairs(cleaned_data.get('likert_column_scores_text'))
        option_label_max_length = EvaluationQuestionOption._meta.get_field('label').max_length

        if question_type in {EvaluationQuestion.QuestionType.CHOICE, EvaluationQuestion.QuestionType.RANKING} and len(options) < 2:
            raise ValidationError('Opcion multiple y Ordenar requieren al menos 2 opciones.')

        if question_type == EvaluationQuestion.QuestionType.LIKERT:
            if len(likert_rows) < 1:
                raise ValidationError('Likert requiere al menos 1 afirmacion.')
            if len(likert_columns) < 2:
                raise ValidationError('Likert requiere al menos 2 valores de escala.')

        if question_type in {EvaluationQuestion.QuestionType.CHOICE, EvaluationQuestion.QuestionType.RANKING}:
            _validate_max_length_list(options, option_label_max_length, 'Cada opcion')

        if question_type == EvaluationQuestion.QuestionType.LIKERT:
            _validate_max_length_list(likert_rows, option_label_max_length, 'Cada afirmacion')
            _validate_max_length_list(likert_columns, option_label_max_length, 'Cada valor de escala')

        if question_type == EvaluationQuestion.QuestionType.RATING and not cleaned_data.get('rating_max'):
            raise ValidationError('Rating requiere definir un valor maximo.')

        if question_type == EvaluationQuestion.QuestionType.FILE_UPLOAD and not cleaned_data.get('file_max_files'):
            raise ValidationError('File upload requiere definir la cantidad maxima de archivos.')

        use_in_score = bool(cleaned_data.get('use_in_score'))
        expected_value = cleaned_data.get('expected_value')

        if question_type not in scorable_types:
            cleaned_data['use_in_score'] = False
            if expected_value is not None:
                self.add_error('expected_value', 'Solo se permite valor esperado en preguntas puntuables.')
        elif use_in_score:
            if question_type == EvaluationQuestion.QuestionType.CHOICE:
                missing_labels = [label for label in options if label not in option_scores_map]
                if option_scores_map and missing_labels:
                    self.add_error(
                        'option_scores_text',
                        f'Faltan puntajes para: {", ".join(missing_labels)}.',
                    )
                if not option_scores_map and not _can_parse_numeric_labels(options):
                    self.add_error(
                        'option_scores_text',
                        'Configura puntajes por opcion o usa etiquetas numericas para calcular KPI.',
                    )
            if question_type == EvaluationQuestion.QuestionType.LIKERT:
                missing_columns = [label for label in likert_columns if label not in likert_scores_map]
                if likert_scores_map and missing_columns:
                    self.add_error(
                        'likert_column_scores_text',
                        f'Faltan puntajes para: {", ".join(missing_columns)}.',
                    )
                if not likert_scores_map and not _can_parse_numeric_labels(likert_columns):
                    self.add_error(
                        'likert_column_scores_text',
                        'Configura puntajes de escala Likert o usa columnas numericas.',
                    )

        for error in option_score_errors:
            self.add_error('option_scores_text', error)
        for error in likert_score_errors:
            self.add_error('likert_column_scores_text', error)

        cleaned_data['parsed_options'] = options
        cleaned_data['parsed_likert_rows'] = likert_rows
        cleaned_data['parsed_likert_columns'] = likert_columns
        cleaned_data['parsed_option_scores'] = option_scores_map
        cleaned_data['parsed_likert_scores'] = likert_scores_map
        return cleaned_data

    def save(self, commit=True):
        if self.evaluation_form is None:
            raise ValueError('Evaluation form es requerido para guardar preguntas.')
        if self.section is None:
            raise ValueError('Section es requerida para guardar preguntas.')
        if self.item is None:
            raise ValueError('Item es requerido para guardar preguntas.')

        question = super().save(commit=False)
        question.evaluation_form = self.evaluation_form
        question.section = self.section
        question.item = self.item
        question.description = ''
        sort_order_raw = self.data.get(self.add_prefix('sort_order')) if self.is_bound else None
        auto_append_sort_order = (not self.instance.pk) and (sort_order_raw is None or str(sort_order_raw).strip() == '')
        if auto_append_sort_order:
            max_sort_order = (
                EvaluationQuestion.objects.filter(evaluation_form=self.evaluation_form, item=self.item)
                .aggregate(max_sort_order=django_models.Max('sort_order'))
                .get('max_sort_order')
            )
            question.sort_order = (max_sort_order if max_sort_order is not None else -1) + 1

        settings = {}
        question_type = self.cleaned_data['question_type']
        use_in_score = bool(self.cleaned_data.get('use_in_score'))
        expected_value = self.cleaned_data.get('expected_value')
        settings['use_in_score'] = use_in_score
        settings['expected_value'] = float(expected_value) if expected_value is not None else None
        settings['choice_score_mode'] = self.cleaned_data.get('choice_score_mode') or self.ChoiceScoreMode.AVERAGE
        settings['option_scores'] = self.cleaned_data.get('parsed_option_scores') or {}
        settings['likert_column_scores'] = self.cleaned_data.get('parsed_likert_scores') or {}

        if question_type == EvaluationQuestion.QuestionType.CHOICE:
            settings['allow_multiple'] = bool(self.cleaned_data.get('allow_multiple'))
        elif question_type == EvaluationQuestion.QuestionType.TEXT:
            settings['multiline'] = bool(self.cleaned_data.get('text_multiline'))
        elif question_type == EvaluationQuestion.QuestionType.RATING:
            settings['shape'] = self.cleaned_data.get('rating_shape') or self.RatingShape.STARS
            settings['max_value'] = self.cleaned_data.get('rating_max') or 5
        elif question_type == EvaluationQuestion.QuestionType.FILE_UPLOAD:
            raw_types = self.cleaned_data.get('file_types', '')
            settings['allowed_types'] = [item.strip().lower() for item in raw_types.split(',') if item.strip()]
            settings['max_files'] = self.cleaned_data.get('file_max_files') or 1

        question.settings = settings

        if commit:
            with transaction.atomic():
                question.save()
                question.options.all().delete()
                self._save_options(question)

        return question

    def _save_options(self, question):
        question_type = question.question_type
        if question_type in {EvaluationQuestion.QuestionType.CHOICE, EvaluationQuestion.QuestionType.RANKING}:
            for index, label in enumerate(self.cleaned_data.get('parsed_options', [])):
                EvaluationQuestionOption.objects.create(
                    question=question,
                    kind=EvaluationQuestionOption.OptionKind.OPTION,
                    label=label,
                    sort_order=index,
                )
            return

        if question_type == EvaluationQuestion.QuestionType.LIKERT:
            for index, label in enumerate(self.cleaned_data.get('parsed_likert_rows', [])):
                EvaluationQuestionOption.objects.create(
                    question=question,
                    kind=EvaluationQuestionOption.OptionKind.ROW,
                    label=label,
                    sort_order=index,
                )
            for index, label in enumerate(self.cleaned_data.get('parsed_likert_columns', [])):
                EvaluationQuestionOption.objects.create(
                    question=question,
                    kind=EvaluationQuestionOption.OptionKind.COLUMN,
                    label=label,
                    sort_order=index,
                )


from django.contrib.auth.forms import PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.core.exceptions import ValidationError

class AuroraPasswordChangeForm(PasswordChangeForm):
    def clean(self):
        cleaned_data = super().clean()
        old_password = cleaned_data.get('old_password')
        new_password1 = cleaned_data.get('new_password1')

        if old_password and new_password1 and old_password == new_password1:
            self.add_error('new_password1', ValidationError(
                "La nueva contraseña no puede ser igual a la contraseña actual."
            ))

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=commit)
        if hasattr(user, 'security_profile'):
            user.security_profile.force_password_change = False
            user.security_profile.save(update_fields=['force_password_change'])
        return user


class AuroraPasswordResetForm(PasswordResetForm):
    email = forms.CharField(
        label="Correo electrónico o RUT",
        max_length=254,
        widget=forms.TextInput(attrs={
            'autocomplete': 'username',
            'placeholder': 'Ej: usuario@aurora.cl o 12.345.678-9',
        })
    )

    def get_users(self, email):
        """
        Dado un email o un RUT/Username, resuelve los usuarios activos coincidentes.
        """
        from core.auth_views import _find_local_user_for_identifier

        identifier = str(email or '').strip()
        user = _find_local_user_for_identifier(identifier)

        if user and user.is_active and user.has_usable_password():
            if not user.email:
                try:
                    from apps.administracion_finanzas.rrhh.models import Colaborador
                    from apps.administracion_finanzas.rrhh.rut import limpiar_rut, formatear_rut
                    rut_clean = limpiar_rut(identifier)
                    colab = None
                    if rut_clean:
                        colab = Colaborador.objects.filter(rut__in=[rut_clean, formatear_rut(rut_clean)]).first()
                    if not colab and getattr(user, 'username', None):
                        rut_u = limpiar_rut(user.username)
                        if rut_u:
                            colab = Colaborador.objects.filter(rut__in=[rut_u, formatear_rut(rut_u)]).first()
                    if colab and colab.email:
                        user.email = colab.email
                        user.save(update_fields=['email'])
                except Exception:
                    pass

            if user.email:
                return [user]

        # Fallback a búsqueda por email directa
        active_users = User.objects.filter(
            email__iexact=identifier,
            is_active=True
        )
        return [u for u in active_users if u.has_usable_password()]



class AuroraSetPasswordForm(SetPasswordForm):
    def save(self, commit=True):
        user = super().save(commit=commit)
        if hasattr(user, 'security_profile'):
            user.security_profile.force_password_change = False
            user.security_profile.save(update_fields=['force_password_change'])
        return user


from .models import BiometricProfile

class BiometricProfileForm(forms.ModelForm):
    class Meta:
        model = BiometricProfile
        fields = ['birth_date', 'gender', 'height_cm', 'weight_kg', 'activity_level', 'goal']
        labels = {
            'birth_date': 'Fecha de nacimiento',
            'gender': 'Sexo BiolÃ³gico',
            'height_cm': 'Altura (cm)',
            'weight_kg': 'Peso actual (kg)',
            'activity_level': 'Nivel de actividad',
            'goal': 'Objetivo actual',
        }
        widgets = {
            'birth_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': FORM_INPUT_CLASS, 'type': 'date'}),
            'gender': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'height_cm': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 100, 'max': 250}),
            'weight_kg': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 30, 'max': 300, 'step': '0.1'}),
            'activity_level': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
            'goal': forms.Select(attrs={'class': FORM_INPUT_CLASS}),
        }

class BiometricProfileQuickUpdateForm(forms.ModelForm):
    class Meta:
        model = BiometricProfile
        fields = ['weight_kg']
        labels = {
            'weight_kg': 'Peso actual (kg)',
        }
        widgets = {
            'weight_kg': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 30, 'max': 300, 'step': '0.1'}),
        }

from .models import EvaluationDimension, EvaluationSubDimension

class EvaluationDimensionForm(forms.ModelForm):
    class Meta:
        model = EvaluationDimension
        fields = ['name', 'description', 'weight_percentage']
        labels = {
            'name': 'Nombre de la Dimensión',
            'description': 'Descripción',
            'weight_percentage': 'Peso (%)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'weight_percentage': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0, 'max': 100, 'step': '0.01'}),
        }

class EvaluationSubDimensionForm(forms.ModelForm):
    class Meta:
        model = EvaluationSubDimension
        fields = ['name', 'description', 'weight_percentage']
        labels = {
            'name': 'Nombre de la Sub-dimensión',
            'description': 'Descripción',
            'weight_percentage': 'Peso (%)',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': FORM_INPUT_CLASS}),
            'description': forms.Textarea(attrs={'class': FORM_TEXTAREA_CLASS, 'rows': 3}),
            'weight_percentage': forms.NumberInput(attrs={'class': FORM_INPUT_CLASS, 'min': 0, 'max': 100, 'step': '0.01'}),
        }
