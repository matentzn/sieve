"""Example packets validate against the profile; profile constraints reject bad data."""

import copy
from pathlib import Path

import pytest
from linkml.validator import Validator
from linkml.validator.plugins import JsonschemaValidationPlugin
from linkml_runtime.utils.schemaview import SchemaView

from sieve.packet_items import find_item
from sieve.traceability import SCHEMA
from tests.profile_support import load_yaml

DATA = Path(__file__).parent / "data" / "profile"
VALID = sorted((DATA / "valid").glob("*.yaml"))


@pytest.fixture(scope="module")
def validator() -> Validator:
    sv = SchemaView(str(SCHEMA))
    sv.merge_imports()
    return Validator(sv.schema, validation_plugins=[JsonschemaValidationPlugin(closed=True)])


def _load(path: Path) -> dict:
    return load_yaml(path)


def _errors(validator: Validator, instance: dict, target: str = "EvidencePacket") -> list[str]:
    return [r.message for r in validator.validate(instance, target).results]


def _statement_errors(validator: Validator, packet: dict) -> list[str]:
    """Validate the packet's statement against its concrete claim-type class.

    Inside a packet the statement is polymorphic (anyOf over claim types), which hides
    the specific reason; validating it directly surfaces it.
    """
    statement = packet["statement"]
    return _errors(validator, statement, statement["type"])


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_packets(validator, path):
    assert _errors(validator, _load(path)) == []


def test_registry_validates(validator):
    assert _errors(validator, _load(DATA / "registry.yaml"), "SieveRegistry") == []


def test_examples_cover_four_claim_types():
    types = {_load(p)["statement"]["type"] for p in VALID}
    assert {"NegativeSubclassStatement", "SynonymStatement", "GeneticBasisStatement", "MappingStatement"} <= types


@pytest.fixture
def c005() -> dict:
    return _load(DATA / "valid" / "c005_down_syndrome_not_hereditary.yaml")


@pytest.fixture
def c003() -> dict:
    return _load(DATA / "valid" / "c003_spoan_synonym_policy.yaml")


def test_neutral_direction_rejected(validator, c005):
    """EINT.DIRECTION: lines either support or dispute."""
    c005["statement"]["has_evidence_lines"][0]["direction_of_evidence_provided"] = "neutral"
    assert any("neutral" in e for e in _errors(validator, c005))


def test_line_score_outside_shared_scale_rejected(validator, c005):
    """EINT.NUMERICAL_STRENGTH: line strength lives on a shared 0-1 scale."""
    c005["statement"]["has_evidence_lines"][0]["score_of_evidence_provided"] = 1.5
    assert any("1.5" in e for e in _statement_errors(validator, c005))


def test_inclusion_score_bounded(validator, c005):
    """PROV.ASSERTION.CONFIDENCE_SCORE: S is in [-1, 1]."""
    c005["statement"]["inclusion_score"] = -1.2
    assert any("-1.2" in e for e in _statement_errors(validator, c005))


def test_statement_requires_subject(validator, c005):
    """RCS.STRUCTURED_STATEMENT: SPO is on the Statement."""
    del c005["statement"]["subject"]
    assert any("subject" in e for e in _statement_errors(validator, c005))


def test_unknown_claim_type_rejected(validator, c005):
    c005["statement"]["type"] = "GeneDiseaseAssociation"
    assert _errors(validator, c005)


def test_line_requires_interpretation_act(validator, c005):
    """EINT.REQUIRED / PROV.INTERP.AGENT: every line records who interpreted it."""
    del c005["statement"]["has_evidence_lines"][0]["interpretation_activities"]
    assert any("interpretation_activities" in e for e in _errors(validator, c005))


def test_line_confidence_needs_basis(validator, c005):
    """PROV.SA.CONFIDENCE_SCORE: a confidence states its basis."""
    del c005["statement"]["has_evidence_lines"][0]["confidence_basis"]
    assert any("confidence_basis" in e for e in _statement_errors(validator, c005))


def test_step_confidence_needs_basis(validator, c005):
    claim = find_item(c005, "sieve:ca/doid-14250-isa-630#resolution")
    del claim["component_result"][0]["confidence_basis"]
    assert _errors(validator, c005)
    # Nested items are polymorphic; validate against the concrete type for the reason.
    assert any("confidence_basis" in e for e in _errors(validator, claim, claim["type"]))


def test_policy_never_auto_rejects(validator, c003):
    """PROV.ASSERTION.METHOD_TYPES / D-064: automated routes can only accept."""
    c003["statement"]["assertion_decisions"][0]["outcome"] = "REJECTED"
    assert any("ACCEPTED" in e for e in _statement_errors(validator, c003))


def test_policy_decision_names_its_policy(validator, c003):
    del c003["statement"]["assertion_decisions"][0]["policy"]
    assert any("policy" in e for e in _statement_errors(validator, c003))


def test_batch_decision_needs_review_depth(validator):
    packet = _load(DATA / "valid" / "c006_down_syndrome_icd10cm_batch.yaml")
    del packet["statement"]["assertion_decisions"][0]["review_depth"]
    assert any("review_depth" in e for e in _statement_errors(validator, packet))


def test_human_rejection_allowed(validator, c005):
    """EINT.CONTRADICTION / D-053: a human may reject; the packet is kept."""
    decision = copy.deepcopy(c005["statement"]["assertion_decisions"][-1])
    decision.update(id="sieve:dec/ds-excl-reject", outcome="REJECTED")
    c005["statement"]["assertion_decisions"].append(decision)
    assert _errors(validator, c005) == []


def test_text_passage_requires_creation_provenance(validator):
    """PROV.EI.EXECUTION / D-057: created records carry who / when / how."""
    packet = _load(DATA / "valid" / "c007_cf_cftr_panel.yaml")
    passage = find_item(packet, "sieve:tp/pmid-20301428-1")
    del passage["contributions"]
    assert _errors(validator, packet)
    assert any("contributions" in e for e in _errors(validator, passage, "TextPassage"))


def test_record_requires_record_metadata(validator, c005):
    """PROV.EI.RETRIEVAL_SOURCE / D-055: when and from which release a record was read."""
    record = find_item(c005, "DOID:14250")
    del record["record_metadata"]
    assert _errors(validator, c005)
    assert any("record_metadata" in e for e in _errors(validator, record, "DataRecord"))


def test_text_passage_derives_from_its_document_by_id(validator):
    """EINT.GROUPING / D-057: a passage states its dependence on the source document by id."""
    packet = _load(DATA / "valid" / "c007_cf_cftr_panel.yaml")
    find_item(packet, "sieve:tp/pmid-20301428-1")["derived_from"] = ["PMID:20301428"]
    assert _errors(validator, packet) == []


def test_evidence_items_are_not_ids(validator, c005):
    """Evidence is nested: an id in place of an item is rejected."""
    c005["statement"]["has_evidence_lines"][0]["has_evidence_items"] = ["sieve:ca/doid-14250-isa-630"]
    assert _errors(validator, c005)


@pytest.mark.parametrize("document", [{"id": "PMID:1", "type": "Document"}, {"id": "infores:omim", "type": "InformationResource", "default_role": "primary source"}])
def test_sources_are_not_evidence_items(validator, c005, document):
    """A document or resource is cited in evidence_item_sources, never nested as an item."""
    c005["statement"]["has_evidence_lines"][0]["has_evidence_items"].append(document)
    assert _errors(validator, c005)


PREDICATES = {
    "TermExistenceStatement": "IAO:0100001",
    "DefinitionStatement": "IAO:0000115",
    "SynonymStatement": "oboInOwl:hasExactSynonym",
    "SubclassStatement": "rdfs:subClassOf",
    "MappingStatement": "skos:exactMatch",
    "GeneticBasisStatement": "RO:0004003",
    "DiseaseCharacteristicStatement": "RO:0000053",
    "DiseaseFeatureStatement": "RO:0004029",
    "DiseaseLocationStatement": "RO:0004026",
    "InfectiousAgentStatement": "RO:0014001",
    "DiseaseTaxonStatement": "RO:0002162",
    "PredispositionStatement": "mondoRel:predisposes_towards",
    "SubsetMembershipStatement": "oboInOwl:inSubset",
    "ValueSetMembershipStatement": "sieve:memberOfRecordScope",
}


@pytest.mark.parametrize("claim_type", PREDICATES)
def test_schema_binds_predicate_and_object(validator, claim_type):
    """RCS.STRUCTURED_STATEMENT: the schema alone rejects a wrong predicate, a bare CURIE and a misplaced literal."""
    literal = claim_type in ("DefinitionStatement", "SynonymStatement")
    good, bad = ("text", {"code": "X:1"}) if literal else ({"code": "X:1"}, "X:1")
    claim = {"id": "sieve:st/x", "type": claim_type, "subject": {"code": "MONDO:1"},
             "predicate": {"code": PREDICATES[claim_type]}, "object": good}
    assert _errors(validator, claim, claim_type) == []
    assert _errors(validator, {**claim, "predicate": {"code": "owl:equivalentClass"}}, claim_type)
    assert _errors(validator, {**claim, "subject": "MONDO:1"}, claim_type)
    if claim_type != "TermExistenceStatement":  # literal or Coding, by predicate (profile check)
        assert _errors(validator, {**claim, "object": bad}, claim_type)


def test_metaclass_object_is_a_disease_kind(validator):
    claim = {"id": "sieve:st/x", "type": "MetaclassStatement", "subject": {"code": "MONDO:1"},
             "predicate": {"code": "sieve:isKindOfClass"}, "object": {"code": "sieve:grouping"}}
    assert _errors(validator, claim, "MetaclassStatement") == []
    assert _errors(validator, {**claim, "object": {"code": "sieve:other"}}, "MetaclassStatement")


def test_one_agent_performs_an_act(validator, c005):
    """D-046: a panel is one agent with participants, not several performers."""
    act = c005["statement"]["has_evidence_lines"][0]["interpretation_activities"][0]
    act["performed_by"] = act["performed_by"] * 2
    assert _errors(validator, c005)


def test_packet_has_no_item_lists(validator, c005):
    """Items live inside the lines that use them; there are no packet-level item lists."""
    c005["external_records"] = [find_item(c005, "DOID:14250")]
    assert _errors(validator, c005)


def test_packet_requires_reference_snapshot(validator, c005):
    """D-051: a packet carries a frozen snapshot of the reference data it uses."""
    del c005["reference_snapshot"]
    assert any("reference_snapshot" in e for e in _errors(validator, c005))
