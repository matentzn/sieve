# Cohort statistics as evidence: gaps and draft rules

What two hand-written cases show about using cohort statistics as evidence. Written for [dismech#15950](https://github.com/monarch-initiative/dismech/issues/15950). The rules at the end are a proposal and nobody has agreed to them yet.

- [C1](../cohort/c1-fa-transplant.yaml): transplant and marrow failure in Fanconi anemia, 7 results from 4 cohorts
- [C2](../cohort/c2-heds-reproductive.yaml): reproductive events in hypermobile EDS, 6 results from 4 studies

Both validate against `schema/sepio_core.yaml`. Everything SEPIO has no slot for is in `extensions`, and `tests/test_cohort_evidence_cases.py` fails if an extension is not explained in the record.

## What already works

`StudyResult`, `DataItem`, `EvidenceLine` and `Statement` fit. One result can be used by two claims with different strengths (C2: the pregnancy result is moderate for "some women report worsening" and weak for "hormones worsen symptoms"). Conflicting lines can sit under one claim (C2, preterm birth).

## What SEPIO has no slot for

Ordered by how badly the number is misread without it.

| Missing | Example | Possible request to SEPIO |
|---|---|---|
| Comparison group | Every odds ratio in C2, the comparison of deaths in C1 | A second group on `StudyResult`, or groups with roles |
| Time or age the value refers to | "43%" without "by age 48" | A time horizon on `DataItem` |
| Outcome definition | Israeli marrow failure (82%) includes transplant, the NCI figure (70.4%) counts only severe failure leading to transplant or death | A definition of the measured outcome on `DataItem` |
| Case definition | EDS by discharge code against hEDS confirmed by an expert | A definition on `StudyGroup`, able to point at a computable phenotype |
| Adjustment | 1.47 is adjusted, 1.35 probably is not | Covariates, or an adjusted yes/no, on the estimate |
| Competing risks and follow-up | 43% allows for them, 53% and 20% do not | A statistical method on the estimate |
| What was counted | Women, births and hospital stays | A unit for `member_count` |
| Quote | All 13 results | A quote slot next to `reported_in` |
| Shared patients | Two rates from one cohort | An independence key, as SIEVE has |

Three smaller problems in the schema itself:

- `Extension.value` is described as "any primitive or structured object" but has no range, so only strings validate.
- `confidence_interval` is a `DataItem` with a string value, so "0.3 to 1.2" cannot be compared with 1.
- Evidence items are contained in a line. There is no way to say that a stub refers to a result held elsewhere. Already drafted as an issue: `~/ws/notes/evidence/issues/issue_sepio_id_references.md`.

FHIR's `Evidence` resource has roles for population, exposure and reference exposure. Worth comparing before asking SEPIO for new slots.

## Draft rules: what a cohort result can argue for

| Claim | Cohort result alone | Case |
|---|---|---|
| X happens in some share of patients (by some age) | Yes, up to strong, if the result measures X itself | C1, marrow failure |
| X and Y occur together, or X happens around Y | Yes, up to moderate | C2, pregnancy |
| X raises the risk of Y | Weak, unless there is a comparison group, adjustment, and a population that matches the claim | C2, preterm birth |
| X causes Y, or treatment X works | Weak at most, never enough alone | C1, survival. C2, hormones |

1. **Whether the edge exists does not matter.** The kind of claim does. The hEDS study can support a new claim in dismech ("some women report worsening"), as long as it is worded as what was measured.
2. **A treatment is not a phenotype.** Transplant rates are weak evidence of how common marrow failure is: in the Turkish cohort 95.4% had marrow failure and 20% had a transplant. The same applies to any drug or procedure code used as a stand-in for a condition.
3. **Never pool two rates without the same time horizon, outcome definition and denominator.** 43%, 53% and 20% are three different quantities.
4. **A result about a broader population is weakened, not discarded.** "Any EDS" says something about hEDS, but less.
5. **A wide interval is neutral.** The Swedish result (0.3 to 1.2) neither supports nor refutes.
6. **Results from the same patients count once.**

## Where the starting rule broke

The spec started from "cohort data can support frequency, co-occurrence and timing, and cannot establish a causal claim alone". Two corrections:

- "Cannot establish" does not say what to do with the evidence. Both causal claims here get a weak supporting line, so the rule should set a ceiling on strength and not exclude the evidence.
- Timing within the same person (C2) is better evidence for a cause than a comparison between patients (C1, survival), because each woman is her own control. The table does not make this distinction yet.

## Not tested

No case uses a health-record network such as All of Us, Cosmos or TriNetX. Small-cell suppression, data versions, restricted access and lab value distributions are untested. A third case would need a paper with open full text, or an analysis someone has already run.
