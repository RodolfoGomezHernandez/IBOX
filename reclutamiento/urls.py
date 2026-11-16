from django.urls import path
from . import views

urlpatterns = [
    path('solicitudes/', views.ListaSolicitudesView.as_view(), name='lista_solicitudes'),
    path('solicitudes/nueva/', views.crear_solicitud, name='crear_solicitud'),
    path('solicitudes/<int:pk>/editar/', views.SolicitudDotacionUpdateView.as_view(), name='editar_solicitud'),
    path('solicitudes/<int:pk>/eliminar/', views.eliminar_solicitud, name='eliminar_solicitud'),
    path('solicitudes/<int:pk>/cerrar/', views.cerrar_solicitud, name='cerrar_solicitud'),
    path('solicitudes/cerrar-lote/', views.cerrar_solicitudes_lote, name='cerrar_solicitudes_lote'),
    path('solicitudes/<int:pk>/reabrir/', views.reabrir_solicitud, name='reabrir_solicitud'),
    path('solicitudes/reabrir-lote/', views.reabrir_solicitudes_lote, name='reabrir_solicitudes_lote'),
    path('solicitudes/eliminar-cargos/', views.eliminar_cargos_lote, name='eliminar_cargos_lote'),
    path('solicitudes/reorganizar-charlas/', views.api_reorganizar_charlas, name='api_reorganizar_charlas'),
    # Sección mandante
    path('solicitudes/seccion/<int:pk>/editar/', views.editar_seccion, name='editar_seccion'),
    path('solicitudes/seccion/<int:pk>/cerrar/', views.cerrar_seccion, name='cerrar_seccion'),
    path('solicitudes/seccion/<int:pk>/eliminar/', views.eliminar_seccion_view, name='eliminar_seccion'),
    path('solicitudes/seccion/<int:pk>/responsable-charla/', views.api_asignar_responsable_charla_seccion, name='api_asignar_responsable_charla_seccion'),
    path('solicitudes/seccion/<int:pk>/reclutador/', views.api_asignar_reclutador_seccion, name='api_asignar_reclutador_seccion'),
    path('solicitudes/seccion/<int:pk>/configuracion/', views.configurar_mensaje_seccion, name='configuracion_reclutamiento_seccion'),
    path('solicitudes/seccion/<int:pk>/historico/', views.reporte_historico_seccion, name='reporte_historico_seccion'),
    path('solicitudes/<int:pk>/previsualizar-cierre/', views.api_previsualizar_cierre_solicitud, name='api_previsualizar_cierre_solicitud'),
    path('solicitudes/<int:pk>/historico/', views.reporte_historico_solicitud, name='reporte_historico_solicitud'),
    path('solicitudes/<int:pk>/exportar-historico/', views.exportar_historico_solicitud_excel, name='exportar_historico_solicitud_excel'),
    path('solicitudes/exportar-excel/', views.exportar_todas_solicitudes_excel, name='exportar_todas_solicitudes_excel'),
    path('solicitudes/api/sincronizar-filtros/', views.api_sincronizar_filtros_solicitudes, name='api_sincronizar_filtros_solicitudes'),
    path('responsables-charla/api/', views.api_responsables_charla, name='api_responsables_charla'),
    path('solicitudes/<int:pk>/asignar-responsable-charla/', views.api_asignar_responsable_charla_solicitud, name='api_asignar_responsable_charla_solicitud'),

    # La ruta 'bot/incoming/' (webhook de Twilio) se retiró: era pública,
    # sin CSRF y sin validar la firma de Twilio, así que cualquiera podía
    # crear candidatos posteando a esa URL.

    # Mantenedor
    path('configuracion/experiencias/', views.administracion_experiencias_view, name='administracion_experiencias'),
    path('solicitudes/<int:pk>/configuracion/', views.configurar_mensaje, name='configuracion_reclutamiento'),
    path('candidatos/', views.ListaCandidatosView.as_view(), name='lista_candidatos'),
    path('candidatos/nuevo/', views.CandidatoCreateView.as_view(), name='crear_candidato'),
    path('candidatos/<int:pk>/editar/', views.CandidatoUpdateView.as_view(), name='editar_candidato'),
    path('candidatos/carga-masiva/', views.carga_masiva_candidatos, name='carga_masiva_candidatos'),
    path('candidatos/descargar-plantilla/', views.descargar_plantilla_candidatos, name='descargar_plantilla_candidatos'),
    path('candidatos/api/verificar-rut/', views.verificar_rut_bloqueado, name='verificar_rut_bloqueado'),
    path('candidatos/api/verificar-telefono/', views.verificar_telefono_duplicado, name='verificar_telefono_duplicado'),
    path('candidatos/api/<int:pk>/seguimiento/', views.actualizar_seguimiento_candidato, name='actualizar_seguimiento_candidato'),
    path('candidatos/api/<int:pk>/agregar-evento/', views.api_agregar_evento_candidato, name='api_agregar_evento_candidato'),
    path('candidatos/api/<int:pk>/rechazar/', views.rechazar_candidato, name='rechazar_candidato'),
    path('candidatos/api/<int:pk>/liberar/', views.liberar_candidato_api, name='liberar_candidato_api'),
    path('candidatos/api/<int:pk>/asignar/', views.asignar_reclutador, name='asignar_reclutador'),
    path('candidatos/api/<int:pk>/contratar/', views.contratar_candidato_individual, name='contratar_candidato_individual'),
    path('candidatos/api/contratar-masivo/', views.contratar_candidatos_masivo, name='contratar_candidatos_masivo'),
    path('candidatos/api/asignar-masivo/', views.asignar_reclutador_masivo, name='asignar_reclutador_masivo'),
    path('candidatos/api/expirar-links/', views.expirar_links_masivo, name='expirar_links_masivo'),
    path('candidatos/api/eliminar-fotos/', views.eliminar_fotos_candidatos_api, name='eliminar_fotos_candidatos_api'),
    path('candidatos/api/<int:pk>/eliminar-foto/', views.eliminar_fotos_candidatos_api, name='eliminar_foto_candidato_individual'),
    path('candidatos/<int:pk>/foto/<str:tipo>/', views.descargar_foto_candidato, name='descargar_foto_candidato'),
    path('eventos/<int:pk>/imagen/', views.descargar_imagen_evento_candidato, name='descargar_imagen_evento_candidato'),
    path('eventos/adjuntos/<int:pk>/imagen/', views.descargar_adjunto_evento_candidato, name='descargar_adjunto_evento_candidato'),
    path('candidatos/fotos-masivas/', views.descargar_fotos_masivo, name='descargar_fotos_masivo'),
    path('candidatos/exportar-excel/', views.exportar_candidatos_excel, name='exportar_candidatos_excel'),
    path('candidatos/descargar-fichas-pdf/', views.descargar_fichas_contratacion_pdf, name='descargar_fichas_pdf'),
    path('candidatos/exportar-fichas-pdf/', views.descargar_fichas_contratacion_pdf, name='exportar_fichas_pdf'),
    path('candidatos/api/ids-filtrados/', views.api_ids_filtrados, name='api_ids_filtrados'),
    path('candidatos/api/conteo-base-general/', views.api_conteo_base_general, name='api_conteo_base_general'),
    
    # Portal Público
    path('postular/', views.RegistroPublicoView.as_view(), name='registro_publico'),
    path('postular/exito/', views.registro_publico_exito, name='registro_publico_exito'),
    path('politica-privacidad/', views.politica_privacidad_view, name='politica_privacidad'),
    path('subir-postulacion/<str:token>/', views.subir_postulacion, name='subir_postulacion'),
    path('subir-fotos/<str:token>/', views.subir_postulacion, name='subir_fotos_seguro'),
    path('api/<int:pk>/whatsapp-link/', views.api_generar_link_whatsapp, name='api_generar_link_whatsapp'),
    path('api/enviar-citacion-whatsapp/', views.api_enviar_citacion_whatsapp, name='api_enviar_citacion_whatsapp'),
    path('api/verificar-estado-whatsapp/', views.api_verificar_estado_whatsapp, name='api_verificar_estado_whatsapp'),
    path('api/estado-limite-whatsapp/', views.api_estado_limite_whatsapp, name='api_estado_limite_whatsapp'),
    path('solicitudes/<int:pk>/cargar-ruts-masivo/', views.carga_masiva_ruts_solicitud, name='carga_masiva_ruts_solicitud'),
    path('candidatos/api/mover-masivo/', views.mover_candidatos_masivo, name='mover_candidatos_masivo'),
    path('candidatos/api/eliminar-masivo/', views.eliminar_candidatos_masivo, name='eliminar_candidatos_masivo'),
    path('candidatos/api/reactivar-masivo/', views.reactivar_postulantes_masivo, name='reactivar_postulantes_masivo'),
    path('candidatos/api/desbloquear/', views.api_desbloquear_candidato, name='api_desbloquear_candidato'),
    path('candidatos/api/bloquear/', views.api_bloquear_candidato, name='api_bloquear_candidato'),

    # Analítica y KPIs de Captura
    path('metricas-captura/', views.kpis_captura_view, name='kpis_captura'),
    path('api/metricas-captura/', views.api_datos_kpis_captura, name='api_datos_kpis_captura'),

    # Analítica y KPIs de Temporadas (Campaña de Fruta / Períodos)
    path('metricas-temporadas/', views.kpis_temporadas_view, name='kpis_temporadas'),
    path('api/metricas-temporadas/', views.api_datos_kpis_temporada, name='api_datos_kpis_temporada'),

    # Mantenedor de Temporadas y Cumplimiento Ley N° 21.719
    path('configuracion/temporadas/', views.administracion_temporadas_view, name='administracion_temporadas'),
    path('api/anonimizar-postulantes/', views.api_anonimizar_postulantes_legal, name='api_anonimizar_postulantes_legal'),
]