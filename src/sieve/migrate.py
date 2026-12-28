"""Convert packets of the pre-2026-12-26 SIEVE model to the current one.

The conversion restructures; it does not change a claim, a decision or a stored score,
and :func:`sieve.inclusion_score.score_packet` gives the same S before and after. It is
meant for stored packets (mondo-ai) and is described in
``specs/2026-12-26-sieve-sepio-covering-model-design.md``.

What moves where:

- resolution chains leave the source claim and become a ``ClaimResolutionResult`` next
  to it; a one-step chain is folded into its ``ConceptResolutionResult``;
- a document used as an item becomes a source, kept in the snapshot's ``documents``;
- decisions, interpretations and status changes become activities;
- quality ratings, trust levels, quote checks and step reviews become assessments;
- mapping sets and unregistered source versions become versioned datasets;
- bands written as text become StrengthBands and ReviewBands, and a rule that relied on the
  old default for ``stacked_lines`` states it.

An act's ``role`` INTERPRETER is dropped, since the class says it. Any other role is kept
as ``agent_role_at_time`` unless the act already states one.
"""

from typing import Any

from sieve.packet_items import iter_items

ATTRIBUTE_TYPES = {
    "RO:0004003": "GeneticBasisStatement",
    "RO:0000053": "DiseaseCharacteristicStatement",
    "RO:0004029": "DiseaseFeatureStatement",
    "RO:0004026": "DiseaseLocationStatement",
    "RO:0014001": "InfectiousAgentStatement",
    "RO:0002162": "DiseaseTaxonStatement",
    "mondoRel:predisposes_towards": "PredispositionStatement",
}
DOCUMENT_TYPES = {
    "Publication": "sieve:publication",
    "WebPage": "sieve:web_page",
    "GuidelineDocument": "sieve:guideline",
    "Document": None,
}
RESOURCE_ROLES = {"PRIMARY": "primary source", "AGGREGATOR": "aggregator source"}
LITERAL_OBJECT_TYPES = {"DefinitionStatement", "SynonymStatement"}
# Weakest first: a product of confidences is no better founded than its weakest factor.
BASIS_STRENGTH = ("PRIOR", "MEASURED", "DETERMINISTIC")
STEP_SLOTS = {
    "category": "resolution_type",
    "method": "resolution_method",
    "predicate": "mapping_predicate",
    "mapping_justification": "mapping_justification",
    "applied_rules": "applied_rules",
    "span_role": "span_role",
    "trigger_cue": "trigger_cue",
    "quality_category": "quality_category",
    "confidence": "confidence",
    "confidence_basis": "confidence_basis",
    "specified_by": "specified_by",
}


class MigrationError(ValueError):
    """The packet holds something the current model has no place for."""


def _clean(item: dict) -> dict:
    """Drop empty values, so absent slots stay absent.

    >>> _clean({"a": 1, "b": None, "c": [], "d": False})
    {'a': 1, 'd': False}
    """
    return {k: v for k, v in item.items() if v is not None and v != [] and v != {}}


def _renamed(old: dict, names: dict[str, str]) -> dict:
    """Copy the slots of ``old`` listed in ``names`` under their new names."""
    return {new: old[key] for key, new in names.items() if key in old}


def _private(old: dict) -> dict:
    """Corpus annotations (keys with a leading underscore) are carried along."""
    return {k: v for k, v in old.items() if str(k).startswith("_")}


def strength_bands(old: list[str]) -> list[dict]:
    """Text bands, highest first, as StrengthBands.

    >>> strength_bands(["strong >= 0.8", "weak < 0.8"])
    [{'label': 'strong', 'minimum_score': 0.8}, {'label': 'weak', 'maximum_score': 0.8}]
    """
    new: list[dict] = []
    above = None
    for text in old:
        label, operator, limit = text.split()
        if operator not in (">=", "<") or (operator == "<" and float(limit) != above):
            raise MigrationError(f"strength band {text!r} does not follow on from the one above it")
        lower = float(limit) if operator == ">=" else None
        new.append(_clean({"label": label, "minimum_score": lower, "maximum_score": above}))
        above = lower
    return new


def review_band(old: str) -> dict:
    """A text review band as a ReviewBand.

    >>> review_band("0.90-0.95 EYEBALLED")
    {'minimum_score': 0.9, 'maximum_score': 0.95, 'review_depth': 'EYEBALLED'}
    """
    limits, depth = old.split()
    lower, upper = limits.split("-")
    return {"minimum_score": float(lower), "maximum_score": float(upper), "review_depth": depth}


class PacketMigration:
    """State of one conversion: the datasets and documents it has to register."""

    def __init__(self) -> None:
        self.datasets: dict[str, dict] = {}
        self.documents: dict[str, dict] = {}

    # ------------------------------------------------------------ provenance

    def _dataset(self, dataset_id: str, version: str, **slots: Any) -> str:
        self.datasets.setdefault(dataset_id, _clean({"id": dataset_id, "type": "DataSet", "version": version, **slots}))
        return dataset_id

    def retrieval(self, item: dict, metadata: dict) -> dict:
        """RetrievalMetadata -> RetrievalSource."""
        resource = metadata["retrieved_from"]
        release = metadata.get("source_release")
        if not release and metadata.get("source_version"):
            local = resource.split(":", 1)[-1].split("/")[-1]
            version = metadata["source_version"]
            release = self._dataset(f"sieve:release/{local}-{version}", version, of_resource=resource)
        role = item.get("resource_role_override")
        source_record = _renamed(metadata, {"record_identifier": "record_identifier", "source_label": "record_name"})
        return _clean(
            {
                "id": f"{item['id']}@{resource}",
                "source_resource": resource,
                "resource_roles": [RESOURCE_ROLES[role]] if role else None,
                "source_dataset": release,
                "source_records": [source_record] if source_record else None,
                "retrieval_date": metadata.get("retrieval_date"),
                **_private(metadata),
            }
        )

    def record(self, old: dict) -> dict:
        """ExternalRecord -> DataRecord."""
        dropped = ("resource", "resource_role_override", "record_metadata")
        new = {k: v for k, v in old.items() if k not in dropped}
        new.update(type="DataRecord", maintained_in=old["resource"])
        new["record_metadata"] = {"record_retrieval_sources": [self.retrieval(old, old["record_metadata"])]}
        return new

    def document(self, old: dict) -> dict:
        """Publication, WebPage, GuidelineDocument -> Document with a subtype."""
        dropped = ("resource", "resource_role_override", "record_metadata", "isbn", "type", "id")
        subtype = DOCUMENT_TYPES[old["type"]]
        metadata = old.get("record_metadata")
        identifiers = [*old.get("identifiers", []), *([f"ISBN:{old['isbn']}"] if old.get("isbn") else [])]
        return _clean(
            {
                "id": old["id"],
                "type": "Document",
                "subtype": {"code": subtype} if subtype else None,
                **{k: v for k, v in old.items() if k not in dropped},
                "identifiers": identifiers,
                "record_metadata": _clean(
                    {
                        "record_resource": old.get("resource"),
                        "record_retrieval_sources": [self.retrieval(old, metadata)] if metadata else None,
                    }
                ),
            }
        )

    def source(self, old: dict) -> dict:
        """The record or document something is reported in or copied from."""
        return self.record(old) if old["type"] == "ExternalRecord" else self.document(old)

    # ------------------------------------------------------------ activities

    def contribution(self, old: dict) -> dict:
        """SieveContribution -> Contribution; the role is its activity type."""
        new = {k: v for k, v in old.items() if k != "role"}
        new["type"] = "Contribution"
        if old.get("role"):
            new["activity_type"] = [{"code": f"sieve:{old['role'].lower()}"}]
        return new

    def activity(self, old: dict, new_type: str) -> dict:
        """A Contribution subclass -> an Activity subclass."""
        new: dict[str, Any] = {"id": old["id"], "type": new_type}
        for key, value in old.items():
            if key == "contributor":
                new["performed_by"] = [value]
            elif key not in ("id", "type", "role"):
                new[key] = value
        role = old.get("role")
        if role and role != "INTERPRETER":
            new.setdefault("agent_role_at_time", role)
        return new

    # ------------------------------------------------------------ resolution

    def mapping_set(self, step: dict) -> str:
        """Register the mapping set a step used; old steps could give a version only."""
        version = str(step.get("mapping_set_version", "unknown"))
        if step.get("mapping_set"):
            return self._dataset(f"{step['mapping_set']}@{version}", version, identifiers=[step["mapping_set"]])
        return self._dataset(
            f"sieve:mapping-set/unnamed@{version}", version, description="A mapping set whose name was not recorded."
        )

    def _step_details(self, old: dict) -> dict:
        """Method, mapping, confidence, agent and review of one alignment step."""
        details = _renamed(old, STEP_SLOTS)
        if old.get("text_span"):
            details["text_location"] = self.text_location(old["text_span"])
        if old.get("mapping_set") or old.get("mapping_set_version"):
            details["source_data_set"] = [self.mapping_set(old)]
        performers = old.get("performed_by") or []
        details["contributions"] = [
            _clean(
                {
                    "id": f"{old['id']}#by-{n}",
                    "type": "Contribution",
                    "contributor": agent,
                    "activity_type": [{"code": "sieve:resolver"}],
                    "date": old.get("date"),
                }
            )
            for n, agent in enumerate(performers, start=1)
        ]
        if old.get("date") and not performers:
            details["date_authored"] = old["date"]
        if old.get("review_status") and old["review_status"] != "MACHINE":
            review = {
                "assessment_type": "resolution_review",
                "assessment_outcome": old["review_status"],
                "assessor": [old["reviewed_by"]] if old.get("reviewed_by") else None,
                "date_assessed": old.get("review_date"),
            }
            details["assessments"] = [_clean(review)]
        return _clean({**details, **_private(old)})

    def concept(self, chain: dict) -> dict:
        """ResolutionChain -> ConceptResolutionResult."""
        steps = chain["steps"]
        new = {
            "id": chain["id"],
            "type": "ConceptResolutionResult",
            "claim_element": chain["entity_slot"],
            "source_value": steps[0]["input_value"],
            "resolved_value": steps[-1]["output_value"],
            **_renamed(chain, {"specified_by": "specified_by", "date": "date_authored"}),
            **_private(chain),
        }
        if len(steps) == 1:
            details = self._step_details(steps[0])
            if "confidence" in details or "chain_confidence" not in chain:
                return {**new, **details}
        new["component_result"] = [
            {
                "id": step["id"],
                "type": "ResolutionStepResult",
                "step_number": number,
                "input_value": step["input_value"],
                "output_value": step["output_value"],
                **self._step_details(step),
            }
            for number, step in enumerate(steps, start=1)
        ]
        if "chain_confidence" in chain:
            bases = {s["confidence_basis"] for s in steps if s.get("confidence_basis")}
            if not bases:
                raise MigrationError(f"{chain['id']}: chain_confidence without any confidence_basis")
            new["confidence"] = chain["chain_confidence"]
            new["confidence_basis"] = next(b for b in BASIS_STRENGTH if b in bases)
        return new

    def resolution(self, focus: str, chains: list[dict]) -> dict:
        """All chains of one claim or passage -> its ClaimResolutionResult."""
        concepts = [self.concept(chain) for chain in chains]
        new: dict[str, Any] = {"id": f"{focus}#resolution", "type": "ClaimResolutionResult", "focus": focus}
        for slot in ("specified_by", "date_authored"):
            values = [c.get(slot) for c in concepts]
            if values[0] is not None and all(v == values[0] for v in values):
                new[slot] = values[0]
                for concept in concepts:
                    del concept[slot]
        return {**new, "component_result": concepts}

    # ----------------------------------------------------------------- items

    @staticmethod
    def text_location(old: dict) -> dict:
        """Character offsets have the core names."""
        names = {"section": "section", "char_start": "start_offset", "char_end": "end_offset"}
        return {**_renamed(old, names), **_private(old)}

    def passage(self, old: dict) -> dict:
        """TextPassage: the quote is its text, the quote check an assessment."""
        dropped = ("id", "type", "statement_text", "document_version", "text_location", "quote_verification", "groundings", "reported_in")
        return _clean(
            {
                "id": old["id"],
                "type": "TextPassage",
                "text": old["statement_text"],
                "reported_in": [self.source(d) for d in old["reported_in"]],
                "source_version": old.get("document_version"),
                "text_location": self.text_location(old["text_location"]) if old.get("text_location") else None,
                "assessments": [{"assessment_type": "quote_verification", "assessment_outcome": old["quote_verification"]}],
                **{k: v for k, v in old.items() if k not in dropped},
                "contributions": [self.contribution(c) for c in old["contributions"]],
            }
        )

    def items(self, old_items: list[dict]) -> tuple[list[dict], list[str]]:
        """Convert evidence items; return the new items and the ids of cited documents."""
        new: list[dict] = []
        cited: list[str] = []
        for old in old_items:
            kind = old["type"]
            if kind in DOCUMENT_TYPES:
                self.documents.setdefault(old["id"], self.document(old))
                cited.append(old["id"])
            elif kind == "ExternalRecord":
                new.append(self.record(old))
            elif kind == "ComputationalScore":
                new.append({**old, "type": "ComputationalScoreDataItem", "value": float(old["value"])})
            elif kind == "SieveEvidenceLine":
                new.append(self.line(old))
            elif kind == "TextPassage":
                new.append(self.passage(old))
                if old.get("groundings"):
                    new.append(self.resolution(old["id"], old["groundings"]))
            elif kind.endswith("Statement"):
                new.append(self.statement(old))
                if old.get("resolution_chains"):
                    new.append(self.resolution(old["id"], old["resolution_chains"]))
            else:
                raise MigrationError(f"{old['id']}: no conversion for a {kind}")
        return new, cited

    def line(self, old: dict) -> dict:
        """SieveEvidenceLine -> EvidenceLine."""
        items, cited = self.items(old.get("has_evidence_items") or [])
        dropped = ("id", "type", "has_evidence_items", "evidence_item_sources", "contributions", "status_changes")
        return _clean(
            {
                "id": old["id"],
                "type": "EvidenceLine",
                "has_evidence_items": items,
                "evidence_item_sources": [*(old.get("evidence_item_sources") or []), *cited],
                **{k: v for k, v in old.items() if k not in dropped},
                "interpretation_activities": [self.activity(a, "EvidenceInterpretationActivity") for a in old["contributions"]],
                "status_changes": [self.activity(c, "LineStatusChangeActivity") for c in old.get("status_changes") or []],
            }
        )

    # ------------------------------------------------------------- statement

    def statement(self, old: dict) -> dict:
        """A claim, the packet's own or a prior one."""
        claim_type, code = old["type"], old["predicate"]["code"]
        if code == "owl:equivalentClass":
            raise MigrationError(f"{old['id']}: owl:equivalentClass per operand is not a claim the model supports")
        if claim_type == "DiseaseAttributeStatement":
            claim_type = ATTRIBUTE_TYPES[code]
        literal = claim_type in LITERAL_OBJECT_TYPES or code == "owl:deprecated"
        records = [self.source(s) for s in old.get("reported_in") or []]
        items, cited = self.items(old.get("has_evidence") or [])
        metadata = {}
        if old.get("resource") and all(r.get("maintained_in") != old["resource"] for r in records):
            metadata = {"record_resource": old["resource"]}
        rebuilt = {
            "type": claim_type,
            "subject": {"code": old["subject"]},
            "object": old["object"] if literal else {"code": old["object"]},
            "score": old.get("score"),
            "reported_in": records,
            "record_metadata": metadata,
            "has_evidence": items,
            "has_evidence_from_sources": [*(old.get("has_evidence_from_sources") or []), *cited],
            "has_evidence_lines": [self.line(e) for e in old.get("has_evidence_lines") or []],
            "contributions": [self.contribution(c) for c in old.get("contributions") or []],
            "assertion_decisions": [self.activity(d, "AssertionDecisionActivity") for d in old.get("assertion_decisions") or []],
            "origin": [
                {**o, "type": "OriginActivity", "source_item": self.source(o["source_item"])} for o in old.get("origin") or []
            ],
        }
        names = {"score": "inclusion_score", "has_evidence_from_sources": "evidence_sources"}
        order = [*(k for k in old if k not in ("resource", "resource_role_override", "resolution_chains")), *rebuilt]
        return _clean({names.get(k, k): rebuilt[k] if k in rebuilt else old[k] for k in order})

    # -------------------------------------------------------------- registry

    @staticmethod
    def _claim_types(old_types: list[str]) -> list[str]:
        """DiseaseAttributeStatement stands for all of its subclasses."""
        return [t for old in old_types for t in (ATTRIBUTE_TYPES.values() if old == "DiseaseAttributeStatement" else [old])]

    def _assessment(self, kind: str, old: dict) -> dict:
        scope = self._claim_types(old["scope"]) if old.get("scope") else [old["domain"]] if old.get("domain") else None
        return _clean(
            {
                "assessment_type": kind,
                "assessment_outcome": old.get("category", old.get("value")),
                "assessment_score": old.get("level"),
                "assessment_scope": scope,
                "valid_from": old.get("valid_from"),
                **_private(old),
            }
        )

    def resource(self, old: dict) -> dict:
        """InformationResource with core slots for upstream, maintainer and ratings."""
        names = {"derives_content_from": "upstream_resources", "maintainer": "maintained_by", "quality_ratings": "assessments"}
        rebuilt = {
            "default_role": RESOURCE_ROLES[old["default_role"]],
            "maintainer": [old["maintainer"]] if old.get("maintainer") else None,
            "quality_ratings": [self._assessment("source_quality", q) for q in old.get("quality_ratings") or []],
        }
        new = {names.get(k, k): rebuilt.get(k, v) for k, v in old.items()}
        return _clean({"id": new.pop("id"), "type": new.pop("type"), "resource_id": old["id"], **new})

    def agent(self, old: dict) -> dict:
        """SieveAgent -> Agent with role and trust assessments."""
        assessments = [
            *(self._assessment("agent_role", r) for r in old.get("roles") or []),
            *(self._assessment("agent_trust", t) for t in old.get("trust_levels") or []),
        ]
        new = {k: v for k, v in old.items() if k not in ("roles", "trust_levels")}
        subtype = "software agent" if old["subtype"] == "software" else old["subtype"]
        return _clean({**new, "type": "Agent", "subtype": subtype, "assessments": assessments})

    def registry(self, old: dict, claim_type: str | None = None) -> dict:
        """SieveRegistry. ``claim_type`` replaces DiseaseAttributeStatement in its rules."""
        rules = []
        for rule in old.get("aggregation_rules") or []:
            target = rule["claim_type"]
            if target == "DiseaseAttributeStatement":
                if claim_type not in ATTRIBUTE_TYPES.values():
                    raise MigrationError(f"{rule['id']}: a rule covers one claim type; name the disease attribute it is for")
                target = str(claim_type)
            new = {"stacked_lines": "CAP_AND_ADD", **rule, "type": "AggregationRuleMethod", "claim_type": target}
            if rule.get("strength_bands"):
                new["strength_bands"] = strength_bands(rule["strength_bands"])
            rules.append(new)
        batches = [{**b, "type": "BatchSignOffActivity"} for b in old.get("batches") or []]
        for batch in batches:
            if batch.get("review_bands"):
                batch["review_bands"] = [review_band(b) for b in batch["review_bands"]]
        policies = [
            {**p, "type": "DecisionPolicyMethod", "scope_claim_types": self._claim_types(p["scope_claim_types"])}
            for p in old.get("policies") or []
        ]
        return _clean(
            {
                **{k: v for k, v in old.items() if k in ("id", "type", "version", "release_date", "description") or k.startswith("_")},
                "resources": [self.resource(r) for r in old.get("resources") or []],
                "datasets": [*({**r, "type": "DataSet"} for r in old.get("releases") or []), *self.datasets.values()],
                "documents": list(self.documents.values()),
                "agents": [self.agent(a) for a in old.get("agents") or []],
                "methods": [{**m, "type": "Method"} for m in old.get("methods") or []],
                "aggregation_rules": rules,
                "policies": policies,
                "batches": batches,
            }
        )


def migrate_packet(old: dict[str, Any]) -> dict[str, Any]:
    """Return the packet in the current model. The input is not modified."""
    migration = PacketMigration()
    statement = migration.statement(old["statement"])
    packet = {**old, "statement": statement}
    for item in iter_items(packet):
        migration.documents.pop(item["id"], None)  # nested under a passage already
    packet["reference_snapshot"] = migration.registry(old["reference_snapshot"], statement["type"])
    return packet
