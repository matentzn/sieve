"""Reference implementation of the inclusion score S (D-063, amended by D-069).

Every parameter comes from the packet itself: the AggregationRuleMethod for the statement's
claim type, frozen in the packet's ``reference_snapshot``. Nothing is read from outside
the packet, so the same packet version always scores the same.

Per valid evidence line i::

    w_i = d_i * s_i * q_i * c_i
    d   direction (+1 supports, -1 disputes)
    s   score_of_evidence_provided; a judgement line is capped at the strongest line it rests on (Q5)
    q   prior: for a judgement line (expert, panel, LLM) the interpreter's trust as of the act;
        otherwise the best source_quality assessment, valid at the act date, of the
        resources behind the line's items and cited documents (Q2)
    c   confidence (data quality); below the rule's floor the line is excluded (Q1)

Only the strongest line per independence cluster counts (D-046). Then::

    L  = L0[channel] + k * sum(w)          (Q3, Q4)
    L' = L - ln(1 + sum_j e^(L_j))         (D-069 competing-claim line, outside k)
    S  = tanh(L' / 2)

How a higher-order line and its inputs count is the rule's ``stacked_lines`` policy:
CAP_AND_ADD (both count, the higher-order line capped) or REPLACE_INPUTS. It has no
default: a packet with a higher-order line and no policy is not scored.

Only the statement's own lines are scored. A higher-order line nests full copies of
the lines it reads; those copies are matched to the statement's lines by id, so the
same line never counts twice.
"""

import math
from dataclasses import dataclass, field
from typing import Any

from sieve.packet_items import items_by_id

JUDGEMENT_METHODS = {"EXPERT_JUDGEMENT", "CONSENSUS_PANEL", "LLM_JUDGEMENT"}
DIRECTION = {"supports": 1, "disputes": -1}


@dataclass
class LineContribution:
    """How one evidence line entered the score."""

    line_id: str
    state: str
    d: int = 0
    s: float = 0.0
    q: float = 0.0
    c: float = 1.0
    w: float = 0.0
    cluster: str = ""


@dataclass
class ScoreBreakdown:
    """S and every step that produced it."""

    rule_id: str
    l0: float
    k: float
    lines: list[LineContribution] = field(default_factory=list)
    sum_w: float = 0.0
    l_evidence: float = 0.0
    competition: float = 0.0
    l_final: float = 0.0
    s: float = 0.0
    band: str | None = None


def s_from_l(l_value: float) -> float:
    """S = tanh(L / 2) = 2 P(true) - 1.

    >>> round(s_from_l(0.58), 2)
    0.28
    """
    return math.tanh(l_value / 2)


def competition_weight(competitor_log_odds: list[float]) -> float:
    """D-069: weight of the one competing-claim line, ln(1 + sum_j e^(L_j)).

    >>> round(competition_weight([1.4]), 2)
    1.62
    >>> competition_weight([])
    0.0
    """
    if not competitor_log_odds:
        return 0.0
    return math.log1p(sum(math.exp(lj) for lj in competitor_log_odds))


def band_for(s: float, bands: list[dict]) -> str | None:
    """Label of the StrengthBand S falls in. A band's minimum is inclusive, its maximum is not.

    >>> bands = [{"label": "strong", "minimum_score": 0.8}, {"label": "weak", "maximum_score": 0.8}]
    >>> band_for(0.8, bands), band_for(0.1, bands)
    ('strong', 'weak')
    """
    for band in bands:
        if s >= band.get("minimum_score", -math.inf) and s < band.get("maximum_score", math.inf):
            return str(band["label"])
    return None


def assessed_score(entry: dict, kind: str, date: str | None, claim_type: str | None = None) -> float | None:
    """Score of the entry's latest ``kind`` assessment valid at ``date`` (ISO strings compare correctly).

    With ``claim_type``, an assessment limited to other claim types is skipped.

    >>> omim = {"assessments": [
    ...     {"assessment_type": "source_quality", "assessment_score": 0.7, "valid_from": "2025-01-01"},
    ...     {"assessment_type": "source_quality", "assessment_score": 0.9, "valid_from": "2026-01-01"}]}
    >>> assessed_score(omim, "source_quality", "2025-06-01")
    0.7
    >>> assessed_score(omim, "agent_trust", "2026-06-01") is None
    True
    """
    usable = [
        a
        for a in entry.get("assessments") or []
        if a.get("assessment_type") == kind
        and a.get("assessment_score") is not None
        and (date is None or (a["valid_from"] <= date and date <= a.get("valid_to", date)))
        and (claim_type is None or not a.get("assessment_scope") or claim_type in a["assessment_scope"])
    ]
    if not usable:
        return None
    return float(max(usable, key=lambda a: a["valid_from"])["assessment_score"])


def resources_of(item: dict) -> list[str]:
    """The information resources an item comes from.

    A record names its resource in ``maintained_in``, a document or claim in
    ``record_metadata.record_resource``. Without either, a claim or passage has the
    resources of what it is reported in.

    >>> record = {"id": "OMIM:1", "type": "DataRecord", "maintained_in": "infores:omim"}
    >>> resources_of({"id": "c1", "type": "SynonymStatement", "reported_in": [record]})
    ['infores:omim']
    """
    direct = item.get("maintained_in") or (item.get("record_metadata") or {}).get("record_resource")
    if direct:
        return [direct]
    return [r for source in item.get("reported_in") or [] for r in resources_of(source)]


def _rule_for(packet: dict) -> dict:
    claim_type = packet["statement"]["type"]
    rules = [r for r in packet["reference_snapshot"].get("aggregation_rules") or [] if r.get("claim_type") == claim_type]
    if len(rules) != 1:
        raise ValueError(f"expected exactly one AggregationRuleMethod for {claim_type} in the snapshot, found {len(rules)}")
    return rules[0]


def score_packet(packet: dict[str, Any]) -> ScoreBreakdown:
    """Compute S for one self-contained EvidencePacket (as loaded from YAML / JSON)."""
    statement = packet["statement"]
    claim_type = statement["type"]
    snapshot = packet["reference_snapshot"]
    rule = _rule_for(packet)
    default_q = float(rule.get("default_quality", 0.5))
    floor = float(rule.get("confidence_floor", 0.0))
    policy = rule.get("stacked_lines")
    priors = {p["channel"]: float(p["log_odds"]) for p in rule.get("claim_priors") or []}
    out = ScoreBreakdown(
        rule_id=rule["id"],
        l0=priors.get(statement.get("proposing_channel", ""), 0.0),
        k=float(rule.get("scaling_factor", 1.0)),
    )

    agents = {a["id"]: a for a in snapshot.get("agents") or []}
    resources = {r["id"]: r for r in snapshot.get("resources") or []}
    documents = {**items_by_id(packet), **{d["id"]: d for d in snapshot.get("documents") or []}}
    lines = {line["id"]: line for line in statement.get("has_evidence_lines") or []}

    def act_of(line: dict) -> dict:
        return (line.get("interpretation_activities") or [{}])[0]

    def is_valid(line: dict) -> bool:
        return line.get("validity", "VALID") != "INVALIDATED"

    def input_lines(line: dict) -> list[dict]:
        """The statement's lines a higher-order line reads (its nested copies, matched by id)."""
        return [lines[i["id"]] for i in line.get("has_evidence_items") or [] if i["type"] == "EvidenceLine" and i["id"] in lines]

    def prior(line: dict, act: dict) -> float:
        date = act.get("date")
        if act.get("method_type") in JUDGEMENT_METHODS:
            if act.get("agent_trust_at_time") is not None:
                return float(act["agent_trust_at_time"])
            level = assessed_score(agents.get((act.get("performed_by") or [""])[0], {}), "agent_trust", date)
            return default_q if level is None else level
        ratings = []
        cited = [documents[s] for s in line.get("evidence_item_sources") or [] if s in documents]
        for item in [*(line.get("has_evidence_items") or []), *cited]:
            for res in resources_of(item):
                level = assessed_score(resources.get(res, {}), "source_quality", date, claim_type)
                if level is not None:
                    ratings.append(level)
        return max(ratings) if ratings else default_q

    if policy is None and any(input_lines(line) for line in lines.values()):
        raise ValueError(f"{rule['id']} has no stacked_lines policy, but a line rests on other lines")

    competitors: list[float] = []
    replaced: set[str] = set()
    if policy == "REPLACE_INPUTS":
        for line in lines.values():
            if is_valid(line):
                replaced |= {i["id"] for i in input_lines(line)}

    best: dict[str, LineContribution] = {}
    for line_id, line in lines.items():
        act = act_of(line)
        contrib = LineContribution(line_id=line_id, state="counted")
        out.lines.append(contrib)
        if not is_valid(line):
            contrib.state = "invalidated"
            continue
        if act.get("method_type") == "COMPETING_CLAIM":
            competitors += [float(i["own_log_odds"]) for i in line.get("has_evidence_items") or [] if i.get("own_log_odds") is not None]
            contrib.state = "competing-claim line"
            continue
        if line_id in replaced:
            contrib.state = "replaced by higher-order line"
            continue
        contrib.c = float(line.get("confidence", 1.0))
        if contrib.c < floor or line.get("data_quality_flags"):
            contrib.state = "below confidence floor"
            continue
        if line.get("score_of_evidence_provided") is None:
            contrib.state = "no strength"
            continue
        contrib.d = DIRECTION[line["direction_of_evidence_provided"]]
        contrib.s = float(line["score_of_evidence_provided"])
        inputs = input_lines(line)
        if inputs and act.get("method_type") in JUDGEMENT_METHODS:
            cap = max(float(i.get("score_of_evidence_provided") or 0.0) for i in inputs)
            contrib.s = min(contrib.s, cap)
        contrib.q = prior(line, act)
        contrib.w = contrib.d * contrib.s * contrib.q * contrib.c
        contrib.cluster = line.get("independence_cluster") or line_id
        current = best.get(contrib.cluster)
        if current is None or abs(contrib.w) > abs(current.w):
            if current is not None:
                current.state = "same cluster"
            best[contrib.cluster] = contrib
        else:
            contrib.state = "same cluster"

    out.sum_w = sum(c.w for c in best.values())
    out.l_evidence = out.l0 + out.k * out.sum_w
    out.competition = competition_weight(competitors)
    out.l_final = out.l_evidence - out.competition
    out.s = s_from_l(out.l_final)
    out.band = band_for(out.s, rule.get("strength_bands") or [])
    return out
