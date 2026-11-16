from django.urls import path
from core import api_mobile
from accesos import api_mobile as accesos_api_mobile
from transporte import api_mobile as transporte_api_mobile
from reclutamiento import api_mobile as reclutamiento_api_mobile

urlpatterns = [
    # Intranet Colaboradores
    path('login/', api_mobile.mobile_login, name='mobile_login'),
    path('perfil/', api_mobile.mobile_perfil, name='mobile_perfil'),
    path('intranet/inicio/', api_mobile.mobile_intranet_inicio, name='mobile_intranet_inicio'),
    path('intranet/noticias/', api_mobile.mobile_intranet_noticias, name='mobile_intranet_noticias'),
    path('intranet/noticias/<int:pk>/evaluacion/', api_mobile.mobile_noticia_evaluacion, name='mobile_noticia_evaluacion'),
    path('intranet/noticias/<int:pk>/responder-evaluacion/', api_mobile.mobile_noticia_responder_evaluacion, name='mobile_noticia_responder_evaluacion'),
    path('intranet/minuta/', api_mobile.mobile_intranet_minuta, name='mobile_intranet_minuta'),
    path('intranet/beneficios/', api_mobile.mobile_intranet_beneficios, name='mobile_intranet_beneficios'),

    # Centro de Notificaciones Móvil
    path('notificaciones/', api_mobile.mobile_notificaciones_lista, name='mobile_notificaciones_lista'),
    path('notificaciones/<int:pk>/leer/', api_mobile.mobile_notificacion_marcar_leida, name='mobile_notificacion_marcar_leida'),
    path('notificaciones/leer-todas/', api_mobile.mobile_notificaciones_marcar_todas_leidas, name='mobile_notificaciones_marcar_todas_leidas'),

    # Portería / Control de Accesos para Guardias (Facial y Documental)
    path('accesos/evaluar/', accesos_api_mobile.mobile_accesos_evaluar, name='mobile_accesos_evaluar'),
    path('accesos/registrar/', accesos_api_mobile.mobile_accesos_registrar, name='mobile_accesos_registrar'),
    path('accesos/estado/', accesos_api_mobile.mobile_accesos_estado, name='mobile_accesos_estado'),
    path('accesos/ultimos-movimientos/', accesos_api_mobile.mobile_accesos_ultimos_movimientos, name='mobile_accesos_ultimos_movimientos'),

    # Transporte y Flota para Guardias
    path('transporte/resumen/', accesos_api_mobile.mobile_transporte_resumen, name='mobile_transporte_resumen'),
    path('transporte/garita/catalogos/', transporte_api_mobile.mobile_transporte_catalogos_garita, name='mobile_transporte_catalogos_garita'),
    path('transporte/garita/registrar/', transporte_api_mobile.mobile_transporte_registrar_garita, name='mobile_transporte_registrar_garita'),

    # Geolocalización y Monitoreo en Tiempo Real (Chofer, Pasajeros APP y Flota)
    path('transporte/iniciar-viaje/', transporte_api_mobile.mobile_iniciar_viaje, name='mobile_transporte_iniciar_viaje'),
    path('transporte/actualizar-gps-chofer/', transporte_api_mobile.mobile_actualizar_gps_chofer, name='mobile_transporte_actualizar_gps_chofer'),
    path('transporte/finalizar-viaje/', transporte_api_mobile.mobile_finalizar_viaje, name='mobile_transporte_finalizar_viaje'),
    path('transporte/viajes-activos/', transporte_api_mobile.mobile_viajes_activos, name='mobile_transporte_viajes_activos'),
    path('transporte/compartir-gps-pasajero/', transporte_api_mobile.mobile_compartir_gps_pasajero, name='mobile_transporte_compartir_gps_pasajero'),
    path('transporte/estado-chofer/', transporte_api_mobile.mobile_estado_chofer, name='mobile_transporte_estado_chofer'),

    # Dotación y Personal (Fichas GDO)
    path('dotacion/lista/', api_mobile.mobile_dotacion_lista, name='mobile_dotacion_lista'),
    # Las rutas específicas van antes: <path:rut> también captura "/editar" y "/accion"
    path('dotacion/ficha/<path:rut>/editar/', api_mobile.mobile_dotacion_ficha_editar, name='mobile_dotacion_ficha_editar'),
    path('dotacion/ficha/<path:rut>/accion/', api_mobile.mobile_dotacion_ficha_accion, name='mobile_dotacion_ficha_accion'),
    path('dotacion/ficha/<path:rut>/', api_mobile.mobile_dotacion_ficha, name='mobile_dotacion_ficha'),

    # Reclutamiento: asistencia a inducción (reconocimiento facial o RUT)
    path('reclutamiento/asistencia/estado/', reclutamiento_api_mobile.mobile_asistencia_estado, name='mobile_reclutamiento_asistencia_estado'),
    path('reclutamiento/asistencia/identificar/', reclutamiento_api_mobile.mobile_asistencia_identificar, name='mobile_reclutamiento_asistencia_identificar'),
    path('reclutamiento/asistencia/marcar/', reclutamiento_api_mobile.mobile_asistencia_marcar, name='mobile_reclutamiento_asistencia_marcar'),
]
