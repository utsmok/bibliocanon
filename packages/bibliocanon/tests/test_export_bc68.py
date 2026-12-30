"""Tests for BC-68: bibliofabric.export dispatch and BibTeX fixes."""

from __future__ import annotations

from typing import Any

from bibliofabric.export import (
    as_record,
    as_venue,
    to_bibliometrix,
    to_ris,
    to_wos,
    venue_to_bibtex,
    venue_to_ris,
)

from bibliocanon import (
    Funding,
    License,
    Location,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Venue,
    VenueRef,
    Work,
    WorkRef,
    WorkType,
    to_bibtex,
    to_bibtex_many,
)
from bibliocanon.export import _bijective_suffix


def _sample_work(**overrides: Any) -> Work:
    defaults: dict[str, Any] = {
        "canonical_id": "urn:biblio:work:doi:10.1000/sample",
        "identifiers": [
            Pid(scheme="doi", value="10.1000/sample"),
            Pid(scheme="pmid", value="12345678"),
            Pid(scheme="arxiv", value="2401.00001"),
        ],
        "title": "Sample Study",
        "subtitle": "A Closer Look",
        "type": WorkType.ARTICLE,
        "issued": PartialDate(year=2024, month=5, day=12),
        "venue": VenueRef(
            name="Journal of Examples",
            issn_l="0028-0836",
            issns=["0028-0836", "1476-4687"],
        ),
        "volume": "12",
        "issue": "3",
        "pages": "10–20",
        "publisher": "Example Press",
        "abstract": "Short abstract.",
        "language": "en",
        "keywords": ["testing", "fusion"],
        "authors": [
            PersonRef(
                name="Ana Silva",
                given="Ana",
                family="Silva",
                orcid="0000-0002-1825-0097",
                affiliations=[OrgRef(name="University of Twente")],
            )
        ],
        "locations": [
            Location(
                url="https://example.org/paper",
                primary=True,
                license=License(
                    raw="https://creativecommons.org/licenses/by/4.0/", spdx="CC-BY-4.0"
                ),
            )
        ],
        "funding": [Funding(funder_name="ERC", award="12345")],
        "references": [WorkRef(doi="10.1000/ref1")],
    }
    defaults.update(overrides)
    return Work(**defaults)


def _sample_venue() -> Venue:
    return Venue(
        canonical_id="urn:biblio:venue:issnl:0028-0836",
        identifiers=[Pid(scheme="issnl", value="0028-0836")],
        name="Nature",
        issn_l="0028-0836",
        issns=["0028-0836", "1476-4687"],
        publisher="Springer Nature",
        homepage="https://www.nature.com/",
    )


def test_as_record_and_bibliofabric_writers() -> None:
    work = _sample_work()
    record = as_record(work)
    assert record.title == "Sample Study: A Closer Look"
    assert record.type == "article"
    assert record.first_page == "10"
    assert record.last_page == "20"
    assert record.doi == "10.1000/sample"
    assert record.pmid == "12345678"
    assert record.arxiv_id == "2401.00001"
    assert record.issns == ("0028-0836", "1476-4687")
    assert record.funders == ("ERC",)
    assert record.license == "CC-BY-4.0"
    assert record.source == "bibliocanon"
    assert record.source_id == work.canonical_id

    ris = to_ris([work])
    assert "TY  - JOUR" in ris
    assert "DO  - 10.1000/sample" in ris

    wos = to_wos([work])
    assert "DI 10.1000/sample" in wos

    bib = to_bibliometrix([work])
    assert bib[0]["TI"] == "SAMPLE STUDY: A CLOSER LOOK"


def test_as_venue_and_bibliofabric_venue_writers() -> None:
    venue = _sample_venue()
    export_venue = as_venue(venue)
    assert export_venue.title == "Nature"
    assert export_venue.issn_l == "0028-0836"
    assert export_venue.issns == ("0028-0836", "1476-4687")
    assert export_venue.publisher == "Springer Nature"
    assert export_venue.url == "https://www.nature.com/"

    ris = venue_to_ris([venue])
    assert "TI  - Nature" in ris
    assert "SN  - 0028-0836" in ris

    bibtex = venue_to_bibtex([venue])
    assert "@periodical{" in bibtex
    assert "title = {Nature}" in bibtex


def test_bibtex_escapes_backslash_caret_tilde_without_double_escaping() -> None:
    work = _sample_work(
        title=r"Path a\b^c~d {e} & 50% $1 #2 _3",
        subtitle=None,
        locations=[
            Location(url="https://example.org/a_b~c", primary=True),
        ],
        identifiers=[Pid(scheme="doi", value="10.1000/a_b^c")],
    )
    entry = to_bibtex(work)
    assert (
        r"title = {Path a\textbackslash{}b\^{}c\textasciitilde{}d \{e\} \& 50\% \$1 \#2 \_3}"
        in entry
    )
    assert "doi = {10.1000/a_b^c}" in entry
    assert "url = {https://example.org/a_b~c}" in entry


def test_bibtex_many_dedupes_keys_with_bijective_base26_and_blank_line() -> None:
    works = [
        _sample_work(canonical_id=f"urn:biblio:work:doi:10.1000/w{i}")
        for i in range(29)
    ]
    output = to_bibtex_many(works)
    blocks = output.strip().split("\n\n")
    assert len(blocks) == 29
    keys = [block.splitlines()[0].split("{", 1)[1].rstrip(",") for block in blocks]
    assert keys[0] == "silva2024sample"
    assert keys[1] == "silva2024samplea"
    assert keys[26] == "silva2024samplez"
    assert keys[27] == "silva2024sampleaa"
    assert keys[28] == "silva2024sampleab"
    assert _bijective_suffix(0) == "a"
    assert _bijective_suffix(25) == "z"
    assert _bijective_suffix(26) == "aa"
    assert to_bibtex_many([]) == ""


def test_bibtex_cite_key_nfkd_folds_title_with_fallback() -> None:
    accented = _sample_work(title="Über das Leben", subtitle=None)
    assert to_bibtex(accented).startswith("@article{silva2024uber,")

    short_title = _sample_work(title="AI", subtitle=None)
    assert to_bibtex(short_title).startswith("@article{silva2024ai,")

    symbols_only = _sample_work(title="123 !!!", subtitle=None)
    assert to_bibtex(symbols_only).startswith("@article{silva2024,")


def test_bibtex_braces_corporate_and_single_part_authors() -> None:
    work = _sample_work(
        authors=[
            PersonRef(name="World Health Organization"),
            PersonRef(name="AT&T Labs"),
            PersonRef(name="Silva", family="Silva"),
            PersonRef(name="Ana Silva", given="Ana", family="Silva"),
        ]
    )
    entry = to_bibtex(work)
    assert (
        r"author = {{World Health Organization} and {AT\&T Labs} and Silva and Silva, Ana}"
        in entry
    )


def test_bibtex_falls_back_to_first_issn_and_normalizes_en_dash_pages() -> None:
    work = _sample_work(
        venue=VenueRef(name="No Linking ISSN", issn_l=None, issns=["1234-5678"]),
        pages="10\u201320",
    )
    entry = to_bibtex(work)
    assert "issn = {1234-5678}" in entry
    assert "pages = {10--20}" in entry


def test_bibtex_sanitizes_braces_and_control_chars_in_verbatim_fields() -> None:
    doi_pid = Pid.of("doi", "10.1000/a},note={INERT_DOI_INJECTED_FIELD")
    assert doi_pid is not None
    work = Work(
        canonical_id=f"urn:biblio:work:doi:{doi_pid.value}",
        identifiers=[doi_pid],
        title="Benign Study",
        locations=[
            Location(
                url="https://example.test/a},\n  howpublished = {INERT_URL_INJECTED_FIELD",
                primary=True,
            )
        ],
    )
    entry = to_bibtex(work)
    assert "},note={" not in entry
    assert "howpublished =" not in entry
    assert "  doi = {10.1000/a%7D,note=%7Binert_doi_injected_field}" in entry
    assert (
        "  url = {https://example.test/a%7D,%20%20howpublished%20=%20%7BINERT_URL_INJECTED_FIELD}"
        in entry
    )


def test_bibtex_prevents_preamble_injection_and_backslash_escape_in_verbatim_fields() -> (
    None
):
    doi_pid = Pid.of("doi", r"10.1000/a\}")
    assert doi_pid is not None
    work = _sample_work(
        identifiers=[doi_pid],
        locations=[
            Location(
                url='https://example.test/p}\r\n@preamble{"INJECTED"}\x00\\',
                primary=True,
            )
        ],
    )
    entry = to_bibtex(work)
    assert "\r" not in entry
    assert "\x00" not in entry
    assert "\n@preamble" not in entry
    assert "  doi = {10.1000/a%5C%7D}" in entry
    assert '  url = {https://example.test/p%7D@preamble%7B"INJECTED"%7D%5C}' in entry


def test_bibtex_omits_control_only_url_and_preserves_valid_url_and_doi_chars() -> None:
    control_only = _sample_work(
        locations=[Location(url="\r\n\x00\t", primary=True)],
    )
    entry = to_bibtex(control_only)
    assert "url =" not in entry

    valid = _sample_work(
        identifiers=[Pid(scheme="doi", value="10.1000/a_b^c~d&e%20$1#2/f:g?h=i")],
        locations=[
            Location(
                url="https://example.org/a_b^c~d?x=1&y=2#frag$1%20",
                primary=True,
            )
        ],
    )
    valid_entry = to_bibtex(valid)
    assert "  doi = {10.1000/a_b^c~d&e%20$1#2/f:g?h=i}" in valid_entry
    assert "  url = {https://example.org/a_b^c~d?x=1&y=2#frag$1%20}" in valid_entry
