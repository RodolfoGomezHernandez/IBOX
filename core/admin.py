from django.contrib import admin

from .intranet_content import CONTENT_EDITOR_GROUPS
from .models import (
    CargaInformacion,
    EvaluationCampaign,
    EvaluationCampaignAssignmentConfig,
    EvaluationDimension,
    EvaluationForm,
    EvaluationQuestion,
    EvaluationQuestionOption,
    EvaluationSection,
    EvaluationSectionItem,
    EvaluationSubDimension,
    EvaluationTaskSubmission,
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


class EvaluationSectionInline(admin.TabularInline):
    model = EvaluationSection
    extra = 0
    fields = ('title', 'weight_percentage', 'sort_order')


class EvaluationDimensionInline(admin.TabularInline):
    model = EvaluationDimension
    extra = 0
    fields = ('name', 'weight_percentage')


@admin.register(EvaluationCampaign)
class EvaluationCampaignAdmin(IntranetEditorAdmin):
    list_display = ('title', 'is_active', 'start_date', 'end_date', 'forms_count', 'updated_at')
    list_filter = ('is_active', 'start_date', 'end_date', 'updated_at')
    search_fields = ('title', 'description', 'evaluation_forms__title')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [EvaluationDimensionInline]

    @admin.display(description='Formularios')
    def forms_count(self, obj):
        return obj.evaluation_forms.count()


class EvaluationSubDimensionInline(admin.TabularInline):
    model = EvaluationSubDimension
    extra = 0
    fields = ('name', 'weight_percentage')


@admin.register(EvaluationDimension)
class EvaluationDimensionAdmin(IntranetEditorAdmin):
    list_display = ('name', 'campaign', 'weight_percentage')
    list_filter = ('campaign',)
    search_fields = ('name', 'description', 'campaign__title')
    inlines = [EvaluationSubDimensionInline]


@admin.register(EvaluationSubDimension)
class EvaluationSubDimensionAdmin(IntranetEditorAdmin):
    list_display = ('name', 'dimension', 'weight_percentage')
    list_filter = ('dimension__campaign',)
    search_fields = ('name', 'description', 'dimension__name', 'dimension__campaign__title')


@admin.register(EvaluationCampaignAssignmentConfig)
class EvaluationCampaignAssignmentConfigAdmin(IntranetEditorAdmin):
    list_display = ('campaign', 'restrict_visibility', 'updated_at')
    list_filter = ('restrict_visibility', 'updated_at')
    search_fields = ('campaign__title',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(EvaluationForm)
class EvaluationFormAdmin(IntranetEditorAdmin):
    list_display = ('title', 'campaign', 'use_weighting', 'is_published', 'created_by', 'updated_at')
    list_filter = ('campaign', 'is_published', 'updated_at')
    search_fields = ('title', 'description', 'intro_message', 'campaign__title')
    inlines = [EvaluationSectionInline]


@admin.register(EvaluationSectionItem)
class EvaluationSectionItemAdmin(IntranetEditorAdmin):
    list_display = ('title', 'section', 'weight_percentage', 'sort_order')
    list_filter = ('section__evaluation_form',)
    search_fields = ('title', 'description', 'section__title', 'section__evaluation_form__title')
    ordering = ('section', 'sort_order', 'id')


class EvaluationQuestionOptionInline(admin.TabularInline):
    model = EvaluationQuestionOption
    extra = 0
    fields = ('kind', 'label', 'sort_order')


@admin.register(EvaluationQuestion)
class EvaluationQuestionAdmin(IntranetEditorAdmin):
    list_display = ('evaluation_form', 'section', 'item', 'question_type', 'weight_percentage', 'is_required', 'sort_order')
    list_filter = ('question_type', 'is_required')
    search_fields = ('prompt', 'description', 'evaluation_form__title')
    ordering = ('evaluation_form', 'section', 'sort_order', 'id')
    inlines = [EvaluationQuestionOptionInline]





@admin.register(EvaluationTaskSubmission)
class EvaluationTaskSubmissionAdmin(admin.ModelAdmin):
    list_display = ('evaluation_form', 'evaluator_user', 'evaluated_colaborador', 'completed_at')
    list_filter = ('evaluation_form', 'completed_at')
    search_fields = (
        'evaluator_user__username', 
        'evaluator_user__first_name', 
        'evaluator_user__last_name',
        'evaluated_colaborador__rut', 
        'evaluated_colaborador__nombres', 
        'evaluated_colaborador__apellidos'
    )
    readonly_fields = ('completed_at',)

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
