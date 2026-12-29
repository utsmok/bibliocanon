"""The did-you-mean parser behind the two command lines."""

from __future__ import annotations

import pytest

from bibliocanon.cli_parser import suggest
from bibliocanon.qa_cli import build_parser


def _stderr_of(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(argv)
    assert raised.value.code == 2
    return capsys.readouterr().err


def test_a_correct_command_line_parses() -> None:
    args = build_parser().parse_args(["trust-report", "a.json", "--format", "json"])
    assert (args.command, args.format) == ("trust-report", "json")


def test_mistyped_flag_names_the_closest_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    err = _stderr_of(["trust-report", "a.json", "--fromat", "json"], capsys)
    assert "unrecognized arguments: --fromat json" in err
    assert "  --fromat: did you mean --format?" in err


def test_mistyped_subcommand_names_the_closest_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    err = _stderr_of(["trust-repot", "a.json"], capsys)
    assert "invalid choice: 'trust-repot'" in err
    assert "  did you mean trust-report?" in err


def test_no_flag_of_a_sibling_subcommand_is_suggested(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # --format belongs to trust-report, which the benchmark parser cannot take.
    err = _stderr_of(["benchmark", "--pairs", "p.jsonl", "--formt", "json"], capsys)
    assert "unrecognized arguments: --formt json" in err
    assert "did you mean" not in err


def test_suggest_reads_case_underscores_and_one_dash_as_the_same_flag() -> None:
    options = ["--fetch-everything", "--pull"]
    assert suggest("--Fetch_Everything=yes", options) == ["--fetch-everything"]
    assert suggest("-fetch_everything", options) == ["--fetch-everything"]
    # A word shared with one option finds it when similarity does not.
    assert suggest("--everything", options) == ["--fetch-everything"]
