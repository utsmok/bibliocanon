"""Curated triage: dismissals, pins, what-if comparison, and SKG-IF export."""

import json

from bibliocanon import (
    ConflictLevel,
    Dismissal,
    EntityKind,
    FusionChange,
    FusionPolicy,
    PersonRef,
    Pin,
    Store,
    Work,
    WorkType,
    apply_pins,
    compare_fusions,
    discrepancies,
    dismissed_by,
    fuse,
    to_skg_if,
)

DOI = "doi:10.1016/j.memsci.2019.117761"


def _work(entities):
    (work,) = entities
    assert isinstance(work, Work)
    return work


def _records(make_record):
    return [
        make_record(
            "crossref",
            "10.1016/j.memsci.2019.117761",
            same=[DOI],
            title="Fouling of membranes",
            publisher="Springer",
            authors=[PersonRef(name="Ana Silva", given="Ana", family="Silva")],
        ),
        make_record(
            "openalex",
            "W2990",
            same=[DOI],
            title="Membrane fouling",
            publisher="Elsevier",
        ),
    ]


def _dismissal(**fields):
    fields.setdefault("kind", EntityKind.WORK)
    fields.setdefault("field", "title")
    fields.setdefault("level", ConflictLevel.CONFLICT)
    fields.setdefault("reason", "known_difference")
    return Dismissal(**fields)


def _pin(work, **fields):
    fields.setdefault("kind", EntityKind.WORK)
    fields.setdefault("canonical_id", work.canonical_id)
    fields.setdefault("field", "title")
    return Pin(**fields)


def test_dismissal_and_pin_round_trip(tmp_path):
    with Store(tmp_path / "canon.sqlite") as store:
        dismissal = store.add_dismissal(
            Dismissal(
                kind=EntityKind.WORK,
                field="title",
                sources=("openalex", "crossref"),
                level=ConflictLevel.CONFLICT,
                reason="fixed_upstream",
                note="same work, different phrasing",
            )
        )
        assert dismissal.id == 1
        assert dismissal.sources == ("crossref", "openalex")
        assert dismissal.created_at is not None
        assert store.dismissals() == [dismissal]
        assert store.dismissals(EntityKind.PERSON) == []
        assert dismissal.id is not None
        assert store.remove_dismissal(dismissal.id)
        assert store.dismissals() == []
        assert not store.remove_dismissal(dismissal.id)

        pin = store.add_pin(
            Pin(
                kind=EntityKind.WORK,
                canonical_id="urn:biblio:work:doi:10.1/x",
                field="title",
                source="openalex",
                note="keep it",
            )
        )
        assert pin.id == 1
        replacement = store.add_pin(
            Pin(
                kind=EntityKind.WORK,
                canonical_id="urn:biblio:work:doi:10.1/x",
                field="title",
                value="A better title",
            )
        )
        assert store.pins() == [replacement]
        assert replacement.value == "A better title"
        assert replacement.source is None
        assert store.pins(kind=EntityKind.PERSON) == []
        assert store.pins(canonical_id="urn:other") == []
        assert replacement.id is not None
        assert store.remove_pin(replacement.id)
        assert store.pins() == []
        assert not store.remove_pin(replacement.id)


def test_apply_pins_sets_value_and_provenance(make_record):
    work = _work(fuse(_records(make_record)))
    assert work.title == "Fouling of membranes"

    pinned = apply_pins(
        work,
        [
            _pin(work, source="openalex"),
            _pin(work, field="volume", source="openalex"),
            _pin(work, field="issued", value={"year": "not a date"}),
        ],
    )
    assert pinned.title == "Membrane fouling"
    assert pinned.provenance["title"].pinned is True
    assert pinned.provenance["title"].chosen == ["openalex"]
    # A source with no value for the field, and a value that fails the
    # field's validation, change nothing.
    assert pinned.volume is None
    assert "volume" not in pinned.provenance
    assert pinned.issued is None

    explicit = apply_pins(work, [_pin(work, field="language", value="en")])
    assert explicit.language == "en"
    assert explicit.provenance["language"].pinned is True
    assert explicit.provenance["language"].chosen == ["curator"]

    # The input entity is unchanged.
    assert work.provenance["title"].pinned is False


def test_a_source_pin_on_a_structured_field_restores_its_type(make_record):
    """Provenance stores JSON dumps; the pinned value must be the model again."""
    work = _work(fuse(_records(make_record)))
    pinned = apply_pins(work, [_pin(work, field="authors", source="crossref")])
    assert pinned.authors == [PersonRef(name="Ana Silva", given="Ana", family="Silva")]
    assert pinned.provenance["authors"].chosen == ["crossref"]


def test_fuse_applies_stored_pins(make_record, tmp_path):
    records = _records(make_record)
    work = _work(fuse(records))
    pin = _pin(work, source="openalex")
    with Store(tmp_path / "canon.sqlite") as store:
        store.add_records(records)
        store.add_pin(pin)
        curated = _work(store.fuse())
        assert curated.title == "Membrane fouling"
        assert curated.provenance["title"].pinned is True
        plain = _work(store.fuse(curated=False))
        assert plain.title == "Fouling of membranes"
        assert plain.provenance["title"].pinned is False


def test_dismissed_by_covers_levels_and_source_pairs(make_record):
    work = _work(fuse(_records(make_record)))
    items = discrepancies([work], include_minor=True)
    by_field = {item.field: item for item in items}
    title = by_field["title"]
    publisher = by_field["publisher"]
    assert str(title.level) == "conflict"
    assert str(publisher.level) == "minor"

    conflict = _dismissal(sources=("crossref", "openalex"))
    assert dismissed_by(title, [conflict]) is conflict
    # A conflict dismissal also covers a minor item on the same field; a
    # minor dismissal never covers a conflict item.
    minor_on_title = _dismissal(field="publisher", level=ConflictLevel.MINOR)
    assert dismissed_by(publisher, [minor_on_title]) is minor_on_title
    assert dismissed_by(title, [minor_on_title]) is None
    # Empty sources match any pair; a named pair must be exactly the
    # sources that disagree.
    assert dismissed_by(title, [_dismissal()]) is not None
    assert dismissed_by(title, [_dismissal(sources=("crossref", "datacite"))]) is None
    assert (
        dismissed_by(
            discrepancies([work], include_minor=True, fields=["publisher"])[0],
            [conflict],
        )
        is None
    )


def test_discrepancies_drop_dismissed_items(make_record):
    work = _work(fuse(_records(make_record)))
    assert len(discrepancies([work], include_minor=True)) == 2
    kept = discrepancies(
        [work],
        include_minor=True,
        dismissals=[_dismissal(sources=("crossref", "openalex"))],
    )
    assert [item.field for item in kept] == ["publisher"]


def test_what_if_reports_a_reordered_policy(make_record, tmp_path):
    records = _records(make_record)
    work = _work(fuse(records))
    policy = FusionPolicy(kinds={EntityKind.WORK: ("openalex", "crossref")})
    with Store(tmp_path / "canon.sqlite") as store:
        store.add_records(records)
        changes = store.what_if(policy, EntityKind.WORK, [work.canonical_id])
        by_field = {change.field: change for change in changes}
        assert set(by_field) == {"title", "publisher"}
        title = by_field["title"]
        assert isinstance(title, FusionChange)
        assert title.before == "Fouling of membranes"
        assert title.after == "Membrane fouling"
        assert title.before_sources == ["crossref"]
        assert title.after_sources == ["openalex"]
        # Unknown canonical ids, and an identical policy, change nothing.
        assert (
            store.what_if(policy, EntityKind.WORK, ["urn:biblio:work:doi:10.9/z"]) == []
        )
        assert store.what_if(FusionPolicy(), EntityKind.WORK, [work.canonical_id]) == []


def test_compare_fusions_ignores_unchanged_entities(make_record):
    records = _records(make_record)
    assert compare_fusions(fuse(records), fuse(records)) == []


def test_policy_json_round_trip():
    policy = FusionPolicy(
        kinds={EntityKind.WORK: ("openalex", "crossref")},
        fields={"work.abstract": ("openalex",)},
        comparison_only=frozenset({"opencitations", "openalex"}),
        allowed_licenses=frozenset({"CC0-1.0"}),
    )
    data = policy.to_json()
    assert data == json.loads(json.dumps(data))
    assert data["kinds"] == {"work": ["openalex", "crossref"]}
    assert sorted(data["comparison_only"]) == ["openalex", "opencitations"]
    assert FusionPolicy.from_json(data) == policy
    assert FusionPolicy.from_json({}) == FusionPolicy()


def test_skg_if_document(make_record):
    records = _records(make_record)
    work = _work(fuse(records))
    doc = to_skg_if([work])
    assert doc["@context"] == "https://w3id.org/skg-if/context/1.1.0/skg-if.json"
    assert len(doc["@graph"]) == 1
    (product,) = doc["@graph"]
    assert product["entity_type"] == "product"
    assert product["local_identifier"] == work.canonical_id
    assert {"scheme": "doi", "value": "10.1016/j.memsci.2019.117761"} in product[
        "identifiers"
    ]
    assert product["titles"] == {"none": ["Fouling of membranes"]}
    assert product["product_type"] == "literature"
    (author,) = product["contributions"]
    assert author["role"] == "author"
    assert author["rank"] == 1

    dataset = fuse(
        [
            make_record(
                "datacite",
                "10.1/data",
                same=["doi:10.5281/zenodo.1234"],
                title="A dataset",
                type=WorkType.DATASET,
            )
        ]
    )
    (data_product,) = to_skg_if(dataset)["@graph"]
    assert data_product["product_type"] == "research data"


def test_what_if_on_ids_equals_the_full_comparison(make_record):
    records = [
        # A shares a DOI with B, B shares an OpenAlex id with C.
        make_record("crossref", "c1", same=[DOI], title="Crossref"),
        make_record("openalex", "W1", same=[DOI, "openalex:W1"], title="OpenAlex"),
        make_record("openaire", "o1", same=["openalex:W1"], title="OpenAIRE"),
        # No ``same`` link: the id is source:record_id, with a colon inside.
        make_record("crossref", "oai:repo:7", title="Alone"),
        make_record("crossref", "bg", same=["doi:10.1000/bg"], title="Other"),
    ]
    policy = FusionPolicy(kinds={EntityKind.WORK: ("openaire", "openalex", "crossref")})
    ids = [
        "urn:biblio:work:doi:10.1016/j.memsci.2019.117761",
        "urn:biblio:work:crossref:oai:repo:7",
        "urn:biblio:work:doi:10.9999/unknown",
        "not-a-urn",
    ]
    with Store() as store:
        store.add_records(records)
        full = [c for c in store.what_if(policy) if c.canonical_id in ids]
        assert store.what_if(policy, EntityKind.WORK, ids) == full
        assert store.what_if(policy, canonical_ids=ids) == full
        assert {c.after for c in full} == {"OpenAIRE"}
        assert store.what_if(policy, EntityKind.PERSON, ids) == []
        assert store.what_if(policy, EntityKind.WORK, []) == []
