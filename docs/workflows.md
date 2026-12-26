# Workflows

Recipes for authoring and checking packets against the SIEVE profile, and for keeping
the generated artefacts current. If you are new to the packet shape, read the
[Primer](primer.md) first; for every field see the [Data Model](data-model.md).

---

## 1. Author a packet by hand

A packet is one YAML file per claim: the statement, with its lines, origin and
decisions, and each line carrying its evidence items in full. Every entity has an `id`
and a `type`. This synonym claim, copied from OMIM in 2019 and
corroborated by the current OMIM release, is adapted from
`tests/data/profile/valid/c003_spoan_synonym_policy.yaml`:

```yaml
id: sieve:pkt/MONDO_0012297-syn-SPOAN
type: EvidencePacket
version: "2026-10-20"
statement:
  id: sieve:st/MONDO_0012297-syn-SPOAN
  type: SynonymStatement
  subject: {code: MONDO:0012297}
  predicate: {code: oboInOwl:hasExactSynonym}
  object: SPOAN syndrome
  review_state: NOT_VERIFIED
  proposing_channel: SOURCE_INGEST
  origin:                              # where the claim came from (not evidence)
    - id: sieve:origin/spoan-omim
      type: OriginActivity
      derivation_type: COPIED_FROM
      source_item:                     # the OMIM record, copy 1 (here it is the origin)
        id: OMIM:609541
        type: DataRecord
        generation_context:
          - {code: "sieve:basis_unknown"}
        maintained_in: infores:omim
        record_metadata:
          record_retrieval_sources:
            - id: OMIM:609541@infores:omim
              source_resource: infores:omim
              source_dataset: sieve:release/omim-2026-10-01
              retrieval_date: "2026-10-02"
      source_label: SPOAN syndrome
      source_release: sieve:release/omim-2019-04-30
      performed_by: [sieve:agent/concordance-pipeline]
      date: "2019-05-02"
  has_evidence_lines:                  # what corroborates it now
    - id: sieve:el/spoan-omim
      type: EvidenceLine
      has_evidence_items:
        - id: sieve:ca/omim-609541-syn
          type: SynonymStatement       # OMIM's own synonym claim
          subject: {code: OMIM:609541}
          predicate: {code: oboInOwl:hasExactSynonym}
          object: SPOAN syndrome
          reported_in:
            - id: OMIM:609541          # the same record, copy 2 (here it is evidence)
              type: DataRecord
              generation_context:
                - {code: "sieve:basis_unknown"}
              maintained_in: infores:omim
              record_metadata:
                record_retrieval_sources:
                  - id: OMIM:609541@infores:omim
                    source_resource: infores:omim
                    source_dataset: sieve:release/omim-2026-10-01
                    retrieval_date: "2026-10-02"
        - id: sieve:ca/omim-609541-syn#resolution
          type: ClaimResolutionResult  # how the OMIM id was matched to Mondo
          focus: sieve:ca/omim-609541-syn
          component_result:
            - id: sieve:chain/omim-609541
              type: ConceptResolutionResult
              claim_element: subject
              source_value: OMIM:609541
              resolved_value: MONDO:0012297
              resolution_type: NORMALIZATION
              resolution_method: SOURCE_ASSERTED
              mapping_predicate: skos:exactMatch
              quality_category: normalization_curated
              confidence: 1.0
              confidence_basis: DETERMINISTIC
              source_data_set: [sieve:mapping-set/unnamed@2026-10-01]
      direction_of_evidence_provided: supports
      strength_of_evidence_provided: strong
      score_of_evidence_provided: 0.9
      computed_by_rule: sieve:rule/synonym-v1.1
      confidence: 1.0
      confidence_basis: DETERMINISTIC
      date_attached: "2019-05-02"
      last_confirmed: "2026-10-01"
      last_confirmed_against: sieve:release/omim-2026-10-01
      interpretation_activities:
        - id: sieve:act/spoan-omim
          type: EvidenceInterpretationActivity
          performed_by: [sieve:agent/concordance-pipeline]
          date: "2026-10-20"
          method_type: COMPUTED_CONCORDANCE
          specified_by: [sieve:method/concordance-workflow]
          read_coverage: STRUCTURED_RECORD
reference_snapshot: {...}              # frozen copies of the rule, datasets, agents, methods, resources
```

Notes:

- Pick the statement `type` for the claim (`SynonymStatement`, `MappingStatement`,
  ...); it fixes which predicates and which item classes are allowed.
- Write each item out in full where it is used. An item used twice (here the OMIM
  record, as origin and as evidence) is copied with the same id, and the copies must
  be identical; `sieve.profile_checks` reports `COPY_DIVERGENCE` otherwise.
- A concept is a Coding (`{code: MONDO:0012297}`); definition and synonym text is a plain
  string.
- A paper goes in the line's `evidence_item_sources` by id, with the `Document` in the
  snapshot's `documents`. A quote from it is a `TextPassage` item.
- Rules, datasets, agents and methods (`sieve:rule/...`, `sieve:release/...`,
  `infores:...`) are ids. Each packet carries a frozen copy of the entries it uses in
  its `reference_snapshot`, taken from a `SieveRegistry`; see
  `tests/data/profile/registry.yaml`.
- A new claim usually has no `assertion_decisions` yet. The full test file adds the
  policy-based acceptance.
- Quote dates, so linkml-validate reads them as strings.

---

## 2. Validate

Two steps. First the schema, with linkml-validate:

```bash
uv run linkml-validate -s schema/sieve.yaml -C EvidencePacket inbox/my_packet.yaml
uv run linkml-validate -s schema/sieve.yaml -C SieveRegistry  registry.yaml
```

It prints `No issues found`, or one `[ERROR]` line per problem, and exits non-zero on
errors. A statement error inside a packet is reported as "not valid under any of the
given schemas in /statement", because the statement can be any claim type. To see the
specific reason, validate the statement on its own against its class (for example
`-C SynonymStatement` on a file holding only the statement).

Then the profile checks:

```python
import yaml
from sieve.profile_checks import check_packet

packet = yaml.safe_load(open("inbox/my_packet.yaml"))
for issue in check_packet(packet):
    print(issue.severity, issue.code, issue.requirement, issue.message)
```

An empty list means the packet passes. ERRORs are profile violations; WARNINGs are
states that need a person (for example a definition with no evidence and no origin).
Pass `obsolete_terms={...}` to flag obsolete-to-obsolete mappings.

---

## 3. Use the generated Pydantic model

```python
import yaml
from sieve.datamodel import EvidencePacket

packet = EvidencePacket.model_validate(yaml.safe_load(open("inbox/my_packet.yaml")))
type(packet.statement).__name__     # "SynonymStatement"
packet.statement.has_evidence_lines[0].direction_of_evidence_provided
```

The `type` designators select the concrete classes, so no custom loader is needed.

---

## 4. Convert older packets

```python
from sieve.migrate import migrate_packet

new_packet = migrate_packet(old_packet)   # plain dicts; the input is not modified
```

This takes packets of the model before 2026-12-26. It raises `MigrationError` for a claim
that has no place in the current model (`owl:equivalentClass`).

---

## 5. Keep generated artefacts current

After editing `schema/sieve_profile.yaml` (never `schema/sieve.yaml`, which is generated) or `requirements/traceability.yaml`:

```bash
just gen-pydantic          # recompose schema/sieve.yaml and regenerate the Pydantic models
just gen-traceability      # regenerate docs/requirements-traceability.md
just gen-docs              # regenerate the schema reference in docs/elements/
```

To take a new SEPIO core, replace `schema/sepio_core.yaml` with the upstream file, set its
commit in `schema/sieve_profile.yaml` and its checksum in `tests/test_profile_schema.py`,
run `just gen-pydantic` and then the tests.

When the Mondo requirements workbook changes, re-extract the TSV. The default path
assumes `sepio-linkml` is checked out next to this repository:

```bash
just extract-requirements
just extract-requirements /path/to/Mondo_Requirements_Collection_Forms.xlsx
```

`tests/test_profile_schema.py` and `tests/test_traceability.py` fail if the checked-in
schema, model or traceability page is stale, if a requirement has no trace entry, or if an
annotated requirement ID does not exist.
