"""Adapter tests for venue sources, against captured live payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bibliofabric.crossref.models import Journal
from bibliofabric.doaj.models import Journal as DoajJournal
from bibliofabric.issn.models import IssnLRecord, IssnRecord
from bibliofabric.openalex.models import Source
from bibliofabric.sparql import SparqlBindingValue

from bibliocanon.adapters.venue import (
    HostOrg,
    OpenAlexSource,
    PortalRecord,
    crossref_venue,
    doaj_venue,
    issn_venue,
    openalex_venue,
    wikidata_venue,
)
from bibliocanon.model import Amount, LinkKind, Pid, Topic
from bibliocanon.venue import VenueFacts, VenueType

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"


def load(kind: str, name: str) -> Any:
    return json.loads((FIXTURES / kind / f"{name}.json").read_text())


def facts(record) -> VenueFacts:
    assert isinstance(record.facts, VenueFacts)
    return record.facts


def portal_record(issn: str) -> PortalRecord:
    payload = load("issn", issn)
    cluster = payload["issn_l"]
    return PortalRecord(
        record=IssnRecord.model_validate(payload["record"]),
        cluster=IssnLRecord.model_validate(cluster) if cluster else None,
    )


def has_same(record, scheme: str, value: str) -> bool:
    return any(
        link.kind is LinkKind.SAME
        and link.pid.scheme == scheme
        and link.pid.value == value
        for link in record.links
    )


def test_issn_nature_print_record_carries_cluster() -> None:
    record = issn_venue(portal_record("0028-0836"), fetched_at=FETCHED_AT)
    assert record.source == "issn"
    assert record.record_id == "0028-0836"
    assert has_same(record, "issn", "0028-0836")
    assert has_same(record, "issn", "1476-4687")
    assert has_same(record, "issnl", "0028-0836")
    online = next(link for link in record.links if link.pid.value == "1476-4687")
    assert online.relation == "online"
    venue = facts(record)
    assert venue.name == "Nature."
    assert venue.status == "register"
    assert venue.country == "GB"
    assert venue.issn_l == "0028-0836"
    assert venue.issns is not None
    assert sorted(venue.issns) == ["0028-0836", "1476-4687"]


def test_issn_arxiv_record() -> None:
    record = issn_venue(portal_record("2331-8422"), fetched_at=FETCHED_AT)
    venue = facts(record)
    assert venue.name == "ArXiv.org."
    assert venue.country == "US"
    assert has_same(record, "issnl", "2331-8422")
    assert venue.homepage == "http://arxiv.org/"
    assert venue.other_names is not None
    assert "arxiv.org" in {name.casefold() for name in venue.other_names}


def test_issn_record_without_cluster_keeps_going() -> None:
    record = issn_venue(
        PortalRecord(
            record=IssnRecord.model_validate(load("issn", "0036-8075")["record"]),
            cluster=None,
        ),
        fetched_at=FETCHED_AT,
    )
    venue = facts(record)
    assert venue.name == "Science."
    assert has_same(record, "issn", "0036-8075")
    assert venue.issns == ["0036-8075"]


def test_issn_cancelled_issns_are_not_same() -> None:
    payload = load("issn", "0003-9276")
    payload["record"]["hasCancelledISSN-L"] = ["0302-8933"]
    payload["record"]["identifiedBy"]["#ISSN"]["hasCancelledISSN"] = ["0123-4560"]
    record = issn_venue(
        PortalRecord(
            record=IssnRecord.model_validate(payload["record"]),
            cluster=IssnLRecord.model_validate(payload["issn_l"]),
        ),
        fetched_at=FETCHED_AT,
    )
    assert not has_same(record, "issn", "0302-8933")
    assert not has_same(record, "issn", "0123-4560")
    versions = [link for link in record.links if link.kind is LinkKind.VERSION]
    assert {link.pid.value for link in versions} == {"0302-8933", "0123-4560"}


def test_doaj_nature_communications() -> None:
    record = doaj_venue(
        DoajJournal.model_validate(load("doaj", "2041-1723")), fetched_at=FETCHED_AT
    )
    assert record.source == "doaj"
    assert has_same(record, "issn", "2041-1723")
    assert has_same(record, "doaj", "ef13b44b43f840a688b3efc17d44c265")
    venue = facts(record)
    assert venue.name == "Nature Communications"
    assert venue.publisher == "Nature Portfolio"
    assert venue.country == "GB"
    assert venue.open_access is True
    assert venue.in_doaj is True
    assert venue.oa_start == 2015
    assert venue.start_year is None
    assert venue.licenses is not None
    assert {license.family for license in venue.licenses} == {"cc-by", "cc-by-nc-nd"}


def test_crossref_journal_with_electronic_issn() -> None:
    record = crossref_venue(
        Journal.model_validate(load("crossref", "2041-1723")), fetched_at=FETCHED_AT
    )
    assert record.source == "crossref"
    assert record.record_id == "2041-1723"
    assert has_same(record, "issn", "2041-1723")
    assert record.links[0].relation == "electronic"
    venue = facts(record)
    assert venue.name == "Nature Communications"
    assert venue.publisher == "Springer Science and Business Media LLC"
    assert venue.metrics is not None and venue.metrics.works_count is not None
    assert venue.metrics.works_count > 90_000


def test_crossref_renamed_journal() -> None:
    record = crossref_venue(
        Journal.model_validate(load("crossref", "0003-9276")), fetched_at=FETCHED_AT
    )
    assert facts(record).name == "Archiv für Mikrobiologie"


def test_openalex_journal_with_publisher_ror() -> None:
    payload = load("openalex", "1476-4687")
    host = payload["host"]
    ror = Pid.of("ror", host["ids"]["ror"])
    record = openalex_venue(
        OpenAlexSource(
            source=Source.model_validate(payload["source"]),
            host=HostOrg(name=host["display_name"], ror=ror.value if ror else None),
        ),
        fetched_at=FETCHED_AT,
    )
    assert record.record_id.startswith("S")
    assert has_same(record, "issnl", "0028-0836")
    assert has_same(record, "issn", "1476-4687")
    venue = facts(record)
    assert venue.name == "Nature"
    assert venue.type is VenueType.JOURNAL
    assert venue.publisher_org is not None and venue.publisher_org.ror == "03dsk4d59"
    assert venue.publisher == "Nature Portfolio"
    assert venue.metrics is not None and venue.metrics.works_count is not None
    assert venue.metrics.works_count > 300_000


def test_openalex_journal_carries_the_new_fields() -> None:
    payload = load("openalex", "0028-0836")
    record = openalex_venue(
        OpenAlexSource(
            source=Source.model_validate(payload["source"]),
            host=HostOrg(name="Springer Nature", ror="0117jxy09"),
        ),
        fetched_at=FETCHED_AT,
    )
    venue = facts(record)
    assert venue.start_year == 1869
    assert venue.issns is not None and "0028-0836" in venue.issns
    assert venue.publisher == "Springer Nature"
    assert venue.apc_prices is not None
    assert Amount(value=10850, currency="EUR") in venue.apc_prices
    assert venue.topics is not None
    topic = next(entry for entry in venue.topics if entry.scheme == "openalex-topic")
    assert topic.id is not None and topic.id.startswith("T")
    assert venue.metrics is not None
    assert venue.metrics.h_index == 1983
    assert venue.metrics.i10_index == 117720


def test_openalex_repository_type() -> None:
    payload = load("openalex", "2331-8422")
    record = openalex_venue(
        OpenAlexSource(
            source=Source.model_validate(payload["source"]),
            host=HostOrg(name="arXiv", ror="00m2zh467"),
        ),
        fetched_at=FETCHED_AT,
    )
    assert facts(record).type is VenueType.REPOSITORY
    assert has_same(record, "wikidata", "Q118398")


def test_wikidata_row_binds_issn_and_labels() -> None:
    row = {
        name: SparqlBindingValue.model_validate(bound)
        for name, bound in load("wikidata", "0003-9276")[0].items()
    }
    record = wikidata_venue(row, fetched_at=FETCHED_AT)
    assert record.source == "wikidata"
    assert record.record_id == "Q15762939"
    assert has_same(record, "wikidata", "Q15762939")
    assert has_same(record, "issn", "0003-9276")
    venue = facts(record)
    assert venue.name == "Archives of Microbiology"
    assert venue.publisher == "Springer Science+Business Media"
    assert venue.country == "DE"


def test_wikidata_row_without_issn_l_keeps_record() -> None:
    rows = load("wikidata", "0302-8933")
    row = {
        name: SparqlBindingValue.model_validate(bound)
        for name, bound in rows[0].items()
    }
    record = wikidata_venue(row, fetched_at=FETCHED_AT)
    assert not any(link.pid.scheme == "issnl" for link in record.links)
    assert facts(record).issns == ["0302-8933"]


def test_doaj_chargeless_journal_states_oa_start() -> None:
    record = doaj_venue(
        DoajJournal.model_validate(load("doaj", "2538-4449")), fetched_at=FETCHED_AT
    )
    venue = facts(record)
    assert venue.start_year is None
    assert venue.oa_start == 2007
    assert venue.apc is None
    assert venue.keywords == [
        "medical laboratory",
        "clinical pathology",
        "parasitology",
        "hematology",
        "microbiology",
        "virology",
    ]
    assert venue.topics == [Topic(name="Medicine", scheme="lcc", id="R")]
    assert venue.preservation is None
    assert venue.review_process == ["Double anonymous peer review"]


def test_doaj_declared_no_apc_is_zero_with_a_declared_currency() -> None:
    payload = load("doaj", "2538-4449")
    payload["bibjson"]["apc"]["max"] = [{"currency": "USD"}]
    record = doaj_venue(DoajJournal.model_validate(payload), fetched_at=FETCHED_AT)
    venue = facts(record)
    assert venue.apc == Amount(value=0, currency="USD")


def test_doaj_lists_every_apc_price() -> None:
    venue = facts(
        doaj_venue(
            DoajJournal.model_validate(load("doaj", "2041-1723")),
            fetched_at=FETCHED_AT,
        )
    )
    assert venue.apc_prices == [
        Amount(value=6150, currency="EUR"),
        Amount(value=7350, currency="USD"),
        Amount(value=5490, currency="GBP"),
    ]


def test_wikidata_row_binds_homepage_and_language_codes() -> None:
    rows = load("wikidata", "languages-0028-0836")
    row = {
        name: SparqlBindingValue.model_validate(bound)
        for name, bound in rows[-1].items()
    }
    record = wikidata_venue(row, fetched_at=FETCHED_AT)
    venue = facts(record)
    assert venue.issns == ["0003-9276"]
    assert venue.homepage == "http://link.springer.com/journal/203"
    assert venue.languages == ["de", "en"]
