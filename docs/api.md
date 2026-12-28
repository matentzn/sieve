# Python API Reference

For what the model fields mean, see the [Data Model](data-model.md).

| Module | Purpose |
|--------|---------|
| `sieve.datamodel` | Generated Pydantic models |
| `sieve.datamodel.codegen` | Generate the models from the schema |
| `sieve.schema_build` | Compose `schema/sieve.yaml` from the core and the profile |
| `sieve.migrate` | Convert packets of the model before 2026-12-26 |
| `sieve.packet_items` | Walk the nested evidence items of a packet |
| `sieve.profile_checks` | Profile constraints beyond linkml-validate |
| `sieve.inclusion_score` | Reference inclusion score S of a packet |
| `sieve.traceability` | Requirement-to-schema traceability |

The application layer of the pre-profile model (Streamlit review app, DuckDB store,
ingest / export, scoring, CLI) was removed on 2026-11-20; it is to be rebuilt on the
profile.

---

## sieve.datamodel

Pydantic v2 classes generated from `schema/sieve.yaml` into
`sieve.datamodel.sieve_models`. The package re-exports the main ones:

```python
from sieve.datamodel import (
    EvidencePacket, SieveRegistry,
    Statement,                            # abstract; the claim types below
    TermExistenceStatement, DefinitionStatement, SynonymStatement,
    SubclassStatement, NegativeSubclassStatement, MappingStatement,
    DiseaseAttributeStatement,            # abstract; seven subclasses in sieve_models
    SubsetMembershipStatement, MetaclassStatement, ValueSetMembershipStatement,
    DataRecord, TextPassage, ComputationalScoreDataItem, ClaimResolutionResult,
    Document, DataSet, InformationResource,
    EvidenceLine, EvidenceInterpretationActivity, AssertionDecisionActivity,
    Agent, DecisionPolicyMethod,
)
```

Everything else (`GeneticBasisStatement`, `OriginActivity`, `ConceptResolutionResult`,
`AggregationRuleMethod`, `BatchSignOffActivity`, the enums, ...) is in
`sieve.datamodel.sieve_models`. Field names are the schema's snake_case names. The
`type` slot is a type designator, so validating a dict picks the concrete classes,
nested evidence items included:

```python
import yaml
from sieve.datamodel import EvidencePacket

data = yaml.safe_load(open("tests/data/profile/valid/c007_cf_cftr_panel.yaml"))
packet = EvidencePacket.model_validate(data)
type(packet.statement).__name__          # "GeneticBasisStatement"
packet.statement.inclusion_score         # 0.97
passage = packet.statement.has_evidence_lines[1].has_evidence_items[0]
type(passage).__name__                   # "TextPassage"
passage.assessments[0].assessment_outcome  # "NOT_CHECKED"
```

`sieve.packet_items` walks the nested items without the Pydantic model:
`iter_items(packet)` yields every item copy, `item_copies(packet)` groups them by id,
and `find_item(packet, id)` returns one.

---

## sieve.datamodel.codegen

```python
from sieve.datamodel.codegen import generate_pydantic, fix_date_shadowing, raise_recursion_limit

def generate_pydantic(schema_path: str | Path) -> str   # module source for the schema
def fix_date_shadowing(code: str) -> str                # alias the date type as _Date
def raise_recursion_limit(code: str) -> str             # lift the recursion limit in the module
```

A `date` slot shadows the `date` type inside generated class bodies
on Python 3.10; `fix_date_shadowing` refers to the type through `_Date` instead. The
core's `type` slot is a type designator, so every slot ranged on a core class becomes a
union of its subclasses; `raise_recursion_limit` lifts the recursion limit in the
generated module, because Pydantic needs more than 1000 frames to build those models.
Run it through `just gen-pydantic`, or directly:

```bash
uv run python src/sieve/datamodel/codegen.py schema/sieve.yaml src/sieve/datamodel/sieve_models.py
```

---

## sieve.profile_checks

```python
from sieve.profile_checks import check_packet, check_packets, Issue, permitted_evidence, permitted_sources

def check_packet(packet: dict[str, Any],
                 obsolete_terms: set[str] | frozenset[str] = frozenset()) -> list[Issue]

@dataclass(frozen=True)
class Issue:
    severity: Literal["ERROR", "WARNING"]
    code: str            # e.g. "NEGATION", "EVIDENCE_NOT_PERMITTED"
    message: str
    requirement: str     # the requirement ID the check enforces

def permitted_evidence(sv: SchemaView, claim_type: str) -> set[str]   # item classes
def permitted_sources(sv: SchemaView, claim_type: str) -> set[str]    # document subtypes
```

`check_packet` takes a packet as a plain dict (as loaded from YAML or JSON) and returns
an empty list when it passes. `obsolete_terms` lists Mondo terms known to be obsolete;
subject obsolescence is read from term status, not stored on mappings.

`check_packets` does the same for many packets and also reports a packet version that occurs
twice.

| Code | Severity | Requirement |
|---|---|---|
| `NEGATION` | ERROR | `NegativeSubclassStatement` without `negated: true`, or a negated `SubclassStatement` (C005) |
| `PREFERRED_NOT_EXACT` | ERROR | `preferred` on a mapping that is not `skos:exactMatch` (C006) |
| `OBJECT_KIND` | ERROR | a literal object on a term-existence claim other than `owl:deprecated` "true", or the reverse (C001) |
| `DIRECTION_SIGN` | ERROR | `direction` is not the sign of `inclusion_score` (PROV.ASSERTION.CONFIDENCE_SCORE) |
| `COPY_DIVERGENCE` | ERROR | two copies of a nested item share an id but differ (EINT.REQUIRED) |
| `DANGLING_REFERENCE` | ERROR | a link that stays an id (`supersedes`, `replacement_line`, `derived_from`, `evidence_line`) names no item or line in the packet (EINT.REQUIRED) |
| `EVIDENCE_NOT_PERMITTED` | ERROR | item class or cited document not in the claim-evidence matrix (MATRIX.C00N) |
| `READ_COVERAGE` | ERROR | document-based line without `read_coverage` / `access_status` (PROV.SA.EXECUTION) |
| `METHOD_REQUIRED` | ERROR | AI or rule-based line without `specified_by`, or rule-based line without `computed_by_rule` (PROV.INTERP.METHODS) |
| `SUPERSEDED_NOT_INVALIDATED` | ERROR | a superseded line is still VALID (EINT.FLAT_COLLAPSE) |
| `CHAIN_CONTIGUITY` | ERROR | resolution steps do not connect `source_value` to `resolved_value` (PROV.SA.EXECUTION) |
| `RESOLUTION_FOCUS` | ERROR | a `ClaimResolutionResult` is not next to the claim or passage it resolves (PROV.SA.EXECUTION) |
| `STEP_ORDER` | ERROR | resolution steps are not numbered 1, 2, ... in order (PROV.SA.EXECUTION) |
| `GROUNDING_INPUT_IS_ID` | ERROR | a GROUNDING step reads a CURIE; id-to-id steps are NORMALIZATION (PROV.SA.METHOD_TYPES) |
| `QUOTE_NOT_CHECKED` | ERROR | a passage has no `quote_verification` assessment (PROV.EI.EXECUTION) |
| `ASSESSMENT_UNDATED`, `ASSESSMENT_OUTCOME` | ERROR | a rating without `valid_from`, or an unknown outcome (PROV.EI.QUALITY, PROV.EI.EXECUTION) |
| `RETRIEVAL_SOURCE`, `WEB_PAGE_URL` | ERROR | a record without a retrieval source, a web page without a URL |
| `UNRESOLVED_REFERENCE` | ERROR | an id is not in the packet's `reference_snapshot` (PROV.ASSERTION.METHODS) |
| `BLIND_APPROVAL_EVIDENCE` | ERROR | a `review_depth: NONE` decision contributes an evidence line |
| `OBJECT_NAMESPACE`, `OBSOLETE_TO_OBSOLETE`, `DEFINITION_WITHOUT_SOURCE`, `CONCORDANCE_DIRECTION`, `READ_COVERAGE_NOT_RECORDED` | WARNING | states that need a person |

```python
import yaml
from sieve.profile_checks import check_packet

packet = yaml.safe_load(open("tests/data/profile/valid/c005_down_syndrome_not_hereditary.yaml"))
check_packet(packet)                     # []
packet["statement"]["negated"] = False
check_packet(packet)
# [Issue(severity='ERROR', code='NEGATION',
#        message='a NegativeSubclassStatement must have negated = true', requirement='C005')]
```

---

## sieve.traceability

```python
from sieve.traceability import (
    SCHEMA, CORE_SCHEMA, REQUIREMENTS_TSV, TRACEABILITY_YAML,   # paths
    load_requirements,     # () -> dict[str, dict[str, str]]  rows keyed by requirement ID
    load_traceability,     # () -> dict  {"modules": ..., "requirements": ...}
    schema_elements,       # (sv) -> list[(path, element)]  Class, Class.slot, Enum, Enum.value
    collect_annotations,   # (sv, key="requirements") -> dict[str, list[str]]
    render_markdown,       # (sv=None) -> str  the docs/requirements-traceability.md page
)
```

```python
from linkml_runtime.utils.schemaview import SchemaView
from sieve.traceability import SCHEMA, collect_annotations, load_traceability

sv = SchemaView(str(SCHEMA))
collect_annotations(sv)["C005"]
# ['Statement.negated', 'NegativeSubclassStatement', 'NegativeSubclassStatement.negated',
#  'ClaimTypeEnum.NegativeSubclassStatement', 'SubclassPredicateEnum']
load_traceability()["requirements"]["C005"]["disposition"]   # 'modelled'
collect_annotations(sv, key="decisions")["D-063"]            # elements behind decision D-063
```

`just gen-traceability` writes `render_markdown()` to
`docs/requirements-traceability.md`.
