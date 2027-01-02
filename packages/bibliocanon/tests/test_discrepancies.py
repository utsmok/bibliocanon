from datetime import UTC, datetime

from bibliocanon import (
    ConflictLevel,
    EntityKind,
    Link,
    LinkKind,
    PartialDate,
    PersonFacts,
    Pid,
    SourceRecord,
    WorkFacts,
    agreement,
    discrepancies,
    fuse,
    to_csv,
    to_markdown,
)

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def _record(source: str, record_id: str, same: list[str], facts) -> SourceRecord:
    links = []
    for text in same:
        scheme, _, value = text.partition(":")
        pid = Pid.of(scheme, value)
        assert pid is not None
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    return SourceRecord(
        source=source,
        record_id=record_id,
        fetched_at=FETCHED_AT,
        links=links,
        facts=facts,
    )


ORCID = "orcid:0000-0002-1825-0097"


def _person_records() -> list[SourceRecord]:
    return [
        _record(
            "orcid",
            "0000-0002-1825-0097",
            [ORCID],
            PersonFacts(name="Josiah Carberry", country="US"),
        ),
        _record(
            "openalex",
            "A1",
            [ORCID, "openalex:A1"],
            PersonFacts(name="J. Carberry", country="GB"),
        ),
    ]


def test_discrepancy_names_each_source_value_and_where_to_fix_it():
    (person,) = fuse(_person_records())

    found = discrepancies([person])

    by_field = {item.field: item for item in found}
    country = by_field["country"]
    assert country.kind is EntityKind.PERSON
    assert country.level is ConflictLevel.CONFLICT
    assert country.chosen == ["orcid"]
    assert country.chosen_value == "US"
    assert country.values == {"orcid": "US", "openalex": "GB"}
    assert country.dissent == ["openalex"]
    assert country.fix_at["openalex"].url is not None


def test_discrepancies_filter_by_dissenting_source_and_field():
    (person,) = fuse(_person_records())

    assert discrepancies([person], sources=["orcid"]) == []
    assert [item.field for item in discrepancies([person], fields=["country"])] == [
        "country"
    ]


def test_refused_merge_is_reported_as_identity_discrepancy():
    records = [
        _record(
            "orcid", "0000-0002-1825-0097", [ORCID], PersonFacts(name="Josiah Carberry")
        ),
        _record(
            "orcid",
            "0000-0001-5109-3700",
            ["orcid:0000-0001-5109-3700"],
            PersonFacts(name="Other"),
        ),
        _record(
            "openalex",
            "A1",
            [ORCID, "orcid:0000-0001-5109-3700", "openalex:A1"],
            PersonFacts(name="Josiah Carberry"),
        ),
    ]

    found = [
        item for item in discrepancies(fuse(records)) if item.field == "identity.orcid"
    ]

    assert found
    assert "openalex" in found[0].dissent


def test_agreement_counts_minor_differences_apart_from_conflicts():
    doi = "doi:10.1234/abc"
    records = [
        _record(
            "crossref",
            "10.1234/abc",
            [doi],
            WorkFacts(title="Fouling of membranes", issued=PartialDate(year=2020)),
        ),
        _record(
            "openalex",
            "W1",
            [doi, "openalex:W1"],
            WorkFacts(title="Fouling of membranes", issued=PartialDate(year=2019)),
        ),
    ]

    rows = {(row.field, row.left, row.right): row for row in agreement(fuse(records))}

    title = rows["title", "crossref", "openalex"]
    assert (title.compared, title.agreed, title.rate) == (1, 1, 1.0)
    issued = rows["issued", "crossref", "openalex"]
    assert issued.agreed == 0
    assert issued.minor + issued.conflicted == 1


def test_reports_list_every_source_value():
    found = discrepancies(fuse(_person_records()))

    csv_text = to_csv(found)
    markdown = to_markdown(found)

    assert "openalex,GB" in csv_text
    rows = markdown.splitlines()
    [chosen] = [row for row in rows if "orcid" in row and "US" in row]
    [dissent] = [row for row in rows if "openalex" in row and "GB" in row]
    assert "chosen" in chosen
    assert "chosen" not in dissent
    (country,) = [item for item in found if item.field == "country"]
    assert str(country.fix_at["openalex"].url) in markdown
