"""The ``bibliocanon`` command line: a mistyped flag names the closest known one."""

import pytest

from bibliofabric_dashboard.cli import main


def test_mistyped_flag_names_the_closest_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["dashboard", "--prot", "8765"])
    assert raised.value.code == 2
    err = capsys.readouterr().err
    assert "unrecognized arguments: --prot 8765" in err
    assert "  --prot: did you mean --port?" in err
