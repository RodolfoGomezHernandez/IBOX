from django.core.management.base import BaseCommand
from django.db import transaction

from apps.administracion_finanzas.rrhh.models import (
    CargoEstandar,
    Colaborador,
    GerenciaArea,
    Seccion,
    normalizar_texto_match,
)


DEMO_PREFIX = "[DEMO]"


DEMO_NODES = [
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
    help = "Crea una estructura demo de cargos y colaboradores para probar filtros y UX del organigrama."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina primero todos los cargos/colaboradores demo previos.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            deleted = self._delete_demo_data()
            self.stdout.write(
                self.style.WARNING(
                    f"Datos demo eliminados. Cargos={deleted['cargos']} Colaboradores={deleted['people']}"
                )
            )

        cargo_map = self._upsert_cargos()
        people_map = self._upsert_people(cargo_map)
        self._wire_hierarchy(people_map)

        self.stdout.write(
            self.style.SUCCESS(
                f"Organigrama demo listo: Cargos={len(cargo_map)} Colaboradores={len(people_map)}"
            )
        )
        self.stdout.write(
            "Sugerencia: abre /intranet/organizacion/ y prueba filtros por gerencia/seccion con arrastre del arbol."
        )

    def _delete_demo_data(self):
        demo_cargos_qs = CargoEstandar.objects.filter(nombre__startswith=f"{DEMO_PREFIX} ")
        demo_people_qs = Colaborador.objects.filter(cargo__startswith=f"{DEMO_PREFIX} ")
        people_deleted, _ = demo_people_qs.delete()
        cargos_deleted, _ = demo_cargos_qs.delete()
        return {"cargos": cargos_deleted, "people": people_deleted}

    def _upsert_cargos(self):
        cargo_map = {}
        for node in DEMO_NODES:
            gerencia, _ = GerenciaArea.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(node["gerencia"]),
                defaults={"nombre": node["gerencia"], "activo": True},
            )
            seccion, _ = Seccion.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(node["area"]),
                defaults={"nombre": node["area"], "gerencia": gerencia, "activo": True},
            )
            cargo, _ = CargoEstandar.objects.get_or_create(
                nombre_normalizado=normalizar_texto_match(node["cargo"]),
                defaults={"nombre": node["cargo"], "seccion": seccion, "activo": True},
            )
            cargo_map[node["key"]] = cargo
        return cargo_map

    def _upsert_people(self, cargo_map):
        people_map = {}
        for index, node in enumerate(DEMO_NODES, start=1):
            cargo = cargo_map[node["key"]]
            rut = f"990000{index:02d}-{index % 10}"
            name = f"{DEMO_PREFIX} PERSONA {index:02d}"
            email = f"demo.organigrama.{index:02d}@local.test"

            colaborador, _ = Colaborador.objects.update_or_create(
                rut=rut,
                defaults={
                    "nombre_completo": name,
                    "cargo": cargo.nombre,
                    "cargo_estandar": cargo,
                    "area": node["gerencia"],
                    "seccion": node["area"],
                    "estado": Colaborador.Estado.VIGENTE,
                    "tipo_contrato": "INDEFINIDO",
                    "email": email,
                    "acceso_intranet_habilitado": True,
                },
            )
            people_map[node["key"]] = colaborador
        return people_map

    def _wire_hierarchy(self, people_map):
        for node in DEMO_NODES:
            person = people_map[node["key"]]
            parent_key = node["parent"]
            if not parent_key:
                person.supervisor_rut = ""
                person.supervisor_nombre = ""
            else:
                parent_person = people_map[parent_key]
                person.supervisor_rut = parent_person.rut
                person.supervisor_nombre = parent_person.nombre_completo
            person.save(update_fields=["supervisor_rut", "supervisor_nombre"])
