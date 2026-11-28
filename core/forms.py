import os

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models as django_models, transaction

from .models import CargaInformacion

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

