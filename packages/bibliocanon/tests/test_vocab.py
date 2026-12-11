"""Text cleaning and name splitting, against captured adapter inputs."""

import pytest

from bibliocanon.vocab import clean_text, split_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "&lt;jats:p&gt;Hello&lt;/jats:p&gt; world",
            "Hello world",
        ),
        # Entities are unescaped before the tags go, so an escaped JATS
        # abstract strips the same as a raw one.
        (
            "<jats:title>Abstract</jats:title><jats:p>Aim. &amp; scope.</jats:p>",
            "Aim. & scope.",
        ),
        ("plain text", "plain text"),
        ("  spaced   out  ", "spaced out"),
    ],
)
def test_clean_text_strips_escaped_markup(raw: str, expected: str) -> None:
    assert clean_text(raw) == expected


@pytest.mark.parametrize(
    ("full", "given", "family"),
    [
        ("Jan van der Berg", "Jan", "van der Berg"),
        ("Kees Jan ten Houten", "Kees Jan", "ten Houten"),
        ("Ahmed Ben Bella", "Ahmed", "Ben Bella"),
        ("Ben van Lier", "Ben", "van Lier"),
        ("Jan Berg", "Jan", "Berg"),
        ("Berg", None, "Berg"),
    ],
)
def test_split_name_peels_every_particle(
    full: str, given: str | None, family: str | None
) -> None:
    assert split_name(full) == (given, family)
