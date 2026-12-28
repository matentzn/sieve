"""Composing sieve.yaml from the pinned core and the hand-written profile."""

import copy

import pytest

from sieve.schema_build import ProfileError, compose

CORE = {
    "default_prefix": "core",
    "prefixes": {"core": "https://example.org/core/"},
    "classes": {
        "Entity": {"description": "A thing.", "attributes": {"id": {"range": "string", "identifier": True}}},
        "Marker": {"mixin": True},
        "Note": {
            "is_a": "Entity",
            "mixins": ["Marker"],
            "description": "A note.",
            "attributes": {
                "about": {"range": "Any", "any_of": [{"range": "Entity"}, {"range": "Code"}], "description": "Its topic."},
                "author": {"range": "Person"},
                "stars": {"range": "integer"},
            },
        },
        "Memo": {"is_a": "Note"},
        "Person": {"is_a": "Entity", "attributes": {"kind": {"range": "KindEnum"}}},
        "Code": {"attributes": {"code": {"range": "string"}}},
        "Any": {"class_uri": "linkml:Any"},
        "Unrelated": {"attributes": {"x": {"range": "string", "required": True}}},
    },
    "enums": {"KindEnum": {"permissible_values": {"a": None}}, "OtherEnum": {"permissible_values": {"b": None}}},
}
PROFILE = {
    "schema": {"id": "https://example.org/app", "name": "app", "default_prefix": "app", "prefixes": {"app": "https://example.org/app/"}},
    "omit": {"Note": {"stars": "not needed"}},
    "refine": {
        "Note": {
            "annotations": {"requirements": "R1"},
            "slots": {
                "about": {"range": "Code", "required": True, "note": "Always a code."},
                "id": {"pattern": "^n"},
                "mood": {"range": "string"},
            },
        }
    },
    "classes": {"LongNote": {"is_a": "Note", "slot_usage": {"author": {"required": True}}, "attributes": {"pages": {"range": "integer"}}}},
    "enums": {"MoodEnum": {"permissible_values": {"happy": None}}},
}


@pytest.fixture
def composed() -> dict:
    return compose(CORE, PROFILE, {"sepio_core_commit": "abc"})


def test_inputs_are_not_modified():
    core, profile = copy.deepcopy(CORE), copy.deepcopy(PROFILE)
    compose(CORE, PROFILE, {})
    assert (CORE, PROFILE) == (core, profile)


def test_covering_model_is_the_dependency_closure(composed):
    """Parents, mixins, ranges and enums come along; unrelated core elements do not."""
    assert set(composed["classes"]) == {"Entity", "Marker", "Note", "Person", "Code", "LongNote"}
    assert set(composed["enums"]) == {"KindEnum", "MoodEnum"}


def test_refinement_narrows_in_place(composed):
    """A narrowed range replaces the union; the core description is kept, the note is a comment."""
    about = composed["classes"]["Note"]["attributes"]["about"]
    assert about["range"] == "Code" and "any_of" not in about and about["required"]
    assert about["description"] == "Its topic."
    assert about["comments"] == ["SIEVE: Always a code."]
    assert about["annotations"]["sepio_derivation_type"] == "refined"


def test_refining_an_inherited_slot_uses_slot_usage(composed):
    assert composed["classes"]["Note"]["slot_usage"]["id"]["pattern"] == "^n"
    assert "id" not in composed["classes"]["Note"]["attributes"]


def test_new_slot_is_an_extension(composed):
    mood = composed["classes"]["Note"]["attributes"]["mood"]
    assert mood["annotations"]["sepio_derivation_type"] == "extension"


def test_omitted_slot_is_gone_and_recorded(composed):
    note = composed["classes"]["Note"]
    assert "stars" not in note["attributes"]
    assert note["annotations"]["sepio_omitted_slots"] == "stars"


def test_identity_of_core_and_local_classes(composed):
    """Core classes keep the core's class_uri and get their own definition."""
    note, long_note = composed["classes"]["Note"], composed["classes"]["LongNote"]
    assert note["class_uri"] == "core:Note" and note["definition_uri"] == "app:Note"
    assert note["attributes"]["author"]["slot_uri"] == "core:author"
    assert note["annotations"]["sepio_derivation_type"] == "refined"
    assert composed["classes"]["Person"]["annotations"]["sepio_derivation_type"] == "reused"
    assert "class_uri" not in long_note
    assert long_note["annotations"]["sepio_derivation_type"] == "specialized"


def test_deviation_carries_its_reason():
    profile = copy.deepcopy(PROFILE)
    profile["refine"]["Note"]["slots"]["about"] = {"range": "string", "deviation": "free text topics"}
    about = compose(CORE, profile, {})["classes"]["Note"]["attributes"]["about"]
    assert about["annotations"]["sepio_derivation_type"] == "deviation"
    assert about["annotations"]["deviation_reason"] == "free text topics"
    assert "deviation" not in about


def test_core_provenance_is_recorded(composed):
    assert composed["annotations"]["sepio_core_commit"] == "abc"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p["omit"].update(Unrelated={"x": "no"}), "required"),
        (lambda p: p["omit"].update(Note={"nope": "no"}), "nope"),
        (lambda p: p["refine"].update(Ghost={}), "Ghost"),
        (lambda p: p["classes"].update(Person={}), "Person"),
        (lambda p: p["enums"].update(KindEnum={}), "KindEnum"),
    ],
)
def test_invalid_profiles_are_rejected(change, message):
    """No required slot is dropped, nothing unknown is refined, no core name is redefined silently."""
    profile = copy.deepcopy(PROFILE)
    change(profile)
    with pytest.raises(ProfileError, match=message):
        compose(CORE, profile, {})
