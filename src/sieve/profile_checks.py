"""Profile constraints that LinkML validation cannot express.

linkml-validate (JSON Schema) covers ranges, enums, predicate value sets, cardinality
and the class rules in ``schema/sieve.yaml``. This module adds the checks that follow
references between packet objects or depend on the claim type:

- the claim-evidence matrix, declared as the ``permitted_evidence`` and
  ``permitted_sources`` annotations;
- nested evidence: copies of an item share its id and must be identical, and the
  links that stay ids (supersedes, derived_from, ...) resolve inside the packet;
- read coverage on document-based lines, methods on AI and rule-based lines;
- resolution results: next to the claim or passage they resolve, contiguous steps,
  grounding that reads a string; supersession; blind approvals;
- assessments: dated ratings, known outcomes, a quote check on every passage;
- the literal and namespace of a claim's object, and the sign of its score;
- competing claims (D-069): one disputing line per claim, only for exclusive claim
  types, and never an automated acceptance while it is live;
- self-containment (D-051) and unknown human agents;
- the WARNING-severity states of the Mondo decisions (D-011, D-029).

Every issue names the requirement it enforces, so a failure can be traced back to
the requirements workbook.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterator, Literal

from linkml_runtime.utils.schemaview import SchemaView

from sieve.packet_items import item_copies, items_by_id
from sieve.traceability import SCHEMA

Severity = Literal["ERROR", "WARNING"]

AUTOMATED_METHODS = {"LLM_JUDGEMENT", "RULE_BASED_STRENGTH"}
# Slots that only the packet's own claim may carry, never a prior claim.
CURATION_SLOTS = ("review_state", "assertion_decisions", "origin", "proposing_channel", "has_evidence_lines", "inclusion_score")
# Assessments that hold from a date on; the one valid at the time of an act applies.
DATED_ASSESSMENTS = {"source_quality", "agent_role", "agent_trust"}
OUTCOME_ENUMS = {"quote_verification": "VerificationOutcomeEnum", "resolution_review": "ResolutionReviewStatusEnum"}


@dataclass(frozen=True)
class Issue:
    """One profile violation (ERROR) or reviewable state (WARNING)."""

    severity: Severity
    code: str
    message: str
    requirement: str


@lru_cache(maxsize=1)
def _schema_view() -> SchemaView:
    return SchemaView(str(SCHEMA))


def _annotated_values(sv: SchemaView, claim_type: str, key: str) -> set[str]:
    """The space-separated values of annotation ``key`` on a claim type or its nearest ancestor."""
    for name in sv.class_ancestors(claim_type):
        annotations = sv.get_class(name).annotations or {}
        if key in annotations:
            return set(str(annotations[key].value).split())
    return set()


def permitted_evidence(sv: SchemaView, claim_type: str) -> set[str]:
    """Return the evidence-item classes permitted for a claim type (claim-evidence matrix).

    ``Statement`` stands for any structured prior claim (any claim type).

    >>> sorted(permitted_evidence(_schema_view(), "MappingStatement"))
    ['ComputationalScoreDataItem', 'DataRecord', 'Statement']
    """
    return _annotated_values(sv, claim_type, "permitted_evidence")


def permitted_sources(sv: SchemaView, claim_type: str) -> set[str]:
    """Return the document subtypes a line may cite as its source for a claim type.

    >>> sorted(permitted_sources(_schema_view(), "DefinitionStatement"))
    ['sieve:publication', 'sieve:web_page']
    """
    return _annotated_values(sv, claim_type, "permitted_sources")


@lru_cache(maxsize=1)
def _claim_types() -> frozenset[str]:
    """Every claim-type Statement class (the classes a prior claim can have)."""
    return frozenset(_schema_view().class_descendants("Statement"))


def _evidence_form(item_type: str) -> str:
    """The class a permitted_evidence entry names: claim types collapse to Statement."""
    return "Statement" if item_type in _claim_types() else item_type


def _claim_requirement(sv: SchemaView, claim_type: str) -> str:
    """The CT requirement (C00N) a claim-type class realises."""
    annotations = sv.get_class(claim_type).annotations or {}
    ids = str(annotations["requirements"].value).split() if "requirements" in annotations else []
    return next((i for i in ids if i.startswith("C0")), claim_type)


def _check_statement(sv: SchemaView, statement: dict, obsolete_terms: set[str]) -> Iterator[Issue]:
    claim_type = statement["type"]
    req = _claim_requirement(sv, claim_type)
    code = (statement.get("predicate") or {}).get("code")
    literal = isinstance(statement.get("object"), str)
    if claim_type == "TermExistenceStatement" and (literal != (code == "owl:deprecated") or (literal and statement["object"] != "true")):
        yield Issue("ERROR", "OBJECT_KIND", 'only owl:deprecated takes a literal, and it is "true"', req)
    namespaces = _annotated_values(sv, claim_type, "object_prefixes")
    if namespaces and statement["object"]["code"].split(":")[0] not in namespaces:
        yield Issue("WARNING", "OBJECT_NAMESPACE", f"{statement['object']['code']}: Mondo uses {sorted(namespaces)} here", req)

    score, direction = statement.get("inclusion_score"), statement.get("direction")
    if score is not None and direction and direction != ("supports" if score > 0 else "disputes" if score < 0 else "neutral"):
        yield Issue("ERROR", "DIRECTION_SIGN", f"direction {direction} does not match inclusion_score {score}", "PROV.ASSERTION.CONFIDENCE_SCORE")

    negated = bool(statement.get("negated"))
    if claim_type == "NegativeSubclassStatement" and not negated:
        yield Issue("ERROR", "NEGATION", "a NegativeSubclassStatement must have negated = true", "C005")
    if claim_type == "SubclassStatement" and negated:
        yield Issue("ERROR", "NEGATION", "a negated subclass claim must be a NegativeSubclassStatement", "C005")

    if claim_type == "MappingStatement":
        if statement.get("preferred") and code != "skos:exactMatch":
            yield Issue("ERROR", "PREFERRED_NOT_EXACT", "preferred is only valid on skos:exactMatch", "C006")
        if statement.get("object_obsolete_in_source_version") and statement["subject"]["code"] in obsolete_terms:
            yield Issue("WARNING", "OBSOLETE_TO_OBSOLETE", "both sides obsolete: flag for review and deletion", "C006")

    if claim_type == "DefinitionStatement":
        has_source = any(statement.get(s) for s in ("has_evidence_lines", "has_evidence", "evidence_sources", "origin"))
        if not has_source:
            yield Issue("WARNING", "DEFINITION_WITHOUT_SOURCE", "definition has no evidence and no origin (backlog)", "C002")

    for decision in statement.get("assertion_decisions") or []:
        if decision.get("review_depth") == "NONE" and decision.get("evidence_line"):
            yield Issue("ERROR", "BLIND_APPROVAL_EVIDENCE", f"{decision['id']}: a no-look approval adds no evidence", "PROV.ASSERTION.METHOD_TYPES")


def _lines(items: dict[str, dict]) -> dict[str, dict]:
    """Every evidence line in the packet: the statement's lines and those nested in higher-order lines."""
    return {i: item for i, item in items.items() if item["type"] == "EvidenceLine"}


def _documents(packet: dict, items: dict[str, dict]) -> dict[str, dict]:
    """Every Document in the packet by id, nested or only cited."""
    cited = (packet.get("reference_snapshot") or {}).get("documents") or []
    return {d["id"]: d for d in [*cited, *items.values()] if d["type"] == "Document"}


def _check_lines(sv: SchemaView, statement: dict, items: dict[str, dict], documents: dict[str, dict]) -> Iterator[Issue]:
    claim_type = statement["type"]
    lines = _lines(items)
    permitted, sources = permitted_evidence(sv, claim_type), permitted_sources(sv, claim_type)
    matrix_req = "MATRIX." + _claim_requirement(sv, claim_type)
    for line in lines.values():
        referenced = []
        for item in line.get("has_evidence_items") or []:
            item_type = item["type"]
            if item_type == "EvidenceLine":
                continue  # higher-order line (EINT.STACKING)
            if item_type == "ClaimResolutionResult":
                continue  # belongs to its focus, not evidence of its own
            referenced.append(_evidence_form(item_type))
            if _evidence_form(item_type) not in permitted:
                yield Issue("ERROR", "EVIDENCE_NOT_PERMITTED", f"{item_type} is not evidence for {claim_type}", matrix_req)
        cited = [documents[s] for s in line.get("evidence_item_sources") or [] if s in documents]
        for document in cited:
            subtype = (document.get("subtype") or {}).get("code")
            if subtype not in sources:
                yield Issue("ERROR", "EVIDENCE_NOT_PERMITTED", f"{document['id']}: a {subtype} is not a source for {claim_type}", matrix_req)

        if claim_type == "NegativeSubclassStatement" and line["direction_of_evidence_provided"] == "supports":
            if "Statement" in referenced:
                yield Issue("WARNING", "CONCORDANCE_DIRECTION", f"{line['id']}: a source asserting the positive subclass disputes", "MATRIX.C005")

        acts = line.get("interpretation_activities") or []
        if cited or "TextPassage" in referenced:
            for act in acts:
                if not (act.get("read_coverage") and act.get("access_status")):
                    yield Issue("ERROR", "READ_COVERAGE", f"{act['id']}: document-based line without read coverage / access status", "PROV.SA.EXECUTION")
                elif "NOT_RECORDED" in (act["read_coverage"], act["access_status"]):
                    yield Issue("WARNING", "READ_COVERAGE_NOT_RECORDED", f"{act['id']}: read coverage / access status not recorded", "PROV.SA.EXECUTION")
        for act in acts:
            if act.get("method_type") in AUTOMATED_METHODS and not act.get("specified_by"):
                yield Issue("ERROR", "METHOD_REQUIRED", f"{act['id']}: AI / rule-based interpretation without its method", "PROV.INTERP.METHODS")
        if any(act.get("method_type") == "RULE_BASED_STRENGTH" for act in acts) and not line.get("computed_by_rule"):
            yield Issue("ERROR", "METHOD_REQUIRED", f"{line['id']}: rule-based line without computed_by_rule", "PROV.INTERP.METHODS")

        for old in line.get("supersedes") or []:
            if old in lines and lines[old].get("validity", "VALID") != "INVALIDATED":
                yield Issue("ERROR", "SUPERSEDED_NOT_INVALIDATED", f"{old} is superseded by {line['id']} but still VALID", "EINT.FLAT_COLLAPSE")


def _check_copies(packet: dict) -> Iterator[Issue]:
    """Copies of a nested item share its id and must be identical (D-052: no drift)."""
    for item_id, copies in item_copies(packet).items():
        if any(c != copies[0] for c in copies[1:]):
            yield Issue("ERROR", "COPY_DIVERGENCE", f"{item_id}: its {len(copies)} copies are not identical", "EINT.REQUIRED")


def _id_links(packet: dict, items: dict[str, dict]) -> Iterator[tuple[str, str]]:
    """Yield (where, id) for every link that stays an id rather than a nested item."""
    statement = packet["statement"]
    for decision in statement.get("assertion_decisions") or []:
        if decision.get("evidence_line"):
            yield f"{decision['id']}.evidence_line", decision["evidence_line"]
    for item_id, item in items.items():
        for slot in ("supersedes", "derived_from"):
            for ref in item.get(slot) or []:
                if isinstance(ref, str):
                    yield f"{item_id}.{slot}", ref
        for change in item.get("status_changes") or []:
            if change.get("replacement_line"):
                yield f"{change['id']}.replacement_line", change["replacement_line"]


def _check_id_links(packet: dict, items: dict[str, dict]) -> Iterator[Issue]:
    for where, ref in _id_links(packet, items):
        if ref not in items:
            yield Issue("ERROR", "DANGLING_REFERENCE", f"{where}: {ref} is not an item or line in the packet", "EINT.REQUIRED")


CURIE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:\S+$")


def is_curie(value: str) -> bool:
    """True when ``value`` reads as a CURIE (prefix, colon, local id, no spaces).

    >>> is_curie("OMIM:609541"), is_curie("CFTR"), is_curie("type 2 diabetes mellitus")
    (True, False, False)
    """
    return bool(CURIE.match(value))


def _siblings(packet: dict, items: dict[str, dict]) -> Iterator[list[dict]]:
    """The groups of items that sit side by side: per line, and the direct evidence."""
    for line in _lines(items).values():
        yield line.get("has_evidence_items") or []
    yield packet["statement"].get("has_evidence") or []


def _concepts(items: dict[str, dict]) -> Iterator[dict]:
    """The ConceptResolutionResults of every ClaimResolutionResult."""
    for item in items.values():
        if item["type"] == "ClaimResolutionResult":
            yield from item["component_result"]


def _grounding_issue(where: str, resolution_type: str | None, value: Any) -> Iterator[Issue]:
    if resolution_type == "GROUNDING" and is_curie(str(value)):
        message = f"{where}: grounding reads a string, but {value!r} is an id (use NORMALIZATION)"
        yield Issue("ERROR", "GROUNDING_INPUT_IS_ID", message, "PROV.SA.METHOD_TYPES")


def _check_resolutions(packet: dict, items: dict[str, dict]) -> Iterator[Issue]:
    """A resolution sits next to what it resolves, and its steps connect source to target."""
    for group in _siblings(packet, items):
        resolvable = {i["id"] for i in group if i["type"] in _claim_types() or i["type"] == "TextPassage"}
        for item in group:
            if item["type"] == "ClaimResolutionResult" and item["focus"] not in resolvable:
                message = f"{item['id']}: its focus {item['focus']} is not a claim or passage next to it"
                yield Issue("ERROR", "RESOLUTION_FOCUS", message, "PROV.SA.EXECUTION")

    for concept in _concepts(items):
        yield from _grounding_issue(concept["id"], concept.get("resolution_type"), concept["source_value"])
        steps = concept.get("component_result") or []
        if [s["step_number"] for s in steps] != list(range(1, len(steps) + 1)):
            yield Issue("ERROR", "STEP_ORDER", f"{concept['id']}: steps are listed in order, numbered from 1", "PROV.SA.EXECUTION")
        value, before = concept["source_value"], "the source"
        for step in steps:
            yield from _grounding_issue(step["id"], step["resolution_type"], step["input_value"])
            if step["input_value"] != value:
                message = f"{concept['id']}: {before} gives {value!r} but {step['id']} reads {step['input_value']!r}"
                yield Issue("ERROR", "CHAIN_CONTIGUITY", message, "PROV.SA.EXECUTION")
            value, before = step["output_value"], step["id"]
        if steps and value != concept["resolved_value"]:
            message = f"{concept['id']}: resolved_value is {concept['resolved_value']!r} but {before} gives {value!r}"
            yield Issue("ERROR", "CHAIN_CONTIGUITY", message, "PROV.SA.EXECUTION")


def _check_assessments(sv: SchemaView, packet: dict, items: dict[str, dict]) -> Iterator[Issue]:
    snapshot = packet.get("reference_snapshot") or {}
    steps = [s for c in _concepts(items) for s in c.get("component_result") or []]
    registered = [e for key in SNAPSHOT_LISTS for e in snapshot.get(key) or []]
    for entry in [*items.values(), *_concepts(items), *steps, *registered]:
        assessments = entry.get("assessments") or []
        kinds = {a.get("assessment_type") for a in assessments}
        if entry["type"] == "TextPassage" and "quote_verification" not in kinds:
            yield Issue("ERROR", "QUOTE_NOT_CHECKED", f"{entry['id']}: a passage needs a quote_verification assessment", "PROV.EI.EXECUTION")
        for assessment in assessments:
            kind = str(assessment.get("assessment_type"))
            if kind in DATED_ASSESSMENTS and not assessment.get("valid_from"):
                yield Issue("ERROR", "ASSESSMENT_UNDATED", f"{entry['id']}: a {kind} assessment needs valid_from", "PROV.EI.QUALITY")
            if kind in OUTCOME_ENUMS:
                allowed = sv.get_enum(OUTCOME_ENUMS[kind]).permissible_values
                if assessment.get("assessment_outcome") not in allowed:
                    message = f"{entry['id']}: {assessment.get('assessment_outcome')} is not a {kind} outcome ({sorted(allowed)})"
                    yield Issue("ERROR", "ASSESSMENT_OUTCOME", message, "PROV.EI.EXECUTION")


def _check_sources(items: dict[str, dict], documents: dict[str, dict]) -> Iterator[Issue]:
    """Records say when and from where they were read; web pages have a URL."""
    for item in items.values():
        if item["type"] == "DataRecord" and not (item.get("record_metadata") or {}).get("record_retrieval_sources"):
            yield Issue("ERROR", "RETRIEVAL_SOURCE", f"{item['id']}: a record needs a retrieval source", "PROV.EI.RETRIEVAL_SOURCE")
    for document in documents.values():
        if (document.get("subtype") or {}).get("code") == "sieve:web_page" and not document.get("urls"):
            yield Issue("ERROR", "WEB_PAGE_URL", f"{document['id']}: a web page needs its url", "EI.CUSTOM.001")


REGISTRY_ROOTS = ("DataSource", "Agent", "Method", "BatchSignOffActivity")
SNAPSHOT_LISTS = ("resources", "datasets", "documents", "agents", "methods", "aggregation_rules", "policies", "batches")


@lru_cache(maxsize=1)
def _registry_classes() -> frozenset[str]:
    """Classes whose instances live in the registry and are referenced by id."""
    sv = _schema_view()
    return frozenset(c for root in REGISTRY_ROOTS for c in sv.class_descendants(root))


def registry_references(value: Any, cls: str, path: str = "") -> Iterator[tuple[str, str, str]]:
    """Yield (path, id, expected class) for every registry reference inside ``value``.

    Walks the instance along the schema: a string in a slot whose range is a registry
    class is a reference; a dict is an inlined object, walked as its own ``type`` (or
    the slot range when it has none).
    """
    sv = _schema_view()
    if isinstance(value, list):
        for i, v in enumerate(value):
            yield from registry_references(v, cls, f"{path}[{i}]")
        return
    if not isinstance(value, dict):
        return
    cls = value.get("type", cls)
    if cls not in sv.all_classes() or cls == "Any":
        return  # an untyped union (a claim's object) holds a Coding or a literal, no references
    for key, child in value.items():
        if key in ("id", "type") or str(key).startswith("_"):
            continue
        rng = sv.induced_slot(key, cls).range
        if rng not in sv.all_classes():
            continue
        children = child if isinstance(child, list) else [child]
        for i, c in enumerate(children):
            where = f"{path}.{key}" + (f"[{i}]" if isinstance(child, list) else "")
            if isinstance(c, str) and rng in _registry_classes():
                yield where, c, rng
            elif isinstance(c, dict):
                yield from registry_references(c, rng, where)


def _check_self_contained(sv: SchemaView, packet: dict) -> Iterator[Issue]:
    """Every registry reference resolves to the packet's snapshot, or, for a source, to a nested item."""
    snapshot = packet.get("reference_snapshot") or {}
    index = {item_id: item["type"] for item_id, item in items_by_id(packet).items()}
    index |= {entry["id"]: entry.get("type") for key in SNAPSHOT_LISTS for entry in snapshot.get(key) or []}
    for where, ref, expected in registry_references(packet, "EvidencePacket"):
        found = index.get(ref)
        if found is None:
            yield Issue("ERROR", "UNRESOLVED_REFERENCE", f"{where}: {ref} is not in the packet's reference_snapshot", "PROV.ASSERTION.METHODS")
        elif found not in sv.class_descendants(expected):
            yield Issue("ERROR", "UNRESOLVED_REFERENCE", f"{where}: {ref} is a {found}, expected a {expected}", "PROV.ASSERTION.METHODS")


AUTOMATED_ROUTES = {"DELEGATED_POLICY", "PROVIDER_AUTHORITY"}


def _check_competing_claims(packet: dict) -> Iterator[Issue]:
    """D-069: one disputing competing-claim line, only for exclusive claim types."""
    statement = packet["statement"]
    lines = statement.get("has_evidence_lines") or []
    competing = [
        line for line in lines
        if any(a.get("method_type") == "COMPETING_CLAIM" for a in line.get("interpretation_activities") or [])
    ]
    live = [line for line in competing if line.get("validity", "VALID") != "INVALIDATED"]
    if len(live) > 1:
        yield Issue("ERROR", "COMPETING_CLAIM_LINE", "more than one live competing-claim line; combine all competitors in one", "EINT.CONTRADICTION")
    for line in competing:
        if line["direction_of_evidence_provided"] != "disputes":
            yield Issue("ERROR", "COMPETING_CLAIM_LINE", f"{line['id']}: a competing-claim line disputes", "EINT.CONTRADICTION")
        for item in line.get("has_evidence_items") or []:
            if item.get("type") not in _claim_types() or item.get("own_log_odds") is None or not item.get("log_odds_basis"):
                yield Issue("ERROR", "COMPETING_CLAIM_LINE", f"{line['id']}: {item['id']} must be a prior claim with own_log_odds and log_odds_basis", "EINT.CONTRADICTION")
    if competing:
        rules = [
            r for r in (packet.get("reference_snapshot") or {}).get("aggregation_rules") or []
            if r.get("claim_type") == statement["type"]
        ]
        if not any(r.get("exclusive") for r in rules):
            yield Issue("ERROR", "COMPETING_CLAIM_LINE", f"{statement['type']} is not exclusive under its aggregation rule", "EINT.CONTRADICTION")
    if live:
        for decision in statement.get("assertion_decisions") or []:
            if decision.get("route") in AUTOMATED_ROUTES and decision.get("outcome") == "ACCEPTED":
                yield Issue("ERROR", "CONTESTED_AUTO_ACCEPT", f"{decision['id']}: no automated acceptance while a competing claim is live", "EINT.CONTRADICTION")


def _check_agents(packet: dict) -> Iterator[Issue]:
    """Unknown human interpreters are persons; a sign-off by one is flagged (D-049)."""
    agents = {a["id"]: a for a in (packet.get("reference_snapshot") or {}).get("agents") or []}
    unknown = {i for i, a in agents.items() if a.get("identity_known") is False}
    for agent_id in unknown:
        if agents[agent_id].get("subtype") != "person":
            yield Issue("ERROR", "UNKNOWN_AGENT", f"{agent_id}: an agent of unknown identity must be a person", "PROV.INTERP.AGENT")
    for decision in packet["statement"].get("assertion_decisions") or []:
        signers = {*decision["performed_by"], *(decision.get("participants") or [])}
        if signers & unknown:
            yield Issue("WARNING", "UNKNOWN_HUMAN_DECISION", f"{decision['id']}: signed off by a person of unknown identity", "PROV.ASSERTION.AGENT")


def _check_prior_claims(packet: dict, items: dict[str, dict]) -> Iterator[Issue]:
    """Prior claims are claims, not curation records; the packet's own claim is curated."""
    if not packet["statement"].get("review_state"):
        yield Issue("ERROR", "REVIEW_STATE", "the packet's own claim needs a review_state", "C006")
    for claim in (item for item in items.values() if item["type"] in _claim_types()):
        carried = [s for s in CURATION_SLOTS if claim.get(s) not in (None, [], "")]
        if carried:
            yield Issue("ERROR", "PRIOR_CLAIM_CURATION", f"{claim['id']}: curation slots {carried} belong to the packet's own claim", "EI.PRIOR_CLAIM.DIRECT_STRUCTURED")
        if (claim.get("own_log_odds") is None) != (not claim.get("log_odds_basis")):
            yield Issue("ERROR", "COMPETING_CLAIM_LINE", f"{claim['id']}: own_log_odds and log_odds_basis go together", "EINT.CONTRADICTION")


def check_packet(packet: dict[str, Any], obsolete_terms: set[str] | frozenset[str] = frozenset()) -> list[Issue]:
    """Return the profile issues of one EvidencePacket (as loaded from YAML / JSON).

    ``obsolete_terms`` lists Mondo terms known to be obsolete. Subject obsolescence
    is read from term status, not stored on mappings (D-009).
    """
    sv = _schema_view()
    statement = packet["statement"]
    items = items_by_id(packet)
    documents = _documents(packet, items)
    issues = list(_check_statement(sv, statement, set(obsolete_terms)))
    issues += _check_copies(packet)
    issues += _check_id_links(packet, items)
    issues += _check_lines(sv, statement, items, documents)
    issues += _check_resolutions(packet, items)
    issues += _check_assessments(sv, packet, items)
    issues += _check_sources(items, documents)
    issues += _check_self_contained(sv, packet)
    issues += _check_competing_claims(packet)
    issues += _check_agents(packet)
    issues += _check_prior_claims(packet, items)
    return issues
