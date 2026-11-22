from django.core.exceptions import ValidationError
from apps.administracion_finanzas.rrhh.rut import es_rut_valido

def validar_rut(value):
    """Valida un RUT chileno por formato y digito verificador."""
    if not es_rut_valido(value):
        raise ValidationError("El RUT ingresado es invalido.")
