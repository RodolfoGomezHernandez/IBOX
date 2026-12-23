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
    UserProfileUpdateForm,
    BiometricProfileForm,
    BiometricProfileQuickUpdateForm,
)
from core.gdo_content import (
    GDO_GROUPS,
    GDO_WORKSTREAMS,
    build_gdo_resources,
)
from core.models import (
    LoginLog,
    ActivityLog,
    BiometricProfile,
    Notificacion,
)
from apps.administracion_finanzas.rrhh.rut import rut_variantes
from apps.administracion_finanzas.rrhh.models import (
    CargoEstandar,
    Colaborador,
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


COLLABORATIVE_TOOLS_GROUPS = {'APP'}


def _format_spanish_date(current_date):
    return current_date.strftime('%d/%m/%Y')


def _module_is_visible(user, module):
    return any(user_has_group_access(user, group_name) for group_name in module['groups'])


def _is_gdo_user(user):
    return any(user_has_group_access(user, group_name) for group_name in GDO_GROUPS)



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
    cargos = (
        CargoEstandar.objects.filter(activo=True)
        .select_related('seccion', 'seccion__gerencia')
        .only('id', 'nombre', 'seccion__nombre', 'seccion__gerencia__nombre')
        .order_by('seccion__gerencia__nombre', 'seccion__nombre', 'nombre')
    )
    supervisores_por_cargo = {}
    for cargo_id, supervisor_nombre in (
        Colaborador.objects.vigentes()
        .exclude(cargo_estandar_id__isnull=True)
        .exclude(supervisor_nombre__isnull=True)
        .exclude(supervisor_nombre='')
        .values_list('cargo_estandar_id', 'supervisor_nombre')
    ):
        supervisores_por_cargo.setdefault(cargo_id, supervisor_nombre)

    grouped_summary = []
    gerencia_index = {}

    for cargo in cargos:
        gerencia_raw = cargo.seccion.gerencia.nombre if (cargo.seccion_id and cargo.seccion.gerencia_id) else ''
        seccion_raw = cargo.seccion.nombre if cargo.seccion_id else ''
        gerencia_label = normalizar_gerencia_oficial(gerencia_raw) or 'Sin gerencia'
        seccion_label = seccion_raw or 'Sin seccion'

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
                'cargo': cargo.nombre,
                'jefatura': supervisores_por_cargo.get(cargo.id, 'Por definir'),
            }
        )

    for gerencia_group in grouped_summary:
        gerencia_group.pop('_section_index', None)

    return grouped_summary


def _build_org_dependency_tree(pending_tasks_by_target_rut=None):
    pending_tasks_by_target_rut = pending_tasks_by_target_rut or {}
    photo_fields = _get_colaborador_photo_fields()
    active_people = list(
        Colaborador.objects.vigentes()
        .exclude(nombre_completo='')
        .only(
            'rut',
            'nombre_completo',
            'cargo',
            'cargo_estandar_id',
            'area',
            'seccion',
            'supervisor_rut',
            'supervisor_nombre',
            *photo_fields,
        )
        .order_by('nombre_completo')
    )
    people_by_rut = {}
    people_by_cargo_id = {}
    for colab in active_people:
        if colab.rut:
            people_by_rut[colab.rut] = colab
        if colab.cargo_estandar_id:
            people_by_cargo_id.setdefault(colab.cargo_estandar_id, []).append(colab)

    cargos = (
        CargoEstandar.objects.filter(activo=True)
        .select_related('seccion', 'seccion__gerencia')
        .only('id', 'nombre', 'seccion__nombre', 'seccion__gerencia__nombre')
        .order_by('seccion__gerencia__nombre', 'seccion__nombre', 'nombre')
    )

    grouped_nodes = {}
    for cargo in cargos:
        cargo_people = people_by_cargo_id.get(cargo.id, [])
        gerencia_raw = cargo.seccion.gerencia.nombre if (cargo.seccion_id and cargo.seccion.gerencia_id) else ''
        if not gerencia_raw and cargo_people:
            gerencia_raw = cargo_people[0].area or ''
        seccion_raw = cargo.seccion.nombre if cargo.seccion_id else (cargo_people[0].seccion if cargo_people else '')

        gerencia_label = normalizar_gerencia_oficial(gerencia_raw) or 'Sin gerencia'
        area_label = normalizar_seccion_estandar(seccion_raw) or 'SIN SECCION'
        gerencia_key = normalizar_texto_match(gerencia_label)

        people = []
        has_pending_people = False
        pending_people_count = 0
        jefatura_name = ''
        jefatura_cargo = ''
        jefatura_cargo_id = None

        for colaborador in cargo_people:
            pending_payload = pending_tasks_by_target_rut.get(colaborador.rut) or {}
            has_pending_evaluation = bool(pending_payload)
            if has_pending_evaluation:
                has_pending_people = True
                pending_people_count += 1
            if not jefatura_name and colaborador.supervisor_nombre:
                jefatura_name = colaborador.supervisor_nombre
            if not jefatura_cargo_id and colaborador.supervisor_rut:
                sup_obj = people_by_rut.get(colaborador.supervisor_rut)
                if sup_obj:
                    jefatura_name = jefatura_name or sup_obj.nombre_completo
                    jefatura_cargo = sup_obj.cargo or ''
                    jefatura_cargo_id = sup_obj.cargo_estandar_id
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
                'id': cargo.id,
                'cargo': cargo.nombre or 'Cargo sin nombre',
                'area_label': area_label,
                'section_label': area_label,
                'section_key': normalizar_texto_match(area_label) or 'SIN_AREA',
                'depende_de': jefatura_cargo or jefatura_name,
                'jefatura_nombre': jefatura_name,
                'jefatura_cargo': jefatura_cargo or '',
                'jefatura_cargo_id': jefatura_cargo_id,
                'people_preview': people[:2],
                'people_extra_count': max(0, len(people) - 2),
                'has_pending_people': has_pending_people,
                'pending_people_count': pending_people_count,
                'supervisados': [],
                'subrogantes': [],
                'children': [],
            }
        )

    def select_parent_candidate(
        child_id,
        child_depende_de,
        child_jefatura_cargo,
        child_jefatura_cargo_id,
        cargo_index,
        parent_map,
        valid_node_ids,
    ):
        candidate_ids = []
        if child_jefatura_cargo_id:
            candidate_ids.append(child_jefatura_cargo_id)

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
                node['jefatura_cargo_id'],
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
        visible_node_ids = set(related_node_ids) | manager_node_ids
        if base_manager_id:
            visible_node_ids = set(valid_node_ids)

        if not visible_node_ids:
            continue

        nodes = [node for node in nodes if node['id'] in visible_node_ids]
        nodes_by_id = {node['id']: node for node in nodes}
        parent_map = {
            child_id: parent_id
            for child_id, parent_id in parent_map.items()
            if child_id in visible_node_ids and parent_id in visible_node_ids
        }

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
        'core/img/bops_logo_full.svg',
        'core/img/bops_logo_symbol.svg',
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
        'profile_form': profile_form,
        'password_form': password_form,
        'colaborador_profile': colaborador,
    }
    return render(request, 'core/my_profile.html', context)


def _build_dashboard_calendar_events(request):
    """Construye los hitos del calendario principal acotados a la temporada activa."""
    eventos = []
    try:
        from apps.administracion_finanzas.personas.models import SolicitudDotacion, Temporada
        from apps.operaciones.produccion.models import OrdenTrabajoPacking

        session_val = request.session.get('temporada_activa_id')
        temporada_id = None
        if session_val and session_val != 'todas':
            try:
                temporada_id = int(session_val)
            except (ValueError, TypeError):
                temporada_id = None

        temps_qs = Temporada.objects.all()
        if temporada_id:
            temps_qs = temps_qs.filter(id=temporada_id)

        for temp in temps_qs[:20]:
            if temp.fecha_inicio:
                eventos.append({
                    'date': temp.fecha_inicio.isoformat(),
                    'title': f'Inicio: {temp.nombre}',
                    'type': 'temporada',
                    'detail': f'Inicio de campaña ({temp.get_estado_display()})',
                })
            if temp.fecha_fin:
                eventos.append({
                    'date': temp.fecha_fin.isoformat(),
                    'title': f'Término: {temp.nombre}',
                    'type': 'temporada',
                    'detail': f'Cierre estimado/real de campaña ({temp.get_estado_display()})',
                })

        ots_qs = OrdenTrabajoPacking.objects.select_related('faena', 'linea').order_by('-fecha_programada')
        if temporada_id:
            ots_qs = ots_qs.filter(temporada_id=temporada_id)
        for ot in ots_qs[:40]:
            fecha_ot = getattr(ot, 'fecha_programada', None)
            if fecha_ot:
                eventos.append({
                    'date': fecha_ot.isoformat(),
                    'title': f'OT {ot.codigo}',
                    'type': 'operaciones',
                    'detail': f'{ot.faena.nombre if ot.faena else "Packing"} — {ot.especie_variedad or "Producción"}',
                })

        sols_qs = SolicitudDotacion.objects.order_by('-fecha_solicitud')
        if temporada_id:
            sols_qs = sols_qs.filter(temporada_id=temporada_id)
        for sol in sols_qs[:40]:
            fecha_sol = getattr(sol, 'fecha_ingreso_requerida', None) or getattr(sol, 'fecha_solicitud', None)
            if fecha_sol:
                fecha_iso = fecha_sol.date().isoformat() if hasattr(fecha_sol, 'date') else fecha_sol.isoformat()
                eventos.append({
                    'date': fecha_iso,
                    'title': f'Solicitud: {sol.cargo or "Dotación"}',
                    'type': 'reclutamiento',
                    'detail': f'Vacantes: {getattr(sol, "vacantes", 1)} — {sol.area or "General"}',
                })
    except Exception:
        pass
    return eventos


@login_required
def dashboard(request):
    """Portada principal de BOPS ERP."""
    today = timezone.localdate()
    visible_modules = _build_visible_modules(request.user)
    is_gdo_user = _is_gdo_user(request.user)

    context = {
        'is_gdo_user': is_gdo_user,
        'today_label': _format_spanish_date(today),
        'today_iso': today.isoformat(),
        'dashboard_calendar_events': _build_dashboard_calendar_events(request),
        'home_links': _build_home_links(
            visible_modules,
            is_gdo_user=is_gdo_user,
        ),
    }
    return render(request, 'core/dashboard.html', context)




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
    context = {
        'user_group_names': sorted(user_group_names),
        'gdo_resources': build_gdo_resources(),
        'gdo_workstreams': GDO_WORKSTREAMS,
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



from django.contrib.auth.decorators import user_passes_test





@user_passes_test(lambda u: u.is_superuser)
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
                
    return redirect('dashboard')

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

