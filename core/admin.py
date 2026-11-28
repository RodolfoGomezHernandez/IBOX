from django.contrib import admin

from .models import CargaInformacion


@admin.register(CargaInformacion)
class CargaInformacionAdmin(admin.ModelAdmin):
    list_display = ('tipo', 'usuario', 'fecha_carga', 'procesado')
    list_filter = ('tipo', 'procesado', 'fecha_carga')
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name')


from .models import LoginLog, ActivityLog, PageVisitLog, IPBloqueada

@admin.register(LoginLog)
class LoginLogAdmin(admin.ModelAdmin):
    list_display = ('user_nombre', 'user_rut', 'username_attempted', 'is_success', 'ip_address', 'timestamp')
    list_filter = ('is_success', 'timestamp')
    search_fields = ('user_nombre', 'user_rut', 'username_attempted', 'ip_address')

@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('user_nombre', 'user_rut', 'action', 'model_name', 'object_repr', 'timestamp')
    list_filter = ('action', 'model_name', 'timestamp')
    search_fields = ('user_nombre', 'user_rut', 'model_name', 'object_repr')

@admin.register(PageVisitLog)
class PageVisitLogAdmin(admin.ModelAdmin):
    list_display = ('user_nombre', 'user_rut', 'module', 'path', 'method', 'ip_address', 'timestamp')
    list_filter = ('module', 'method', 'timestamp')
    search_fields = ('user_nombre', 'user_rut', 'module', 'path', 'page_name')

@admin.register(IPBloqueada)
class IPBloqueadaAdmin(admin.ModelAdmin):
    list_display = ('ip_address', 'razon', 'intentos_fallidos', 'es_permanente', 'activa', 'bloqueada_en', 'expira_en')
    list_filter = ('activa', 'es_permanente')
    search_fields = ('ip_address', 'razon')
    actions = ['desbloquear_ips']

    @admin.action(description='Desbloquear IPs seleccionadas')
    def desbloquear_ips(self, request, queryset):
        count = queryset.update(activa=False)
        self.message_user(request, f'{count} IP(s) desbloqueadas exitosamente.')
