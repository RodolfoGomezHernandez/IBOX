from django import forms

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import CentroCosto, Colaborador, Turno
from apps.operaciones.faenas.models import Cuadrilla, Faena
from apps.operaciones.inventario.models import Bodega, Producto
from apps.operaciones.produccion.models import (
    LineaPacking,
    OrdenMantenimientoPacking,
    OrdenTrabajoPacking,
    PalletPacking,
)


class LineaPackingForm(forms.ModelForm):
    """Formulario para registrar Líneas de Embalaje / Calibradoras en Packing."""

    class Meta:
        model = LineaPacking
        fields = ['faena', 'codigo', 'nombre', 'especie_principal', 'capacidad_cajas_hora', 'activo']
        widgets = {
            'faena': forms.Select(attrs={'class': 'form-select'}),
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: LIN-01'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: LÍNEA 1 - CALIBRADORA UNITEC'}),
            'especie_principal': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CEREZA'}),
            'capacidad_cajas_hora': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['faena'].queryset = Faena.objects.filter(activo=True)


class OrdenTrabajoPackingForm(forms.ModelForm):
    """Formulario para programar Órdenes de Trabajo de Packing."""

    class Meta:
        model = OrdenTrabajoPacking
        fields = [
            'temporada', 'faena', 'linea', 'centro_costo', 'turno', 'responsable',
            'especie', 'variedad', 'formato_caja', 'calibre_objetivo', 'lote_productor',
            'meta_cajas', 'fecha_programada', 'observacion',
        ]
        widgets = {
            'temporada': forms.Select(attrs={'class': 'form-select'}),
            'faena': forms.Select(attrs={'class': 'form-select'}),
            'linea': forms.Select(attrs={'class': 'form-select'}),
            'centro_costo': forms.Select(attrs={'class': 'form-select'}),
            'turno': forms.Select(attrs={'class': 'form-select'}),
            'responsable': forms.Select(attrs={'class': 'form-select'}),
            'especie': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CEREZA'}),
            'variedad': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: SANTINA'}),
            'formato_caja': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CAJA 5 KG'}),
            'calibre_objetivo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: 2J / 3J'}),
            'lote_productor': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: LOT-2026-014'}),
            'meta_cajas': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'fecha_programada': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'observacion': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['temporada'].queryset = Temporada.objects.all()
        self.fields['faena'].queryset = Faena.objects.filter(activo=True)
        self.fields['linea'].queryset = LineaPacking.objects.filter(activo=True).select_related('faena')
        self.fields['centro_costo'].queryset = CentroCosto.objects.filter(activo=True)
        self.fields['turno'].queryset = Turno.objects.filter(activo=True)
        self.fields['responsable'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo')


class ParteDiarioPackingForm(forms.Form):
    """Formulario para registrar producción diaria de Packing y consumo de materiales."""

    orden_trabajo = forms.ModelChoiceField(
        queryset=OrdenTrabajoPacking.objects.exclude(
            estado__in=[OrdenTrabajoPacking.Estado.CERRADA, OrdenTrabajoPacking.Estado.ANULADA]
        ).select_related('faena', 'linea'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    cuadrilla = forms.ModelChoiceField(queryset=Cuadrilla.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    turno = forms.ModelChoiceField(queryset=Turno.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    fecha = forms.DateField(widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    dotacion_presente = forms.IntegerField(min_value=0, initial=0, widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0}))
    horas_trabajadas = forms.DecimalField(min_value=0.1, initial=8, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5'}))
    kilos_ingresados = forms.DecimalField(min_value=0, initial=0, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    cajas_producidas = forms.IntegerField(min_value=0, initial=0, widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0}))
    kilos_embalados = forms.DecimalField(min_value=0, initial=0, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    kilos_descarte = forms.DecimalField(min_value=0, initial=0, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    pallets_armados = forms.IntegerField(min_value=0, initial=0, widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0}))

    # Consumo opcional inmediato de material de embalaje desde Bodega
    bodega_insumo = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    producto_insumo = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    cantidad_insumo = forms.DecimalField(required=False, min_value=0.001, decimal_places=3, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'}))
    observacion = forms.CharField(required=False, max_length=255, widget=forms.TextInput(attrs={'class': 'form-control'}))


class PalletPackingForm(forms.Form):
    """Formulario para registrar Pallets armados en línea de Packing."""

    orden_trabajo = forms.ModelChoiceField(
        queryset=OrdenTrabajoPacking.objects.exclude(
            estado__in=[OrdenTrabajoPacking.Estado.CERRADA, OrdenTrabajoPacking.Estado.ANULADA]
        ).select_related('faena'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    cantidad_cajas = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1}))
    kilos_netos = forms.DecimalField(min_value=0.01, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    calibre = forms.CharField(required=False, max_length=40, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: 2J (hereda de OT si se omite)'}))
    observacion = forms.CharField(required=False, max_length=255, widget=forms.TextInput(attrs={'class': 'form-control'}))


class OrdenMantenimientoPackingForm(forms.ModelForm):
    """Formulario para crear Órdenes de Mantenimiento de líneas y equipos de Packing."""

    class Meta:
        model = OrdenMantenimientoPacking
        fields = ['faena', 'linea', 'centro_costo', 'equipo', 'tipo', 'prioridad', 'responsable', 'fecha_programada', 'descripcion_trabajo']
        widgets = {
            'faena': forms.Select(attrs={'class': 'form-select'}),
            'linea': forms.Select(attrs={'class': 'form-select'}),
            'centro_costo': forms.Select(attrs={'class': 'form-select'}),
            'equipo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: CALIBRADORA UNITEC'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'prioridad': forms.Select(attrs={'class': 'form-select'}),
            'responsable': forms.Select(attrs={'class': 'form-select'}),
            'fecha_programada': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'descripcion_trabajo': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['faena'].queryset = Faena.objects.filter(activo=True)
        self.fields['linea'].queryset = LineaPacking.objects.filter(activo=True)
        self.fields['centro_costo'].queryset = CentroCosto.objects.filter(activo=True)
        self.fields['responsable'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo')


class ConsumoInsumoParteForm(forms.Form):
    """Formulario para agregar consumos de insumos a un Parte Diario existente."""

    bodega = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    cantidad = forms.DecimalField(min_value=0.001, decimal_places=3, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'}))
