# SIEVE - Scientific Evidence Evaluation & Verification Environment

An evidence model for Mondo claims, and a curation application built on it.

## Overview

SIEVE records why Mondo believes a claim: the claim, the evidence for and against it,
who interpreted that evidence and how, and who decided to put the claim into Mondo. The
model is a profile of the [SEPIO](https://github.com/sepio-framework/sepio-linkml) core
information model, traced requirement by requirement to the Mondo requirements
collection.

- `schema/sepio_core.yaml`: the SEPIO core, a byte-identical copy of sepio-linkml's
  `sepio_classes.yaml` (commit `3206964`; the tests pin its checksum).
- `schema/sieve_profile.yaml`: what SIEVE omits, refines and adds. Edit this one.
- `schema/sieve.yaml`: the SIEVE schema (`id: https://w3id.org/sieve`), composed from the
  two with `just gen-schema` and self-contained.

Documentation: <https://matentzn.github.io/sieve> (sources in `docs/`). Design:
`specs/2026-12-26-sieve-sepio-covering-model-design.md`, which updates
`specs/2026-10-29-sieve-sepio-profile-design.md`.

> **Status.** The repo holds the schema, the generated Pydantic model, the profile
> checks, the inclusion score and the traceability tooling. The pre-profile application
> layer (Streamlit app, DuckDB store, ingest, RDF export, scoring, `sieve` CLI) was
> removed on 2026-11-20 and is to be rebuilt on the profile.

## Data model

One versioned `EvidencePacket` per claim. The statement is one of ten claim types
(C001–C010: `TermExistenceStatement`, `DefinitionStatement`, `SynonymStatement`,
`SubclassStatement`, `NegativeSubclassStatement`, `MappingStatement`,
`DiseaseAttributeStatement` with a subclass per relation, `SubsetMembershipStatement`,
`MetaclassStatement`, `ValueSetMembershipStatement`), each with its own predicate value
set and the evidence it accepts. Evidence lines (`EvidenceLine`, each with its
`EvidenceInterpretationActivity`) sit on the statement and carry their evidence items in
full: `DataRecord`, prior claims typed by claim type, `TextPassage`,
`ComputationalScoreDataItem`, or other lines. Documents are sources, cited by id. A
`ClaimResolutionResult` next to a prior claim or passage says how its terms were mapped
to Mondo. An item used in several places is copied under the same id, and the copies
must be identical. An `AssertionDecisionActivity` records the outcome, route, inclusion score S in [-1, 1], rule,
policy or batch, and the packet version it was given on. Rules, policies, agents and
information resources are referenced by id and frozen in the packet's
`reference_snapshot`.

```yaml
id: sieve:pkt/MONDO_0008608-excl-MONDO_0003847
type: EvidencePacket
version: "2026-10-20"
statement:
  id: sieve:st/MONDO_0008608-excl-MONDO_0003847
  type: NegativeSubclassStatement
  subject: {code: MONDO:0008608}      # Down syndrome
  predicate: {code: rdfs:subClassOf}
  object: {code: MONDO:0003847}       # hereditary disease
  negated: true
  review_state: VERIFIED
  has_evidence_lines:
    - id: sieve:el/ds-doid-dispute
      type: EvidenceLine
      direction_of_evidence_provided: disputes
      score_of_evidence_provided: 0.5
      interpretation_activities:
        - id: sieve:act/ds-doid-concordance
          type: EvidenceInterpretationActivity
          performed_by: [sieve:agent/concordance-pipeline]   # an id into reference_snapshot
          date: "2026-10-20"
          method_type: COMPUTED_CONCORDANCE
          specified_by: [sieve:method/concordance-workflow]
      has_evidence_items:
        - id: sieve:ca/doid-14250-isa-630
          type: SubclassStatement      # a prior claim, typed by what it claims, nested in full
          subject: {code: DOID:14250}
          predicate: {code: rdfs:subClassOf}
          object: {code: DOID:630}
          reported_in:
            - {id: DOID:14250, type: DataRecord, maintained_in: infores:disease-ontology, record_metadata: {...}}
reference_snapshot: {...}              # frozen agents, methods, rules and resources
```

Full examples: `tests/data/profile/valid/` (C003, C005, C006, C007) and the registry in
`tests/data/profile/registry.yaml`.

## Installation

```bash
uv sync --group dev
```

## Usage

```bash
# Validate a packet (quote dates in YAML)
uv run linkml-validate -s schema/sieve.yaml -C EvidencePacket my_packet.yaml

# Profile checks linkml-validate cannot express (claim-evidence matrix, references, ...)
uv run python -c "import yaml, sys; from sieve.profile_checks import check_packet; print(check_packet(yaml.safe_load(open(sys.argv[1]))))" my_packet.yaml

# After schema or traceability edits
just gen-schema            # recompose schema/sieve.yaml from the core and the profile
just gen-pydantic          # the same, then regenerate src/sieve/datamodel/sieve_models.py
just gen-traceability      # regenerate docs/requirements-traceability.md
just extract-requirements  # re-extract requirements/mondo_requirements.tsv from the workbook

# Tests
just test
```

## Requirements traceability

Each schema element that realises a Mondo requirement carries the requirement ID in
`annotations.requirements` (and decision-log IDs in `annotations.decisions`).
`requirements/traceability.yaml` assigns every requirement to a SEPIO design module
(statement, evidence-item, evidence-line, provenance, record-metadata, utility) and a
disposition. `tests/test_traceability.py` keeps the two consistent, and
`docs/requirements-traceability.md` is the generated matrix.

## Project Structure

```
sieve/
├── schema/
│   ├── sepio_core.yaml           # SEPIO core, unchanged
│   ├── sieve_profile.yaml        # what SIEVE omits, refines and adds (hand-written)
│   ├── sieve.yaml                # SIEVE schema (generated from the two)
│   └── minimal.yaml              # minimal evidence microschema (standalone, not connected to the profile)
├── requirements/                 # Mondo requirements TSV + traceability.yaml
├── scripts/                      # extract_requirements.py, render_traceability.py
├── specs/                        # design specs
├── transform/                    # linkml-map: dismech → minimal
├── monarch_evidence/             # Monarch evidence modelling: SPEC + corpus + analysis
├── src/sieve/
│   ├── datamodel/                # generated Pydantic models + codegen
│   ├── schema_build.py           # compose schema/sieve.yaml
│   ├── migrate.py                # convert packets of the model before 2026-12-26
│   ├── packet_items.py           # walk the nested evidence items
│   ├── profile_checks.py         # profile constraints beyond linkml-validate
│   ├── inclusion_score.py        # reference inclusion score S
│   └── traceability.py           # requirement ↔ schema element index and matrix
├── docs/
└── tests/
    └── data/profile/             # profile example packets and registry
```

## Monarch evidence modelling

`monarch_evidence/` holds the design work behind the evidence schemas: a
[specification](monarch_evidence/SPEC.md), a
[corpus](monarch_evidence/examples/README.md) of real records from DisMech, MeDIC and
mondo-ai, and an [analysis](monarch_evidence/analysis/requirements-matrix.md) of which
requirements are met where. How the minimal microschema relates to the new profile is
open (`issues/issue_minimal_kernel_vs_profile.md`).

## License

Apache-2.0
