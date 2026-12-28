# Coverage of the SEPIO review

*Date: 2026-12-28. Companion to `2026-12-26-sieve-sepio-covering-model-design.md`.*

Matt Brush's review of SIEVE v0 consists of the adoption guide, the core change summary,
the review notes, the requirement crosswalk (feedback items F-02 to F-49, decision gates
M01 to M12, tests T01 to T26) and the SEPIO Profiling and Development Framework. This
document lists every item with its outcome. The status of a decision gate is SIEVE's
position; Matt has not signed off on any of them.

Not read: the sheet "Agent rep of SIEVE Model" and one of two copies of the framework
document. Neither is shared with us.

- **done**: in the model since 2026-12-26
- **added**: changed on 2026-12-28, after comparing the profile with the full review
- **differs**: SIEVE does something else on purpose, see [Deliberate differences](#deliberate-differences)
- **open**: needs a decision

## Changes made on 2026-12-28

Model:

- `resolution_outcome` (`RESOLVED`, `AMBIGUOUS`, `INCOMPLETE`, `FAILED`) on resolution results. `resolved_value` and `output_value` are absent when a resolution did not succeed.
- A resolution result can have a `DataRecord` as its focus, and can resolve a qualifier (`qualifier_name`).
- `AppliedRule` has `rule_id` and `version`.
- `strength_bands` and `review_bands` are structured (`StrengthBand`, `ReviewBand`). They were text.
- `stacked_lines` has no default. A rule states it when a line rests on other lines.
- `revocation_date` on policies, `filter_language` and `spot_check_sample_size` on batches.
- The flag `NO_SOURCE_CITED` for lines that name none of their sources.
- `status`, `implements` and, on derived slots, `sepio_source_slot` in the schema.

Profile checks (`sieve.profile_checks`):

| Code | Rule |
|---|---|
| `EVIDENCE_NOT_PERMITTED` | The claim-evidence matrix also applies to direct evidence, to documents the claim cites, and to the document a passage is taken from. |
| `LINE_WITHOUT_EVIDENCE` | A line has an item other than a resolution result, or a source. WARNING for a person's own judgement and for `NO_SOURCE_CITED`. |
| `RESOLUTION_OUTCOME` | A value is given exactly when the outcome is `RESOLVED`. Steps end at the first one that does not succeed. |
| `UNRESOLVED_EVIDENCE` | A line with an unresolved claim has a data quality flag, so it is not scored. |
| `QUALITY_CATEGORY` | The quality category belongs to the kind of step. |
| `RESOLUTION_CONFIDENCE` | The confidence of a result is the product of its steps, and absent if a step has none. |
| `QUALIFIER_NAME` | A resolved qualifier is named. |
| `INTERVAL` | Text offsets, validity periods, record status and confirmation dates end after they start. |
| `RETRIEVAL_CHAIN` | Each upstream resource of a retrieval path is described once, without cycles. |
| `SUPERSESSION_CYCLE`, `DERIVATION_CYCLE` | No line supersedes itself, no item derives from itself. |
| `STATUS_CHANGE` | An invalidated line has the status change that invalidated it. |
| `STACKING_POLICY` | See `stacked_lines` above. |
| `STRENGTH_BANDS` | Bands cover the range without gaps or overlaps. |
| `POLICY_NOT_APPLICABLE` | The policy covers claim type and channel, was approved before the decision, uses the rule, and the score reaches its threshold. |
| `POLICY_APPROVER`, `POLICY_REVOKED` | Policies are approved by known people. A decision after the revocation is an ERROR, one before it a WARNING. |
| `DECISION_BASIS` | A decision names the packet version, and the rule if it gives a score. |
| `BATCH_MEMBERSHIP`, `SPOT_CHECK` | The batch holds the packet version decided on. Spot-check errors have a sample size. |
| `PACKET_VERSION`, `DUPLICATE_PACKET` | Packet versions differ from the previous one and occur once. |

The inclusion score calculation did not change.

## Deliberate differences

| Topic | Review | SIEVE | Reason |
|---|---|---|---|
| Free-text claims | `statement_text` alone is enough | subject, predicate and object are required | RCS.STRUCTURED_STATEMENT |
| Literal objects | mediation needed (M01) | allowed for definitions, synonyms and `owl:deprecated` | Decision 9. Declared as a deviation. |
| Evidence line direction | neutral possible | `supports` or `disputes` only | D-033 |
| Higher-order lines | not native in the core | `EvidenceLine` is an evidence item | EINT.STACKING. Declared as a deviation. |
| ORCID | in `identifiers` | the id of the agent | D-026 |
| Dates of acts and retrieval | partial dates, retrieval date optional | full dates, `retrieval_date` required | D-055. The rating valid at the date of an act is looked up by that date. |
| Aggregation rules and policies | external versioned documents where sufficient (F-26) | structured classes | S is computed from the rule frozen in the packet. |
| Resolution confidence | an assessment, or a slot | a slot | It is output of the resolution, not a later evaluation. |
| Packet of a decision | id and version | version only | The decision is nested in its packet. |
| Missing quality rating | explicit fallback | `default_quality` of the rule, 0.5 if not stated | D-060 |

## Open

- **Passages for definitions (C002).** The matrix has publications and web pages for definitions, and no passages. The review suggests that extracts from those documents could count. SIEVE still allows documents only.
- **Logical definitions (M02).** Deferred, decision 7.
- **C009 and C010 (M03).** Still candidates. Their maturity is `Exploratory`.
- **Source semantics in mondo-ai.** Some source relations are recorded as stronger than the source states them. This is a harvesting question for mondo-ai.
- **Mediation.** The gates below need Matt's review.

## Feedback items

| ID | Item | Status | In SIEVE |
|---|---|---|---|
| F-02 | Claim types and semantics | done | One class per claim type, each with its predicates and objects |
| F-03 | `negated` on Statement | done | Core slot. True is enforced on `NegativeSubclassStatement` |
| F-04 | Split `DiseaseAttributeStatement` | done | Seven classes, one per relation |
| F-05 | TextPassage is not a Statement | done | Core `TextPassage` |
| F-06 | Object and predicate ranges | done | Codings with the CURIEs of the claim type |
| F-07 | Term existence | done | Four predicates; only `owl:deprecated` takes a literal |
| F-08 | Slots added to Statement subclasses | done | Curation slots only on the packet's own claim |
| F-09 | Eligibility and actual use as evidence | done | Core mixin, plus the claim-evidence matrix |
| F-10 | Documents as evidence items | added | Sources only. The matrix now also covers extracts and direct citations |
| F-11 | Document subclasses | done | One class with `subtype` |
| F-12 | DataItem subclasses | differs | One subclass, `ComputationalScoreDataItem`: it requires a number and adds version and parameters |
| F-13 | EvidenceItem mixin | done | Core mixin |
| F-14 | ComputationalScore | differs | See F-12 |
| F-15 | Use of StudyResult | done | The three resolution results |
| F-16 | `proposing_channel` and agent type | done | Separate enums |
| F-17 | `output_of` | done | Not used |
| F-18 | Where methods are recorded | done | `specified_by` on the act or item |
| F-19 | ExternalRecord | done | Core `DataRecord` |
| F-20 | Semantic alignment | added | Claim, concept and step results. Outcome, qualifiers and record focus are new |
| F-21 | Place of the alignment | done | Next to the source claim in the line |
| F-22 | Assessments used in scoring | done | Core `Assessment` |
| F-23 | LevelAssignment | done | `agent_role` and `agent_trust` assessments |
| F-24 | Prior probability of a claim | done | `ClaimPrior`, a configured baseline in log-odds |
| F-25 | Where the decision is recorded | added | `AssertionDecisionActivity` on the claim. The packet version is now checked |
| F-26 | AggregationRule and DecisionPolicy | differs | Structured. Bands and revocation are new |
| F-27 | AssertionDecision as contribution | done | An activity |
| F-28 | Retrieval provenance | added | Core classes. The path check is new |
| F-29 | UpstreamItem | done | Removed |
| F-30 | Generation context | done | A slot on claims, records and documents |
| F-31 | Quality ratings of the actual source | done | The resource that maintains the record is rated, not its supplier |
| F-32 | Retrieval and record administration | done | Core classes; origin and batch stay SIEVE's |
| F-33 | Agent subclasses | done | `subtype` |
| F-34 | Contribution refactoring | done | Core `Contribution` |
| F-35 | Contribution subtypes | done | None |
| F-36 | One agent per contribution | done | One performer; a panel is one agent with participants |
| F-37 | Evidence source and retrieval source | done | `evidence_item_sources` and `RetrievalSource` |
| F-38 | Provenance of a claim | done | Contributions, origin and decisions are separate |
| F-39 | `Sieve*` wrapper classes | done | Removed |
| F-40 | Names of subclasses | done | End in the parent's name |
| F-41 | Core import | done | Pinned by commit and checksum |
| F-42 | SEPIO subset | done | Computed from the profile, closed over dependencies |
| F-43 | Prefixed subclasses | done | Core names, own `definition_uri` |
| F-44 | Enum names | done | All end in `Enum` |
| F-45 | Utility classes | done | Local ones where the core has none |
| F-46 | When to subclass | done | Supporting classes are refined in place |
| F-47 | Overwritten descriptions | done | Core descriptions are kept; SIEVE adds comments |
| F-48 | Core expansion or local extension | added | Extensions are marked and have a maturity |
| F-49 | Scientific and serialised data | done | `DataRecord` and `RecordMetadata` |

## Decision gates

| Gate | Topic | SIEVE's position |
|---|---|---|
| M01 | Literal objects | Declared deviation on `Statement.object` |
| M02 | Logical class expressions | Deferred, removed from the model |
| M03 | Optional and candidate scope | "Maybe" cells of the matrix are allowed, empty cells are not |
| M04 | Eligibility and stacking | Declared deviation on `EvidenceLine`; the rule states the stacking policy |
| M05 | Resolution results | Claim and concept level always, steps if there are several |
| M06 | Signed score | Own slot `inclusion_score`; the core `score` is left out |
| M07 | Prior, trust, quality | Prior is configuration of the rule; trust and quality are dated assessments |
| M08 | Decisions and histories | Decision and status change activities, never overwritten |
| M09 | Retrieval path and origin | `RetrievalSource` for retrieval, `OriginActivity` for origin |
| M10 | Record identity and versions | Record id, `RecordMetadata.record_identifier` and dataset version are separate |
| M11 | Covering model and governance | Generated schema, derivation and maturity on each element |
| M12 | Tooling and migration | Tested with LinkML's JSON Schema and Pydantic generators; versions in `uv.lock` |

## Tests

| Test | Topic | Where | Result |
|---|---|---|---|
| T01 | Claims, predicates, qualifiers | `test_profile_examples`, `test_profile_checks` | passes; free text alone is rejected (difference) |
| T02 | Literals and lifecycle | `test_only_obsoletion_takes_a_literal`, `test_schema_binds_predicate_and_object` | passes |
| T03 | Logical and negative subclass | `test_negative_subclass_must_be_negated`, `test_logical_definition_element_has_no_target` | negative subclass passes; logical definitions not modelled |
| T04 | Claim subtypes and scope | `test_attribute_object_namespace_warns`, `test_maturity_is_stated` | passes |
| T05 | Eligibility, source-only | `test_sources_are_not_evidence_items`, `test_direct_evidence_stands_without_lines` | passes |
| T06 | Matrix, no double counting | `test_direct_evidence_*`, `test_line_rests_on_something` | passes |
| T07 | Passages | `test_passage_*`, `test_text_offsets_are_ordered` | passes |
| T08 | Provenance of acts | `test_one_agent_performs_an_act`, `test_text_passage_requires_creation_provenance` | passes |
| T09 | Resolution architecture | `test_resolution_sits_next_to_its_focus`, `test_a_record_can_be_resolved` | passes |
| T10 | Steps and failures | `test_resolution_steps_*`, `test_failed_resolution_has_no_result`, `test_steps_end_at_the_one_that_failed` | passes |
| T11 | Resolution quality | `test_quality_category_fits_the_step`, `test_confidence_is_the_product_of_the_steps` | passes |
| T12 | Line lifecycle | `test_superseded_line_must_be_invalidated`, `test_invalidation_is_recorded` | passes |
| T13 | Higher-order lines | `test_stacking_*`, `test_supersession_has_no_cycle` | passes |
| T14 | Score and direction | `test_score_and_direction`, `test_band_edges` | passes |
| T15 | Ratings | `test_supplier_is_not_the_rated_source`, `test_later_rating_does_not_apply` | passes |
| T16 | Aggregation | `test_inclusion_score` | passes; the parameters are not calibrated |
| T17 | Decisions | `test_policy_*`, `test_revoked_policy`, `test_batch_holds_the_packet` | passes |
| T18 | Origin and retrieval | `test_record_provenance`, `test_document_item_becomes_a_source` | passes |
| T19 | Retrieval path | `test_retrieval_path`, `test_broken_retrieval_path` | passes |
| T20 | Identity and versions | `test_record_requires_record_metadata`, `test_record_provenance` | passes; `DataSet.version` is required (stricter) |
| T21 | Encoding | `test_collection_states_how_it_was_encoded` | passes; record status is not used in our data |
| T22 | Packaging | `test_packets_round_trip_through_the_python_models`, `test_packet_versions_are_unique` | passes |
| T23 | Compiling the model | `test_profile_schema`, `test_schema_build` | passes |
| T24 | Traceability | `test_traceability`, `test_only_the_agreed_deviations` | passes |
| T25 | Three sample packets | `test_migrated_packet_is_valid_and_scores_the_same` | passes with unchanged scores |
| T26 | Out of scope | `test_not_desired_matches_spreadsheet` | passes |
