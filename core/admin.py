from django.contrib import admin

from .intranet_content import CONTENT_EDITOR_GROUPS
from .models import (
    CargaInformacion,
    IntranetAnnouncement,
    IntranetAnnouncementPhoto,
    IntranetConfig,
    IntranetMinute,
    IntranetResource,
)


class IntranetEditorAdmin(admin.ModelAdmin):
    def _can_manage_content(self, request):
        return request.user.is_superuser or request.user.groups.filter(name__in=CONTENT_EDITOR_GROUPS).exists()

    def has_module_permission(self, request):
        return self._can_manage_content(request)

    def has_view_permission(self, request, obj=None):
        return self._can_manage_content(request)

    def has_add_permission(self, request):
        return self._can_manage_content(request)

    def has_change_permission(self, request, obj=None):
        return self._can_manage_content(request)

    def has_delete_permission(self, request, obj=None):
        return self._can_manage_content(request)


@admin.register(CargaInformacion)
class CargaInformacionAdmin(admin.ModelAdmin):
    list_display = ('tipo', 'usuario', 'fecha_carga', 'procesado')
    list_filter = ('tipo', 'procesado', 'fecha_carga')
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name')


@admin.register(IntranetConfig)
class IntranetConfigAdmin(IntranetEditorAdmin):
    list_display = ('site_name', 'welcome_prefix', 'updated_at')


class IntranetAnnouncementPhotoInline(admin.TabularInline):
    model = IntranetAnnouncementPhoto
    extra = 0
    fields = ('image', 'sort_order')


@admin.register(IntranetAnnouncement)
class IntranetAnnouncementAdmin(IntranetEditorAdmin):
    list_display = ('title', 'category', 'pinned', 'is_published', 'published_at', 'sort_order')
    list_filter = ('category', 'pinned', 'is_published')
    search_fields = ('title', 'summary', 'body')
    ordering = ('-pinned', 'sort_order', '-published_at')
    inlines = [IntranetAnnouncementPhotoInline]


@admin.register(IntranetResource)
class IntranetResourceAdmin(IntranetEditorAdmin):
    list_display = ('title', 'category', 'is_published', 'sort_order', 'open_in_new_tab')
    list_filter = ('category', 'is_published', 'open_in_new_tab')
    search_fields = ('title', 'description', 'url')
    ordering = ('category', 'sort_order', 'title')


@admin.register(IntranetMinute)
class IntranetMinuteAdmin(IntranetEditorAdmin):
    list_display = ('meeting_date', 'title', 'is_published', 'updated_at')
    list_filter = ('is_published', 'meeting_date')
    search_fields = ('title', 'summary', 'body')
    ordering = ('-meeting_date', '-updated_at')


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
