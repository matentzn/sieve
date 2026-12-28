"""The SIEVE schema is a closed, self-contained profile of the SEPIO core."""

import hashlib
import importlib.util
import re
import sys

import pytest
import yaml
from linkml.generators.jsonschemagen import JsonSchemaGenerator
from linkml_runtime.utils.schemaview import SchemaView

from sieve.datamodel.codegen import generate_pydantic
from sieve.schema_build import PROFILE, build
from sieve.traceability import CORE_SCHEMA, ROOT, SCHEMA

# sepio-framework/sepio-linkml src/sepio_linkml/schema/sepio_classes.yaml @ 3206964 (2026-12-22)
CORE_SHA256 = "75eea9e02964e56c059159ca82af8857b99bc8c60e7b3c70069fbe620ba24cc6"
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")

# Slots whose core range is a plain string: a profile may narrow these to any
# datatype, enum or reference without widening the core.
STRING_LIKE = {"string", "uriorcurie", "uri"}


@pytest.fixture(scope="module")
def sv() -> SchemaView:
    return SchemaView(str(SCHEMA))


@pytest.fixture(scope="module")
def core() -> SchemaView:
    return SchemaView(str(CORE_SCHEMA))


def _annotation(element, key: str) -> str | None:
    return element.annotations[key].value if key in element.annotations else None


def _derivation(element) -> str | None:
    return _annotation(element, "sepio_derivation_type")


def _slots(cls) -> dict:
    return {**(cls.slot_usage or {}), **(cls.attributes or {})}


def test_core_is_the_pinned_canonical_copy():
    """sepio_core.yaml is byte-identical to the SEPIO core at the pinned commit."""
    assert hashlib.sha256(CORE_SCHEMA.read_bytes()).hexdigest() == CORE_SHA256


def test_composed_schema_is_current():
    assert SCHEMA.read_text() == build(), "run: just gen-schema"


def test_core_type_is_the_type_designator(core):
    """The core declares `type` once, as the type designator every class inherits."""
    assert core.get_slot("type").designates_type


def test_all_slots_are_snake_case(sv):
    """Slots are snake_case; classes stay CamelCase."""
    for name in sv.all_classes():
        assert name[0].isupper(), name
        for slot in sv.class_induced_slots(name):
            assert SNAKE.match(slot.name), f"{name}.{slot.name}"


def test_schema_is_closed(sv):
    """Every parent, mixin and range is defined in the schema: no import of the core is needed."""
    assert set(sv.schema.imports) == {"linkml:types"}
    known = set(sv.all_classes()) | set(sv.all_enums()) | set(sv.all_types())
    for name, cls in sv.all_classes().items():
        assert {cls.is_a, *cls.mixins} - {None} <= known, name
        for slot in sv.class_induced_slots(name):
            ranges = {slot.range, *(a.range for a in slot.any_of)} - {None}
            assert ranges <= known, f"{name}.{slot.name}: {ranges - known}"


def test_core_elements_keep_their_definitions(sv, core):
    """A class or slot taken from the core has the core description, whatever SIEVE narrows."""
    shared = set(sv.all_classes()) & set(core.all_classes())
    assert len(shared) > 20
    for name in shared:
        ours, theirs = sv.get_class(name), core.get_class(name)
        assert (ours.description, ours.is_a) == (theirs.description, theirs.is_a), name
        for slot_name, slot in (theirs.attributes or {}).items():
            if slot_name in ours.attributes:
                assert ours.attributes[slot_name].description == slot.description, f"{name}.{slot_name}"


def test_reused_classes_are_identical_to_the_core():
    """`reused` means unchanged, apart from URIs, annotations and slots listed as omitted."""
    ours = yaml.safe_load(SCHEMA.read_text())["classes"]
    theirs = yaml.safe_load(CORE_SCHEMA.read_text())["classes"]

    def content(cls: dict, omitted: list[str]) -> dict:
        kept = {k: v for k, v in cls.items() if k not in ("annotations", "class_uri", "definition_uri", "implements", "attributes")}
        slots = {
            name: {k: v for k, v in (slot or {}).items() if k != "slot_uri"}
            for name, slot in (cls.get("attributes") or {}).items()
            if name not in omitted
        }
        return {**kept, "attributes": slots}

    reused = [n for n in ours if n in theirs and ours[n]["annotations"]["sepio_derivation_type"] == "reused"]
    assert reused
    for name in reused:
        omitted = ours[name]["annotations"].get("sepio_omitted_slots", "").split()
        assert content(ours[name], omitted) == content(theirs[name], omitted), name


def test_omitted_core_slots_are_optional_and_explained(sv, core):
    for name, slots in yaml.safe_load(PROFILE.read_text())["omit"].items():
        for slot, reason in slots.items():
            assert reason.strip()
            assert not core.induced_slot(slot, name).required, f"{name}.{slot}"
            assert slot not in sv.class_slots(name), f"{name}.{slot}"


def _core_ancestor(sv: SchemaView, core: SchemaView, name: str) -> str | None:
    return next((a for a in sv.class_ancestors(name, mixins=False) if a in core.all_classes()), None)


def test_every_class_states_its_relation_to_the_core(sv, core):
    for name, cls in sv.all_classes().items():
        expected = {"reused", "refined"} if name in core.all_classes() else {"specialized"}
        assert _derivation(cls) in expected, name
        if name not in core.all_classes() and not cls.mixin:
            assert _core_ancestor(sv, core, name), f"{name} has no SEPIO core ancestor"


def test_specialised_class_names_end_in_a_core_parent(sv, core):
    """SEPIO naming: a subclass name ends in the name of a parent.

    The resolution results have the names proposed in the SEPIO review; containers and
    small helper structures are named by what they are.
    """
    named_by_role = {"EvidencePacket", "EvidencePacketCollection", "SieveRegistry", "AppliedRule", "ClaimPrior", "StrengthBand", "ReviewBand"}
    results = {"ClaimResolutionResult", "ConceptResolutionResult", "ResolutionStepResult"}
    for name, cls in sv.all_classes().items():
        if name in core.all_classes() or cls.mixin or name in named_by_role | results:
            continue
        assert any(name.endswith(a) for a in sv.class_ancestors(name)[1:]), name


def test_every_profile_class_has_a_tier(sv, core):
    """Foundation or peripheral, so the model can be reviewed in stages."""
    refined = set(yaml.safe_load(PROFILE.read_text())["refine"])
    for name in refined | (set(sv.all_classes()) - set(core.all_classes())):
        assert _annotation(sv.get_class(name), "tier") in ("foundation", "peripheral"), name


CORE = SchemaView(str(CORE_SCHEMA))


def _values(sv: SchemaView, enum: str) -> set[str]:
    """The permissible values of an enum (none if there is no such enum)."""
    found = sv.get_enum(enum)
    return set(found.permissible_values) if found else set()


def _narrows(sv: SchemaView, core_range: str, profile_range: str) -> bool:
    if core_range == profile_range or core_range in STRING_LIKE | {"Any"}:
        return True
    if core_range in sv.all_types() or profile_range in sv.all_types():
        return False
    if core_range in CORE.all_enums():
        return _values(sv, profile_range) <= _values(CORE, core_range)
    return profile_range in sv.class_descendants(core_range)


def _ranges(slot) -> set[str]:
    """The alternatives of a union, or the single range."""
    return {a.range for a in slot.any_of if a.range} or {slot.range or "string"}


def _deviations(sv: SchemaView) -> set[tuple[str, str]]:
    return {(n, s) for n, c in sv.all_classes().items() for s, slot in _slots(c).items() if _derivation(slot) == "deviation"}


def test_only_the_agreed_deviations(sv):
    """Literal objects are the one slot that does not conform; each deviation says why."""
    found = _deviations(sv)
    assert ("Statement", "object") in found
    assert {slot for _, slot in found} == {"object"}
    assert _annotation(sv.get_class("Statement").attributes["object"], "deviation_reason")


def test_inherited_slots_only_narrow(sv, core):
    """Every slot that comes from the core keeps or narrows its range, keeps its
    cardinality and never relaxes `required`, unless it is a declared deviation."""
    for name, cls in sv.all_classes().items():
        ancestor = _core_ancestor(sv, core, name)
        if cls.mixin or ancestor is None:
            continue
        core_slots = {s.name: s for s in core.class_induced_slots(ancestor)}
        for slot in sv.class_induced_slots(name):
            base = core_slots.get(slot.name)
            if base is None or (ancestor, slot.name) in _deviations(sv):
                continue
            where = f"{name}.{slot.name}"
            for ours in _ranges(slot):
                assert any(_narrows(sv, theirs, ours) for theirs in _ranges(base)), (where, _ranges(base), ours)
            assert bool(base.multivalued) == bool(slot.multivalued), where
            assert not (base.required and not slot.required), where


def test_slots_added_to_core_classes_are_marked(sv, core):
    for name in set(sv.all_classes()) & set(core.all_classes()):
        core_slots = set(core.class_slots(name))
        for slot_name, slot in _slots(sv.get_class(name)).items():
            if slot_name not in core_slots:
                assert _derivation(slot) == "extension", f"{name}.{slot_name}"


def test_local_slots_state_their_derivation(sv, core):
    """A slot on a SIEVE class refines a core slot, derives from one or is an extension."""
    for name in set(sv.all_classes()) - set(core.all_classes()):
        cls = sv.get_class(name)
        for slot_name, slot in (cls.slot_usage or {}).items():
            assert _derivation(slot) == "refined", f"{name}.{slot_name}"
        for slot_name, slot in (cls.attributes or {}).items():
            assert _derivation(slot) == ("derived" if _annotation(slot, "sepio_source_slot") else "extension"), f"{name}.{slot_name}"


def test_derived_slots_name_their_core_slot(sv, core):
    """Results named by what they hold specialise data_items; named qualifiers specialise qualifier."""
    found = {}
    for name in sv.all_classes():
        for slot_name, slot in _slots(sv.get_class(name)).items():
            source = _annotation(slot, "sepio_source_slot")
            if source:
                core_class, core_slot = source.split(".")
                assert core_slot in core.class_slots(core_class), source
                found.setdefault(source, set()).add(slot_name)
    assert found == {
        "StudyResult.data_items": {"resolved_value", "output_value", "mapping_predicate", "quality_category", "confidence"},
        "Statement.qualifier": {
            "obsolescence_reason", "scheduled_obsoletion_date", "object_obsolete_in_source_version", "preferred", "valid_direction",
        },
    }


def test_maturity_is_stated(sv, core):
    """New and changed elements are Draft, candidates Exploratory; no other wording."""
    exploratory = {n for n, c in sv.all_classes().items() if c.status == "Exploratory"}
    assert exploratory == {"MetaclassStatement", "ValueSetMembershipStatement"}
    for name in set(sv.all_classes()) - set(core.all_classes()) - exploratory:
        assert sv.get_class(name).status == "Draft", name
    for name in set(sv.all_enums()) - set(core.all_enums()):
        assert sv.get_enum(name).status == "Draft", name
    for name in sv.all_classes():
        for slot_name, slot in _slots(sv.get_class(name)).items():
            if _derivation(slot) in ("extension", "derived", "deviation"):
                assert slot.status == "Draft", f"{name}.{slot_name}"


def test_conforming_classes_implement_the_core(sv, core):
    """`implements` is claimed only where the class does not deviate."""
    deviating = {name for name, _ in _deviations(sv)} | {n for n, c in sv.all_classes().items() if _annotation(c, "deviation_reason")}
    assert deviating & set(core.all_classes()) == {"Statement", "EvidenceLine"}
    for name in set(sv.all_classes()) & set(core.all_classes()):
        expected = [] if name in deviating or name == "Any" else [f"sepio-model:{name}"]
        assert list(sv.get_class(name).implements) == expected, name


def test_enum_names_end_in_enum(sv):
    assert all(name.endswith("Enum") for name in sv.all_enums())


def test_jsonschema_generates(sv):
    assert JsonSchemaGenerator(str(SCHEMA)).serialize()


def test_pydantic_generates_and_imports(tmp_path):
    target = tmp_path / "profile_models.py"
    target.write_text(generate_pydantic(SCHEMA))
    spec = importlib.util.spec_from_file_location("profile_models", target)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["profile_models"] = module
    spec.loader.exec_module(module)
    assert issubclass(module.SynonymStatement, module.Statement)


def test_checked_in_models_are_current():
    committed = (ROOT / "src" / "sieve" / "datamodel" / "sieve_models.py").read_text()
    assert committed == generate_pydantic(SCHEMA), "run: just gen-pydantic"
