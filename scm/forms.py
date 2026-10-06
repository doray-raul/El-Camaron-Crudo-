import os

from django import forms
from django.contrib.auth.models import User
from core.models import Producto
from .models import Proveedor, MovimientoInventario, SCMPedido


INPUT_CLASSES = (
    'w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm '
    'text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 '
    'focus:ring-teal-500 focus:border-teal-500 transition duration-150'
)

SELECT_CLASSES = (
    'w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm '
    'text-slate-800 focus:outline-none focus:ring-2 focus:ring-teal-500 '
    'focus:border-teal-500 transition duration-150'
)

TEXTAREA_CLASSES = (
    'w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm '
    'text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 '
    'focus:ring-teal-500 focus:border-teal-500 transition duration-150'
)


class ProductoForm(forms.ModelForm):
    stock = forms.IntegerField(
        initial=0,
        min_value=0,
        widget=forms.NumberInput(attrs={'class': INPUT_CLASSES, 'min': 0, 'placeholder': '0'})
    )
    stock_minimo = forms.IntegerField(
        initial=10,
        min_value=0,
        widget=forms.NumberInput(attrs={'class': INPUT_CLASSES, 'min': 0, 'placeholder': '10'})
    )
    disponible = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'h-4 w-4 text-emerald-600 rounded border-slate-300 focus:ring-emerald-500'})
    )
    imagen = forms.CharField(
        required=False,
        initial='img/Logo.jpeg',
        widget=forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'img/Logo.jpeg'})
    )

    class Meta:
        model = Producto
        fields = [
            'nombre',
            'descripcion',
            'categoria',
            'proveedor',
            'stock',
            'stock_minimo',
            'estrategia',
            'costo_unitario',
            'precio',
            'imagen',
            'disponible',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Nombre del producto'}),
            'descripcion': forms.Textarea(attrs={'class': TEXTAREA_CLASSES, 'rows': 3, 'placeholder': 'Descripción...'}),
            'categoria': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Ej. Botanas, Tostadas, Insumos...'}),
            'proveedor': forms.Select(attrs={'class': SELECT_CLASSES}),
            'estrategia': forms.Select(attrs={'class': SELECT_CLASSES}),
            'costo_unitario': forms.NumberInput(attrs={'class': INPUT_CLASSES, 'step': '0.01', 'placeholder': '0.00'}),
            'precio': forms.NumberInput(attrs={'class': INPUT_CLASSES, 'step': '0.01', 'placeholder': '0.00'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        if 'disponible' not in self.data:
            cleaned_data['disponible'] = True
        return cleaned_data

    def clean_imagen(self):
        imagen = self.cleaned_data.get('imagen')
        if imagen is None:
            return imagen
        if imagen.size > 2 * 1024 * 1024:
            raise forms.ValidationError('La imagen del producto debe pesar menos de 2 MB.')
        extension = os.path.splitext(imagen.name)[1].lower()
        if extension not in {'.jpg', '.jpeg', '.png', '.webp'}:
            raise forms.ValidationError('Solo se permiten imágenes JPG, PNG o WEBP.')
        return imagen


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ['nombre', 'contacto', 'correo', 'telefono', 'direccion', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Nombre del proveedor'}),
            'contacto': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Nombre del contacto'}),
            'correo': forms.EmailInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'correo@ejemplo.com'}),
            'telefono': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Teléfono'}),
            'direccion': forms.Textarea(attrs={'class': TEXTAREA_CLASSES, 'rows': 3, 'placeholder': 'Dirección...'}),
            'activo': forms.CheckboxInput(attrs={'class': 'h-4 w-4 text-teal-600 rounded border-slate-300 focus:ring-teal-500'}),
        }


class MovimientoForm(forms.ModelForm):
    class Meta:
        model = MovimientoInventario
        fields = ['producto', 'tipo', 'cantidad', 'motivo', 'fecha', 'usuario', 'notas']
        widgets = {
            'producto': forms.Select(attrs={'class': SELECT_CLASSES}),
            'tipo': forms.RadioSelect(attrs={'class': 'text-teal-600 focus:ring-teal-500'}),
            'cantidad': forms.NumberInput(attrs={'class': INPUT_CLASSES, 'min': 1, 'placeholder': 'Cantidad'}),
            'motivo': forms.TextInput(attrs={'class': INPUT_CLASSES, 'placeholder': 'Motivo (Compra, Reposición, Ajuste, Venta, Merma...)'}),
            'fecha': forms.DateInput(attrs={'class': INPUT_CLASSES, 'type': 'date'}),
            'usuario': forms.Select(attrs={'class': SELECT_CLASSES}),
            'notas': forms.Textarea(attrs={'class': TEXTAREA_CLASSES, 'rows': 2, 'placeholder': 'Observaciones opcionales...'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        producto = cleaned_data.get('producto')
        tipo = cleaned_data.get('tipo')
        cantidad = cleaned_data.get('cantidad')

        if producto and tipo == MovimientoInventario.TipoMovimiento.SALIDA and cantidad is not None:
            if cantidad > producto.stock:
                self.add_error(
                    'cantidad',
                    f"No es posible pedir/dar salida a más de lo que hay. "
                    f"Stock disponible de '{producto.nombre}': {producto.stock} unidades (solicitaste {cantidad})."
                )
        return cleaned_data


class SCMPedidoForm(forms.ModelForm):
    class Meta:
        model = SCMPedido
        fields = ['producto', 'cantidad', 'tipo', 'proveedor', 'fecha', 'notas']
        widgets = {
            'producto': forms.Select(attrs={'class': SELECT_CLASSES}),
            'cantidad': forms.NumberInput(attrs={'class': INPUT_CLASSES, 'min': 1, 'placeholder': '0'}),
            'tipo': forms.Select(attrs={'class': SELECT_CLASSES}),
            'proveedor': forms.Select(attrs={'class': SELECT_CLASSES}),
            'fecha': forms.DateInput(attrs={'class': INPUT_CLASSES, 'type': 'date'}),
            'notas': forms.Textarea(attrs={'class': TEXTAREA_CLASSES, 'rows': 3, 'placeholder': 'Notas...'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        producto = cleaned_data.get('producto')
        tipo = cleaned_data.get('tipo')
        cantidad = cleaned_data.get('cantidad')

        if producto and tipo == SCMPedido.TipoPedido.VENTA and cantidad is not None:
            if cantidad > producto.stock:
                self.add_error(
                    'cantidad',
                    f"No es posible solicitar una venta mayor al inventario existente. "
                    f"Stock disponible actual de '{producto.nombre}': {producto.stock} unidades."
                )
        return cleaned_data


class EstrategiaForm(forms.Form):
    producto = forms.ModelChoiceField(
        queryset=Producto.objects.all(),
        widget=forms.Select(attrs={'class': SELECT_CLASSES})
    )
    estrategia = forms.ChoiceField(
        choices=Producto.ESTRATEGIAS,
        widget=forms.RadioSelect(attrs={'class': 'text-teal-600 focus:ring-teal-500'})
    )
