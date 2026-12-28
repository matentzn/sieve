# Data Model

This is the reference for the SIEVE evidence model. For the concepts in plain
terms, read the [Primer](primer.md) first.

SIEVE is a **profile of the SEPIO core information model**. Three LinkML files:

- `schema/sepio_core.yaml`: the canonical SEPIO core, a byte-identical copy of
  `sepio_classes.yaml` from
  [sepio-linkml](https://github.com/sepio-framework/sepio-linkml) (commit `3206964`).
  `tests/test_profile_schema.py` pins its checksum.
- `schema/sieve_profile.yaml`: what SIEVE omits, refines and adds. This is the file to edit.
- `schema/sieve.yaml`: the schema itself (`id: https://w3id.org/sieve`), composed from
  the two with `just gen-schema`. It is self-contained: it includes the core classes
  SIEVE uses, with their core definitions.

SIEVE uses the core class names. A core class that SIEVE constrains keeps its name
(`Statement`, `EvidenceLine`, `DataRecord`); a class SIEVE adds specialises a core class
and has its own name. Every class has annotations that say how it relates to the core
and how central it is:

| Annotation | Values |
|---|---|
| `sepio_derivation_type` on a class | `reused` (unchanged), `refined` (same class, narrowed or extended), `specialized` (a SIEVE subclass) |
| `sepio_derivation_type` on a slot | `refined`, `extension` (a slot SIEVE adds), `derived` (a named form of a generic core slot, given in `sepio_source_slot`), `deviation` (does not conform to the core; `deviation_reason` says why) |
| `sepio_omitted_slots` | optional core slots SIEVE leaves out |
| `tier` | `foundation` (claims, evidence, provenance, resolution) or `peripheral` (scoring rules, policies, sign-off, packaging) |

`status` gives the maturity: `Draft`, or `Exploratory` for candidate claim types. A core class
that conforms to the core definition says so in `implements`.

Inherited slots keep or narrow their core range. There are two deviations: `Statement.object`
may be a literal, and an `EvidenceLine` can itself be an evidence item.

Slots are snake_case and classes CamelCase, as in the core. The profile was built from the Mondo requirements
collection: each class, slot and enum value that realises a requirement carries the
requirement ID in `annotations.requirements`, and the decision-log IDs behind it in
`annotations.decisions`. The requirement-by-requirement mapping is on the
[Requirements Traceability](requirements-traceability.md) page, generated from those
annotations.

!!! note "Generated reference"
    Every class, slot and enum has a generated page under the
    [Schema Reference](elements/index.md). This page is the guided tour.

## The shape of the data

- **One `EvidencePacket` per claim.** A packet (is_a `DataSet`) holds one claim-type
  statement, a required `version` and a frozen `reference_snapshot`. A change to its
  lines, items or score makes a new version (`previous_version` points back). Packets
  are never deleted: a rejected claim stays on record with its evidence and decisions.
- **Evidence is nested.** Evidence lines sit under `statement.has_evidence_lines`,
  and each line carries its items in full in `has_evidence_items`. A prior claim or a
  passage carries the record or document it is reported in under `reported_in`; an
  origin event carries its `source_item`; direct evidence (`has_evidence`) is nested
  too. A higher-order line carries full copies of the lines it reads.
- **Copies keep their id.** An item used in several places is copied into each, under
  the same id, so a reader or the scorer can tell "the same passage again" from "a
  different passage". Copies with the same id must be identical (`COPY_DIVERGENCE`).
  A few links stay ids, because nesting would be circular or duplicate a copy that is
  already there: `supersedes`, `LineStatusChangeActivity.replacement_line`,
  `TextPassage.derived_from`, `ClaimResolutionResult.focus` and
  `AssertionDecisionActivity.evidence_line`. They must resolve
  to an item or line in the packet (`DANGLING_REFERENCE`).
- **Shared reference data is maintained in a `SieveRegistry`.** Information resources,
  datasets (source releases, mapping sets), cited documents, agents, methods, aggregation rules, decision policies and batch
  sign-offs are maintained once there.
- **A packet is self-contained.** Its required `reference_snapshot` (a `SieveRegistry`) holds a
  frozen copy, as of the packet version, of every registry entry the packet references.
  Every reference must resolve inside the packet (`UNRESOLVED_REFERENCE` in
  `sieve.profile_checks`), so revising the registry never changes how an existing packet
  version reads (D-049, D-051, D-060).
- **Released artefacts** are `EvidencePacketCollection`s. Encoding provenance (which
  pipeline serialised the dump, with which export rules) is recorded there, never
  per claim.
- Every entity carries `id` and `type`. `type` is the type designator, so a loader or
  validator knows which claim type, item class or activity it is looking at.

```mermaid
flowchart TD
    P["EvidencePacket<br/>id, version"] --> S["Statement (one claim type)<br/>subject, predicate, object, negated"]
    S --> L["EvidenceLine<br/>direction, strength, score"]
    L --> IA["EvidenceInterpretationActivity<br/>who, when, how"]
    S --> D["AssertionDecisionActivity<br/>outcome, route, S, packet version"]
    S --> O["OriginActivity<br/>copied / cloned / inspired by"]
    L --> I["evidence items, nested<br/>prior claims, records, passages,<br/>scores, lines, resolution results"]
    I --> RI["record or document<br/>nested under reported_in"]
    O --> I
    P --> R[("reference_snapshot<br/>resources, datasets, documents, agents,<br/>methods, rules, policies, batches")]
    L -. "computed_by_rule (id)" .-> R
    L -. "evidence_item_sources (ids)" .-> R
    D -. "policy, batch, aggregation_rule (ids)" .-> R
```

## SEPIO design modules

The core names no modules, so the profile groups its classes into six, following the
core's class groups. Each requirement is assigned to one module in
`requirements/traceability.yaml`.

| Module | SEPIO core classes | SIEVE classes |
|---|---|---|
| `statement` | Statement | the claim types |
| `evidence-item` | EvidenceItem, TextPassage, DataRecord, DataItem, DataSource, Document, DataSet, InformationResource | `ComputationalScoreDataItem`, `EvidencePacket` |
| `evidence-line` | EvidenceLine | `LineStatusChangeActivity` |
| `provenance` | Activity, Contribution, Agent, Method, StudyResult | `EvidenceInterpretationActivity`, `AssertionDecisionActivity`, `OriginActivity`, `BatchSignOffActivity`, `AggregationRuleMethod`, `DecisionPolicyMethod`, `ClaimResolutionResult`, `ConceptResolutionResult`, `ResolutionStepResult` |
| `record-metadata` | RecordMetadata, RetrievalSource | `EvidencePacketCollection` |
| `utility` | Coding, Assessment, TextLocation, Extension | predicate codings, `AppliedRule`, `ClaimPrior` |

### Statement

`Statement` (abstract) is a claim as an identified, reified statement. Subject,
predicate and object sit directly on the statement. There are no `Proposition` objects:
the core `proposition` slot is left out, and concordance and dispute are matched on
subject, predicate, object and `negated`.

| Field | Range | Req | Description |
|---|---|---|---|
| `subject` | Coding | Yes | The Mondo term the claim is about. |
| `predicate` | Coding | Yes | The relation. Each claim type has its own value set. |
| `object` | Coding, or string | Yes | A Coding for a concept. A literal only for definition and synonym text and for `owl:deprecated` (`"true"`). |
| `negated` | boolean | No | The claim is that subject-predicate-object does **not** hold. Default false. |
| `statement_text` | string | No | Human-readable rendering of the claim. |
| `review_state` | ReviewStateEnum | own claim | `NOT_VERIFIED`, `PENDING_REVIEW`, `VERIFIED`. Workflow state, distinct from the decision outcome. |
| `proposing_channel` | ProposingChannelEnum | No | Who proposed the claim (curator, source ingest, lexical pipeline, AI agent, ...). Selects the claim prior. |
| `has_evidence_lines` | EvidenceLine[] | No | The evidence lines, inlined. |
| `has_evidence` | evidence items, nested | No | Direct claim-to-item links with no interpretation. Same matrix as for lines; not scored. |
| `evidence_sources` | DataSource ids | No | Source-level attribution without a record id (e.g. MONDO:DOID). |
| `origin` | OriginActivity[] | No | Where the claim was copied, cloned or adapted from. |
| `assertion_decisions` | AssertionDecisionActivity[] | No | Decision history, oldest first. |
| `contributions` | Contribution[] | No | Non-asserting roles: provider, stakeholder, endorser. |
| `inclusion_score` | float, [-1, 1] | No | The current inclusion score S. The core `score` is a magnitude in the stated direction; S is signed, so it has its own slot. |
| `strength` | string | No | The band of S, as declared by the rule that computed it. |
| `direction` | DirectionEnum | No | The sign of S: `supports`, `disputes`, or `neutral` at 0. |

Each concrete subclass is one claim type. Its `predicate` is a Coding whose `code` comes
from the claim type's value set, so the schema itself rejects any other predicate. Two
annotations hold the claim-evidence matrix: `permitted_evidence` (item classes) and
`permitted_sources` (kinds of document a line may cite).

| ID | Class | Predicates | Permitted items | Permitted documents |
|---|---|---|---|---|
| C001 | `TermExistenceStatement` | `rdf:type`, `owl:deprecated`, `IAO:0100001`, `oboInOwl:consider` | record, prior claim | publication, guideline |
| C002 | `DefinitionStatement` | `IAO:0000115` | none | publication, web page |
| C003 | `SynonymStatement` | `oboInOwl:has{Exact,Related,Narrow,Broad}Synonym` | record, prior claim, passage, computed score | publication, web page |
| C004 | `SubclassStatement` | `rdfs:subClassOf` | record, prior claim, passage | publication, web page, guideline |
| C005 | `NegativeSubclassStatement` | as C004, with `negated: true` | record, prior claim | publication |
| C006 | `MappingStatement` | `skos:exactMatch`, `broadMatch`, `narrowMatch`, `relatedMatch` | record, prior claim, computed score | none |
| C007 | `DiseaseAttributeStatement` (abstract, see below) | one per subclass | record, prior claim, passage | publication, web page, guideline |
| C008 | `SubsetMembershipStatement` | `oboInOwl:inSubset` | record, prior claim | none |
| C009 | `MetaclassStatement` (candidate) | `sieve:isKindOfClass`; object from `DiseaseKindEnum` | record, prior claim | none |
| C010 | `ValueSetMembershipStatement` (candidate) | `sieve:memberOfRecordScope` | record, prior claim | none |

C007 has one class per relation. `object_prefixes` lists the namespaces Mondo uses for the
object; another one on the packet's own claim is a WARNING.

| Class | Predicate | Object namespaces |
|---|---|---|
| `GeneticBasisStatement` | `RO:0004003` | HGNC, NCBIGene |
| `DiseaseCharacteristicStatement` | `RO:0000053` | MONDO, HP, PATO, SO, NCIT |
| `DiseaseFeatureStatement` | `RO:0004029` | HP, MONDO, NCIT |
| `DiseaseLocationStatement` | `RO:0004026` | UBERON, CL, GO |
| `InfectiousAgentStatement` | `RO:0014001` | NCBITaxon |
| `DiseaseTaxonStatement` | `RO:0002162` | NCBITaxon |
| `PredispositionStatement` | `mondoRel:predisposes_towards` | MONDO, HP |

Some claim types add qualifiers: `obsolescence_reason` and `scheduled_obsoletion_date`
on C001; `preferred`, `valid_direction` and `object_obsolete_in_source_version` on C006.
Logical definitions are not covered: they need a class expression as object. C009 and
C010 use `sieve:` placeholder IRIs for their predicates.

### Evidence items

An evidence item is the information interpreted as evidence. Whether an item is
**evidence** (corroboration) or **origin** depends on where it is nested: in an
evidence line, or in `statement.origin`.

| Class | What it is |
|---|---|
| `DataRecord` | A record in an external database or terminology (`DOID:14250`, `OMIM:219700`), as read from a release. Requires `maintained_in` (the resource) and `record_metadata`; `obsolete_in_source` flags obsolete records. |
| any claim type (e.g. `SubclassStatement`) | A prior claim a source makes, in its own identifiers (`DOID:14250 is_a DOID:630`), typed by what it claims, never by its role. `reported_in` nests the record; `own_log_odds` is set when a competing-claim line cites it (D-069). |
| `TextPassage` | A verbatim passage (`text`) from a document, nested under `reported_in`; `derived_from` names the same document by id. Created in the Mondo ecosystem, so it requires its extraction `contributions` and a `quote_verification` assessment. |
| `ComputationalScoreDataItem` | A computed score (lexical match, Boomer, AI score): `value`, the method in `specified_by`, `software_version`, `parameters`. |
| `EvidenceLine` | Another line, for a higher-order line. |
| `ClaimResolutionResult` | How the claim, passage or record next to it was mapped to the packet's terms. Not evidence of its own. |

### Resolution results

A source makes its claim in its own terms. A `ClaimResolutionResult` in the same line,
with the claim, passage or record as its `focus`, says how those terms map to the packet's:

- one **`ConceptResolutionResult`** per resolved element (`claim_element`: subject,
  predicate, object, or a qualifier named in `qualifier_name`), from `source_value` to `resolved_value`;
- where that took several steps, one **`ResolutionStepResult`** each, numbered, where
  each step reads the previous step's output. A one-step resolution states its details
  on the concept result.

A mention is grounded (`GROUNDING`, string to id); a source id is normalised
(`NORMALIZATION`, id to id). Method, mapping predicate, quality, `confidence` with its
basis, and the versioned mapping set (`source_data_set`) sit on the concept result or
the step. A reviewer's verdict is a `resolution_review` assessment. A resolution result
never enters the score.

`resolution_outcome` says whether the resolution succeeded: `RESOLVED` (the default),
`AMBIGUOUS`, `INCOMPLETE` or `FAILED`. Without success there is no `resolved_value` or
`output_value`, no further step, and the line needs a `data_quality_flags` entry, which
takes it out of the score. The confidence of a result with steps is their product, and is
absent if a step has none.

### Sources

A **`Document`** is a source, not an evidence item. Its `subtype` says what it is:
`sieve:publication`, `sieve:web_page` (needs `urls`) or `sieve:guideline`. A line cites it by id in
`evidence_item_sources`; what the document says, if recorded, is a passage or prior
claim among the line's items. A line may also cite a document alone. Publications sharing a `reports_study` key
are not independent. GitHub issues are not documents: they go in an act's `context`.

An **`InformationResource`** describes a source as a whole. It has a `default_role`
(such as `primary source` or `aggregator source`), `upstream_resources` (dependence between sources)
and dated `source_quality` assessments. A **`DataSet`** is one release of a resource, or
one version of a mapping set.

`generation_context` on claims, records and documents gives the study type or curation
basis (`sieve:basis_unknown` when the source does not say).

### Evidence lines

An `EvidenceLine` is one evidentiary judgement: these items bear on the enclosing claim,
in this direction, with this strength. Its target is always the enclosing statement, so
the core `target_proposition` is left out.

| Field | Range | Req | Description |
|---|---|---|---|
| `has_evidence_items` | evidence items, nested | No | Items (or other lines) this line interprets, in full. A line needs an item other than a resolution result, or a source; only a person's own judgement or a line flagged `NO_SOURCE_CITED` may have neither (WARNING). |
| `evidence_item_sources` | DataSource ids | No | Documents, resources or datasets the line rests on. |
| `direction_of_evidence_provided` | EvidenceLineDirectionEnum | Yes | `supports` or `disputes`. There is no neutral. |
| `strength_of_evidence_provided` | string | No | Categorical band, from the rule's `strength_bands` (label, `minimum_score`, `maximum_score`). |
| `score_of_evidence_provided` | float, [0, 1] | No | Strength on the shared 0-1 scale. Direction is not carried by the sign. |
| `interpretation_activities` | EvidenceInterpretationActivity[] | Yes | The interpretation act. A collective act is one activity with `participants`. |
| `computed_by_rule` | AggregationRuleMethod id | No | Required for rule-based lines (profile check). |
| `confidence`, `confidence_basis` | float [0, 1], ConfidenceBasisEnum | No | Data quality. A confidence requires a basis (class rule). |
| `data_quality_flags` | DataQualityFlagEnum[] | No | Failure flags that gate the line (`QUOTE_NOT_FOUND`, `SUSPECTED_HALLUCINATION`, ...). |
| `independence_cluster` | string | No | Cluster assigned by the rule. Only the strongest line per cluster counts. |
| `validity`, `status_changes`, `supersedes` | LineValidityEnum, LineStatusChangeActivity[], ids | No | Invalidation and supersession history. |
| `date_attached`, `last_confirmed`, `last_confirmed_against` | date, date, DataSet id | No | When the evidence was attached and last confirmed against a release. |

Lines are **immutable**. A misreading is corrected by a new line that `supersedes` the
old one. The old line becomes `INVALIDATED`, stays on record and is excluded from the
score. A `LineStatusChangeActivity` records who invalidated, superseded or accepted a line, when
and why. That is also where a reviewer's verdict on an AI's line goes.

### Provenance

| Class | Core parent | Role |
|---|---|---|
| `Agent` | (core) | A person (ORCID), organisation or group, or software agent. Dated `agent_role` and `agent_trust` assessments; `software_version` and `model_name` for software; `members` for panels. |
| `Method` | (core) | A versioned method: guideline, workflow, prompt version, export rule set. |
| `AggregationRuleMethod` | Method | Per claim type: line strengths, `strength_bands`, `confidence_floor`, and `stacked_lines`, which is required when a line rests on other lines. Computes S. |
| `DecisionPolicyMethod` | Method | A human-approved procedure under which an automated system may accept claims: scope, `acceptance_threshold`, pinned rules. It can only accept, and nothing from its `revocation_date` on. |
| `Contribution` | (core) | One agent's role in a claim or item: who, when, and what as (`activity_type`: provider, stakeholder, endorser, extractor, ...). |
| `EvidenceInterpretationActivity` | Activity | The act behind a line: `performed_by`, `date`, `method_type`, `read_coverage`, `access_status`, and the checks an AI act records (`identifier_verified`, `grounding_checked`, `sought_disputing_evidence`, `reasoning_trace`). |
| `AssertionDecisionActivity` | Activity | The decision on the claim (see [below](#two-levels-of-judgement)). |
| `LineStatusChangeActivity` | Activity | Invalidation, supersession or acceptance of a line. |
| `BatchSignOffActivity` | Activity | A one-off curator approval of a filtered result set: re-runnable `filter_query` (in `filter_language`), frozen `result_set` of `packet@version`, `review_bands`, and spot-check errors with their sample size. |
| `OriginActivity` | Activity | How the claim entered Mondo: `derivation_type` (`CLONED_FROM`, `COPIED_FROM`, `INSPIRED_BY`), `source_item`, `source_label`, `source_release`, pipeline and date. |

An act with an outcome of its own is an Activity; a simple who, when and role is a
Contribution. Both share the `CurationContext` slots: `participants`,
`agent_role_at_time` / `agent_trust_at_time` as of the act, `context` (issue, PR, call),
`run_id` and `perspective`. A decision or interpretation has one performer; a panel is one agent.

### Record metadata

`RecordMetadata.record_retrieval_sources` says where and when a concrete record was read.
Each `RetrievalSource` has the `source_resource`, the release (`source_dataset`), the
`retrieval_date`, and in `source_records` the source's own id and label at the time. A
`DataRecord` needs at least one. For a document, `record_metadata.record_resource` names
the resource that holds it. `EvidencePacketCollection.record_metadata` carries
artefact-level encoding provenance.

### Assessments

The core `Assessment` holds every dated or typed judgement about an entity, told apart by
`assessment_type`:

| Type | On | Holds |
|---|---|---|
| `source_quality` | InformationResource | `assessment_score` (q in the inclusion score), `valid_from`, and in `assessment_scope` the claim types it is for |
| `agent_role`, `agent_trust` | Agent | role as outcome, trust as score, `valid_from` |
| `quote_verification` | TextPassage | `VERIFIED`, `FAILED` or `NOT_CHECKED` as outcome |
| `resolution_review` | resolution results and steps | the reviewer's verdict, assessor and date |

## Two levels of judgement

SIEVE keeps two judgements apart:

1. **Evidence line**: does this item bear on the claim, which way, how strongly? Made
   by an interpreter (curator, panel, pipeline, AI agent), recorded with its
   `EvidenceInterpretationActivity`, immutable once made.
2. **`AssertionDecisionActivity`**: does the claim go into Mondo? Made over all lines, and
   recorded with what it was given on.

| Field | Description |
|---|---|
| `outcome` | `ACCEPTED`, `REJECTED`, `CONTROVERSIAL`, `DEFERRED`. |
| `route` | `INDIVIDUAL_SIGN_OFF`, `CONSENSUS_SIGN_OFF`, `DELEGATED_POLICY`, `PROVIDER_AUTHORITY`, `BATCH_SIGN_OFF`. |
| `inclusion_score`, `score_band`, `aggregation_rule` | S at decision time, its band, and the rule version that computed it. |
| `signed_packet_version` | The packet version decided on. A later version re-queues the claim. |
| `policy`, `threshold_passed` | For policy routes. |
| `batch`, `review_depth` | For batch sign-offs. A `NONE`-depth approval adds no evidence. |
| `evidence_line` | The expert line this decision contributed, if any. |
| `performed_by`, `date`, `rationale`, `context` | Who decided, when, why, where. |

Every claim rests on a human decision, made per claim (sign-off, consensus, batch) or
per policy. Class rules enforce that automated routes (`DELEGATED_POLICY`,
`PROVIDER_AUTHORITY`) can only accept and must name their policy, and that a batch
decision names its batch and review depth. Decisions accumulate: claims are
re-evaluated when rules, policies or evidence change.

## Three axes: provenance, evidence, data quality

Three questions are recorded separately, so one cannot stand in for another:

- **Provenance**: where did this come from, and who did what? `OriginActivity`,
  resolution results, contributions and retrieval sources. "Cloned from OMIM" is
  origin, not evidence that the term is right.
- **Evidence**: does it support or dispute the claim, and how strongly? Line
  `direction_of_evidence_provided` and `score_of_evidence_provided` in [0, 1].
- **Data quality**: was the evidence read and linked correctly? `confidence` on
  lines and resolution results, with a required `confidence_basis` (`MEASURED`,
  `DETERMINISTIC`, `PRIOR`). Confidence gates or discounts a line. It never rewrites
  the line's strength.

## The inclusion score

`statement.inclusion_score` is the **inclusion score S** in [-1, 1]: one number saying whether
the claim should be in Mondo. The claim type's `AggregationRuleMethod` computes it (decision
D-063):

```text
w_i = d_i * s_i * q_i * c_i     direction (+1/-1), strength, source prior, confidence
one line per independence cluster (the strongest)
L   = L0 + k * sum(w_i)          L0 = claim prior (claim type + proposing channel)
S   = tanh(L / 2)                = 2 * P(true) - 1
```

Lines whose confidence is below the rule's `confidence_floor` are excluded. Above it,
confidence discounts the line, so a misread contributes nothing rather than negative
evidence. `statement.strength` is the band of S and `statement.direction` its sign.
S is computed, not asserted: a signer's view goes in as an expert line, not as an edit
to S. The S that a decision was given on is copied to `AssertionDecisionActivity.inclusion_score`.

`sieve.inclusion_score.score_packet` is the reference implementation; it reads every
parameter from the packet's frozen rule. Some S values stored in older example packets
were typed in by hand and may not match it.

## Validation

Two layers check a packet.

**linkml-validate** checks ranges, enums, predicate value sets, cardinality and the class rules:

```bash
uv run linkml-validate -s schema/sieve.yaml -C EvidencePacket packet.yaml
uv run linkml-validate -s schema/sieve.yaml -C SieveRegistry registry.yaml
```

!!! warning "Quote dates in YAML"
    linkml-validate parses unquoted YAML dates (`date: 2026-10-20`) into date objects,
    which the generated JSON Schema rejects. Quote them (`date: "2026-10-20"`) or
    validate a JSON copy. The test suite loads YAML with dates kept as strings.

**`sieve.profile_checks.check_packet`** covers what linkml-validate cannot: the
claim-evidence matrix, copy consistency, dangling id links, read coverage on
document-based lines, methods on AI and rule-based lines, resolution results next to
their focus with contiguous steps, dated assessments, supersession, intervals, retrieval
paths, and whether a policy or batch covers the decision that names it. `check_packets` checks a
whole collection and reports packet versions that occur twice. It also reports WARNING states that need a person
(obsolete-to-obsolete mappings, definitions with no source, read coverage not
recorded). Every issue names the requirement it enforces. See the [Python API](api.md#sieveprofile_checks).

## A complete example

A mapping claim accepted in a batch sign-off, adapted from
`tests/data/profile/valid/c006_down_syndrome_icd10cm_batch.yaml`. The ids `sieve:rule/...`,
`sieve:batch/...`, `sieve:release/...` and `infores:...` resolve in the packet's own
`reference_snapshot`, a frozen copy of the entries in the registry
(`tests/data/profile/registry.yaml`). The snapshot is left out of the excerpt below.

```yaml
id: sieve:pkt/MONDO_0008608-exact-ICD10CM_Q90
type: EvidencePacket
version: "2026-10-25"
statement:
  id: sieve:st/MONDO_0008608-exact-ICD10CM_Q90
  type: MappingStatement
  subject: {code: MONDO:0008608}
  predicate: {code: skos:exactMatch}
  object: {code: ICD10CM:Q90}
  preferred: true
  valid_direction: BOTH
  review_state: VERIFIED
  proposing_channel: LEXICAL_PIPELINE
  inclusion_score: 0.93
  strength: strong
  direction: supports
  evidence_sources: [infores:icd10cm]
  has_evidence_lines:
    - id: sieve:el/q90-lexical
      type: EvidenceLine
      has_evidence_items:
        - id: sieve:score/q90-lexical
          type: ComputationalScoreDataItem
          value: 0.97
          specified_by: [sieve:method/lexmatch]
          software_version: oak-0.6
          parameters: "normalize=true"
      direction_of_evidence_provided: supports
      strength_of_evidence_provided: weak
      score_of_evidence_provided: 0.3
      computed_by_rule: sieve:rule/mapping-v1.0
      interpretation_activities:
        - id: sieve:act/q90-lexical
          type: EvidenceInterpretationActivity
          performed_by: [sieve:agent/concordance-pipeline]
          date: "2026-10-24"
          method_type: RULE_BASED_STRENGTH
          specified_by: [sieve:method/mondo-mapping-guide]
    - id: sieve:el/q90-record
      type: EvidenceLine
      has_evidence_items:
        - id: ICD10CM:Q90
          type: DataRecord
          label: Down syndrome
          obsolete_in_source: false
          maintained_in: infores:icd10cm
          record_metadata:
            record_retrieval_sources:
              - id: ICD10CM:Q90@infores:icd10cm
                source_resource: infores:icd10cm
                source_dataset: sieve:release/icd10cm-2026
                source_records:
                  - {record_name: Down syndrome}
                retrieval_date: "2026-10-01"
      direction_of_evidence_provided: supports
      strength_of_evidence_provided: strong
      score_of_evidence_provided: 0.8
      computed_by_rule: sieve:rule/mapping-v1.0
      interpretation_activities:
        - id: sieve:act/q90-record
          type: EvidenceInterpretationActivity
          performed_by: [orcid:0000-0001-5208-3432]
          date: "2026-10-25"
          method_type: EXPERT_JUDGEMENT
          specified_by: [sieve:method/mondo-mapping-guide]
          read_coverage: STRUCTURED_RECORD
  assertion_decisions:
    - id: sieve:dec/q90-batch
      type: AssertionDecisionActivity
      performed_by: [orcid:0000-0001-5208-3432]
      date: "2026-10-25"
      outcome: ACCEPTED
      route: BATCH_SIGN_OFF
      batch: sieve:batch/mappings-2026-10-25
      review_depth: EYEBALLED
      inclusion_score: 0.93
      score_band: strong
      aggregation_rule: sieve:rule/mapping-v1.0
      signed_packet_version: "2026-10-25"
```

The other examples in `tests/data/profile/valid/` cover a synonym accepted under a
policy (C003), a negative subclass claim with disputing evidence (C005) and a
gene-disease claim with an AI-extracted passage and a panel sign-off (C007). More
packets are in `inbox/examples/`.

## Coming from the model before 2026-12-26

`sieve.migrate.migrate_packet` converts a packet of the earlier profile. It changes no
claim, decision or stored score, and S computes to the same value.

| Before | Now |
|---|---|
| `SieveStatement`, `SieveEvidenceLine`, `SieveAgent`, `SieveMethod`, `SieveContribution` | the core names, without `Sieve` |
| `subject: MONDO:1` | `subject: {code: MONDO:1}`, and the same for an object that is a concept |
| `DiseaseAttributeStatement` | one of its seven subclasses |
| `score` on the statement | `inclusion_score` |
| `has_evidence_from_sources` | `evidence_sources` |
| `InterpretationActivity` in `contributions` | `EvidenceInterpretationActivity` in `interpretation_activities` |
| `AssertionDecision`, `LineStatusChange`, `OriginEvent`, `BatchSignOff` | the same name ending in `Activity`, with `performed_by` |
| `AggregationRule`, `DecisionPolicy` | `AggregationRuleMethod`, `DecisionPolicyMethod` |
| `ExternalRecord` with `resource` | `DataRecord` with `maintained_in` |
| `Publication`, `WebPage`, `GuidelineDocument` as items | `Document` with a `subtype`, cited in `evidence_item_sources` |
| `statement_text`, `document_version`, `quote_verification` on a passage | `text`, `source_version`, a `quote_verification` assessment |
| `resolution_chains`, `groundings` | a `ClaimResolutionResult` next to the claim or passage |
| `RetrievalMetadata`, `SourceRelease` | `RetrievalSource`, `DataSet` |
| `quality_ratings`, `roles`, `trust_levels` | `assessments` |
| `derives_content_from` | `upstream_resources` |
| `strength_bands: ["strong >= 0.8", ...]` | `StrengthBand` objects: `{label: strong, minimum_score: 0.8}`; `review_bands` likewise |
| `stacked_lines` left out | stated in the rule; `CAP_AND_ADD` was the default |
| `owl:equivalentClass` on `SubclassStatement` | no counterpart; logical definitions are not covered |

## Coming from the pre-profile model

The earlier pre-profile model (`status`, `ConcordanceItem`, ...) is gone. Roughly:

| Before | Now |
|---|---|
| `status`, `CurationDecision` | `statement.review_state` + `statement.assertion_decisions` |
| items inlined in lines | items still nested in lines, now with `id` and `type`, copies identical |
| `ConcordanceItem` | a prior claim, e.g. `SynonymStatement` (the claim) + `DataRecord` (the record) |
| `SieveDocument` with `quote` | `Document` with a subtype, plus `TextPassage` for the quote |
| `ComputationalResult` | `ComputationalScoreDataItem` |
| `AgentContribution` | an expert line with its `EvidenceInterpretationActivity`, or a `Contribution` |
| item `rating` | `LineStatusChangeActivity` on the line |
| `neutral` direction | removed: lines support or dispute |
| Net Evidence Ratio | inclusion score S |
