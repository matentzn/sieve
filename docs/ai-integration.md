# Authoring Packets as an AI Agent

This page is for AI agents (LLMs, autonomous pipelines) that **produce evidence** for
SIEVE. It covers only the AI-specific parts: what an agent records, and which checks
it must report honestly.

It does not re-teach the data model. Read these first:

- [SIEVE in Plain Terms](primer.md): claims, items, lines, decisions.
- [Data Model](data-model.md): every class and field.

## What you produce

An agent's output is one `EvidencePacket` per claim, in the profile shape (snake_case
slots, `id` and `type` on every entity, evidence items nested in the lines that use
them). An agent typically contributes three things:

- **evidence items it created**: a `TextPassage` with the verbatim quote it
  extracted, plus the `Document` it came from;
- **evidence lines**: its interpretation of those items, each with an
  `EvidenceInterpretationActivity` of `method_type: LLM_JUDGEMENT`;
- **resolution results**: a `ClaimResolutionResult` next to the passage, recording how
  its mentions were resolved to Mondo, HGNC or other ids, step by step.

An agent does **not** write `assertion_decisions` and does not set the inclusion score.
Decisions are made by a person, or by a policy runner acting under a human-approved
`DecisionPolicyMethod`. Leave `review_state: NOT_VERIFIED`, and set
`proposing_channel: AI_AGENT` when the agent proposed the claim.

## What the profile asks of AI evidence

| Where | Field | What to record |
|---|---|---|
| `TextPassage` | `text` | The quote, verbatim. |
| | `reported_in`, `source_version`, `text_location` | Which document and version, and where (section, character offsets). |
| | `assessments` | One of type `quote_verification`, with outcome `VERIFIED` only if a machine check found the quote in the source; otherwise `NOT_CHECKED` or `FAILED`. |
| | `contributions` | The extraction act: `contributor`, `activity_type` with code `sieve:extractor`, `date`, `specified_by` (prompt or workflow version), `run_id`. Required. |
| `EvidenceInterpretationActivity` | `method_type` | `LLM_JUDGEMENT`. |
| | `specified_by` | The prompt or workflow version. Required for AI lines. |
| | `read_coverage`, `access_status` | How much of the document was read (`TITLE_ONLY`, `ABSTRACT_ONLY`, `SECTIONS`, `FULL_TEXT`) and whether it was open. Required on document-based lines. |
| | `identifier_verified`, `grounding_checked` | Whether the cited id resolves and is about the topic, and whether the entities map to the claim's actual terms. |
| | `sought_disputing_evidence` | Whether the search looked for evidence against the claim. |
| | `reasoning_trace` | A link to the trace. The trace itself is not stored. |
| `EvidenceLine` | `confidence`, `confidence_basis` | The probability the evidence was read and linked correctly, and its basis (usually `PRIOR` for a pinned model version, `MEASURED` if a scorer evaluated this input). A confidence without a basis fails validation. |
| | `data_quality_flags` | Flag known failures (`QUOTE_NOT_FOUND`, `IDENTIFIER_UNRESOLVED`, `MISGROUNDED`, `SUSPECTED_HALLUCINATION`). |
| `Agent` (registry) | `software_version`, `model_name`, `assessments` | The agent's version and model. Trust is maintained by the registry, from the agent's record of accepted and invalidated lines. |

Confidence is data quality, not evidence strength. Put your read of how strongly the
evidence bears on the claim in `score_of_evidence_provided`, and your read of whether you
extracted and grounded it correctly in `confidence`.

## An example

Adapted from `tests/data/profile/valid/c007_cf_cftr_panel.yaml` (the passage text is
illustrative):

```yaml
id: sieve:pkt/MONDO_0009061-gene-HGNC_1884
type: EvidencePacket
version: "2026-10-10"
statement:
  id: sieve:st/MONDO_0009061-gene-HGNC_1884
  type: GeneticBasisStatement
  subject: {code: MONDO:0009061, label: cystic fibrosis}
  predicate: {code: RO:0004003, label: has material basis in germline mutation in}
  object: {code: HGNC:1884, label: CFTR}
  review_state: NOT_VERIFIED
  proposing_channel: AI_AGENT
  has_evidence_lines:
    - id: sieve:el/cf-passage
      type: EvidenceLine
      has_evidence_items:              # the passage, written out in full
        - id: sieve:tp/pmid-20301428-1
          type: TextPassage
          text: "Illustrative passage: cystic fibrosis is caused by pathogenic variants in CFTR."
          reported_in:                 # the paper, nested
            - id: PMID:20301428
              type: Document
              subtype: {code: sieve:publication}
              pmid: "20301428"
              generation_context:
                - {code: "PT:review", label: Review}
              record_metadata: {record_resource: infores:pubmed}
          derived_from: [PMID:20301428]  # the same paper by id: the passage depends on it
          source_version: "2025-01"
          text_location: {section: Molecular Genetics, start_offset: 1200, end_offset: 1278}
          assessments:                 # VERIFIED only after a machine check
            - {assessment_type: quote_verification, assessment_outcome: NOT_CHECKED}
          contributions:
            - id: sieve:act/tp-extraction
              type: Contribution
              contributor: sieve:agent/mondo-ai-extractor
              activity_type:
                - {code: sieve:extractor}
              date: "2026-10-10"
              specified_by: [sieve:method/evidence-extraction-prompt]
              run_id: mondo-ai-evidence-2026-10-10-r7
        - id: sieve:tp/pmid-20301428-1#resolution
          type: ClaimResolutionResult
          focus: sieve:tp/pmid-20301428-1   # the passage above
          component_result:
            - id: sieve:chain/tp-cftr
              type: ConceptResolutionResult
              claim_element: object
              source_value: CFTR
              resolved_value: HGNC:1884
              resolution_type: GROUNDING
              resolution_method: LEXICAL_MATCH
              confidence: 0.99
              confidence_basis: MEASURED
      direction_of_evidence_provided: supports
      score_of_evidence_provided: 0.8
      confidence: 0.85
      confidence_basis: PRIOR
      interpretation_activities:
        - id: sieve:act/cf-passage
          type: EvidenceInterpretationActivity
          performed_by: [sieve:agent/mondo-ai-extractor]
          date: "2026-10-10"
          method_type: LLM_JUDGEMENT
          specified_by: [sieve:method/evidence-extraction-prompt]
          read_coverage: FULL_TEXT
          access_status: OPEN_ACCESS
          identifier_verified: VERIFIED
          grounding_checked: VERIFIED
          sought_disputing_evidence: true
          run_id: mondo-ai-evidence-2026-10-10-r7
reference_snapshot: {...}              # frozen copies of the agents, methods and resources referenced
```

If you cite the same passage in a second line, copy it there with the same id. The
copies must be identical.

The full test file lists the two steps behind the resolution of "CFTR" (an LLM
extraction, then a lexical grounding to `HGNC:1884`), an OMIM concordance line, a
reviewer's `LineStatusChangeActivity` accepting the AI line unchanged, and a panel's decision.

## What happens to your lines

A reviewer either accepts a line unchanged, or invalidates it, or writes a corrected
line that supersedes it. Your line is never edited. Each outcome is recorded as a
`LineStatusChangeActivity` and counts towards your agent's trust level.

## Validating your output

```bash
uv run linkml-validate -s schema/sieve.yaml -C EvidencePacket my_packet.yaml
```

```python
import yaml
from sieve.profile_checks import check_packet

issues = check_packet(yaml.safe_load(open("my_packet.yaml")))
errors = [i for i in issues if i.severity == "ERROR"]
```

Quote dates in YAML for linkml-validate. `check_packet` catches what JSON Schema cannot,
including a document-based line without `read_coverage` / `access_status`, an AI line
without `specified_by`, evidence the claim type does not permit, a resolution result
away from its passage, and references to items that are not in the packet. Fix
every ERROR before handing a packet off.

## DO / DON'T

**DO**

- Quote source text **verbatim**, with its location and the document version.
- Cite real, resolvable identifiers, and say whether you checked them.
- Add a `disputes` line when the evidence cuts against the claim.
- Record how much of the document you actually read.
- State a confidence only with its basis.

**DON'T**

- Don't fabricate references, PMIDs, quotes or concordances.
- Don't record a quote as `VERIFIED` or set `identifier_verified: VERIFIED` without a
  machine check.
- Don't write `assertion_decisions`, `review_state: VERIFIED` or the statement's
  `inclusion_score`.
- Don't fold data quality into strength: a shaky extraction gets a low `confidence`,
  not a low `score_of_evidence_provided`.
- Don't use the pre-profile shape (`status`, `SieveDocument`, `ComputationalResult`).
