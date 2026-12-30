"""Curated triage: dismissals, pins, what-if comparison, and SKG-IF export."""

import json

from bibliocanon import (
    ConflictLevel,
    Dismissal,
    EntityKind,
    FusionChange,
    FusionPolicy,
    LinkKind,
    PersonFacts,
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


def _full_store_what_if(
    store: Store,
    policy: FusionPolicy,
    kind: EntityKind | None = None,
    canonical_ids: list[str] | None = None,
) -> list[FusionChange]:
    """Reference implementation matching the original full-store fusion behavior."""
    records = store.records(kind)
    wanted = set(canonical_ids) if canonical_ids is not None else None
    default = [
        entity
        for entity in fuse(records, None)
        if wanted is None or entity.canonical_id in wanted
    ]
    alternative = [
        entity
        for entity in fuse(records, policy)
        if wanted is None or entity.canonical_id in wanted
    ]
    return compare_fusions(default, alternative)


def test_what_if_matches_full_store_across_edge_cases(make_record, tmp_path):
    """Scoped what_if matches full-store fusion across transitive links, unique-scheme
    clashes, fallback IDs without SAME links, colons in PID values, and unknown IDs."""
    # 1. Transitive multi-hop SAME links: A shares DOI with B, B shares OpenAlex ID with C.
    work_a = make_record(
        "crossref",
        "cr-1",
        same=["doi:10.1000/transitive"],
        title="Title from Crossref",
        publisher="Crossref Pub",
    )
    work_b = make_record(
        "openalex",
        "W100",
        same=["doi:10.1000/transitive", "openalex:W100"],
        title="Title from OpenAlex",
    )
    work_c = make_record(
        "openaire",
        "oa-1",
        same=["openalex:W100"],
        title="Title from OpenAIRE",
        publisher="OpenAIRE Pub",
    )
    # 2. Colons inside PID value (e.g. OAI identifier).
    colon_a = make_record(
        "crossref",
        "cr-colon",
        same=["oai:repo.example.org:item:42"],
        title="Colon Crossref",
    )
    colon_b = make_record(
        "openalex",
        "W-colon",
        same=["oai:repo.example.org:item:42"],
        title="Colon OpenAlex",
    )
    # 3. Record without SAME links (uses fallback canonical_id source:record_id).
    fallback_work = make_record(
        "crossref",
        "no-same-id:7",
        links=[(LinkKind.RELATED, "doi:10.1000/other")],
        title="Fallback Work",
    )
    # 4. Unrelated background work that must not interfere.
    unrelated = make_record(
        "crossref",
        "bg-1",
        same=["doi:10.1000/background"],
        title="Background Work",
    )
    # 5. Unique-scheme identity conflict (_Groups.clash) on Person ORCID.
    person_a = make_record(
        "orcid",
        "0000-0001-0000-0001",
        same=["orcid:0000-0001-0000-0001", "openalex:A999"],
        facts=PersonFacts(name="Alice One"),
    )
    person_a2 = make_record(
        "openaire",
        "oa-p1",
        same=["orcid:0000-0001-0000-0001"],
        facts=PersonFacts(name="A. One"),
    )
    person_b = make_record(
        "openalex",
        "A999",
        same=["orcid:0000-0002-0000-0002", "openalex:A999"],
        facts=PersonFacts(name="Bob Two"),
    )

    all_records = [
        work_a,
        work_b,
        work_c,
        colon_a,
        colon_b,
        fallback_work,
        unrelated,
        person_a,
        person_a2,
        person_b,
    ]
    work_policy = FusionPolicy(
        kinds={EntityKind.WORK: ("openaire", "openalex", "crossref")},
        comparison_only=frozenset({"crossref"}),
    )
    person_policy = FusionPolicy(
        kinds={EntityKind.PERSON: ("openaire", "openalex", "orcid")}
    )

    with Store(tmp_path / "canon.sqlite") as store:
        store.add_records(all_records)

        work_ids = [
            "urn:biblio:work:doi:10.1000/transitive",
            "urn:biblio:work:oai:repo.example.org:item:42",
            "urn:biblio:work:crossref:no-same-id:7",
            "urn:biblio:work:doi:10.9999/unknown",
            "not-a-valid-urn",
        ]
        scoped_work = store.what_if(work_policy, EntityKind.WORK, work_ids)
        full_work = _full_store_what_if(store, work_policy, EntityKind.WORK, work_ids)
        assert scoped_work == full_work
        # Verify all three real work entities produced changes.
        assert {c.canonical_id for c in scoped_work} == {
            "urn:biblio:work:doi:10.1000/transitive",
            "urn:biblio:work:oai:repo.example.org:item:42",
            "urn:biblio:work:crossref:no-same-id:7",
        }
        # Transitive hop C ("openaire") won title and publisher over A & B.
        transitive_titles = [
            c
            for c in scoped_work
            if c.canonical_id == "urn:biblio:work:doi:10.1000/transitive"
            and c.field == "title"
        ]
        assert len(transitive_titles) == 1
        assert transitive_titles[0].after == "Title from OpenAIRE"

        # Unique-scheme clash on Person: requesting one clashing ORCID matches full-store fusion.
        person_ids = ["urn:biblio:person:orcid:0000-0001-0000-0001"]
        scoped_person = store.what_if(person_policy, EntityKind.PERSON, person_ids)
        full_person = _full_store_what_if(
            store, person_policy, EntityKind.PERSON, person_ids
        )
        assert scoped_person == full_person
        assert len(scoped_person) == 1
        assert scoped_person[0].after == "A. One"

        # Kind-mismatched canonical_ids return nothing.
        assert store.what_if(work_policy, EntityKind.WORK, person_ids) == []

        # Cross-kind what_if with kind=None and canonical_ids matches full-store fusion.
        mixed_policy = FusionPolicy(
            kinds={
                EntityKind.WORK: ("openaire", "openalex", "crossref"),
                EntityKind.PERSON: ("openaire", "openalex", "orcid"),
            }
        )
        mixed_ids = [
            "urn:biblio:work:doi:10.1000/transitive",
            "urn:biblio:person:orcid:0000-0001-0000-0001",
        ]
        assert store.what_if(mixed_policy, None, mixed_ids) == _full_store_what_if(
            store, mixed_policy, None, mixed_ids
        )


def test_what_if_empty_and_query_scoping(make_record, tmp_path):
    """Scoped what_if never scans all records/links, and empty canonical_ids runs zero queries."""
    records = (
        _records(make_record)
        + [
            make_record(
                "crossref",
                f"bg-{i}",
                same=[f"doi:10.1000/bg-{i}"],
                title=f"Background {i}",
            )
            for i in range(20)
        ]
        + [
            make_record(
                "orcid",
                "0000-0001-2345-6789",
                same=["orcid:0000-0001-2345-6789"],
                facts=PersonFacts(name="Some Person"),
            )
        ]
    )
    policy = FusionPolicy(kinds={EntityKind.WORK: ("openalex", "crossref")})

    with Store(tmp_path / "canon.sqlite") as store:
        store.add_records(records)
        executed: list[str] = []
        store._db.set_trace_callback(executed.append)

        # Empty canonical_ids short-circuits with zero SQL queries.
        assert store.what_if(policy, EntityKind.WORK, []) == []
        assert executed == []

        # Scoped canonical_ids uses indexed queries and never scans full tables.
        changes = store.what_if(
            policy,
            EntityKind.WORK,
            ["urn:biblio:work:doi:10.1016/j.memsci.2019.117761"],
        )
        assert {c.field for c in changes} == {"title", "publisher"}
        assert executed, "expected indexed SQL queries"
        for sql in executed:
            normalized = " ".join(sql.split())
            assert "FROM links ORDER BY rowid" not in normalized
            assert "FROM links WHERE entity = ? ORDER BY rowid" not in normalized
            assert "FROM records ORDER BY rowid" not in normalized
            assert "FROM records WHERE entity = ? ORDER BY rowid" not in normalized

        # Unscoped what_if with kind filters _links by entity.
        executed.clear()
        unscoped = store.what_if(policy, EntityKind.WORK, None)
        assert {c.field for c in unscoped} == {"title", "publisher"}
        link_queries = [
            " ".join(sql.split()) for sql in executed if "FROM links" in sql
        ]
        assert link_queries
        assert all("WHERE entity =" in sql for sql in link_queries)


def test_what_if_chunks_large_canonical_id_batches(make_record, tmp_path):
    """Requests with hundreds of canonical_ids stay below SQLite's variable limit."""
    records = []
    target_ids = []
    for i in range(300):
        doi = f"10.1000/batch-{i}"
        records.append(
            make_record(
                "crossref",
                f"cr-{i}",
                same=[f"doi:{doi}"],
                title=f"Crossref {i}",
            )
        )
        records.append(
            make_record(
                "openalex",
                f"W{i}",
                same=[f"doi:{doi}"],
                title=f"OpenAlex {i}",
            )
        )
        target_ids.append(f"urn:biblio:work:doi:{doi}")

    policy = FusionPolicy(kinds={EntityKind.WORK: ("openalex", "crossref")})
    with Store(tmp_path / "canon.sqlite") as store:
        store.add_records(records)
        changes = store.what_if(policy, EntityKind.WORK, target_ids)
        assert len(changes) == 300
        assert changes == _full_store_what_if(
            store, policy, EntityKind.WORK, target_ids
        )
