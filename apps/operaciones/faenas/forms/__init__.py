from django import forms

from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.operaciones.faenas.models import AsignacionCuadrilla, Cuadrilla, Faena


class FaenaOperativaForm(forms.ModelForm):
    """Formulario de creación y edición de Faenas / Plantas de Packing."""

    class Meta:
        model = Faena
        fields = [
            'temporada', 'nombre', 'codigo', 'tipo', 'centro_costo',
            'responsable', 'ubicacion', 'capacidad_diaria_cajas', 'descripcion', 'activo',
        ]
        widgets = {
            'temporada': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: PLANTA PACKING CENTRAL'}),
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: PPC'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'centro_costo': forms.Select(attrs={'class': 'form-select'}),
            'responsable': forms.Select(attrs={'class': 'form-select'}),
            'ubicacion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Comuna / Sector / Planta'}),
            'capacidad_diaria_cajas': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['responsable'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo')


class CuadrillaForm(forms.ModelForm):
    """Formulario para crear cuadrillas y líneas de trabajo dentro de una Faena."""

    class Meta:
        model = Cuadrilla
        fields = ['faena', 'nombre', 'codigo', 'linea_packing', 'turno', 'supervisor', 'dotacion_objetivo', 'activo']
        widgets = {
            'faena': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CUADRILLA EMBALAJE A'}),
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: C-EMB-A'}),
            'linea_packing': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: LÍNEA 1 - CALIBRADORA'}),
            'turno': forms.Select(attrs={'class': 'form-select'}),
            'supervisor': forms.Select(attrs={'class': 'form-select'}),
            'dotacion_objetivo': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['faena'].queryset = Faena.objects.filter(activo=True).order_by('orden', 'nombre')
        self.fields['supervisor'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo')


class AsignacionCuadrillaForm(forms.ModelForm):
    """Formulario para asignar un Colaborador (RRHH) a una Cuadrilla de Operaciones."""

    class Meta:
        model = AsignacionCuadrilla
        fields = ['cuadrilla', 'colaborador', 'rol_en_cuadrilla', 'fecha_inicio', 'observacion']
        widgets = {
            'cuadrilla': forms.Select(attrs={'class': 'form-select'}),
            'colaborador': forms.Select(attrs={'class': 'form-select'}),
            'rol_en_cuadrilla': forms.Select(attrs={'class': 'form-select'}),
            'fecha_inicio': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'observacion': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.select_related('faena').filter(activo=True)
        self.fields['colaborador'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE, bloqueado=False).order_by('nombre_completo')
