"""
Asistencia a inducción por reconocimiento facial (app BOPS Móvil).

Reutiliza el motor de portería (YuNet + SFace), pero con un caché propio y una
población acotada: solo se compara contra los postulantes citados (confirmaron
asistencia) en solicitudes abiertas. Buscar entre pocas personas reduce los falsos
positivos y evita que postulantes entren al caché de control de accesos.

Foto usada por postulante, en orden: foto de reconocimiento facial, selfie del
portal y, para ex colaboradores, la foto de su ficha en Dotación.
"""
import logging
import threading
import time

import numpy as np
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

try:
    from accesos import facial_engine as motor
    PATH_CACHE_CANDIDATOS = motor.DIR_CACHE_FACIAL / 'embeddings_candidatos.npz'
except (ImportError, AttributeError):
    motor = None
    from pathlib import Path
    from django.conf import settings
    PATH_CACHE_CANDIDATOS = Path(getattr(settings, 'BASE_DIR', '.')) / 'media' / 'cache_facial' / 'embeddings_candidatos.npz'

from apps.administracion_finanzas.rrhh.models import Colaborador
from apps.administracion_finanzas.rrhh.rut import rut_variantes

from .models import AsignacionCharla, Candidato, EventoCandidato

logger = logging.getLogger(__name__)

ESTADOS_SOLICITUD_VIGENTE = ('ABIERTA', 'PENDIENTE')
ESTADOS_CANDIDATO_EXCLUIDOS = ('CONTRATADO', 'DESCARTADO')

_CACHE_EN_MEMORIA = None
_CACHE_FIRMA_DISCO = None
_LOCK_ESCRITURA = threading.Lock()
_LOCK_SYNC = threading.Lock()
_SINCRONIZANDO = False


def _invalidar_cache_memoria():
    global _CACHE_EN_MEMORIA, _CACHE_FIRMA_DISCO
    _CACHE_EN_MEMORIA = None
    _CACHE_FIRMA_DISCO = None


def _escribir_cache_candidatos(cache):
    if motor is None:
        return
    motor._escribir_cache_disco(cache, PATH_CACHE_CANDIDATOS)
    _invalidar_cache_memoria()


def candidatos_citados():
    """Postulantes que pueden registrar asistencia: confirmaron citación y su proceso sigue vivo."""
    return (
        Candidato.objects
        .filter(confirmo_asistencia=True)
        .exclude(estado__in=ESTADOS_CANDIDATO_EXCLUIDOS)
        .filter(Q(solicitud_asociada__isnull=True) | Q(solicitud_asociada__estado__in=ESTADOS_SOLICITUD_VIGENTE))
        .select_related('solicitud_asociada')
    )


def _fotos_por_rut(candidatos):
    """Entrega {rut: campo_foto} con la mejor fotografía disponible de cada postulante."""
    fotos = {}
    sin_foto_propia = []
    for c in candidatos:
        campo = c.foto_reconocimiento_facial if c.foto_reconocimiento_facial else c.foto_selfie
        if campo:
            fotos[c.rut] = campo
        else:
            sin_foto_propia.append(c.rut)
    if sin_foto_propia:
        # Dotación puede guardar el RUT en otro formato: se cruza por sus variantes
        canonico = {variante: rut for rut in sin_foto_propia for variante in rut_variantes(rut)}
        colaboradores = (
            Colaborador.objects.filter(rut__in=list(canonico))
            .exclude(foto='').exclude(foto__isnull=True)
            .only('rut', 'foto')
        )
        for colab in colaboradores:
            fotos.setdefault(canonico[colab.rut], colab.foto)
    return fotos


def _ruts_con_foto_disponible(citados):
    """
    Devuelve el conjunto de RUTs (de `citados`) que tienen fotografía en BD
    sin acceder al sistema de archivos (`os.stat`) para responder al instante.
    """
    con_foto = set()
    sin_foto_propia = []
    for c in citados:
        if (c.foto_reconocimiento_facial and getattr(c.foto_reconocimiento_facial, 'name', '')) or (
            c.foto_selfie and getattr(c.foto_selfie, 'name', '')
        ):
            con_foto.add(c.rut)
        else:
            sin_foto_propia.append(c.rut)
    if sin_foto_propia:
        canonico = {variante: rut for rut in sin_foto_propia for variante in rut_variantes(rut)}
        for rut_colab in (
            Colaborador.objects.filter(rut__in=list(canonico))
            .exclude(foto='').exclude(foto__isnull=True)
            .values_list('rut', flat=True)
        ):
            con_foto.add(canonico[rut_colab])
    return con_foto


def obtener_embeddings_candidatos():
    """
    Caché en memoria de los embeddings de postulantes citados. Solo lee el archivo
    `.npz` cuando cambia en disco (igual que Control de Acceso), evitando latencia
    de E/S o procesamiento facial dentro de las peticiones HTTP.
    """
    if motor is None:
        return {
            'ruts': [],
            'indices': {},
            'matriz': np.zeros((0, 128), dtype=np.float32),
            'meta': {},
            'fallidos': set(),
            'total': 0,
        }
    global _CACHE_EN_MEMORIA, _CACHE_FIRMA_DISCO
    try:
        st = PATH_CACHE_CANDIDATOS.stat()
        firma_disco = (str(PATH_CACHE_CANDIDATOS), st.st_mtime_ns, st.st_size)
    except OSError:
        firma_disco = (str(PATH_CACHE_CANDIDATOS), None, None)

    if _CACHE_EN_MEMORIA is None or firma_disco != _CACHE_FIRMA_DISCO:
        cache = motor._leer_cache_disco(PATH_CACHE_CANDIDATOS)
        ruts = list(cache['embeddings'].keys())
        _CACHE_EN_MEMORIA = {
            'ruts': ruts,
            'indices': {rut: i for i, rut in enumerate(ruts)},
            'matriz': (
                np.array([cache['embeddings'][r] for r in ruts], dtype=np.float32)
                if ruts else np.zeros((0, 128), dtype=np.float32)
            ),
            'meta': cache['meta'],
            'fallidos': set(cache['fallidos'].keys()),
            'total': len(ruts),
        }
        _CACHE_FIRMA_DISCO = firma_disco
    return _CACHE_EN_MEMORIA


def precargar_asistencia():
    """Carga el caché de postulantes citados al iniciar cada worker de Gunicorn."""
    inicio = time.perf_counter()
    try:
        total = obtener_embeddings_candidatos()['total']
    except Exception as e:
        logger.warning('No se pudo precargar caché de asistencia facial: %s', e)
        return
    logger.info('Asistencia facial precargada en %d ms (%d postulantes)',
                round((time.perf_counter() - inicio) * 1000), total)


def _preparar_cache(fotos, presupuesto_s=None):
    """Enrola las fotos nuevas o cambiadas de `fotos` dentro de `PATH_CACHE_CANDIDATOS`."""
    with _LOCK_ESCRITURA:
        cache = motor._leer_cache_disco(PATH_CACHE_CANDIDATOS)
        inicio = time.perf_counter()
        cambios = False
        pendientes = 0
        for rut, campo in fotos.items():
            firma = motor._firma_foto(campo)
            if firma and (cache['meta'].get(rut, {}).get('firma') == firma or cache['fallidos'].get(rut) == firma):
                continue
            if presupuesto_s is not None and time.perf_counter() - inicio > presupuesto_s:
                pendientes += 1
                continue
            try:
                estado = motor._enrolar(cache, rut, campo, dict)
            except Exception as e:
                logger.warning('Error enrolando rostro del postulante %s: %s', rut, e)
                continue
            cambios = cambios or estado != 'sin_cambios'
        if cambios:
            _escribir_cache_candidatos(cache)
        return cache, pendientes


def sincronizar_cache_candidatos():
    """Enrola sin límite de tiempo a todos los citados y retira a quienes ya no lo están."""
    if motor is None:
        return {'total_enrolados': 0, 'sin_rostro': [], 'retirados': 0}
    motor._obtener_modelos()
    fotos = _fotos_por_rut(candidatos_citados())
    with _LOCK_ESCRITURA:
        cache = motor._leer_cache_disco(PATH_CACHE_CANDIDATOS)
        cambios = False
        for rut, campo in fotos.items():
            firma = motor._firma_foto(campo)
            if firma and (cache['meta'].get(rut, {}).get('firma') == firma or cache['fallidos'].get(rut) == firma):
                continue
            try:
                estado = motor._enrolar(cache, rut, campo, dict)
            except Exception as e:
                logger.warning('Error enrolando rostro del postulante %s: %s', rut, e)
                continue
            cambios = cambios or estado != 'sin_cambios'

        retirados = 0
        for rut in set(cache['embeddings']) | set(cache['fallidos']):
            if rut not in fotos:
                cache['embeddings'].pop(rut, None)
                cache['meta'].pop(rut, None)
                cache['fallidos'].pop(rut, None)
                retirados += 1
                cambios = True
        if cambios or not PATH_CACHE_CANDIDATOS.exists():
            _escribir_cache_candidatos(cache)
    return {
        'total_enrolados': len(cache['embeddings']),
        'sin_rostro': sorted(cache['fallidos']),
        'retirados': retirados,
    }


def lanzar_sincronizacion_asincrona():
    """
    Dispara `sincronizar_cache_candidatos` en un hilo en segundo plano (como máximo uno
    a la vez por worker) para no bloquear ni desconectar peticiones HTTP.
    """
    global _SINCRONIZANDO
    with _LOCK_SYNC:
        if _SINCRONIZANDO:
            return False
        _SINCRONIZANDO = True

    def _tarea():
        global _SINCRONIZANDO
        try:
            close_old_connections()
            sincronizar_cache_candidatos()
        except Exception as e:
            logger.warning('Error en sincronización asíncrona de postulantes: %s', e)
        finally:
            close_old_connections()
            with _LOCK_SYNC:
                _SINCRONIZANDO = False

    threading.Thread(target=_tarea, daemon=True, name='sync-asistencia-facial').start()
    return True


def actualizar_candidato_en_cache(candidato_id=None, rut=None):
    """
    Enrola o retira a un único postulante en el caché facial al instante cuando confirma
    asistencia, sube/cambia su fotografía o sale de la población citada.
    """
    candidato = None
    if candidato_id is not None:
        candidato = candidatos_citados().filter(pk=candidato_id).first()
        if candidato is None and rut is None:
            rut = Candidato.objects.filter(pk=candidato_id).values_list('rut', flat=True).first()
    elif rut:
        candidato = candidatos_citados().filter(rut=rut).first()

    if candidato is not None:
        rut = candidato.rut
        fotos = _fotos_por_rut([candidato])
        campo_foto = fotos.get(rut)
    else:
        campo_foto = None

    if not rut:
        return 'sin_rut'

    with _LOCK_ESCRITURA:
        cache = motor._leer_cache_disco(PATH_CACHE_CANDIDATOS)
        if campo_foto is not None:
            firma = motor._firma_foto(campo_foto)
            if firma and (cache['meta'].get(rut, {}).get('firma') == firma or cache['fallidos'].get(rut) == firma):
                return 'sin_cambios'
            estado = motor._enrolar(cache, rut, campo_foto, dict)
        else:
            estaba = rut in cache['embeddings'] or rut in cache['fallidos'] or rut in cache['meta']
            cache['embeddings'].pop(rut, None)
            cache['meta'].pop(rut, None)
            cache['fallidos'].pop(rut, None)
            estado = 'retirado' if estaba else 'sin_cambios'

        if estado != 'sin_cambios':
            _escribir_cache_candidatos(cache)
    return estado


def estado_enrolamiento():
    """
    Resume la cobertura facial de los citados usando el caché en memoria (respuesta
    inmediata). Si detecta fotos aún sin procesar, inicia la sincronización en segundo plano.
    """
    citados = list(candidatos_citados())
    con_foto = _ruts_con_foto_disponible(citados)
    db_cache = obtener_embeddings_candidatos()
    indices = db_cache['indices']
    fallidos = db_cache['fallidos']

    enrolados = sum(1 for rut in con_foto if rut in indices)
    sin_rostro = sum(1 for rut in con_foto if rut in fallidos)
    pendientes = sum(1 for rut in con_foto if rut not in indices and rut not in fallidos)
    if pendientes > 0:
        lanzar_sincronizacion_asincrona()

    return {
        'citados': len(citados),
        'enrolados': enrolados,
        'sin_foto': len(citados) - len(con_foto),
        'sin_rostro': sin_rostro,
        'en_preparacion': pendientes,
    }


def identificar_por_rostro(imagen_input):
    """
    Busca 1-a-N entre los postulantes citados usando el caché en memoria (sin enrolamiento
    síncrono en la petición, igual que Control de Acceso). Retorna un diccionario con
    exito, encontrado, candidato, confianza, mensaje y error.
    """
    if motor is None:
        return {'exito': False, 'error': 'MOTOR_NO_DISPONIBLE',
                'mensaje': 'El motor de reconocimiento facial no está configurado.'}
    img_bgr = motor.decodificar_imagen_cv2(imagen_input)
    if img_bgr is None:
        return {'exito': False, 'error': 'FORMATO_INVALIDO',
                'mensaje': 'No se pudo decodificar la imagen. Intente capturar nuevamente.'}
    try:
        ok, feat, info = motor.detectar_y_extraer_embedding(img_bgr)
    except FileNotFoundError as e:
        logger.error('Reconocimiento facial no disponible: %s', e)
        return {'exito': False, 'error': 'MODELOS_NO_INSTALADOS',
                'mensaje': 'El servidor no tiene instalado el reconocimiento facial. Busque por RUT.'}
    if not ok:
        return {'exito': False, 'error': 'ROSTRO_NO_DETECTADO',
                'mensaje': 'No se detectó un rostro claro. Ubique el rostro de frente a la cámara.'}

    citados = {c.rut: c for c in candidatos_citados()}
    db_cache = obtener_embeddings_candidatos()
    indices_map = db_cache['indices']
    ruts = [rut for rut in citados if rut in indices_map]

    if not ruts:
        con_foto = _ruts_con_foto_disponible(citados.values())
        pendientes = sum(1 for r in con_foto if r not in db_cache['fallidos'])
        if pendientes:
            lanzar_sincronizacion_asincrona()
            return {'exito': True, 'encontrado': False, 'confianza': 0.0,
                    'mensaje': f'Se están preparando {pendientes} fotografías de citados. Reintente en unos segundos o busque por RUT.'}
        return {'exito': True, 'encontrado': False, 'confianza': 0.0,
                'mensaje': 'Ningún postulante citado tiene fotografía enrolada. Busque por RUT.'}

    idxs = [indices_map[r] for r in ruts]
    matriz = db_cache['matriz'][idxs]
    scores = matriz @ feat
    orden = np.argsort(scores)[::-1]
    mejor = float(scores[orden[0]])
    segundo = float(scores[orden[1]]) if len(orden) > 1 else -1.0
    confianza = motor.calcular_porcentaje_confianza(mejor)
    logger.info('Asistencia facial: top1=%s score=%.4f margen=%.4f poblacion=%d',
                ruts[orden[0]], mejor, mejor - segundo, len(ruts))

    if not motor.es_coincidencia_valida(mejor, mejor - segundo):
        con_foto = _ruts_con_foto_disponible(citados.values())
        pendientes = sum(1 for r in con_foto if r not in indices_map and r not in db_cache['fallidos'])
        if pendientes:
            lanzar_sincronizacion_asincrona()
        aviso = f' Aún se preparan {pendientes} fotos; reintente en unos segundos.' if pendientes else ''
        return {'exito': True, 'encontrado': False, 'confianza': confianza,
                'mensaje': f'El rostro no coincide con ningún postulante citado (mayor similitud: {confianza}%).{aviso}'}

    return {'exito': True, 'encontrado': True, 'confianza': confianza,
            'candidato': citados[ruts[orden[0]]], 'mensaje': 'Postulante identificado.'}


def es_citado(candidato):
    return candidatos_citados().filter(pk=candidato.pk).exists()


def asignacion_vigente(candidato):
    """Charla y silla de hoy o, si no tiene, la próxima asignada."""
    hoy = timezone.localdate()
    asignaciones = AsignacionCharla.objects.filter(candidato=candidato)
    return (
        asignaciones.filter(fecha=hoy).first()
        or asignaciones.filter(fecha__gt=hoy).order_by('fecha', 'hora').first()
    )


def marcar_asistencia(candidato, usuario, metodo, confianza=None):
    """
    Registra que el postulante se presentó, igual que el botón "Asistió" de la web:
    actualiza la ficha, su participación en la temporada y deja el evento en la bitácora.
    Retorna (ok, codigo, mensaje).
    """
    from .servicios import obtener_temporada_activa, registrar_participacion_temporada

    with transaction.atomic():
        # of=('self',): PostgreSQL no permite FOR UPDATE sobre el lado nulo del LEFT JOIN
        candidato = (
            Candidato.objects.select_for_update(of=('self',))
            .select_related('solicitud_asociada')
            .get(pk=candidato.pk)
        )
        if not candidato.confirmo_asistencia:
            return False, 'SIN_CITACION', 'El postulante no tiene la citación confirmada.'
        if candidato.se_presento:
            return True, 'YA_REGISTRADO', 'La asistencia ya estaba registrada.'

        candidato.se_presento = True
        candidato.save(update_fields=['se_presento', 'fecha_actualizacion'])

        solicitud = candidato.solicitud_asociada
        temporada = solicitud.temporada if solicitud and solicitud.temporada else obtener_temporada_activa()
        if temporada:
            registrar_participacion_temporada(
                candidato=candidato,
                temporada=temporada,
                solicitud=solicitud,
                fue_llamado=candidato.fue_llamado,
                confirmo_asistencia=candidato.confirmo_asistencia,
                se_presento=True,
            )

        # La bitácora se guarda normalizada (sin %, paréntesis ni tildes): el texto se arma sin ellos
        detalle = (
            f'reconocimiento facial con {confianza} por ciento de coincidencia' if metodo == 'FACIAL' and confianza is not None
            else 'reconocimiento facial' if metodo == 'FACIAL'
            else 'busqueda por RUT'
        )
        EventoCandidato.objects.create(
            candidato=candidato,
            rut=candidato.rut,
            tipo_evento='ASISTENCIA',
            titulo='Asistencia registrada desde la app',
            descripcion=f'Asistencia a induccion registrada en la app BOPS Móvil mediante {detalle}',
            creado_por=usuario,
        )
    return True, 'REGISTRADO', 'Asistencia registrada.'
