import os

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models as django_models, transaction

from .models import (
    CargaInformacion,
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


from django.contrib.auth.forms import PasswordChangeForm, PasswordResetForm, SetPasswordForm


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

