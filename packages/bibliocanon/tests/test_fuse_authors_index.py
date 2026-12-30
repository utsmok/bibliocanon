"""Equivalence and scaling tests for indexed author lookup in ``fuse_authors``."""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any

import pytest

from bibliocanon import (
    ConflictLevel,
    FieldProvenance,
    FusionPolicy,
    OrgRef,
    PersonRef,
    SourceRecord,
    Strategy,
    work as work_mod,
)
from bibliocanon.work import (
    _facts,
    _match_author,
    _merge_affiliations,
    _resolve_orcid,
    _sorted,
    fuse_authors,
)

DOI = "doi:10.1000/author-index-test"


def _reference_fuse_authors(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[PersonRef] | None, FieldProvenance | None]:
    """Baseline linear-scan implementation using ``_match_author``."""
    ordered = [
        record for record in _sorted(records, policy, name) if _facts(record).authors
    ]
    if not ordered:
        return None, None
    base_record = ordered[0]
    base = [
        person.model_copy(deep=True) for person in _facts(base_record).authors or []
    ]
    claims: list[list[tuple[str, str, bool]]] = [
        [(base_record.source, person.orcid, person.orcid_pending)]
        if person.orcid
        else []
        for person in base
    ]
    conflict = ConflictLevel.NONE
    dissent: list[str] = []
    values: dict[str, Any] = {}
    contributors = [base_record.source]
    for record in ordered:
        authors = _facts(record).authors or []
        values.setdefault(
            record.source, [person.orcid or person.name for person in authors]
        )
        if record is base_record:
            continue
        if len(authors) != len(base):
            if conflict is ConflictLevel.NONE:
                conflict = ConflictLevel.MINOR
            if record.source not in dissent:
                dissent.append(record.source)
        used: set[int] = set()
        for position, person in enumerate(authors):
            index = _match_author(base, person, position, used)
            if index is None:
                continue
            used.add(index)
            if person.orcid is not None:
                claims[index].append(
                    (record.source, person.orcid, person.orcid_pending)
                )
            base[index].affiliations = _merge_affiliations(
                base[index].affiliations, person.affiliations
            )
            if person.corresponding:
                base[index].corresponding = True
            if record.source not in contributors:
                contributors.append(record.source)
    for target, author_claims in zip(base, claims, strict=True):
        if _resolve_orcid(target, author_claims, policy):
            conflict = ConflictLevel.CONFLICT
            chosen = target.orcid
            dissent.extend(
                source for source, orcid, _ in author_claims if orcid != chosen
            )
    return base, FieldProvenance(
        strategy=Strategy.UNION,
        chosen=contributors,
        values=values,
        conflict=conflict,
        dissent=list(dict.fromkeys(dissent)),
    )


def _assert_equivalent(
    records: Sequence[SourceRecord], policy: FusionPolicy | None = None
) -> tuple[list[PersonRef] | None, FieldProvenance | None]:
    active_policy = policy or FusionPolicy()
    actual = fuse_authors(records, active_policy, "authors")
    expected = _reference_fuse_authors(records, active_policy, "authors")
    assert actual == expected
    return actual


def test_equidistant_tie_breaking_prefers_lowest_base_index(make_record) -> None:
    """Two matching base authors at position - d and position + d pick position - d."""
    base_authors = [
        PersonRef(name="Alice Smith", given="Alice", family="Smith"),
        PersonRef(name="Bob Jones", given="Bob", family="Jones"),
        PersonRef(name="Anna Smith", given="Anna", family="Smith"),
        PersonRef(name="Carol Brown", given="Carol", family="Brown"),
        PersonRef(name="Smith", given=None, family="Smith"),
    ]
    secondary_authors = [
        PersonRef(name="Other One", given="Other", family="One"),
        PersonRef(
            name="A. Smith",
            given="A.",
            family="Smith",
            orcid="0000-0001-0000-0001",
            corresponding=True,
        ),
        PersonRef(name="Other Two", given="Other", family="Two"),
        PersonRef(
            name="Amy Smith",
            given="Amy",
            family="Smith",
            orcid="0000-0001-0000-0002",
        ),
    ]
    records = [
        make_record("crossref", "c1", same=[DOI], authors=base_authors),
        make_record("openalex", "w1", same=[DOI], authors=secondary_authors),
    ]
    authors, _ = _assert_equivalent(records)
    assert authors is not None
    # Position 1 is equidistant from index 0 (d=1) and index 2 (d=1) -> picks index 0.
    assert authors[0].orcid == "0000-0001-0000-0001"
    assert authors[0].corresponding is True
    # Position 3 is equidistant from index 2 (d=1, initial 'a') and index 4 (d=1, empty given) -> picks index 2.
    assert authors[2].orcid == "0000-0001-0000-0002"
    assert authors[4].orcid is None


def test_cjk_surname_matching_edge_cases(make_record) -> None:
    """Common CJK surnames require exact non-empty given names on both sides."""
    base_authors = [
        PersonRef(name="Wei Zhang", given="Wei", family="Zhang"),
        PersonRef(name="Wen Zhang", given="Wen", family="Zhang"),
        PersonRef(name="W. Zhang", given="W.", family="Zhang"),
        PersonRef(name="Zhang", given=None, family="Zhang"),
        PersonRef(name="Li", given="   ", family="Li"),
        PersonRef(name="Ming Li", given="Ming", family="Li"),
    ]
    secondary_authors = [
        PersonRef(
            name="W. Zhang", given="W.", family="Zhang", orcid="0000-0002-0000-0001"
        ),
        PersonRef(
            name="Wei Zhang", given="Wei", family="Zhang", orcid="0000-0002-0000-0002"
        ),
        PersonRef(
            name="Zhang", given=None, family="Zhang", orcid="0000-0002-0000-0003"
        ),
        PersonRef(
            name="Wu Zhang", given="Wu", family="Zhang", orcid="0000-0002-0000-0004"
        ),
        PersonRef(name="Li", given="---", family="Li", orcid="0000-0002-0000-0005"),
        PersonRef(
            name="Ming Li", given="Ming", family="Li", orcid="0000-0002-0000-0006"
        ),
    ]
    records = [
        make_record("crossref", "c1", same=[DOI], authors=base_authors),
        make_record("openalex", "w1", same=[DOI], authors=secondary_authors),
    ]
    authors, _ = _assert_equivalent(records)
    assert authors is not None
    assert authors[0].orcid == "0000-0002-0000-0002"
    assert authors[1].orcid is None
    assert authors[2].orcid == "0000-0002-0000-0001"
    assert authors[3].orcid is None
    assert authors[4].orcid is None
    assert authors[5].orcid == "0000-0002-0000-0006"


def test_non_cjk_missing_given_and_initial_matching(make_record) -> None:
    """Non-CJK surnames match when either side lacks given name or initials agree."""
    base_authors = [
        PersonRef(name="Miller", given=None, family="Miller"),
        PersonRef(name="Alice Miller", given="Alice", family="Miller"),
        PersonRef(name="Bob Miller", given="Bob", family="Miller"),
        PersonRef(name="Claire Miller", given="---", family="Miller"),
    ]
    secondary_authors = [
        PersonRef(
            name="Bob Miller", given="Bob", family="Miller", orcid="0000-0003-0000-0001"
        ),
        PersonRef(
            name="Miller", given=None, family="Miller", orcid="0000-0003-0000-0002"
        ),
        PersonRef(
            name="Zoe Miller", given="Zoe", family="Miller", orcid="0000-0003-0000-0003"
        ),
        PersonRef(
            name="Adam Miller",
            given="Adam",
            family="Miller",
            orcid="0000-0003-0000-0004",
        ),
    ]
    records = [
        make_record("crossref", "c1", same=[DOI], authors=base_authors),
        make_record("openalex", "w1", same=[DOI], authors=secondary_authors),
    ]
    _assert_equivalent(records)


def test_empty_punctuation_unicode_html_and_reordered_lists(make_record) -> None:
    """Empty/punctuation families, accents, HTML entities, and reordered/truncated lists."""
    base_authors = [
        PersonRef(name="---", given="A", family="---"),
        PersonRef(name="", given="", family=""),
        PersonRef(
            name="José García",
            given="José",
            family="García",
            affiliations=[OrgRef(name="Univ. A")],
        ),
        PersonRef(name="Søren O&apos;Brien", given="Søren", family="O&apos;Brien"),
        PersonRef(name="<i>Elena</i> Müller", given="<i>Elena</i>", family="Müller"),
        PersonRef(name="Jan de Vries", given="Jan", family="de Vries"),
    ]
    secondary_reordered = [
        PersonRef(
            name="E. Muller",
            given="E.",
            family="Muller",
            orcid="0000-0004-0000-0001",
            affiliations=[OrgRef(name="Univ. B", ror="https://ror.org/012345678")],
        ),
        PersonRef(name="---", given="A", family="---", orcid="0000-0004-0000-0002"),
        PersonRef(
            name="J. Garcia",
            given="J.",
            family="Garcia",
            orcid="0000-0004-0000-0003",
            affiliations=[OrgRef(name="Univ A", country="NL")],
        ),
        PersonRef(
            name="Soren O'Brien",
            given="Soren",
            family="O'Brien",
            orcid="0000-0004-0000-0004",
            corresponding=True,
        ),
    ]
    secondary_truncated = [
        PersonRef(
            name="Jan de Vries",
            given="Jan",
            family="de Vries",
            orcid="0000-0004-0000-0005",
            orcid_pending=True,
        ),
    ]
    records = [
        make_record("crossref", "c1", same=[DOI], authors=base_authors),
        make_record("openalex", "w1", same=[DOI], authors=secondary_reordered),
        make_record("openaire", "o1", same=[DOI], authors=secondary_truncated),
    ]
    authors, prov = _assert_equivalent(records)
    assert authors is not None
    assert prov is not None
    assert authors[0].orcid is None
    assert authors[1].orcid is None
    assert authors[2].orcid == "0000-0004-0000-0003"
    assert authors[3].orcid == "0000-0004-0000-0004"
    assert authors[4].orcid == "0000-0004-0000-0001"
    assert authors[5].orcid == "0000-0004-0000-0005"


@pytest.mark.parametrize("seed", range(30))
def test_randomized_fuzz_equivalence(make_record, seed: int) -> None:
    """Randomized multi-source fuzz cases assert exact output and provenance equality."""
    rng = random.Random(seed)
    sources_pool = ["crossref", "openalex", "datacite", "pubmed", "openaire"]
    num_sources = rng.randint(2, 5)
    chosen_sources = rng.sample(sources_pool, num_sources)
    num_base = rng.randint(1, 100)

    cjk_families = ["Zhang", "Wang", "Li", "Chen", "Liu"]
    other_families = [
        "Smith",
        "Müller",
        "García",
        "de Vries",
        "O'Brien",
        "Kowalski",
        "Silva",
        "---",
        "",
    ]
    givens = [
        "Alice",
        "Alan",
        "A.",
        "Bob",
        "Wei",
        "Wen",
        "José",
        "<i>Maria</i>",
        "",
        "   ",
        None,
    ]
    orcids = [
        None,
        None,
        "0000-0001-1111-1111",
        "0000-0002-2222-2222",
        "0000-0003-3333-3333",
    ]
    orgs = [
        [],
        [OrgRef(name="University of Twente")],
        [OrgRef(name="University of Twente", ror="https://ror.org/006hf6230")],
        [OrgRef(name="MIT", country="US")],
    ]

    def random_person() -> PersonRef:
        if rng.random() < 0.35:
            family = rng.choice(cjk_families)
        else:
            family = rng.choice(other_families)
        given = rng.choice(givens)
        display = f"{given or ''} {family}".strip()
        return PersonRef(
            name=display,
            given=given,
            family=family if rng.random() > 0.1 else None,
            orcid=rng.choice(orcids),
            orcid_pending=rng.random() < 0.25,
            affiliations=list(rng.choice(orgs)),
            corresponding=rng.choice([None, False, True]),
        )

    base_authors = [random_person() for _ in range(num_base)]
    records: list[SourceRecord] = []
    for s_idx, source in enumerate(chosen_sources):
        if s_idx == 0:
            authors = base_authors
        else:
            # Mix mutated copies of base authors, shuffles, truncations, and extra authors.
            authors = []
            for p in base_authors:
                if rng.random() < 0.15:
                    continue
                given = p.given
                if rng.random() < 0.2:
                    given = rng.choice(givens)
                authors.append(
                    PersonRef(
                        name=p.name,
                        given=given,
                        family=p.family,
                        orcid=rng.choice(orcids),
                        orcid_pending=rng.random() < 0.25,
                        affiliations=list(rng.choice(orgs)),
                        corresponding=rng.choice([None, False, True]),
                    )
                )
            if rng.random() < 0.3:
                authors.extend(random_person() for _ in range(rng.randint(1, 5)))
            if rng.random() < 0.5:
                rng.shuffle(authors)
            if not authors:
                authors = [random_person()]
        records.append(
            make_record(source, f"{source}-{seed}", same=[DOI], authors=authors)
        )

    _assert_equivalent(records)


def test_text_key_calls_bounded_linearly_at_a200_s4(
    make_record, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression guard: author matching must invoke text_key at most 2 * S * A times."""
    num_authors = 200
    sources = ("crossref", "openalex", "datacite", "pubmed")
    base_authors = [
        PersonRef(
            name=f"Wei{i} Zhang" if i % 10 == 0 else f"Given{i} Author{i}",
            given=f"Wei{i}" if i % 10 == 0 else f"Given{i}",
            family="Zhang" if i % 10 == 0 else f"Author{i}",
        )
        for i in range(num_authors)
    ]
    records = [
        make_record(
            source,
            f"{source}-200",
            same=[DOI],
            authors=[
                PersonRef(
                    name=p.name,
                    given=p.given,
                    family=p.family,
                    orcid=f"0000-0001-{i:04d}-0000" if source == "openalex" else None,
                )
                for i, p in enumerate(base_authors)
            ],
        )
        for source in sources
    ]

    orig_text_key = work_mod.text_key
    calls = 0

    def counting_text_key(raw: str | None) -> str:
        nonlocal calls
        calls += 1
        return orig_text_key(raw)

    monkeypatch.setattr(work_mod, "text_key", counting_text_key)
    authors, prov = fuse_authors(records, FusionPolicy(), "authors")
    assert authors is not None
    assert prov is not None
    assert len(authors) == num_authors
    assert calls <= 2 * len(sources) * num_authors
