from django import forms

from apps.administracion_finanzas.rrhh.models import CentroCosto, Colaborador
from apps.operaciones.faenas.models import Faena
from apps.operaciones.inventario.models import Bodega, CategoriaProducto, EntregaEPP, MovimientoInventario, Producto


class BodegaForm(forms.ModelForm):
    """Formulario para crear Bodegas o Pañoles de EPP."""

    class Meta:
        model = Bodega
        fields = ['codigo', 'nombre', 'tipo', 'faena', 'responsable', 'ubicacion', 'activo']
        widgets = {
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: BOD-PACK-01'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: BODEGA PACKING CENTRAL'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'faena': forms.Select(attrs={'class': 'form-select'}),
            'responsable': forms.Select(attrs={'class': 'form-select'}),
            'ubicacion': forms.TextInput(attrs={'class': 'form-control'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['faena'].queryset = Faena.objects.filter(activo=True)
        self.fields['responsable'].queryset = Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo')


class ProductoForm(forms.ModelForm):
    """Formulario maestro de Productos, Insumos Packing y EPP."""

    class Meta:
        model = Producto
        fields = ['sku', 'nombre', 'categoria', 'unidad_medida', 'talla', 'stock_minimo', 'descripcion', 'activo']
        widgets = {
            'sku': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: EPP-ZAP-42'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: ZAPATO SEGURIDAD PUNTA COMPOSITE'}),
            'categoria': forms.Select(attrs={'class': 'form-select'}),
            'unidad_medida': forms.Select(attrs={'class': 'form-select'}),
            'talla': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Opcional: M, L, XL, 42'}),
            'stock_minimo': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001', 'min': '0'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class MovimientoInventarioForm(forms.Form):
    """Formulario de movimiento directo (ingreso ajuste, salida a faena o traspaso)."""

    TIPOS_MANUALES = [
        (MovimientoInventario.TipoMovimiento.AJUSTE_POSITIVO, 'Ingreso / Ajuste Positivo'),
        (MovimientoInventario.TipoMovimiento.SALIDA_FAENA, 'Consumo / Salida a Faena'),
        (MovimientoInventario.TipoMovimiento.TRASPASO, 'Traspaso entre Bodegas'),
        (MovimientoInventario.TipoMovimiento.AJUSTE_NEGATIVO, 'Ajuste Negativo / Merma'),
    ]

    tipo = forms.ChoiceField(choices=TIPOS_MANUALES, widget=forms.Select(attrs={'class': 'form-select'}))
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    bodega_origen = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    bodega_destino = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    cantidad = forms.DecimalField(min_value=0.001, decimal_places=3, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'}))
    costo_unitario = forms.DecimalField(required=False, min_value=0, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'Solo en ingresos'}))
    faena = forms.ModelChoiceField(queryset=Faena.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    centro_costo = forms.ModelChoiceField(queryset=CentroCosto.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    observacion = forms.CharField(required=False, max_length=255, widget=forms.TextInput(attrs={'class': 'form-control'}))


class EntregaEPPForm(forms.Form):
    """Formulario de entrega de EPP y Vestuario conectado al Colaborador (RRHH)."""

    colaborador = forms.ModelChoiceField(
        queryset=Colaborador.objects.filter(estado=Colaborador.Estado.VIGENTE).order_by('nombre_completo'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    bodega = forms.ModelChoiceField(
        queryset=Bodega.objects.filter(activo=True),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    producto = forms.ModelChoiceField(
        queryset=Producto.objects.filter(activo=True).select_related('categoria'),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    cantidad = forms.DecimalField(min_value=0.01, initial=1, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1'}))
    talla_entregada = forms.CharField(required=False, max_length=20, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Auto según ficha RRHH si se omite'}))
    motivo = forms.ChoiceField(choices=EntregaEPP.MotivoEntrega.choices, widget=forms.Select(attrs={'class': 'form-select'}))
    faena = forms.ModelChoiceField(queryset=Faena.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    observacion = forms.CharField(required=False, max_length=255, widget=forms.TextInput(attrs={'class': 'form-control'}))
