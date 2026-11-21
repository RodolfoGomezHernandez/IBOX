from django.utils import timezone
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from .models import SolicitudDotacion, SolicitudSeccion, Candidato, ResponsableCharla, Temporada
from .telefono import normalizar_telefono_chile
from .validaciones import (
    normalizar_rut,
    normalizar_texto_etl,
)

class SolicitudDotacionForm(forms.ModelForm):
    class Meta:
        model = SolicitudDotacion
        fields = [
            'temporada', 'faena', 'area', 'seccion', 'cargo', 'turno',
            'tipo_contrato', 'centro_costo',
            'cantidad', 'cantidad_requerida', 'fecha_necesidad', 'motivo', 'observaciones', 'responsable_charla',
        ]
        widgets = {
            'cantidad': forms.NumberInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'min': 1}),
            'cantidad_requerida': forms.NumberInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'min': 1, 'placeholder': 'Igual al cupo'}),
            'fecha_necesidad': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'type': 'date'}),
            'motivo': forms.Textarea(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'rows': 3, 'placeholder': 'Describa el motivo del requerimiento...'}),
            'observaciones': forms.Textarea(attrs={'class': 'w-full p-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-blue-500', 'rows': 2, 'placeholder': 'Observaciones de este cargo (opcional)'}),
        }

    def clean_observaciones(self):
        # Estándar ETL: mayúsculas y sin caracteres especiales.
        return normalizar_texto_etl(self.cleaned_data.get('observaciones') or '', permitir_guion_punto=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.administracion_finanzas.rrhh.models import (
            GerenciaArea, Seccion, Turno, CargoEstandar, Faena,
            TipoContrato, CentroCosto,
        )

        # Las subclases de ingreso por sección (encabezado y líneas de cargo)
        # usan solo una parte de los campos: cada bloque configura su campo
        # únicamente si está presente.
        campos = self.fields

        # Selector de Temporada
        if 'temporada' in campos:
            campos['temporada'].queryset = Temporada.objects.all().order_by('-fecha_inicio')
            campos['temporada'].empty_label = 'Selecciona una Temporada / Campaña (Opcional)'
            campos['temporada'].required = False
            campos['temporada'].widget.attrs.update({
                'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500',
                'id': 'id_temporada'
            })
            if not self.instance.pk and 'temporada' not in self.initial:
                temp_def = Temporada.objects.filter(es_vigente_defecto=True).first()
                if temp_def:
                    self.initial['temporada'] = temp_def

        # 0. Selector de Faena acotado a la Temporada de la Solicitud. Si el
        # formulario viene enviado se usa la temporada elegida, para no
        # rechazar faenas de una temporada distinta a la vigente por defecto.
        if 'faena' in campos:
            temp_sol = None
            if self.is_bound and 'temporada' in campos:
                temp_enviada = self.data.get(self.add_prefix('temporada'))
                if temp_enviada and str(temp_enviada).isdigit():
                    temp_sol = Temporada.objects.filter(pk=temp_enviada).first()
            if not temp_sol:
                temp_sol = getattr(self.instance, 'temporada', None) or self.initial.get('temporada')
            if not temp_sol and not self.instance.pk:
                temp_sol = Temporada.objects.filter(es_vigente_defecto=True).first() or Temporada.objects.first()

            faena_qs = Faena.objects.filter(activo=True)
            if temp_sol:
                faena_qs = faena_qs.filter(temporada=temp_sol)
            campos['faena'].queryset = faena_qs.order_by('orden', 'nombre')
            campos['faena'].empty_label = 'Selecciona una Faena / Planta'
            campos['faena'].required = False
            campos['faena'].widget.attrs.update({
                'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500',
                'id': 'id_faena'
            })

        # Selector de Responsable de Charla
        if 'responsable_charla' in campos:
            campos['responsable_charla'].queryset = ResponsableCharla.objects.filter(activo=True).order_by('nombre')
            campos['responsable_charla'].empty_label = 'Selecciona un Responsable de Charla (Opcional)'
            campos['responsable_charla'].required = False
            campos['responsable_charla'].widget.attrs.update({
                'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500',
                'id': 'id_responsable_charla'
            })

        # Todos los campos principales son obligatorios
        for nombre in (
            'area', 'seccion', 'cargo', 'turno', 'cantidad',
            'fecha_necesidad', 'tipo_contrato', 'centro_costo',
        ):
            if nombre in campos:
                campos[nombre].required = True

        # 1. Selector de Área / Gerencia
        if 'area' in campos:
            gerencias = list(GerenciaArea.objects.filter(activo=True).order_by('orden', 'nombre'))
            if gerencias:
                choices_area = [('', 'Selecciona una Gerencia / Área')] + [(g.nombre, g.nombre) for g in gerencias]
                campos['area'].widget = forms.Select(choices=choices_area, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_area'})
            else:
                campos['area'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: Gerencia Operaciones', 'id': 'id_area'})

        # 2. Selector de Sección (Dependiente de Gerencia)
        if 'seccion' in campos:
            secciones = list(Seccion.objects.filter(activo=True).select_related('gerencia').order_by('nombre'))
            if secciones:
                choices_seccion = [('', 'Selecciona una Sección')] + [(s.nombre, s.nombre) for s in secciones]
                campos['seccion'].widget = forms.Select(choices=choices_seccion, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_seccion'})
            else:
                campos['seccion'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: Bodega', 'id': 'id_seccion'})

        # 3. Selector de Cargo
        if 'cargo' in campos:
            cargos = list(CargoEstandar.objects.filter(activo=True).order_by('nombre'))
            if cargos:
                choices_cargo = [('', 'Selecciona un Cargo')] + [(c.nombre, c.nombre) for c in cargos]
                campos['cargo'].widget = forms.Select(choices=choices_cargo, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_cargo'})
            else:
                campos['cargo'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: Operario de Bodega', 'id': 'id_cargo'})

        # 4. Selector de Turno
        if 'turno' in campos:
            turnos = list(Turno.objects.filter(activo=True).order_by('nombre_turno'))
            if turnos:
                choices_turno = [('', 'Selecciona un Turno')] + [(t.nombre_turno, t.nombre_turno) for t in turnos]
                campos['turno'].widget = forms.Select(choices=choices_turno, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_turno'})
            else:
                campos['turno'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: Turno A', 'id': 'id_turno'})

        # 5. Selector de Tipo de Contrato
        if 'tipo_contrato' in campos:
            tipos = list(TipoContrato.objects.filter(activo=True).order_by('nombre'))
            if tipos:
                choices_tipo = [('', 'Selecciona un Tipo de Contrato')] + [(t.nombre, t.nombre) for t in tipos]
                campos['tipo_contrato'].widget = forms.Select(choices=choices_tipo, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_tipo_contrato'})
            else:
                campos['tipo_contrato'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: Obra o Faena', 'id': 'id_tipo_contrato'})

        # 6. Selector de Centro de Costo. Se guarda el codigo, que es lo que
        # usa la ficha; la etiqueta muestra codigo y nombre para poder elegirlo.
        # Si el catalogo esta vacio el control cae a texto libre: el campo
        # sigue siendo obligatorio, pero no hay contra que validarlo hasta que
        # se pueble CentroCosto.
        if 'centro_costo' in campos:
            centros = list(CentroCosto.objects.filter(activo=True).order_by('codigo'))
            if centros:
                choices_cc = [('', 'Selecciona un Centro de Costo')] + [
                    (c.codigo, f'{c.codigo} - {c.nombre}' if c.nombre and c.nombre != c.codigo else c.codigo)
                    for c in centros
                ]
                campos['centro_costo'].widget = forms.Select(choices=choices_cc, attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500', 'id': 'id_centro_costo'})
            else:
                campos['centro_costo'].widget.attrs.update({'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500', 'placeholder': 'Ej: 02-01-04', 'id': 'id_centro_costo'})

    def clean(self):
        """
        Valida la jerarquia Gerencia -> Seccion -> Cargo contra el catalogo.

        La cascada del formulario es solo ayuda visual: los campos del modelo son
        texto libre, asi que sin esta validacion un envio directo podia guardar
        cualquier combinacion. Cuando un catalogo esta vacio no se valida contra
        el (el widget cae a texto libre), para no bloquear instalaciones nuevas.

        Los valores se guardan con el nombre canonico del catalogo, de modo que
        la solicitud no arrastre variantes de escritura hacia la ETL.
        """
        cleaned = super().clean()
        from apps.administracion_finanzas.rrhh.models import (
            GerenciaArea,
            Seccion,
            CargoEstandar,
            Turno,
            TipoContrato,
            CentroCosto,
            normalizar_texto_match,
        )

        area = (cleaned.get('area') or '').strip()
        seccion = (cleaned.get('seccion') or '').strip()
        cargo = (cleaned.get('cargo') or '').strip()
        turno = (cleaned.get('turno') or '').strip()
        tipo_contrato = (cleaned.get('tipo_contrato') or '').strip()
        centro_costo = (cleaned.get('centro_costo') or '').strip()

        gerencia_obj = None
        if area and GerenciaArea.objects.filter(activo=True).exists():
            gerencia_obj = GerenciaArea.objects.filter(
                nombre_normalizado=normalizar_texto_match(area), activo=True
            ).first()
            if gerencia_obj is None:
                self.add_error('area', f'La gerencia / área "{area}" no existe en el catálogo o está inactiva.')
            else:
                cleaned['area'] = gerencia_obj.nombre

        seccion_obj = None
        if seccion and Seccion.objects.filter(activo=True).exists():
            candidatas = Seccion.objects.filter(
                nombre_normalizado=normalizar_texto_match(seccion), activo=True
            )
            # Una seccion sin gerencia asignada es transversal: se acepta bajo
            # cualquier gerencia mientras se regulariza el catalogo.
            seccion_obj = candidatas.filter(gerencia__isnull=True).first()
            if gerencia_obj is not None and seccion_obj is None:
                seccion_obj = candidatas.filter(gerencia=gerencia_obj).first()

            if seccion_obj is None:
                if candidatas.exists() and gerencia_obj is not None:
                    self.add_error(
                        'seccion',
                        f'La sección "{seccion}" no pertenece a {gerencia_obj.nombre}.',
                    )
                else:
                    self.add_error('seccion', f'La sección "{seccion}" no existe en el catálogo o está inactiva.')
            else:
                cleaned['seccion'] = seccion_obj.nombre

        if cargo and CargoEstandar.objects.filter(activo=True).exists():
            candidatos_cargo = CargoEstandar.objects.filter(
                nombre_normalizado=normalizar_texto_match(cargo), activo=True
            )
            candidato_valido = candidatos_cargo.filter(seccion__isnull=False).first()
            if not candidatos_cargo.exists():
                self.add_error('cargo', f'El cargo "{cargo}" no existe en el catálogo o está inactivo.')
            elif candidato_valido is None:
                self.add_error('cargo', f'El cargo "{cargo}" no tiene una sección asignada en el catálogo.')
            else:
                cargo_obj = candidatos_cargo.filter(seccion=seccion_obj).first() if seccion_obj else None
                if cargo_obj is None:
                    cargo_obj = candidato_valido
                cleaned['cargo'] = cargo_obj.nombre

        if turno and Turno.objects.filter(activo=True).exists():
            turno_obj = Turno.objects.filter(
                nombre_normalizado=normalizar_texto_match(turno), activo=True
            ).first()
            if turno_obj is None:
                self.add_error('turno', f'El turno "{turno}" no existe en el catálogo o está inactivo.')
            else:
                cleaned['turno'] = turno_obj.nombre_turno

        if tipo_contrato and TipoContrato.objects.filter(activo=True).exists():
            tipo_obj = TipoContrato.objects.filter(
                nombre_normalizado=normalizar_texto_match(tipo_contrato), activo=True
            ).first()
            if tipo_obj is None:
                self.add_error(
                    'tipo_contrato',
                    f'El tipo de contrato "{tipo_contrato}" no existe en el catálogo o está inactivo.',
                )
            else:
                cleaned['tipo_contrato'] = tipo_obj.nombre

        if centro_costo and CentroCosto.objects.filter(activo=True).exists():
            # Se acepta tanto el codigo como el nombre; siempre se guarda el
            # codigo, que es el formato que usa la ficha en Dotacion.
            cc_normalizado = normalizar_texto_match(centro_costo)
            cc_obj = CentroCosto.objects.filter(activo=True).filter(
                Q(codigo__iexact=cc_normalizado) | Q(nombre_normalizado=cc_normalizado)
            ).first()
            if cc_obj is None:
                self.add_error(
                    'centro_costo',
                    f'El centro de costo "{centro_costo}" no existe en el catálogo o está inactivo.',
                )
            else:
                cleaned['centro_costo'] = cc_obj.codigo

        faena = cleaned.get('faena')
        temporada = cleaned.get('temporada') or getattr(self.instance, 'temporada', None) or self.initial.get('temporada')
        temp_id = temporada.id if hasattr(temporada, 'id') else temporada
        if faena and temp_id and faena.temporada_id != temp_id:
            self.add_error('faena', f"La faena '{faena.nombre}' no corresponde a la temporada de esta solicitud.")

        # El requerido real es la meta; el cupo de citación puede ser mayor
        # para cubrir inasistencias, pero nunca menor.
        if 'cantidad_requerida' in self.fields:
            cupo = cleaned.get('cantidad')
            requerida = cleaned.get('cantidad_requerida')
            if requerida is not None and requerida < 1:
                self.add_error('cantidad_requerida', 'El requerido real debe ser al menos 1.')
            elif requerida and cupo and requerida > cupo:
                self.add_error(
                    'cantidad_requerida',
                    f'El requerido real ({requerida}) no puede superar el cupo de citación ({cupo}).',
                )

        return cleaned


# ==========================================
# INGRESO DE SOLICITUDES POR SECCIÓN
# ==========================================

CAMPOS_ENCABEZADO_SECCION = [
    'temporada', 'faena', 'area', 'seccion', 'fecha_necesidad', 'motivo', 'responsable_charla',
]
CAMPOS_LINEA_CARGO = ['cargo', 'turno', 'tipo_contrato', 'centro_costo', 'cantidad', 'cantidad_requerida', 'observaciones']


class SolicitudSeccionForm(SolicitudDotacionForm):
    """
    Encabezado de la solicitud de una sección (el mandante): lo que comparten
    todos sus cargos. Reutiliza la configuración y la validación de
    `SolicitudDotacionForm` sobre el subconjunto de campos, pero guarda una
    `SolicitudSeccion`.
    """

    class Meta(SolicitudDotacionForm.Meta):
        model = SolicitudSeccion
        fields = CAMPOS_ENCABEZADO_SECCION + ['reclutador']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.contrib.auth.models import User

        campo = self.fields['reclutador']
        campo.queryset = User.objects.filter(groups__name='Reclutamiento', is_active=True).order_by('first_name', 'username')
        campo.label_from_instance = lambda u: u.get_full_name() or u.username
        campo.empty_label = 'Sin reclutador asignado'
        campo.required = False
        campo.widget.attrs.update({
            'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-blue-500',
            'id': 'id_reclutador',
        })


class LineaCargoForm(SolicitudDotacionForm):
    """
    Una línea de cargo dentro de un ingreso por sección. Cada línea válida se
    convierte en una `SolicitudDotacion` independiente.
    """

    class Meta(SolicitudDotacionForm.Meta):
        fields = CAMPOS_LINEA_CARGO

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Los ids fijos del formulario individual (id_cargo, id_turno...) se
        # repetirían en cada línea: se dejan los automáticos del formset.
        for nombre in CAMPOS_LINEA_CARGO:
            attrs = self.fields[nombre].widget.attrs
            attrs.pop('id', None)
            attrs['data-campo-linea'] = nombre


class CargoEdicionForm(SolicitudDotacionForm):
    """
    Edición de un cargo dentro de su sección: solo sus datos propios. Lo
    común (área, sección, fecha, faena, responsable) se edita en la sección.
    """

    class Meta(SolicitudDotacionForm.Meta):
        fields = CAMPOS_LINEA_CARGO


class BaseLineasCargoFormSet(forms.BaseFormSet):
    def clean(self):
        """Rechaza el mismo cargo y turno repetido dentro de un mismo ingreso."""
        if any(self.errors):
            return
        from apps.administracion_finanzas.rrhh.models import normalizar_texto_match

        vistos = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get('DELETE'):
                continue
            llave = (
                normalizar_texto_match(form.cleaned_data.get('cargo') or ''),
                normalizar_texto_match(form.cleaned_data.get('turno') or ''),
            )
            if llave in vistos:
                raise ValidationError(
                    f'El cargo "{form.cleaned_data.get("cargo")}" con turno '
                    f'"{form.cleaned_data.get("turno")}" está repetido. Ajusta la cantidad en una sola línea.'
                )
            vistos.add(llave)


LineasCargoFormSet = forms.formset_factory(
    LineaCargoForm,
    formset=BaseLineasCargoFormSet,
    extra=0,
    min_num=1,
    validate_min=True,
)


def datos_compartidos(origen):
    """
    Datos comunes de una sección en formato de envío de formulario.

    `origen` puede ser una `SolicitudSeccion` o un cargo (`SolicitudDotacion`),
    que conserva una copia de esos mismos datos.
    """
    return {
        'temporada': origen.temporada_id or '',
        'faena': origen.faena_id or '',
        'area': origen.area or '',
        'seccion': origen.seccion or '',
        'fecha_necesidad': origen.fecha_necesidad.isoformat() if origen.fecha_necesidad else '',
        'motivo': origen.motivo or '',
        'responsable_charla': origen.responsable_charla_id or '',
    }


def validar_linea(base, linea, instance=None):
    """
    Valida una línea de cargo junto con los datos de su sección usando el
    formulario individual `SolicitudDotacionForm`.

    Así se aplica exactamente la misma validación que a una solicitud suelta
    (jerarquía Gerencia -> Sección -> Cargo, catálogos y normalización
    canónica). Los errores se trasladan a la línea que los originó.

    Retorna el formulario individual válido, o None si no pasó.
    """
    datos = dict(base)
    for nombre in CAMPOS_LINEA_CARGO:
        valor = linea.cleaned_data.get(nombre)
        datos[nombre] = '' if valor is None else valor
    completo = SolicitudDotacionForm(data=datos, instance=instance)
    if completo.is_valid():
        return completo
    for campo, errores in completo.errors.items():
        destino = campo if campo in linea.fields else None
        for error in errores:
            linea.add_error(destino, error)
    return None


def construir_formularios_por_linea(origen, lineas):
    """
    Valida cada línea del formset contra los datos de la sección.

    `origen` es el formulario de encabezado ya validado o una `SolicitudSeccion`
    existente (al agregar cargos a una sección). Retorna la lista de
    formularios individuales válidos, o None si alguna línea no pasó.
    """
    seccion = origen.instance if isinstance(origen, forms.BaseForm) else origen
    base = datos_compartidos(seccion)

    formularios = []
    hay_errores = False
    for linea in lineas.forms:
        # Las líneas agregadas y dejadas en blanco no generan solicitud
        if linea.empty_permitted and not linea.has_changed():
            continue
        completo = validar_linea(base, linea)
        if completo is None:
            hay_errores = True
        else:
            formularios.append(completo)

    return None if hay_errores else formularios


class CandidatoBaseForm(forms.ModelForm):
    foto_facial_base64 = forms.CharField(widget=forms.HiddenInput(), required=False)
    # Primer nivel de la jerarquia de ubicacion. No se guarda en la ficha: acota
    # las ciudades disponibles y se deduce de la ciudad al reabrir el formulario.
    region = forms.CharField(required=False, label='Región')

    class Meta:
        model = Candidato
        fields = [
            'rut', 'nombres', 'primer_apellido', 'segundo_apellido', 'fecha_nacimiento',
            'sexo', 'estado_civil', 'nacionalidad', 'telefono', 'email',
            'escolaridad', 'titulo_profesional',
            'ciudad', 'comuna', 'sector', 'direccion', 'numero',
            'preferencia_turno',
            'prevision_salud', 'isapre', 'afp', 'es_pensionado', 'tipo_pension',
            'tiene_discapacidad', 'tipo_discapacidad',
            'talla_ropa', 'numero_calzado',
            'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
            'banco', 'tipo_cuenta', 'numero_cuenta',
            'experiencias'
        ]
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import ExperienciaLaboralCatalogo

        for field_name, field in self.fields.items():
            if field_name in ('foto_facial_base64', 'experiencias', 'acepta_politica_privacidad'):
                continue
            existing_class = field.widget.attrs.get('class', '')
            if isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = f"{existing_class} form-select w-full p-2 border rounded-lg bg-white focus:ring-blue-500 focus:border-blue-500".strip()
            elif isinstance(field.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                field.widget.attrs['class'] = f"{existing_class} form-check-input".strip()
            else:
                field.widget.attrs['class'] = f"{existing_class} form-control w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500".strip()

        if 'experiencias' in self.fields:
            self.fields['experiencias'].queryset = ExperienciaLaboralCatalogo.objects.filter(activo=True).order_by('orden', 'nombre')
            self.fields['experiencias'].widget = forms.CheckboxSelectMultiple()
            self.fields['experiencias'].required = False

        if 'fecha_nacimiento' in self.fields:
            self.fields['fecha_nacimiento'].widget = forms.DateInput(
                format='%Y-%m-%d',
                attrs={'class': 'form-control w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500', 'type': 'date'}
            )

        if 'preferencia_turno' in self.fields:
            from .models import Candidato
            self.fields['preferencia_turno'].choices = Candidato.PREFERENCIA_TURNO_OPCIONES
            self.fields['preferencia_turno'].initial = 'INDIFERENTE'
            self.fields['preferencia_turno'].widget.attrs.update({'class': 'form-select w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})

        if 'nacionalidad' in self.fields:
            from .models import Candidato
            self.fields['nacionalidad'].choices = [('', 'Selecciona Nacionalidad')] + list(Candidato.NACIONALIDAD_OPCIONES)
            self.fields['nacionalidad'].widget.attrs.update({'class': 'form-select w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})

        if 'escolaridad' in self.fields:
            from .models import Candidato
            self.fields['escolaridad'].choices = [('', 'Selecciona Nivel de Escolaridad')] + list(Candidato.ESCOLARIDAD_OPCIONES)
            self.fields['escolaridad'].required = False

        if 'titulo_profesional' in self.fields:
            self.fields['titulo_profesional'].required = False
            self.fields['titulo_profesional'].widget.attrs.update({
                'class': 'form-control w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500',
                'placeholder': 'Ej: Técnico Agrícola, Contador, Ingeniero, etc.',
            })

        try:
            from apps.administracion_finanzas.rrhh.models import Region, Ciudad, Comuna, Sector, TallaRopa

            # Ubicación en cascada Región -> Ciudad -> Comuna -> Sector, tomada de
            # la configuración organizacional. La región no se almacena en la
            # ficha: es el primer filtro de la jerarquía.
            clase_select = 'form-select w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'
            regiones = list(Region.objects.filter(activo=True).order_by('orden', 'nombre'))
            if regiones and 'ciudad' in self.fields:
                self.fields['region'].widget = forms.Select(
                    choices=[('', 'Selecciona una Región')] + [(r.nombre, r.nombre) for r in regiones],
                    attrs={'class': clase_select, 'id': 'id_region'},
                )

            ciudades = list(Ciudad.objects.filter(activo=True).order_by('nombre'))
            if ciudades and 'ciudad' in self.fields:
                choices_ciudad = [('', 'Selecciona una Ciudad')] + [(c.nombre, c.nombre) for c in ciudades]
                current_ciudad = getattr(self.instance, 'ciudad', None) or self.initial.get('ciudad')
                if current_ciudad and current_ciudad not in [c.nombre for c in ciudades]:
                    choices_ciudad.append((current_ciudad, current_ciudad))
                self.fields['ciudad'].widget = forms.Select(choices=choices_ciudad, attrs={'class': clase_select, 'id': 'id_ciudad'})

            comunas = list(Comuna.objects.filter(activo=True).order_by('nombre'))
            if comunas and 'comuna' in self.fields:
                choices_comuna = [('', 'Selecciona una Comuna')] + [(c.nombre, str(c)) for c in comunas]
                current_comuna = getattr(self.instance, 'comuna', None) or self.initial.get('comuna')
                if current_comuna and current_comuna not in [c.nombre for c in comunas]:
                    choices_comuna.append((current_comuna, current_comuna))
                self.fields['comuna'].widget = forms.Select(choices=choices_comuna, attrs={'class': clase_select, 'id': 'id_comuna'})

            sectores = list(Sector.objects.filter(activo=True).order_by('nombre'))
            if sectores and 'sector' in self.fields:
                choices_sector = [('', 'Selecciona un Sector *')] + [(s.nombre, str(s)) for s in sectores]
                current_sector = getattr(self.instance, 'sector', None) or self.initial.get('sector')
                if current_sector and current_sector not in [s.nombre for s in sectores]:
                    choices_sector.append((current_sector, current_sector))
                self.fields['sector'].widget = forms.Select(choices=choices_sector, attrs={'class': clase_select, 'id': 'id_sector'})

            tallas = list(TallaRopa.objects.filter(activo=True).order_by('orden', 'nombre'))
            if 'talla_ropa' in self.fields:
                if tallas:
                    choices_talla = [('', 'Selecciona Talla')] + [(t.nombre, t.nombre) for t in tallas]
                else:
                    choices_talla = [('', 'Selecciona Talla')] + [(t, t) for t in ['XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL']]
                current_talla = getattr(self.instance, 'talla_ropa', None) or self.initial.get('talla_ropa')
                if current_talla and current_talla not in [c[0] for c in choices_talla]:
                    choices_talla.append((current_talla, current_talla))
                self.fields['talla_ropa'].widget = forms.Select(choices=choices_talla, attrs={'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})
                self.fields['talla_ropa'].required = False
        except Exception:
            if 'talla_ropa' in self.fields:
                choices_talla = [('', 'Selecciona Talla')] + [(t, t) for t in ['XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL']]
                self.fields['talla_ropa'].widget = forms.Select(choices=choices_talla, attrs={'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})
                self.fields['talla_ropa'].required = False

        if 'numero_calzado' in self.fields:
            numeros_calzado = [str(n) for n in range(34, 49)]
            choices_calzado = [('', 'Selecciona Calzado')] + [(n, n) for n in numeros_calzado]
            current_calzado = getattr(self.instance, 'numero_calzado', None) or self.initial.get('numero_calzado')
            if current_calzado and str(current_calzado) not in numeros_calzado:
                choices_calzado.append((str(current_calzado), str(current_calzado)))
            self.fields['numero_calzado'].widget = forms.Select(
                choices=choices_calzado,
                attrs={'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'}
            )
            self.fields['numero_calzado'].required = False


    # Si es True, banco, tipo y número de cuenta son obligatorios en el formulario
    EXIGIR_DATOS_BANCARIOS = False

    CAMPOS_TEXTO_ETL = [
        'nombres', 'primer_apellido', 'segundo_apellido', 'ciudad', 'comuna', 'sector',
        'direccion', 'numero', 'nacionalidad', 'turno', 'area', 'seccion',
        'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'titulo_profesional',
    ]

    def clean_nacionalidad(self):
        nac = self.cleaned_data.get('nacionalidad')
        if not nac:
            return nac
        nac_str = str(nac).strip().upper()
        mapeo = {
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
        }
        return mapeo.get(nac_str, nac_str)

    def clean_rut(self):
        return normalizar_rut(self.cleaned_data.get('rut', ''))

    def clean(self):
        datos = super().clean()
        for campo in self.CAMPOS_TEXTO_ETL:
            if campo in datos and datos.get(campo):
                datos[campo] = normalizar_texto_etl(datos[campo])

        # Sincronizar flags de pension y discapacidad
        tipo_pension = datos.get('tipo_pension') or 'NO'
        datos['tipo_pension'] = tipo_pension
        datos['es_pensionado'] = bool(tipo_pension != 'NO')

        tipo_disc = datos.get('tipo_discapacidad') or 'NO'
        datos['tipo_discapacidad'] = tipo_disc
        datos['tiene_discapacidad'] = bool(tipo_disc != 'NO')

        # Si elige ISAPRE, exigir seleccion de Isapre
        if datos.get('prevision_salud') == 'ISAPRE':
            if not datos.get('isapre'):
                self.add_error('isapre', 'Debe seleccionar cuál Isapre posee.')
        else:
            datos['isapre'] = None

        # Mayoría de edad por mes: se permite desde el mes en que cumple 18 años
        from .validaciones import cumple_mayoria_edad_por_mes
        fecha_nac = datos.get('fecha_nacimiento')
        if fecha_nac and not cumple_mayoria_edad_por_mes(fecha_nac):
            self.add_error('fecha_nacimiento', 'En nuestra empresa no se permite el trabajo de menores de edad. Se puede postular desde el mes en que se cumplen 18 años.')

        # Datos bancarios: número sin espacios, Cuenta RUT autocompletada con BancoEstado
        # y tipo/número obligatorios cuando se elige banco (o siempre, según el formulario)
        from apps.administracion_finanzas.rrhh.cuenta_bancaria import aplicar_reglas_cuenta_bancaria
        rut_candidato = datos.get('rut') or getattr(self.instance, 'rut', '')
        for campo, mensaje in aplicar_reglas_cuenta_bancaria(
            datos, rut=rut_candidato, exigir=self.EXIGIR_DATOS_BANCARIOS
        ):
            if campo in self.fields:
                self.add_error(campo, mensaje)

        self._validar_jerarquia_ubicacion(datos)
        return datos

    def _validar_jerarquia_ubicacion(self, datos):
        """
        Comprueba la cadena Región -> Ciudad -> Comuna -> Sector del catálogo.

        Los campos de la ficha son texto libre y la cascada del formulario es
        solo ayuda visual, así que sin esta validación se podía guardar una
        comuna que no pertenece a la ciudad elegida. Cuando un catálogo está
        vacío no se valida contra él, para no bloquear fichas en instalaciones
        sin configuración organizacional cargada.
        """
        from apps.administracion_finanzas.rrhh.models import Ciudad, Comuna, Sector, normalizar_texto_match

        ciudad = (datos.get('ciudad') or '').strip()
        comuna = (datos.get('comuna') or '').strip()
        sector = (datos.get('sector') or '').strip()

        ciudad_obj = None
        if ciudad and Ciudad.objects.filter(activo=True).exists():
            ciudad_obj = Ciudad.objects.filter(
                nombre_normalizado=normalizar_texto_match(ciudad), activo=True
            ).first()
            if ciudad_obj is None:
                self.add_error('ciudad', f'La ciudad "{ciudad}" no existe en el catálogo o está inactiva.')
            else:
                datos['ciudad'] = ciudad_obj.nombre

        comuna_obj = None
        if comuna and Comuna.objects.filter(activo=True).exists():
            candidatas = Comuna.objects.filter(
                nombre_normalizado=normalizar_texto_match(comuna), activo=True
            )
            # Una comuna sin ciudad asignada es transversal mientras se
            # regulariza el catálogo de ubicaciones.
            comuna_obj = candidatas.filter(ciudad__isnull=True).first()
            if ciudad_obj is not None and comuna_obj is None:
                comuna_obj = candidatas.filter(ciudad=ciudad_obj).first()

            if comuna_obj is None:
                if candidatas.exists() and ciudad_obj is not None:
                    self.add_error('comuna', f'La comuna "{comuna}" no pertenece a {ciudad_obj.nombre}.')
                else:
                    self.add_error('comuna', f'La comuna "{comuna}" no existe en el catálogo o está inactiva.')
            else:
                datos['comuna'] = comuna_obj.nombre

        if sector and Sector.objects.filter(activo=True).exists():
            candidatos_sector = Sector.objects.filter(
                nombre_normalizado=normalizar_texto_match(sector), activo=True
            )
            sector_obj = candidatos_sector.filter(comuna=comuna_obj).first() if comuna_obj else None
            if sector_obj is None:
                if not candidatos_sector.exists():
                    self.add_error('sector', f'El sector "{sector}" no existe en el catálogo o está inactivo.')
                elif comuna_obj is not None:
                    self.add_error('sector', f'El sector "{sector}" no pertenece a la comuna {comuna_obj.nombre}.')
            else:
                datos['sector'] = sector_obj.nombre

    def clean_telefono(self):
        telefono_raw = self.cleaned_data.get('telefono', '')
        telefono = normalizar_telefono_chile(telefono_raw)
        if not telefono:
            raise forms.ValidationError(
                "El teléfono debe ser un celular chileno válido (ej: 9 1234 5678 o +56 9 1234 5678). "
                "Es el número al que se enviarán las notificaciones de WhatsApp."
            )
        return telefono

class CandidatoPublicoForm(CandidatoBaseForm):
    def _get_validation_exclusions(self):
        """
        El portal actualiza la ficha que ya existe en vez de crear otra, asi
        que la unicidad por RUT la decide la vista. Sin esta exclusion, a
        alguien que ya esta en la base el formulario le responderia "ya
        existe" en vez de actualizarle los datos.

        Se excluye aca y no en validate_unique() porque un UniqueConstraint lo
        valida full_clean() a traves de validate_constraints(), que es donde
        llega esta lista.
        """
        exclusiones = super()._get_validation_exclusions()
        exclusiones.add('rut')
        return exclusiones

    acepta_politica_privacidad = forms.BooleanField(
        required=True,
        error_messages={
            'required': 'Debes aceptar los términos y el consentimiento de tratamiento de datos personales para postular.'
        }
    )

    class Meta(CandidatoBaseForm.Meta):
        fields = [
            'rut', 'nombres', 'primer_apellido', 'segundo_apellido', 'fecha_nacimiento',
            'sexo', 'estado_civil', 'nacionalidad', 'telefono', 'email',
            'titulo_profesional',
            'ciudad', 'comuna', 'sector', 'direccion', 'numero',
            'preferencia_turno',
            'tipo_pension', 'tipo_discapacidad',
            'experiencias', 'acepta_politica_privacidad',
        ]
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import Candidato

        # Punto 6: Preferencia de turno con valor por defecto 'INDIFERENTE'
        if 'preferencia_turno' in self.fields:
            self.fields['preferencia_turno'].choices = Candidato.PREFERENCIA_TURNO_OPCIONES
            self.fields['preferencia_turno'].initial = 'INDIFERENTE'
            self.fields['preferencia_turno'].required = False

        if 'titulo_profesional' in self.fields:
            self.fields['titulo_profesional'].required = False
            self.fields['titulo_profesional'].widget.attrs.update({
                'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500',
                'placeholder': 'Ej: Técnico Agrícola, Contador, Ingeniero, etc.',
            })

        # Punto 4: Pensión y Discapacidad obligatorios y sin valor por defecto
        if 'tipo_pension' in self.fields:
            self.fields['tipo_pension'].choices = [('', 'Selecciona condición de jubilación *')] + list(Candidato.TIPO_PENSION_OPCIONES)
            self.fields['tipo_pension'].required = True
            self.fields['tipo_pension'].initial = None

        if 'tipo_discapacidad' in self.fields:
            self.fields['tipo_discapacidad'].choices = [('', 'Selecciona condición de discapacidad *')] + list(Candidato.TIPO_DISCAPACIDAD_OPCIONES)
            self.fields['tipo_discapacidad'].required = True
            self.fields['tipo_discapacidad'].initial = None

        # Punto 1: Estado civil y nacionalidad obligatorios
        if 'estado_civil' in self.fields:
            self.fields['estado_civil'].choices = [('', 'Selecciona Estado Civil *')] + list(Candidato.ESTADO_CIVIL_OPCIONES)
            self.fields['estado_civil'].required = True

        if 'nacionalidad' in self.fields:
            self.fields['nacionalidad'].required = True

        # Punto 2: Sector obligatorio
        if 'sector' in self.fields:
            self.fields['sector'].required = True

        # Campos 100% obligatorios para postulación pública
        obligatorios = [
            'rut', 'nombres', 'primer_apellido', 'telefono', 'fecha_nacimiento',
            'sexo', 'estado_civil', 'nacionalidad', 'email', 'direccion',
            'comuna', 'ciudad', 'sector', 'tipo_pension', 'tipo_discapacidad'
        ]
        for campo in obligatorios:
            if campo in self.fields:
                self.fields[campo].required = True


class CandidatoConfirmacionCitacionForm(CandidatoPublicoForm):
    """
    Formulario que abre la persona con el enlace de su citación.

    - NO pide experiencias (ya fueron catalogadas y evaluadas).
    - Exige obligatoriamente Estado Civil, Nacionalidad y Sector.
    - Exige obligatoriamente Nivel de Escolaridad.
    - Exige obligatoriamente AFP y Previsión de Salud (e Isapre condicional).
    - Exige obligatoriamente Tallas de EPP y Número de Calzado.
    - Exige Segundo Apellido, Número de dirección y Contacto de Emergencia completo.
    - Exige Título Profesional solo con escolaridad técnica o superior.
    - Exige obligatoriamente Banco, Tipo y Número de Cuenta, con autocompletado
      de Cuenta RUT a partir del RUT sin guión. Con Servipag (pago presencial)
      el tipo y el número de cuenta quedan vacíos.
    """

    EXIGIR_DATOS_BANCARIOS = True

    class Meta(CandidatoPublicoForm.Meta):
        fields = [
            # Identificación y datos personales
            'rut', 'nombres', 'primer_apellido', 'segundo_apellido', 'fecha_nacimiento',
            'sexo', 'estado_civil', 'nacionalidad', 'telefono', 'email',
            # Datos escolares
            'escolaridad', 'titulo_profesional',
            # Residencia
            'ciudad', 'comuna', 'sector', 'direccion', 'numero',
            # Previsión, Salud e Inclusión
            'prevision_salud', 'isapre', 'afp', 'tipo_pension', 'tipo_discapacidad',
            # Tallas EPP
            'talla_ropa', 'numero_calzado',
            # Emergencia
            'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
            # Datos Bancarios
            'banco', 'tipo_cuenta', 'numero_cuenta',
            # Consentimiento
            'acepta_politica_privacidad',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import Candidato

        # Punto 1: Estado Civil y Nacionalidad obligatorios
        if 'estado_civil' in self.fields:
            self.fields['estado_civil'].choices = [('', 'Selecciona Estado Civil *')] + list(Candidato.ESTADO_CIVIL_OPCIONES)
            self.fields['estado_civil'].required = True
        if 'nacionalidad' in self.fields:
            self.fields['nacionalidad'].required = True

        # Escolaridad obligatoria; el Título solo se exige con escolaridad técnica o superior
        if 'escolaridad' in self.fields:
            self.fields['escolaridad'].choices = [('', 'Selecciona Nivel de Escolaridad *')] + list(Candidato.ESCOLARIDAD_OPCIONES)
            self.fields['escolaridad'].required = True
            self.fields['escolaridad'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})

        if 'titulo_profesional' in self.fields:
            self.fields['titulo_profesional'].required = False
            self.fields['titulo_profesional'].widget.attrs.update({
                'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500',
                'placeholder': 'Ej: Técnico Agrícola, Contador, Ingeniero, etc.',
            })

        # Todos los campos de la citación son obligatorios (Isapre y Título son condicionales)
        for campo in (
            'segundo_apellido', 'numero',
            'contacto_emergencia_nombre', 'contacto_emergencia_parentesco', 'contacto_emergencia_telefono',
        ):
            if campo in self.fields:
                self.fields[campo].required = True

        # Punto 2: Sector obligatorio
        if 'sector' in self.fields:
            self.fields['sector'].required = True

        # Punto 3: Previsión, Isapre y AFP obligatorios en citación
        if 'afp' in self.fields:
            self.fields['afp'].required = True
            self.fields['afp'].choices = [('', 'Selecciona AFP *')] + list(Candidato.AFP_OPCIONES)
            self.fields['afp'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'})

        if 'prevision_salud' in self.fields:
            self.fields['prevision_salud'].required = True
            self.fields['prevision_salud'].choices = [('', 'Selecciona Sistema de Salud *')] + list(Candidato.PREVISION_OPCIONES)
            self.fields['prevision_salud'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white', 'id': 'id_prevision_salud'})

        if 'isapre' in self.fields:
            self.fields['isapre'].required = False
            self.fields['isapre'].choices = [('', 'Selecciona Isapre')] + list(Candidato.ISAPRE_OPCIONES)
            self.fields['isapre'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white', 'id': 'id_isapre'})

        # Punto 4: Pensión y Discapacidad obligatorios
        if 'tipo_pension' in self.fields:
            self.fields['tipo_pension'].choices = [('', 'Selecciona si eres Pensionado *')] + list(Candidato.TIPO_PENSION_OPCIONES)
            self.fields['tipo_pension'].required = True
            self.fields['tipo_pension'].initial = None

        if 'tipo_discapacidad' in self.fields:
            self.fields['tipo_discapacidad'].choices = [('', 'Selecciona Condición de Discapacidad *')] + list(Candidato.TIPO_DISCAPACIDAD_OPCIONES)
            self.fields['tipo_discapacidad'].required = True
            self.fields['tipo_discapacidad'].initial = None

        # Tallas EPP obligatorias
        if 'talla_ropa' in self.fields:
            self.fields['talla_ropa'].required = True
            tallas = []
            try:
                from apps.administracion_finanzas.rrhh.models import TallaRopa
                tallas = list(TallaRopa.objects.filter(activo=True).order_by('orden', 'nombre'))
            except Exception:
                pass
            if tallas:
                choices_talla = [('', 'Selecciona Talla EPP *')] + [(t.nombre, t.nombre) for t in tallas]
            else:
                choices_talla = [('', 'Selecciona Talla EPP *')] + [(t, t) for t in ['XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL']]
            current_talla = getattr(self.instance, 'talla_ropa', None) or self.initial.get('talla_ropa')
            if current_talla and current_talla not in [c[0] for c in choices_talla]:
                choices_talla.append((current_talla, current_talla))
            self.fields['talla_ropa'].widget = forms.Select(
                choices=choices_talla,
                attrs={'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'}
            )

        if 'numero_calzado' in self.fields:
            self.fields['numero_calzado'].required = True
            numeros_calzado = [str(n) for n in range(34, 49)]
            choices_calzado = [('', 'Selecciona Calzado *')] + [(n, n) for n in numeros_calzado]
            current_calzado = getattr(self.instance, 'numero_calzado', None) or self.initial.get('numero_calzado')
            if current_calzado and str(current_calzado) not in numeros_calzado:
                choices_calzado.append((str(current_calzado), str(current_calzado)))
            self.fields['numero_calzado'].widget = forms.Select(
                choices=choices_calzado,
                attrs={'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white'}
            )

        # Punto 7: Datos Bancarios obligatorios. Banco y número se validan en clean()
        # (no a nivel de campo) porque la Cuenta RUT los completa automáticamente;
        # el atributo HTML required igual se marca para guiar a la persona.
        if 'banco' in self.fields:
            self.fields['banco'].required = False
            self.fields['banco'].choices = [('', 'Selecciona un Banco *')] + list(Candidato.BANCO_OPCIONES)
            self.fields['banco'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white', 'id': 'id_banco', 'required': 'required'})

        # El tipo también se valida en clean(): con Servipag queda vacío
        if 'tipo_cuenta' in self.fields:
            self.fields['tipo_cuenta'].required = False
            self.fields['tipo_cuenta'].choices = [('', 'Selecciona Tipo de Cuenta *')] + list(Candidato.TIPO_CUENTA_OPCIONES)
            self.fields['tipo_cuenta'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500 bg-white', 'id': 'id_tipo_cuenta', 'required': 'required'})

        if 'numero_cuenta' in self.fields:
            self.fields['numero_cuenta'].required = False
            self.fields['numero_cuenta'].widget.attrs.update({'class': 'w-full p-2 border rounded-lg focus:ring-blue-500 focus:border-blue-500', 'placeholder': 'Ej: 123456789', 'id': 'id_numero_cuenta', 'required': 'required'})

    # Niveles de escolaridad que conllevan un título técnico o profesional
    ESCOLARIDAD_CON_TITULO = ('TECNICO_SUPERIOR', 'PROFESIONAL_LICENCIADO', 'MAGISTER', 'DOCTORADO')

    def clean(self):
        datos = super().clean()
        if datos.get('escolaridad') in self.ESCOLARIDAD_CON_TITULO and not datos.get('titulo_profesional'):
            self.add_error('titulo_profesional', 'Debe indicar su título técnico o profesional.')
        return datos


class ResponsableCharlaForm(forms.ModelForm):
    class Meta:
        model = ResponsableCharla
        fields = ['nombre', 'cargo', 'rut', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500 uppercase', 'placeholder': 'Ej: JUAN PEREZ'}),
            'cargo': forms.TextInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500 uppercase', 'placeholder': 'Ej: JEFE DE PREVENCION'}),
            'rut': forms.TextInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500', 'placeholder': 'Ej: 12.345.678-9', 'data-rut-input': 'true'}),
            'activo': forms.CheckboxInput(attrs={'class': 'rounded border-slate-300 text-sky-600 focus:ring-sky-500'}),
        }


class CandidatoMantenedorForm(CandidatoBaseForm):
    class Meta(CandidatoBaseForm.Meta):
        fields = ['canal_origen', 'responsable_charla'] + CandidatoBaseForm.Meta.fields
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import OrigenInscripcionCatalogo

        if 'responsable_charla' in self.fields:
            self.fields['responsable_charla'].queryset = ResponsableCharla.objects.filter(activo=True).order_by('nombre')
            self.fields['responsable_charla'].empty_label = 'Heredar de Solicitud / Seleccionar'
            self.fields['responsable_charla'].required = False
            self.fields['responsable_charla'].widget.attrs.update({
                'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-sky-500 font-medium text-slate-800 text-sm',
                'id': 'id_responsable_charla',
            })

        if 'canal_origen' in self.fields:
            qs_origenes = OrigenInscripcionCatalogo.objects.filter(activo=True).order_by('orden', 'nombre')
            if self.instance.pk and self.instance.canal_origen:
                qs_origenes = (qs_origenes | OrigenInscripcionCatalogo.objects.filter(pk=self.instance.canal_origen.pk)).distinct()
            self.fields['canal_origen'].queryset = qs_origenes
            self.fields['canal_origen'].empty_label = 'Selecciona el Punto de Origen / Captación *'
            self.fields['canal_origen'].widget.attrs.update({
                'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-sky-500 font-medium text-slate-800 text-sm',
                'id': 'id_canal_origen',
            })
            # Es obligatorio en inscripciones presenciales/manuales
            if not self.instance.pk or self.instance.origen_postulacion == 'MANUAL':
                self.fields['canal_origen'].required = True
            else:
                self.fields['canal_origen'].required = False

    def clean(self):
        datos = super().clean()
        if not self.instance.pk or self.instance.origen_postulacion == 'MANUAL':
            if not datos.get('canal_origen'):
                self.add_error('canal_origen', 'El origen o punto de captación es obligatorio para inscripciones manuales.')

        # Validación de teléfono duplicado en registro administrativo presencial
        telefono = datos.get('telefono')
        rut = datos.get('rut') or getattr(self.instance, 'rut', '')
        confirmar_duplicado = self.data.get('confirmar_telefono_duplicado') == '1'

        if telefono:
            from .telefono import buscar_duplicado_telefono
            duplicado = buscar_duplicado_telefono(telefono, excluir_rut=rut)
            if duplicado and not confirmar_duplicado:
                self.add_error(
                    'telefono',
                    f"¡Atención! Este número de teléfono ya pertenece a {duplicado['nombre']} "
                    f"(RUT {duplicado['rut']}) en {duplicado['origen']} [{duplicado['estado']}]. "
                    f"Si se trata de un caso justificado (ej. familiar directo que comparte teléfono), "
                    f"marque la casilla de confirmación."
                )
        return datos

class CargaMasivaCandidatosForm(forms.Form):
    archivo = forms.FileField(
        label='Archivo de Excel',
        help_text='Suba un archivo (.xlsx, .xls o .csv) con las columnas correspondientes.',
        widget=forms.FileInput(attrs={'class': 'w-full p-2 border rounded-lg', 'accept': '.xlsx, .xls, .csv'})
    )


class ExperienciaLaboralCatalogoForm(forms.ModelForm):
    class Meta:
        from .models import ExperienciaLaboralCatalogo
        model = ExperienciaLaboralCatalogo
        fields = ['nombre', 'descripcion', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: Enzunchador'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Descripción breve u oficio...'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_nombre(self):
        nombre = self.cleaned_data.get('nombre', '').strip()
        if not nombre:
            raise forms.ValidationError('El nombre del oficio o experiencia es obligatorio.')
        return normalizar_texto_etl(nombre)

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.orden:
            from django.db.models import Max
            from .models import ExperienciaLaboralCatalogo
            max_orden = ExperienciaLaboralCatalogo.objects.aggregate(m=Max('orden'))['m'] or 0
            instance.orden = max_orden + 1
        if commit:
            instance.save()
        return instance


# La configuración general se edita en dos pantallas distintas. Cada una tiene
# su propio formulario con solo sus campos: un formulario único exigía campos
# que la otra pantalla no envía, y ninguna de las dos lograba guardar.

class ConfiguracionPortalForm(forms.ModelForm):
    """Estado y apariencia del portal público (pantalla Oficios & Portal)."""

    class Meta:
        from .models import ConfiguracionGeneralReclutamiento
        model = ConfiguracionGeneralReclutamiento
        fields = ['portal_publico_abierto', 'mensaje_portal_desactivado', 'imagen_fondo']
        widgets = {
            'portal_publico_abierto': forms.CheckboxInput(attrs={'class': 'h-5 w-5 text-sky-600 focus:ring-sky-500 border-slate-300 rounded'}),
            'mensaje_portal_desactivado': forms.Textarea(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500', 'rows': 3}),
            'imagen_fondo': forms.FileInput(attrs={'class': 'w-full text-xs text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-bold file:bg-sky-50 file:text-sky-700 hover:file:bg-sky-100', 'accept': 'image/*'}),
        }


class ConfiguracionRetencionForm(forms.ModelForm):
    """Plazos de retención de datos personales, Ley N° 21.719 (pantalla Temporadas)."""

    class Meta:
        from .models import ConfiguracionGeneralReclutamiento
        model = ConfiguracionGeneralReclutamiento
        fields = ['dias_retencion_postulantes', 'anos_retencion_colaboradores', 'anonimizar_al_finalizar_temporada']

    def clean_dias_retencion_postulantes(self):
        dias = self.cleaned_data['dias_retencion_postulantes']
        if not 30 <= dias <= 730:
            raise forms.ValidationError('El plazo de retención debe estar entre 30 y 730 días.')
        return dias

    def clean_anos_retencion_colaboradores(self):
        anos = self.cleaned_data['anos_retencion_colaboradores']
        if not 1 <= anos <= 20:
            raise forms.ValidationError('La retención de colaboradores debe estar entre 1 y 20 años.')
        return anos


class ImagenFondoPortalForm(forms.ModelForm):
    """
    Formulario para la carga rápida de fotografías de fondo destinadas al portal público.
    """
    class Meta:
        from .models import ImagenFondoPortal
        model = ImagenFondoPortal
        fields = ['imagen', 'titulo', 'activo', 'orden']
        widgets = {
            'imagen': forms.FileInput(attrs={
                'class': 'w-full text-xs text-slate-500 file:mr-4 file:py-2.5 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-bold file:bg-sky-50 file:text-sky-700 hover:file:bg-sky-100 cursor-pointer',
                'accept': 'image/*'
            }),
            'titulo': forms.TextInput(attrs={
                'class': 'w-full p-2.5 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-sky-500',
                'placeholder': 'Ej: Cosecha en Huerto o Packing Central (opcional)'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'h-4 w-4 text-sky-600 focus:ring-sky-500 border-slate-300 rounded'
            }),
            'orden': forms.NumberInput(attrs={
                'class': 'w-24 p-2 text-xs border border-slate-300 rounded-xl focus:ring-2 focus:ring-sky-500',
                'min': 0
            }),
        }


class OrigenInscripcionCatalogoForm(forms.ModelForm):
    class Meta:
        from .models import OrigenInscripcionCatalogo
        model = OrigenInscripcionCatalogo
        fields = ['nombre', 'descripcion', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: FERIA LABORAL'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Descripción breve del punto u origen...'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_nombre(self):
        nombre = self.cleaned_data.get('nombre', '').strip()
        if not nombre:
            raise forms.ValidationError('El nombre del origen o punto de captación es obligatorio.')
        return normalizar_texto_etl(nombre)

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.orden:
            from django.db.models import Max
            from .models import OrigenInscripcionCatalogo
            max_orden = OrigenInscripcionCatalogo.objects.aggregate(m=Max('orden'))['m'] or 0
            instance.orden = max_orden + 1
        if commit:
            instance.save()
        return instance


class TemporadaForm(forms.ModelForm):
    class Meta:
        model = Temporada
        fields = [
            'nombre', 'fecha_inicio', 'fecha_fin',
            'estado', 'es_vigente_defecto', 'descripcion',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500 uppercase', 'placeholder': 'Ej: CEREZA 2026-2027'}),
            'fecha_inicio': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500', 'type': 'date'}),
            'fecha_fin': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500', 'type': 'date'}),
            'estado': forms.Select(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg bg-white focus:ring-2 focus:ring-sky-500'}),
            'es_vigente_defecto': forms.CheckboxInput(attrs={'class': 'h-5 w-5 text-sky-600 focus:ring-sky-500 border-slate-300 rounded'}),
            'descripcion': forms.Textarea(attrs={'class': 'w-full p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500', 'rows': 3, 'placeholder': 'Notas u objetivos de la temporada...'}),
        }


class EventoCandidatoForm(forms.ModelForm):
    """
    Formulario para agregar eventos manuales y comentarios/observaciones en la ficha
    del candidato, con soporte para adjuntar imágenes.
    """
    class Meta:
        from .models import EventoCandidato
        model = EventoCandidato
        fields = ['tipo_evento', 'fecha_evento', 'descripcion', 'imagen']
        widgets = {
            'tipo_evento': forms.Select(attrs={
                'class': 'w-full p-2.5 border border-slate-300 rounded-xl bg-white text-slate-800 text-xs font-bold focus:ring-2 focus:ring-sky-500 outline-none',
                'id': 'id_evento_tipo_evento',
            }),
            'fecha_evento': forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={
                'type': 'datetime-local',
                'class': 'w-full p-2.5 border border-slate-300 rounded-xl bg-white text-slate-800 text-xs font-semibold focus:ring-2 focus:ring-sky-500 outline-none',
                'id': 'id_evento_fecha_evento',
            }),
            'descripcion': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Escribe aquí el comentario, detalle u observación del evento...',
                'class': 'w-full p-3 border border-slate-300 rounded-xl bg-white text-slate-800 text-xs focus:ring-2 focus:ring-sky-500 outline-none resize-none',
                'id': 'id_evento_descripcion',
            }),
            'imagen': forms.ClearableFileInput(attrs={
                'accept': 'image/*',
                'class': 'block w-full text-xs text-slate-500 file:mr-3 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-bold file:bg-sky-50 file:text-sky-700 hover:file:bg-sky-100 cursor-pointer',
                'id': 'id_evento_imagen',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and not self.initial.get('fecha_evento'):
            self.initial['fecha_evento'] = timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        self.fields['imagen'].required = False

    def clean_descripcion(self):
        desc = self.cleaned_data.get('descripcion', '').strip()
        if not desc:
            raise forms.ValidationError('El comentario u observación es obligatorio.')
        return normalizar_texto_etl(desc, permitir_guion_punto=True)

    def clean_imagen(self):
        img = self.cleaned_data.get('imagen')
        if img:
            if img.size > 10 * 1024 * 1024:
                raise forms.ValidationError('La imagen no puede exceder 10 MB.')
            ext = img.name.split('.')[-1].lower()
            if ext not in ['jpg', 'jpeg', 'png', 'webp', 'gif']:
                raise forms.ValidationError('Formato no permitido. Debe ser una imagen (JPG, PNG, WEBP, GIF).')
        return img





