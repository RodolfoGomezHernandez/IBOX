from django import forms

from apps.administracion_finanzas.personas.models import Temporada


class AperturaTemporadaForm(forms.ModelForm):
    temporada_origen = forms.ModelChoiceField(
        queryset=Temporada.objects.all().order_by('-fecha_inicio', 'nombre'),
        required=False,
        empty_label='— Sin origen (iniciar desde cero) —',
        label='Temporada de origen para herencia',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    heredar_indefinidos = forms.BooleanField(
        required=False,
        initial=True,
        label='Heredar colaboradores con contrato permanente (Indefinido)',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    clonar_faenas = forms.BooleanField(
        required=False,
        initial=True,
        label='Clonar Faenas operativas desde la temporada de origen',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    clonar_cuadrillas = forms.BooleanField(
        required=False,
        initial=False,
        label='Clonar también Cuadrillas base (sin integrantes)',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    class Meta:
        model = Temporada
        fields = [
            'nombre',
            'fruta',
            'fecha_inicio',
            'fecha_fin',
            'estado',
            'es_vigente_defecto',
            'descripcion',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: TEMPORADA 2026-2027'}),
            'fruta': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CEREZA, CIRUELA (Opcional)'}),
            'fecha_inicio': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'estado': forms.Select(attrs={'class': 'form-select', 'data-no-search': 'true'}),
            'es_vigente_defecto': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Notas operativas de la campaña...'}),
        }


class EditarTemporadaForm(forms.ModelForm):
    class Meta:
        model = Temporada
        fields = [
            'nombre',
            'fruta',
            'fecha_inicio',
            'fecha_fin',
            'estado',
            'es_vigente_defecto',
            'descripcion',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'fruta': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha_inicio': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'estado': forms.Select(attrs={'class': 'form-select', 'data-no-search': 'true'}),
            'es_vigente_defecto': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }
