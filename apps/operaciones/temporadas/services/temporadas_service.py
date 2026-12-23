from decimal import Decimal
from django.db import transaction
from django.db.models import Q, Sum

from apps.administracion_finanzas.personas.models import SolicitudDotacion, Temporada
from apps.administracion_finanzas.rrhh.models import (
    Colaborador,
    DotacionTemporada,
    TipoContrato,
    normalizar_texto_match,
)
from apps.operaciones.compras.models import OrdenCompra, RequisicionCompra
from apps.operaciones.faenas.models import Cuadrilla, Faena
from apps.operaciones.produccion.models import OrdenTrabajoPacking, ParteDiarioPacking
from apps.operaciones.services_auditoria import registrar_auditoria_operaciones
from apps.operaciones.temporadas.models import HistorialAperturaTemporada


def _tipos_contrato_heredables_norm() -> set[str]:
    """Retorna nombres normalizados de tipos de contrato marcados como heredables."""
    nombres = set(
        TipoContrato.objects.filter(activo=True, hereda_a_nueva_temporada=True)
        .values_list('nombre_normalizado', flat=True)
    )
    return {n for n in nombres if n}


def _es_contrato_heredable(tipo_contrato_texto: str | None, tipos_heredables: set[str]) -> bool:
    if not tipo_contrato_texto:
        return False
    norm = normalizar_texto_match(tipo_contrato_texto)
    if not norm:
        return False
    if norm in tipos_heredables:
        return True
    # Respaldo semántico para contratos Indefinidos aún sin catálogo sincronizado
    return 'INDEFINIDO' in norm


def obtener_colaboradores_heredables(temporada_origen: Temporada | None = None) -> list[Colaborador]:
    """
    Obtiene los colaboradores vigentes (no bloqueados) cuyo tipo de contrato
    debe heredarse automáticamente a una nueva temporada (ej. Indefinido).
    """
    tipos_heredables = _tipos_contrato_heredables_norm()
    qs = Colaborador.objects.filter(
        estado=Colaborador.Estado.VIGENTE,
        bloqueado=False,
    ).select_related('faena', 'temporada')

    if temporada_origen is not None:
        # Incluye tanto los vinculados directamente a la temporada origen,
        # los presentes en DotacionTemporada de esa campaña, como los indefinidos sin temporada asignada.
        ids_en_origen = set(
            DotacionTemporada.objects.filter(
                temporada=temporada_origen,
                estado=Colaborador.Estado.VIGENTE,
            ).values_list('colaborador_id', flat=True)
        )
        qs = qs.filter(
            Q(temporada=temporada_origen)
            | Q(rut__in=ids_en_origen)
            | Q(temporada__isnull=True)
        )

    return [
        col for col in qs
        if _es_contrato_heredable(col.tipo_contrato, tipos_heredables)
    ]


def sincronizar_foto_dotacion_temporada(temporada: Temporada) -> int:
    """
    Asegura que los colaboradores asociados directamente a `temporada` tengan su
    registro congelado en `DotacionTemporada` para preservar el comparativo histórico.
    """
    creados = 0
    colaboradores = Colaborador.objects.filter(temporada=temporada).select_related('faena')
    for col in colaboradores:
        _, created = DotacionTemporada.objects.get_or_create(
            colaborador=col,
            temporada=temporada,
            defaults={
                'faena': col.faena,
                'tipo_contrato': col.tipo_contrato,
                'cargo': col.cargo,
                'area': col.area,
                'seccion': col.seccion,
                'centro_costo': col.centro_costo,
                'turno': col.turno,
                'estado': col.estado,
                'fecha_ingreso': col.fecha_ingreso,
                'fecha_termino': col.fecha_termino_contrato,
                'es_heredado': False,
            },
        )
        if created:
            creados += 1
    return creados


@transaction.atomic
def abrir_nueva_temporada(
    *,
    nombre: str,
    fecha_inicio,
    fecha_fin=None,
    fruta: str = '',
    estado: str = 'PLANIFICADA',
    es_vigente_defecto: bool = False,
    descripcion: str = '',
    temporada_origen: Temporada | None = None,
    heredar_indefinidos: bool = True,
    clonar_faenas: bool = True,
    clonar_cuadrillas: bool = False,
    usuario=None,
) -> tuple[Temporada, HistorialAperturaTemporada]:
    """
    Crea una nueva temporada operativa como caja contenedora y ejecuta
    selectivamente la herencia de contratos permanentes (ej. Indefinido) y
    la clonación de estructura operativa (Faenas / Cuadrillas base).
    """
    nueva = Temporada.objects.create(
        nombre=nombre,
        fruta=fruta or '',
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        estado=estado or 'PLANIFICADA',
        es_vigente_defecto=es_vigente_defecto,
        descripcion=descripcion or '',
    )

    if temporada_origen:
        sincronizar_foto_dotacion_temporada(temporada_origen)

    mapa_faenas: dict[int, Faena] = {}
    faenas_clonadas = 0
    cuadrillas_clonadas = 0

    if clonar_faenas and temporada_origen:
        faenas_origen = Faena.objects.filter(temporada=temporada_origen, activo=True).order_by('orden', 'nombre')
        for faena_orig in faenas_origen:
            faena_nueva = Faena.objects.create(
                temporada=nueva,
                nombre=faena_orig.nombre,
                codigo=faena_orig.codigo,
                tipo=faena_orig.tipo,
                centro_costo=faena_orig.centro_costo,
                responsable=faena_orig.responsable,
                ubicacion=faena_orig.ubicacion,
                capacidad_diaria_cajas=faena_orig.capacidad_diaria_cajas,
                descripcion=faena_orig.descripcion,
                activo=True,
                orden=faena_orig.orden,
            )
            mapa_faenas[faena_orig.id] = faena_nueva
            faenas_clonadas += 1

            if clonar_cuadrillas:
                cuadrillas_orig = Cuadrilla.objects.filter(faena=faena_orig, activo=True)
                for cuad_orig in cuadrillas_orig:
                    Cuadrilla.objects.create(
                        faena=faena_nueva,
                        nombre=cuad_orig.nombre,
                        codigo=cuad_orig.codigo,
                        linea_packing=cuad_orig.linea_packing,
                        turno=cuad_orig.turno,
                        supervisor=cuad_orig.supervisor,
                        dotacion_objetivo=cuad_orig.dotacion_objetivo,
                        activo=True,
                    )
                    cuadrillas_clonadas += 1

    colaboradores_heredados = 0
    if heredar_indefinidos:
        heredables = obtener_colaboradores_heredables(temporada_origen=temporada_origen)
        for col in heredables:
            faena_destino = mapa_faenas.get(col.faena_id) if col.faena_id else None
            _, created = DotacionTemporada.objects.get_or_create(
                colaborador=col,
                temporada=nueva,
                defaults={
                    'faena': faena_destino,
                    'tipo_contrato': col.tipo_contrato,
                    'cargo': col.cargo,
                    'area': col.area,
                    'seccion': col.seccion,
                    'centro_costo': col.centro_costo,
                    'turno': col.turno,
                    'estado': col.estado,
                    'fecha_ingreso': col.fecha_ingreso,
                    'fecha_termino': col.fecha_termino_contrato,
                    'es_heredado': True,
                    'temporada_origen': temporada_origen,
                },
            )
            if created:
                colaboradores_heredados += 1

    observaciones_partes = []
    if temporada_origen:
        observaciones_partes.append(f'Origen: {temporada_origen.nombre}.')
    if heredar_indefinidos:
        observaciones_partes.append(f'Heredados {colaboradores_heredados} contratos permanentes.')
    if clonar_faenas and temporada_origen:
        observaciones_partes.append(f'Clonadas {faenas_clonadas} faenas y {cuadrillas_clonadas} cuadrillas.')

    historial = HistorialAperturaTemporada.objects.create(
        temporada=nueva,
        temporada_origen=temporada_origen,
        ejecutado_por=usuario if getattr(usuario, 'is_authenticated', False) else None,
        colaboradores_heredados=colaboradores_heredados,
        faenas_clonadas=faenas_clonadas,
        cuadrillas_clonadas=cuadrillas_clonadas,
        observaciones=' '.join(observaciones_partes),
    )

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='CREATE',
        model_name='Temporada',
        object_id=nueva.id,
        object_repr=(
            f'Apertura {nueva.nombre}: {colaboradores_heredados} indefinidos heredados, '
            f'{faenas_clonadas} faenas clonadas'
        ),
    )
    return nueva, historial


@transaction.atomic
def cerrar_temporada(temporada: Temporada, usuario=None) -> Temporada:
    """
    Cierra oficialmente una temporada (modo solo lectura) congelando la foto de
    su dotación asociada para resguardar la integridad de comparativos históricos.
    """
    sincronizar_foto_dotacion_temporada(temporada)
    temporada.estado = 'FINALIZADA'
    temporada.es_vigente_defecto = False
    temporada.save(update_fields=['estado', 'es_vigente_defecto', 'fecha_actualizacion'])

    registrar_auditoria_operaciones(
        usuario=usuario,
        action='UPDATE',
        model_name='Temporada',
        object_id=temporada.id,
        object_repr=f'Cierre de temporada {temporada.nombre} (modo consulta histórico)',
    )
    return temporada


def obtener_metricas_caja_temporada(temporada: Temporada) -> dict:
    """
    Calcula el resumen transversal de una temporada ('caja contenedora')
    para análisis operativo y comparativos inter-temporada.
    """
    dotacion_qs = DotacionTemporada.objects.filter(temporada=temporada)
    dotacion_snapshot_count = dotacion_qs.count()
    dotacion_heredados = dotacion_qs.filter(es_heredado=True).count()
    dotacion_directa = Colaborador.objects.filter(temporada=temporada).count()
    dotacion_total = max(dotacion_snapshot_count, dotacion_directa)

    faenas_qs = Faena.objects.filter(temporada=temporada)
    faenas_total = faenas_qs.count()
    cuadrillas_total = Cuadrilla.objects.filter(faena__temporada=temporada).count()

    solicitudes_reclutamiento = SolicitudDotacion.objects.filter(temporada=temporada).count()

    requisiciones_qs = RequisicionCompra.objects.filter(temporada=temporada)
    requisiciones_total = requisiciones_qs.count()
    oc_qs = OrdenCompra.objects.filter(requisicion__temporada=temporada).exclude(estado='ANULADA')
    oc_total = oc_qs.count()
    monto_oc_total = oc_qs.aggregate(total=Sum('total_neto'))['total'] or Decimal('0')

    ots_qs = OrdenTrabajoPacking.objects.filter(temporada=temporada)
    ots_total = ots_qs.count()
    cajas_producidas = (
        ParteDiarioPacking.objects.filter(orden_trabajo__temporada=temporada)
        .aggregate(total=Sum('cajas_producidas'))['total']
        or 0
    )

    return {
        'temporada': temporada,
        'dotacion_total': dotacion_total,
        'dotacion_heredados': dotacion_heredados,
        'faenas_total': faenas_total,
        'cuadrillas_total': cuadrillas_total,
        'solicitudes_reclutamiento': solicitudes_reclutamiento,
        'requisiciones_total': requisiciones_total,
        'oc_total': oc_total,
        'monto_oc_total': monto_oc_total,
        'ots_total': ots_total,
        'cajas_producidas': cajas_producidas,
    }
