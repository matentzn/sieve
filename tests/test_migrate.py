"""Converting packets of the pre-2026-12-26 model (sieve.migrate)."""

import copy
from pathlib import Path

import pytest

from sieve.inclusion_score import score_packet
from sieve.migrate import MigrationError, migrate_packet
from sieve.packet_items import find_item
from tests.profile_support import load_yaml, packet_problems

DATA = Path(__file__).parent / "data"
OLD = sorted((DATA / "migrate").glob("*.yaml"))

# S of the old packets, computed with the scorer of the previous model (commit 7d94a10).
OLD_SCORES = {
    "c003_mds_competing_claim": 0.66392007651123,
    "c003_spoan_nested_correction": 0.722449551154493,
    "c003_synonym_05b667e04d79": 0.9802924889535375,
    "c004_subclass_02b02f03c22c": 0.9549347210871054,
    "c006_mapping_0008e99cabbb": 0.8075689165786143,
    "c007_cf_cftr_panel": 0.8261861339474802,
}


@pytest.mark.parametrize("path", OLD, ids=lambda p: p.stem)
def test_migrated_packet_is_valid_and_scores_the_same(path):
    packet = migrate_packet(load_yaml(path))
    assert packet_problems(packet) == []
    assert score_packet(packet).s == pytest.approx(OLD_SCORES[path.stem], abs=1e-12)


@pytest.fixture
def old() -> dict:
    return load_yaml(DATA / "migrate" / "c007_cf_cftr_panel.yaml")


@pytest.fixture
def new(old) -> dict:
    return migrate_packet(old)


def test_input_is_not_modified(old):
    before = copy.deepcopy(old)
    migrate_packet(old)
    assert old == before


def test_claim_is_typed_by_its_relation(new):
    statement = new["statement"]
    assert statement["type"] == "GeneticBasisStatement"
    assert statement["subject"] == {"code": "MONDO:0009061"}
    assert statement["object"] == {"code": "HGNC:1884"}
    assert new["reference_snapshot"]["aggregation_rules"][0]["claim_type"] == "GeneticBasisStatement"


def test_stored_score_is_kept_as_inclusion_score(old, new):
    assert new["statement"]["inclusion_score"] == old["statement"]["score"]
    assert "score" not in new["statement"]


def test_groundings_become_a_resolution_result_beside_the_passage(new):
    passage, resolution = new["statement"]["has_evidence_lines"][1]["has_evidence_items"]
    assert "groundings" not in passage
    assert resolution["type"] == "ClaimResolutionResult" and resolution["focus"] == passage["id"]
    (concept,) = resolution["component_result"]
    assert (concept["claim_element"], concept["source_value"], concept["resolved_value"]) == ("object", "CFTR", "HGNC:1884")
    assert [s["step_number"] for s in concept["component_result"]] == [1, 2]
    contribution = concept["component_result"][0]["contributions"][0]
    assert contribution["contributor"] == "sieve:agent/mondo-ai-extractor"


def test_one_step_resolution_is_folded(new):
    """c003: an id-to-id normalisation needs no separate step object."""
    packet = migrate_packet(load_yaml(DATA / "migrate" / "c003_spoan_nested_correction.yaml"))
    concept = find_item(packet, "sieve:ca/omim-609541-spoan#resolution")["component_result"][0]
    assert concept["resolution_type"] == "NORMALIZATION"
    assert "component_result" not in concept


def test_record_provenance(new):
    record = find_item(new, "OMIM:219700")
    assert record["type"] == "DataRecord" and record["maintained_in"] == "infores:omim"
    (retrieval,) = record["record_metadata"]["record_retrieval_sources"]
    assert retrieval["source_resource"] == "infores:omim"
    assert retrieval["source_dataset"] == "sieve:release/omim-2026-10-01"
    assert retrieval["retrieval_date"] == "2026-10-02"


def test_agents_and_resources_carry_assessments(new):
    snapshot = new["reference_snapshot"]
    omim = next(r for r in snapshot["resources"] if r["id"] == "infores:omim")
    assert omim["assessments"] == [
        {"assessment_type": "source_quality", "assessment_outcome": "high", "assessment_score": 0.9, "valid_from": "2026-01-01"}
    ]
    panel = next(a for a in snapshot["agents"] if a["id"] == "sieve:agent/clingen-panel-example")
    assert panel["assessments"][0]["assessment_scope"] == ["gene-disease"]


def test_document_item_becomes_a_source(old):
    """A cited document leaves the items, is cited by id and is kept in the snapshot."""
    document = {"id": "PMID:1", "type": "Publication", "resource": "infores:pubmed", "isbn": "978"}
    line = old["statement"]["has_evidence_lines"][0]
    line["has_evidence_items"] = [document]
    packet = migrate_packet(old)
    line = packet["statement"]["has_evidence_lines"][0]
    assert "has_evidence_items" not in line and line["evidence_item_sources"] == ["PMID:1"]
    assert packet["reference_snapshot"]["documents"] == [
        {
            "id": "PMID:1",
            "type": "Document",
            "identifiers": ["ISBN:978"],
            "subtype": {"code": "sieve:publication"},
            "record_metadata": {"record_resource": "infores:pubmed"},
        }
    ]


def test_bands_are_structured(old):
    old["reference_snapshot"]["batches"] = [{"id": "b", "type": "BatchSignOff", "review_bands": ["0.90-0.95 EYEBALLED"]}]
    snapshot = migrate_packet(old)["reference_snapshot"]
    assert snapshot["aggregation_rules"][0]["strength_bands"][0] == {"label": "definitive", "minimum_score": 0.9}
    assert snapshot["batches"][0]["review_bands"] == [{"minimum_score": 0.9, "maximum_score": 0.95, "review_depth": "EYEBALLED"}]


def test_disconnected_band_is_refused(old):
    old["reference_snapshot"]["aggregation_rules"][0]["strength_bands"] = ["strong >= 0.8", "weak < 0.4"]
    with pytest.raises(MigrationError, match="does not follow on"):
        migrate_packet(old)


def test_old_default_stacking_policy_is_stated(old):
    del old["reference_snapshot"]["aggregation_rules"][0]["stacked_lines"]
    assert migrate_packet(old)["reference_snapshot"]["aggregation_rules"][0]["stacked_lines"] == "CAP_AND_ADD"


def test_logical_definition_element_has_no_target(old):
    old["statement"].update(type="SubclassStatement", predicate={"code": "owl:equivalentClass"})
    with pytest.raises(MigrationError, match="equivalentClass"):
        migrate_packet(old)
