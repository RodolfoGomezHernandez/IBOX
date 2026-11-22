from django.core.management.base import BaseCommand
from django.db import connection
from django.db import transaction
from django.utils import timezone

from apps.administracion_finanzas.rrhh.models import Colaborador, PerfilCargo, PerfilCargoRelacion


DEMO_PREFIX = "[DEMO]"


DEMO_NODES = [
    # Gerencia Desarrollo Organizacional
    {"key": "gdo_gerente", "cargo": f"{DEMO_PREFIX} GERENTE DESARROLLO ORGANIZACIONAL", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PERSONAS", "parent": None},
    {"key": "gdo_jefe_personas", "cargo": f"{DEMO_PREFIX} JEFE PERSONAS", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PERSONAS", "parent": "gdo_gerente"},
    {"key": "gdo_analista_personas_1", "cargo": f"{DEMO_PREFIX} ANALISTA PERSONAS A", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PERSONAS", "parent": "gdo_jefe_personas"},
    {"key": "gdo_analista_personas_2", "cargo": f"{DEMO_PREFIX} ANALISTA PERSONAS B", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PERSONAS", "parent": "gdo_jefe_personas"},
    {"key": "gdo_jefe_prev", "cargo": f"{DEMO_PREFIX} JEFE PREVENCION DE RIESGOS", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PREVENCION DE RIESGOS", "parent": "gdo_gerente"},
    {"key": "gdo_asistente_prev_1", "cargo": f"{DEMO_PREFIX} ASISTENTE PREVENCION A", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PREVENCION DE RIESGOS", "parent": "gdo_jefe_prev"},
    {"key": "gdo_asistente_prev_2", "cargo": f"{DEMO_PREFIX} ASISTENTE PREVENCION B", "gerencia": "Gerencia Desarrollo Organizacional", "area": "PREVENCION DE RIESGOS", "parent": "gdo_jefe_prev"},
    {"key": "gdo_jefe_cap", "cargo": f"{DEMO_PREFIX} JEFE CAPACITACION", "gerencia": "Gerencia Desarrollo Organizacional", "area": "CAPACITACION", "parent": "gdo_gerente"},
    {"key": "gdo_analista_cap_1", "cargo": f"{DEMO_PREFIX} ANALISTA CAPACITACION A", "gerencia": "Gerencia Desarrollo Organizacional", "area": "CAPACITACION", "parent": "gdo_jefe_cap"},
    {"key": "gdo_analista_cap_2", "cargo": f"{DEMO_PREFIX} ANALISTA CAPACITACION B", "gerencia": "Gerencia Desarrollo Organizacional", "area": "CAPACITACION", "parent": "gdo_jefe_cap"},
    # Gerencia Operaciones
    {"key": "ops_gerente", "cargo": f"{DEMO_PREFIX} GERENTE OPERACIONES", "gerencia": "Gerencia Operaciones", "area": "DIRECCION", "parent": None},
    {"key": "ops_jefe_packing", "cargo": f"{DEMO_PREFIX} JEFE PACKING", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_gerente"},
    {"key": "ops_sup_packing_a", "cargo": f"{DEMO_PREFIX} SUPERVISOR PACKING A", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_jefe_packing"},
    {"key": "ops_oper_packing_a1", "cargo": f"{DEMO_PREFIX} OPERADOR PACKING A1", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_sup_packing_a"},
    {"key": "ops_oper_packing_a2", "cargo": f"{DEMO_PREFIX} OPERADOR PACKING A2", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_sup_packing_a"},
    {"key": "ops_oper_packing_a3", "cargo": f"{DEMO_PREFIX} OPERADOR PACKING A3", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_sup_packing_a"},
    {"key": "ops_sup_packing_b", "cargo": f"{DEMO_PREFIX} SUPERVISOR PACKING B", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_jefe_packing"},
    {"key": "ops_oper_packing_b1", "cargo": f"{DEMO_PREFIX} OPERADOR PACKING B1", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_sup_packing_b"},
    {"key": "ops_oper_packing_b2", "cargo": f"{DEMO_PREFIX} OPERADOR PACKING B2", "gerencia": "Gerencia Operaciones", "area": "PACKING", "parent": "ops_sup_packing_b"},
    {"key": "ops_jefe_bodega", "cargo": f"{DEMO_PREFIX} JEFE BODEGA", "gerencia": "Gerencia Operaciones", "area": "BODEGA", "parent": "ops_gerente"},
    {"key": "ops_sup_bodega", "cargo": f"{DEMO_PREFIX} SUPERVISOR BODEGA", "gerencia": "Gerencia Operaciones", "area": "BODEGA", "parent": "ops_jefe_bodega"},
    {"key": "ops_bodeguero_1", "cargo": f"{DEMO_PREFIX} BODEGUERO 1", "gerencia": "Gerencia Operaciones", "area": "BODEGA", "parent": "ops_sup_bodega"},
    {"key": "ops_bodeguero_2", "cargo": f"{DEMO_PREFIX} BODEGUERO 2", "gerencia": "Gerencia Operaciones", "area": "BODEGA", "parent": "ops_sup_bodega"},
    {"key": "ops_bodeguero_3", "cargo": f"{DEMO_PREFIX} BODEGUERO 3", "gerencia": "Gerencia Operaciones", "area": "BODEGA", "parent": "ops_sup_bodega"},
]


class Command(BaseCommand):
    help = "Crea una estructura demo de perfiles, relaciones y personas para probar filtros y UX del organigrama."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina primero todos los perfiles/colaboradores demo previos.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        self.has_intranet_access_field = any(
            field.name == "acceso_intranet_habilitado" for field in Colaborador._meta.get_fields()
        )
        self.has_intranet_access_column = self._db_has_column("dotacion_colaborador", "acceso_intranet_habilitado")
        self.requires_raw_insert_for_access = self.has_intranet_access_column and not self.has_intranet_access_field
        if options["reset"]:
            deleted = self._delete_demo_data()
            self.stdout.write(
                self.style.WARNING(
                    f"Datos demo eliminados. Perfiles={deleted['profiles']} Colaboradores={deleted['people']}"
                )
            )

        profile_map = self._upsert_profiles()
        people_map = self._upsert_people(profile_map)
        self._wire_hierarchy(profile_map, people_map)
        relation_count = self._upsert_relations(profile_map)

        self.stdout.write(
            self.style.SUCCESS(
                "Organigrama demo listo: "
                f"Perfiles={len(profile_map)} Colaboradores={len(people_map)} Relaciones={relation_count}"
            )
        )
        self.stdout.write(
            "Sugerencia: abre /intranet/organizacion/ y prueba filtros por gerencia/seccion con arrastre del arbol."
        )

    def _delete_demo_data(self):
        demo_profiles_qs = PerfilCargo.objects.filter(nombre_cargo__startswith=f"{DEMO_PREFIX} ")
        demo_people_qs = Colaborador.objects.filter(cargo__startswith=f"{DEMO_PREFIX} ")
        people_deleted, _ = demo_people_qs.delete()
        profiles_deleted, _ = demo_profiles_qs.delete()
        return {"profiles": profiles_deleted, "people": people_deleted}

    def _db_has_column(self, table_name, column_name):
        with connection.cursor() as cursor:
            columns = connection.introspection.get_table_description(cursor, table_name)
        return any(getattr(column, "name", "") == column_name for column in columns)

    def _upsert_profiles(self):
        profile_map = {}
        for node in DEMO_NODES:
            profile, _ = PerfilCargo.objects.get_or_create(
                nombre_cargo=node["cargo"],
                gerencia=node["gerencia"],
                area=node["area"],
                defaults={
                    "area_clave_asignacion": node["gerencia"],
                    "activo": True,
                },
            )
            updated = False
            if not profile.activo:
                profile.activo = True
                updated = True
            if profile.area_clave_asignacion != node["gerencia"]:
                profile.area_clave_asignacion = node["gerencia"]
                updated = True
            if updated:
                profile.save(update_fields=["activo", "area_clave_asignacion", "updated_at"])
            profile_map[node["key"]] = profile
        return profile_map

    def _upsert_people(self, profile_map):
        people_map = {}
        for index, node in enumerate(DEMO_NODES, start=1):
            profile = profile_map[node["key"]]
            rut = f"990000{index:02d}-{index % 10}"
            name = f"{DEMO_PREFIX} PERSONA {index:02d}"
            email = f"demo.organigrama.{index:02d}@local.test"

            defaults = {
                "nombre_completo": name,
                "cargo": node["cargo"],
                "area": node["gerencia"],
                "seccion": node["area"],
                "estado": Colaborador.Estado.VIGENTE,
                "tipo_contrato": "INDEFINIDO",
                "email": email,
                "modo_asignacion_perfil": Colaborador.ModoAsignacionPerfil.MANUAL,
                "perfil_cargo": profile,
            }
            if self.has_intranet_access_field:
                defaults["acceso_intranet_habilitado"] = True

            colaborador = Colaborador.objects.filter(rut=rut).first()
            created = colaborador is None
            if created and self.requires_raw_insert_for_access:
                self._create_colaborador_raw_with_access_column(
                    rut=rut,
                    nombre_completo=name,
                    cargo=node["cargo"],
                    area=node["gerencia"],
                    seccion=node["area"],
                    estado=Colaborador.Estado.VIGENTE,
                    tipo_contrato="INDEFINIDO",
                    email=email,
                    modo_asignacion_perfil=Colaborador.ModoAsignacionPerfil.MANUAL,
                    perfil_cargo_id=profile.id,
                )
                colaborador = Colaborador.objects.get(rut=rut)
            elif created:
                colaborador = Colaborador.objects.create(rut=rut, **defaults)

            if not created:
                colaborador.nombre_completo = name
                colaborador.cargo = node["cargo"]
                colaborador.area = node["gerencia"]
                colaborador.seccion = node["area"]
                colaborador.estado = Colaborador.Estado.VIGENTE
                colaborador.tipo_contrato = "INDEFINIDO"
                colaborador.email = email
                colaborador.modo_asignacion_perfil = Colaborador.ModoAsignacionPerfil.MANUAL
                colaborador.perfil_cargo = profile
                if self.has_intranet_access_field:
                    colaborador.acceso_intranet_habilitado = True
                colaborador.save()

            people_map[node["key"]] = colaborador
        return people_map

    def _create_colaborador_raw_with_access_column(
        self,
        *,
        rut,
        nombre_completo,
        cargo,
        area,
        seccion,
        estado,
        tipo_contrato,
        email,
        modo_asignacion_perfil,
        perfil_cargo_id,
    ):
        now = timezone.now()
        table = connection.ops.quote_name("dotacion_colaborador")
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO {table} (
                    rut,
                    nombre_completo,
                    cargo,
                    area,
                    seccion,
                    estado,
                    tipo_contrato,
                    email,
                    modo_asignacion_perfil,
                    perfil_cargo_id,
                    bloqueado,
                    rol_privado,
                    acceso_intranet_habilitado,
                    created_at,
                    updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    rut,
                    nombre_completo,
                    cargo,
                    area,
                    seccion,
                    estado,
                    tipo_contrato,
                    email,
                    modo_asignacion_perfil,
                    perfil_cargo_id,
                    False,  # bloqueado
                    False,  # rol_privado
                    True,   # acceso_intranet_habilitado
                    now,
                    now,
                ],
            )

    def _wire_hierarchy(self, profile_map, people_map):
        parent_to_children = {}

        for node in DEMO_NODES:
            profile = profile_map[node["key"]]
            parent_key = node["parent"]
            if not parent_key:
                profile.depende_de = ""
                profile.jefatura_colaborador = None
                profile.save(update_fields=["depende_de", "jefatura_colaborador", "updated_at"])
                continue

            parent_profile = profile_map[parent_key]
            parent_person = people_map[parent_key]
            profile.depende_de = parent_profile.nombre_cargo
            profile.jefatura_colaborador = parent_person
            profile.save(update_fields=["depende_de", "jefatura_colaborador", "updated_at"])
            parent_to_children.setdefault(parent_key, []).append(node["key"])

        for parent_key, child_keys in parent_to_children.items():
            parent_profile = profile_map[parent_key]
            child_people = [people_map[key] for key in child_keys]
            parent_profile.colaboradores_a_cargo.set(child_people)
            parent_profile.n_supervisados_directos = len(child_people)
            parent_profile.total_personal_supervisado = len(child_people)
            parent_profile.save(update_fields=["n_supervisados_directos", "total_personal_supervisado", "updated_at"])

    def _upsert_relations(self, profile_map):
        relation_count = 0
        for profile in profile_map.values():
            profile.relaciones.all().delete()

        children_by_parent = {}
        for node in DEMO_NODES:
            if node["parent"]:
                children_by_parent.setdefault(node["parent"], []).append(node)

        for parent_key, child_nodes in children_by_parent.items():
            parent_profile = profile_map[parent_key]
            ordered = sorted(child_nodes, key=lambda item: item["cargo"])
            for index, child_node in enumerate(ordered, start=1):
                PerfilCargoRelacion.objects.create(
                    perfil=parent_profile,
                    tipo=PerfilCargoRelacion.Tipo.SUPERVISADO,
                    nombre_cargo=child_node["cargo"],
                    orden=index,
                )
                relation_count += 1

            if len(ordered) > 1:
                backup = ordered[1]
                PerfilCargoRelacion.objects.create(
                    perfil=parent_profile,
                    tipo=PerfilCargoRelacion.Tipo.SUBROGANTE,
                    nombre_cargo=backup["cargo"],
                    orden=1,
                )
                relation_count += 1

        return relation_count
