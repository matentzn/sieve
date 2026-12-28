"""The two cohort-statistics cases validate against the SEPIO core and hide nothing.

The records nest objects so that they can be read top to bottom. The core links objects
by id, so the tests lift every nested object out and validate it as its own class.

``monarch_evidence/cohort/*.yaml`` writes published cohort statistics as SEPIO
``StudyResult`` objects and argues from them with ``EvidenceLine`` objects. Whatever
SEPIO has no slot for goes into ``extensions``, and every extension name has to be
explained under ``gaps``, so the gap list cannot fall behind the records.
"""

from pathlib import Path

import pytest
import yaml
from linkml.validator import Validator
from linkml.validator.plugins import JsonschemaValidationPlugin
from linkml_runtime import SchemaView

ROOT = Path(__file__).parent.parent
CASES = sorted((ROOT / "monarch_evidence" / "cohort").glob("*.yaml"))
SECTIONS = {"id", "title", "source", "summary", "as_is", "documents", "results", "argument", "dismech_version", "gaps"}
DIRECTIONS = {"supports", "disputes", "neutral"}
STRENGTHS = {"strong", "moderate", "weak"}

by_case = pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)


@pytest.fixture(scope="module")
def core():
    sv = SchemaView(str(ROOT / "schema" / "sepio_core.yaml"))
    sv.merge_imports()
    return Validator(sv.schema, validation_plugins=[JsonschemaValidationPlugin(closed=True)])


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _walk(value):
    """Yield every dict in a nested structure."""
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def _lift(value, found):
    """Return ``value`` with every identified object replaced by its id and added to ``found``.

    >>> found = []
    >>> _lift([{"id": "l1", "type": "EvidenceLine", "has_evidence_items": ["r1"]}], found), len(found)
    (['l1'], 1)
    """
    if isinstance(value, list):
        return [_lift(v, found) for v in value]
    if not isinstance(value, dict):
        return value
    flat = {k: _lift(v, found) for k, v in value.items()}
    if "id" not in flat:
        return flat
    found.append(flat)
    return flat["id"]


def _extensions(obj):
    return {e["name"]: e["value"] for e in obj.get("extensions", [])}


def _lines(record):
    return [line for s in record["argument"] for line in s["has_evidence_lines"]]


def test_both_cases_exist():
    assert [p.stem for p in CASES] == ["c1-fa-transplant", "c2-heds-reproductive"]


@by_case
def test_sections(path):
    assert SECTIONS == set(_load(path))


@by_case
@pytest.mark.parametrize("section,cls", [("documents", "Document"), ("results", "StudyResult"), ("argument", "Statement")])
def test_validates_against_sepio_core(path, section, cls, core):
    records = _load(path)[section]
    assert {r["type"] for r in records} == {cls}
    found = []
    _lift(records, found)
    assert len(found) >= len(records)
    for obj in found:
        assert [r.message for r in core.validate(obj, obj["type"]).results] == [], obj["id"]


@by_case
def test_ids_are_unique(path):
    record = _load(path)
    ids = [o["id"] for key in ("documents", "results", "argument") for o in record[key]]
    ids += [line["id"] for line in _lines(record)]
    assert len(ids) == len(set(ids))


@by_case
def test_lines_point_at_results(path):
    record = _load(path)
    results = {r["id"] for r in record["results"]}
    used = {item for line in _lines(record) for item in line["has_evidence_items"]}
    assert used <= results
    assert results <= used, f"results no argument uses: {sorted(results - used)}"


@by_case
def test_lines_have_direction_strength_and_rationale(path):
    for line in _lines(_load(path)):
        assert line["direction_of_evidence_provided"] in DIRECTIONS, line["id"]
        # A neutral line has no direction for a strength to apply to.
        if line["direction_of_evidence_provided"] == "neutral":
            assert "strength_of_evidence_provided" not in line, line["id"]
        else:
            assert line["strength_of_evidence_provided"] in STRENGTHS, line["id"]
        assert len(line["description"].split()) >= 8, line["id"]


@by_case
def test_results_have_quote_and_document(path):
    record = _load(path)
    documents = {d["id"] for d in record["documents"]}
    for result in record["results"]:
        assert set(result["reported_in"]) <= documents, result["id"]
        quotes = [v for k, v in _extensions(result).items() if k in {"quote_from_abstract", "quote_from_full_text"}]
        assert quotes and all(q.strip() for q in quotes), result["id"]


@by_case
def test_extensions_are_explained_in_gaps(path):
    record = _load(path)
    used = {e["name"] for obj in _walk([record["results"], record["argument"]]) for e in obj.get("extensions", [])}
    assert used <= set(record["gaps"]), f"not explained: {sorted(used - set(record['gaps']))}"


@by_case
def test_percentages_match_their_counts(path):
    for item in _walk(_load(path)["results"]):
        parts = {
            c.get("subtype", {}).get("label"): float(c["value"])
            for c in item.get("component_data_item", [])
        }
        if not {"numerator", "denominator"} <= set(parts):
            continue
        actual = 100 * parts["numerator"] / parts["denominator"]
        matches = abs(actual - float(item["value"])) < 0.6
        flagged = "count_mismatch" in _extensions(item)
        assert matches != flagged, f"{item['id']}: reported {item['value']}, counts give {actual:.1f}"
