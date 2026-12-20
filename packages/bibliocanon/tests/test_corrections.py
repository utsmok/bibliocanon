"""Correction channels and the correction payload renderer.

Pure tests: everything is built through fusion, nothing is posted.
"""

from datetime import UTC, datetime
from typing import Any

import pytest

from bibliocanon import (
    CORRECTIONS,
    FusionPolicy,
    Link,
    LinkKind,
    OrganizationFacts,
    Pid,
    VenueFacts,
    WorkFacts,
    correction_payload,
    discrepancies,
    fuse,
)
from bibliocanon.organization import Organization
from bibliocanon.record import SourceRecord
from bibliocanon.venue import Venue
from bibliocanon.work import Work

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)

ROR = "05xg72x27"


def _record(source: str, record_id: str, same: list[str], facts: Any) -> SourceRecord:
    def pid(text: str) -> Pid:
        built = Pid.of(*text.split(":", 1))
        assert built is not None
        return built

    return SourceRecord(
        source=source,
        record_id=record_id,
        fetched_at=FETCHED_AT,
        links=[Link(kind=LinkKind.SAME, pid=pid(text)) for text in same],
        facts=facts,
    )


def _org() -> Organization:
    """A fused organization whose three sources report three names."""
    records = [
        _record(
            "ror", ROR, [f"ror:{ROR}"], OrganizationFacts(name="University of Twente")
        ),
        _record(
            "wikidata",
            "Q955",
            [f"ror:{ROR}", "wikidata:Q955"],
            OrganizationFacts(name="Universiteit Twente"),
        ),
        _record(
            "openalex",
            "I1",
            [f"ror:{ROR}"],
            OrganizationFacts(name="Univ. of Twente"),
        ),
    ]
    [org] = fuse(records)
    assert isinstance(org, Organization)
    return org


def _org_item(org: Organization) -> Any:
    [item] = discrepancies([org], include_minor=True, fields=["name"])
    return item


def test_every_channel_names_who_and_a_https_url() -> None:
    for name, correction in CORRECTIONS.items():
        assert correction.who, name
        assert correction.url is None or correction.url.startswith("https://"), name


def test_the_text_channels_exist() -> None:
    for name in (
        "jufo",
        "europepmc",
        "opencitations",
        "issn",
        "doaj",
        "nihreporter",
        "ukrigtr",
        "nsfawards",
    ):
        correction = CORRECTIONS[name]
        assert correction.url is not None
        assert correction.format == "text"


def test_channel_formats_match_the_special_channels() -> None:
    assert CORRECTIONS["ror"].format == "ror-issue"
    assert CORRECTIONS["wikidata"].format == "wikidata"
    assert CORRECTIONS["openalex"].format == "openalex"


def test_a_dissenting_source_names_its_channel() -> None:
    item = _org_item(_org())
    assert set(item.fix_at) == {"openalex", "wikidata"}
    for source, correction in item.fix_at.items():
        assert correction is CORRECTIONS[source]


def test_wikidata_and_openalex_payloads() -> None:
    org = _org()
    item = _org_item(org)
    payloads = correction_payload(item, entity=org)
    assert set(payloads) == {"openalex", "wikidata"}

    lines = payloads["wikidata"].splitlines()
    # The wrong Wikidata value is removed, the canonical one is set with a
    # "stated in" reference to the winning source and a retrieved date.
    assert lines[0] == '-Q955\tP1448\t"Universiteit Twente"'
    set_line = lines[1]
    assert set_line.startswith('Q955\tP1448\t"University of Twente"\t')
    assert "\tS248\tQ110235640\t" in set_line
    assert "\tS813\t+" in set_line

    ticket = payloads["openalex"]
    for part in ("What is wrong:", "Where:", "What it should be:", "Evidence:"):
        assert part in ticket
    assert "OpenAlex says Univ. of Twente" in ticket
    assert "What it should be: University of Twente, according to ROR." in ticket


def test_ror_issue_body() -> None:
    policy = FusionPolicy(fields={"organization.name": ("wikidata", "ror", "openalex")})
    [org] = fuse(
        [
            _record(
                "ror",
                ROR,
                [f"ror:{ROR}"],
                OrganizationFacts(name="UT Twente"),
            ),
            _record(
                "wikidata",
                "Q955",
                [f"ror:{ROR}", "wikidata:Q955"],
                OrganizationFacts(name="Universiteit Twente"),
            ),
            _record(
                "openalex",
                "I1",
                [f"ror:{ROR}"],
                OrganizationFacts(name="Universiteit Twente"),
            ),
        ],
        policy,
    )
    assert isinstance(org, Organization)
    item = _org_item(org)
    assert set(item.fix_at) == {"ror"}
    body = correction_payload(item, entity=org)["ror"]
    assert (
        "Summary of request: Modify the information in an existing ROR record" in body
    )
    assert f"ROR ID: https://ror.org/{ROR}" in body
    assert "Name of organization: Universiteit Twente" in body
    assert "Which part of the record needs to be changed?\nthe name" in body
    assert "According to Wikidata, it is Universiteit Twente." in body


def test_plain_text_channel_names_the_channel() -> None:
    records = [
        _record(
            "issn",
            "1385-8947",
            ["issn:1385-8947"],
            VenueFacts(name="Journal of Hazardous Materials", issn_l="1385-8947"),
        ),
        _record(
            "doaj",
            "1385-8947",
            ["issn:1385-8947"],
            VenueFacts(name="J Hazard Mater"),
        ),
    ]
    [venue] = fuse(records)
    assert isinstance(venue, Venue)
    [item] = discrepancies([venue], include_minor=True, fields=["name"])
    payloads = correction_payload(item, entity=venue)
    assert set(payloads) == set(item.fix_at)
    assert "doaj" in payloads
    text = payloads["doaj"]
    assert text.startswith(
        "Sources disagree on the name for Journal of Hazardous Materials "
        "(ISSN 1385-8947). DOAJ says J Hazard Mater."
    )
    assert (
        "Ask the DOAJ help desk (helpdesk@doaj.org): https://doaj.org/contact." in text
    )


def test_openalex_ticket_where_uses_the_best_identifier() -> None:
    records = [
        _record(
            "openalex",
            "W1",
            ["openalex:W1234567890"],
            WorkFacts(title="Alpha"),
        ),
        _record(
            "europepmc",
            "PMC1",
            ["openalex:W1234567890"],
            WorkFacts(title="Alpha"),
        ),
        _record(
            "crossref",
            "10.1234/a",
            ["openalex:W1234567890", "doi:10.1234/a"],
            WorkFacts(title="Beta"),
        ),
    ]
    [work] = fuse(records)
    assert isinstance(work, Work)
    [item] = discrepancies([work], fields=["title"])
    assert "openalex" in item.dissent
    payloads = correction_payload(item, entity=work)
    assert set(payloads) == set(item.fix_at)
    assert "Where: https://openalex.org/W1234567890" in payloads["openalex"]
    assert "What it should be: Beta" in payloads["openalex"]


def test_wikidata_channel_needs_the_entity() -> None:
    item = _org_item(_org())
    with pytest.raises(ValueError, match="Wikidata id"):
        correction_payload(item)


def test_wikidata_channel_needs_a_known_property() -> None:
    records = [
        _record(
            "issn",
            "1",
            ["issn:0304-3894"],
            VenueFacts(publisher="Good Publisher", issn_l="0304-3894"),
        ),
        _record(
            "wikidata",
            "Q1",
            ["issn:0304-3894", "wikidata:Q123"],
            VenueFacts(publisher="Other Publisher"),
        ),
    ]
    [venue] = fuse(records)
    assert isinstance(venue, Venue)
    [item] = discrepancies([venue], include_minor=True, fields=["publisher"])
    assert set(item.fix_at) == {"wikidata"}
    with pytest.raises(ValueError, match="no Wikidata property"):
        correction_payload(item, entity=venue)


def test_quickstatements_escapes_quotes_in_strings() -> None:
    records = [
        _record(
            "ror",
            ROR,
            [f"ror:{ROR}"],
            OrganizationFacts(name='Bridges "R" Us B.V.'),
        ),
        _record(
            "wikidata",
            "Q955",
            [f"ror:{ROR}", "wikidata:Q955"],
            OrganizationFacts(name="Bridges and R Us"),
        ),
    ]
    [org] = fuse(records)
    assert isinstance(org, Organization)
    item = _org_item(org)
    payload = correction_payload(item, entity=org)["wikidata"]
    assert '-Q955\tP1448\t"Bridges and R Us"' in payload
    assert 'Q955\tP1448\t"Bridges \\"R\\" Us B.V."' in payload


def test_item_properties_reject_a_string_value() -> None:
    records = [
        _record(
            "ror",
            ROR,
            [f"ror:{ROR}"],
            OrganizationFacts(country="the Netherlands"),
        ),
        _record(
            "wikidata",
            "Q955",
            [f"ror:{ROR}", "wikidata:Q955"],
            OrganizationFacts(country="NL"),
        ),
    ]
    [org] = fuse(records)
    assert isinstance(org, Organization)
    [item] = discrepancies([org], include_minor=True, fields=["country"])
    assert "wikidata" in item.fix_at
    with pytest.raises(ValueError, match="item id"):
        correction_payload(item, entity=org)
