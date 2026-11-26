from django import forms

from apps.administracion_finanzas.personas.models import Temporada
from apps.administracion_finanzas.rrhh.models import CentroCosto
from apps.operaciones.compras.models import (
    OrdenCompra,
    OrdenCompraItem,
    Proveedor,
    RequisicionCompra,
    RequisicionItem,
)
from apps.operaciones.faenas.models import Faena
from apps.operaciones.inventario.models import Bodega, Producto


class ProveedorForm(forms.ModelForm):
    """Formulario de Proveedor de abastecimiento."""

    class Meta:
        model = Proveedor
        fields = ['rut', 'razon_social', 'nombre_fantasia', 'rubro', 'condicion_pago', 'contacto_nombre', 'email', 'telefono', 'activo']
        widgets = {
            'rut': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: 76.123.456-7'}),
            'razon_social': forms.TextInput(attrs={'class': 'form-control'}),
            'nombre_fantasia': forms.TextInput(attrs={'class': 'form-control'}),
            'rubro': forms.Select(attrs={'class': 'form-select'}),
            'condicion_pago': forms.Select(attrs={'class': 'form-select'}),
            'contacto_nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class RequisicionRapidaForm(forms.Form):
    """Formulario para emitir una requisición de compra desde Faena / Packing."""

    temporada = forms.ModelChoiceField(queryset=Temporada.objects.all(), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    faena = forms.ModelChoiceField(queryset=Faena.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    centro_costo = forms.ModelChoiceField(queryset=CentroCosto.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    fecha_requerida = forms.DateField(widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    cantidad_solicitada = forms.DecimalField(min_value=0.001, decimal_places=3, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'}))
    justificacion = forms.CharField(required=False, widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))


class OrdenCompraRapidaForm(forms.Form):
    """Formulario para emitir una Orden de Compra con su línea inicial."""

    proveedor = forms.ModelChoiceField(queryset=Proveedor.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    requisicion = forms.ModelChoiceField(
        queryset=RequisicionCompra.objects.filter(estado=RequisicionCompra.Estado.APROBADA),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    faena = forms.ModelChoiceField(queryset=Faena.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    centro_costo = forms.ModelChoiceField(queryset=CentroCosto.objects.filter(activo=True), required=False, widget=forms.Select(attrs={'class': 'form-select'}))
    bodega_destino = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    fecha_entrega_estimada = forms.DateField(required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    cantidad_pedida = forms.DecimalField(min_value=0.001, decimal_places=3, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'}))
    precio_unitario_neto = forms.DecimalField(min_value=0, decimal_places=2, widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    observacion = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))


class RequisicionItemForm(forms.ModelForm):
    """Formulario para añadir líneas adicionales a una Requisición de Compra."""

    class Meta:
        model = RequisicionItem
        fields = ['producto', 'cantidad_solicitada', 'especificacion']
        widgets = {
            'producto': forms.Select(attrs={'class': 'form-select'}),
            'cantidad_solicitada': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001', 'min': '0.001'}),
            'especificacion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Detalle técnico opcional'}),
        }


class OrdenCompraItemForm(forms.ModelForm):
    """Formulario para añadir ítems adicionales a una Orden de Compra."""

    class Meta:
        model = OrdenCompraItem
        fields = ['producto', 'cantidad_pedida', 'precio_unitario_neto']
        widgets = {
            'producto': forms.Select(attrs={'class': 'form-select'}),
            'cantidad_pedida': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001', 'min': '0.001'}),
            'precio_unitario_neto': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
        }


class ConvertirRequisicionOCForm(forms.Form):
    """Formulario para convertir una Requisición Aprobada en Orden de Compra."""

    proveedor = forms.ModelChoiceField(queryset=Proveedor.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    bodega_destino = forms.ModelChoiceField(queryset=Bodega.objects.filter(activo=True), widget=forms.Select(attrs={'class': 'form-select'}))
    fecha_entrega_estimada = forms.DateField(required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    observacion = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))
