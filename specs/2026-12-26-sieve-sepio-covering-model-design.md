# SIEVE as a composed SEPIO profile

*Date: 2026-12-26. Supersedes the schema architecture, alignment, decision and
provenance sections of `2026-10-29-sieve-sepio-profile-design.md`. The data shape
(nested evidence, self-contained packets, inclusion score) is unchanged unless stated
here. `2026-12-28-sepio-review-coverage.md` lists every item of the review with its
outcome and the changes made after this spec.*

## Input

Matt Brush reviewed SIEVE v0 (matentzn/sieve#15) and refactored the SEPIO core in
response (sepio-framework/sepio-linkml `320696468`). His review package consists of an
adoption guide, a crosswalk with 12 open decisions, a core change summary, and the
SEPIO Profiling and Development Framework.

## Decisions (approved by Nico, 2026-12-26)

| # | Topic | Decision |
|---|---|---|
| 1 | Scope | Keep every requirement. Mark each class `foundation` or `peripheral` so that review can start with the foundation. |
| 2 | Architecture | Refine core classes under their own names. No `Sieve*` wrapper classes. The published schema is generated from a pinned core and a hand-written profile. |
| 3 | Alignment | `ClaimResolutionResult` > `ConceptResolutionResult` > `ResolutionStepResult`, nested StudyResults, placed next to the source claim in the evidence line. |
| 4 | Documents | A document is a source, not an evidence item. One `Document` class with a subtype. |
| 5 | Decisions | `AssertionDecisionActivity`, `EvidenceInterpretationActivity`, `LineStatusChangeActivity`, `BatchSignOffActivity`. `Contribution` is not subclassed. |
| 6 | Score | S moves to `Statement.inclusion_score`. The core `score` is left out. The calculation does not change. |
| 7 | Logical definitions | `owl:equivalentClass` is removed from `SubclassStatement`. Class expressions are deferred. |
| 8 | Disease attributes | Seven claim types, one per relation, under an abstract `DiseaseAttributeStatement`. |
| 9 | SPO | `Coding` for concepts. Literal objects only for definitions, synonyms and `owl:deprecated`. |
| 10 | Provenance | Core `DataRecord`, `RecordMetadata`, `RetrievalSource`, `DataSet`, `Assessment` replace the SIEVE classes. |

Where Nico went against a recommendation: 7 (recommended: one
`LogicalDefinitionStatement`) and 8 (recommended: keep one class).

## Architecture

    schema/sepio_core.yaml       pinned, unmodified copy of the SEPIO core
    schema/sieve_profile.yaml    hand-written: what SIEVE selects, refines and adds
          |  sieve.schema_build   (just gen-schema)
          v
    schema/sieve.yaml            generated, self-contained LinkML schema

LinkML cannot redefine an imported class, so a profile that keeps the core class names
has to be composed. The build does three things:

1. **Covering model.** It takes the core classes the profile names, removes the optional
   slots listed under `omit`, and adds everything the rest depends on (parents, mixins,
   ranges, enums, types). Definitions are copied unchanged.
2. **Refinement.** `refine:` narrows core slots and adds local slots to the class of the
   same name. Notes are added as `comments`; core descriptions are not edited.
3. **Local classes and enums** are copied as written.

Every element has `sepio_derivation_type` (`reused`, `refined`, `specialized`,
`derived`, `extension`, `deviation`), every deviation its `deviation_reason`. Core classes keep
`class_uri: sepio-model:X` and get a SIEVE `definition_uri`. The schema records the core
commit and SHA-256.

`tests/test_profile_schema.py` checks that the core is the pinned file, that the
covering model is a closed subset with unchanged definitions, that refinements only
narrow, that everything else is declared as an extension or deviation, and that
`sieve.yaml` is current.

### Deviations from the core

- `Statement.object` also accepts a literal string.
- `EvidenceLine` is an `EvidenceItem`, for higher-order lines (EINT.STACKING). Matt
  agrees with this use.

## Resolution results

A line that rests on a claim made in a source's own identifiers holds two items: the
source claim, and one `ClaimResolutionResult` whose `focus` is the id of that claim. It
has one `ConceptResolutionResult` per resolved element (`claim_element`), with
`source_value` and `resolved_value`. A one-step resolution states its type, method and
mapping on the concept result. A resolution with several steps lists them as
`ResolutionStepResult`s, contiguous and numbered. Text passages work the same way.

A resolution result is a companion, not independent evidence. It never enters the
score, and a line cannot rest on one alone. The mapping set is a versioned `DataSet` in
the snapshot, referenced by `source_data_set`. A reviewer's verdict on a step is an
`Assessment` of type `resolution_review`.

## Sources

- `evidence_item_sources` (line) and `evidence_sources` (statement) hold ids. Each
  resolves to an entry of the reference snapshot (resource, dataset, document) or to an
  item nested in the packet.
- A document that is only cited lives in `reference_snapshot.documents`. A document that
  a passage is taken from stays nested under the passage's `reported_in`.
- The claim-evidence matrix is two annotations: `permitted_evidence` (item classes) and
  `permitted_sources` (document subtypes).
- `InformationResource.default_role` stays. It is the resource's usual role; the actual
  role is `RetrievalSource.resource_roles`.

## Assessments

One class, told apart by `assessment_type`: `source_quality` on resources, `agent_role`
and `agent_trust` on agents, `quote_verification` on passages, `resolution_review` on
resolution results. The first three need `valid_from`. `assessment_scope` holds claim
types for `source_quality` (used by the scorer) and a free-text domain for agents (not
used by the scorer, as before).

## Kept local, and why

- `AggregationRuleMethod` and `DecisionPolicyMethod` stay structured.
  `sieve.inclusion_score` reads its parameters from the rule frozen in the packet, so an
  external rule document would break the reproducibility of S.
- `AssertionDecisionActivity` is not dissolved into Statement slots. The slots hold only
  the current state; D-053 and D-064 need the history with the score, rule and packet
  version of each decision.
- `OriginActivity`, `ClaimPrior`, `ProposingChannelEnum`, line validity and supersession
  have no core equivalent.
- Confidence of a resolution stays a slot on the result, because it is output data of
  the resolution, not a later evaluation of it.

## Migration

`sieve.migrate.migrate_packet` converts a packet of the previous model. It does not
change a claim, a score or a decision, and `score_packet` returns the same S before and
after. It raises on `owl:equivalentClass`, which has no target.

Matt's review also found packets in which the source relation was strengthened during
harvesting (DOID xref recorded as `skos:exactMatch`, Orphanet part_of as
`rdfs:subClassOf`, an ICD-10-CM label as an exact synonym). That is a mondo-ai
harvesting question. The migration leaves those claims as they are.

## Not done

- Logical definitions (C004) as class expressions.
- C009 and C010 remain candidates.
- mondo-evidence-browser still uses the previous model. mondo-ai has a migration branch
  (`sieve-sepio-core`).
