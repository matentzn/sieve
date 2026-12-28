# Architecture

For the packet shape, start with the [Primer](primer.md); for every field, see the
[Data Model](data-model.md).

## The pieces

```mermaid
flowchart LR
    CORE[schema/sepio_core.yaml<br/>SEPIO core, unchanged] --> BUILD[sieve.schema_build]
    DIFF[schema/sieve_profile.yaml<br/>omit, refine, add] --> BUILD
    BUILD --> PROF[schema/sieve.yaml<br/>SIEVE schema]
    REQ[requirements/<br/>mondo_requirements.tsv<br/>traceability.yaml] --> TRACE[sieve.traceability]
    PROF --> TRACE
    TRACE --> MD[docs/requirements-traceability.md]
    PROF --> GEN[sieve.datamodel.codegen] --> PYD[datamodel/sieve_models.py]
    PROF --> LV[linkml-validate]
    PROF --> PC[sieve.profile_checks]
    PKT[packet YAML / JSON] --> LV
    PKT --> PC
```

## Schema and model

### `schema/`

- **`sepio_core.yaml`**: a byte-identical copy of `sepio_classes.yaml` from
  sepio-linkml (commit `3206964`). `tests/test_profile_schema.py` pins its checksum, so
  it cannot be edited by accident.
- **`sieve_profile.yaml`**: the hand-written part. `omit` lists optional core slots SIEVE
  leaves out, with the reason; `refine` narrows or extends core classes under their own
  names; `classes` and `enums` hold SIEVE's own. The claim-evidence matrix is declared as
  `permitted_evidence` and `permitted_sources` annotations on each claim type.
- **`sieve.yaml`**: composed from the two by `sieve.schema_build` (`just gen-schema`): the
  core classes SIEVE uses and everything they refer to, with the core definitions, plus
  SIEVE's classes. Do not edit it; a test fails if it is stale.
- **`minimal.yaml`**: the separate minimal microschema (see
  [Minimal Evidence Model](monarch-evidence.md)). It is not imported by the profile.

### `datamodel/`

- **`sieve_models.py`**: Pydantic v2 classes generated from `schema/sieve.yaml`.
  Regenerate with `just gen-pydantic`; `tests/test_profile_schema.py` fails if the
  checked-in file is stale.
- **`codegen.py`**: wraps the LinkML Pydantic generator. A `date`
  slot shadows the `date` type in generated code on Python 3.10, so the generator
  output refers to the type through an alias.
- **`__init__.py`**: re-exports the packet, claim-type, item, line, provenance and
  registry classes.

The `type` slot is a type designator throughout, so
`EvidencePacket.model_validate(data)` instantiates the concrete claim type and item
classes without a custom loader.

### `profile_checks.py`

`check_packet(packet)` runs the checks LinkML validation cannot express: the
claim-evidence matrix, dangling item references, read coverage and methods on AI and
rule-based lines, resolution results, assessments, supersession, blind approvals, and
WARNING states. It works on the packet as a plain dict, and every
`Issue` names the requirement it enforces.

### `migrate.py`

`migrate_packet(packet)` converts a packet of the model before 2026-12-26. See the
[Data Model](data-model.md#coming-from-the-model-before-2026-12-26) for what moved.

### `traceability.py` and `requirements/`

- `requirements/mondo_requirements.tsv`: the requirement rows, extracted from the
  Mondo requirements workbook by `scripts/extract_requirements.py`
  (`just extract-requirements`).
- `requirements/traceability.yaml`: per requirement, its SEPIO design module,
  disposition (`modelled`, `negative_constraint`, `not_desired`, `out_of_scope`),
  decisions and rationale.
- `sieve.traceability` joins those with the `annotations.requirements` on schema
  elements and renders `docs/requirements-traceability.md`
  (`scripts/render_traceability.py`, `just gen-traceability`).
- `tests/test_traceability.py` keeps the three consistent, including that the rendered
  page is current.

## Not yet rebuilt

The pre-profile application layer (Streamlit review app, DuckDB store, ingest / export,
Net Evidence Ratio scoring, CLI, ORCID login) and the minimal-to-SIEVE transform were
removed on 2026-11-20. A rebuild on the profile maps the old flow as follows: packet
`status` becomes `review_state` plus `assertion_decisions`, `CurationDecision` becomes
`AssertionDecisionActivity`, per-item ratings become `LineStatusChangeActivity`s, and the Net Evidence
Ratio becomes the inclusion score (`sieve.inclusion_score`).

## Design notes

- **Canonical core, unchanged.** The profile states its differences from the core in one file, and
  tests check that core definitions are untouched and slots only narrow. A core update
  is a new copy of one file, a rebuild, and a look at what the tests report. The two
  deviations are declared in the schema with their reasons.
- **Traceability next to the model.** Requirement IDs sit on the schema elements that
  realise them, so the mapping cannot drift from the model; tests enforce both
  directions.
- **Two validation layers.** JSON Schema (via linkml-validate) for structure and class
  rules; `profile_checks` for anything that depends on several objects or on the
  claim type.
- **One packet per claim, versioned.** Decisions name the packet version they were
  given on, so a change in evidence re-queues the claim instead of silently inheriting
  an old sign-off.
- **YAML packets**: human-readable, diff-friendly, and easy to keep under version
  control next to ontology work.
