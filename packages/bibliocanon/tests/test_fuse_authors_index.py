"""Author matching in ``fuse_authors`` keys each author once, not once per pair."""

from __future__ import annotations

import pytest

from bibliocanon import FusionPolicy, PersonRef, work as work_mod
from bibliocanon.work import fuse_authors

DOI = "doi:10.1000/author-index-test"


def test_text_key_calls_grow_linearly_with_authors(
    make_record, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = ("crossref", "openalex", "datacite")
    authors = [
        PersonRef(name=f"G{i} Author{i}", given=f"G{i}", family=f"Author{i}")
        for i in range(100)
    ]
    records = [
        make_record(source, source, same=[DOI], authors=authors) for source in sources
    ]
    original = work_mod.text_key
    calls = 0

    def counting(raw: str | None) -> str:
        nonlocal calls
        calls += 1
        return original(raw)

    monkeypatch.setattr(work_mod, "text_key", counting)
    fused, _ = fuse_authors(records, FusionPolicy(), "authors")

    assert fused is not None and len(fused) == len(authors)
    assert 0 < calls <= 2 * len(sources) * len(authors)
