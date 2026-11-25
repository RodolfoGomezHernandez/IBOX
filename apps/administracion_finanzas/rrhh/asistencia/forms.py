from django import forms

from apps.administracion_finanzas.rrhh.models import Colaborador

from .models import (
    IncidenciaAsistencia,
    MarcajeAsistencia,
    PerfilBiometricoColaborador,
)


class MarcajeManualForm(forms.ModelForm):
    class Meta:
        model = MarcajeAsistencia
        fields = ['colaborador', 'fecha', 'hora', 'tipo', 'observacion']
        widgets = {
            'colaborador': forms.Select(attrs={'class': 'form-select'}),
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'hora': forms.TimeInput(format='%H:%M', attrs={'class': 'form-control', 'type': 'time'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'observacion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: Marcaje en portería'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['colaborador'].queryset = Colaborador.objects.filter(
            estado=Colaborador.Estado.VIGENTE, bloqueado=False
        ).order_by('nombre_completo')


class PerfilBiometricoForm(forms.ModelForm):
    class Meta:
        model = PerfilBiometricoColaborador
        fields = ['colaborador', 'codigo_reloj', 'enrolado_huella', 'enrolado_facial', 'estado']
        widgets = {
            'colaborador': forms.Select(attrs={'class': 'form-select'}),
            'codigo_reloj': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: BIO-1001'}),
            'enrolado_huella': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'enrolado_facial': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['colaborador'].queryset = Colaborador.objects.filter(
            estado=Colaborador.Estado.VIGENTE, bloqueado=False
        ).order_by('nombre_completo')


class IncidenciaAsistenciaForm(forms.ModelForm):
    class Meta:
        model = IncidenciaAsistencia
        fields = ['colaborador', 'tipo', 'fecha_inicio', 'fecha_fin', 'horas_extra', 'estado', 'motivo']
        widgets = {
            'colaborador': forms.Select(attrs={'class': 'form-select'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'fecha_inicio': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'horas_extra': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'min': '0'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'motivo': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Detalle o respaldo'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['colaborador'].queryset = Colaborador.objects.filter(
            estado=Colaborador.Estado.VIGENTE, bloqueado=False
        ).order_by('nombre_completo')

    def clean(self):
        cleaned = super().clean()
        f_ini = cleaned.get('fecha_inicio')
        f_fin = cleaned.get('fecha_fin')
        if f_ini and f_fin and f_fin < f_ini:
            self.add_error('fecha_fin', 'La fecha de término no puede ser anterior a la fecha de inicio.')
        return cleaned
