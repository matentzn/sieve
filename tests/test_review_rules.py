"""Rules added from the SEPIO review (specs/2026-12-28-sepio-review-coverage.md).

Each test names the acceptance test of the review (T01 to T26) it covers.
"""

import copy
import json
from pathlib import Path

import pytest

from sieve.datamodel.sieve_models import EvidencePacket
from sieve.inclusion_score import band_for, score_packet
from sieve.migrate import strength_bands
from sieve.packet_items import find_item
from sieve.profile_checks import check_packet, check_packets
from tests.profile_support import load_yaml, schema_errors

DATA = Path(__file__).parent / "data" / "profile" / "valid"


def _codes(packet: dict, severity: str = "ERROR") -> set[str]:
    return {i.code for i in check_packet(packet) if i.severity == severity}


def _packet(name: str) -> dict:
    return load_yaml(DATA / f"{name}.yaml")


@pytest.fixture
def spoan() -> dict:
    return _packet("c003_spoan_synonym_policy")


@pytest.fixture
def cftr() -> dict:
    return _packet("c007_cf_cftr_panel")


@pytest.fixture
def lecd() -> dict:
    return _packet("c003_lecd_multi_item_lines")


@pytest.fixture
def q90() -> dict:
    return _packet("c006_down_syndrome_icd10cm_batch")


@pytest.fixture
def nested() -> dict:
    return _packet("c003_spoan_nested_correction")


# ------------------------------------------------------------ evidence (T05 to T07)


def test_direct_evidence_follows_the_matrix(q90):
    """T06: has_evidence is held to the claim-evidence matrix, like the items of a line."""
    passage = copy.deepcopy(find_item(_packet("c007_cf_cftr_panel"), "sieve:tp/pmid-20301428-1"))
    q90["statement"]["has_evidence"] = [passage]
    assert "EVIDENCE_NOT_PERMITTED" in _codes(q90)


def test_document_cited_by_the_claim_follows_the_matrix(q90):
    """T06: a mapping claim has no permitted documents, wherever it cites one."""
    q90["reference_snapshot"]["documents"] = [{"id": "PMID:1", "type": "Document", "subtype": {"code": "sieve:publication"}}]
    q90["statement"]["evidence_sources"] = ["PMID:1"]
    assert "EVIDENCE_NOT_PERMITTED" in _codes(q90)


def test_direct_evidence_stands_without_lines(q90):
    """T05: direct evidence needs no line and no prior claim."""
    record = find_item(q90, "ICD10CM:Q90")
    q90["statement"]["has_evidence"] = [record]
    q90["statement"]["has_evidence_lines"] = []
    assert _codes(q90) == set()


def test_direct_evidence_is_not_counted_twice(q90):
    """T06: an item that is also in a line adds nothing to S."""
    before = score_packet(q90).s
    q90["statement"]["has_evidence"] = [copy.deepcopy(find_item(q90, "ICD10CM:Q90"))]
    assert score_packet(q90).s == before
    assert _codes(q90) == set()


def test_passage_comes_from_a_permitted_kind_of_document(cftr):
    """T07: an excerpt does not get around the matrix. C007 takes guidelines, C003 does not."""
    passage = find_item(cftr, "sieve:tp/pmid-20301428-1")
    passage["reported_in"][0]["subtype"] = {"code": "sieve:guideline"}
    assert "EVIDENCE_NOT_PERMITTED" not in _codes(cftr)
    cftr["statement"]["type"] = "SynonymStatement"
    cftr["statement"]["object"] = "x"
    assert "EVIDENCE_NOT_PERMITTED" in _codes(cftr)


def test_line_rests_on_something(spoan):
    """T09: a resolution result says how a claim was read; a line cannot rest on it alone."""
    line = spoan["statement"]["has_evidence_lines"][0]
    line["has_evidence_items"] = [i for i in line["has_evidence_items"] if i["type"] == "ClaimResolutionResult"]
    assert "LINE_WITHOUT_EVIDENCE" in _codes(spoan)
    del line["has_evidence_items"]
    assert "LINE_WITHOUT_EVIDENCE" in _codes(spoan)
    line["evidence_item_sources"] = ["infores:omim"]
    assert "LINE_WITHOUT_EVIDENCE" not in _codes(spoan)


def test_expert_line_may_rest_on_expertise(cftr):
    """D-049: a person's own judgement can be a line, but one that cites nothing is flagged."""
    line = cftr["statement"]["has_evidence_lines"][0]
    line.pop("has_evidence_items", None)
    line.pop("evidence_item_sources", None)
    (act,) = line["interpretation_activities"]
    for method, severity in (("EXPERT_JUDGEMENT", "WARNING"), ("CONSENSUS_PANEL", "WARNING"), ("LLM_JUDGEMENT", "ERROR")):
        act["method_type"] = method
        found = {i.severity for i in check_packet(cftr) if i.code == "LINE_WITHOUT_EVIDENCE"}
        assert found == {severity}, method


def test_uncited_ai_line_is_kept_but_not_scored(spoan):
    """T06: an AI review that names none of its sources stays on record, flagged, and does not count."""
    line = spoan["statement"]["has_evidence_lines"][0]
    del line["has_evidence_items"]
    line["interpretation_activities"][0]["method_type"] = "LLM_JUDGEMENT"
    assert "LINE_WITHOUT_EVIDENCE" in _codes(spoan)
    line["data_quality_flags"] = ["NO_SOURCE_CITED"]
    assert schema_errors(spoan) == []
    assert "LINE_WITHOUT_EVIDENCE" in _codes(spoan, "WARNING") - _codes(spoan)
    assert score_packet(spoan).sum_w == 0


# ---------------------------------------------------------- resolution (T09 to T11)


def _concept(packet: dict) -> dict:
    return find_item(packet, "sieve:ca/omim-609541-syn#resolution")["component_result"][0]


def test_a_record_can_be_resolved(q90):
    """T09: the focus is a claim, a passage or a record."""
    items = q90["statement"]["has_evidence_lines"][1]["has_evidence_items"]
    concept = copy.deepcopy(_concept(_packet("c003_spoan_synonym_policy")))
    concept.update(id="sieve:chain/q90", source_value="ICD10CM:Q90", resolved_value="MONDO:0008608")
    del concept["source_data_set"]
    items.append({"id": "ICD10CM:Q90#resolution", "type": "ClaimResolutionResult", "focus": "ICD10CM:Q90", "component_result": [concept]})
    assert schema_errors(q90) == []
    assert _codes(q90) == set()


@pytest.mark.parametrize("outcome", ["AMBIGUOUS", "INCOMPLETE", "FAILED"])
def test_failed_resolution_has_no_result(spoan, outcome):
    """T10: a resolution that did not succeed says so and gives no value."""
    concept = _concept(spoan)
    concept["resolution_outcome"] = outcome
    assert "RESOLUTION_OUTCOME" in _codes(spoan)
    del concept["resolved_value"]
    line = spoan["statement"]["has_evidence_lines"][0]
    line["data_quality_flags"] = ["IDENTIFIER_UNRESOLVED"]
    assert schema_errors(spoan) == []
    assert _codes(spoan) == set()


def test_successful_resolution_has_a_result(spoan):
    del _concept(spoan)["resolved_value"]
    assert "RESOLUTION_OUTCOME" in _codes(spoan)


def test_unresolved_evidence_is_flagged(spoan):
    """T10: a line whose claim could not be linked must not count."""
    concept = _concept(spoan)
    concept["resolution_outcome"] = "FAILED"
    del concept["resolved_value"]
    assert "UNRESOLVED_EVIDENCE" in _codes(spoan)
    line = spoan["statement"]["has_evidence_lines"][0]
    line["data_quality_flags"] = ["IDENTIFIER_UNRESOLVED"]
    assert "UNRESOLVED_EVIDENCE" not in _codes(spoan)
    assert score_packet(spoan).lines[0].w == 0


def _chain(packet: dict) -> dict:
    """The two-step resolution of the CFTR passage."""
    return next(c for i in packet["statement"]["has_evidence_lines"][1]["has_evidence_items"]
                if i["type"] == "ClaimResolutionResult" for c in i["component_result"])


def test_steps_end_at_the_one_that_failed(cftr):
    """T10: extraction worked, grounding did not: the result failed too, and nothing follows."""
    concept = _chain(cftr)
    first, last = concept["component_result"]
    for result in (last, concept):
        result["resolution_outcome"] = "FAILED"
    del last["output_value"], concept["resolved_value"]
    cftr["statement"]["has_evidence_lines"][1]["data_quality_flags"] = ["IDENTIFIER_UNRESOLVED"]
    assert schema_errors(cftr) == []
    assert _codes(cftr) == set()
    del concept["resolution_outcome"]
    concept["resolved_value"] = "HGNC:1884"
    assert "RESOLUTION_OUTCOME" in _codes(cftr)
    first["resolution_outcome"] = "FAILED"
    del first["output_value"]
    assert "RESOLUTION_OUTCOME" in _codes(cftr)


def test_quality_category_fits_the_step(spoan):
    """T11: a grounding quality on a normalisation is wrong."""
    _concept(spoan)["quality_category"] = "grounding_curated"
    assert "QUALITY_CATEGORY" in _codes(spoan)


def test_confidence_is_the_product_of_the_steps(cftr):
    """T11: the confidence of a result follows from its steps."""
    concept = _chain(cftr)
    concept.update(confidence=0.123, confidence_basis="MEASURED")
    assert "RESOLUTION_CONFIDENCE" in _codes(cftr)


def test_a_step_without_confidence_is_not_perfect(cftr):
    """T11: with a step unrated, the result has no confidence."""
    concept = _chain(cftr)
    concept.update(confidence=1.0, confidence_basis="DETERMINISTIC")
    concept["component_result"][0].pop("confidence", None)
    concept["component_result"][0].pop("confidence_basis", None)
    assert "RESOLUTION_CONFIDENCE" in _codes(cftr)


def test_resolved_qualifier_is_named(spoan):
    """T09: a claim can have several qualifiers, so a resolved one is named."""
    concept = _concept(spoan)
    concept["claim_element"] = "qualifier"
    assert schema_errors(spoan) == []
    assert "QUALIFIER_NAME" in _codes(spoan)
    concept["qualifier_name"] = "valid_direction"
    assert "QUALIFIER_NAME" not in _codes(spoan)


def test_applied_rule_is_versioned(spoan):
    """T10: a rule applied in a step can be identified."""
    _concept(spoan)["applied_rules"] = [{"name": "strip plural", "rule_id": "sieve:rule/strip-plural", "version": "2", "certainty": 0.9}]
    assert schema_errors(spoan) == []


# ------------------------------------------------------- intervals and chains (T07, T19)


def test_text_offsets_are_ordered(cftr):
    passage = find_item(cftr, "sieve:tp/pmid-20301428-1")
    passage["text_location"] = {"start_offset": 20, "end_offset": 20}
    assert "INTERVAL" in _codes(cftr)
    passage["text_location"]["end_offset"] = 21
    assert "INTERVAL" not in _codes(cftr)


def test_validity_period_is_ordered(spoan):
    rating = spoan["reference_snapshot"]["resources"][0]["assessments"][0]
    rating["valid_to"] = "2025-12-31"
    assert "INTERVAL" in _codes(spoan)
    rating["valid_to"] = rating["valid_from"]
    assert "INTERVAL" not in _codes(spoan)


def test_line_is_confirmed_after_it_was_attached(spoan):
    spoan["statement"]["has_evidence_lines"][0]["last_confirmed"] = "2018-01-01"
    assert "INTERVAL" in _codes(spoan)


def _retrieval(packet: dict, *steps: tuple[str, str | None, bool]) -> None:
    """Give every copy of the OMIM record a retrieval path of (resource, upstream, ingest source)."""
    sources = [
        {"id": f"OMIM:609541@{r}", "source_resource": r, "is_ingest_source": ingest, "retrieval_date": "2026-10-02",
         **({"immediate_upstream_resource": up} if up else {})}
        for r, up, ingest in steps
    ]
    known = packet["reference_snapshot"]["resources"]
    for resource, _, _ in steps:
        if resource not in {r["id"] for r in known}:
            known.append({"id": resource, "type": "InformationResource", "resource_id": resource, "label": resource, "default_role": "aggregator source"})
    records = [packet["statement"]["origin"][0]["source_item"],
               packet["statement"]["has_evidence_lines"][0]["has_evidence_items"][0]["reported_in"][0]]
    for record in records:
        record["record_metadata"]["record_retrieval_sources"] = copy.deepcopy(sources)


def test_retrieval_path(spoan):
    """T19: OMIM, read through an aggregator."""
    _retrieval(spoan, ("infores:aggregator", "infores:omim", True), ("infores:omim", None, False))
    assert schema_errors(spoan) == []
    assert _codes(spoan) == set()


@pytest.mark.parametrize("steps", [
    [("infores:a", "infores:b", True), ("infores:b", "infores:a", False)],  # a cycle
    [("infores:a", "infores:b", True)],  # an upstream resource without its own entry
    [("infores:a", "infores:b", True), ("infores:b", None, False), ("infores:b", None, False)],  # which b?
], ids=["cycle", "missing", "ambiguous"])
def test_broken_retrieval_path(spoan, steps):
    _retrieval(spoan, *steps)
    assert "RETRIEVAL_CHAIN" in _codes(spoan)


# ------------------------------------------------------------- line lifecycle (T12, T13)


def test_supersession_has_no_cycle(nested):
    lines = nested["statement"]["has_evidence_lines"]
    new = next(line for line in lines if line.get("supersedes"))
    old = next(line for line in lines if line["id"] == new["supersedes"][0])
    assert "SUPERSESSION_CYCLE" not in _codes(nested)
    old["supersedes"] = [new["id"]]
    assert "SUPERSESSION_CYCLE" in _codes(nested)


def test_invalidation_is_recorded(nested):
    """T12: an invalidated line says who invalidated it, when and why."""
    old = next(line for line in nested["statement"]["has_evidence_lines"] if line.get("validity") == "INVALIDATED")
    del old["status_changes"]
    assert "STATUS_CHANGE" in _codes(nested)


def test_stacking_needs_a_policy(lecd):
    """T13: how a higher-order line counts is chosen, never assumed."""
    del lecd["reference_snapshot"]["aggregation_rules"][0]["stacked_lines"]
    assert "STACKING_POLICY" in _codes(lecd)
    with pytest.raises(ValueError, match="stacked_lines"):
        score_packet(lecd)


def test_no_policy_needed_without_stacked_lines(spoan):
    del spoan["reference_snapshot"]["aggregation_rules"][0]["stacked_lines"]
    assert _codes(spoan) == set()
    assert score_packet(spoan).s


# ----------------------------------------------------------------- scoring (T14, T15)

BANDS = [
    {"label": "strong", "minimum_score": 0.8},
    {"label": "moderate", "minimum_score": 0.4, "maximum_score": 0.8},
    {"label": "weak", "maximum_score": 0.4},
]


@pytest.mark.parametrize("s,label", [(1.0, "strong"), (0.8, "strong"), (0.7999, "moderate"), (0.4, "moderate"), (0.3999, "weak"), (0.0, "weak"), (-1.0, "weak")])
def test_band_edges(s, label):
    """T14: the lower bound belongs to the band, the upper one to the next."""
    assert band_for(s, BANDS) == label


def test_text_bands_convert():
    assert strength_bands(["strong >= 0.8", "moderate >= 0.4", "weak < 0.4"]) == BANDS


@pytest.mark.parametrize("change", [{"maximum_score": 0.9}, {"maximum_score": 0.7}], ids=["overlap", "gap"])
def test_bands_meet(spoan, change):
    rule = spoan["reference_snapshot"]["aggregation_rules"][0]
    assert rule["strength_bands"] == BANDS
    rule["strength_bands"][1].update(change)
    assert "STRENGTH_BANDS" in _codes(spoan)


@pytest.mark.parametrize("s,direction,ok", [(1.0, "supports", True), (0.0, "neutral", True), (-1.0, "disputes", True),
                                            (0.0, "supports", False), (-0.1, "supports", False), (None, None, True)])
def test_score_and_direction(spoan, s, direction, ok):
    """T14: zero is neutral; an absent score has no direction to check."""
    claim = spoan["statement"]
    claim["assertion_decisions"] = []
    claim.update(inclusion_score=s, direction=direction)
    for slot in ("inclusion_score", "direction"):
        if claim[slot] is None:
            del claim[slot]
    assert ("DIRECTION_SIGN" not in _codes(spoan)) == ok


def test_supplier_is_not_the_rated_source(spoan):
    """T15: a record read through an aggregator has the quality of the source that maintains it."""
    before = score_packet(spoan).lines[0].q
    _retrieval(spoan, ("infores:aggregator", "infores:omim", True), ("infores:omim", None, False))
    aggregator = next(r for r in spoan["reference_snapshot"]["resources"] if r["id"] == "infores:aggregator")
    aggregator["assessments"] = [{"assessment_type": "source_quality", "assessment_score": 1.0, "valid_from": "2020-01-01"}]
    assert score_packet(spoan).lines[0].q == before


def test_later_rating_does_not_apply(spoan):
    """T15: the rating valid at the interpretation counts, not a newer one."""
    before = score_packet(spoan).lines[0].q
    spoan["reference_snapshot"]["resources"][0]["assessments"].append(
        {"assessment_type": "source_quality", "assessment_score": 0.1, "valid_from": "2027-01-01"})
    assert score_packet(spoan).lines[0].q == before


# --------------------------------------------------------------- decisions (T17)


@pytest.fixture
def policy(spoan) -> dict:
    return spoan["reference_snapshot"]["policies"][0]


@pytest.fixture
def decision(spoan) -> dict:
    return spoan["statement"]["assertion_decisions"][0]


def test_policy_covers_the_claim(spoan, policy):
    policy["scope_claim_types"] = ["MappingStatement"]
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)


def test_policy_covers_the_channel(spoan):
    spoan["statement"]["proposing_channel"] = "AI_AGENT"
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)


def test_policy_threshold_is_met(spoan, decision):
    decision["inclusion_score"] = 0.79
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)
    decision["inclusion_score"] = 0.8
    assert "POLICY_NOT_APPLICABLE" not in _codes(spoan)


def test_threshold_passed_is_the_policy_threshold(spoan, decision):
    decision["threshold_passed"] = 0.5
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)


def test_policy_pins_its_rules(spoan, policy):
    policy["uses_rules"] = []
    assert "POLICY_NOT_APPLICABLE" not in _codes(spoan)
    other = {**copy.deepcopy(spoan["reference_snapshot"]["aggregation_rules"][0]), "id": "sieve:rule/other", "claim_type": "MappingStatement"}
    spoan["reference_snapshot"]["aggregation_rules"].append(other)
    policy["uses_rules"] = ["sieve:rule/other"]
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)


def test_policy_is_approved_first(spoan, policy):
    policy["approval_date"] = "2026-10-21"
    assert "POLICY_NOT_APPLICABLE" in _codes(spoan)


def test_policy_is_approved_by_a_person(spoan, policy):
    policy["approved_by"] = "sieve:agent/policy-runner"
    assert "POLICY_APPROVER" in _codes(spoan)


def test_revoked_policy(spoan, policy):
    """T17: a decision before the revocation needs a new look; one after it was not allowed."""
    policy.update(revoked=True, revocation_date="2026-11-01")
    assert schema_errors(spoan) == []
    assert "POLICY_REVOKED" in _codes(spoan, "WARNING")
    policy["revocation_date"] = "2026-10-19"
    assert "POLICY_REVOKED" in _codes(spoan, "ERROR")


def test_decision_names_the_packet_version(spoan, decision):
    del decision["signed_packet_version"]
    assert "DECISION_BASIS" in _codes(spoan)


def test_decision_with_a_score_names_the_rule(spoan, decision):
    del decision["aggregation_rule"]
    assert "DECISION_BASIS" in _codes(spoan)


def test_batch_holds_the_packet(q90):
    """T17: the frozen result set has the packet version the decision was given on."""
    q90["reference_snapshot"]["batches"][0]["result_set"] = ["sieve:pkt/other@1"]
    assert "BATCH_MEMBERSHIP" in _codes(q90)


def test_spot_check_errors_have_a_denominator(q90):
    batch = q90["reference_snapshot"]["batches"][0]
    batch.update(spot_check_sample_size=5, spot_check_errors=6)
    assert schema_errors(q90) == []
    assert "SPOT_CHECK" in _codes(q90)
    batch["spot_check_errors"] = 1
    assert "SPOT_CHECK" not in _codes(q90)
    del batch["spot_check_sample_size"]
    assert "SPOT_CHECK" in _codes(q90)


def test_batch_entries_have_a_version(q90):
    q90["reference_snapshot"]["batches"][0]["result_set"] = ["sieve:pkt/no-version"]
    assert schema_errors(q90)


# --------------------------------------------------------------- packaging (T22)


def test_packet_version_differs_from_the_previous_one(spoan):
    spoan["previous_version"] = spoan["version"]
    assert "PACKET_VERSION" in _codes(spoan)


def test_packet_versions_are_unique(spoan, q90):
    assert [i for i in check_packets([spoan, q90]) if i.code == "DUPLICATE_PACKET"] == []
    newer = {**copy.deepcopy(spoan), "version": "2027-01-01", "previous_version": spoan["version"]}
    assert [i for i in check_packets([spoan, newer]) if i.code == "DUPLICATE_PACKET"] == []
    assert [i.code for i in check_packets([spoan, copy.deepcopy(spoan)]) if i.code == "DUPLICATE_PACKET"] == ["DUPLICATE_PACKET"]


@pytest.mark.parametrize("path", sorted(DATA.glob("*.yaml")), ids=lambda p: p.stem)
def test_packets_round_trip_through_the_python_models(path):
    """T22, T25: loading a packet into the generated models and writing it out loses nothing."""
    packet = load_yaml(path)
    model = EvidencePacket.model_validate(packet)
    written = model.model_dump_json(exclude_unset=True)
    assert json.loads(written) == json.loads(json.dumps(packet))
    assert json.loads(EvidencePacket.model_validate_json(written).model_dump_json(exclude_unset=True)) == json.loads(written)


def test_collection_states_how_it_was_encoded(spoan):
    """T21, T22: serialisation is recorded on the released artefact, with its status and previous version."""
    collection = {
        "id": "sieve:dump/2026-12-28",
        "type": "EvidencePacketCollection",
        "version": "2026-12-28",
        "encoding_specifications": ["sieve:method/statement-view-map"],
        "record_metadata": {
            "record_identifier": "https://example.org/dump/2026-12-28.yaml",
            "record_serialized_by": ["sieve:agent/concordance-pipeline"],
            "date_record_serialized": "2026-12-28",
        },
        "packets": [spoan],
    }
    assert schema_errors(collection, "EvidencePacketCollection") == []
    del collection["encoding_specifications"]
    assert schema_errors(collection, "EvidencePacketCollection")
