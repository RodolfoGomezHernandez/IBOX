from datetime import date
from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.administracion_finanzas.personas.telefono import normalizar_telefono_chile
from apps.operaciones.faenas.models import Faena

from .models import (
    Colaborador,
    CargoEstandar,
    GerenciaArea,
    Seccion,
    Turno,
    CentroCosto,
    TipoContrato,
    Region,
    Ciudad,
    Comuna,
    Sector,
    TallaRopa,
    PerfilCargo,
    PerfilCargoCompetencia,
    PerfilCargoFuncionPrincipal,
    PerfilCargoObjetivoEspecifico,
    PerfilCargoRelacion,
    PerfilCargoSistemaGestionItem,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
    resolver_perfil_cargo_activo,
)
from .rut import es_rut_valido, formatear_rut, rut_variantes


BASE_INPUT_CLASS = (
    'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm '
    'focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200'
)
TEXTAREA_CLASS = (
    'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm '
    'focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200'
)
CHECKBOX_CLASS = 'h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500'
FILE_INPUT_CLASS = (
    'block w-full text-sm text-slate-500 file:mr-4 file:py-2 file:px-4 '
    'file:rounded-lg file:border-0 file:font-semibold '
    'file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100'
)
MULTISELECT_CLASS = (
    'w-full rounded-lg border border-slate-300 px-3 py-2 text-sm '
    'focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200'
)

NIVELES_EDUCACIONALES_CHILE = [
    ('', 'Selecciona un nivel'),
    ('SIN_ESCOLARIDAD', 'Sin escolaridad formal'),
    ('BASICA_INCOMPLETA', 'Ensenanza basica incompleta'),
    ('BASICA_COMPLETA', 'Ensenanza basica completa'),
    ('MEDIA_INCOMPLETA', 'Ensenanza media incompleta'),
    ('MEDIA_COMPLETA', 'Ensenanza media completa'),
    ('TECNICA_MEDIA', 'Tecnico nivel medio'),
    ('TECNICA_SUPERIOR_INCOMPLETA', 'Tecnico nivel superior incompleto'),
    ('TECNICA_SUPERIOR_COMPLETA', 'Tecnico nivel superior completo'),
    ('PROFESIONAL_INCOMPLETA', 'Carrera profesional incompleta'),
    ('PROFESIONAL_COMPLETA', 'Carrera profesional completa'),
    ('POSTITULO', 'Postitulo o diplomado'),
    ('MAGISTER', 'Magister'),
    ('DOCTORADO', 'Doctorado'),
]
NIVELES_EDUCACIONALES_MAP = {
    valor: etiqueta for valor, etiqueta in NIVELES_EDUCACIONALES_CHILE if valor
}
NIVELES_EDUCACIONALES_REVERSE_MAP = {
    etiqueta: valor for valor, etiqueta in NIVELES_EDUCACIONALES_MAP.items()
}


def _style_form_fields(form):
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.HiddenInput):
            continue
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.update({'class': CHECKBOX_CLASS})
            continue
        if isinstance(widget, forms.CheckboxSelectMultiple):
            # Se estiliza por item en frontend para no colapsar el contenedor.
            continue
        if isinstance(widget, forms.SelectMultiple):
            widget.attrs.update({'class': MULTISELECT_CLASS})
            continue
        if isinstance(widget, forms.Textarea):
            widget.attrs.update({'class': TEXTAREA_CLASS})
            continue
        widget.attrs.update({'class': BASE_INPUT_CLASS})


def _configurar_datalist(field, datalist_id):
    if field and not isinstance(field.widget, (forms.Select, forms.SelectMultiple, forms.HiddenInput)):
        field.widget.attrs['list'] = datalist_id


class ColaboradorChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        cargo = obj.cargo or 'Sin cargo'
        area = obj.area or 'Sin area'
        seccion = obj.seccion or 'Sin seccion'
        return f'{obj.nombre_completo} - {cargo} - {area} - {seccion}'


class ColaboradorMultipleChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        cargo = obj.cargo or 'Sin cargo'
        area = obj.area or 'Sin area'
        seccion = obj.seccion or 'Sin seccion'
        return f'{obj.nombre_completo} - {cargo} - {area} - {seccion}'


class OrderedInlineFormSet(BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        if 'orden' in form.fields:
            valor_orden = form.initial.get('orden') or getattr(form.instance, 'orden', None) or (index or 0) + 1
            form.fields['orden'].widget = forms.HiddenInput()
            form.fields['orden'].initial = valor_orden
            form.initial['orden'] = valor_orden
        if 'DELETE' in form.fields:
            form.fields['DELETE'].widget.attrs.update({'class': CHECKBOX_CLASS})


class CargaFichasForm(forms.Form):
    archivo = forms.FileField(
        label='Reporte de Fichas (.xlsx)',
        widget=forms.FileInput(
            attrs={
                'accept': '.xlsx',
                'class': FILE_INPUT_CLASS,
            }
        ),
    )

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if archivo:
            if not archivo.name.lower().endswith('.xlsx'):
                raise forms.ValidationError('Solo se aceptan archivos .xlsx.')
            if archivo.size > 10 * 1024 * 1024:
                raise forms.ValidationError('El archivo no puede superar los 10 MB.')
        return archivo


class CargaRotacionForm(forms.Form):
    tabla_rotacion = forms.CharField(
        required=True,
        label='Tabla pegada',
        widget=forms.Textarea(
            attrs={
                'rows': 8,
                'class': TEXTAREA_CLASS,
                'placeholder': (
                    'Ano\tMes\t% de Rotacion\n'
                    '2025\tEnero\t4.5%\n'
                    '2025\tFebrero\t5.1%\n'
                    '2026\tEnero\t6.2%'
                ),
            }
        ),
    )

    def clean_tabla_rotacion(self):
        tabla = (self.cleaned_data.get('tabla_rotacion') or '').strip()
        if not tabla:
            raise forms.ValidationError('Pega una tabla con Ano, Mes y % de Rotacion.')
        return tabla


class PerfilCargoForm(forms.ModelForm):
    cargo_estandar = forms.ModelChoiceField(
        queryset=CargoEstandar.objects.filter(activo=True).order_by('nombre'),
        required=False,
        label='Cargo Estándar Oficial',
        help_text='Cargo nominal homologado para contratos y solicitudes de dotación.',
        empty_label='-- Selecciona Cargo Estándar --',
    )
    nivel_educacional = forms.ChoiceField(
        choices=NIVELES_EDUCACIONALES_CHILE,
        required=False,
        label='Nivel educacional',
    )
    requiere_ingles = forms.BooleanField(
        required=False,
        label='Requiere ingles',
    )
    experiencia_requerida = forms.CharField(
        required=False,
        label='Experiencia requerida',
        widget=forms.Textarea(attrs={'rows': 2}),
    )
    requisitos_adicionales = forms.CharField(
        required=False,
        label='Requisitos adicionales',
        widget=forms.Textarea(attrs={'rows': 2}),
    )
    jefatura_colaborador = ColaboradorMultipleChoiceField(
        queryset=Colaborador.objects.none(),
        required=False,
        label='Depende directamente de',
        widget=forms.CheckboxSelectMultiple,
    )
    colaboradores_a_cargo = ColaboradorMultipleChoiceField(
        queryset=Colaborador.objects.none(),
        required=False,
        label='Personas a cargo',
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = PerfilCargo
        fields = [
            'cargo_estandar',
            'nombre_cargo',
            'gerencia',
            'area',
            'codigo_documento',
            'version_documento',
            'fecha_descriptor',
            'ocupantes',
            'activo',
            'jefatura_colaborador',
            'colaboradores_a_cargo',
            'total_personal_supervisado',
            'objetivo_cargo',
            'formacion_academica',
            'conocimientos_especificos',
        ]
        widgets = {
            'fecha_descriptor': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'objetivo_cargo': forms.Textarea(attrs={'rows': 3}),
            'formacion_academica': forms.TextInput(),
            'conocimientos_especificos': forms.Textarea(attrs={'rows': 2}),
            'activo': forms.CheckboxInput(),
        }

    def __init__(self, *args, **kwargs):
        self.catalogos = kwargs.pop('catalogos', {}) or {}
        super().__init__(*args, **kwargs)
        _style_form_fields(self)

        colaboradores_qs = Colaborador.objects.order_by('cargo', 'nombre_completo')
        self.fields['jefatura_colaborador'].queryset = colaboradores_qs
        self.fields['colaboradores_a_cargo'].queryset = colaboradores_qs
        self.fields['jefatura_colaborador'].widget.attrs.update({'data-filter-mode': 'cargo'})
        self.fields['colaboradores_a_cargo'].widget.attrs.update({'data-filter-mode': 'cargo'})

        self.fields['cargo_estandar'].label = 'Cargo Estándar Oficial (Dotación)'
        self.fields['cargo_estandar'].help_text = 'Vincula este descriptor al cargo nominal usado en contratos y dotación.'
        self.fields['gerencia'].label = 'Area / Gerencia'
        self.fields['area'].label = 'Seccion / Subgerencia'
        self.fields['area'].required = False
        self.fields['gerencia'].help_text = 'Usa el mismo valor de Area que manejan hoy en dotacion.'
        self.fields['area'].help_text = 'Opcional. Usa la Subgerencia o Seccion si este cargo necesita ese nivel de detalle.'
        self.fields['ocupantes'].label = 'N° ocupantes del cargo'
        self.fields['total_personal_supervisado'].label = 'Total personal supervisado'
        self.fields['total_personal_supervisado'].help_text = 'Usa este campo si quieres registrar supervisados indirectos o totales del area.'
        self.fields['objetivo_cargo'].help_text = 'Resume para que existe el cargo dentro del area.'
        self.fields['formacion_academica'].label = 'Carrera o formacion requerida'
        self.fields['formacion_academica'].help_text = 'Puedes sugerir una carrera principal o dejar una descripcion breve.'
        self.fields['conocimientos_especificos'].label = 'Conocimientos especificos'
        self.fields['colaboradores_a_cargo'].help_text = (
            'Busca por cargo en tiempo real y marca una o mas personas actuales a cargo.'
        )
        self.fields['jefatura_colaborador'].help_text = (
            'Busca por cargo en tiempo real y marca una sola jefatura dentro de la dotacion actual.'
        )
        self.fields['nivel_educacional'].help_text = 'Listado referencial basado en niveles educacionales usados en Chile.'
        self.fields['requiere_ingles'].help_text = 'Marca solo si el cargo realmente exige ingles.'
        self.fields['experiencia_requerida'].help_text = 'Consolida aqui la experiencia total, en area o en cargo que realmente se necesita.'
        self.fields['requisitos_adicionales'].help_text = 'Usa este espacio solo para condiciones puntuales que no quedaron en los campos anteriores.'

        self.fields['nombre_cargo'].widget.attrs.update({'placeholder': 'Ej: Jefe de Calidad'})
        self.fields['gerencia'].widget.attrs.update({'placeholder': 'Ej: Gerencia de Aseguramiento de Calidad'})
        self.fields['area'].widget.attrs.update({'placeholder': 'Ej: Calidad / Planta / Packing'})
        self.fields['objetivo_cargo'].widget.attrs.update(
            {'placeholder': 'Ej: Asegurar el cumplimiento de calidad, inocuidad y estandares del proceso.'}
        )
        self.fields['experiencia_requerida'].widget.attrs.update(
            {'placeholder': 'Ej: 3 anos liderando equipos de calidad y experiencia en auditorias o inocuidad.'}
        )
        self.fields['requisitos_adicionales'].widget.attrs.update(
            {'placeholder': 'Ej: Disponibilidad para auditorias, viajes o trabajo con turnos de planta.'}
        )

        _configurar_datalist(self.fields['nombre_cargo'], 'datalist-cargos')
        _configurar_datalist(self.fields['gerencia'], 'datalist-areas')
        _configurar_datalist(self.fields['area'], 'datalist-secciones')
        _configurar_datalist(self.fields['formacion_academica'], 'datalist-escolaridad')

        nivel_actual = (self.instance.nivel_estudios_descripcion or '').strip()
        if self.instance.pk:
            if self.instance.jefatura_colaborador_id:
                self.fields['jefatura_colaborador'].initial = [self.instance.jefatura_colaborador_id]
            self.fields['nivel_educacional'].initial = (
                nivel_actual
                if nivel_actual in NIVELES_EDUCACIONALES_MAP
                else NIVELES_EDUCACIONALES_REVERSE_MAP.get(nivel_actual, '')
            )
        self.fields['requiere_ingles'].initial = bool(
            (self.instance.nivel_ingles_valor or 0) > 0
            or (self.instance.nivel_ingles_descripcion or '').strip().lower().startswith('requiere')
        )
        self.fields['experiencia_requerida'].initial = self.instance.experiencia_total_descripcion
        self.fields['requisitos_adicionales'].initial = self.instance.observaciones_requisitos

    def clean_gerencia(self):
        return normalizar_gerencia_oficial(self.cleaned_data.get('gerencia'))

    def clean_area(self):
        return normalizar_seccion_estandar(self.cleaned_data.get('area'))

    def clean_jefatura_colaborador(self):
        seleccion = self.cleaned_data.get('jefatura_colaborador')
        if not seleccion:
            return None

        seleccion = list(seleccion)
        if len(seleccion) > 1:
            raise forms.ValidationError('Solo puedes marcar una jefatura en "Depende directamente de".')
        return seleccion[0]

    def save(self, commit=True):
        perfil = super().save(commit=False)
        if perfil.cargo_estandar and not (perfil.nombre_cargo or '').strip():
            perfil.nombre_cargo = perfil.cargo_estandar.nombre
        nivel_educacional = self.cleaned_data.get('nivel_educacional') or ''
        perfil.area_clave_asignacion = perfil.gerencia or ''
        perfil.nivel_estudios_valor = (
            list(NIVELES_EDUCACIONALES_MAP.keys()).index(nivel_educacional) + 1
            if nivel_educacional in NIVELES_EDUCACIONALES_MAP
            else None
        )
        perfil.nivel_estudios_descripcion = NIVELES_EDUCACIONALES_MAP.get(nivel_educacional, '')
        perfil.nivel_ingles_valor = 1 if self.cleaned_data.get('requiere_ingles') else 0
        perfil.nivel_ingles_descripcion = 'Requiere ingles' if self.cleaned_data.get('requiere_ingles') else 'No requiere'
        perfil.experiencia_total_valor = None
        perfil.experiencia_area_valor = None
        perfil.experiencia_cargo_valor = None
        perfil.experiencia_total_descripcion = (self.cleaned_data.get('experiencia_requerida') or '').strip()
        perfil.observaciones_requisitos = (self.cleaned_data.get('requisitos_adicionales') or '').strip()

        if commit:
            perfil.save()
            self.save_m2m()
            total_directos = perfil.colaboradores_a_cargo.count()
            campos_update = ['n_supervisados_directos', 'updated_at']
            perfil.n_supervisados_directos = total_directos
            if not perfil.total_personal_supervisado:
                perfil.total_personal_supervisado = total_directos
                campos_update.append('total_personal_supervisado')
            perfil.save(update_fields=campos_update)
        return perfil


class PerfilCargoObjetivoEspecificoForm(forms.ModelForm):
    class Meta:
        model = PerfilCargoObjetivoEspecifico
        fields = ['accion', 'resultado_esperado', 'orden']
        widgets = {
            'accion': forms.Textarea(attrs={'rows': 2}),
            'resultado_esperado': forms.Textarea(attrs={'rows': 2}),
            'orden': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form_fields(self)


class PerfilCargoFuncionPrincipalForm(forms.ModelForm):
    class Meta:
        model = PerfilCargoFuncionPrincipal
        fields = ['descripcion', 'orden']
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 2}),
            'orden': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form_fields(self)


class PerfilCargoRelacionForm(forms.ModelForm):
    class Meta:
        model = PerfilCargoRelacion
        fields = ['tipo', 'nombre_cargo', 'orden']
        widgets = {
            'tipo': forms.HiddenInput(),
            'orden': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        catalogos = kwargs.pop('catalogos', {}) or {}
        super().__init__(*args, **kwargs)
        _style_form_fields(self)
        self.fields['tipo'].initial = PerfilCargoRelacion.Tipo.SUBROGANTE
        self.fields['nombre_cargo'].label = 'Cargo subrogante'
        _configurar_datalist(self.fields['nombre_cargo'], 'datalist-cargos')
        self.catalogos = catalogos


class PerfilCargoSistemaGestionItemForm(forms.ModelForm):
    class Meta:
        model = PerfilCargoSistemaGestionItem
        fields = ['nombre', 'orden']
        widgets = {
            'orden': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form_fields(self)
        self.fields['nombre'].widget.attrs['placeholder'] = 'Ej: HACCP, BRCGS, SMETA, COC'


class PerfilCargoCompetenciaForm(forms.ModelForm):
    class Meta:
        model = PerfilCargoCompetencia
        fields = ['categoria', 'criterio', 'nivel_esperado', 'descripcion_nivel', 'orden']
        widgets = {
            'criterio': forms.Textarea(attrs={'rows': 2}),
            'descripcion_nivel': forms.Textarea(attrs={'rows': 2}),
            'orden': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form_fields(self)


PerfilCargoObjetivoFormSet = inlineformset_factory(
    PerfilCargo,
    PerfilCargoObjetivoEspecifico,
    form=PerfilCargoObjetivoEspecificoForm,
    formset=OrderedInlineFormSet,
    extra=1,
    can_delete=True,
)
PerfilCargoFuncionFormSet = inlineformset_factory(
    PerfilCargo,
    PerfilCargoFuncionPrincipal,
    form=PerfilCargoFuncionPrincipalForm,
    formset=OrderedInlineFormSet,
    extra=1,
    can_delete=True,
)
PerfilCargoRelacionFormSet = inlineformset_factory(
    PerfilCargo,
    PerfilCargoRelacion,
    form=PerfilCargoRelacionForm,
    formset=OrderedInlineFormSet,
    extra=1,
    can_delete=True,
)
PerfilCargoSistemaGestionFormSet = inlineformset_factory(
    PerfilCargo,
    PerfilCargoSistemaGestionItem,
    form=PerfilCargoSistemaGestionItemForm,
    formset=OrderedInlineFormSet,
    extra=1,
    can_delete=True,
)
PerfilCargoCompetenciaFormSet = inlineformset_factory(
    PerfilCargo,
    PerfilCargoCompetencia,
    form=PerfilCargoCompetenciaForm,
    formset=OrderedInlineFormSet,
    extra=1,
    can_delete=True,
)


def construir_perfil_formsets(data=None, instance=None, catalogos=None):
    instance = instance or PerfilCargo()
    formsets = {
        'objetivos': PerfilCargoObjetivoFormSet(data=data, instance=instance, prefix='objetivos'),
        'funciones': PerfilCargoFuncionFormSet(data=data, instance=instance, prefix='funciones'),
        'relaciones': PerfilCargoRelacionFormSet(
            data=data,
            instance=instance,
            prefix='relaciones',
            form_kwargs={'catalogos': catalogos or {}},
        ),
        'sistema_gestion': PerfilCargoSistemaGestionFormSet(data=data, instance=instance, prefix='sig'),
        'competencias': PerfilCargoCompetenciaFormSet(data=data, instance=instance, prefix='competencias'),
    }
    return formsets


class ColaboradorForm(forms.ModelForm):
    no_recomendable = forms.BooleanField(
        required=False,
        label='No recomendable',
        help_text='Al marcarlo, el colaborador quedara bloqueado y aparecera en la lista de bloqueados.',
    )
    perfil_auto_detectado = forms.CharField(
        required=False,
        disabled=True,
        label='Perfil detectado automaticamente',
    )

    class Meta:
        model = Colaborador
        fields = [
            # 1. Personales
            'rut', 'nombres', 'primer_apellido', 'segundo_apellido',
            'codigo_ficha', 'fecha_nacimiento', 'sexo', 'estado_civil', 'nacionalidad',
            'escolaridad', 'titulo_profesional', 'talla_ropa', 'numero_calzado',
            # 2. Contacto y Emergencia
            'email', 'correo_institucional', 'telefono', 'direccion', 'region', 'ciudad', 'comuna', 'sector',
            'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
            # 3. Laborales y Organización
            'cargo', 'cargo_estandar', 'centro_costo', 'area', 'seccion', 'turno', 'tipo_contrato', 'temporada', 'faena',
            'fecha_ingreso', 'fecha_termino_contrato', 'fecha_renovacion_contrato',
            'supervisor_rut', 'supervisor_nombre', 'numero_casillero', 'numero_tarjeta',
            'perfil_cargo', 'modo_asignacion_perfil', 'rol_privado', 'acceso_intranet_habilitado',
            # 4. Previsión, Salud e Imponibles
            'afp', 'sistema_salud', 'isapre', 'es_pensionado', 'tipo_pension',
            'tiene_discapacidad', 'tipo_discapacidad', 'seguro_cesantia', 'trabajo_pesado',
            # 5. Bancarios y Pago
            'banco', 'tipo_cuenta', 'numero_cuenta', 'forma_pago',
            # 6. Fueros, Sindicato y Bloqueos
            'sindicato', 'tiene_fuero', 'motivo_fuero', 'inicio_fuero', 'termino_fuero',
            'foto', 'estado', 'motivo_bloqueo',
        ]
        widgets = {
            'fecha_ingreso': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'fecha_termino_contrato': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'fecha_renovacion_contrato': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'fecha_nacimiento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'inicio_fuero': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'termino_fuero': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'motivo_bloqueo': forms.Textarea(attrs={'rows': 3}),
            'direccion': forms.TextInput(),
            'foto': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
        }

    def __init__(self, *args, **kwargs):
        # Quien edita la ficha, para poder firmar el HistorialEstado cuando
        # marcar "no recomendable" dispara el finiquito.
        self.usuario = kwargs.pop('usuario', None)
        if args and isinstance(args[0], dict):
            # Normalizar datos de formularios o tests que envíen valores en formato texto legible
            data = args[0].copy()
            # Si viene nombre_completo y no vienen nombres/primer_apellido, descomponerlo
            nc = (data.get('nombre_completo') or '').strip()
            if nc and not data.get('nombres'):
                partes = nc.split()
                if len(partes) >= 2:
                    data['nombres'] = partes[0]
                    data['primer_apellido'] = partes[1]
                    if len(partes) >= 3:
                        data['segundo_apellido'] = ' '.join(partes[2:])
                elif len(partes) == 1:
                    data['nombres'] = partes[0]
                    data['primer_apellido'] = ''

            mapeo_normalizaciones = {
                'sexo': {
                    'MASCULINO': 'MASCULINO', 'M': 'MASCULINO', 'HOMBRE': 'MASCULINO',
                    'FEMENINO': 'FEMENINO', 'F': 'FEMENINO', 'MUJER': 'FEMENINO',
                    'OTRO': 'OTRO',
                },
                'estado_civil': {
                    'SOLTERO': 'SOLTERO', 'SOLTERA': 'SOLTERO', 'SOLTERO(A)': 'SOLTERO',
                    'CASADO': 'CASADO', 'CASADA': 'CASADO', 'CASADO(A)': 'CASADO',
                    'VIUDO': 'VIUDO', 'VIUDA': 'VIUDO', 'VIUDO(A)': 'VIUDO',
                    'DIVORCIADO': 'DIVORCIADO', 'DIVORCIADA': 'DIVORCIADO', 'DIVORCIADO(A)': 'DIVORCIADO',
                    'CONVIVIENTE_CIVIL': 'CONVIVIENTE_CIVIL', 'CONVIVIENTE CIVIL': 'CONVIVIENTE_CIVIL',
                },
                'nacionalidad': {
                    'CHILENA': 'CHILENA', 'CHILENO': 'CHILENA', 'CHILE': 'CHILENA',
                    'VENEZOLANA': 'VENEZOLANA', 'VENEZOLANO': 'VENEZOLANA', 'VENEZUELA': 'VENEZOLANA',
                    'COLOMBIANA': 'COLOMBIANA', 'COLOMBIANO': 'COLOMBIANA', 'COLOMBIA': 'COLOMBIANA',
                    'PERUANA': 'PERUANA', 'PERUANO': 'PERUANA', 'PERU': 'PERUANA',
                    'HAITIANA': 'HAITIANA', 'HAITIANO': 'HAITIANA', 'HAITI': 'HAITIANA',
                    'BOLIVIANA': 'BOLIVIANA', 'BOLIVIANO': 'BOLIVIANA', 'BOLIVIA': 'BOLIVIANA',
                    'ECUATORIANA': 'ECUATORIANA', 'ECUATORIANO': 'ECUATORIANA', 'ECUADOR': 'ECUATORIANA',
                    'BRASILEÑA': 'BRASILEÑA', 'BRASILENA': 'BRASILEÑA', 'BRASILERO': 'BRASILEÑA', 'BRASILEÑO': 'BRASILEÑA', 'BRASIL': 'BRASILEÑA',
                    'ARGENTINA': 'ARGENTINA', 'ARGENTINO': 'ARGENTINA',
                    'PARAGUAYA': 'PARAGUAYA', 'PARAGUAYO': 'PARAGUAYA', 'PARAGUAY': 'PARAGUAYA',
                    'URUGUAYA': 'URUGUAYA', 'URUGUAYO': 'URUGUAYA', 'URUGUAY': 'URUGUAYA',
                    'CUBANA': 'CUBANA', 'CUBANO': 'CUBANA', 'CUBA': 'CUBANA',
                    'DOMINICANA': 'DOMINICANA', 'DOMINICANO': 'DOMINICANA', 'REPUBLICA DOMINICANA': 'DOMINICANA',
                    'ESPAÑOLA': 'ESPAÑOLA', 'ESPANOLA': 'ESPAÑOLA', 'ESPAÑOL': 'ESPAÑOLA', 'ESPANOL': 'ESPAÑOLA', 'ESPAÑA': 'ESPAÑOLA', 'ESPANA': 'ESPAÑOLA',
                    'RUSA': 'RUSA', 'RUSO': 'RUSA', 'RUSIA': 'RUSA',
                    'SUDAFRICANA': 'SUDAFRICANA', 'SUDAFRICANO': 'SUDAFRICANA', 'SUDAFRICA': 'SUDAFRICANA',
                    'OTRA': 'OTRA', 'OTRO': 'OTRA',
                },
                'sistema_salud': {
                    'FONASA': 'FONASA',
                    'ISAPRE': 'ISAPRE',
                },
                'afp': {
                    'CAPITAL': 'CAPITAL', 'AFP CAPITAL': 'CAPITAL',
                    'CUPRUM': 'CUPRUM', 'AFP CUPRUM': 'CUPRUM',
                    'HABITAT': 'HABITAT', 'AFP HABITAT': 'HABITAT',
                    'MODELO': 'MODELO', 'AFP MODELO': 'MODELO',
                    'PLANVITAL': 'PLANVITAL', 'AFP PLANVITAL': 'PLANVITAL',
                    'PROVIDA': 'PROVIDA', 'AFP PROVIDA': 'PROVIDA',
                    'UNO': 'UNO', 'AFP UNO': 'UNO',
                    'NO_COTIZA': 'NO_COTIZA',
                }
            }
            for campo, mapa in mapeo_normalizaciones.items():
                val = data.get(campo)
                if val:
                    val_str = str(val).strip().upper()
                    if val_str in mapa:
                        data[campo] = mapa[val_str]
                    elif val_str.replace(' ', '_') in mapa:
                        data[campo] = mapa[val_str.replace(' ', '_')]
            args = (data,) + args[1:]
        super().__init__(*args, **kwargs)
        _style_form_fields(self)

        perfiles_qs = PerfilCargo.objects.order_by('nombre_cargo', 'gerencia', 'area')
        if self.instance and self.instance.perfil_cargo_id:
            perfiles_qs = perfiles_qs.filter(Q(activo=True) | Q(pk=self.instance.perfil_cargo_id))
        else:
            perfiles_qs = perfiles_qs.filter(activo=True)
        self.fields['perfil_cargo'].queryset = perfiles_qs
        self.fields['perfil_cargo'].required = False
        self.fields['perfil_cargo'].help_text = 'Obligatorio cuando el modo es Manual.'
        if 'faena' in self.fields:
            self.fields['faena'].queryset = Faena.objects.filter(activo=True).order_by('orden', 'nombre')
            self.fields['faena'].empty_label = 'Selecciona una Faena / Planta'
            self.fields['faena'].required = False
            self.fields['faena'].widget.attrs.update({'class': BASE_INPUT_CLASS})
        self.fields['rol_privado'].required = False
        self.fields['rol_privado'].label = 'Rol privado'
        self.fields['rol_privado'].help_text = (
            'Si se marca, la ficha no sera actualizada ni auto-finiquitada por cargas masivas.'
        )
        self.fields['acceso_intranet_habilitado'].required = False
        self.fields['acceso_intranet_habilitado'].label = 'Acceso intranet habilitado'
        self.fields['acceso_intranet_habilitado'].help_text = (
            'Si se desmarca, no podra iniciar sesion en intranet aunque tenga cuenta creada.'
        )
        self.fields['modo_asignacion_perfil'].required = False
        self.fields['modo_asignacion_perfil'].initial = (
            self.instance.modo_asignacion_perfil
            if self.instance and self.instance.pk
            else Colaborador.ModoAsignacionPerfil.AUTO
        )
        self.fields['modo_asignacion_perfil'].help_text = 'En Automatico se resuelve segun Cargo + Area, y si existe, tambien Seccion.'
        self.fields['perfil_auto_detectado'].help_text = (
            'Vista previa del perfil que se asignara si el modo queda en Automatico.'
        )
        self.fields['foto'].required = False
        self.fields['foto'].help_text = 'Carga una foto individual para directorio y organigrama.'

        # Nombres separados obligatorios
        if 'nombres' in self.fields:
            self.fields['nombres'].required = True
        if 'primer_apellido' in self.fields:
            self.fields['primer_apellido'].required = True
            self.fields['primer_apellido'].label = 'Apellido Paterno'
        if 'segundo_apellido' in self.fields:
            self.fields['segundo_apellido'].required = False
            self.fields['segundo_apellido'].label = 'Apellido Materno'

        # Campos opcionales con valores iniciales por defecto
        opcionales = [
            ('tipo_pension', Colaborador.TipoPension.NO),
            ('tipo_discapacidad', Colaborador.TipoDiscapacidad.NO),
            ('forma_pago', Colaborador.FormaPago.TRANSFERENCIA),
            ('seguro_cesantia', True),
            ('trabajo_pesado', False),
            ('tiene_fuero', False),
            ('sexo', None),
            ('estado_civil', None),
            ('nacionalidad', Colaborador.Nacionalidad.CHILENA),
            ('afp', None),
            ('sistema_salud', None),
            ('isapre', None),
            ('banco', None),
            ('tipo_cuenta', None),
        ]
        for campo, default_val in opcionales:
            if campo in self.fields:
                self.fields[campo].required = False
                if default_val is not None and not (self.instance and self.instance.pk and getattr(self.instance, campo, None)):
                    self.fields[campo].initial = default_val

        self.fields['rut'].widget.attrs.update(
            {
                'data-rut-input': 'true',
                'autocomplete': 'off',
                'placeholder': 'Ej: 12.345.678-5',
            }
        )

        if self.instance and self.instance.pk:
            self.fields['rut'].disabled = True
            self.fields['rut'].help_text = 'El RUT no se edita para evitar duplicar registros.'
            self.fields['no_recomendable'].initial = self.instance.esta_bloqueado

            # Si nombres o apellidos vienen vacíos en la instancia pero hay nombre_completo, descomponer
            if not self.instance.nombres and not self.instance.primer_apellido and self.instance.nombre_completo:
                partes = self.instance.nombre_completo.split()
                if len(partes) >= 2:
                    self.initial.setdefault('nombres', partes[0])
                    self.initial.setdefault('primer_apellido', partes[1])
                    if len(partes) >= 3:
                        self.initial.setdefault('segundo_apellido', ' '.join(partes[2:]))
                elif len(partes) == 1:
                    self.initial.setdefault('nombres', partes[0])

        # Selectores desde modelos maestros si existen
        gerencias = list(GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre'))
        if gerencias and 'area' in self.fields:
            current_area = getattr(self.instance, 'area', None) or self.initial.get('area')
            choices_area = [('', 'Selecciona una Gerencia / Área')] + [(g.nombre, g.nombre) for g in gerencias]
            if current_area and current_area not in [g.nombre for g in gerencias]:
                choices_area.append((current_area, current_area))
            self.fields['area'].widget = forms.Select(choices=choices_area, attrs={'class': BASE_INPUT_CLASS})

        secciones = list(Seccion.objects.filter(activo=True).order_by('nombre'))
        if secciones and 'seccion' in self.fields:
            current_sec = getattr(self.instance, 'seccion', None) or self.initial.get('seccion')
            choices_sec = [('', 'Selecciona una Sección')] + [(s.nombre, str(s)) for s in secciones]
            if current_sec and current_sec not in [s.nombre for s in secciones]:
                choices_sec.append((current_sec, current_sec))
            self.fields['seccion'].widget = forms.Select(choices=choices_sec, attrs={'class': BASE_INPUT_CLASS})

        cargos = list(CargoEstandar.objects.filter(activo=True).order_by('nombre'))
        if cargos and 'cargo' in self.fields:
            current_cargo = getattr(self.instance, 'cargo', None) or self.initial.get('cargo')
            choices_cargo = [('', 'Selecciona un Cargo')] + [(c.nombre, c.nombre) for c in cargos]
            if current_cargo and current_cargo not in [c.nombre for c in cargos]:
                choices_cargo.append((current_cargo, current_cargo))
            self.fields['cargo'].widget = forms.Select(choices=choices_cargo, attrs={'class': BASE_INPUT_CLASS})

        turnos = list(Turno.objects.filter(activo=True).order_by('nombre_turno'))
        if turnos and 'turno' in self.fields:
            current_turno = getattr(self.instance, 'turno', None) or self.initial.get('turno')
            choices_turno = [('', 'Selecciona un Turno')] + [(t.nombre_turno, str(t)) for t in turnos]
            if current_turno and current_turno not in [t.nombre_turno for t in turnos]:
                choices_turno.append((current_turno, current_turno))
            self.fields['turno'].widget = forms.Select(choices=choices_turno, attrs={'class': BASE_INPUT_CLASS})

        centros = list(CentroCosto.objects.filter(activo=True).order_by('codigo', 'nombre'))
        if centros and 'centro_costo' in self.fields:
            current_cc = getattr(self.instance, 'centro_costo', None) or self.initial.get('centro_costo')
            choices_cc = [('', 'Selecciona un Centro de Costo')] + [(cc.codigo, str(cc)) for cc in centros]
            if current_cc and current_cc not in [cc.codigo for cc in centros]:
                choices_cc.append((current_cc, current_cc))
            self.fields['centro_costo'].widget = forms.Select(choices=choices_cc, attrs={'class': BASE_INPUT_CLASS})

        tipos_contrato = list(TipoContrato.objects.filter(activo=True).order_by('nombre'))
        if tipos_contrato and 'tipo_contrato' in self.fields:
            current_tc = getattr(self.instance, 'tipo_contrato', None) or self.initial.get('tipo_contrato')
            choices_tc = [('', 'Selecciona un Tipo de Contrato')] + [(tc.nombre, tc.nombre) for tc in tipos_contrato]
            if current_tc and current_tc not in [tc.nombre for tc in tipos_contrato]:
                choices_tc.append((current_tc, current_tc))
            self.fields['tipo_contrato'].widget = forms.Select(choices=choices_tc, attrs={'class': BASE_INPUT_CLASS})

        regiones = list(Region.objects.filter(activo=True).order_by('orden', 'nombre'))
        if regiones and 'region' in self.fields:
            current_reg = getattr(self.instance, 'region', None) or self.initial.get('region')
            choices_reg = [('', 'Selecciona una Región')] + [(r.nombre, str(r)) for r in regiones]
            if current_reg and current_reg not in [r.nombre for r in regiones]:
                choices_reg.append((current_reg, current_reg))
            self.fields['region'].widget = forms.Select(choices=choices_reg, attrs={'class': BASE_INPUT_CLASS})

        ciudades = list(Ciudad.objects.filter(activo=True).order_by('nombre'))
        if ciudades and 'ciudad' in self.fields:
            current_ciudad = getattr(self.instance, 'ciudad', None) or self.initial.get('ciudad')
            choices_ciudad = [('', 'Selecciona una Ciudad')] + [(c.nombre, c.nombre) for c in ciudades]
            if current_ciudad and current_ciudad not in [c.nombre for c in ciudades]:
                choices_ciudad.append((current_ciudad, current_ciudad))
            self.fields['ciudad'].widget = forms.Select(choices=choices_ciudad, attrs={'class': BASE_INPUT_CLASS})

        comunas = list(Comuna.objects.filter(activo=True).order_by('nombre'))
        if comunas and 'comuna' in self.fields:
            current_comuna = getattr(self.instance, 'comuna', None) or self.initial.get('comuna')
            choices_comuna = [('', 'Selecciona una Comuna')] + [(c.nombre, str(c)) for c in comunas]
            if current_comuna and current_comuna not in [c.nombre for c in comunas]:
                choices_comuna.append((current_comuna, current_comuna))
            self.fields['comuna'].widget = forms.Select(choices=choices_comuna, attrs={'class': BASE_INPUT_CLASS})

        sectores = list(Sector.objects.filter(activo=True).order_by('nombre'))
        if sectores and 'sector' in self.fields:
            current_sec = getattr(self.instance, 'sector', None) or self.initial.get('sector')
            choices_sec = [('', 'Selecciona un Sector')] + [(s.nombre, str(s)) for s in sectores]
            if current_sec and current_sec not in [s.nombre for s in sectores]:
                choices_sec.append((current_sec, current_sec))
            self.fields['sector'].widget = forms.Select(choices=choices_sec, attrs={'class': BASE_INPUT_CLASS})

        tallas = list(TallaRopa.objects.filter(activo=True).order_by('orden', 'nombre'))
        if tallas and 'talla_ropa' in self.fields:
            current_talla = getattr(self.instance, 'talla_ropa', None) or self.initial.get('talla_ropa')
            choices_talla = [('', 'Selecciona Talla')] + [(t.nombre, t.nombre) for t in tallas]
            if current_talla and current_talla not in [t.nombre for t in tallas]:
                choices_talla.append((current_talla, current_talla))
            self.fields['talla_ropa'].widget = forms.Select(choices=choices_talla, attrs={'class': BASE_INPUT_CLASS})

        if 'escolaridad' in self.fields:
            from apps.administracion_finanzas.personas.models import Candidato
            current_esc = getattr(self.instance, 'escolaridad', None) or self.initial.get('escolaridad')
            choices_esc = [('', 'Selecciona un nivel')] + list(Candidato.ESCOLARIDAD_OPCIONES)
            if current_esc and current_esc not in [c[0] for c in choices_esc]:
                choices_esc.append((current_esc, current_esc))
            self.fields['escolaridad'].widget = forms.Select(choices=choices_esc, attrs={'class': BASE_INPUT_CLASS})

        if 'titulo_profesional' in self.fields:
            self.fields['titulo_profesional'].widget.attrs.update({
                'placeholder': 'Ej: Técnico Agrícola, Contador, Ingeniero, etc.',
            })

        self.fields['perfil_auto_detectado'].initial = self._resolver_etiqueta_perfil_auto()
        self.fields['perfil_auto_detectado'].widget.attrs.update({
            'class': BASE_INPUT_CLASS + ' bg-slate-100 cursor-not-allowed text-slate-600 font-medium',
        })

    def _resolver_dato_bound(self, field_name, fallback=''):
        if self.is_bound:
            return self.data.get(self.add_prefix(field_name), fallback)
        return getattr(self.instance, field_name, None) or self.initial.get(field_name, fallback)

    def _resolver_etiqueta_perfil_auto(self):
        cargo = self._resolver_dato_bound('cargo')
        area = normalizar_gerencia_oficial(self._resolver_dato_bound('area'))
        seccion = normalizar_seccion_estandar(self._resolver_dato_bound('seccion'))
        perfil = resolver_perfil_cargo_activo(cargo, area, seccion)
        if perfil:
            return str(perfil)
        return 'Sin coincidencia automatica'

    def clean_rut(self):
        if self.instance and self.instance.pk:
            return self.instance.pk

        rut_raw = self.cleaned_data.get('rut')
        if not es_rut_valido(rut_raw):
            raise forms.ValidationError('Ingresa un RUT valido.')
        rut = formatear_rut(rut_raw)
        if Colaborador.objects.filter(rut__in=rut_variantes(rut)).exists():
            raise forms.ValidationError('Ya existe un colaborador con este RUT.')
        return rut

    def clean_telefono(self):
        telefono_raw = self.cleaned_data.get('telefono')
        if not telefono_raw:
            return None
        telefono = normalizar_telefono_chile(telefono_raw)
        return telefono or telefono_raw.strip()

    def clean_contacto_emergencia_telefono(self):
        telefono_raw = self.cleaned_data.get('contacto_emergencia_telefono')
        if not telefono_raw:
            return None
        telefono = normalizar_telefono_chile(telefono_raw)
        return telefono or telefono_raw.strip()

    def clean(self):
        cleaned_data = super().clean()
        nombres = (cleaned_data.get('nombres') or '').strip()
        paterno = (cleaned_data.get('primer_apellido') or '').strip()
        materno = (cleaned_data.get('segundo_apellido') or '').strip()

        partes_nombre = [p for p in [nombres, paterno, materno] if p]
        nombre_completo = " ".join(partes_nombre).strip()
        if nombre_completo:
            cleaned_data['nombre_completo'] = nombre_completo

        # Sincronizar flags de pension y discapacidad
        tipo_pension = cleaned_data.get('tipo_pension')
        cleaned_data['es_pensionado'] = bool(tipo_pension and tipo_pension != Colaborador.TipoPension.NO)

        tipo_disc = cleaned_data.get('tipo_discapacidad')
        cleaned_data['tiene_discapacidad'] = bool(tipo_disc and tipo_disc != Colaborador.TipoDiscapacidad.NO)

        cleaned_data['area'] = normalizar_gerencia_oficial(cleaned_data.get('area')) or None
        cleaned_data['seccion'] = normalizar_seccion_estandar(cleaned_data.get('seccion')) or None
        no_recomendable = cleaned_data.get('no_recomendable')
        motivo = (cleaned_data.get('motivo_bloqueo') or '').strip()
        modo_asignacion = cleaned_data.get('modo_asignacion_perfil') or Colaborador.ModoAsignacionPerfil.AUTO

        if modo_asignacion == Colaborador.ModoAsignacionPerfil.MANUAL and not cleaned_data.get('perfil_cargo'):
            self.add_error('perfil_cargo', 'Selecciona un perfil cuando el modo de asignacion es Manual.')

        if modo_asignacion == Colaborador.ModoAsignacionPerfil.AUTO:
            cleaned_data['perfil_cargo'] = resolver_perfil_cargo_activo(
                cleaned_data.get('cargo'),
                cleaned_data.get('area'),
                cleaned_data.get('seccion'),
            )

        # La casilla es el único control del bloqueo. Marcarla es una
        # desvinculación: la ficha queda finiquitada, así que se fuerza el
        # estado en vez de dejar que el select diga Vigente y contradiga al
        # badge de bloqueado.
        if no_recomendable:
            if not motivo:
                cleaned_data['motivo_bloqueo'] = 'Marcado como no recomendable desde mantenedor.'
            cleaned_data['estado'] = Colaborador.Estado.FINIQUITADO

        # Si la ficha pasa a FINIQUITADO y no se indicó fecha de término, asignar fecha de hoy
        if cleaned_data.get('estado') == Colaborador.Estado.FINIQUITADO and not cleaned_data.get('fecha_termino_contrato'):
            cleaned_data['fecha_termino_contrato'] = date.today()

        # Datos bancarios (estándar reclutamiento): número sin espacios, Cuenta RUT sin DV
        # con BancoEstado, y tipo/número obligatorios cuando se elige banco
        from apps.administracion_finanzas.rrhh.cuenta_bancaria import aplicar_reglas_cuenta_bancaria
        rut = cleaned_data.get('rut') or getattr(self.instance, 'rut', '')
        for campo, mensaje in aplicar_reglas_cuenta_bancaria(cleaned_data, rut=rut):
            if campo in self.fields:
                self.add_error(campo, mensaje)

        return cleaned_data

    def save(self, commit=True):
        colaborador = super().save(commit=False)
        no_recomendable = bool(self.cleaned_data.get('no_recomendable'))
        estado_anterior = (
            Colaborador.objects.filter(pk=colaborador.pk).values_list('estado', flat=True).first()
            if colaborador.pk
            else None
        )

        nombre_completo = self.cleaned_data.get('nombre_completo')
        if nombre_completo:
            colaborador.nombre_completo = nombre_completo

        if no_recomendable:
            # guardar=False porque el save() de abajo persiste la ficha
            # completa de una sola vez; acá solo se aplica la regla en memoria
            # (finiquito + fecha de término).
            colaborador.marcar_no_recomendable(
                colaborador.motivo_bloqueo or 'Marcado como no recomendable desde mantenedor.',
                guardar=False,
            )
        else:
            colaborador.bloqueado = False
            colaborador.motivo_bloqueo = ''

        if commit:
            colaborador.save()
            self.save_m2m()
            if no_recomendable and estado_anterior is not None:
                colaborador.registrar_transicion_estado(
                    estado_anterior,
                    colaborador.motivo_bloqueo,
                    usuario=self.usuario,
                )
            elif estado_anterior is not None and estado_anterior != colaborador.estado:
                motivo_transicion = (
                    'Finiquito de contrato desde mantenedor'
                    if colaborador.estado == Colaborador.Estado.FINIQUITADO
                    else 'Reactivación de contrato a Vigente'
                )
                colaborador.registrar_transicion_estado(
                    estado_anterior,
                    motivo_transicion,
                    usuario=self.usuario,
                )
        return colaborador


class GerenciaAreaForm(forms.ModelForm):
    class Meta:
        model = GerenciaArea
        fields = ['nombre', 'codigo', 'orden', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: Gerencia Operaciones'}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: GOP'}),
            'orden': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class SeccionForm(forms.ModelForm):
    class Meta:
        model = Seccion
        fields = ['nombre', 'gerencia', 'codigo', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: Molienda'}),
            'gerencia': forms.Select(attrs={'class': BASE_INPUT_CLASS}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: SEC-01'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Toda seccion cuelga de una gerencia: sin eso la jerarquia queda trunca
        # y la seccion no se puede ofrecer en las solicitudes de dotacion.
        self.fields['gerencia'].required = True
        self.fields['gerencia'].empty_label = 'Selecciona una Gerencia / Área'
        self.fields['gerencia'].queryset = GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre')


class TurnoForm(forms.ModelForm):
    class Meta:
        model = Turno
        fields = ['nombre_turno', 'entrada_teorica', 'salida_teorica', 'minutos_colacion', 'holgura_atraso', 'activo']
        widgets = {
            'nombre_turno': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: TURNO DIA A'}),
            'entrada_teorica': forms.TimeInput(format='%H:%M', attrs={'class': BASE_INPUT_CLASS, 'type': 'time'}),
            'salida_teorica': forms.TimeInput(format='%H:%M', attrs={'class': BASE_INPUT_CLASS, 'type': 'time'}),
            'minutos_colacion': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 0}),
            'holgura_atraso': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class CentroCostoForm(forms.ModelForm):
    gerencias = forms.ModelMultipleChoiceField(
        queryset=GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre'),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={
            'class': CHECKBOX_CLASS,
        }),
        help_text='Selecciona una o más gerencias asociadas a este centro de costo.'
    )

    class Meta:
        model = CentroCosto
        fields = ['codigo', 'nombre', 'gerencias', 'activo']
        widgets = {
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: CC-100'}),
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: Planta Puerto Montt'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class CargoEstandarForm(forms.ModelForm):
    class Meta:
        model = CargoEstandar
        fields = ['nombre', 'seccion', 'aliases', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: OPERARIO DE PLANTA'}),
            'seccion': forms.Select(attrs={'class': BASE_INPUT_CLASS}),
            'aliases': forms.Textarea(attrs={'class': TEXTAREA_CLASS, 'rows': 3, 'placeholder': 'Alias separados por coma o saltos de línea (ej: OPERARIO, OP PLANTA)'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Todo cargo cuelga de una seccion, y esa seccion de una gerencia: es la
        # jerarquia que despues consumen las solicitudes de dotacion y la ETL.
        self.fields['seccion'].required = True
        self.fields['seccion'].empty_label = 'Selecciona una Sección'
        self.fields['seccion'].queryset = (
            Seccion.objects.filter(activo=True)
            .select_related('gerencia')
            .order_by('gerencia__orden', 'gerencia__nombre', 'nombre')
        )


class TipoContratoForm(forms.ModelForm):
    class Meta:
        model = TipoContrato
        fields = ['nombre', 'codigo', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: INDEFINIDO'}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: IND'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class RegionForm(forms.ModelForm):
    class Meta:
        model = Region
        fields = ['nombre', 'codigo', 'orden', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: REGION DE LOS LAGOS'}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: X o 10'}),
            'orden': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 1}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class CiudadForm(forms.ModelForm):
    class Meta:
        model = Ciudad
        fields = ['nombre', 'region', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: PUERTO MONTT'}),
            'region': forms.Select(attrs={'class': BASE_INPUT_CLASS}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class ComunaForm(forms.ModelForm):
    class Meta:
        model = Comuna
        fields = ['nombre', 'ciudad', 'codigo', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: LLANQUIHUE'}),
            'ciudad': forms.Select(attrs={'class': BASE_INPUT_CLASS}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: 10107'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class SectorForm(forms.ModelForm):
    class Meta:
        model = Sector
        fields = ['nombre', 'comuna', 'codigo', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: ALERCE'}),
            'comuna': forms.Select(attrs={'class': BASE_INPUT_CLASS}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: SEC-01'}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class TallaRopaForm(forms.ModelForm):
    class Meta:
        model = TallaRopa
        fields = ['nombre', 'orden', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: XL o 46'}),
            'orden': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }


class FaenaForm(forms.ModelForm):
    temporada = forms.ModelChoiceField(
        queryset=None,
        required=False,
        empty_label='Selecciona una Temporada',
        widget=forms.Select(attrs={'class': BASE_INPUT_CLASS})
    )

    class Meta:
        model = Faena
        fields = ['temporada', 'nombre', 'codigo', 'descripcion', 'orden', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: PLANTA CENTRAL'}),
            'codigo': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: PC'}),
            'descripcion': forms.TextInput(attrs={'class': BASE_INPUT_CLASS, 'placeholder': 'Ej: Faena y planta principal de procesos'}),
            'orden': forms.NumberInput(attrs={'class': BASE_INPUT_CLASS, 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': CHECKBOX_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.administracion_finanzas.personas.models import Temporada
        self.fields['temporada'].queryset = Temporada.objects.all().order_by('-fecha_inicio')
        if not self.instance.pk and 'temporada' not in self.initial:
            temp_def = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
            if temp_def:
                self.initial['temporada'] = temp_def

    def clean_temporada(self):
        temp = self.cleaned_data.get('temporada')
        if not temp:
            from apps.administracion_finanzas.personas.models import Temporada
            temp = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()
            if not temp:
                from datetime import date
                temp = Temporada.objects.create(
                    nombre='TEMPORADA BASE',
                    fecha_inicio=date.today(),
                    estado='EN_CURSO',
                    es_vigente_defecto=True
                )
        return temp



