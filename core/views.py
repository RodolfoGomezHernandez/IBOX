from datetime import date, timedelta, datetime
from pathlib import Path
from decimal import Decimal, InvalidOperation
from io import BytesIO
import json
import os
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.cache import never_cache
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import Count, F, Max, Prefetch, Q
from django.db.models.functions import Coalesce
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.decorators import group_required, user_has_group_access
from core.forms import (
    EvaluationAssignmentConfigForm,
    EvaluationCampaignForm,
    EvaluationDimensionForm,
    EvaluationFormConfigForm,
    EvaluationQuestionForm,
    EvaluationSectionForm,
    EvaluationSectionItemForm,
    EvaluationSubDimensionForm,
    IntranetAnnouncementForm,
    IntranetConfigForm,
    IntranetMinuteForm,
    IntranetResourceForm,
    UserProfileUpdateForm,
    BiometricProfileForm,
    BiometricProfileQuickUpdateForm,
)
from core.intranet_content import (
    CONTENT_EDITOR_GROUPS,
    GDO_GROUPS,
    GDO_WORKSTREAMS,
    INSTITUTIONAL_PILLARS,
    build_gdo_resources,
)
from core.models import (
    EvaluationAssignmentConfig,
    EvaluationCampaign,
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
    LoginLog,
    ActivityLog,
    BiometricProfile,
    Notificacion,
)
from apps.administracion_finanzas.rrhh.rut import rut_variantes
from apps.administracion_finanzas.rrhh.models import (
    Colaborador,
    PerfilCargo,
    PerfilCargoRelacion,
    normalizar_gerencia_oficial,
    normalizar_seccion_estandar,
    normalizar_texto_match,
)

WEEKDAY_LABELS = {
    0: 'lunes',
    1: 'martes',
    2: 'miercoles',
    3: 'jueves',
    4: 'viernes',
    5: 'sabado',
    6: 'domingo',
}

MONTH_LABELS = {
    1: 'enero',
    2: 'febrero',
    3: 'marzo',
    4: 'abril',
    5: 'mayo',
    6: 'junio',
    7: 'julio',
    8: 'agosto',
    9: 'septiembre',
    10: 'octubre',
    11: 'noviembre',
    12: 'diciembre',
}

AuthUser = get_user_model()

CONTENT_EDITOR_GROUPS = {'GDO - Administrador', 'GDO - Comunicaciones', 'GDO', 'APP'}
GDO_ADMINISTRATIVE_TOOLS_GROUPS = {'GDO - Administrador', 'GDO - Lider', 'GDO', 'APP'}


def _user_can_manage_evaluation_campaigns(user):
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name__in=GDO_ADMINISTRATIVE_TOOLS_GROUPS).exists()
    )


MODULES = [
    {
        'title': 'Gestión de Dotación',
        'description': 'Maestro de colaboradores, contratos, bloqueados y reportes base.',
        'url_name': 'dotacion_index',
        'primary_action_label': 'Abrir dotación',
        'secondary_action_label': 'Ir al mantenedor',
        'secondary_url_name': 'dotacion_mantenedor',
        'groups': {'RRHH_Dotacion', 'Administrador'},
        'icon': 'fa-users',
        'accent': 'blue',
    },
    {
        'title': 'Reclutamiento y Selección',
        'description': 'Gestión de solicitudes de dotación, postulaciones, candidatos y temporadas.',
        'url_name': 'lista_solicitudes',
        'primary_action_label': 'Ver solicitudes',
        'secondary_action_label': 'Ver candidatos',
        'secondary_url_name': 'lista_candidatos',
        'groups': {'Reclutamiento', 'Administrador'},
        'icon': 'fa-user-plus',
        'accent': 'amber',
    },
]

ACCENT_STYLES = {
    'blue': {
        'badge': 'bg-blue-100 text-blue-700 border-blue-200',
        'icon': 'bg-blue-600 text-white shadow-blue-900/30',
        'button': 'bg-blue-600 hover:bg-blue-700 text-white',
        'soft_button': 'bg-blue-50 hover:bg-blue-100 text-blue-700',
        'border': 'border-blue-200',
    },
    'amber': {
        'badge': 'bg-amber-100 text-amber-700 border-amber-200',
        'icon': 'bg-amber-500 text-white shadow-amber-900/30',
        'button': 'bg-amber-500 hover:bg-amber-600 text-white',
        'soft_button': 'bg-amber-50 hover:bg-amber-100 text-amber-700',
        'border': 'border-amber-200',
    },
    'emerald': {
        'badge': 'bg-emerald-100 text-emerald-700 border-emerald-200',
        'icon': 'bg-emerald-600 text-white shadow-emerald-900/30',
        'button': 'bg-emerald-600 hover:bg-emerald-700 text-white',
        'soft_button': 'bg-emerald-50 hover:bg-emerald-100 text-emerald-700',
        'border': 'border-emerald-200',
    },
    'indigo': {
        'badge': 'bg-indigo-100 text-indigo-700 border-indigo-200',
        'icon': 'bg-indigo-600 text-white shadow-indigo-900/30',
        'button': 'bg-indigo-600 hover:bg-indigo-700 text-white',
        'soft_button': 'bg-indigo-50 hover:bg-indigo-100 text-indigo-700',
        'border': 'border-indigo-200',
    },
    'rose': {
        'badge': 'bg-rose-100 text-rose-700 border-rose-200',
        'icon': 'bg-rose-600 text-white shadow-rose-900/30',
        'button': 'bg-rose-600 hover:bg-rose-700 text-white',
        'soft_button': 'bg-rose-50 hover:bg-rose-100 text-rose-700',
        'border': 'border-rose-200',
    },
}

INTRANET_SECTIONS = [
    {
        'slug': 'inicio',
        'label': 'Inicio',
        'url_name': 'dashboard',
        'icon': 'fa-house',
        'description': 'Portada principal con bienvenida y accesos rapidos.',
    },
]

COLLABORATIVE_TOOLS_GROUPS = {'APP'}


def _format_spanish_date(current_date):
    return current_date.strftime('%d/%m/%Y')


def _module_is_visible(user, module):
    return any(user_has_group_access(user, group_name) for group_name in module['groups'])


def _is_gdo_user(user):
    return any(user_has_group_access(user, group_name) for group_name in GDO_GROUPS)


def _can_edit_intranet_content(user, user_group_names):
    return user.is_superuser or bool(user_group_names & CONTENT_EDITOR_GROUPS)


def _build_visible_modules(user):
    modules = []
    for module in MODULES:
        if not _module_is_visible(user, module):
            continue

        modules.append(
            {
                **module,
                'url': reverse(module['url_name']),
                'secondary_url': reverse(module['secondary_url_name']) if module['secondary_url_name'] else None,
                'styles': ACCENT_STYLES[module['accent']],
            }
        )
    return modules


def _build_home_links(visible_modules, is_gdo_user=False):
    links = []
    for module in visible_modules:
        links.append(
            {
                'label': module['title'],
                'description': module['description'],
                'url': module['url'],
                'icon': module['icon'],
                'eyebrow': 'Modulo',
                'external': False,
            }
        )
    return links


def _get_intranet_config():
    return IntranetConfig.objects.order_by('id').first() or IntranetConfig()


def _resolve_user_display_name(user):
    if not user or not user.is_authenticated:
        return ''
    first_name = (user.first_name or '').strip()
    last_name = (user.last_name or '').strip()
    if first_name and last_name:
        return f'{first_name} {last_name}'.strip()

    colaborador = _get_linked_colaborador_for_user(user)
    if colaborador:
        nombres = (colaborador.nombres or '').strip()
        primer_nombre = nombres.split()[0] if nombres else ''
        primer_apellido = (colaborador.primer_apellido or '').strip()
        if primer_nombre and primer_apellido:
            return f'{primer_nombre} {primer_apellido}'.strip()
        if colaborador.nombre_completo:
            partes = colaborador.nombre_completo.strip().split()
            if len(partes) >= 2:
                return f'{partes[0]} {partes[1]}'.strip()
            return colaborador.nombre_completo.strip()

    if first_name:
        return first_name
    return user.username


def _get_welcome_label(config, user):
    display_name = _resolve_user_display_name(user)
    return f'{config.welcome_prefix} {display_name.upper()}'


def _current_week_range(current_date):
    week_start = current_date - timedelta(days=current_date.weekday())
    week_end = week_start + timedelta(days=6)
    return week_start, week_end


def _fecha_cumpleanos_en_anio(fecha_nacimiento, anio):
    """Retorna la fecha de celebracion del cumpleanos en el anio indicado (29/02 pasa al 28/02 en anios no bisiestos)."""
    try:
        return date(anio, fecha_nacimiento.month, fecha_nacimiento.day)
    except ValueError:
        return date(anio, 2, 28)


def _build_nearby_birthdays(current_date):
    photo_fields = _get_colaborador_photo_fields()
    day_window = {
        current_date - timedelta(days=1): 'Ayer',
        current_date: 'Hoy',
        current_date + timedelta(days=1): 'Manana',
    }
    anios_ventana = sorted({fecha_obj.year for fecha_obj in day_window})
    meses_ventana = {fecha_obj.month for fecha_obj in day_window}
    vigentes = (
        Colaborador.objects.vigentes()
        .filter(fecha_nacimiento__isnull=False, fecha_nacimiento__month__in=meses_ventana)
        .exclude(nombre_completo='')
        .only('nombre_completo', 'fecha_nacimiento', *photo_fields)
    )
    birthdays = []
    for colaborador in vigentes:
        birthday = colaborador.fecha_nacimiento
        for anio in anios_ventana:
            occurrence = _fecha_cumpleanos_en_anio(birthday, anio)
            relative_label = day_window.get(occurrence)
            if relative_label:
                birthdays.append(
                    {
                        'name': colaborador.nombre_completo,
                        'relative_label': relative_label,
                        'day_label': occurrence.strftime('%d/%m/%Y'),
                        'photo_url': _extract_colaborador_photo_url(colaborador, photo_fields),
                        'initials': _build_name_initials(colaborador.nombre_completo),
                        'sort_key': (occurrence, colaborador.nombre_completo),
                    }
                )
                break

    birthdays.sort(key=lambda item: item['sort_key'])
    for item in birthdays:
        item.pop('sort_key', None)
    return birthdays


def _content_admin_links():
    links = {}
    for key, name in [
        ('manager', 'intranet_manager'),
        ('home_manager', 'intranet_home_manager'),
        ('news_manager', 'intranet_news_manager'),
        ('minutes_manager', 'intranet_minutes_manager'),
        ('organization_manager', 'intranet_organization_manager'),
        ('benefits_manager', 'intranet_benefits_manager'),
        ('announcement_new', 'intranet_announcement_create'),
        ('minute_new', 'intranet_minute_create'),
        ('resource_new', 'intranet_resource_create'),
    ]:
        try:
            links[key] = reverse(name)
        except Exception:
            links[key] = '#'
    return links


def _build_intranet_sections(active_url_name=None):
    sections = []
    for section in INTRANET_SECTIONS:
        sections.append(
            {
                **section,
                'url': reverse(section['url_name']),
                'is_active': section['url_name'] == active_url_name,
            }
        )
    return sections


def _get_published_announcements(limit=None, user=None):
    from core.audience_utils import user_can_view_announcement
    queryset = IntranetAnnouncement.objects.filter(is_published=True).prefetch_related(
        Prefetch('album_images', queryset=IntranetAnnouncementPhoto.objects.order_by('sort_order', 'created_at', 'id'))
    )
    items = [ann for ann in queryset if user_can_view_announcement(user, ann)]
    if user and getattr(user, 'is_authenticated', False):
        from core.models import IntranetAnnouncementEvaluationSubmission
        submitted_announcement_ids = set(
            IntranetAnnouncementEvaluationSubmission.objects.filter(
                user=user,
                announcement_id__in=[ann.id for ann in items]
            ).values_list('announcement_id', flat=True)
        )
        for ann in items:
            ann.user_has_submitted = ann.id in submitted_announcement_ids
    else:
        for ann in items:
            ann.user_has_submitted = False

    if limit:
        items = items[:limit]
    return items


def _get_home_carousel_announcements(limit=4, user=None):
    from core.audience_utils import user_can_view_announcement
    queryset = (
        IntranetAnnouncement.objects.filter(is_published=True)
        .prefetch_related(
            Prefetch('album_images', queryset=IntranetAnnouncementPhoto.objects.order_by('sort_order', 'created_at', 'id'))
        )
        .annotate(display_date=Coalesce('published_at', 'created_at'))
        .order_by('-display_date', '-created_at')
    )
    items = [ann for ann in queryset if user_can_view_announcement(user, ann)]
    if user and getattr(user, 'is_authenticated', False):
        from core.models import IntranetAnnouncementEvaluationSubmission
        submitted_announcement_ids = set(
            IntranetAnnouncementEvaluationSubmission.objects.filter(
                user=user,
                announcement_id__in=[ann.id for ann in items]
            ).values_list('announcement_id', flat=True)
        )
        for ann in items:
            ann.user_has_submitted = ann.id in submitted_announcement_ids
    else:
        for ann in items:
            ann.user_has_submitted = False

    return items[:limit]


def _get_published_resources():
    return list(IntranetResource.objects.filter(is_published=True))


def _get_published_minutes(limit=None):
    queryset = IntranetMinute.objects.filter(is_published=True)
    if limit:
        queryset = queryset[:limit]
    return list(queryset)


def _group_resources_by_category(resources):
    grouped_resources = []
    for category, label in IntranetResource.Category.choices:
        items = [resource for resource in resources if resource.category == category]
        if items:
            grouped_resources.append(
                {
                    'key': category,
                    'label': label,
                    'items': items,
                }
            )
    return grouped_resources


def _is_indefinite_contract(contract_type):
    return normalizar_texto_match(contract_type) == 'INDEFINIDO'


def _build_name_initials(full_name):
    if not full_name:
        return '??'

    tokens = [token for token in full_name.strip().split() if token]
    if not tokens:
        return '??'

    if len(tokens) == 1:
        return tokens[0][:2].upper()

    return f'{tokens[0][0]}{tokens[-1][0]}'.upper()


def _get_colaborador_photo_fields():
    candidate_fields = ('foto', 'photo', 'avatar', 'imagen', 'imagen_perfil')
    model_field_names = {field.name for field in Colaborador._meta.get_fields()}
    return [field_name for field_name in candidate_fields if field_name in model_field_names]


def _extract_colaborador_photo_url(colaborador, photo_fields):
    for field_name in photo_fields:
        field_value = getattr(colaborador, field_name, None)
        if not field_value:
            continue

        field_url = getattr(field_value, 'url', None)
        if field_url:
            return field_url

        if isinstance(field_value, str):
            return field_value

    return None


def _build_organization_directory():
    photo_fields = _get_colaborador_photo_fields()

    colaboradores = (
        Colaborador.objects.vigentes()
        .exclude(nombre_completo='')
        .only('nombre_completo', 'cargo', 'area', 'seccion', 'email', 'telefono', 'tipo_contrato', *photo_fields)
        .order_by('area', 'seccion', 'nombre_completo')
    )

    directory_groups = []
    gerencia_index = {}

    for colaborador in colaboradores:
        if not _is_indefinite_contract(colaborador.tipo_contrato):
            continue

        gerencia_label = normalizar_gerencia_oficial(colaborador.area) or 'Sin gerencia'
        seccion_label = colaborador.seccion or 'Sin seccion'

        gerencia_group = gerencia_index.get(gerencia_label)
        if gerencia_group is None:
            gerencia_group = {
                'gerencia': gerencia_label,
                'total_people': 0,
                'sections': [],
                '_section_index': {},
            }
            gerencia_index[gerencia_label] = gerencia_group
            directory_groups.append(gerencia_group)

        section_group = gerencia_group['_section_index'].get(seccion_label)
        if section_group is None:
            section_group = {
                'seccion': seccion_label,
                'people': [],
            }
            gerencia_group['_section_index'][seccion_label] = section_group
            gerencia_group['sections'].append(section_group)

        section_group['people'].append(
            {
                'nombre_completo': colaborador.nombre_completo,
                'cargo': colaborador.cargo,
                'email': colaborador.email,
                'telefono': colaborador.telefono,
                'photo_url': _extract_colaborador_photo_url(colaborador, photo_fields),
                'initials': _build_name_initials(colaborador.nombre_completo),
            }
        )
        gerencia_group['total_people'] += 1

    for gerencia_group in directory_groups:
        gerencia_group.pop('_section_index', None)

    return directory_groups


def _build_org_area_summary():
    perfiles = (
        PerfilCargo.objects.filter(activo=True)
        .select_related('jefatura_colaborador')
        .only('gerencia', 'area', 'nombre_cargo', 'jefatura_colaborador__nombre_completo')
        .order_by('gerencia', 'area', 'nombre_cargo')
    )

    grouped_summary = []
    gerencia_index = {}

    for perfil in perfiles:
        gerencia_label = normalizar_gerencia_oficial(perfil.gerencia) or 'Sin gerencia'
        seccion_label = perfil.area or 'Sin seccion'

        gerencia_group = gerencia_index.get(gerencia_label)
        if gerencia_group is None:
            gerencia_group = {
                'gerencia': gerencia_label,
                'sections': [],
                '_section_index': {},
            }
            gerencia_index[gerencia_label] = gerencia_group
            grouped_summary.append(gerencia_group)

        section_group = gerencia_group['_section_index'].get(seccion_label)
        if section_group is None:
            section_group = {
                'seccion': seccion_label,
                'roles': [],
            }
            gerencia_group['_section_index'][seccion_label] = section_group
            gerencia_group['sections'].append(section_group)

        section_group['roles'].append(
            {
                'cargo': perfil.nombre_cargo,
                'jefatura': perfil.jefatura_colaborador.nombre_completo if perfil.jefatura_colaborador_id else 'Por definir',
            }
        )

    for gerencia_group in grouped_summary:
        gerencia_group.pop('_section_index', None)

    return grouped_summary


def _build_org_dependency_tree(pending_tasks_by_target_rut=None):
    pending_tasks_by_target_rut = pending_tasks_by_target_rut or {}
    photo_fields = _get_colaborador_photo_fields()
    active_people = (
        Colaborador.objects.vigentes()
        .exclude(nombre_completo='')
        .only('rut', 'nombre_completo', 'cargo', 'perfil_cargo_id', *photo_fields)
        .order_by('nombre_completo')
    )
    profiles = (
        PerfilCargo.objects.filter(activo=True)
        .select_related('jefatura_colaborador')
        .prefetch_related(
            Prefetch(
                'relaciones',
                queryset=PerfilCargoRelacion.objects.only('perfil_id', 'tipo', 'nombre_cargo', 'orden').order_by('tipo', 'orden', 'id'),
            ),
            Prefetch('colaboradores', queryset=active_people),
        )
        .only(
            'id',
            'nombre_cargo',
            'gerencia',
            'area',
            'depende_de',
            'jefatura_colaborador__nombre_completo',
            'jefatura_colaborador__cargo',
            'jefatura_colaborador__perfil_cargo_id',
        )
        .order_by('gerencia', 'area', 'nombre_cargo')
    )

    grouped_nodes = {}
    for profile in profiles:
        gerencia_label = normalizar_gerencia_oficial(profile.gerencia) or 'Sin gerencia'
        area_label = normalizar_seccion_estandar(profile.area) or 'SIN SECCION'
        gerencia_key = normalizar_texto_match(gerencia_label)

        people = []
        has_pending_people = False
        pending_people_count = 0
        for colaborador in profile.colaboradores.all():
            pending_payload = pending_tasks_by_target_rut.get(colaborador.rut) or {}
            has_pending_evaluation = bool(pending_payload)
            if has_pending_evaluation:
                has_pending_people = True
                pending_people_count += 1
            people.append(
                {
                    'rut': colaborador.rut,
                    'name': colaborador.nombre_completo,
                    'photo_url': _extract_colaborador_photo_url(colaborador, photo_fields),
                    'initials': _build_name_initials(colaborador.nombre_completo),
                    'has_pending_evaluation': has_pending_evaluation,
                    'pending_tasks_count': int(pending_payload.get('pending_count') or 0),
                    'evaluation_url': pending_payload.get('direct_url') or pending_payload.get('queue_url') or '',
                }
            )

        people.sort(key=lambda item: (0 if item.get('has_pending_evaluation') else 1, item['name']))
        supervisados = [relation.nombre_cargo for relation in profile.relaciones.all() if relation.tipo == PerfilCargoRelacion.Tipo.SUPERVISADO]
        subrogantes = [relation.nombre_cargo for relation in profile.relaciones.all() if relation.tipo == PerfilCargoRelacion.Tipo.SUBROGANTE]
        jefatura_name = profile.jefatura_colaborador.nombre_completo if profile.jefatura_colaborador_id else ''
        jefatura_cargo = profile.jefatura_colaborador.cargo if profile.jefatura_colaborador_id else ''
        jefatura_profile_id = profile.jefatura_colaborador.perfil_cargo_id if profile.jefatura_colaborador_id else None

        grouped_nodes.setdefault(
            gerencia_key,
            {
                'key': gerencia_key,
                'label': gerencia_label,
                'gerencia': gerencia_label,
                'nodes': [],
            },
        )
        grouped_nodes[gerencia_key]['nodes'].append(
            {
                'id': profile.id,
                'cargo': profile.nombre_cargo or 'Cargo sin nombre',
                'area_label': area_label,
                'section_label': area_label,
                'section_key': normalizar_texto_match(area_label) or 'SIN_AREA',
                'depende_de': (profile.depende_de or '').strip(),
                'jefatura_nombre': jefatura_name,
                'jefatura_cargo': jefatura_cargo or '',
                'jefatura_profile_id': jefatura_profile_id,
                'people_preview': people[:2],
                'people_extra_count': max(0, len(people) - 2),
                'has_pending_people': has_pending_people,
                'pending_people_count': pending_people_count,
                'supervisados': supervisados,
                'subrogantes': subrogantes,
                'children': [],
            }
        )

    def select_parent_candidate(
        child_id,
        child_depende_de,
        child_jefatura_cargo,
        child_jefatura_profile_id,
        cargo_index,
        parent_map,
        valid_node_ids,
    ):
        candidate_ids = []
        if child_jefatura_profile_id:
            candidate_ids.append(child_jefatura_profile_id)

        dep_norm = normalizar_texto_match(child_depende_de)
        if dep_norm:
            candidate_ids.extend(cargo_index.get(dep_norm, []))

        if not candidate_ids and child_jefatura_cargo:
            jefe_norm = normalizar_texto_match(child_jefatura_cargo)
            if jefe_norm:
                candidate_ids.extend(cargo_index.get(jefe_norm, []))

        seen = set()
        ordered_candidate_ids = []
        for candidate_id in candidate_ids:
            if candidate_id in seen:
                continue
            seen.add(candidate_id)
            ordered_candidate_ids.append(candidate_id)

        for candidate_id in ordered_candidate_ids:
            if candidate_id not in valid_node_ids:
                continue
            if candidate_id == child_id:
                continue

            has_cycle = False
            cursor = candidate_id
            safety_guard = 0
            while cursor in parent_map and safety_guard < 100:
                cursor = parent_map[cursor]
                if cursor == child_id:
                    has_cycle = True
                    break
                safety_guard += 1

            if not has_cycle:
                return candidate_id

        return None

    tree_areas = []
    for gerencia_data in grouped_nodes.values():
        nodes = gerencia_data['nodes']
        nodes_by_id = {node['id']: node for node in nodes}
        cargo_index = {}
        for node in nodes:
            cargo_key = normalizar_texto_match(node['cargo'])
            if cargo_key:
                cargo_index.setdefault(cargo_key, []).append(node['id'])

        parent_map = {}
        valid_node_ids = set(nodes_by_id.keys())
        for node in nodes:
            parent_id = select_parent_candidate(
                node['id'],
                node['depende_de'],
                node['jefatura_cargo'],
                node['jefatura_profile_id'],
                cargo_index,
                parent_map,
                valid_node_ids,
            )
            if parent_id:
                parent_map[node['id']] = parent_id

        manager_nodes = []
        for node in nodes:
            cargo_tokens = set(normalizar_texto_match(node['cargo']).split())
            if 'GERENTE' in cargo_tokens or 'GERENTA' in cargo_tokens:
                manager_nodes.append(node)

        manager_nodes.sort(
            key=lambda item: (
                1 if item['depende_de'] else 0,
                1 if item['jefatura_cargo'] else 0,
                item['cargo'],
                item['id'],
            )
        )
        manager_node_ids = {node['id'] for node in manager_nodes}
        base_manager_id = manager_nodes[0]['id'] if manager_nodes else None

        related_node_ids = set(parent_map.keys()) | set(parent_map.values())
        visible_node_ids = set(related_node_ids)
        visible_node_ids.update(manager_node_ids)

        if not visible_node_ids:
            continue

        nodes = [node for node in nodes if node['id'] in visible_node_ids]
        nodes_by_id = {node['id']: node for node in nodes}
        parent_map = {
            child_id: parent_id
            for child_id, parent_id in parent_map.items()
            if child_id in visible_node_ids and parent_id in visible_node_ids
        }

        # El cargo gerente debe actuar como base de la gerencia, incluso si su seccion
        # difiere de la rama filtrada en pantalla.
        if base_manager_id in visible_node_ids:
            parent_map.pop(base_manager_id, None)
            for node in nodes:
                node_id = node['id']
                if node_id == base_manager_id:
                    continue
                if node_id not in parent_map:
                    parent_map[node_id] = base_manager_id

        for node in nodes:
            node['children'] = []

        for child_id, parent_id in parent_map.items():
            parent = nodes_by_id.get(parent_id)
            child = nodes_by_id.get(child_id)
            if parent and child:
                parent['children'].append(child)

        def sort_branch(node):
            node['children'].sort(key=lambda child: child['cargo'])
            for child in node['children']:
                sort_branch(child)

        def assign_branch_section(node, branch_key):
            node['branch_section_key'] = branch_key
            node['branch_section_label'] = branch_key
            for child in node['children']:
                assign_branch_section(child, branch_key)

        def annotate_section_scope(node):
            section_keys = {node['section_key']}
            for child in node['children']:
                section_keys.update(annotate_section_scope(child))
            sorted_keys = sorted(section_keys)
            node['tree_section_keys'] = sorted_keys
            node['tree_section_keys_csv'] = ','.join(sorted_keys)
            return section_keys

        roots = [node for node in nodes if node['id'] not in parent_map]
        roots.sort(key=lambda node: node['cargo'])

        if not roots and nodes:
            roots = sorted(nodes, key=lambda node: node['cargo'])[:1]

        for root in roots:
            sort_branch(root)
            if root['id'] == base_manager_id:
                root['is_area_base'] = True
                root['branch_section_key'] = 'all'
                root['branch_section_label'] = 'all'
                for child in root['children']:
                    assign_branch_section(child, child['section_key'])
            else:
                root['is_area_base'] = False
                assign_branch_section(root, root['section_key'])
            annotate_section_scope(root)

        section_filters = [{'key': 'all', 'label': 'Todas las secciones'}]
        section_index = {}
        for node in sorted(nodes, key=lambda item: item['section_label']):
            section_key = node['section_key']
            if section_key in section_index:
                continue
            section_index[section_key] = True
            section_filters.append(
                {
                    'key': section_key,
                    'label': node["section_label"],
                }
            )

        if not roots:
            continue

        tree_areas.append(
            {
                'key': gerencia_data['key'],
                'label': gerencia_data['label'],
                'total_cargos': len(nodes),
                'roots': roots,
                'section_filters': section_filters,
            }
        )

    tree_areas.sort(key=lambda area: area['label'])
    area_filters = [{'key': area['key'], 'label': area['label']} for area in tree_areas]

    return tree_areas, area_filters


def _build_intranet_base_context(request, *, active_url_name, pending_evaluation_summary=None):
    user_group_names = set(request.user.groups.values_list('name', flat=True))
    config = _get_intranet_config()
    is_gdo_user = _is_gdo_user(request.user)
    can_edit_intranet_content = _can_edit_intranet_content(request.user, user_group_names)
    if pending_evaluation_summary is None:
        pending_tasks = _build_pending_evaluation_tasks_for_user(request.user)
        pending_evaluation_summary = _build_pending_evaluation_summary(pending_tasks)
    else:
        pending_evaluation_summary = dict(pending_evaluation_summary)

    show_pending_modal = bool(request.session.pop('show_pending_evaluations_modal', False))
    pending_evaluation_summary['show_modal'] = bool(
        show_pending_modal and pending_evaluation_summary.get('pending_count', 0)
    )

    return {
        'intranet_config': config,
        'is_gdo_user': is_gdo_user,
        'show_admin_editor_links': can_edit_intranet_content,
        'content_admin_links': _content_admin_links(),
        'intranet_sections': _build_intranet_sections(active_url_name),
        'pending_evaluation_summary': pending_evaluation_summary,
    }


def _get_linked_colaborador_for_user(user):
    if not user:
        return None

    username_raw = str(getattr(user, 'username', '') or '').strip()
    if username_raw:
        from apps.administracion_finanzas.rrhh.rut import rut_variantes
        ruts = rut_variantes(username_raw)
        colaborador = Colaborador.objects.filter(rut__in=ruts).first()
        if colaborador:
            return colaborador

    email_candidates = []
    for raw_candidate in (getattr(user, 'email', None), username_raw):
        candidate = str(raw_candidate or '').strip().lower()
        if not candidate or '@' not in candidate or candidate in email_candidates:
            continue
        email_candidates.append(candidate)

    if not email_candidates:
        return None

    email_query = Q()
    for candidate in email_candidates:
        email_query |= Q(email__iexact=candidate)

    vigentes = (
        Colaborador.objects.vigentes().filter(email_query)
        .only('rut', 'nombre_completo', 'email', 'telefono', 'cargo', 'area', 'seccion', 'tipo_contrato')
        .order_by('nombre_completo', 'rut')
    )
    colaborador = vigentes.first()
    if colaborador is not None:
        return colaborador

    return (
        Colaborador.objects.filter(email_query)
        .only('rut', 'nombre_completo', 'email', 'telefono', 'cargo', 'area', 'seccion', 'tipo_contrato')
        .order_by('nombre_completo', 'rut')
        .first()
    )


def _resolve_assignment_target_mode(target_filters):
    target_filters = target_filters if isinstance(target_filters, dict) else {}
    target_mode = str(target_filters.get('mode') or '').strip().lower()
    has_target_manual_values = any(
        bool(target_filters.get(key))
        for key in (
            'gerencias',
            'secciones',
            'cargos',
            'personas',
        )
    )
    if target_mode in {'manual', 'manual_filters'}:
        return 'manual_filters'
    if target_mode == 'hierarchy_auto':
        return 'hierarchy_auto'
    return 'manual_filters' if has_target_manual_values else 'hierarchy_auto'


def _resolve_user_evaluator_colaborador(user, colaboradores):
    if not user.is_authenticated:
        return None

    colaboradores_by_rut = {colaborador.rut: colaborador for colaborador in colaboradores}
    linked_colaborador = _get_linked_colaborador_for_user(user)
    if linked_colaborador and linked_colaborador.rut in colaboradores_by_rut:
        return colaboradores_by_rut[linked_colaborador.rut]

    username_rut_variants = rut_variantes(user.username)
    for variant in username_rut_variants:
        colaborador = colaboradores_by_rut.get(variant)
        if colaborador is not None:
            return colaborador

    normalized_candidates = []
    for raw_identifier in (user.username, user.email):
        normalized = str(raw_identifier or '').strip().lower()
        if not normalized or normalized in normalized_candidates:
            continue
        normalized_candidates.append(normalized)

    for colaborador in colaboradores:
        email = str(colaborador.email or '').strip().lower()
        if email and email in normalized_candidates:
            return colaborador

    try:
        from apps.administracion_finanzas.rrhh.access_accounts import build_access_username_base, normalizar_identificador_login
    except Exception:
        build_access_username_base = None
        normalizar_identificador_login = None

    if build_access_username_base is None or normalizar_identificador_login is None:
        return None

    normalized_username = normalizar_identificador_login(user.username)
    if not normalized_username:
        return None

    for colaborador in colaboradores:
        expected_username = build_access_username_base(colaborador.nombre_completo)
        if normalizar_identificador_login(expected_username) == normalized_username:
            return colaborador
    return None


def _build_pending_evaluation_tasks_for_user(user, colaboradores=None):
    if not user.is_authenticated:
        return []

    colaboradores = colaboradores if colaboradores is not None else _get_assignment_active_collaborators()
    if not colaboradores:
        return []

    evaluator_colaborador = _resolve_user_evaluator_colaborador(user, colaboradores)
    if evaluator_colaborador is None:
        return []

    colaboradores_by_rut = {colaborador.rut: colaborador for colaborador in colaboradores}
    children_by_manager = _build_children_by_manager_map(colaboradores)

    evaluation_forms = list(
        EvaluationForm.objects.filter(is_published=True, assignment_config__isnull=False)
        .select_related('assignment_config')
        .order_by('title', 'id')
    )
    if not evaluation_forms:
        return []

    submitted_pairs = set(
        EvaluationTaskSubmission.objects.filter(
            evaluator_user=user,
            evaluation_form_id__in=[evaluation_form.id for evaluation_form in evaluation_forms],
        ).values_list('evaluation_form_id', 'evaluated_colaborador_id')
    )

    pending_tasks = []
    evaluator_rut = evaluator_colaborador.rut
    for evaluation_form in evaluation_forms:
        assignment_config = getattr(evaluation_form, 'assignment_config', None)
        if assignment_config is None:
            continue

        target_filters = assignment_config.target_filters if isinstance(assignment_config.target_filters, dict) else {}
        evaluator_filters = (
            assignment_config.evaluator_filters if isinstance(assignment_config.evaluator_filters, dict) else {}
        )
        if not _matches_evaluator_filters(evaluator_colaborador, evaluator_filters):
            continue

        target_mode = _resolve_assignment_target_mode(target_filters)
        if target_mode == 'manual_filters':
            target_colaboradores = [
                colaborador
                for colaborador in colaboradores
                if _matches_target_filters(colaborador, target_filters)
                and _matches_contract_type_filter(colaborador, evaluator_filters)
            ]
        else:
            direct_report_ruts, _ = _collect_hierarchy_direct_reports({evaluator_rut}, children_by_manager)
            target_colaboradores = [
                colaboradores_by_rut[colaborador_rut]
                for colaborador_rut in sorted(direct_report_ruts)
                if colaborador_rut in colaboradores_by_rut
                and _matches_contract_type_filter(colaboradores_by_rut[colaborador_rut], evaluator_filters)
            ]

        for target_colaborador in target_colaboradores:
            pair_key = (evaluation_form.id, target_colaborador.rut)
            if pair_key in submitted_pairs:
                continue
            pending_tasks.append(
                {
                    'evaluation_form': evaluation_form,
                    'evaluation_form_id': evaluation_form.id,
                    'evaluation_title': evaluation_form.title,
                    'target_colaborador': target_colaborador,
                    'target_rut': target_colaborador.rut,
                    'target_name': target_colaborador.nombre_completo,
                }
            )

    pending_tasks.sort(
        key=lambda item: (
            normalizar_texto_match(item['target_name']),
            normalizar_texto_match(item['evaluation_title']),
            item['evaluation_form_id'],
        )
    )
    return pending_tasks


def _build_pending_evaluation_summary(pending_tasks):
    pending_tasks = pending_tasks or []
    tasks_by_target_rut = {}

    for task in pending_tasks:
        target_rut = task['target_rut']
        target_entry = tasks_by_target_rut.setdefault(
            target_rut,
            {
                'target_colaborador': task['target_colaborador'],
                'target_rut': target_rut,
                'target_name': task['target_name'],
                'tasks': [],
            },
        )
        detail_url = reverse(
            'evaluation_pending_task_detail',
            kwargs={'form_id': task['evaluation_form_id'], 'rut': target_rut},
        )
        target_entry['tasks'].append(
            {
                **task,
                'detail_url': detail_url,
            }
        )

    ordered_targets = sorted(
        tasks_by_target_rut.values(),
        key=lambda entry: normalizar_texto_match(entry.get('target_name')),
    )

    for target_entry in ordered_targets:
        queue_url = reverse('evaluation_pending_target_queue', kwargs={'rut': target_entry['target_rut']})
        target_entry['pending_count'] = len(target_entry['tasks'])
        target_entry['queue_url'] = queue_url
        target_entry['direct_url'] = queue_url
        tasks_by_target_rut[target_entry['target_rut']] = target_entry

    return {
        'pending_count': len(pending_tasks),
        'target_count': len(tasks_by_target_rut),
        'targets': ordered_targets,
        'by_target_rut': tasks_by_target_rut,
        'first_target_rut': ordered_targets[0]['target_rut'] if ordered_targets else '',
        'show_modal': False,
    }


def _collect_submission_payload(request, question_payloads):
    payload = {}
    for item in question_payloads:
        question = item['question']
        field_name = f'q_{question.id}'

        if question.question_type == EvaluationQuestion.QuestionType.CHOICE and item.get('allow_multiple'):
            payload[field_name] = request.POST.getlist(field_name)
            continue

        if question.question_type == EvaluationQuestion.QuestionType.LIKERT:
            row_values = {}
            for row_index, row_label in enumerate(item.get('likert_rows') or [], start=1):
                row_field_name = f'{field_name}_row_{row_index}'
                row_values[row_label] = request.POST.get(row_field_name, '')
            payload[field_name] = row_values
            continue

        if question.question_type == EvaluationQuestion.QuestionType.FILE_UPLOAD:
            uploaded_files = request.FILES.getlist(field_name)
            payload[field_name] = [uploaded_file.name for uploaded_file in uploaded_files]
            continue

        payload[field_name] = request.POST.get(field_name, '')
    return payload


def formatear_respuesta_texto(valor, separador=' | '):
    """Convierte cualquier respuesta guardada en answers_payload a texto plano.

    El separador se usa entre las respuestas multiples (seleccion multiple,
    archivos) y entre las filas de una Likert.
    """
    if valor is None or valor == '':
        return ''
    if isinstance(valor, str):
        return valor.strip()
    if isinstance(valor, list):
        partes = [formatear_respuesta_texto(v, separador) for v in valor]
        return separador.join(parte for parte in partes if parte)
    if isinstance(valor, dict):
        partes = []
        for clave, sub_valor in valor.items():
            texto = formatear_respuesta_texto(sub_valor, separador)
            if texto:
                partes.append(f'{clave}: {texto}')
        return separador.join(partes)
    return str(valor)


def _has_meaningful_answer(value):
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(_has_meaningful_answer(item) for item in value)
    if isinstance(value, dict):
        return any(_has_meaningful_answer(item) for item in value.values())
    return value not in (None, '')


def _count_answered_questions(answers_payload):
    if not isinstance(answers_payload, dict):
        return 0
    return sum(1 for value in answers_payload.values() if _has_meaningful_answer(value))


def _parse_decimal_value(value):
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _to_decimal(value)
    text = str(value or '').strip()
    if not text:
        return None
    normalized = text.replace(',', '.')
    try:
        return Decimal(normalized)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _promedio_ponderado(score_pairs, use_weights=False):
    valid_pairs = []
    for score, weight in score_pairs:
        if score is None:
            continue
        valid_pairs.append((float(score), max(float(weight or 0), 0.0)))
    if not valid_pairs:
        return None

    if use_weights:
        total_weight = sum(weight for _score, weight in valid_pairs)
        if total_weight > 0:
            weighted_sum = sum(score * weight for score, weight in valid_pairs)
            return round(weighted_sum / total_weight, 2)

    return round(sum(score for score, _weight in valid_pairs) / len(valid_pairs), 2)


def _escala_pregunta(question_payload):
    """Devuelve (piso, techo) de la escala, o (None, None) si no hay una valida.

    El piso solo describe la escala: el cumplimiento es puntos/techo (regla 1) y
    no usa el piso en ningun momento.
    """
    question = question_payload['question']
    question_type = question.question_type

    if question_type == EvaluationQuestion.QuestionType.RATING:
        # Regla 2: la escala de calificacion parte en 0, que es una opcion
        # seleccionable, y no en 1.
        return Decimal('0'), _to_decimal(question_payload.get('rating_max') or 5)

    if question_type == EvaluationQuestion.QuestionType.NPS:
        return Decimal('0'), Decimal('10')

    if question_type == EvaluationQuestion.QuestionType.CHOICE:
        configured_scores = (
            question_payload.get('option_scores')
            if isinstance(question_payload.get('option_scores'), dict)
            else {}
        )
        scale_values = []
        if configured_scores:
            for score_value in configured_scores.values():
                parsed = _parse_decimal_value(score_value)
                if parsed is not None:
                    scale_values.append(parsed)
        else:
            for option_label in (question_payload.get('choice_options') or []):
                parsed = _parse_decimal_value(option_label)
                if parsed is not None:
                    scale_values.append(parsed)
        if len(scale_values) >= 2:
            return min(scale_values), max(scale_values)
        return None, None

    if question_type == EvaluationQuestion.QuestionType.LIKERT:
        configured_scores = (
            question_payload.get('likert_column_scores')
            if isinstance(question_payload.get('likert_column_scores'), dict)
            else {}
        )
        columns = [str(column or '').strip() for column in (question_payload.get('likert_columns') or []) if str(column or '').strip()]
        scale_values = []
        if configured_scores:
            for column in columns:
                parsed = _parse_decimal_value(configured_scores.get(column) or configured_scores.get(column.lower()))
                if parsed is not None:
                    scale_values.append(parsed)
        else:
            for column in columns:
                parsed = _parse_decimal_value(column)
                if parsed is not None:
                    scale_values.append(parsed)
        if len(scale_values) >= 2:
            return min(scale_values), max(scale_values)
        return None, None

    return None, None


def _filas_likert(question_payload):
    """Filas declaradas de una pregunta LIKERT, sin blancos."""
    return [
        str(fila or '').strip()
        for fila in (question_payload.get('likert_rows') or [])
        if str(fila or '').strip()
    ]


def _mapa_puntajes(configured_scores):
    """Indexa un dict etiqueta -> puntaje aceptando la busqueda en minusculas."""
    score_map = {}
    if not isinstance(configured_scores, dict):
        return score_map
    for label, score_value in configured_scores.items():
        parsed = _parse_decimal_value(score_value)
        if parsed is None:
            continue
        key = str(label or '').strip()
        if not key:
            continue
        score_map[key] = parsed
        score_map[key.lower()] = parsed
    return score_map


def _pregunta_fuera_del_calculo(question_payload):
    """Regla 6: la pregunta no puntua o no tiene una escala valida configurada.

    Es el unico criterio que no depende de la respuesta, asi que lo comparten
    _puntos_obtenidos_pregunta() y _puntos_meta_pregunta() para que el numerador
    y el denominador entren y salgan siempre juntos.
    """
    if not question_payload.get('use_in_score'):
        return True
    _, max_scale = _escala_pregunta(question_payload)
    if max_scale is None:
        return True
    if question_payload['question'].question_type == EvaluationQuestion.QuestionType.LIKERT:
        return not _filas_likert(question_payload)
    return False


def _puntos_obtenidos_pregunta(question_payload, answer_value):
    """Puntos que obtuvo la respuesta, o None si la pregunta queda fuera del calculo.

    Reglas 4, 5 y 6 de la especificacion:
      - la pregunta no puntua o no tiene escala valida  -> None
      - hay respuesta con sentido                       -> los puntos correspondientes
      - esta en blanco y es obligatoria                 -> 0.0
      - esta en blanco y NO es obligatoria              -> None
    """
    if _pregunta_fuera_del_calculo(question_payload):
        return None

    question = question_payload['question']
    question_type = question.question_type

    if not _has_meaningful_answer(answer_value):
        return 0.0 if question.is_required else None

    raw_score = None

    if question_type in {
        EvaluationQuestion.QuestionType.RATING,
        EvaluationQuestion.QuestionType.NPS,
    }:
        raw_score = _parse_decimal_value(answer_value)
    elif question_type == EvaluationQuestion.QuestionType.CHOICE:
        score_map = _mapa_puntajes(question_payload.get('option_scores'))
        selected_values = []
        selected_answers = answer_value if isinstance(answer_value, list) else [answer_value]
        for selected in selected_answers:
            key = str(selected or '').strip()
            parsed = score_map.get(key) or score_map.get(key.lower())
            if parsed is None:
                parsed = _parse_decimal_value(selected)
            if parsed is not None:
                selected_values.append(parsed)
        if not selected_values:
            # Hay respuesta, pero ninguna opcion marcada tiene puntaje: vale 0.
            # No puede devolver None porque la meta si cuenta cuando hay respuesta,
            # y numerador y denominador tienen que moverse juntos.
            return 0.0

        score_mode = question_payload.get('choice_score_mode') or EvaluationQuestionForm.ChoiceScoreMode.AVERAGE
        if score_mode == EvaluationQuestionForm.ChoiceScoreMode.MAX:
            raw_score = max(selected_values)
        else:
            raw_score = sum(selected_values, Decimal('0')) / Decimal(str(len(selected_values)))
    elif question_type == EvaluationQuestion.QuestionType.LIKERT:
        # Regla 7: cada fila en blanco vale 0, asi que se recorren todas las filas
        # declaradas y no solo las que trae la respuesta.
        score_map = _mapa_puntajes(question_payload.get('likert_column_scores'))
        respuestas_por_fila = answer_value if isinstance(answer_value, dict) else {}
        total = Decimal('0')
        for fila in _filas_likert(question_payload):
            seleccion = str(respuestas_por_fila.get(fila) or '').strip()
            if not seleccion:
                continue
            parsed = score_map.get(seleccion) or score_map.get(seleccion.lower())
            if parsed is None:
                parsed = _parse_decimal_value(seleccion)
            if parsed is not None:
                total += parsed
        raw_score = total

    if raw_score is None:
        # Respuesta presente pero ilegible: mismo criterio que arriba, vale 0.
        return 0.0
    return float(raw_score)


def _puntos_meta_pregunta(question_payload, answer_value):
    """Puntos maximos que podia obtener la respuesta (el techo de la escala).

    Devuelve None exactamente en los mismos casos que _puntos_obtenidos_pregunta(),
    para que numerador y denominador se muevan juntos.
    """
    if _pregunta_fuera_del_calculo(question_payload):
        return None

    question = question_payload['question']
    if not _has_meaningful_answer(answer_value) and not question.is_required:
        return None

    _, max_scale = _escala_pregunta(question_payload)

    if question.question_type == EvaluationQuestion.QuestionType.LIKERT:
        # La meta es el techo de la escala por el numero de filas declaradas.
        return float(max_scale * Decimal(str(len(_filas_likert(question_payload)))))

    return float(max_scale)


def _porcentaje_pregunta(question_payload, answer_value):
    """Cumplimiento de la pregunta: puntos obtenidos / puntos meta (regla 1).

    Unico punto de entrada para "el porcentaje de esta pregunta". Devuelve None
    cuando la pregunta queda fuera del calculo.
    """
    obtenidos = _puntos_obtenidos_pregunta(question_payload, answer_value)
    meta = _puntos_meta_pregunta(question_payload, answer_value)
    if obtenidos is None or meta is None or meta <= 0:
        return None
    porcentaje = (float(obtenidos) / float(meta)) * 100
    return round(max(0.0, min(100.0, porcentaje)), 2)


def _section_dimension_group(section):
    """Devuelve (clave_de_grupo, titulo, peso) para una EvaluationSection, usando la
    Dimension de campaña real como identidad cuando existe, para que la misma
    dimension configurada en distintos formularios se consolide en un solo grupo
    en vez de depender del texto del titulo."""
    if section is None:
        return ('title', None), 'Sin seccion', 0.0
    if section.dimension_id:
        return ('dim', section.dimension_id), section.dimension.name, float(_to_decimal(section.dimension.weight_percentage))
    return ('title', section.title), section.title, float(_to_decimal(section.weight_percentage))


# Identidad del item sintetico que agrupa las preguntas colgadas de una seccion
# sin item. El peso es PROVISORIO: con 0 las preguntas se cuentan y se muestran,
# pero no mueven el porcentaje de una seccion que ademas tenga items reales.
# Definir el peso definitivo despues de las pruebas manuales y cambiarlo aqui;
# es el unico lugar del que dependen la capa estructural y la individual.
SIN_ITEM_TITULO = 'Sin item'
SIN_ITEM_PESO = 0.0


def _item_subdimension_group(item):
    """Equivalente a _section_dimension_group() para EvaluationSectionItem / Sub-dimension."""
    if item is None:
        return ('title', None), SIN_ITEM_TITULO, SIN_ITEM_PESO
    if item.sub_dimension_id:
        return ('subdim', item.sub_dimension_id), item.sub_dimension.name, float(_to_decimal(item.sub_dimension.weight_percentage))
    return ('title', item.title), item.title, float(_to_decimal(item.weight_percentage))


def _build_evaluation_structural_kpis(evaluation_form, submissions=None):
    if hasattr(evaluation_form, '__iter__') and not isinstance(evaluation_form, (str, dict)):
        evaluations_list = list(evaluation_form)
        sections = list(
            EvaluationSection.objects.filter(evaluation_form__in=evaluations_list).select_related('dimension').prefetch_related(
                Prefetch(
                    'items',
                    queryset=EvaluationSectionItem.objects.select_related('sub_dimension').order_by('sort_order', 'id').prefetch_related(
                        Prefetch(
                            'questions',
                            queryset=EvaluationQuestion.objects.order_by('sort_order', 'id').prefetch_related('options'),
                        )
                    ),
                ),
                # Preguntas colgadas directamente de la seccion, sin item (H6).
                Prefetch(
                    'questions',
                    queryset=EvaluationQuestion.objects.filter(item__isnull=True).order_by('sort_order', 'id').prefetch_related('options'),
                    to_attr='preguntas_sin_item',
                ),
            ).order_by('sort_order', 'id')
        )
        if submissions is None:
            submissions = list(
                EvaluationTaskSubmission.objects.filter(evaluation_form__in=evaluations_list).only('answers_payload', 'evaluation_form_id')
            )
        elif hasattr(submissions, 'only'):
            submissions = list(submissions.only('answers_payload', 'evaluation_form_id'))
        use_weights = any(bool(ef.use_weighting) for ef in evaluations_list)
    else:
        evaluations_list = [evaluation_form]
        sections = list(
            evaluation_form.sections.select_related('dimension').prefetch_related(
                Prefetch(
                    'items',
                    queryset=EvaluationSectionItem.objects.select_related('sub_dimension').order_by('sort_order', 'id').prefetch_related(
                        Prefetch(
                            'questions',
                            queryset=EvaluationQuestion.objects.order_by('sort_order', 'id').prefetch_related('options'),
                        )
                    ),
                ),
                # Preguntas colgadas directamente de la seccion, sin item (H6).
                Prefetch(
                    'questions',
                    queryset=EvaluationQuestion.objects.filter(item__isnull=True).order_by('sort_order', 'id').prefetch_related('options'),
                    to_attr='preguntas_sin_item',
                ),
            ).order_by('sort_order', 'id')
        )
        if submissions is None:
            submissions = list(
                EvaluationTaskSubmission.objects.filter(evaluation_form=evaluation_form).only('answers_payload', 'evaluation_form_id')
            )
        elif hasattr(submissions, 'only'):
            submissions = list(submissions.only('answers_payload', 'evaluation_form_id'))
        use_weights = bool(evaluation_form.use_weighting)

    submissions_by_form = {}
    for sub in submissions:
        payload = sub.answers_payload if isinstance(sub.answers_payload, dict) else {}
        submissions_by_form.setdefault(sub.evaluation_form_id, []).append(payload)
        
    total_submissions = len(submissions)

    section_rows = []
    item_rows = []
    question_rows = []

    # Agrupamos por la Dimension/Sub-dimension real de la campaña (no por el texto del
    # titulo) para que la misma dimension configurada en dos formularios distintos se
    # consolide en una sola fila, con el peso leido desde la fuente autoritativa
    # (EvaluationDimension/EvaluationSubDimension) en vez de una copia cacheada por
    # seccion/item que puede desincronizarse. Si la seccion/item no esta ligado a
    # ninguna dimension (formularios fuera de una campaña), se conserva el
    # agrupamiento por titulo como respaldo.
    section_groups = {}
    for section in sections:
        key = ('dim', section.dimension_id) if section.dimension_id else ('title', section.title)
        section_groups.setdefault(key, []).append(section)

    for grouped_sections in section_groups.values():
        representative_section = grouped_sections[0]
        if representative_section.dimension_id:
            section_title = representative_section.dimension.name
            section_weight = float(_to_decimal(representative_section.dimension.weight_percentage))
        else:
            section_title = representative_section.title
            section_weight = sum(float(_to_decimal(s.weight_percentage)) for s in grouped_sections) / len(grouped_sections)
        section_id = representative_section.id

        item_groups = {}
        # Preguntas colgadas de la seccion sin item: se agrupan en un item
        # sintetico para que participen del promedio ponderado de la seccion en
        # vez de desaparecer del calculo (H6). Se usa la misma identidad que
        # _item_subdimension_group(None) para que la capa estructural y la
        # individual describan el grupo igual.
        preguntas_sueltas = []
        for section in grouped_sections:
            for item in section.items.all():
                item_key = ('subdim', item.sub_dimension_id) if item.sub_dimension_id else ('title', item.title)
                item_groups.setdefault(item_key, []).append((section.evaluation_form_id, item))
            for question in getattr(section, 'preguntas_sin_item', []):
                preguntas_sueltas.append((section.evaluation_form_id, question))

        section_item_rows = []

        grupos_de_item = [(grupo, False) for grupo in item_groups.values()]
        if preguntas_sueltas:
            grupos_de_item.append((preguntas_sueltas, True))

        for grouped_items, es_item_sintetico in grupos_de_item:
            if es_item_sintetico:
                item_title = SIN_ITEM_TITULO
                item_weight = SIN_ITEM_PESO
                item_id = None
                question_groups = {}
                for form_id, question in grouped_items:
                    question_groups.setdefault(question.prompt, []).append((form_id, question))
            else:
                representative_item = grouped_items[0][1]
                if representative_item.sub_dimension_id:
                    item_title = representative_item.sub_dimension.name
                    item_weight = float(_to_decimal(representative_item.sub_dimension.weight_percentage))
                else:
                    item_title = representative_item.title
                    item_weight = sum(float(_to_decimal(item.weight_percentage)) for _, item in grouped_items) / len(grouped_items)
                item_id = representative_item.id

                question_groups = {}
                for form_id, item in grouped_items:
                    for question in item.questions.all():
                        question_groups.setdefault(question.prompt, []).append((form_id, question))

            item_question_rows = []
            
            for prompt, grouped_qs in question_groups.items():
                q_weight = sum(float(_to_decimal(q.weight_percentage)) for _, q in grouped_qs) / len(grouped_qs)
                first_q = grouped_qs[0][1]
                
                q_expected = 0
                q_answered = 0
                porcentajes = []

                for form_id, question in grouped_qs:
                    form_payloads = submissions_by_form.get(form_id, [])
                    q_expected += len(form_payloads)

                    qp = _build_question_preview_payload(question)
                    q_key = f'q_{question.id}'

                    for payload in form_payloads:
                        ans = payload.get(q_key)
                        if _has_meaningful_answer(ans):
                            q_answered += 1
                        # Se promedian porcentajes y no puntos crudos: con escalas
                        # distintas entre formularios, sumar puntos dejaria que la
                        # escala mas larga domine (regla 1).
                        pct = _porcentaje_pregunta(qp, ans)
                        if pct is not None:
                            porcentajes.append(pct)

                q_completion = round((q_answered / q_expected) * 100, 2) if q_expected > 0 else 0

                q_score = round(sum(porcentajes) / len(porcentajes), 2) if porcentajes else None

                q_row = {
                    'question_id': first_q.id,
                    'prompt': prompt,
                    'question_type_label': first_q.get_question_type_display(),
                    'weight_percentage': q_weight,
                    'answered_count': q_answered,
                    'expected_count': q_expected,
                    'completion_percent': q_completion,
                    'score_percent': q_score,
                    'has_score': q_score is not None,
                    'section_id': section_id,
                    'section_title': section_title,
                    'item_id': item_id,
                    'item_title': item_title,
                }
                item_question_rows.append(q_row)
                question_rows.append(q_row)

            expected_item_answers = sum(q['expected_count'] for q in item_question_rows)
            answered_item_answers = sum(q['answered_count'] for q in item_question_rows)
            item_completion_percent = round((answered_item_answers / expected_item_answers) * 100, 2) if expected_item_answers > 0 else 0
            
            # Regla 8: el peso que pondera es el configurado, sin multiplicar por el
            # volumen de respuestas. Multiplicar por expected_count hacia que una
            # seccion o un item pesara segun cuantas preguntas tuviera y no segun lo
            # que el constructor declara (H2).
            item_score_pairs = [
                (q['score_percent'], q['weight_percentage']) for q in item_question_rows
            ]
            item_score_percent = _promedio_ponderado(item_score_pairs, use_weights=use_weights)
            
            item_row = {
                'item_id': item_id,
                'section_id': section_id,
                'section_title': section_title,
                'title': item_title,
                'weight_percentage': item_weight,
                'question_count': len(item_question_rows),
                'answered_count': answered_item_answers,
                'expected_count': expected_item_answers,
                'completion_percent': item_completion_percent,
                'score_percent': item_score_percent,
                'has_score': item_score_percent is not None,
            }
            section_item_rows.append(item_row)
            item_rows.append(item_row)
            
        expected_section_answers = sum(i['expected_count'] for i in section_item_rows)
        answered_section_answers = sum(i['answered_count'] for i in section_item_rows)
        section_completion_percent = round((answered_section_answers / expected_section_answers) * 100, 2) if expected_section_answers > 0 else 0
        
        section_score_pairs = [
            (i['score_percent'], i['weight_percentage']) for i in section_item_rows
        ]
        section_score_percent = _promedio_ponderado(section_score_pairs, use_weights=use_weights)
        
        section_row = {
            'section_id': section_id,
            'title': section_title,
            'weight_percentage': section_weight,
            'item_count': len(section_item_rows),
            'question_count': sum(i['question_count'] for i in section_item_rows),
            'answered_count': answered_section_answers,
            'expected_count': expected_section_answers,
            'completion_percent': section_completion_percent,
            'score_percent': section_score_percent,
            'has_score': section_score_percent is not None,
            'weighted_contribution_percent': (
                round((section_score_percent * float(section_weight)) / 100, 2)
                if section_score_percent is not None and use_weights
                else None
            ),
            'has_weighted_contribution': section_score_percent is not None and use_weights,
        }
        section_rows.append(section_row)
        
    overall_score_pairs = [
        (s['score_percent'], s['weight_percentage']) for s in section_rows
    ]
    overall_weighted_score = _promedio_ponderado(overall_score_pairs, use_weights=use_weights)
    
    expected_total_answers = sum(q['expected_count'] for q in question_rows)
    answered_total_answers = sum(q['answered_count'] for q in question_rows)
    completion_percent = round((answered_total_answers / expected_total_answers) * 100, 2) if expected_total_answers > 0 else 0
    scorable_question_count = sum(1 for q in question_rows if q['score_percent'] is not None)

    return {
        'total_submissions': total_submissions,
        'use_weighting': use_weights,
        'overall_weighted_score': overall_weighted_score,
        'has_overall_weighted_score': overall_weighted_score is not None,
        'overall_completion_percent': completion_percent,
        'section_count': len(section_rows),
        'item_count': len(item_rows),
        'question_count': len(question_rows),
        'scorable_question_count': scorable_question_count,
        'section_rows': section_rows,
        'item_rows': item_rows,
        'question_rows': question_rows,
    }


def _build_evaluation_form_results(evaluation_form, submissions=None):
    return _build_evaluation_structural_kpis(evaluation_form, submissions=submissions)


# Clave reservada de la vista agregada del filtro de personas. No es un RUT, asi
# que no puede chocar con una persona real.
CLAVE_VISTA_TODOS = '__todos__'


def _agregar_filas_entre_personas(mapa_por_persona, clave_de_grupo):
    """Promedia entre personas las filas equivalentes de un nivel (regla 19).

    Cada persona pesa igual, igual que en la vista de empresa, de modo que al
    ponderar los cortes se reconstruye el total agregado.
    """
    grupos = {}
    for filas in mapa_por_persona.values():
        for fila in filas:
            grupos.setdefault(clave_de_grupo(fila), []).append(fila)

    agregadas = []
    for filas in grupos.values():
        base = dict(filas[0])
        for campo in ('compliance_percent', 'obtained_score', 'expected_score', 'completion_percent'):
            valores = [float(f[campo]) for f in filas if f.get(campo) is not None]
            base[campo] = round(sum(valores) / len(valores), 2) if valores else None
        base['gap_score'] = (
            round(float(base['obtained_score']) - float(base['expected_score']), 2)
            if base.get('obtained_score') is not None and base.get('expected_score') is not None
            else None
        )
        base['has_compliance'] = base['compliance_percent'] is not None
        base['has_obtained_score'] = base['obtained_score'] is not None
        base['has_expected_score'] = base['expected_score'] is not None
        base['has_gap'] = base['gap_score'] is not None
        agregadas.append(base)
    return agregadas


def _build_response_kpi_views(evaluation_form, structural_kpi=None, submissions=None, user=None):
    if hasattr(evaluation_form, '__iter__') and not isinstance(evaluation_form, (str, dict)):
        evaluations_list = list(evaluation_form)
        structural_kpi = structural_kpi if structural_kpi is not None else _build_evaluation_structural_kpis(evaluations_list, submissions=submissions)
        # Se filtra por evaluation_form y no por section__evaluation_form: lo
        # segundo dejaba fuera las preguntas sin seccion, asi que una pregunta
        # de formulario contaba en la vista de un formulario y desaparecia en la
        # de la campaña.
        question_queryset = (
            EvaluationQuestion.objects.filter(evaluation_form__in=evaluations_list)
            .select_related('section', 'section__dimension', 'item', 'item__sub_dimension')
            .prefetch_related('options')
            .order_by('sort_order', 'id')
        )
        question_payloads = [
            _build_question_preview_payload(question)
            for question in question_queryset
        ]
        total_questions = question_queryset.count()
        use_weights = any(bool(ef.use_weighting) for ef in evaluations_list)
        if submissions is None:
            submissions = list(
                EvaluationTaskSubmission.objects.filter(evaluation_form__in=evaluations_list)
                .select_related('evaluated_colaborador', 'evaluator_user')
                .only(
                    'id',
                    'completed_at',
                    'answers_payload',
                    'evaluation_form_id',
                    'evaluated_colaborador__rut',
                    'evaluated_colaborador__nombre_completo',
                    'evaluator_user_id',
                )
            )
    else:
        structural_kpi = structural_kpi if structural_kpi is not None else _build_evaluation_structural_kpis(evaluation_form, submissions=submissions)
        question_queryset = (
            evaluation_form.questions.select_related('section', 'section__dimension', 'item', 'item__sub_dimension')
            .prefetch_related('options')
            .order_by('sort_order', 'id')
        )
        question_payloads = [
            _build_question_preview_payload(question)
            for question in question_queryset
        ]
        total_questions = evaluation_form.questions.count()
        use_weights = bool(evaluation_form.use_weighting)
        if submissions is None:
            submissions = list(
                EvaluationTaskSubmission.objects.filter(evaluation_form=evaluation_form)
                .select_related('evaluated_colaborador', 'evaluator_user')
                .only(
                    'id',
                    'completed_at',
                    'answers_payload',
                    'evaluation_form_id',
                    'evaluated_colaborador__rut',
                    'evaluated_colaborador__nombre_completo',
                    'evaluator_user_id',
                )
            )
    total_submissions = len(submissions)

    if user is not None:
        pending_tasks = _build_pending_evaluation_tasks_for_user(user)
        pending_evaluation_summary = _build_pending_evaluation_summary(pending_tasks)
    else:
        pending_evaluation_summary = None

    context = {
        'submissions': submissions,
        'pending_evaluation_summary': pending_evaluation_summary,
    }
    
    form_question_payloads = {}
    if hasattr(evaluation_form, '__iter__') and not isinstance(evaluation_form, (str, dict)):
        for qp in question_payloads:
            form_id = qp['question'].evaluation_form_id
            form_question_payloads.setdefault(form_id, []).append(qp)
    else:
        form_question_payloads[evaluation_form.id] = question_payloads
        
    by_person = {}
    for submission in submissions:
        target = submission.evaluated_colaborador
        if target is None:
            continue
        person_key = target.rut or f'unknown-{submission.id}'
        person_row = by_person.setdefault(
            person_key,
            {
                'person_key': person_key,
                'target_rut': target.rut or '-',
                'target_name': target.nombre_completo or 'Sin nombre',
                'submission_count': 0,
                'evaluator_ids': set(),
                'answered_questions_total': 0,
                'expected_questions_total': 0,
                'question_metrics': {},
                'latest_completed_at': None,
                'latest_submission_id': None,
            },
        )
        person_row['submission_count'] += 1
        person_row['evaluator_ids'].add(submission.evaluator_user_id)
        answers_payload = submission.answers_payload if isinstance(submission.answers_payload, dict) else {}
        answered_questions = _count_answered_questions(answers_payload)
        
        submission_question_payloads = form_question_payloads.get(submission.evaluation_form_id, [])
        form_total_questions = len(submission_question_payloads)
        
        person_row['answered_questions_total'] += min(answered_questions, form_total_questions)
        person_row['expected_questions_total'] += form_total_questions

        for question_payload in submission_question_payloads:
            question = question_payload['question']
            question_key = f'q_{question.id}'
            answer_value = answers_payload.get(question_key)
            score_value = _puntos_obtenidos_pregunta(question_payload, answer_value)
            expected_score_value = _puntos_meta_pregunta(question_payload, answer_value)
            percent_value = _porcentaje_pregunta(question_payload, answer_value)

            section_group_key, section_title_display, section_weight_display = _section_dimension_group(
                question.section if question.section_id else None
            )
            item_group_key, item_title_display, item_weight_display = _item_subdimension_group(
                question.item if question.item_id else None
            )
            question_metric = person_row['question_metrics'].setdefault(
                question.id,
                {
                    'question_id': question.id,
                    'prompt': question.prompt,
                    'question_type_label': question.get_question_type_display(),
                    'sort_order': question.sort_order,
                    'section_id': question.section_id,
                    'section_group_key': section_group_key,
                    'section_title': section_title_display,
                    'section_weight_percentage': section_weight_display,
                    'item_id': question.item_id,
                    'item_group_key': item_group_key,
                    'item_title': item_title_display,
                    'item_weight_percentage': item_weight_display,
                    'question_weight_percentage': float(_to_decimal(question.weight_percentage)),
                    'answered_count': 0,
                    'submission_count': 0,
                    'obtained_values': [],
                    'expected_values': [],
                    'percent_values': [],
                    'answers': [],
                },
            )
            question_metric['submission_count'] += 1
            if _has_meaningful_answer(answer_value):
                question_metric['answered_count'] += 1
                question_metric['answers'].append(answer_value)
            if score_value is not None:
                question_metric['obtained_values'].append(float(score_value))
            if expected_score_value is not None:
                question_metric['expected_values'].append(float(expected_score_value))
            if percent_value is not None:
                question_metric['percent_values'].append(float(percent_value))

        completed_at = submission.completed_at
        if completed_at and (
            person_row['latest_completed_at'] is None or completed_at > person_row['latest_completed_at']
        ):
            person_row['latest_completed_at'] = completed_at
            person_row['latest_submission_id'] = submission.id
        elif person_row['latest_submission_id'] is None:
            person_row['latest_submission_id'] = submission.id

    individual_rows = []
    individual_section_rows_by_person = {}
    individual_item_rows_by_person = {}
    individual_question_rows_by_person = {}
    for row in by_person.values():
        expected = int(row['expected_questions_total'] or 0)
        answered = int(row['answered_questions_total'] or 0)
        # Regla 20: completitud = preguntas respondidas / total de preguntas. Se
        # usan nombres distintos por nivel para que el valor de la persona no
        # vuelva a quedar pisado por el del ultimo item o seccion iterado (H3).
        completitud_persona = round((answered / expected) * 100, 2) if expected > 0 else 0
        evaluator_count = len(row['evaluator_ids'])

        person_question_rows = []
        for question_metric in row.get('question_metrics', {}).values():
            expected_values = [float(value) for value in (question_metric.get('expected_values') or [])]
            obtained_values = [float(value) for value in (question_metric.get('obtained_values') or [])]
            expected_question_score = (
                round(sum(expected_values) / len(expected_values), 2)
                if expected_values
                else None
            )
            obtained_question_score = (
                round(sum(obtained_values) / len(obtained_values), 2)
                if obtained_values
                else None
            )
            gap_question_score = (
                round(float(obtained_question_score) - float(expected_question_score), 2)
                if obtained_question_score is not None and expected_question_score is not None
                else None
            )
            # Regla 14: el cumplimiento de la pregunta es el promedio de los
            # porcentajes de los evaluadores que la respondieron, no la razon
            # entre el promedio de puntos y el promedio de metas. Con escalas
            # mixtas las dos cosas no coinciden.
            percent_values = [float(value) for value in (question_metric.get('percent_values') or [])]
            compliance_question_percent = (
                round(sum(percent_values) / len(percent_values), 2)
                if percent_values
                else None
            )
            person_question_rows.append(
                {
                    'question_id': question_metric['question_id'],
                    'prompt': question_metric['prompt'],
                    'question_type_label': question_metric['question_type_label'],
                    'sort_order': question_metric['sort_order'],
                    'section_id': question_metric['section_id'],
                    'section_group_key': question_metric['section_group_key'],
                    'section_title': question_metric['section_title'],
                    'section_weight_percentage': question_metric['section_weight_percentage'],
                    'item_id': question_metric['item_id'],
                    'item_group_key': question_metric['item_group_key'],
                    'item_title': question_metric['item_title'],
                    'item_weight_percentage': question_metric['item_weight_percentage'],
                    'question_weight_percentage': question_metric['question_weight_percentage'],
                    'answered_count': int(question_metric.get('answered_count') or 0),
                    'submission_count': int(question_metric.get('submission_count') or 0),
                    'obtained_score': obtained_question_score,
                    'expected_score': expected_question_score,
                    'gap_score': gap_question_score,
                    'compliance_percent': compliance_question_percent,
                    'has_obtained_score': obtained_question_score is not None,
                    'has_expected_score': expected_question_score is not None,
                    'has_gap': gap_question_score is not None,
                    'has_compliance': compliance_question_percent is not None,
                    'answers': question_metric.get('answers', []),
                }
            )

        person_question_rows.sort(key=lambda item: (item['sort_order'], item['question_id']))
        item_buckets = {}
        for question_row in person_question_rows:
            item_id = question_row.get('item_id')
            # La clave incluye la seccion: dos items con el mismo titulo en
            # secciones distintas son items distintos. Agruparlos solo por titulo
            # los fusionaba y colapsaba las secciones en una sola, igual que hace
            # _build_evaluation_structural_kpis, que agrupa los items dentro de
            # cada seccion y no globalmente.
            item_bucket = item_buckets.setdefault(
                (question_row.get('section_group_key'), question_row.get('item_group_key')),
                {
                    'item_id': item_id,
                    'item_title': question_row.get('item_title') or 'Sin item',
                    'item_weight_percentage': float(question_row.get('item_weight_percentage') or 0),
                    'section_id': question_row.get('section_id'),
                    'section_group_key': question_row.get('section_group_key'),
                    'section_title': question_row.get('section_title') or 'Sin seccion',
                    'section_weight_percentage': float(question_row.get('section_weight_percentage') or 0),
                    'obtained_score_pairs': [],
                    'expected_score_pairs': [],
                    'compliance_pairs': [],
                    'question_count': 0,
                    'answered_questions_count': 0,
                    'expected_answers': 0,
                    'answered_answers': 0,
                },
            )
            item_bucket['question_count'] += 1
            if int(question_row.get('answered_count') or 0) > 0:
                item_bucket['answered_questions_count'] += 1
            item_bucket['expected_answers'] += int(question_row.get('submission_count') or 0)
            item_bucket['answered_answers'] += int(question_row.get('answered_count') or 0)
            question_weight = float(question_row.get('question_weight_percentage') or 0)
            # Regla 8: pondera el peso configurado de la pregunta, sin multiplicarlo
            # por el volumen de envios (H2).
            item_bucket['obtained_score_pairs'].append((question_row.get('obtained_score'), question_weight))
            item_bucket['expected_score_pairs'].append((question_row.get('expected_score'), question_weight))
            item_bucket['compliance_pairs'].append((question_row.get('compliance_percent'), question_weight))

        person_item_rows = []
        for item_bucket in item_buckets.values():
            item_obtained_score = _promedio_ponderado(item_bucket['obtained_score_pairs'], use_weights=use_weights)
            item_expected_score = _promedio_ponderado(item_bucket['expected_score_pairs'], use_weights=use_weights)
            item_gap_score = (
                round(float(item_obtained_score) - float(item_expected_score), 2)
                if item_obtained_score is not None and item_expected_score is not None
                else None
            )
            # Regla 8: un solo numero por nivel, el promedio ponderado de los
            # porcentajes de las preguntas. Antes convivian dos definiciones que
            # divergian con escalas mixtas (H5).
            item_compliance = _promedio_ponderado(item_bucket['compliance_pairs'], use_weights=use_weights)
            question_count = int(item_bucket.get('question_count') or 0)
            answered_questions_count = int(item_bucket.get('answered_questions_count') or 0)
            # Regla 20: misma definicion de completitud en todos los niveles.
            item_expected_answers = int(item_bucket.get('expected_answers') or 0)
            item_answered_answers = int(item_bucket.get('answered_answers') or 0)
            completitud_item = (
                round((item_answered_answers / item_expected_answers) * 100, 2)
                if item_expected_answers > 0
                else 0
            )
            person_item_rows.append(
                {
                    'item_id': item_bucket['item_id'],
                    'item_title': item_bucket['item_title'],
                    'item_weight_percentage': float(item_bucket['item_weight_percentage']),
                    'section_id': item_bucket['section_id'],
                    'section_group_key': item_bucket['section_group_key'],
                    'section_title': item_bucket['section_title'],
                    'section_weight_percentage': float(item_bucket.get('section_weight_percentage') or 0),
                    'question_count': question_count,
                    'answered_questions_count': answered_questions_count,
                    'expected_answers': item_expected_answers,
                    'answered_answers': item_answered_answers,
                    'completion_percent': completitud_item,
                    'obtained_score': item_obtained_score,
                    'expected_score': item_expected_score,
                    'gap_score': item_gap_score,
                    'has_obtained_score': item_obtained_score is not None,
                    'has_expected_score': item_expected_score is not None,
                    'has_gap': item_gap_score is not None,
                    'compliance_percent': item_compliance,
                    'has_compliance': item_compliance is not None,
                }
            )
        person_item_rows.sort(key=lambda item: (item['section_title'], item['item_title']))

        section_buckets = {}
        for item_row in person_item_rows:
            section_id = item_row.get('section_id')
            section_bucket = section_buckets.setdefault(
                item_row.get('section_group_key'),
                {
                    'section_id': section_id,
                    'section_title': item_row.get('section_title') or 'Sin seccion',
                    'section_weight_percentage': 0.0,
                    'obtained_score_pairs': [],
                    'expected_score_pairs': [],
                    'compliance_pairs': [],
                    'item_count': 0,
                    'items_with_answers_count': 0,
                    'expected_answers': 0,
                    'answered_answers': 0,
                },
            )
            item_weight = float(item_row.get('item_weight_percentage') or 0)
            section_weight = float(item_row.get('section_weight_percentage') or 0)
            section_bucket['section_weight_percentage'] = max(section_bucket['section_weight_percentage'], section_weight)
            section_bucket['item_count'] += 1
            if int(item_row.get('answered_questions_count') or 0) > 0:
                section_bucket['items_with_answers_count'] += 1
            section_bucket['expected_answers'] += int(item_row.get('expected_answers') or 0)
            section_bucket['answered_answers'] += int(item_row.get('answered_answers') or 0)
            # Regla 8: el peso del item, sin multiplicar por volumen (H2).
            section_bucket['obtained_score_pairs'].append((item_row.get('obtained_score'), item_weight))
            section_bucket['expected_score_pairs'].append((item_row.get('expected_score'), item_weight))
            section_bucket['compliance_pairs'].append((item_row.get('compliance_percent'), item_weight))

        person_section_rows = []
        for section_bucket in section_buckets.values():
            section_obtained_score = _promedio_ponderado(
                section_bucket['obtained_score_pairs'],
                use_weights=use_weights,
            )
            section_expected_score = _promedio_ponderado(
                section_bucket['expected_score_pairs'],
                use_weights=use_weights,
            )
            section_gap_score = (
                round(float(section_obtained_score) - float(section_expected_score), 2)
                if section_obtained_score is not None and section_expected_score is not None
                else None
            )
            section_compliance = _promedio_ponderado(
                section_bucket['compliance_pairs'],
                use_weights=use_weights,
            )
            item_count = int(section_bucket.get('item_count') or 0)
            items_with_answers_count = int(section_bucket.get('items_with_answers_count') or 0)
            # Regla 20: preguntas respondidas / total de preguntas del ambito, no
            # "items que tienen alguna respuesta" (H17).
            section_expected_answers = int(section_bucket.get('expected_answers') or 0)
            section_answered_answers = int(section_bucket.get('answered_answers') or 0)
            completitud_seccion = (
                round((section_answered_answers / section_expected_answers) * 100, 2)
                if section_expected_answers > 0
                else 0
            )
            person_section_rows.append(
                {
                    'section_id': section_bucket['section_id'],
                    'section_title': section_bucket['section_title'],
                    'section_weight_percentage': float(section_bucket.get('section_weight_percentage') or 0),
                    'item_count': item_count,
                    'items_with_answers_count': items_with_answers_count,
                    'expected_answers': section_expected_answers,
                    'answered_answers': section_answered_answers,
                    'completion_percent': completitud_seccion,
                    'obtained_score': section_obtained_score,
                    'expected_score': section_expected_score,
                    'gap_score': section_gap_score,
                    'has_obtained_score': section_obtained_score is not None,
                    'has_expected_score': section_expected_score is not None,
                    'has_gap': section_gap_score is not None,
                    'compliance_percent': section_compliance,
                    'has_compliance': section_compliance is not None,
                }
            )
        person_section_rows.sort(key=lambda item: item['section_title'])

        # H1: el total de la persona sube por la jerarquia completa, ponderando
        # las secciones con su peso configurado. Antes se armaba con el peso de
        # la pregunta aplanado sobre todo el formulario, asi que los pesos de
        # seccion y de item no intervenian en ningun momento.
        section_compliance_pairs = [
            (seccion.get('compliance_percent'), float(seccion.get('section_weight_percentage') or 0))
            for seccion in person_section_rows
        ]
        compliance_percent = _promedio_ponderado(section_compliance_pairs, use_weights=use_weights)
        overall_score_value = _promedio_ponderado(
            [
                (seccion.get('obtained_score'), float(seccion.get('section_weight_percentage') or 0))
                for seccion in person_section_rows
            ],
            use_weights=use_weights,
        )
        expected_score_value = _promedio_ponderado(
            [
                (seccion.get('expected_score'), float(seccion.get('section_weight_percentage') or 0))
                for seccion in person_section_rows
            ],
            use_weights=use_weights,
        )
        gap_value = (
            round(float(overall_score_value) - float(expected_score_value), 2)
            if overall_score_value is not None and expected_score_value is not None
            else None
        )

        is_completed = completitud_persona >= 100
        meets_expected_score = (
            overall_score_value is not None
            and expected_score_value is not None
            and float(overall_score_value) >= float(expected_score_value)
        )

        individual_section_rows_by_person[row['person_key']] = person_section_rows
        individual_item_rows_by_person[row['person_key']] = person_item_rows
        individual_question_rows_by_person[row['person_key']] = person_question_rows

        individual_rows.append(
            {
                'person_key': row['person_key'],
                'target_rut': row['target_rut'],
                'target_name': row['target_name'],
                'submission_count': int(row['submission_count']),
                'evaluator_count': evaluator_count,
                'answered_questions_total': answered,
                'expected_questions_total': expected,
                'completion_percent': completitud_persona,
                'is_completed': is_completed,
                'completion_status_label': 'Completada' if is_completed else 'Incompleta',
                'overall_score_percent': overall_score_value,
                'has_overall_score': overall_score_value is not None,
                'expected_score_percent': expected_score_value,
                'has_expected_score': expected_score_value is not None,
                'gap_percent': gap_value,
                'has_gap': gap_value is not None,
                'compliance_percent': compliance_percent,
                'has_compliance': compliance_percent is not None,
                'meets_expected_score': meets_expected_score,
                'latest_completed_at': row['latest_completed_at'],
                'latest_submission_id': row['latest_submission_id'],
            }
        )

    individual_rows.sort(key=lambda item: (-item['completion_percent'], item['target_name']))

    # Vista agregada "Todos" del filtro de personas: el formulario completo, con
    # la misma forma que una persona para que el filtro, los graficos y la tabla
    # existentes la consuman sin cambios. Sigue las reglas 18 y 19: cada persona
    # pesa igual y cada corte promedia entre personas.
    #
    # NO entra en individual_rows a proposito: esa lista alimenta el conteo de
    # personas y las bandas de desempeño de la vista de empresa, y una fila
    # sintetica ahi contaminaria los dos.
    fila_todos = None
    if len(individual_rows) > 1:
        def _promedio_de(campo):
            valores = [float(r[campo]) for r in individual_rows if r.get(campo) is not None]
            return round(sum(valores) / len(valores), 2) if valores else None

        respondidas_total = sum(int(r['answered_questions_total'] or 0) for r in individual_rows)
        esperadas_total = sum(int(r['expected_questions_total'] or 0) for r in individual_rows)
        cumplimiento_todos = _promedio_de('compliance_percent')
        obtenido_todos = _promedio_de('overall_score_percent')
        esperado_todos = _promedio_de('expected_score_percent')
        completitud_todos = (
            round((respondidas_total / esperadas_total) * 100, 2) if esperadas_total > 0 else 0
        )
        evaluadores_totales = set()
        for row in by_person.values():
            evaluadores_totales |= row['evaluator_ids']

        fila_todos = {
            'person_key': CLAVE_VISTA_TODOS,
            'target_rut': f'{len(individual_rows)} personas',
            'target_name': 'Todos',
            'submission_count': sum(int(r['submission_count'] or 0) for r in individual_rows),
            'evaluator_count': len(evaluadores_totales),
            'answered_questions_total': respondidas_total,
            'expected_questions_total': esperadas_total,
            'completion_percent': completitud_todos,
            'is_completed': completitud_todos >= 100,
            'completion_status_label': 'Completada' if completitud_todos >= 100 else 'Incompleta',
            'overall_score_percent': obtenido_todos,
            'has_overall_score': obtenido_todos is not None,
            'expected_score_percent': esperado_todos,
            'has_expected_score': esperado_todos is not None,
            'gap_percent': (
                round(float(obtenido_todos) - float(esperado_todos), 2)
                if obtenido_todos is not None and esperado_todos is not None
                else None
            ),
            'has_gap': obtenido_todos is not None and esperado_todos is not None,
            'compliance_percent': cumplimiento_todos,
            'has_compliance': cumplimiento_todos is not None,
            'meets_expected_score': (
                obtenido_todos is not None
                and esperado_todos is not None
                and float(obtenido_todos) >= float(esperado_todos)
            ),
            'latest_completed_at': None,
            # Sin envio unico que exportar: el PDF y el Excel son por persona.
            'latest_submission_id': None,
        }

        individual_section_rows_by_person[CLAVE_VISTA_TODOS] = _agregar_filas_entre_personas(
            individual_section_rows_by_person,
            lambda fila: fila.get('section_title'),
        )
        individual_item_rows_by_person[CLAVE_VISTA_TODOS] = _agregar_filas_entre_personas(
            individual_item_rows_by_person,
            lambda fila: (fila.get('section_title'), fila.get('item_title')),
        )
        individual_question_rows_by_person[CLAVE_VISTA_TODOS] = _agregar_filas_entre_personas(
            individual_question_rows_by_person,
            lambda fila: (fila.get('section_title'), fila.get('item_title'), fila.get('prompt')),
        )

    individual_completion_avg = (
        round(sum(row['completion_percent'] for row in individual_rows) / len(individual_rows), 2)
        if individual_rows
        else 0
    )
    individual_top = individual_rows[0] if individual_rows else None
    individual_multi_evaluator_count = sum(1 for row in individual_rows if row['evaluator_count'] > 1)

    section_rows = list(structural_kpi.get('section_rows') or [])
    section_rows.sort(key=lambda item: (-item['completion_percent'], item['title']))
    section_completion_avg = (
        round(sum(row['completion_percent'] for row in section_rows) / len(section_rows), 2)
        if section_rows
        else 0
    )
    section_best = section_rows[0] if section_rows else None
    section_worst = section_rows[-1] if section_rows else None
    section_with_answers = sum(1 for row in section_rows if int(row.get('answered_count') or 0) > 0)

    item_rows = list(structural_kpi.get('item_rows') or [])
    item_rows.sort(key=lambda item: (-item['completion_percent'], item['title']))
    item_completion_avg = (
        round(sum(row['completion_percent'] for row in item_rows) / len(item_rows), 2)
        if item_rows
        else 0
    )
    item_best = item_rows[0] if item_rows else None
    item_worst = item_rows[-1] if item_rows else None
    item_with_answers = sum(1 for row in item_rows if int(row.get('answered_count') or 0) > 0)

    question_rows = list(structural_kpi.get('question_rows') or [])
    question_rows.sort(key=lambda item: (-item['completion_percent'], item['prompt']))
    question_completion_avg = (
        round(sum(row['completion_percent'] for row in question_rows) / len(question_rows), 2)
        if question_rows
        else 0
    )
    question_best = question_rows[0] if question_rows else None
    question_worst = question_rows[-1] if question_rows else None
    question_with_answers = sum(1 for row in question_rows if int(row.get('answered_count') or 0) > 0)
    question_low_completion_count = sum(1 for row in question_rows if float(row.get('completion_percent') or 0) < 50)

    return {
        'individual': {
            'cards': {
                'person_count': len(individual_rows),
                'avg_completion_percent': individual_completion_avg,
                'top_person_name': individual_top['target_name'] if individual_top else '-',
                'top_person_completion_percent': individual_top['completion_percent'] if individual_top else 0,
                'multi_evaluator_count': individual_multi_evaluator_count,
            },
            'rows': individual_rows,
            'aggregate_row': fila_todos,
            'has_aggregate_row': fila_todos is not None,
            'section_rows_by_person': individual_section_rows_by_person,
            'item_rows_by_person': individual_item_rows_by_person,
            'question_rows_by_person': individual_question_rows_by_person,
        },
        'section': {
            'cards': {
                'section_count': len(section_rows),
                'with_answers_count': section_with_answers,
                'avg_completion_percent': section_completion_avg,
                'best_title': section_best['title'] if section_best else '-',
                'best_completion_percent': section_best['completion_percent'] if section_best else 0,
                'worst_title': section_worst['title'] if section_worst else '-',
                'worst_completion_percent': section_worst['completion_percent'] if section_worst else 0,
            },
            'rows': section_rows,
        },
        'item': {
            'cards': {
                'item_count': len(item_rows),
                'with_answers_count': item_with_answers,
                'avg_completion_percent': item_completion_avg,
                'best_title': item_best['title'] if item_best else '-',
                'best_completion_percent': item_best['completion_percent'] if item_best else 0,
                'worst_title': item_worst['title'] if item_worst else '-',
                'worst_completion_percent': item_worst['completion_percent'] if item_worst else 0,
            },
            'rows': item_rows,
        },
        'question': {
            'cards': {
                'question_count': len(question_rows),
                'with_answers_count': question_with_answers,
                'avg_completion_percent': question_completion_avg,
                'best_prompt': question_best['prompt'] if question_best else '-',
                'best_completion_percent': question_best['completion_percent'] if question_best else 0,
                'worst_prompt': question_worst['prompt'] if question_worst else '-',
                'worst_completion_percent': question_worst['completion_percent'] if question_worst else 0,
                'low_completion_count': question_low_completion_count,
            },
            'rows': question_rows,
        },
        'meta': {
            'total_submissions': total_submissions,
            'total_questions': total_questions,
        },
    }


COMPANY_PERFORMANCE_BANDS = (
    {'key': 'critico', 'label': 'Critico', 'range_label': '< 60%', 'min_percent': None, 'max_percent': 60},
    {'key': 'desarrollo', 'label': 'En desarrollo', 'range_label': '60 - 74%', 'min_percent': 60, 'max_percent': 75},
    {'key': 'competente', 'label': 'Competente', 'range_label': '75 - 89%', 'min_percent': 75, 'max_percent': 90},
    {'key': 'destacado', 'label': 'Destacado', 'range_label': '>= 90%', 'min_percent': 90, 'max_percent': None},
)


def _classify_company_performance_band(compliance_percent):
    if compliance_percent is None:
        return None
    value = float(compliance_percent)
    for band in COMPANY_PERFORMANCE_BANDS:
        lower_ok = band['min_percent'] is None or value >= band['min_percent']
        upper_ok = band['max_percent'] is None or value < band['max_percent']
        if lower_ok and upper_ok:
            return band['key']
    return COMPANY_PERFORMANCE_BANDS[-1]['key']


def _build_company_overview_kpis(evaluations, submissions=None, structural_kpi=None, response_kpi_views=None):
    """KPIs consolidados a nivel empresa.

    A diferencia del resto del panel (que se acota al formulario seleccionado en el
    filtro), esto siempre considera TODOS los formularios recibidos, todas sus
    dimensiones y sub-dimensiones, y todas las personas evaluadas. Sirve para
    responder "que tan bien esta evaluada la empresa en general".
    """
    evaluations = list(evaluations or [])
    if not evaluations:
        return None

    if submissions is None:
        submissions = list(
            EvaluationTaskSubmission.objects.filter(evaluation_form__in=evaluations)
            .select_related('evaluated_colaborador', 'evaluator_user')
            .only(
                'id',
                'completed_at',
                'answers_payload',
                'evaluation_form_id',
                'evaluated_colaborador__rut',
                'evaluated_colaborador__nombre_completo',
                'evaluator_user_id',
            )
        )

    if structural_kpi is None:
        structural_kpi = _build_evaluation_structural_kpis(evaluations, submissions=submissions)
    if response_kpi_views is None:
        response_kpi_views = _build_response_kpi_views(
            evaluations,
            structural_kpi=structural_kpi,
            submissions=submissions,
        )

    # Regla 19: los cortes por dimension y sub-dimension se promedian entre
    # personas, igual que el total, para que las partes reconcilien con el todo.
    # Tomarlos del KPI estructural los agrupaba por envio, asi que una persona
    # con tres evaluadores pesaba el triple que una con uno.
    vista_individual = (response_kpi_views or {}).get('individual') or {}
    secciones_por_persona = vista_individual.get('section_rows_by_person') or {}
    items_por_persona = vista_individual.get('item_rows_by_person') or {}

    cumplimiento_por_dimension = {}
    for filas in secciones_por_persona.values():
        for fila in filas:
            if fila.get('compliance_percent') is None:
                continue
            cumplimiento_por_dimension.setdefault(fila.get('section_title'), []).append(
                float(fila['compliance_percent'])
            )

    cumplimiento_por_subdimension = {}
    for filas in items_por_persona.values():
        for fila in filas:
            if fila.get('compliance_percent') is None:
                continue
            clave = (fila.get('section_title'), fila.get('item_title'))
            cumplimiento_por_subdimension.setdefault(clave, []).append(float(fila['compliance_percent']))

    def _promedio_entre_personas(valores):
        return round(sum(valores) / len(valores), 2) if valores else None

    # Dimension = seccion, sub-dimension = item (ya consolidados por FK de campaña).
    # La estructura y los conteos salen del KPI estructural; el porcentaje, del
    # promedio entre personas.
    dimension_rows = []
    for row in (structural_kpi.get('section_rows') or []):
        score_percent = _promedio_entre_personas(cumplimiento_por_dimension.get(row['title']))
        dimension_rows.append(
            {
                'name': row['title'],
                'weight_percentage': row['weight_percentage'],
                'score_percent': score_percent,
                'has_score': score_percent is not None,
                'gap_percent': (
                    round(max(0.0, 100.0 - float(score_percent)), 2) if score_percent is not None else None
                ),
                'completion_percent': row['completion_percent'],
                'answered_count': row['answered_count'],
                'expected_count': row['expected_count'],
                'item_count': row['item_count'],
                'question_count': row['question_count'],
            }
        )
    dimension_rows.sort(key=lambda row: (row['score_percent'] is None, -(row['score_percent'] or 0), row['name']))

    subdimension_rows = []
    for row in (structural_kpi.get('item_rows') or []):
        score_percent = _promedio_entre_personas(
            cumplimiento_por_subdimension.get((row['section_title'], row['title']))
        )
        subdimension_rows.append(
            {
                'name': row['title'],
                'dimension_name': row['section_title'],
                'weight_percentage': row['weight_percentage'],
                'score_percent': score_percent,
                'has_score': score_percent is not None,
                'gap_percent': (
                    round(max(0.0, 100.0 - float(score_percent)), 2) if score_percent is not None else None
                ),
                'completion_percent': row['completion_percent'],
                'answered_count': row['answered_count'],
                'expected_count': row['expected_count'],
                'question_count': row['question_count'],
            }
        )
    subdimension_rows.sort(key=lambda row: (row['score_percent'] is None, -(row['score_percent'] or 0), row['name']))

    people_rows = list(((response_kpi_views or {}).get('individual') or {}).get('rows') or [])
    scored_people = [row for row in people_rows if row.get('has_compliance')]

    band_counts = {band['key']: 0 for band in COMPANY_PERFORMANCE_BANDS}
    for row in scored_people:
        band_key = _classify_company_performance_band(row.get('compliance_percent'))
        if band_key in band_counts:
            band_counts[band_key] += 1

    scored_people_count = len(scored_people)
    band_rows = [
        {
            'key': band['key'],
            'label': band['label'],
            'range_label': band['range_label'],
            'people_count': band_counts[band['key']],
            'share_percent': (
                round((band_counts[band['key']] / scored_people_count) * 100, 2)
                if scored_people_count > 0
                else 0
            ),
        }
        for band in COMPANY_PERFORMANCE_BANDS
    ]

    compliance_values = [float(row['compliance_percent']) for row in scored_people]
    avg_person_compliance = (
        round(sum(compliance_values) / len(compliance_values), 2) if compliance_values else None
    )

    scored_dimensions = [row for row in dimension_rows if row['has_score']]
    scored_subdimensions = [row for row in subdimension_rows if row['has_score']]

    people_at_or_above_target = sum(1 for value in compliance_values if value >= 90)

    return {
        # Regla 18: el cumplimiento de empresa es el promedio simple de los %
        # consolidados de las personas, cada una pesando igual. Antes salia del
        # KPI estructural, que agrupa envios, asi que una persona con tres
        # evaluadores pesaba el triple que una con uno.
        'overall_compliance_percent': avg_person_compliance,
        'has_overall_compliance': avg_person_compliance is not None,
        'overall_completion_percent': structural_kpi.get('overall_completion_percent'),
        'form_count': len(evaluations),
        'submission_count': len(submissions),
        'people_count': len(people_rows),
        'scored_people_count': scored_people_count,
        'avg_person_compliance_percent': avg_person_compliance,
        'has_avg_person_compliance': avg_person_compliance is not None,
        'people_at_or_above_target': people_at_or_above_target,
        'people_at_or_above_target_share': (
            round((people_at_or_above_target / scored_people_count) * 100, 2)
            if scored_people_count > 0
            else 0
        ),
        'dimension_count': len(dimension_rows),
        'subdimension_count': len(subdimension_rows),
        'dimension_rows': dimension_rows,
        'subdimension_rows': subdimension_rows,
        'band_rows': band_rows,
        'best_dimension': scored_dimensions[0] if scored_dimensions else None,
        'worst_dimension': scored_dimensions[-1] if scored_dimensions else None,
        'best_subdimension': scored_subdimensions[0] if scored_subdimensions else None,
        'worst_subdimension': scored_subdimensions[-1] if scored_subdimensions else None,
    }


def _format_export_datetime(value):
    if not value:
        return ''
    try:
        return timezone.localtime(value).strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return str(value)


def _build_unique_sheet_title(base_title, used_titles):
    title = re.sub(r'[\[\]\*:/\\?]', ' ', str(base_title or '').strip())
    title = ' '.join(title.split()) or 'Hoja'
    title = title[:31]
    candidate = title
    suffix = 1
    while candidate in used_titles:
        suffix_label = f' {suffix}'
        candidate = f"{title[: 31 - len(suffix_label)]}{suffix_label}"
        suffix += 1
    return candidate


def _autofit_worksheet_columns(worksheet, max_width=64):
    for col_idx in range(1, worksheet.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for row_idx in range(1, worksheet.max_row + 1):
            value = worksheet.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            text = str(value)
            if len(text) > max_len:
                max_len = len(text)
        worksheet.column_dimensions[col_letter].width = min(max(max_len + 2, 12), max_width)


def _build_evaluation_form_kpi_xlsx_response(evaluation_form, structural_kpi, response_kpi_views, level='all'):
    allowed_levels = {'all', 'general', 'individual', 'section', 'item', 'question'}
    normalized_level = str(level or 'all').strip().lower()
    if normalized_level not in allowed_levels:
        normalized_level = 'all'

    workbook = Workbook()
    workbook.remove(workbook.active)
    header_fill = PatternFill(fill_type='solid', fgColor='E0F3FF')
    header_font = Font(bold=True, color='0B3A66')
    meta_font = Font(bold=True, color='334155')
    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1'),
    )
    wrap_alignment = Alignment(vertical='top', wrap_text=True)
    used_titles = set()

    def value_or_na(value):
        return 'N/D' if value is None else value

    def add_table_sheet(title, headers, rows, metadata_rows=None):
        sheet_title = _build_unique_sheet_title(title, used_titles)
        used_titles.add(sheet_title)
        worksheet = workbook.create_sheet(title=sheet_title)
        current_row = 1

        if metadata_rows:
            for label, value in metadata_rows:
                label_cell = worksheet.cell(row=current_row, column=1, value=label)
                value_cell = worksheet.cell(row=current_row, column=2, value=value)
                label_cell.font = meta_font
                label_cell.alignment = wrap_alignment
                value_cell.alignment = wrap_alignment
                current_row += 1
            current_row += 1

        header_row = current_row
        for col_idx, header in enumerate(headers, start=1):
            cell = worksheet.cell(row=header_row, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = thin_border
            cell.alignment = wrap_alignment

        for data_row in rows:
            current_row += 1
            for col_idx, value in enumerate(data_row, start=1):
                normalized_value = 'Si' if value is True else 'No' if value is False else value
                cell = worksheet.cell(row=current_row, column=col_idx, value=normalized_value)
                cell.border = thin_border
                cell.alignment = wrap_alignment

        if headers:
            last_row = current_row if rows else header_row
            last_col = get_column_letter(len(headers))
            worksheet.auto_filter.ref = f'A{header_row}:{last_col}{last_row}'
            worksheet.freeze_panes = f'A{header_row + 1}'
        _autofit_worksheet_columns(worksheet)

    export_timestamp = timezone.localtime(timezone.now()).strftime('%Y-%m-%d %H:%M:%S')
    mode_label = 'Ponderado' if structural_kpi.get('use_weighting') else 'Plano'
    base_metadata = [
        ('Formulario', evaluation_form.title),
        ('ID formulario', evaluation_form.id),
        ('Exportado en', export_timestamp),
        ('Modo de calculo', mode_label),
    ]

    individual_payload = response_kpi_views.get('individual') or {}
    individual_rows = list(individual_payload.get('rows') or [])
    person_lookup = {row.get('person_key'): row for row in individual_rows}

    if normalized_level in {'all', 'general'}:
        general_rows = [
            ['Respuestas totales', structural_kpi.get('total_submissions') or 0],
            ['Preguntas totales', structural_kpi.get('question_count') or 0],
            ['Preguntas con score', structural_kpi.get('scorable_question_count') or 0],
            ['Secciones', structural_kpi.get('section_count') or 0],
            ['Items', structural_kpi.get('item_count') or 0],
            ['Score global (%)', value_or_na(structural_kpi.get('overall_weighted_score'))],
            ['Completitud global (%)', structural_kpi.get('overall_completion_percent') or 0],
            ['Personas evaluadas', individual_payload.get('cards', {}).get('person_count') or 0],
            ['Promedio completitud individual (%)', individual_payload.get('cards', {}).get('avg_completion_percent') or 0],
        ]
        add_table_sheet(
            'General',
            ['Metrica', 'Valor'],
            general_rows,
            metadata_rows=base_metadata,
        )

    if normalized_level in {'all', 'individual'}:
        individual_table_rows = []
        for row in individual_rows:
            has_scores = row.get('has_overall_score') and row.get('has_expected_score')
            meta_status = (
                'Cumplida'
                if row.get('meets_expected_score') is True
                else 'Bajo lo esperado'
                if has_scores
                else 'N/D'
            )
            individual_table_rows.append(
                [
                    row.get('target_name') or '',
                    row.get('target_rut') or '',
                    row.get('completion_status_label') or 'Incompleta',
                    meta_status,
                    row.get('completion_percent') or 0,
                    row.get('answered_questions_total') or 0,
                    row.get('expected_questions_total') or 0,
                    row.get('submission_count') or 0,
                    row.get('evaluator_count') or 0,
                    value_or_na(row.get('overall_score_percent') if row.get('has_overall_score') else None),
                    value_or_na(row.get('expected_score_percent') if row.get('has_expected_score') else None),
                    value_or_na(row.get('gap_percent') if row.get('has_gap') else None),
                    value_or_na(row.get('compliance_percent') if row.get('has_compliance') else None),
                    _format_export_datetime(row.get('latest_completed_at')),
                ]
            )
        add_table_sheet(
            'Individual',
            [
                'Persona',
                'RUT',
                'Estado evaluacion',
                'Estado meta final',
                'Completitud (%)',
                'Respuestas contestadas',
                'Respuestas esperadas',
                'Envios',
                'Evaluadores',
                'Obtenido final',
                'Ideal',
                'Brecha',
                'Cumplimiento (%)',
                'Ultima respuesta',
            ],
            individual_table_rows,
            metadata_rows=base_metadata,
        )

        section_by_person_rows = []
        for person_key, section_rows in (individual_payload.get('section_rows_by_person') or {}).items():
            person_row = person_lookup.get(person_key) or {}
            for section_row in section_rows or []:
                section_by_person_rows.append(
                    [
                        person_row.get('target_name') or '',
                        person_row.get('target_rut') or '',
                        section_row.get('section_title') or 'Sin seccion',
                        section_row.get('section_weight_percentage') or 0,
                        section_row.get('item_count') or 0,
                        section_row.get('items_with_answers_count') or 0,
                        section_row.get('completion_percent') or 0,
                        value_or_na(section_row.get('obtained_score') if section_row.get('has_obtained_score') else None),
                        value_or_na(section_row.get('expected_score') if section_row.get('has_expected_score') else None),
                        value_or_na(section_row.get('gap_score') if section_row.get('has_gap') else None),
                        value_or_na(section_row.get('compliance_percent') if section_row.get('has_compliance') else None),
                    ]
                )
        add_table_sheet(
            'Individual - Seccion',
            [
                'Persona',
                'RUT',
                'Seccion',
                'Peso seccion (%)',
                'Items',
                'Items con respuesta',
                'Completitud (%)',
                'Obtenido',
                'Ideal',
                'Brecha',
                'Cumplimiento (%)',
            ],
            section_by_person_rows,
            metadata_rows=base_metadata,
        )

        item_by_person_rows = []
        for person_key, item_rows in (individual_payload.get('item_rows_by_person') or {}).items():
            person_row = person_lookup.get(person_key) or {}
            for item_row in item_rows or []:
                item_by_person_rows.append(
                    [
                        person_row.get('target_name') or '',
                        person_row.get('target_rut') or '',
                        item_row.get('section_title') or 'Sin seccion',
                        item_row.get('item_title') or 'Sin item',
                        item_row.get('item_weight_percentage') or 0,
                        item_row.get('question_count') or 0,
                        item_row.get('answered_questions_count') or 0,
                        item_row.get('completion_percent') or 0,
                        value_or_na(item_row.get('obtained_score') if item_row.get('has_obtained_score') else None),
                        value_or_na(item_row.get('expected_score') if item_row.get('has_expected_score') else None),
                        value_or_na(item_row.get('gap_score') if item_row.get('has_gap') else None),
                        value_or_na(item_row.get('compliance_percent') if item_row.get('has_compliance') else None),
                    ]
                )
        add_table_sheet(
            'Individual - Item',
            [
                'Persona',
                'RUT',
                'Seccion',
                'Item',
                'Peso item (%)',
                'Preguntas',
                'Preguntas con respuesta',
                'Completitud (%)',
                'Obtenido',
                'Ideal',
                'Brecha',
                'Cumplimiento (%)',
            ],
            item_by_person_rows,
            metadata_rows=base_metadata,
        )

        question_by_person_rows = []
        for person_key, question_rows in (individual_payload.get('question_rows_by_person') or {}).items():
            person_row = person_lookup.get(person_key) or {}
            for question_row in question_rows or []:
                question_by_person_rows.append(
                    [
                        person_row.get('target_name') or '',
                        person_row.get('target_rut') or '',
                        question_row.get('section_title') or 'Sin seccion',
                        question_row.get('item_title') or 'Sin item',
                        question_row.get('prompt') or '',
                        question_row.get('question_type_label') or '',
                        question_row.get('question_weight_percentage') or 0,
                        question_row.get('submission_count') or 0,
                        question_row.get('answered_count') or 0,
                        value_or_na(question_row.get('obtained_score') if question_row.get('has_obtained_score') else None),
                        value_or_na(question_row.get('expected_score')),
                        value_or_na(question_row.get('gap_score') if question_row.get('has_obtained_score') else None),
                        value_or_na(question_row.get('compliance_percent') if question_row.get('has_compliance') else None),
                        ", ".join(map(str, question_row.get('answers', []))) if question_row.get('answers') else 'N/D',
                    ]
                )
        add_table_sheet(
            'Individual - Pregunta',
            [
                'Persona',
                'RUT',
                'Seccion',
                'Item',
                'Pregunta',
                'Tipo',
                'Peso pregunta (%)',
                'Envios evaluacion',
                'Respuestas registradas',
                'Obtenido',
                'Ideal',
                'Brecha',
                'Cumplimiento (%)',
                'Respuesta(s)',
            ],
            question_by_person_rows,
            metadata_rows=base_metadata,
        )

    if normalized_level in {'all', 'section'}:
        section_rows = list((response_kpi_views.get('section') or {}).get('rows') or [])
        section_table_rows = [
            [
                row.get('title') or '',
                row.get('weight_percentage') or 0,
                row.get('question_count') or 0,
                row.get('answered_count') or 0,
                row.get('expected_count') or 0,
                row.get('completion_percent') or 0,
                value_or_na(row.get('score_percent') if row.get('has_score') else None),
                value_or_na(
                    row.get('weighted_contribution_percent')
                    if row.get('has_weighted_contribution')
                    else None
                ),
            ]
            for row in section_rows
        ]
        add_table_sheet(
            'Por Seccion',
            [
                'Seccion',
                'Peso (%)',
                'Preguntas',
                'Respuestas registradas',
                'Respuestas esperadas',
                'Completitud (%)',
                'Score (%)',
                'Aporte ponderado (%)',
            ],
            section_table_rows,
            metadata_rows=base_metadata,
        )

    if normalized_level in {'all', 'item'}:
        item_rows = list((response_kpi_views.get('item') or {}).get('rows') or [])
        item_table_rows = [
            [
                row.get('section_title') or '',
                row.get('title') or '',
                row.get('weight_percentage') or 0,
                row.get('question_count') or 0,
                row.get('answered_count') or 0,
                row.get('expected_count') or 0,
                row.get('completion_percent') or 0,
                value_or_na(row.get('score_percent') if row.get('has_score') else None),
            ]
            for row in item_rows
        ]
        add_table_sheet(
            'Por Item',
            [
                'Seccion',
                'Item',
                'Peso (%)',
                'Preguntas',
                'Respuestas registradas',
                'Respuestas esperadas',
                'Completitud (%)',
                'Score (%)',
            ],
            item_table_rows,
            metadata_rows=base_metadata,
        )

    if normalized_level in {'all', 'question'}:
        question_rows = list((response_kpi_views.get('question') or {}).get('rows') or [])
        question_table_rows = [
            [
                row.get('section_title') or '',
                row.get('item_title') or '',
                row.get('prompt') or '',
                row.get('question_type_label') or '',
                row.get('weight_percentage') or 0,
                row.get('answered_count') or 0,
                row.get('expected_count') or 0,
                row.get('completion_percent') or 0,
                value_or_na(row.get('score_percent') if row.get('has_score') else None),
                row.get('scored_count') or 0,
            ]
            for row in question_rows
        ]
        add_table_sheet(
            'Por Pregunta',
            [
                'Seccion',
                'Item',
                'Pregunta',
                'Tipo',
                'Peso (%)',
                'Respuestas registradas',
                'Respuestas esperadas',
                'Completitud (%)',
                'Score (%)',
                'Respuestas con score',
            ],
            question_table_rows,
            metadata_rows=base_metadata,
        )

    if not workbook.sheetnames:
        add_table_sheet('General', ['Metrica', 'Valor'], [], metadata_rows=base_metadata)

    level_name = {
        'all': 'todos_niveles',
        'general': 'general',
        'individual': 'individual',
        'section': 'seccion',
        'item': 'item',
        'question': 'preguntas',
    }.get(normalized_level, 'todos_niveles')
    form_slug = slugify(evaluation_form.title) or f'evaluacion_{evaluation_form.id}'
    filename = f'{form_slug}_kpis_{level_name}.xlsx'

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename={filename}'
    return response


def _build_evaluation_form_kpi_snapshots(evaluations):
    evaluations = list(evaluations or [])
    if not evaluations:
        return {}

    form_ids = [evaluation.id for evaluation in evaluations]
    question_count_by_form = {
        evaluation.id: len(list(evaluation.questions.all()))
        for evaluation in evaluations
    }

    submission_stats_rows = (
        EvaluationTaskSubmission.objects.filter(evaluation_form_id__in=form_ids)
        .values('evaluation_form_id')
        .annotate(
            total_submissions=Count('id'),
            unique_evaluators=Count('evaluator_user_id', distinct=True),
            unique_targets=Count('evaluated_colaborador_id', distinct=True),
            latest_completed_at=Max('completed_at'),
        )
    )
    submission_stats_by_form = {row['evaluation_form_id']: row for row in submission_stats_rows}

    completion_ratios_by_form = {}
    answer_totals_by_form = {}
    for submission in EvaluationTaskSubmission.objects.filter(evaluation_form_id__in=form_ids).only(
        'evaluation_form_id', 'answers_payload'
    ):
        question_count = question_count_by_form.get(submission.evaluation_form_id, 0)
        if question_count <= 0:
            continue
        answered_questions = _count_answered_questions(submission.answers_payload)
        answered_ratio = min(answered_questions, question_count) / question_count
        completion_ratios_by_form.setdefault(submission.evaluation_form_id, []).append(answered_ratio)
        answer_totals = answer_totals_by_form.setdefault(
            submission.evaluation_form_id,
            {'answered_questions_total': 0, 'expected_questions_total': 0},
        )
        answer_totals['answered_questions_total'] += min(answered_questions, question_count)
        answer_totals['expected_questions_total'] += question_count

    assignment_colaboradores = _get_assignment_active_collaborators()
    kpi_by_form = {}
    for evaluation in evaluations:
        submission_stats = submission_stats_by_form.get(evaluation.id, {})
        total_submissions = int(submission_stats.get('total_submissions', 0) or 0)
        unique_evaluators = int(submission_stats.get('unique_evaluators', 0) or 0)
        unique_targets = int(submission_stats.get('unique_targets', 0) or 0)

        expected_targets = 0
        try:
            assignment_config = evaluation.assignment_config
        except EvaluationAssignmentConfig.DoesNotExist:
            assignment_config = None
        if assignment_config is not None:
            scope_summary = _build_assignment_scope_summary(assignment_config, assignment_colaboradores)
            expected_targets = int(scope_summary.get('target_count', 0) or 0)

        target_coverage_percent = 0
        if expected_targets > 0:
            target_coverage_percent = round((unique_targets / expected_targets) * 100, 2)

        completion_ratios = completion_ratios_by_form.get(evaluation.id, [])
        avg_completion_percent = (
            round(sum(completion_ratios) * 100 / len(completion_ratios), 2)
            if completion_ratios
            else 0
        )
        answer_totals = answer_totals_by_form.get(
            evaluation.id,
            {'answered_questions_total': 0, 'expected_questions_total': 0},
        )
        answered_questions_total = int(answer_totals.get('answered_questions_total', 0) or 0)
        expected_questions_total = int(answer_totals.get('expected_questions_total', 0) or 0)

        if total_submissions == 0:
            response_summary_label = 'Sin respuestas'
            response_summary_tone = 'slate'
        elif avg_completion_percent >= 85:
            response_summary_label = 'Respuestas solidas'
            response_summary_tone = 'emerald'
        elif avg_completion_percent >= 50:
            response_summary_label = 'Respuestas en progreso'
            response_summary_tone = 'amber'
        else:
            response_summary_label = 'Respuestas incompletas'
            response_summary_tone = 'red'

        kpi_by_form[evaluation.id] = {
            'total_submissions': total_submissions,
            'unique_evaluators': unique_evaluators,
            'completed_targets': unique_targets,
            'expected_targets': expected_targets,
            'target_coverage_percent': target_coverage_percent,
            'avg_answer_completion_percent': avg_completion_percent,
            'answered_questions_total': answered_questions_total,
            'expected_questions_total': expected_questions_total,
            'latest_completed_at': submission_stats.get('latest_completed_at'),
            'response_summary_label': response_summary_label,
            'response_summary_tone': response_summary_tone,
        }

    return kpi_by_form


def _get_default_kpi_snapshot():
    return {
        'total_submissions': 0,
        'unique_evaluators': 0,
        'completed_targets': 0,
        'expected_targets': 0,
        'target_coverage_percent': 0,
        'avg_answer_completion_percent': 0,
        'answered_questions_total': 0,
        'expected_questions_total': 0,
        'latest_completed_at': None,
        'response_summary_label': 'Sin respuestas',
        'response_summary_tone': 'slate',
    }


def _build_kpi_target_status_detail(evaluations, assignment_colaboradores, area_filter='', section_filter=''):
    evaluations = list(evaluations or [])
    if not evaluations:
        return {
            'rows': [],
            'total_targets': 0,
            'evaluated_targets': 0,
            'pending_targets': 0,
            'area_choices': [],
            'section_choices': [],
            'selected_area': '',
            'selected_section': '',
        }

    selected_area = (area_filter or '').strip()
    selected_section = (section_filter or '').strip()

    form_ids = [item.id for item in evaluations]
    completed_pairs = set(
        EvaluationTaskSubmission.objects.filter(evaluation_form_id__in=form_ids)
        .values_list('evaluation_form_id', 'evaluated_colaborador_id')
    )

    all_rows = []
    area_set = set()
    section_set = set()
    for evaluation in evaluations:
        try:
            assignment_config = evaluation.assignment_config
        except EvaluationAssignmentConfig.DoesNotExist:
            assignment_config = None
        if assignment_config is None:
            continue

        scope_summary = _build_assignment_scope_summary(assignment_config, assignment_colaboradores)
        target_people = scope_summary.get('target_people') or []
        for colaborador in target_people:
            area_name = (colaborador.area or '').strip() or 'Sin gerencia'
            section_name = (colaborador.seccion or '').strip() or 'Sin seccion'
            area_set.add(area_name)
            section_set.add(section_name)
            is_evaluated = (evaluation.id, colaborador.rut) in completed_pairs
            all_rows.append(
                {
                    'rut': colaborador.rut,
                    'name': colaborador.nombre_completo or 'Sin nombre',
                    'area': area_name,
                    'section': section_name,
                    'form_id': evaluation.id,
                    'form_title': evaluation.title,
                    'status': 'Evaluada' if is_evaluated else 'No evaluada',
                    'is_evaluated': is_evaluated,
                }
            )

    area_choices = sorted(area_set, key=normalizar_texto_match)
    section_choices = sorted(section_set, key=normalizar_texto_match)
    rows = [
        row
        for row in all_rows
        if (not selected_area or row['area'] == selected_area)
        and (not selected_section or row['section'] == selected_section)
    ]

    rows.sort(
        key=lambda item: (
            not item['is_evaluated'],
            normalizar_texto_match(item['form_title']),
            normalizar_texto_match(item['name']),
        )
    )
    evaluated_targets = sum(1 for row in rows if row['is_evaluated'])
    total_targets = len(rows)

    return {
        'rows': rows,
        'total_targets': total_targets,
        'evaluated_targets': evaluated_targets,
        'pending_targets': max(0, total_targets - evaluated_targets),
        'area_choices': area_choices,
        'section_choices': section_choices,
        'selected_area': selected_area,
        'selected_section': selected_section,
    }


def _apply_password_form_styles(password_form):
    for field in password_form.fields.values():
        base_class = field.widget.attrs.get('class', '')
        field.widget.attrs['class'] = (
            f'{base_class} w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 '
            'text-sm text-slate-700 shadow-sm outline-none transition focus:border-cyan-500 '
            'focus:ring-2 focus:ring-cyan-200'
        ).strip()
    return password_form


def _build_logo_diagnostic():
    asset_names = [
        'core/img/nimbus_logo_full.svg',
        'core/img/logo_aurora_oficial.jpeg',
    ]
    asset_data = []

    static_root = Path(settings.STATIC_ROOT) if settings.STATIC_ROOT else None

    for asset_name in asset_names:
        storage_url = None
        storage_error = None
        try:
            storage_url = staticfiles_storage.url(asset_name)
        except Exception as exc:
            storage_error = str(exc)

        finder_path = finders.find(asset_name)
        static_root_path = static_root / asset_name if static_root else None

        manifest_entry = None
        hashed_files = getattr(staticfiles_storage, 'hashed_files', None)
        if isinstance(hashed_files, dict):
            manifest_entry = hashed_files.get(asset_name)

        asset_data.append(
            {
                'asset_name': asset_name,
                'storage_url': storage_url,
                'storage_error': storage_error,
                'finder_path': finder_path,
                'finder_exists': bool(finder_path and os.path.exists(finder_path)),
                'static_root_path': str(static_root_path) if static_root_path else None,
                'static_root_exists': bool(static_root_path and static_root_path.exists()),
                'manifest_entry': manifest_entry,
            }
        )

    return asset_data


@login_required
def my_profile(request):
    colaborador = _get_linked_colaborador_for_user(request.user)
    profile_form = UserProfileUpdateForm(user=request.user, colaborador=colaborador)
    password_form = _apply_password_form_styles(PasswordChangeForm(request.user))

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'update_profile':
            profile_form = UserProfileUpdateForm(
                request.POST,
                user=request.user,
                colaborador=colaborador,
            )
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, 'Tu perfil fue actualizado correctamente.')
                return redirect('my_profile')

        elif action == 'change_password':
            password_form = _apply_password_form_styles(PasswordChangeForm(request.user, request.POST))
            if password_form.is_valid():
                user = password_form.save()
                if hasattr(user, 'security_profile'):
                    user.security_profile.force_password_change = False
                    user.security_profile.save(update_fields=['force_password_change'])
                update_session_auth_hash(request, user)
                messages.success(request, 'Contrasena actualizada correctamente.')
                return redirect('my_profile')

    context = {
        **_build_intranet_base_context(request, active_url_name='intranet_home'),
        'profile_form': profile_form,
        'password_form': password_form,
        'colaborador_profile': colaborador,
    }
    return render(request, 'core/my_profile.html', context)


@login_required
def dashboard(request):
    """Portada principal editorial de la plataforma Nimbus con acceso a Dotación y Reclutamiento."""
    today = timezone.localdate()
    visible_modules = _build_visible_modules(request.user)
    base_context = _build_intranet_base_context(request, active_url_name='intranet_home')
    carousel_announcements = _get_home_carousel_announcements(limit=4, user=request.user)
    weekly_birthdays = _build_nearby_birthdays(today)
    today_minute = IntranetMinute.objects.filter(meeting_date=today, is_published=True).first()

    context = {
        **base_context,
        'today_label': _format_spanish_date(today),
        'welcome_label': _get_welcome_label(base_context['intranet_config'], request.user),
        'weekly_birthdays': weekly_birthdays,
        'announcements': carousel_announcements,
        'today_minute': today_minute,
        'home_links': _build_home_links(
            visible_modules,
            is_gdo_user=base_context['is_gdo_user'],
        ),
        'institutional_pillars': INSTITUTIONAL_PILLARS,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
def intranet_news(request):
    context = {
        **_build_intranet_base_context(request, active_url_name='intranet_news'),
        'section_slug': 'news',
        'section_title': 'Noticias',
        'section_eyebrow': 'Intranet',
        'section_description': 'Reunimos comunicados, novedades y destacados para que la informacion interna tenga su propio espacio.',
        'announcements': _get_published_announcements(user=request.user),
    }
    return render(request, 'core/intranet_section.html', context)


@login_required
def intranet_culture(request):
    pending_tasks = _build_pending_evaluation_tasks_for_user(request.user)
    pending_evaluation_summary = _build_pending_evaluation_summary(pending_tasks)
    org_tree_areas, org_area_filters = _build_org_dependency_tree(
        pending_tasks_by_target_rut=pending_evaluation_summary.get('by_target_rut'),
    )
    context = {
        **_build_intranet_base_context(
            request,
            active_url_name='intranet_organization',
            pending_evaluation_summary=pending_evaluation_summary,
        ),
        'section_slug': 'organization',
        'section_title': 'Nuestra organizacion',
        'section_eyebrow': 'Intranet',
        'section_description': 'Aqui se visualiza el arbol jerarquico de cargos con sus dependencias y relaciones segun la configuracion de perfiles.',
        'org_tree_areas': org_tree_areas,
        'org_area_filters': org_area_filters,
        'pending_evaluation_target_count': pending_evaluation_summary.get('target_count', 0),
        'pending_evaluation_task_count': pending_evaluation_summary.get('pending_count', 0),
    }
    return render(request, 'core/intranet_section.html', context)


@login_required
def intranet_minutes(request):
    today = timezone.localdate()
    fecha_param = request.GET.get('fecha')
    selected_date = today

    if fecha_param:
        try:
            selected_date = datetime.strptime(fecha_param, '%Y-%m-%d').date()
        except ValueError:
            pass

    monday_date = selected_date - timedelta(days=selected_date.weekday())
    sunday_date = monday_date + timedelta(days=6)

    week_minutes_qs = IntranetMinute.objects.filter(
        meeting_date__range=[monday_date, sunday_date],
        is_published=True
    )
    week_minutes_map = {m.meeting_date: m for m in week_minutes_qs}

    day_names_es = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
    week_days = []
    for i in range(7):
        curr_d = monday_date + timedelta(days=i)
        week_days.append({
            'date': curr_d,
            'date_str': curr_d.strftime('%Y-%m-%d'),
            'name': day_names_es[i],
            'formatted': curr_d.strftime('%d/%m'),
            'is_today': (curr_d == today),
            'is_selected': (curr_d == selected_date),
            'minute': week_minutes_map.get(curr_d),
        })

    active_minute = week_minutes_map.get(selected_date)
    if not active_minute and week_minutes_map:
        active_minute = list(week_minutes_map.values())[0]

    all_minutes = _get_published_minutes()

    biometric_profile = getattr(request.user, 'biometric_profile', None)

    context = {
        **_build_intranet_base_context(request, active_url_name='intranet_minutes'),
        'section_slug': 'minutes',
        'section_title': 'Minuta del Casino',
        'section_eyebrow': 'Intranet',
        'section_description': 'Consulta el menú diario del casino con sus alternativas, acompañamientos, opciones hipocalóricas y aporte nutricional.',
        'today_label': _format_spanish_date(today),
        'selected_date': selected_date,
        'monday_date': monday_date,
        'prev_week_date': (monday_date - timedelta(days=7)).strftime('%Y-%m-%d'),
        'next_week_date': (monday_date + timedelta(days=7)).strftime('%Y-%m-%d'),
        'week_days': week_days,
        'active_minute': active_minute,
        'minutes': all_minutes,
        'biometric_profile': biometric_profile,
        'biometric_form': BiometricProfileForm(instance=biometric_profile),
        'biometric_quick_form': BiometricProfileQuickUpdateForm(instance=biometric_profile) if biometric_profile else None,
    }
    return render(request, 'core/intranet_minutes.html', context)


@login_required
def intranet_resources(request):
    resources = _get_published_resources()
    context = {
        **_build_intranet_base_context(request, active_url_name='intranet_benefits'),
        'section_slug': 'benefits',
        'section_title': 'Beneficios',
        'section_eyebrow': 'Intranet',
        'section_description': 'Aqui agrupamos beneficios, convenios y enlaces de apoyo para que esta seccion funcione como puerta de entrada a la propuesta de valor para colaboradores.',
        'resource_groups': _group_resources_by_category(resources),
        'resources': resources,
    }
    return render(request, 'core/intranet_section.html', context)


@group_required('Administrador')
def logo_diagnostic(request):
    static_root = settings.STATIC_ROOT
    storage_location = None
    try:
        storage_location = getattr(staticfiles_storage, 'location', None)
    except Exception as exc:
        storage_location = f'error: {exc}'

    return JsonResponse(
        {
            'settings_module': os.environ.get('DJANGO_SETTINGS_MODULE'),
            'debug': settings.DEBUG,
            'static_url': settings.STATIC_URL,
            'static_root': str(static_root) if static_root else None,
            'staticfiles_storage': f'{staticfiles_storage.__class__.__module__}.{staticfiles_storage.__class__.__name__}',
            'whitenoise_index_file': str(storage_location) if storage_location else None,
            'assets': _build_logo_diagnostic(),
        },
        json_dumps_params={'indent': 2},
    )


@group_required(*GDO_GROUPS)
def gdo_hub(request):
    user_group_names = set(request.user.groups.values_list('name', flat=True))
    can_edit_intranet_content = _can_edit_intranet_content(request.user, user_group_names)
    context = {
        'user_group_names': sorted(user_group_names),
        'gdo_resources': build_gdo_resources(),
        'gdo_workstreams': GDO_WORKSTREAMS,
        'can_edit_intranet_content': can_edit_intranet_content,
        'show_admin_editor_links': can_edit_intranet_content,
        'content_admin_links': _content_admin_links(),
    }
    return render(request, 'core/gdo_hub.html', context)


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def collaborative_tools_hub(request):
    return render(
        request,
        'core/collaborative_tools_hub.html',
        {
            'section_cards': [
                {
                    'title': 'Evaluaciones de desempeno',
                    'description': 'Crea formularios de evaluacion con secciones y tipos de pregunta estilo Microsoft Forms.',
                    'icon': 'fa-clipboard-question',
                    'url': reverse('evaluation_form_list'),
                    'cta': 'Crear evaluaciones',
                },
                {
                    'title': 'KPIs de evaluaciones',
                    'description': 'Panel ejecutivo para medir cobertura, completitud y actividad de respuestas por formulario.',
                    'icon': 'fa-chart-column',
                    'url': reverse('evaluation_form_kpi_dashboard'),
                    'cta': 'Ver panel KPI',
                },
                {
                    'title': 'Repositorio compartido',
                    'description': 'Centraliza documentos y material de trabajo para equipos interdisciplinarios.',
                    'icon': 'fa-folder-tree',
                },
                {
                    'title': 'Coordinacion de tareas',
                    'description': 'Da seguimiento a pendientes, acuerdos y responsables en una vista comun.',
                    'icon': 'fa-list-check',
                },
                {
                    'title': 'Comunicacion de equipo',
                    'description': 'Alinea novedades, hitos y bloqueos para mantener continuidad operativa.',
                    'icon': 'fa-comments',
                },
            ],
        },
    )


def _parse_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {'1', 'true', 'on', 'yes', 'si'}
    return default


def _collect_form_errors(form):
    errors = []
    for field_name, field_errors in form.errors.items():
        if field_name == '__all__':
            errors.extend(str(error) for error in field_errors)
            continue
        field_label = form.fields[field_name].label if field_name in form.fields else field_name
        for error in field_errors:
            errors.append(f'{field_label}: {error}')
    return errors


def _to_decimal(value, default='0'):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _format_decimal(value):
    return format(_to_decimal(value).quantize(Decimal('0.01')), 'f')


def _secciones_para_validacion(evaluation_form):
    return list(
        evaluation_form.sections.select_related('dimension').prefetch_related(
            Prefetch(
                'items',
                queryset=EvaluationSectionItem.objects.select_related('sub_dimension').prefetch_related('questions'),
            ),
            Prefetch(
                'questions',
                queryset=EvaluationQuestion.objects.filter(item__isnull=True),
                to_attr='preguntas_sin_item',
            ),
        )
    )


def _build_weighting_validation_errors(evaluation_form):
    """Regla 10: los pesos deben sumar 100% en cada nivel para poder publicar.

    Valida el peso que el motor aplica de verdad, leyendolo de las mismas
    funciones de agrupamiento que usa el calculo (_section_dimension_group y
    _item_subdimension_group). Antes validaba el peso escrito en la seccion y en
    el item mientras el calculo usaba el de la Dimension y la Sub-dimension: el
    constructor podia mostrar 70/30 y aceptar la publicacion mientras el sistema
    calculaba 50/50 (H14).
    """
    sections = _secciones_para_validacion(evaluation_form)
    if not sections:
        return ['Debes crear al menos una seccion para usar ponderaciones.']

    errors = []
    expected_total = Decimal('100')

    # Nivel seccion: una entrada por grupo, que es una Dimension de campaña
    # cuando la seccion esta ligada a una, o la seccion misma cuando no.
    grupos_seccion = {}
    for section in sections:
        clave, titulo, peso = _section_dimension_group(section)
        grupos_seccion.setdefault(clave, {'titulo': titulo, 'peso': peso, 'secciones': []})
        grupos_seccion[clave]['secciones'].append(section)

    section_total = sum((_to_decimal(grupo['peso']) for grupo in grupos_seccion.values()), Decimal('0'))
    if section_total != expected_total:
        errors.append(
            f'La suma de ponderacion de secciones debe ser 100% (actual: {_format_decimal(section_total)}%).'
        )

    for grupo in grupos_seccion.values():
        titulo_seccion = grupo['titulo']

        # Nivel item: una entrada por Sub-dimension, o por item cuando no la hay.
        grupos_item = {}
        for section in grupo['secciones']:
            for item in section.items.all():
                clave, titulo, peso = _item_subdimension_group(item)
                grupos_item.setdefault(clave, {'titulo': titulo, 'peso': peso, 'items': []})
                grupos_item[clave]['items'].append(item)

        if not grupos_item:
            errors.append(f'La seccion "{titulo_seccion}" debe tener al menos un item.')
            continue

        item_total = sum((_to_decimal(g['peso']) for g in grupos_item.values()), Decimal('0'))
        if item_total != expected_total:
            errors.append(
                f'La seccion "{titulo_seccion}" debe sumar 100% entre sus items '
                f'(actual: {_format_decimal(item_total)}%).'
            )

        for grupo_item in grupos_item.values():
            questions = [question for item in grupo_item['items'] for question in item.questions.all()]
            if not questions:
                errors.append(
                    f'El item "{grupo_item["titulo"]}" en la seccion "{titulo_seccion}" debe tener al menos una pregunta.'
                )
                continue

            question_total = sum((_to_decimal(question.weight_percentage) for question in questions), Decimal('0'))
            if question_total != expected_total:
                errors.append(
                    f'El item "{grupo_item["titulo"]}" en la seccion "{titulo_seccion}" debe sumar 100% entre sus preguntas '
                    f'(actual: {_format_decimal(question_total)}%).'
                )

    return errors


def _build_weighting_validation_warnings(evaluation_form):
    """Avisos que no bloquean la publicacion, pero que conviene ver antes.

    Regla 6: una pregunta marcada como puntuable pero sin una escala valida
    configurada queda fuera del calculo. El caso tipico es un CHOICE con
    opciones "Si / No" sin puntajes asignados, que hoy desaparecia del puntaje
    en silencio, sin error ni advertencia.
    """
    warnings = []
    sections = _secciones_para_validacion(evaluation_form)

    for section in sections:
        preguntas_sueltas = list(getattr(section, 'preguntas_sin_item', []))
        if preguntas_sueltas:
            warnings.append(
                f'La seccion "{section.title}" tiene {len(preguntas_sueltas)} pregunta(s) sin item. '
                'Se agrupan aparte y no ponderan dentro de la seccion.'
            )

        preguntas = [question for item in section.items.all() for question in item.questions.all()]
        for question in preguntas + preguntas_sueltas:
            question_payload = _build_question_preview_payload(question)
            if not question_payload.get('use_in_score'):
                continue
            _, max_scale = _escala_pregunta(question_payload)
            if max_scale is None:
                warnings.append(
                    f'La pregunta "{question.prompt[:60]}" esta marcada como puntuable pero no tiene una '
                    'escala valida configurada, asi que no entrara al calculo.'
                )

    return warnings


def _serialize_question_editor_state(question):
    settings = question.settings if isinstance(question.settings, dict) else {}
    scorable_types = {
        EvaluationQuestion.QuestionType.CHOICE,
        EvaluationQuestion.QuestionType.RATING,
        EvaluationQuestion.QuestionType.NPS,
        EvaluationQuestion.QuestionType.LIKERT,
    }
    option_labels = []
    likert_rows = []
    likert_columns = []

    for option in question.options.all():
        if option.kind == EvaluationQuestionOption.OptionKind.OPTION:
            option_labels.append(option.label)
        elif option.kind == EvaluationQuestionOption.OptionKind.ROW:
            likert_rows.append(option.label)
        elif option.kind == EvaluationQuestionOption.OptionKind.COLUMN:
            likert_columns.append(option.label)

    raw_allowed_types = settings.get('allowed_types') or []
    allowed_types = raw_allowed_types if isinstance(raw_allowed_types, list) else []
    raw_option_scores = settings.get('option_scores') if isinstance(settings.get('option_scores'), dict) else {}
    raw_likert_scores = (
        settings.get('likert_column_scores') if isinstance(settings.get('likert_column_scores'), dict) else {}
    )

    def _score_pairs_text(score_map):
        lines = []
        for label, score in score_map.items():
            lines.append(f'{label}|{score}')
        return '\n'.join(lines)

    return {
        'prompt': question.prompt,
        'weight_percentage': question.weight_percentage,
        'is_required': question.is_required,
        'options_text': '\n'.join(option_labels),
        'allow_multiple': bool(settings.get('allow_multiple')),
        'text_multiline': bool(settings.get('multiline')),
        'rating_shape': settings.get('shape') or EvaluationQuestionForm.RatingShape.STARS,
        'rating_max': settings.get('max_value') or 5,
        'likert_rows': '\n'.join(likert_rows),
        'likert_columns': '\n'.join(likert_columns),
        'file_types': ','.join(allowed_types),
        'file_max_files': settings.get('max_files') or 1,
        'use_in_score': (
            bool(settings.get('use_in_score'))
            if 'use_in_score' in settings
            else question.question_type in scorable_types
        ),
        'expected_value': settings.get('expected_value') if settings.get('expected_value') is not None else '',
        'choice_score_mode': settings.get('choice_score_mode') or EvaluationQuestionForm.ChoiceScoreMode.AVERAGE,
        'option_scores_text': _score_pairs_text(raw_option_scores),
        'likert_column_scores_text': _score_pairs_text(raw_likert_scores),
    }


def _serialize_section_item_editor_state(item):
    return {
        'title': item.title,
        'weight_percentage': item.weight_percentage,
    }


def _ensure_question_has_structure(question):
    if question.item_id and question.section_id:
        return question

    fields_to_update = []

    if question.section_id is None and question.item_id is None:
        fallback_section = (
            EvaluationSection.objects.filter(evaluation_form=question.evaluation_form)
            .order_by('sort_order', 'id')
            .first()
        )
        if fallback_section is None:
            fallback_section = EvaluationSection.objects.create(
                evaluation_form=question.evaluation_form,
                title='Seccion general',
                description='Seccion creada automaticamente para preguntas existentes.',
                weight_percentage=100,
                sort_order=0,
            )
        fallback_item = (
            EvaluationSectionItem.objects.filter(section=fallback_section)
            .order_by('sort_order', 'id')
            .first()
        )
        if fallback_item is None:
            fallback_item = EvaluationSectionItem.objects.create(
                section=fallback_section,
                title='Item general',
                description='Item creado automaticamente para preguntas existentes.',
                weight_percentage=100,
                sort_order=0,
            )
        question.section = fallback_section
        question.item = fallback_item
        fields_to_update.extend(['section', 'item'])

    if question.item_id and question.section_id is None:
        question.section = question.item.section
        fields_to_update.append('section')

    if question.item_id is None and question.section_id:
        fallback_item = (
            EvaluationSectionItem.objects.filter(section=question.section)
            .order_by('sort_order', 'id')
            .first()
        )
        if fallback_item is None:
            fallback_item = EvaluationSectionItem.objects.create(
                section=question.section,
                title='Item general',
                description='Item creado automaticamente para preguntas existentes.',
                weight_percentage=100,
                sort_order=0,
            )
        question.item = fallback_item
        fields_to_update.append('item')

    if fields_to_update:
        question.save(update_fields=[*fields_to_update, 'updated_at'])

    return question


def _ensure_evaluation_form_question_structure(evaluation_form):
    broken_questions = (
        EvaluationQuestion.objects.select_related('section', 'item__section')
        .filter(evaluation_form=evaluation_form)
        .filter(Q(section__isnull=True) | Q(item__isnull=True))
    )
    for question in broken_questions:
        _ensure_question_has_structure(question)


def _build_question_form_payload(question, payload):
    state = _serialize_question_editor_state(question)

    def _value(name):
        value = payload.get(name)
        return state[name] if value is None else value

    is_required = _parse_bool(payload.get('is_required'), default=state['is_required'])
    allow_multiple = _parse_bool(payload.get('allow_multiple'), default=state['allow_multiple'])
    text_multiline = _parse_bool(payload.get('text_multiline'), default=state['text_multiline'])
    use_in_score = _parse_bool(payload.get('use_in_score'), default=state['use_in_score'])

    return {
        'question_type': payload.get('question_type') or question.question_type,
        'prompt': str(_value('prompt') or ''),
        'weight_percentage': _value('weight_percentage'),
        'is_required': 'on' if is_required else '',
        'sort_order': question.sort_order,
        'options_text': str(_value('options_text') or ''),
        'allow_multiple': 'on' if allow_multiple else '',
        'text_multiline': 'on' if text_multiline else '',
        'rating_shape': _value('rating_shape'),
        'rating_max': _value('rating_max'),
        'likert_rows': str(_value('likert_rows') or ''),
        'likert_columns': str(_value('likert_columns') or ''),
        'file_types': str(_value('file_types') or ''),
        'file_max_files': _value('file_max_files'),
        'use_in_score': 'on' if use_in_score else '',
        'expected_value': _value('expected_value'),
        'choice_score_mode': _value('choice_score_mode'),
        'option_scores_text': str(_value('option_scores_text') or ''),
        'likert_column_scores_text': str(_value('likert_column_scores_text') or ''),
    }


def _parse_json_payload(request):
    try:
        return json.loads(request.body.decode('utf-8') or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _get_assignment_active_collaborators():
    return list(
        Colaborador.objects.vigentes()
        .exclude(nombre_completo='')
        .select_related('perfil_cargo__jefatura_colaborador')
        .only(
            'rut',
            'nombre_completo',
            'email',
            'cargo',
            'area',
            'seccion',
            'tipo_contrato',
            'rol_privado',
            'perfil_cargo_id',
            'perfil_cargo__depende_de',
            'perfil_cargo__jefatura_colaborador_id',
        )
        .order_by('nombre_completo')
    )


def _build_assignment_choice_map(colaboradores=None):
    colaboradores = colaboradores if colaboradores is not None else _get_assignment_active_collaborators()

    gerencias = set()
    secciones = set()
    cargos = set()
    personas = []

    for colaborador in colaboradores:
        gerencia = normalizar_gerencia_oficial(colaborador.area)
        seccion = normalizar_seccion_estandar(colaborador.seccion)
        cargo = (colaborador.cargo or '').strip()

        if gerencia:
            gerencias.add(gerencia)
        if seccion:
            secciones.add(seccion)
        if cargo:
            cargos.add(cargo)

        persona_label = colaborador.nombre_completo
        if cargo:
            persona_label = f'{persona_label} | {cargo}'
        personas.append((colaborador.rut, f'{persona_label} | {colaborador.rut}'))

    return {
        'gerencias': [(value, value) for value in sorted(gerencias)],
        'secciones': [(value, value) for value in sorted(secciones)],
        'cargos': [(value, value) for value in sorted(cargos)],
        'personas': personas,
    }


def _build_assignment_account_choices():
    choices = []
    users = AuthUser.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username', 'id')
    for user in users:
        full_name = str(user.get_full_name() or '').strip()
        email = str(getattr(user, 'email', '') or '').strip()
        username = str(user.username or '').strip()
        if full_name and email:
            label = f'{full_name} | {email} | {username}'
        elif full_name:
            label = f'{full_name} | {username}'
        elif email:
            label = f'{email} | {username}'
        else:
            label = username
        choices.append((str(user.id), label))
    return choices


def _clean_visibility_user_ids(raw_values):
    cleaned_values = []
    seen_values = set()
    for raw_value in raw_values or []:
        try:
            parsed = int(raw_value)
        except (TypeError, ValueError):
            continue
        if parsed <= 0 or parsed in seen_values:
            continue
        seen_values.add(parsed)
        cleaned_values.append(parsed)
    return cleaned_values


def _user_is_form_evaluator(user, evaluation_form, assignment_config=None, colaboradores=None):
    if not user.is_authenticated:
        return False
    if evaluation_form is None:
        return False

    if assignment_config is None:
        try:
            assignment_config = evaluation_form.assignment_config
        except EvaluationAssignmentConfig.DoesNotExist:
            assignment_config = None
    if assignment_config is None:
        return False

    evaluator_filters = assignment_config.evaluator_filters if isinstance(assignment_config.evaluator_filters, dict) else {}
    if not evaluator_filters:
        return False

    colaboradores = colaboradores if colaboradores is not None else _get_assignment_active_collaborators()
    evaluator_colaborador = _resolve_user_evaluator_colaborador(user, colaboradores)
    if evaluator_colaborador is None:
        return False
    return _matches_evaluator_filters(evaluator_colaborador, evaluator_filters)


def _user_can_access_evaluation_form(user, evaluation_form, assignment_config=None, colaboradores=None):
    if evaluation_form is None:
        return False
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True

    if assignment_config is None:
        try:
            assignment_config = evaluation_form.assignment_config
        except EvaluationAssignmentConfig.DoesNotExist:
            assignment_config = None
    if assignment_config is None:
        return True

    if not bool(getattr(assignment_config, 'restrict_visibility', False)):
        return True

    visible_user_ids = _clean_visibility_user_ids(getattr(assignment_config, 'visible_to_user_ids', []))
    if int(user.id or 0) in set(visible_user_ids):
        return True

    return _user_is_form_evaluator(
        user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=colaboradores,
    )


def _filter_evaluations_by_visibility(user, evaluations, colaboradores=None):
    return [
        evaluation
        for evaluation in list(evaluations or [])
        if _user_can_access_evaluation_form(user, evaluation, colaboradores=colaboradores)
    ]


def _evaluation_visibility_denied_response(request, *, as_json=False):
    message = (
        'No tienes permisos para ver este formulario. '
        'Solo puede acceder el evaluador, cuentas autorizadas o un superusuario.'
    )
    if as_json:
        return JsonResponse({'ok': False, 'errors': [message]}, status=403)
    messages.error(request, message)
    return redirect('evaluation_form_list')


def _is_planta_contract(contract_type):
    contract_normalized = normalizar_texto_match(contract_type)
    return contract_normalized in {'INDEFINIDO', 'PLANTA'} or 'PLANTA' in contract_normalized


def _is_obra_faena_contract(contract_type):
    contract_normalized = normalizar_texto_match(contract_type)
    return 'OBRA' in contract_normalized or 'FAENA' in contract_normalized


def _build_person_contract_type_map(colaboradores):
    contract_map = {}
    for colaborador in colaboradores:
        contract_map[colaborador.rut] = {
            'planta': _is_planta_contract(colaborador.tipo_contrato),
            'obra_faena': _is_obra_faena_contract(colaborador.tipo_contrato),
            'rol_privado': bool(colaborador.rol_privado),
        }
    return contract_map


def _matches_manual_common_filters(colaborador, filters):
    gerencias = set(filters.get('gerencias') or [])
    secciones = set(filters.get('secciones') or [])
    cargos = set(filters.get('cargos') or [])
    personas = set(filters.get('personas') or [])

    if personas and colaborador.rut not in personas:
        return False

    gerencia = normalizar_gerencia_oficial(colaborador.area)
    seccion = normalizar_seccion_estandar(colaborador.seccion)
    cargo = (colaborador.cargo or '').strip()

    if gerencias and gerencia not in gerencias:
        return False
    if secciones and seccion not in secciones:
        return False
    if cargos and cargo not in cargos:
        return False
    return True


def _matches_target_filters(colaborador, filters):
    return _matches_manual_common_filters(colaborador, filters)


def _matches_contract_type_filter(colaborador, filters):
    include_type_keys = ('include_planta', 'include_obra_faena', 'include_rol_privado')
    has_type_config = any(key in filters for key in include_type_keys)
    include_planta = bool(filters.get('include_planta')) if has_type_config else True
    include_obra_faena = bool(filters.get('include_obra_faena')) if has_type_config else True
    include_rol_privado = bool(filters.get('include_rol_privado')) if has_type_config else True

    if not any([include_planta, include_obra_faena, include_rol_privado]):
        return False

    if include_planta and _is_planta_contract(colaborador.tipo_contrato):
        return True
    if include_obra_faena and _is_obra_faena_contract(colaborador.tipo_contrato):
        return True
    if include_rol_privado and bool(colaborador.rol_privado):
        return True
    return False


def _matches_evaluator_filters(colaborador, filters):
    has_base_filter = any(
        bool(filters.get(key))
        for key in ('gerencias', 'secciones', 'cargos', 'personas')
    )
    if not has_base_filter:
        return False
    if not _matches_manual_common_filters(colaborador, filters):
        return False
    return _matches_contract_type_filter(colaborador, filters)


def _build_children_by_manager_map(colaboradores):
    cargo_index = {}
    for colaborador in colaboradores:
        cargo_key = normalizar_texto_match(colaborador.cargo)
        if not cargo_key:
            continue
        cargo_index.setdefault(cargo_key, []).append(colaborador.rut)

    children_by_manager = {}
    for colaborador in colaboradores:
        manager_rut = None
        profile = getattr(colaborador, 'perfil_cargo', None)

        if profile and profile.jefatura_colaborador_id and profile.jefatura_colaborador_id != colaborador.rut:
            manager_rut = profile.jefatura_colaborador_id
        elif profile and profile.depende_de:
            depende_key = normalizar_texto_match(profile.depende_de)
            candidates = [rut for rut in cargo_index.get(depende_key, []) if rut != colaborador.rut]
            if len(candidates) == 1:
                manager_rut = candidates[0]

        if manager_rut:
            children_by_manager.setdefault(manager_rut, set()).add(colaborador.rut)

    return children_by_manager


def _collect_hierarchy_direct_reports(evaluator_ruts, children_by_manager):
    evaluator_ruts = set(evaluator_ruts or [])
    if not evaluator_ruts:
        return set(), 0

    direct_reports = set()
    evaluators_with_team = 0

    for evaluator_rut in evaluator_ruts:
        child_ruts = children_by_manager.get(evaluator_rut, set())
        if child_ruts:
            evaluators_with_team += 1
        for child_rut in child_ruts:
            if child_rut in evaluator_ruts:
                continue
            direct_reports.add(child_rut)

    return direct_reports, evaluators_with_team


def _build_assignment_scope_summary(config, colaboradores=None):
    colaboradores = colaboradores if colaboradores is not None else _get_assignment_active_collaborators()

    target_filters = config.target_filters if isinstance(config.target_filters, dict) else {}
    evaluator_filters = config.evaluator_filters if isinstance(config.evaluator_filters, dict) else {}
    target_mode = str(target_filters.get('mode') or '').strip().lower()
    has_target_manual_values = any(
        bool(target_filters.get(key))
        for key in (
            'gerencias',
            'secciones',
            'cargos',
            'personas',
        )
    )
    if not target_mode:
        target_mode = 'manual_filters' if has_target_manual_values else 'hierarchy_auto'

    evaluator_people = [colaborador for colaborador in colaboradores if _matches_evaluator_filters(colaborador, evaluator_filters)]
    evaluator_ruts = {colaborador.rut for colaborador in evaluator_people}

    hierarchy_direct_report_ruts = set()
    evaluators_with_team = 0
    if target_mode == 'manual_filters':
        target_people = [
            colaborador
            for colaborador in colaboradores
            if _matches_target_filters(colaborador, target_filters)
            and _matches_contract_type_filter(colaborador, evaluator_filters)
        ]
    else:
        children_by_manager = _build_children_by_manager_map(colaboradores)
        hierarchy_direct_report_ruts, evaluators_with_team = _collect_hierarchy_direct_reports(
            evaluator_ruts, children_by_manager
        )
        target_people = [
            colaborador
            for colaborador in colaboradores
            if colaborador.rut in hierarchy_direct_report_ruts
            and _matches_contract_type_filter(colaborador, evaluator_filters)
        ]

    return {
        'target_count': len(target_people),
        'evaluator_count': len(evaluator_people),
        'target_people': target_people,
        'target_preview': target_people[:5],
        'evaluator_preview': evaluator_people[:5],
        'target_mode': target_mode,
        'is_hierarchy_auto_mode': target_mode != 'manual_filters',
        'hierarchy_direct_report_count': len(hierarchy_direct_report_ruts),
        'evaluators_with_team_count': evaluators_with_team,
        'evaluators_without_team_count': max(0, len(evaluator_people) - evaluators_with_team),
    }


def _build_question_preview_payload(question):
    settings = question.settings if isinstance(question.settings, dict) else {}
    scorable_types = {
        EvaluationQuestion.QuestionType.CHOICE,
        EvaluationQuestion.QuestionType.RATING,
        EvaluationQuestion.QuestionType.NPS,
        EvaluationQuestion.QuestionType.LIKERT,
    }
    options = list(question.options.all())

    choice_options = [option.label for option in options if option.kind == EvaluationQuestionOption.OptionKind.OPTION]
    likert_rows = [option.label for option in options if option.kind == EvaluationQuestionOption.OptionKind.ROW]
    likert_columns = [option.label for option in options if option.kind == EvaluationQuestionOption.OptionKind.COLUMN]

    allowed_types = settings.get('allowed_types') if isinstance(settings.get('allowed_types'), list) else []
    accept_value = ','.join(f'.{item.strip().lower()}' for item in allowed_types if str(item).strip())
    try:
        rating_max = int(settings.get('max_value') or 5)
    except (TypeError, ValueError):
        rating_max = 5
    option_scores = settings.get('option_scores') if isinstance(settings.get('option_scores'), dict) else {}
    likert_column_scores = (
        settings.get('likert_column_scores') if isinstance(settings.get('likert_column_scores'), dict) else {}
    )

    return {
        'question': question,
        'weight_percentage': question.weight_percentage,
        'allow_multiple': bool(settings.get('allow_multiple')),
        'text_multiline': bool(settings.get('multiline')),
        'rating_shape': settings.get('shape') or EvaluationQuestionForm.RatingShape.STARS,
        'rating_max': rating_max,
        # Regla 2: el 0 es una opcion seleccionable de la escala de calificacion.
        'rating_values': list(range(0, int(rating_max) + 1)),
        'choice_options': choice_options,
        'likert_rows': likert_rows,
        'likert_columns': likert_columns,
        'file_accept': accept_value,
        'file_max_files': settings.get('max_files') or 1,
        'use_in_score': (
            bool(settings.get('use_in_score'))
            if 'use_in_score' in settings
            else question.question_type in scorable_types
        ),
        'expected_value': settings.get('expected_value'),
        'choice_score_mode': settings.get('choice_score_mode') or EvaluationQuestionForm.ChoiceScoreMode.AVERAGE,
        'option_scores': option_scores,
        'likert_column_scores': likert_column_scores,
    }


def _build_assignment_visibility_detail(config):
    if config is None:
        return 'Visible para usuarios con acceso al modulo.'

    if not bool(getattr(config, 'restrict_visibility', False)):
        return 'Visible para usuarios con acceso al modulo.'

    visible_user_ids = _clean_visibility_user_ids(getattr(config, 'visible_to_user_ids', []))
    if not visible_user_ids:
        return 'Privado: sin usuarios asignados manualmente.'

    users_by_id = {
        user.id: user
        for user in AuthUser.objects.filter(id__in=visible_user_ids).only('id', 'first_name', 'last_name', 'username', 'email')
    }
    labels = []
    for user_id in visible_user_ids:
        user = users_by_id.get(user_id)
        if user is None:
            continue
        full_name = f'{(user.first_name or "").strip()} {(user.last_name or "").strip()}'.strip()
        labels.append(full_name or user.email or user.username or f'Usuario {user.id}')
    if not labels:
        return 'Privado: sin usuarios asignados manualmente.'
    return f'Privado: {", ".join(labels)}.'


def _build_evaluator_people_detail(scope_summary):
    evaluator_count = int(scope_summary.get('evaluator_count', 0) or 0)
    evaluator_preview = scope_summary.get('evaluator_preview') or []
    if evaluator_count <= 0:
        return 'Sin evaluadores configurados.'

    labels = []
    for collaborator in evaluator_preview:
        name = (getattr(collaborator, 'nombre_completo', '') or '').strip()
        if name:
            labels.append(name)

    if not labels:
        return f'Evaluadores configurados: {evaluator_count}.'

    if evaluator_count > len(labels):
        remaining = evaluator_count - len(labels)
        return f'Evaluadores: {", ".join(labels)} y {remaining} mas.'
    return f'Evaluadores: {", ".join(labels)}.'


def _normalize_assignment_area_name(value):
    normalized = normalizar_gerencia_oficial(value)
    return normalized or 'Sin gerencia'


def _normalize_assignment_section_name(value):
    normalized = normalizar_seccion_estandar(value)
    return normalized or 'Sin seccion'


def _build_evaluation_scope_filter_data(evaluations, assignment_colaboradores):
    scope_data = {}
    area_set = set()
    section_set = set()

    for evaluation in list(evaluations or []):
        try:
            assignment_config = evaluation.assignment_config
        except EvaluationAssignmentConfig.DoesNotExist:
            assignment_config = None

        scope_summary = None
        target_area_names = set()
        target_section_names = set()
        if assignment_config is not None:
            scope_summary = _build_assignment_scope_summary(assignment_config, assignment_colaboradores)
            target_people = scope_summary.get('target_people') or []
            target_area_names = {
                _normalize_assignment_area_name(getattr(colaborador, 'area', ''))
                for colaborador in target_people
            }
            target_section_names = {
                _normalize_assignment_section_name(getattr(colaborador, 'seccion', ''))
                for colaborador in target_people
            }
            area_set.update(target_area_names)
            section_set.update(target_section_names)

        scope_data[evaluation.id] = {
            'assignment_config': assignment_config,
            'scope_summary': scope_summary,
            'target_area_names': target_area_names,
            'target_section_names': target_section_names,
        }

    return {
        'scope_data': scope_data,
        'area_choices': sorted(area_set, key=normalizar_texto_match),
        'section_choices': sorted(section_set, key=normalizar_texto_match),
    }


def _filter_evaluations_by_scope(evaluations, scope_filter_data, *, area_filter='', section_filter=''):
    selected_area = (area_filter or '').strip()
    selected_section = (section_filter or '').strip()
    if not selected_area and not selected_section:
        return list(evaluations or [])

    filtered = []
    for evaluation in list(evaluations or []):
        evaluation_scope = (scope_filter_data or {}).get(evaluation.id) or {}
        target_area_names = evaluation_scope.get('target_area_names') or set()
        target_section_names = evaluation_scope.get('target_section_names') or set()
        matches_area = not selected_area or selected_area in target_area_names
        matches_section = not selected_section or selected_section in target_section_names
        if matches_area and matches_section:
            filtered.append(evaluation)
    return filtered


@login_required
@user_passes_test(_user_can_manage_evaluation_campaigns)
def evaluation_form_list(request):
    if request.method == 'POST':
        create_form = EvaluationCampaignForm(request.POST)
        if create_form.is_valid():
            campaign = create_form.save()
            messages.success(request, 'Campaña creada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        create_form = EvaluationCampaignForm()

    campaigns_qs = (
        EvaluationCampaign.objects.select_related('assignment_config')
        .annotate(evaluations_count=Count('evaluation_forms', distinct=True))
        .order_by('-created_at')
    )
    search_query = (request.GET.get('q') or '').strip()
    status_filter = (request.GET.get('status') or '').strip()

    if search_query:
        campaigns_qs = campaigns_qs.filter(
            Q(title__icontains=search_query) | Q(description__icontains=search_query)
        )
    if status_filter == 'active':
        campaigns_qs = campaigns_qs.filter(is_active=True)
    elif status_filter == 'inactive':
        campaigns_qs = campaigns_qs.filter(is_active=False)

    campaigns_total_count = campaigns_qs.count()
    paginator = Paginator(campaigns_qs, 9)
    campaigns_page = paginator.get_page(request.GET.get('page'))
    campaigns = list(campaigns_page.object_list)

    for campaign in campaigns:
        assignment_config = getattr(campaign, 'assignment_config', None)
        campaign.privacy_restricted = bool(getattr(assignment_config, 'restrict_visibility', False))
        campaign.privacy_detail = _build_assignment_visibility_detail(assignment_config)

    context = {
        'campaigns': campaigns,
        'campaigns_page': campaigns_page,
        'campaigns_total_count': campaigns_total_count,
        'create_form': create_form,
        'search_query': search_query,
        'status_filter': status_filter,
    }
    return render(request, 'core/evaluation_campaign_list.html', context)


@login_required
@user_passes_test(_user_can_manage_evaluation_campaigns)
def evaluation_campaign_detail(request, pk):
    campaign = get_object_or_404(EvaluationCampaign, pk=pk)
    dimensions = campaign.dimensions.all()

    if request.method == 'POST':
        create_form = EvaluationFormConfigForm(request.POST, prefix='evaluation')
        if create_form.is_valid():
            evaluation_form = create_form.save(commit=False)
            evaluation_form.created_by = request.user
            evaluation_form.campaign = campaign
            evaluation_form.save()
            messages.success(request, 'Evaluación creada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        create_form = EvaluationFormConfigForm(prefix='evaluation')

    evaluations_qs = (
        campaign.evaluation_forms.select_related('created_by', 'assignment_config')
        .prefetch_related('sections', 'questions')
        .order_by('-created_at')
    )
    search_query = (request.GET.get('q') or '').strip()
    publication_status = (request.GET.get('publication_status') or '').strip()
    selected_area = (request.GET.get('gerencia') or '').strip()
    selected_section = (request.GET.get('seccion') or '').strip()

    if search_query:
        evaluations_qs = evaluations_qs.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(intro_message__icontains=search_query)
        )
    if publication_status == 'published':
        evaluations_qs = evaluations_qs.filter(is_published=True)
    elif publication_status == 'draft':
        evaluations_qs = evaluations_qs.filter(is_published=False)

    assignment_colaboradores = _get_assignment_active_collaborators()
    evaluations = _filter_evaluations_by_visibility(
        request.user,
        list(evaluations_qs),
        colaboradores=assignment_colaboradores,
    )
    scope_filter_data = _build_evaluation_scope_filter_data(evaluations, assignment_colaboradores)
    evaluations = _filter_evaluations_by_scope(
        evaluations,
        scope_filter_data['scope_data'],
        area_filter=selected_area,
        section_filter=selected_section,
    )

    for evaluation in evaluations:
        evaluation_scope = scope_filter_data['scope_data'].get(evaluation.id) or {}
        assignment_config = evaluation_scope.get('assignment_config')
        scope_summary = evaluation_scope.get('scope_summary') or {}
        evaluation.privacy_restricted = bool(getattr(assignment_config, 'restrict_visibility', False))
        evaluation.privacy_detail = _build_assignment_visibility_detail(assignment_config)
        evaluation.evaluator_count = int(scope_summary.get('evaluator_count', 0) or 0)
        evaluation.evaluator_detail = _build_evaluator_people_detail(scope_summary)

    evaluations_total_count = len(evaluations)
    paginator = Paginator(evaluations, 9)
    evaluations_page = paginator.get_page(request.GET.get('page'))
    evaluations = list(evaluations_page.object_list)

    context = {
        'campaign': campaign,
        'evaluations': evaluations,
        'evaluations_page': evaluations_page,
        'evaluations_total_count': evaluations_total_count,
        'dimensions': dimensions,
        'create_form': create_form,
        'search_query': search_query,
        'publication_status': publication_status,
        'selected_area': selected_area,
        'selected_section': selected_section,
        'area_choices': scope_filter_data['area_choices'],
        'section_choices': scope_filter_data['section_choices'],
    }
    return render(request, 'core/evaluation_campaign_detail.html', context)

def evaluation_form_builder(request, pk):
    evaluation_form = get_object_or_404(EvaluationForm.objects.select_related('assignment_config', 'created_by'), pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None

    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request)

    _ensure_evaluation_form_question_structure(evaluation_form)

    if assignment_config is None:
        assignment_config = EvaluationAssignmentConfig.objects.create(evaluation_form=evaluation_form)

    assignment_choice_map = _build_assignment_choice_map(assignment_colaboradores)
    assignment_choice_map['accounts'] = _build_assignment_account_choices()
    assignment_config_panel_open = request.GET.get('panel') == 'assignment'

    if request.method == 'GET' and request.GET.get('export') == 'xlsx':
        structural_kpi = _build_evaluation_structural_kpis(evaluation_form)
        response_kpi_views = _build_response_kpi_views(evaluation_form, structural_kpi=structural_kpi)
        return _build_evaluation_form_kpi_xlsx_response(
            evaluation_form,
            structural_kpi,
            response_kpi_views,
            level=request.GET.get('kpi_level') or 'all',
        )

    section_form = EvaluationSectionForm(prefix='section', evaluation_form=evaluation_form)
    invalid_question_form = None
    invalid_question_item_id = None
    invalid_item_form = None
    invalid_item_section_id = None
    assignment_form = EvaluationAssignmentConfigForm(
        choice_map=assignment_choice_map,
        initial_config={
            'target_filters': assignment_config.target_filters,
            'evaluator_filters': assignment_config.evaluator_filters,
            'restrict_visibility': assignment_config.restrict_visibility,
            'visible_to_user_ids': assignment_config.visible_to_user_ids,
        },
    )

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'save_assignment_config':
            assignment_config_panel_open = True
            assignment_form = EvaluationAssignmentConfigForm(
                request.POST,
                choice_map=assignment_choice_map,
                initial_config={
                    'target_filters': assignment_config.target_filters,
                    'evaluator_filters': assignment_config.evaluator_filters,
                    'restrict_visibility': assignment_config.restrict_visibility,
                    'visible_to_user_ids': assignment_config.visible_to_user_ids,
                },
            )
            if assignment_form.is_valid():
                assignment_form.save(assignment_config)
                messages.success(request, 'Configuracion de alcance y evaluadores actualizada.')
                builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
                return redirect(f'{builder_url}?panel=assignment')

        elif action == 'create_section':
            section_form = EvaluationSectionForm(request.POST, prefix='section', evaluation_form=evaluation_form)
            if section_form.is_valid():
                section = section_form.save(commit=False)
                section.evaluation_form = evaluation_form
                if evaluation_form.use_weighting and section.dimension_id:
                    section.weight_percentage = section.dimension.weight_percentage
                elif not evaluation_form.use_weighting:
                    section.weight_percentage = 0
                section_sort_order_raw = request.POST.get(section_form.add_prefix('sort_order'))
                auto_append_sort_order = section_sort_order_raw is None or str(section_sort_order_raw).strip() == ''
                if auto_append_sort_order:
                    max_sort_order = (
                        EvaluationSection.objects.filter(evaluation_form=evaluation_form)
                        .aggregate(max_sort_order=Max('sort_order'))
                        .get('max_sort_order')
                    )
                    section.sort_order = (max_sort_order if max_sort_order is not None else -1) + 1
                section.save()
                messages.success(request, 'Seccion agregada.')
                builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
                return redirect(f'{builder_url}?open_section={section.id}')

        elif action == 'create_question':
            item_id = request.POST.get('item_id')
            section_item = get_object_or_404(
                EvaluationSectionItem.objects.select_related('section'),
                pk=item_id,
                section__evaluation_form=evaluation_form,
            )
            section = section_item.section
            question_prefix = f'question_{section_item.pk}'
            question_form = EvaluationQuestionForm(
                request.POST,
                prefix=question_prefix,
                evaluation_form=evaluation_form,
                section=section,
                item=section_item,
            )
            if question_form.is_valid():
                if not evaluation_form.use_weighting:
                    question = question_form.save(commit=False)
                    question.weight_percentage = 0
                    with transaction.atomic():
                        question.save()
                        question.options.all().delete()
                        question_form._save_options(question)
                else:
                    question_form.save()
                messages.success(request, 'Pregunta agregada.')
                builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
                return redirect(f'{builder_url}?open_section={section.id}')
            invalid_question_form = question_form
            invalid_question_item_id = section_item.pk

        elif action == 'create_item':
            section_id = request.POST.get('section_id')
            section = get_object_or_404(EvaluationSection, pk=section_id, evaluation_form=evaluation_form)
            item_prefix = 'global_item'
            item_form = EvaluationSectionItemForm(request.POST, prefix=item_prefix, section=section)
            if item_form.is_valid():
                section_item = item_form.save(commit=False)
                section_item.section = section
                if section_item.sub_dimension_id and not section.dimension_id:
                    section.dimension = section_item.sub_dimension.dimension
                    section.save(update_fields=['dimension'])
                if evaluation_form.use_weighting and section_item.sub_dimension_id:
                    section_item.weight_percentage = section_item.sub_dimension.weight_percentage
                elif not evaluation_form.use_weighting:
                    section_item.weight_percentage = 0
                item_sort_order_raw = request.POST.get(item_form.add_prefix('sort_order'))
                auto_append_sort_order = item_sort_order_raw is None or str(item_sort_order_raw).strip() == ''
                if auto_append_sort_order:
                    max_sort_order = (
                        EvaluationSectionItem.objects.filter(section=section)
                        .aggregate(max_sort_order=Max('sort_order'))
                        .get('max_sort_order')
                    )
                    section_item.sort_order = (max_sort_order if max_sort_order is not None else -1) + 1
                section_item.save()
                messages.success(request, 'Item agregado.')
                builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
                return redirect(f'{builder_url}?open_section={section.id}')
            invalid_item_form = item_form
            invalid_item_section_id = section.pk

        elif action == 'delete_section':
            section_id = request.POST.get('section_id')
            section = get_object_or_404(EvaluationSection, pk=section_id, evaluation_form=evaluation_form)
            with transaction.atomic():
                evaluation_form.questions.filter(Q(section=section) | Q(item__section=section)).delete()
                section.delete()
            messages.success(request, 'Seccion eliminada.')
            return redirect('evaluation_form_builder', pk=evaluation_form.pk)

        elif action == 'delete_item':
            item_id = request.POST.get('item_id')
            section_item = get_object_or_404(EvaluationSectionItem, pk=item_id, section__evaluation_form=evaluation_form)
            section_id = section_item.section_id
            with transaction.atomic():
                evaluation_form.questions.filter(item=section_item).delete()
                section_item.delete()
            messages.success(request, 'Item eliminado.')
            builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
            return redirect(f'{builder_url}?open_section={section_id}')

        elif action == 'duplicate_section':
            section_id = request.POST.get('section_id')
            source_section = get_object_or_404(
                EvaluationSection.objects.prefetch_related(
                    Prefetch(
                        'items',
                        queryset=EvaluationSectionItem.objects.prefetch_related(
                            Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                        ),
                    )
                ),
                pk=section_id,
                evaluation_form=evaluation_form,
            )
            with transaction.atomic():
                EvaluationSection.objects.filter(
                    evaluation_form=evaluation_form,
                    sort_order__gt=source_section.sort_order,
                ).update(sort_order=F('sort_order') + 1)

                duplicated_section = EvaluationSection.objects.create(
                    evaluation_form=evaluation_form,
                    title=f'{source_section.title} (copia)',
                    description=source_section.description,
                    dimension=source_section.dimension,
                    weight_percentage=source_section.weight_percentage,
                    sort_order=source_section.sort_order + 1,
                )

                for source_item in source_section.items.all():
                    duplicated_item = EvaluationSectionItem.objects.create(
                        section=duplicated_section,
                        title=source_item.title,
                        description=source_item.description,
                        sub_dimension=source_item.sub_dimension,
                        weight_percentage=source_item.weight_percentage,
                        sort_order=source_item.sort_order,
                    )
                    for source_question in source_item.questions.all():
                        duplicated_question = EvaluationQuestion.objects.create(
                            evaluation_form=evaluation_form,
                            section=duplicated_section,
                            item=duplicated_item,
                            prompt=source_question.prompt,
                            description=source_question.description,
                            weight_percentage=source_question.weight_percentage,
                            question_type=source_question.question_type,
                            is_required=source_question.is_required,
                            sort_order=source_question.sort_order,
                            settings=source_question.settings if isinstance(source_question.settings, dict) else {},
                        )
                        EvaluationQuestionOption.objects.bulk_create(
                            [
                                EvaluationQuestionOption(
                                    question=duplicated_question,
                                    kind=option.kind,
                                    label=option.label,
                                    sort_order=option.sort_order,
                                )
                                for option in source_question.options.all()
                            ]
                        )
            messages.success(request, 'Seccion duplicada.')
            builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
            return redirect(f'{builder_url}?open_section={duplicated_section.id}')

        elif action == 'duplicate_item':
            item_id = request.POST.get('item_id')
            source_item = get_object_or_404(
                EvaluationSectionItem.objects.select_related('section').prefetch_related(
                    Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                ),
                pk=item_id,
                section__evaluation_form=evaluation_form,
            )
            with transaction.atomic():
                EvaluationSectionItem.objects.filter(
                    section=source_item.section,
                    sort_order__gt=source_item.sort_order,
                ).update(sort_order=F('sort_order') + 1)

                duplicated_item = EvaluationSectionItem.objects.create(
                    section=source_item.section,
                    title=f'{source_item.title} (copia)',
                    description=source_item.description,
                    sub_dimension=source_item.sub_dimension,
                    weight_percentage=source_item.weight_percentage,
                    sort_order=source_item.sort_order + 1,
                )
                for source_question in source_item.questions.all():
                    duplicated_question = EvaluationQuestion.objects.create(
                        evaluation_form=evaluation_form,
                        section=source_item.section,
                        item=duplicated_item,
                        prompt=source_question.prompt,
                        description=source_question.description,
                        weight_percentage=source_question.weight_percentage,
                        question_type=source_question.question_type,
                        is_required=source_question.is_required,
                        sort_order=source_question.sort_order,
                        settings=source_question.settings if isinstance(source_question.settings, dict) else {},
                    )
                    EvaluationQuestionOption.objects.bulk_create(
                        [
                            EvaluationQuestionOption(
                                question=duplicated_question,
                                kind=option.kind,
                                label=option.label,
                                sort_order=option.sort_order,
                            )
                            for option in source_question.options.all()
                        ]
                    )
            messages.success(request, 'Item duplicado.')
            builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
            return redirect(f'{builder_url}?open_section={source_item.section_id}')

        elif action == 'delete_question':
            question_id = request.POST.get('question_id')
            question = get_object_or_404(EvaluationQuestion, pk=question_id, evaluation_form=evaluation_form)
            section_id = question.section_id
            question.delete()
            messages.success(request, 'Pregunta eliminada.')
            builder_url = reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk})
            return redirect(f'{builder_url}?open_section={section_id}')

    sections = list(
        evaluation_form.sections.prefetch_related(
            Prefetch(
                'items',
                queryset=EvaluationSectionItem.objects.prefetch_related(
                    Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                ),
            )
        )
    )
    unsectioned_questions = list(
        evaluation_form.questions.filter(Q(section__isnull=True) | Q(item__isnull=True)).prefetch_related('options').order_by('sort_order', 'id')
    )
    section_blocks = []
    for section in sections:
        item_prefix = f'item_{section.pk}'
        if invalid_item_form is not None and invalid_item_section_id == section.pk:
            section_item_form = invalid_item_form
        else:
            section_item_form = EvaluationSectionItemForm(prefix=item_prefix, section=section)
        item_rows = []
        for item in section.items.all():
            question_prefix = f'question_{item.pk}'
            if invalid_question_form is not None and invalid_question_item_id == item.pk:
                item_question_form = invalid_question_form
            else:
                item_question_form = EvaluationQuestionForm(
                    prefix=question_prefix,
                    evaluation_form=evaluation_form,
                    section=section,
                    item=item,
                )

            question_rows = []
            for question in item.questions.all():
                question_rows.append(
                    {
                        'question': question,
                        'editor': _serialize_question_editor_state(question),
                    }
                )

            item_rows.append(
                {
                    'item': item,
                    'editor': _serialize_section_item_editor_state(item),
                    'question_form': item_question_form,
                    'question_rows': question_rows,
                }
            )
        section_blocks.append(
            {
                'section': section,
                'item_form': section_item_form,
                'item_rows': item_rows,
            }
        )

    assignment_scope_summary = _build_assignment_scope_summary(assignment_config, assignment_colaboradores)
    weighting_errors = _build_weighting_validation_errors(evaluation_form) if evaluation_form.use_weighting else []
    weighting_warnings = _build_weighting_validation_warnings(evaluation_form)
    chart_data = _build_evaluation_form_results(evaluation_form)
    structural_kpi = _build_evaluation_structural_kpis(evaluation_form)
    response_kpi_views = _build_response_kpi_views(evaluation_form, structural_kpi=structural_kpi)
    campaign_dimensions = []
    campaign_weights = {'dimensions': {}, 'sub_dimensions': {}}
    if evaluation_form.campaign_id:
        campaign_dimensions = list(
            evaluation_form.campaign.dimensions.prefetch_related('sub_dimensions').order_by('id')
        )
        for dimension in campaign_dimensions:
            campaign_weights['dimensions'][str(dimension.id)] = _format_decimal(dimension.weight_percentage)
            for sub_dimension in dimension.sub_dimensions.all():
                campaign_weights['sub_dimensions'][str(sub_dimension.id)] = _format_decimal(sub_dimension.weight_percentage)

    # Formulario global de items (para el Speed Dial)
    global_item_form = EvaluationSectionItemForm(
        prefix='global_item',
        section=sections[0] if sections else None,
    )

    return render(
        request,
        'core/evaluation_form_builder.html',
        {
            'evaluation_form_obj': evaluation_form,
            'section_form': section_form,
            'global_item_form': global_item_form,
            'campaign_dimensions': campaign_dimensions,
            'campaign_weights_json': json.dumps(campaign_weights),
            'section_blocks': section_blocks,
            'unsectioned_questions': unsectioned_questions,
            'assignment_form': assignment_form,
            'assignment_scope_summary': assignment_scope_summary,
            'assignment_config_panel_open': assignment_config_panel_open,
            'chart_data': chart_data,
            'chart_data_json': json.dumps(chart_data, ensure_ascii=False),
            'structural_kpi': structural_kpi,
            'response_kpi_views': response_kpi_views,
            'assignment_person_type_map_json': json.dumps(
                _build_person_contract_type_map(assignment_colaboradores), ensure_ascii=False
            ),
            'autosave_form_url': reverse('evaluation_form_autosave', kwargs={'pk': evaluation_form.pk}),
            'autosave_section_url': reverse('evaluation_section_autosave', kwargs={'pk': evaluation_form.pk, 'section_id': 0}),
            'autosave_item_url': reverse('evaluation_section_item_autosave', kwargs={'pk': evaluation_form.pk, 'item_id': 0}),
            'autosave_question_url': reverse('evaluation_question_autosave', kwargs={'pk': evaluation_form.pk, 'question_id': 0}),
            'duplicate_question_url': reverse('evaluation_question_duplicate', kwargs={'pk': evaluation_form.pk, 'question_id': 0}),
            'create_question_ajax_url': reverse('evaluation_question_create_ajax', kwargs={'pk': evaluation_form.pk, 'item_id': 0}),
            'create_question_section_ajax_url': reverse('evaluation_question_create_section_ajax', kwargs={'pk': evaluation_form.pk, 'section_id': 0}),
            'reorder_url': reverse('evaluation_form_reorder', kwargs={'pk': evaluation_form.pk}),
            'preview_url': reverse('evaluation_form_preview', kwargs={'pk': evaluation_form.pk}),
            'weighting_errors': weighting_errors,
            'weighting_warnings': weighting_warnings,
        },
    )


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_form_preview(request, pk):
    evaluation_form = get_object_or_404(EvaluationForm.objects.select_related('assignment_config', 'created_by'), pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request)

    _ensure_evaluation_form_question_structure(evaluation_form)

    if request.method == 'POST':
        messages.success(request, 'Vista previa enviada. Este modo no guarda respuestas aun.')
        return redirect('evaluation_form_preview', pk=evaluation_form.pk)

    sections = list(
        evaluation_form.sections.prefetch_related(
            Prefetch(
                'items',
                queryset=EvaluationSectionItem.objects.prefetch_related(
                    Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                ),
            )
        )
    )

    preview_sections = []
    for section in sections:
        item_blocks = []
        for item in section.items.all():
            item_blocks.append(
                {
                    'item': item,
                    'questions': [_build_question_preview_payload(question) for question in item.questions.all()],
                }
            )
        preview_sections.append(
            {
                'section': section,
                'item_blocks': item_blocks,
            }
        )

    unsectioned_questions = list(
        evaluation_form.questions.filter(Q(section__isnull=True) | Q(item__isnull=True)).prefetch_related('options').order_by('sort_order', 'id')
    )
    preview_unsectioned_questions = [_build_question_preview_payload(question) for question in unsectioned_questions]

    return render(
        request,
        'core/evaluation_form_preview.html',
        {
            'evaluation_form_obj': evaluation_form,
            'preview_sections': preview_sections,
            'preview_unsectioned_questions': preview_unsectioned_questions,
            'builder_url': reverse('evaluation_form_builder', kwargs={'pk': evaluation_form.pk}),
            'nps_values': list(range(11)),
        },
    )


@login_required
def evaluation_pending_target_queue(request, rut):
    pending_tasks = _build_pending_evaluation_tasks_for_user(request.user)
    pending_summary = _build_pending_evaluation_summary(pending_tasks)
    tasks_by_target_rut = pending_summary.get('by_target_rut') or {}

    target_colaborador = (
        Colaborador.objects.vigentes().filter(rut__in=rut_variantes(rut))
        .only('rut', 'nombre_completo')
        .order_by('nombre_completo')
        .first()
    )
    if target_colaborador is None:
        messages.error(request, 'No encontramos a la persona asociada a la evaluacion pendiente.')
        return redirect('intranet_organization')

    target_entry = tasks_by_target_rut.get(target_colaborador.rut)
    if target_entry is None:
        messages.info(request, 'No tienes evaluaciones pendientes para esta persona.')
        return redirect('intranet_organization')

    pending_count = target_entry.get('pending_count', 0)

    context = {
        **_build_intranet_base_context(
            request,
            active_url_name='intranet_organization',
            pending_evaluation_summary=pending_summary,
        ),
        'target_entry': target_entry,
    }
    return render(request, 'core/evaluation_pending_target_queue.html', context)


@login_required
def evaluation_pending_task_detail(request, form_id, rut):
    target_colaborador = get_object_or_404(
        Colaborador.objects.vigentes().only(
            'rut', 'nombre_completo', 'cargo', 'area', 'seccion', 'tipo_contrato'
        ),
        rut__in=rut_variantes(rut),
    )

    pending_tasks = _build_pending_evaluation_tasks_for_user(request.user)
    pending_summary = _build_pending_evaluation_summary(pending_tasks)

    selected_task = None
    for task in pending_tasks:
        if task['evaluation_form_id'] == form_id and task['target_rut'] == target_colaborador.rut:
            selected_task = task
            break

    if selected_task is None:
        messages.info(request, 'Esta evaluacion ya fue completada o no esta asignada para tu usuario.')
        return redirect('intranet_organization')

    evaluation_form = get_object_or_404(EvaluationForm, pk=form_id, is_published=True)
    if request.method == 'POST':
        sections_for_save = list(
            evaluation_form.sections.prefetch_related(
                Prefetch(
                    'items',
                    queryset=EvaluationSectionItem.objects.prefetch_related(
                        Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                    ),
                )
            )
        )
        questions_for_save = []
        for section in sections_for_save:
            for item in section.items.all():
                questions_for_save.extend(_build_question_preview_payload(question) for question in item.questions.all())
        unsectioned_questions_for_save = list(
            evaluation_form.questions.filter(Q(section__isnull=True) | Q(item__isnull=True)).prefetch_related('options').order_by('sort_order', 'id')
        )
        questions_for_save.extend(
            _build_question_preview_payload(question) for question in unsectioned_questions_for_save
        )

        answers_payload = _collect_submission_payload(request, questions_for_save)

        # Regla 22: la obligatoriedad se valida en el servidor. El atributo
        # required del navegador era la unica barrera, y ademas faltaba en los
        # campos de fecha y de ranking, asi que se guardaba lo que llegara (H15).
        preguntas_obligatorias_sin_responder = [
            question_payload['question']
            for question_payload in questions_for_save
            if question_payload['question'].is_required
            and not _has_meaningful_answer(answers_payload.get(f'q_{question_payload["question"].id}'))
        ]
        if preguntas_obligatorias_sin_responder:
            for question in preguntas_obligatorias_sin_responder:
                messages.error(request, f'Falta responder la pregunta obligatoria: "{question.prompt[:80]}".')
        else:
            EvaluationTaskSubmission.objects.update_or_create(
                evaluation_form=evaluation_form,
                evaluator_user=request.user,
                evaluated_colaborador=target_colaborador,
                defaults={'answers_payload': answers_payload},
            )
            messages.success(request, f'Evaluacion registrada para {target_colaborador.nombre_completo}.')
            return redirect('intranet_organization')

    sections = list(
        evaluation_form.sections.prefetch_related(
            Prefetch(
                'items',
                queryset=EvaluationSectionItem.objects.prefetch_related(
                    Prefetch('questions', queryset=EvaluationQuestion.objects.prefetch_related('options'))
                ),
            )
        )
    )
    preview_sections = []
    for section in sections:
        item_blocks = []
        for item in section.items.all():
            item_blocks.append(
                {
                    'item': item,
                    'questions': [_build_question_preview_payload(question) for question in item.questions.all()],
                }
            )
        preview_sections.append(
            {
                'section': section,
                'item_blocks': item_blocks,
            }
        )

    unsectioned_questions = list(
        evaluation_form.questions.filter(Q(section__isnull=True) | Q(item__isnull=True)).prefetch_related('options').order_by('sort_order', 'id')
    )
    preview_unsectioned_questions = [_build_question_preview_payload(question) for question in unsectioned_questions]

    context = {
        **_build_intranet_base_context(
            request,
            active_url_name='intranet_organization',
            pending_evaluation_summary=pending_summary,
        ),
        'evaluation_form_obj': evaluation_form,
        'target_colaborador': target_colaborador,
        'preview_sections': preview_sections,
        'preview_unsectioned_questions': preview_unsectioned_questions,
        'nps_values': list(range(11)),
        'queue_url': reverse('evaluation_pending_target_queue', kwargs={'rut': target_colaborador.rut}),
    }
    return render(request, 'core/evaluation_task_detail.html', context)


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_form_autosave(request, pk):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    payload = _parse_json_payload(request)
    if payload is None:
        return JsonResponse({'ok': False, 'errors': ['Payload JSON invalido.']}, status=400)

    form_data = {
        'title': payload.get('title', evaluation_form.title),
        'description': payload.get('description', evaluation_form.description),
        'intro_message': payload.get('intro_message', evaluation_form.intro_message),
        'use_weighting': 'on'
        if _parse_bool(payload.get('use_weighting'), default=evaluation_form.use_weighting)
        else '',
        'is_published': 'on'
        if _parse_bool(payload.get('is_published'), default=evaluation_form.is_published)
        else '',
    }

    form = EvaluationFormConfigForm(form_data, instance=evaluation_form)
    if not form.is_valid():
        return JsonResponse({'ok': False, 'errors': _collect_form_errors(form)}, status=400)

    use_weighting = bool(form.cleaned_data.get('use_weighting'))
    is_published = bool(form.cleaned_data.get('is_published'))
    if use_weighting and is_published:
        weighting_errors = _build_weighting_validation_errors(evaluation_form)
        if weighting_errors:
            return JsonResponse({'ok': False, 'errors': weighting_errors}, status=400)

    form.save()
    return JsonResponse(
        {
            'ok': True,
            'weighting_errors': _build_weighting_validation_errors(evaluation_form) if use_weighting else [],
            'weighting_warnings': _build_weighting_validation_warnings(evaluation_form),
        }
    )


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_section_autosave(request, pk, section_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    section = get_object_or_404(EvaluationSection, pk=section_id, evaluation_form=evaluation_form)
    payload = _parse_json_payload(request)
    if payload is None:
        return JsonResponse({'ok': False, 'errors': ['Payload JSON invalido.']}, status=400)

    form_data = {
        'title': payload.get('title', section.title),
        'description': payload.get('description', section.description),
        'dimension': payload.get('dimension', section.dimension_id) or '',
        'weight_percentage': (
            payload.get('weight_percentage', section.weight_percentage)
            if evaluation_form.use_weighting
            else 0
        ),
        'sort_order': section.sort_order,
    }

    form = EvaluationSectionForm(form_data, instance=section, evaluation_form=evaluation_form)
    if not form.is_valid():
        return JsonResponse({'ok': False, 'errors': _collect_form_errors(form)}, status=400)

    section = form.save(commit=False)
    if evaluation_form.use_weighting and section.dimension_id:
        section.weight_percentage = section.dimension.weight_percentage
    elif not evaluation_form.use_weighting:
        section.weight_percentage = 0
    section.save()
    return JsonResponse(
        {
            'ok': True,
            'section': {'id': section.pk, 'weight_percentage': _format_decimal(section.weight_percentage)},
            'weighting_errors': _build_weighting_validation_errors(evaluation_form) if evaluation_form.use_weighting else [],
            'weighting_warnings': _build_weighting_validation_warnings(evaluation_form),
        }
    )


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_section_item_autosave(request, pk, item_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    section_item = get_object_or_404(EvaluationSectionItem, pk=item_id, section__evaluation_form=evaluation_form)
    payload = _parse_json_payload(request)
    if payload is None:
        return JsonResponse({'ok': False, 'errors': ['Payload JSON invalido.']}, status=400)

    form_data = {
        'title': payload.get('title', section_item.title),
        'sub_dimension': payload.get('sub_dimension', section_item.sub_dimension_id) or '',
        'weight_percentage': (
            payload.get('weight_percentage', section_item.weight_percentage)
            if evaluation_form.use_weighting
            else 0
        ),
        'sort_order': section_item.sort_order,
    }

    form = EvaluationSectionItemForm(form_data, instance=section_item, section=section_item.section)
    if not form.is_valid():
        return JsonResponse({'ok': False, 'errors': _collect_form_errors(form)}, status=400)

    section_item = form.save(commit=False)
    if evaluation_form.use_weighting and section_item.sub_dimension_id:
        section_item.weight_percentage = section_item.sub_dimension.weight_percentage
    elif not evaluation_form.use_weighting:
        section_item.weight_percentage = 0
    section_item.save()
    return JsonResponse(
        {
            'ok': True,
            'item': {'id': section_item.pk, 'weight_percentage': _format_decimal(section_item.weight_percentage)},
            'weighting_errors': _build_weighting_validation_errors(evaluation_form) if evaluation_form.use_weighting else [],
            'weighting_warnings': _build_weighting_validation_warnings(evaluation_form),
        }
    )


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_question_autosave(request, pk, question_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    question = get_object_or_404(
        EvaluationQuestion.objects.prefetch_related('options'),
        pk=question_id,
        evaluation_form=evaluation_form,
    )
    question = _ensure_question_has_structure(question)
    payload = _parse_json_payload(request)
    if payload is None:
        return JsonResponse({'ok': False, 'errors': ['Payload JSON invalido.']}, status=400)

    if question.section_id is None:
        return JsonResponse({'ok': False, 'errors': ['La pregunta no pertenece a una seccion.']}, status=400)
    if question.item_id is None:
        return JsonResponse({'ok': False, 'errors': ['La pregunta no pertenece a un item.']}, status=400)

    target_item = question.item
    raw_item_id = payload.get('item_id')
    if raw_item_id is not None and str(raw_item_id).strip() != '':
        try:
            requested_item_id = int(raw_item_id)
        except (TypeError, ValueError):
            return JsonResponse({'ok': False, 'errors': ['Item invalido para la pregunta.']}, status=400)
        target_item = get_object_or_404(
            EvaluationSectionItem.objects.select_related('section'),
            pk=requested_item_id,
            section__evaluation_form=evaluation_form,
        )

    form_data = _build_question_form_payload(question, payload)
    form = EvaluationQuestionForm(
        form_data,
        instance=question,
        evaluation_form=evaluation_form,
        section=target_item.section,
        item=target_item,
    )
    if not form.is_valid():
        return JsonResponse({'ok': False, 'errors': _collect_form_errors(form)}, status=400)

    updated_question = form.save()
    if not evaluation_form.use_weighting and updated_question.weight_percentage != 0:
        updated_question.weight_percentage = 0
        updated_question.save(update_fields=['weight_percentage', 'updated_at'])
    return JsonResponse(
        {
            'ok': True,
            'question': {
                'id': updated_question.pk,
                'prompt': updated_question.prompt,
                'weight_percentage': _format_decimal(updated_question.weight_percentage),
                'is_required': updated_question.is_required,
            },
            'weighting_errors': _build_weighting_validation_errors(evaluation_form) if evaluation_form.use_weighting else [],
            'weighting_warnings': _build_weighting_validation_warnings(evaluation_form),
        }
    )


@group_required(*COLLABORATIVE_TOOLS_GROUPS)

@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_question_create_ajax(request, pk, item_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
        
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)

    item = get_object_or_404(
        EvaluationSectionItem.objects.select_related('section'),
        pk=item_id,
        section__evaluation_form=evaluation_form,
    )

    with transaction.atomic():
        max_sort_order = EvaluationQuestion.objects.filter(item=item).aggregate(max_sort_order=Max('sort_order')).get('max_sort_order')
        new_sort_order = (max_sort_order if max_sort_order is not None else -1) + 1

        new_question = EvaluationQuestion.objects.create(
            evaluation_form=evaluation_form,
            section=item.section,
            item=item,
            prompt='Nueva pregunta',
            question_type='RATING',
            is_required=True,
            weight_percentage=0,
            sort_order=new_sort_order,
        )

    # Render template snippet
    from django.template.loader import render_to_string
    question_row = {
        'question': new_question,
        'editor': _serialize_question_editor_state(new_question),
    }
    
    html = render_to_string('core/includes/_evaluation_form_question_card.html', {'question_row': question_row})
    return JsonResponse({'ok': True, 'question_id': new_question.pk, 'html': html})

def evaluation_question_duplicate(request, pk, question_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    question = get_object_or_404(
        EvaluationQuestion.objects.prefetch_related('options'),
        pk=question_id,
        evaluation_form=evaluation_form,
    )

    with transaction.atomic():
        EvaluationQuestion.objects.filter(
            evaluation_form=evaluation_form,
            item=question.item,
            sort_order__gt=question.sort_order,
        ).update(sort_order=F('sort_order') + 1)

        duplicated_question = EvaluationQuestion.objects.create(
            evaluation_form=evaluation_form,
            section=question.section,
            item=question.item,
            prompt=f'{question.prompt} (copia)',
            description='',
            weight_percentage=question.weight_percentage,
            question_type=question.question_type,
            is_required=question.is_required,
            sort_order=question.sort_order + 1,
            settings=question.settings if isinstance(question.settings, dict) else {},
        )

        EvaluationQuestionOption.objects.bulk_create(
            [
                EvaluationQuestionOption(
                    question=duplicated_question,
                    kind=option.kind,
                    label=option.label,
                    sort_order=option.sort_order,
                )
                for option in question.options.all()
            ]
        )

    return JsonResponse({'ok': True, 'duplicated_question_id': duplicated_question.pk})


@group_required(*COLLABORATIVE_TOOLS_GROUPS)
def evaluation_form_reorder(request, pk):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)
    payload = _parse_json_payload(request)
    if payload is None:
        return JsonResponse({'ok': False, 'errors': ['Payload JSON invalido.']}, status=400)

    raw_section_ids = payload.get('sections', [])
    raw_items_map = payload.get('items', {})
    raw_questions_map = payload.get('questions', {})

    if (
        not isinstance(raw_section_ids, list)
        or not isinstance(raw_items_map, dict)
        or not isinstance(raw_questions_map, dict)
    ):
        return JsonResponse({'ok': False, 'errors': ['Formato de reordenamiento invalido.']}, status=400)

    try:
        section_ids = [int(section_id) for section_id in raw_section_ids]
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'errors': ['Secciones invalidas.']}, status=400)

    valid_sections = {
        section.id: section
        for section in EvaluationSection.objects.filter(evaluation_form=evaluation_form, id__in=section_ids)
    }
    if len(valid_sections) != len(section_ids):
        return JsonResponse({'ok': False, 'errors': ['Se detectaron secciones inexistentes.']}, status=400)

    item_map = {}
    item_ids = []
    try:
        for raw_section_id, raw_item_ids in raw_items_map.items():
            section_id = int(raw_section_id)
            if section_id not in valid_sections:
                return JsonResponse({'ok': False, 'errors': ['Se detecto una seccion no valida.']}, status=400)
            if not isinstance(raw_item_ids, list):
                return JsonResponse({'ok': False, 'errors': ['Formato de items invalido.']}, status=400)
            parsed_item_ids = [int(item_id) for item_id in raw_item_ids]
            item_map[section_id] = parsed_item_ids
            item_ids.extend(parsed_item_ids)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'errors': ['IDs de items invalidos.']}, status=400)

    if len(item_ids) != len(set(item_ids)):
        return JsonResponse({'ok': False, 'errors': ['Un item se repite en el reordenamiento.']}, status=400)

    valid_items = {
        item.id: item
        for item in EvaluationSectionItem.objects.filter(section__evaluation_form=evaluation_form, id__in=item_ids)
    }
    if len(valid_items) != len(item_ids):
        return JsonResponse({'ok': False, 'errors': ['Se detectaron items inexistentes.']}, status=400)

    question_map = {}
    question_ids = []
    try:
        for raw_item_id, raw_question_ids in raw_questions_map.items():
            item_id = int(raw_item_id)
            if item_id not in valid_items:
                return JsonResponse({'ok': False, 'errors': ['Se detecto un item no valido.']}, status=400)
            if not isinstance(raw_question_ids, list):
                return JsonResponse({'ok': False, 'errors': ['Formato de preguntas invalido.']}, status=400)
            parsed_question_ids = [int(question_id) for question_id in raw_question_ids]
            question_map[item_id] = parsed_question_ids
            question_ids.extend(parsed_question_ids)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'errors': ['IDs de preguntas invalidos.']}, status=400)

    if len(question_ids) != len(set(question_ids)):
        return JsonResponse({'ok': False, 'errors': ['Una pregunta se repite en el reordenamiento.']}, status=400)

    valid_questions = {
        question.id: question
        for question in EvaluationQuestion.objects.filter(evaluation_form=evaluation_form, id__in=question_ids)
    }
    if len(valid_questions) != len(question_ids):
        return JsonResponse({'ok': False, 'errors': ['Se detectaron preguntas inexistentes.']}, status=400)

    with transaction.atomic():
        for index, section_id in enumerate(section_ids):
            EvaluationSection.objects.filter(id=section_id, evaluation_form=evaluation_form).update(sort_order=index)

        items_to_update = []
        for section_id, ordered_item_ids in item_map.items():
            for index, item_id in enumerate(ordered_item_ids):
                section_item = valid_items[item_id]
                has_changes = False
                if section_item.section_id != section_id:
                    section_item.section_id = section_id
                    has_changes = True
                if section_item.sort_order != index:
                    section_item.sort_order = index
                    has_changes = True
                if has_changes:
                    items_to_update.append(section_item)

        if items_to_update:
            EvaluationSectionItem.objects.bulk_update(items_to_update, ['section', 'sort_order'])

        questions_to_update = []
        for item_id, ordered_question_ids in question_map.items():
            section_item = valid_items[item_id]
            for index, question_id in enumerate(ordered_question_ids):
                question = valid_questions[question_id]
                has_changes = False
                if question.item_id != item_id:
                    question.item_id = item_id
                    has_changes = True
                if question.section_id != section_item.section_id:
                    question.section_id = section_item.section_id
                    has_changes = True
                if question.sort_order != index:
                    question.sort_order = index
                    has_changes = True
                if has_changes:
                    questions_to_update.append(question)

        if questions_to_update:
            EvaluationQuestion.objects.bulk_update(questions_to_update, ['section', 'item', 'sort_order'])

    return JsonResponse({'ok': True})


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_manager(request):
    context = {
        'manager_cards': [
            {
                'eyebrow': 'Inicio',
                'title': 'Portada y bienvenida',
                'description': 'Ajusta el nombre de la intranet, mensaje principal y estado visible en la home.',
                'url': reverse('intranet_home_manager'),
                'icon': 'fa-house',
                'cta': 'Abrir mantenedor',
            },
            {
                'eyebrow': 'Noticias',
                'title': 'Comunicados y carrusel',
                'description': 'Publica noticias, destacados y controla lo que se muestra en el carrusel principal.',
                'url': reverse('intranet_news_manager'),
                'icon': 'fa-newspaper',
                'cta': 'Gestionar noticias',
            },
            {
                'eyebrow': 'Minuta',
                'title': 'Minutas diarias',
                'description': 'Carga y ordena minutas por fecha para mantener seguimiento diario dentro de la intranet.',
                'url': reverse('intranet_minutes_manager'),
                'icon': 'fa-clipboard-list',
                'cta': 'Gestionar minutas',
            },
            {
                'eyebrow': 'Organizacion',
                'title': 'Nuestra organizacion',
                'description': 'Administra las fuentes de datos que alimentan directorio, gerencias, secciones y organigrama.',
                'url': reverse('intranet_organization_manager'),
                'icon': 'fa-sitemap',
                'cta': 'Ver mantenedor',
            },
            {
                'eyebrow': 'Beneficios',
                'title': 'Beneficios y enlaces',
                'description': 'Mantiene convenios, formularios, politicas y accesos utiles para colaboradores.',
                'url': reverse('intranet_benefits_manager'),
                'icon': 'fa-gift',
                'cta': 'Gestionar beneficios',
            },
        ],
    }
    return render(request, 'core/intranet_manager.html', context)


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_home_manager(request):
    config = IntranetConfig.objects.order_by('id').first() or IntranetConfig()

    if request.method == 'POST':
        form = IntranetConfigForm(request.POST, request.FILES, instance=config if config.pk else None)
        if form.is_valid():
            form.save()
            messages.success(request, 'La configuracion principal de la intranet fue actualizada.')
            return redirect('intranet_home_manager')
    else:
        form = IntranetConfigForm(instance=config if config.pk else None)

    return render(
        request,
        'core/intranet_home_manager.html',
        {
            'config_form': form,
            'latest_news': _get_home_carousel_announcements(limit=3),
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_news_manager(request):
    announcements = (
        IntranetAnnouncement.objects.prefetch_related('album_images')
        .annotate(submissions_count=Count('evaluation_submissions'))
        .all()[:50]
    )
    return render(
        request,
        'core/intranet_news_manager.html',
        {
            'announcements': announcements,
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_minutes_manager(request):
    return render(
        request,
        'core/intranet_minutes_manager.html',
        {
            'minutes': IntranetMinute.objects.all()[:30],
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def download_minuta_template(request):
    """Genera y descarga la plantilla Excel (.xlsx) estructurada de la Minuta del Casino."""
    from core.services.minuta_excel import generate_minuta_template

    output_buffer = generate_minuta_template()
    response = HttpResponse(
        output_buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="Plantilla_Minuta_Casino.xlsx"'
    return response


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_minutes_upload_excel(request):
    """Procesa la carga masiva de la Minuta del Casino mediante archivo Excel."""
    from core.services.minuta_excel import import_minuta_excel

    if request.method == 'POST' and request.FILES.get('excel_file'):
        excel_file = request.FILES['excel_file']
        try:
            count, msgs = import_minuta_excel(excel_file)
            advertencias = [m for m in msgs if m.startswith('Advertencia')]
            if count > 0:
                messages.success(request, f"¡Éxito! Se cargaron/actualizaron {count} días de minuta correctamente.")
                for advertencia in advertencias:
                    messages.warning(request, advertencia)
            else:
                messages.warning(request, f"No se importó ninguna minuta: {', '.join(msgs)}")
        except Exception as e:
            messages.error(request, f"Error al procesar el archivo Excel: {str(e)}")

    return redirect('intranet_minutes_manager')


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_organization_manager(request):
    return render(
        request,
        'core/intranet_organization_manager.html',
        {
            'directory_groups': _build_organization_directory(),
            'org_area_summary': _build_org_area_summary(),
            'organization_links': [
                {
                    'label': 'Mantenedor de dotacion',
                    'url': reverse('dotacion_mantenedor'),
                    'description': 'Actualiza colaboradores, correos, telefonos, areas y tipo de contrato.',
                    'icon': 'fa-address-book',
                },
                {
                    'label': 'Perfiles y organigrama',
                    'url': reverse('dotacion_perfiles'),
                    'description': 'Gestiona gerencias, secciones, cargos y jefaturas que alimentan la estructura organizacional.',
                    'icon': 'fa-sitemap',
                },
            ],
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_benefits_manager(request):
    return render(
        request,
        'core/intranet_benefits_manager.html',
        {
            'resources': IntranetResource.objects.all()[:30],
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_create(request):
    if request.method == 'POST':
        form = IntranetAnnouncementForm(request.POST, request.FILES)
        if form.is_valid():
            announcement = form.save(commit=False)
            if announcement.is_published and not announcement.published_at:
                announcement.published_at = timezone.now()
            announcement.save()
            form.save_gallery_images(announcement)
            if request.POST.get('notificar_audiencia') == '1' and announcement.is_published:
                from core.audience_utils import notificar_audiencia_comunicado
                notifs = notificar_audiencia_comunicado(announcement, emisor=request.user)
                if notifs:
                    messages.success(request, f'Comunicado creado y se emitieron {notifs} notificaciones a la audiencia objetivo.')
                else:
                    messages.success(request, 'Comunicado creado correctamente.')
            else:
                messages.success(request, 'Comunicado creado correctamente.')
            return redirect('intranet_news_manager')
    else:
        form = IntranetAnnouncementForm(initial={'is_published': True, 'published_at': timezone.localtime().strftime('%Y-%m-%dT%H:%M')})

    return render(
        request,
        'core/intranet_announcement_form.html',
        {
            'form': form,
            'titulo': 'Nuevo comunicado',
            'subtitulo': 'Crea noticias, comunicados o destacados visibles en la home y en el carrusel.',
            'volver_url': reverse('intranet_news_manager'),
            'guardar_label': 'Crear comunicado',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_edit(request, pk):
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)

    if request.method == 'POST':
        form = IntranetAnnouncementForm(request.POST, request.FILES, instance=announcement)
        if form.is_valid():
            announcement = form.save(commit=False)
            if announcement.is_published and not announcement.published_at:
                announcement.published_at = timezone.now()
            announcement.save()
            form.save_gallery_images(announcement)
            if request.POST.get('notificar_audiencia') == '1' and announcement.is_published:
                from core.audience_utils import notificar_audiencia_comunicado
                notifs = notificar_audiencia_comunicado(announcement, emisor=request.user)
                if notifs:
                    messages.success(request, f'Comunicado actualizado y se emitieron {notifs} notificaciones a la audiencia objetivo.')
                else:
                    messages.success(request, 'Comunicado actualizado correctamente.')
            else:
                messages.success(request, 'Comunicado actualizado correctamente.')
            return redirect('intranet_news_manager')
    else:
        form = IntranetAnnouncementForm(instance=announcement)

    return render(
        request,
        'core/intranet_announcement_form.html',
        {
            'form': form,
            'titulo': 'Editar comunicado',
            'subtitulo': announcement.title,
            'volver_url': reverse('intranet_news_manager'),
            'guardar_label': 'Guardar cambios',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_delete(request, pk):
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)
    if request.method == 'POST':
        announcement.delete()
        messages.success(request, 'Comunicado eliminado correctamente.')
    return redirect('intranet_news_manager')


def intranet_announcement_evaluate(request, pk):
    """
    Permite responder la evaluación o encuesta vinculada directamente a una actividad/comunicado.
    Soporta modalidad pública (sin login) y privada (requiere autenticación, 1 respuesta por usuario).
    """
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)

    from core.audience_utils import user_can_view_announcement
    if not user_can_view_announcement(request.user, announcement):
        messages.error(request, 'No tienes permisos para visualizar esta actividad ni responder su evaluación.')
        return redirect('intranet_home')

    if not announcement.evaluation_enabled or not announcement.evaluation_questions:
        messages.info(request, 'Esta noticia no cuenta con una evaluación habilitada.')
        return redirect('intranet_news')

    if not announcement.is_evaluation_open:
        messages.warning(request, 'El período de participación para esta evaluación ha finalizado.')
        return redirect('intranet_news')

    # Modalidad Privada: Requiere login
    if not announcement.evaluation_is_public:
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={request.path}")

        from core.models import IntranetAnnouncementEvaluationSubmission
        existing = IntranetAnnouncementEvaluationSubmission.objects.filter(
            announcement=announcement,
            user=request.user,
        ).first()
        if existing:
            return render(
                request,
                'core/intranet_announcement_evaluate_done.html',
                {
                    'announcement': announcement,
                    'submission': existing,
                    'already_submitted': True,
                },
            )

    questions = announcement.evaluation_questions or []

    if request.method == 'POST':
        answers_payload = {}
        faltantes = []

        for q in questions:
            q_id = q.get('id')
            q_prompt = q.get('prompt', '')
            is_req = q.get('is_required', False)

            val = request.POST.get(q_id)
            if val is not None:
                val = val.strip()
            answers_payload[q_id] = val

            if is_req and not val:
                faltantes.append(q_prompt)

        if faltantes:
            for prompt in faltantes:
                messages.error(request, f'Falta responder la pregunta obligatoria: "{prompt[:70]}".')
        else:
            from core.audience_utils import _get_linked_colaborador_for_user
            colaborador = _get_linked_colaborador_for_user(request.user) if request.user.is_authenticated else None
            is_public = announcement.evaluation_is_public and not request.user.is_authenticated
            ip_address = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or request.META.get('REMOTE_ADDR')

            from core.models import IntranetAnnouncementEvaluationSubmission
            submission = IntranetAnnouncementEvaluationSubmission.objects.create(
                announcement=announcement,
                user=request.user if request.user.is_authenticated else None,
                colaborador=colaborador,
                is_public=is_public,
                ip_address=ip_address,
                answers_payload=answers_payload,
            )
            return render(
                request,
                'core/intranet_announcement_evaluate_done.html',
                {
                    'announcement': announcement,
                    'submission': submission,
                    'just_completed': True,
                },
            )

    return render(
        request,
        'core/intranet_announcement_evaluate.html',
        {
            'announcement': announcement,
            'questions': questions,
            'star_range': [1, 2, 3, 4, 5],
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_evaluation_results(request, pk):
    """
    Dashboard ejecutivo de métricas y respuestas para la evaluación de una actividad.
    Calcula los resultados directamente sobre las preguntas propias de la noticia.
    """
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)

    if not announcement.evaluation_questions:
        messages.warning(request, 'Esta noticia no tiene preguntas de evaluación configuradas.')
        return redirect('intranet_news_manager')

    submissions = (
        announcement.evaluation_submissions
        .select_related('user', 'colaborador')
        .order_by('-completed_at')
    )
    total_respuestas = submissions.count()
    respuestas_publicas = submissions.filter(is_public=True).count()
    respuestas_colaboradores = total_respuestas - respuestas_publicas

    questions = announcement.evaluation_questions or []
    questions_analysis = []
    global_ratings = []

    for q in questions:
        q_id = q.get('id')
        q_prompt = q.get('prompt')
        q_type = q.get('type')
        q_options = q.get('options') or []

        type_display_map = {
            'RATING': 'Calificación (1 a 5)',
            'CHOICE': 'Selección Múltiple',
            'YES_NO': 'Sí / No',
            'TEXT': 'Pregunta Abierta',
        }

        q_data = {
            'id': q_id,
            'prompt': q_prompt,
            'question_type': q_type,
            'type_display': type_display_map.get(q_type, q_type),
            'total_answers': 0,
            'avg_score': None,
            'opciones': [],
            'text_answers': [],
            'distribution': [],
        }

        raw_answers = []
        for sub in submissions:
            val = (sub.answers_payload or {}).get(q_id)
            if val is not None and str(val).strip() != '':
                raw_answers.append({
                    'value': str(val).strip(),
                    'user': sub.user.username if sub.user else 'Público / Anónimo',
                    'colaborador': sub.colaborador.nombre_completo if sub.colaborador else None,
                    'completed_at': sub.completed_at,
                    'is_public': sub.is_public,
                })

        q_data['total_answers'] = len(raw_answers)

        if q_type == 'RATING':
            num_vals = []
            distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
            for item in raw_answers:
                try:
                    score = int(float(item['value']))
                    if 1 <= score <= 5:
                        num_vals.append(score)
                        distribution[score] += 1
                except (ValueError, TypeError):
                    pass

            if num_vals:
                avg = sum(num_vals) / len(num_vals)
                q_data['avg_score'] = round(avg, 1)
                global_ratings.append(avg)

            total_validos = len(num_vals)
            q_data['distribution'] = [
                {
                    'stars': s,
                    'count': distribution[s],
                    'pct': round((distribution[s] / total_validos * 100), 1) if total_validos else 0
                }
                for s in range(5, 0, -1)
            ]

        elif q_type in ['CHOICE', 'YES_NO']:
            counts = {opt: 0 for opt in q_options}
            for item in raw_answers:
                v = item['value']
                counts[v] = counts.get(v, 0) + 1

            total_votos = sum(counts.values())
            max_votos = max(counts.values()) if counts else 0
            opciones_resumen = []
            for label, count in counts.items():
                pct = round((count / total_votos * 100), 1) if total_votos else 0
                opciones_resumen.append({
                    'label': label,
                    'count': count,
                    'pct': pct,
                    'is_dominant': (count == max_votos and count > 0),
                })
            q_data['opciones'] = opciones_resumen

        elif q_type == 'TEXT':
            for item in raw_answers:
                q_data['text_answers'].append({
                    'text': item['value'],
                    'autor': item['colaborador'] or item['user'],
                    'fecha': item['completed_at'],
                    'is_public': item['is_public'],
                })

        questions_analysis.append(q_data)

    promedio_satisfaccion = round(sum(global_ratings) / len(global_ratings), 1) if global_ratings else None

    # Respuestas recientes para la tabla (primeras 50)
    tabla_respuestas = []
    for sub in submissions[:50]:
        respuestas_formateadas = []
        for q in questions:
            q_id = q.get('id')
            val = (sub.answers_payload or {}).get(q_id, '')
            respuestas_formateadas.append({
                'prompt': q.get('prompt'),
                'respuesta': str(val) if val else '-',
            })
        tabla_respuestas.append({
            'submission': sub,
            'respuestas': respuestas_formateadas,
        })

    return render(
        request,
        'core/intranet_announcement_evaluation_results.html',
        {
            'announcement': announcement,
            'total_respuestas': total_respuestas,
            'respuestas_publicas': respuestas_publicas,
            'respuestas_colaboradores': respuestas_colaboradores,
            'promedio_satisfaccion': promedio_satisfaccion,
            'questions_analysis': questions_analysis,
            'tabla_respuestas': tabla_respuestas,
            'volver_url': reverse('intranet_news_manager'),
            'exportar_excel_url': reverse('intranet_announcement_evaluation_export_excel', kwargs={'pk': announcement.pk}),
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_evaluation_export_excel(request, pk):
    """Descarga todas las respuestas de evaluación de una noticia en formato Excel."""
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)
    from core.excel_actividad import exportar_respuestas_actividad_excel
    return exportar_respuestas_actividad_excel(announcement)

@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_announcement_notify_audience(request, pk):
    """
    Despacha manualmente una notificación a todos los usuarios de la audiencia objetivo.
    """
    announcement = get_object_or_404(IntranetAnnouncement, pk=pk)
    if not announcement.is_published:
        messages.warning(request, 'No se puede notificar un comunicado que se encuentra en borrador. Publícalo primero.')
        return redirect('intranet_news_manager')

    from core.audience_utils import notificar_audiencia_comunicado
    enviadas = notificar_audiencia_comunicado(announcement, emisor=request.user)
    if enviadas > 0:
        messages.success(request, f'Se han emitido {enviadas} notificaciones a los colaboradores de la audiencia objetivo.')
    else:
        messages.info(request, 'La audiencia ya cuenta con notificaciones activas recientes o no se encontraron usuarios válidos.')
    return redirect('intranet_news_manager')



@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_minute_create(request):
    if request.method == 'POST':
        form = IntranetMinuteForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Minuta creada correctamente.')
            return redirect('intranet_minutes_manager')
    else:
        form = IntranetMinuteForm(initial={'meeting_date': timezone.localdate(), 'is_published': True})

    return render(
        request,
        'core/intranet_item_form.html',
        {
            'form': form,
            'titulo': 'Nueva minuta',
            'subtitulo': 'Publica la minuta del dia con resumen, detalle y estado visible dentro de la intranet.',
            'volver_url': reverse('intranet_minutes_manager'),
            'guardar_label': 'Crear minuta',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_minute_edit(request, pk):
    minute = get_object_or_404(IntranetMinute, pk=pk)

    if request.method == 'POST':
        form = IntranetMinuteForm(request.POST, instance=minute)
        if form.is_valid():
            form.save()
            messages.success(request, 'Minuta actualizada correctamente.')
            return redirect('intranet_minutes_manager')
    else:
        form = IntranetMinuteForm(instance=minute)

    return render(
        request,
        'core/intranet_item_form.html',
        {
            'form': form,
            'titulo': 'Editar minuta',
            'subtitulo': minute.title,
            'volver_url': reverse('intranet_minutes_manager'),
            'guardar_label': 'Guardar cambios',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_minute_delete(request, pk):
    minute = get_object_or_404(IntranetMinute, pk=pk)
    if request.method == 'POST':
        minute.delete()
        messages.success(request, 'Minuta eliminada correctamente.')
    return redirect('intranet_minutes_manager')


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_resource_create(request):
    if request.method == 'POST':
        form = IntranetResourceForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Recurso creado correctamente.')
            return redirect('intranet_benefits_manager')
    else:
        form = IntranetResourceForm(initial={'is_published': True, 'icon': 'fa-link'})

    return render(
        request,
        'core/intranet_item_form.html',
        {
            'form': form,
            'titulo': 'Nuevo recurso',
            'subtitulo': 'Agrega politicas, beneficios, formularios o enlaces utiles.',
            'volver_url': reverse('intranet_benefits_manager'),
            'guardar_label': 'Crear recurso',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_resource_edit(request, pk):
    resource = get_object_or_404(IntranetResource, pk=pk)

    if request.method == 'POST':
        form = IntranetResourceForm(request.POST, instance=resource)
        if form.is_valid():
            form.save()
            messages.success(request, 'Recurso actualizado correctamente.')
            return redirect('intranet_benefits_manager')
    else:
        form = IntranetResourceForm(instance=resource)

    return render(
        request,
        'core/intranet_item_form.html',
        {
            'form': form,
            'titulo': 'Editar recurso',
            'subtitulo': resource.title,
            'volver_url': reverse('intranet_benefits_manager'),
            'guardar_label': 'Guardar cambios',
        },
    )


@group_required(*CONTENT_EDITOR_GROUPS)
def intranet_resource_delete(request, pk):
    resource = get_object_or_404(IntranetResource, pk=pk)
    if request.method == 'POST':
        resource.delete()
        messages.success(request, 'Recurso eliminado correctamente.')
    return redirect('intranet_benefits_manager')


from django.contrib.auth.decorators import user_passes_test





@user_passes_test(lambda u: u.is_superuser)
def evaluation_form_delete_responses(request, pk):
    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    if request.method == 'POST':
        count, _ = EvaluationTaskSubmission.objects.filter(evaluation_form=evaluation_form).delete()
        messages.success(request, f'Se eliminaron {count} respuestas del formulario: {evaluation_form.title}')
    return redirect('evaluation_form_list')

def test_download_dashboard_report(request):
    from django.http import HttpResponse
    return HttpResponse("This is a mock report download.")

@login_required
def update_biometric_profile(request):
    """
    Vista para actualizar el Perfil Biométrico desde la Minuta (Formulario Completo o Rápido).
    """
    if request.method == 'POST':
        profile = getattr(request.user, 'biometric_profile', None)
        is_quick = request.POST.get('form_type') == 'quick'
        
        if is_quick and profile:
            form = BiometricProfileQuickUpdateForm(request.POST, instance=profile)
            if form.is_valid():
                form.save()
                messages.success(request, '¡Peso actualizado exitosamente!')
            else:
                messages.error(request, 'Error al actualizar peso. Verifica el formato.')
        else:
            form = BiometricProfileForm(request.POST, instance=profile)
            if form.is_valid():
                new_profile = form.save(commit=False)
                new_profile.user = request.user
                new_profile.save()
                messages.success(request, 'Perfil de salud guardado con éxito.')
            else:
                messages.error(request, 'Error al guardar perfil. Revisa los datos.')
                
    return redirect('intranet_minutes')

@login_required
def cerrar_todas_las_sesiones(request):
    if not request.user.is_superuser:
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("Solo superusuarios pueden ejecutar esta acción.")

    if request.method == 'POST':
        from django.contrib.sessions.models import Session
        import logging
        logger = logging.getLogger(__name__)

        try:
            # Excluir la sesión actual para no desloguear al SU
            current_session_key = request.session.session_key
            deleted_count, _ = Session.objects.exclude(session_key=current_session_key).delete()
            logger.info(f"El superusuario {request.user.username} cerró {deleted_count} sesiones activas.")
            messages.success(request, f"Se han cerrado {deleted_count} sesiones activas correctamente.")
        except Exception as e:
            logger.error(f"Error cerrando sesiones: {e}")
            messages.error(request, "Ocurrió un error al intentar cerrar las sesiones.")
            
    return redirect('configuracion_auditoria')

@login_required
def evaluation_dimension_create(request, campaign_id):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para configurar dimensiones.')
        return redirect('evaluation_form_list')

    campaign = get_object_or_404(EvaluationCampaign, id=campaign_id)
    if request.method == 'POST':
        form = EvaluationDimensionForm(request.POST)
        if form.is_valid():
            dimension = form.save(commit=False)
            dimension.campaign = campaign
            dimension.save()
            messages.success(request, 'Dimensión creada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        form = EvaluationDimensionForm()

    return render(request, 'core/evaluation_dimension_form.html', {
        'form': form,
        'title': 'Nueva Dimensión',
        'subtitle': f'Campaña: {campaign.title}',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign.id}/'
    })

@login_required
def evaluation_dimension_update(request, pk):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para editar dimensiones.')
        return redirect('evaluation_form_list')

    dimension = get_object_or_404(EvaluationDimension, id=pk)
    campaign = dimension.campaign
    if request.method == 'POST':
        form = EvaluationDimensionForm(request.POST, instance=dimension)
        if form.is_valid():
            form.save()
            messages.success(request, 'Dimensión actualizada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        form = EvaluationDimensionForm(instance=dimension)

    return render(request, 'core/evaluation_dimension_form.html', {
        'form': form,
        'title': 'Editar Dimensión',
        'subtitle': f'Campaña: {campaign.title}',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign.id}/'
    })

@login_required
def evaluation_dimension_delete(request, pk):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para eliminar dimensiones.')
        return redirect('evaluation_form_list')

    dimension = get_object_or_404(EvaluationDimension, id=pk)
    campaign_id = dimension.campaign.id
    if request.method == 'POST':
        dimension.delete()
        messages.success(request, 'Dimensión eliminada correctamente.')
        return redirect('evaluation_campaign_detail', pk=campaign_id)
    
    return render(request, 'core/evaluation_dimension_form.html', {
        'is_delete': True,
        'title': 'Eliminar Dimensión',
        'subtitle': f'¿Estás seguro que deseas eliminar la dimensión "{dimension.name}"?',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign_id}/'
    })

@login_required
def evaluation_subdimension_create(request, dimension_id):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para configurar sub-dimensiones.')
        return redirect('evaluation_form_list')

    dimension = get_object_or_404(EvaluationDimension, id=dimension_id)
    campaign = dimension.campaign
    if request.method == 'POST':
        form = EvaluationSubDimensionForm(request.POST)
        if form.is_valid():
            sub = form.save(commit=False)
            sub.dimension = dimension
            sub.save()
            messages.success(request, 'Sub-dimensión creada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        form = EvaluationSubDimensionForm()

    return render(request, 'core/evaluation_dimension_form.html', {
        'form': form,
        'title': 'Nueva Sub-dimensión',
        'subtitle': f'Dimensión: {dimension.name}',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign.id}/'
    })

@login_required
def evaluation_subdimension_update(request, pk):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para editar sub-dimensiones.')
        return redirect('evaluation_form_list')

    sub = get_object_or_404(EvaluationSubDimension, id=pk)
    campaign = sub.dimension.campaign
    if request.method == 'POST':
        form = EvaluationSubDimensionForm(request.POST, instance=sub)
        if form.is_valid():
            form.save()
            messages.success(request, 'Sub-dimensión actualizada correctamente.')
            return redirect('evaluation_campaign_detail', pk=campaign.id)
    else:
        form = EvaluationSubDimensionForm(instance=sub)

    return render(request, 'core/evaluation_dimension_form.html', {
        'form': form,
        'title': 'Editar Sub-dimensión',
        'subtitle': f'Dimensión: {sub.dimension.name}',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign.id}/'
    })

@login_required
def evaluation_subdimension_delete(request, pk):
    if not _user_can_manage_evaluation_campaigns(request.user):
        messages.error(request, 'No tienes permisos para eliminar sub-dimensiones.')
        return redirect('evaluation_form_list')

    sub = get_object_or_404(EvaluationSubDimension, id=pk)
    campaign_id = sub.dimension.campaign.id
    if request.method == 'POST':
        sub.delete()
        messages.success(request, 'Sub-dimensión eliminada correctamente.')
        return redirect('evaluation_campaign_detail', pk=campaign_id)
    
    return render(request, 'core/evaluation_dimension_form.html', {
        'is_delete': True,
        'title': 'Eliminar Sub-dimensión',
        'subtitle': f'¿Estás seguro que deseas eliminar la sub-dimensión "{sub.name}"?',
        'cancel_url': f'/gdo/evaluaciones/campana/{campaign_id}/'
    })


@login_required
def evaluator_my_evaluations(request):
    submissions = EvaluationTaskSubmission.objects.filter(
        evaluator_user=request.user
    ).select_related('evaluation_form', 'evaluation_form__campaign', 'evaluated_colaborador').order_by('-completed_at')

    pending_tasks = _build_pending_evaluation_tasks_for_user(request.user)
    pending_evaluation_summary = _build_pending_evaluation_summary(pending_tasks)

    context = {
        **_build_intranet_base_context(request, active_url_name='evaluator_my_evaluations'),
        'submissions': submissions,
        'pending_evaluation_summary': pending_evaluation_summary,
    }
    return render(request, 'core/evaluator_my_evaluations.html', context)


@login_required
def evaluator_export_pdf(request, submission_id):
    from core.pdf_evaluacion import generate_pdf_report
    from django.http import HttpResponse, Http404

    submission = get_object_or_404(EvaluationTaskSubmission.objects.select_related('evaluation_form'), pk=submission_id)
    if submission.evaluator_user != request.user:
        if not _user_can_access_evaluation_form(request.user, submission.evaluation_form):
            raise Http404("No tienes permiso para ver esta evaluación.")
    try:
        pdf_bytes = generate_pdf_report(submission)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        filename = f'Evaluacion_{submission.evaluated_colaborador.rut}.pdf'
        response['Content-Disposition'] = f'inline; filename="{filename}"'
        return response
    except Exception as e:
        import traceback
        traceback.print_exc()
        return HttpResponse(f'Error al generar PDF: {str(e)}', status=500)


@login_required
def evaluator_export_excel(request, submission_id):
    from core.excel_evaluacion import generate_excel_report
    from django.http import HttpResponse, Http404

    submission = get_object_or_404(EvaluationTaskSubmission.objects.select_related('evaluation_form'), pk=submission_id)
    if submission.evaluator_user != request.user:
        if not _user_can_access_evaluation_form(request.user, submission.evaluation_form):
            raise Http404("No tienes permiso para ver esta evaluación.")
    try:
        excel_bytes = generate_excel_report(submission)
        response = HttpResponse(excel_bytes, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        filename = f'Evaluacion_{submission.evaluated_colaborador.rut}.xlsx'
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
    except Exception as e:
        import traceback
        traceback.print_exc()
        return HttpResponse(f'Error al generar Excel: {str(e)}', status=500)


@login_required
def evaluator_submission_kpi_dashboard(request, submission_id):
    submission = get_object_or_404(EvaluationTaskSubmission, pk=submission_id, evaluator_user=request.user)
    selected_evaluation = submission.evaluation_form
    campaign = selected_evaluation.campaign

    submissions = EvaluationTaskSubmission.objects.filter(pk=submission_id)

    selected_structural_kpi = _build_evaluation_structural_kpis(selected_evaluation, submissions=list(submissions.only('answers_payload', 'evaluation_form_id')))
    selected_kpi = _build_response_kpi_views(
        selected_evaluation,
        structural_kpi=selected_structural_kpi,
        submissions=list(submissions.select_related('evaluated_colaborador', 'evaluator_user').only('id', 'completed_at', 'answers_payload', 'evaluation_form_id', 'evaluated_colaborador__rut', 'evaluated_colaborador__nombre_completo', 'evaluator_user_id'))
    )

    # H12: antes se reutilizaba la plantilla del tablero completo pasando el
    # contexto con nombres que esa plantilla no lee ('kpi' y 'structural_kpi' en
    # vez de 'selected_kpi', 'selected_structural_kpi' y 'company_overview'), y
    # se renderizaba sin tarjetas ni graficos. El tablero de empresa ademas no
    # tiene sentido para un solo envio, asi que usa plantilla propia.
    individual = selected_kpi.get('individual') or {}
    filas_persona = individual.get('rows') or []
    persona = filas_persona[0] if filas_persona else None
    person_key = persona['person_key'] if persona else None

    return render(
        request,
        'core/evaluator_submission_kpi.html',
        {
            'campaign': campaign,
            'selected_evaluation': selected_evaluation,
            'submission': submission,
            'persona': persona,
            'secciones': (individual.get('section_rows_by_person') or {}).get(person_key) or [],
            'items': (individual.get('item_rows_by_person') or {}).get(person_key) or [],
            'preguntas': (individual.get('question_rows_by_person') or {}).get(person_key) or [],
        },
    )


@login_required
@user_passes_test(lambda u: u.groups.filter(name__in=GDO_ADMINISTRATIVE_TOOLS_GROUPS).exists() or u.is_superuser)
def evaluation_form_kpi_dashboard(request, pk=None):
    campaign_id = request.GET.get('campaign_id')
    campaign = None
    if campaign_id:
        try:
            campaign = EvaluationCampaign.objects.filter(pk=campaign_id).first()
        except (TypeError, ValueError):
            campaign = None

    if campaign:
        evaluations_qs = campaign.evaluation_forms.select_related('created_by', 'assignment_config').prefetch_related('sections', 'questions')
    else:
        evaluations_qs = EvaluationForm.objects.select_related('created_by', 'assignment_config').prefetch_related('sections', 'questions')

    publication_status = request.GET.get('publication_status')
    if publication_status == 'published':
        evaluations_qs = evaluations_qs.filter(is_published=True)
    elif publication_status == 'draft':
        evaluations_qs = evaluations_qs.filter(is_published=False)

    assignment_colaboradores = _get_assignment_active_collaborators()
    evaluations = _filter_evaluations_by_visibility(request.user, list(evaluations_qs), colaboradores=assignment_colaboradores)

    kpi_by_form = _build_evaluation_form_kpi_snapshots(evaluations)
    for evaluation in evaluations:
        evaluation.kpi_snapshot = kpi_by_form.get(evaluation.id, _get_default_kpi_snapshot())

    if request.GET.get('export') == 'xlsx':
        from core.excel_campana import generate_campaign_kpi_excel

        return generate_campaign_kpi_excel(
            evaluations,
            campaign=campaign,
            generado_por=request.user.get_full_name() or request.user.username,
        )

    selected_form_id = pk or request.GET.get('form_id') or request.GET.get('pk')
    selected_evaluation = None
    if selected_form_id and str(selected_form_id).lower() != 'all':
        try:
            sf_id = int(selected_form_id)
            selected_evaluation = next((item for item in evaluations if item.id == sf_id), None)
            if selected_evaluation is None:
                selected_evaluation = EvaluationForm.objects.filter(pk=sf_id).first()
        except (TypeError, ValueError):
            selected_evaluation = None

    if selected_evaluation is None and evaluations and str(selected_form_id or '').lower() != 'all':
        selected_evaluation = evaluations[0]

    total_forms = len(evaluations)
    published_forms = sum(1 for evaluation in evaluations if evaluation.is_published)
    total_submissions = sum(evaluation.kpi_snapshot['total_submissions'] for evaluation in evaluations)
    completed_targets_total = sum(evaluation.kpi_snapshot['completed_targets'] for evaluation in evaluations)
    expected_targets_total = sum(evaluation.kpi_snapshot['expected_targets'] for evaluation in evaluations)
    answered_questions_total = sum(evaluation.kpi_snapshot['answered_questions_total'] for evaluation in evaluations)
    expected_questions_total = sum(evaluation.kpi_snapshot['expected_questions_total'] for evaluation in evaluations)

    global_coverage_percent = (
        round((completed_targets_total / expected_targets_total) * 100, 2)
        if expected_targets_total > 0
        else 0
    )
    global_completion_percent = (
        round((answered_questions_total / expected_questions_total) * 100, 2)
        if expected_questions_total > 0
        else 0
    )

    evaluations_for_detail = [selected_evaluation] if selected_evaluation else evaluations
    target_status_detail = _build_kpi_target_status_detail(
        evaluations_for_detail,
        assignment_colaboradores,
        area_filter=request.GET.get('gerencia'),
        section_filter=request.GET.get('seccion'),
    )

    selected_kpi = selected_evaluation.kpi_snapshot if selected_evaluation else _get_default_kpi_snapshot()

    target_kpi_forms = [selected_evaluation] if selected_evaluation else evaluations
    if target_kpi_forms:
        if selected_evaluation:
            submissions_qs = EvaluationTaskSubmission.objects.filter(evaluation_form=selected_evaluation)
        else:
            submissions_qs = EvaluationTaskSubmission.objects.filter(evaluation_form__in=evaluations)
        submissions_list = list(
            submissions_qs.select_related('evaluated_colaborador', 'evaluator_user').only(
                'id',
                'completed_at',
                'answers_payload',
                'evaluation_form_id',
                'evaluated_colaborador__rut',
                'evaluated_colaborador__nombre_completo',
                'evaluator_user_id',
            )
        )
        selected_structural_kpi = _build_evaluation_structural_kpis(target_kpi_forms, submissions=submissions_list)
        response_kpi_views = _build_response_kpi_views(
            target_kpi_forms,
            structural_kpi=selected_structural_kpi,
            submissions=submissions_list,
            user=request.user,
        )
        chart_data = _build_evaluation_form_results(target_kpi_forms, submissions=submissions_qs)
    else:
        selected_structural_kpi = None
        response_kpi_views = None
        chart_data = None

    # Vision consolidada de empresa: siempre sobre TODOS los formularios visibles,
    # sin importar el formulario elegido en el filtro de arriba.
    if evaluations:
        if selected_evaluation:
            company_submissions = list(
                EvaluationTaskSubmission.objects.filter(evaluation_form__in=evaluations)
                .select_related('evaluated_colaborador', 'evaluator_user')
                .only(
                    'id',
                    'completed_at',
                    'answers_payload',
                    'evaluation_form_id',
                    'evaluated_colaborador__rut',
                    'evaluated_colaborador__nombre_completo',
                    'evaluator_user_id',
                )
            )
            company_overview = _build_company_overview_kpis(evaluations, submissions=company_submissions)
        else:
            # Sin formulario seleccionado el calculo ya cubre toda la campaña: reusamos.
            company_overview = _build_company_overview_kpis(
                evaluations,
                submissions=submissions_list,
                structural_kpi=selected_structural_kpi,
                response_kpi_views=response_kpi_views,
            )
    else:
        company_overview = None

    context = {
        'campaign': campaign,
        'company_overview': company_overview,
        'evaluations': evaluations,
        'selected_evaluation': selected_evaluation,
        'publication_status': publication_status,
        'kpi': selected_kpi,
        'selected_kpi': selected_kpi,
        'structural_kpi': selected_structural_kpi,
        'selected_structural_kpi': selected_structural_kpi,
        'response_kpi_views': response_kpi_views,
        'chart_data_json': chart_data,
        'single_submission': False,
        'total_forms': total_forms,
        'published_forms': published_forms,
        'total_submissions': total_submissions,
        'global_coverage_percent': global_coverage_percent,
        'global_completion_percent': global_completion_percent,
        'target_status_detail': target_status_detail,
    }
    return render(request, 'core/evaluation_form_kpi_dashboard.html', context)

@login_required
def evaluation_question_create_section_ajax(request, pk, section_id):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'errors': ['Metodo no permitido.']}, status=405)

    evaluation_form = get_object_or_404(EvaluationForm, pk=pk)
    assignment_colaboradores = _get_assignment_active_collaborators()
    try:
        assignment_config = evaluation_form.assignment_config
    except EvaluationAssignmentConfig.DoesNotExist:
        assignment_config = None
        
    if not _user_can_access_evaluation_form(
        request.user,
        evaluation_form,
        assignment_config=assignment_config,
        colaboradores=assignment_colaboradores,
    ):
        return _evaluation_visibility_denied_response(request, as_json=True)

    section = get_object_or_404(
        EvaluationSection,
        pk=section_id,
        evaluation_form=evaluation_form,
    )

    with transaction.atomic():
        max_sort_order = EvaluationQuestion.objects.filter(section=section, item__isnull=True).aggregate(max_sort_order=Max('sort_order')).get('max_sort_order')
        new_sort_order = (max_sort_order if max_sort_order is not None else -1) + 1

        new_question = EvaluationQuestion.objects.create(
            evaluation_form=evaluation_form,
            section=section,
            item=None,
            prompt='Nueva pregunta',
            question_type='RATING',
            is_required=True,
            weight_percentage=0,
            sort_order=new_sort_order,
        )

    from django.template.loader import render_to_string
    question_row = {
        'question': new_question,
        'editor': _serialize_question_editor_state(new_question),
    }
    
    html = render_to_string('core/includes/_evaluation_form_question_card.html', {'question_row': question_row})
    return JsonResponse({'ok': True, 'question_id': new_question.pk, 'html': html})


@login_required
@never_cache
def cambiar_temporada_activa(request):
    """
    Actualiza la temporada activa en la sesión del usuario (contexto ERP).
    Acepta peticiones POST o GET con el parámetro 'temporada_id':
    - 'todas': Muestra todas las temporadas / histórico completo.
    - <id numérico>: Fija la temporada seleccionada como contexto activo.
    """
    temporada_id = request.POST.get('temporada_id') or request.GET.get('temporada_id')

    if temporada_id == 'todas':
        request.session['temporada_activa_id'] = 'todas'
        nombre_temp = "Todas las Temporadas"
    elif temporada_id:
        try:
            from apps.administracion_finanzas.personas.models import Temporada
            temp = Temporada.objects.filter(id=int(temporada_id)).first()
            if temp:
                request.session['temporada_activa_id'] = temp.id
                nombre_temp = temp.nombre
            else:
                request.session['temporada_activa_id'] = 'todas'
                nombre_temp = "Todas las Temporadas"
        except (ValueError, TypeError):
            request.session['temporada_activa_id'] = 'todas'
            nombre_temp = "Todas las Temporadas"
    else:
        # Si no se especifica, se limpia la selección manual para volver a la default
        request.session.pop('temporada_activa_id', None)
        nombre_temp = "Por Defecto"

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'ok': True, 'temporada_id': request.session.get('temporada_activa_id'), 'nombre': nombre_temp})

    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER') or '/'
    return redirect(next_url)


# ==============================================================================
# SISTEMA GLOBAL DE NOTIFICACIONES Y EVENTOS EN TIEMPO REAL
# ==============================================================================

@login_required
def notificaciones_stream(request):
    """
    Endpoint SSE desactivado para preservar workers síncronos de Gunicorn.
    Retorna respuesta vacía inmediata para evitar bloqueo y saturación de hilos.
    Las notificaciones se consultan mediante polling ligero no bloqueante.
    """
    response = HttpResponse("", content_type='text/plain')
    response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response


@login_required
def notificaciones_resumen_api(request):
    """
    API JSON que retorna el contador de no leídas y las notificaciones más recientes.
    """
    from core.services.notificaciones import obtener_conteo_no_leidas, listar_notificaciones_recientes

    usuario = request.user
    try:
        limite = int(request.GET.get('limite', 10))
    except (ValueError, TypeError):
        limite = 10
    limite = min(max(limite, 1), 30)

    conteo = obtener_conteo_no_leidas(usuario)
    recientes = listar_notificaciones_recientes(usuario, limite=limite)

    return JsonResponse({
        'ok': True,
        'unread_count': conteo,
        'notificaciones': recientes,
    })


@login_required
def marcar_notificacion_leida_api(request, notificacion_id):
    """
    API JSON para marcar una notificación individual como leída.
    """
    from core.services.notificaciones import marcar_como_leida, obtener_conteo_no_leidas

    if request.method not in ['POST', 'PATCH']:
        return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)

    exito = marcar_como_leida(notificacion_id, request.user)
    conteo = obtener_conteo_no_leidas(request.user)

    return JsonResponse({
        'ok': exito,
        'unread_count': conteo,
    })


@login_required
def marcar_todas_leidas_api(request):
    """
    API JSON para marcar todas las notificaciones pendientes del usuario como leídas.
    """
    from core.services.notificaciones import marcar_todas_como_leidas

    if request.method not in ['POST', 'PATCH']:
        return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)

    actualizadas = marcar_todas_como_leidas(request.user)

    return JsonResponse({
        'ok': True,
        'actualizadas': actualizadas,
        'unread_count': 0,
    })


@login_required
def centro_notificaciones_view(request):
    """
    Vista ejecutiva completa para el Centro de Notificaciones.
    Permite filtrar por estado (todas / no leídas), por módulo y buscar por texto.
    """
    from core.models import Notificacion
    from core.services.notificaciones import obtener_conteo_no_leidas

    usuario = request.user
    estado_filtro = request.GET.get('estado', 'todas')
    modulo_filtro = request.GET.get('modulo', '')
    query = request.GET.get('q', '').strip()

    qs = Notificacion.objects.filter(usuario_destino=usuario).select_related('emisor')

    if estado_filtro == 'no_leidas':
        qs = qs.filter(leida=False)

    if modulo_filtro and modulo_filtro in dict(Notificacion.Modulo.choices):
        qs = qs.filter(modulo=modulo_filtro)

    if query:
        qs = qs.filter(Q(titulo__icontains=query) | Q(mensaje__icontains=query))

    qs = qs.order_by('-fecha_creacion')

    paginador = Paginator(qs, 20)
    numero_pagina = request.GET.get('pagina', 1)
    pagina_notificaciones = paginador.get_page(numero_pagina)

    conteo_no_leidas = obtener_conteo_no_leidas(usuario)

    context = {
        'pagina_notificaciones': pagina_notificaciones,
        'estado_filtro': estado_filtro,
        'modulo_filtro': modulo_filtro,
        'query': query,
        'modulos_choices': Notificacion.Modulo.choices,
        'conteo_no_leidas': conteo_no_leidas,
        'total_notificaciones': qs.count(),
    }
    return render(request, 'core/centro_notificaciones.html', context)

