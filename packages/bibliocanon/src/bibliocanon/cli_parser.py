"""An argparse parser that answers a mistyped flag with the closest known flag.

    $ bibliocanon-qa trust-report agreements.json --fromat json
    usage: bibliocanon-qa [-h] {trust-report,benchmark,dedup-candidates} ...
    bibliocanon-qa: error: unrecognized arguments: --fromat json
      --fromat: did you mean --format?

Stock argparse only says that the argument is unrecognized. The suggestion
is drawn from the long options of the parsers that took part in the parse:
the top-level one and, for a subcommand, the subcommand's parser. A
suggestion never names a flag of a sibling subcommand, which that parser
would reject in turn. A mistyped subcommand or choice value gets the same
treatment, so ``trust-repot`` gets ``did you mean trust-report?``.

Ported from the ``_cli.py`` module of fetchpdf (MIT License, Copyright
2026 Dan Elton).
"""

from __future__ import annotations

import argparse
import difflib
import re
from collections.abc import Iterable, Sequence
from typing import NoReturn

_SIMILARITY_FLOOR = 0.6
"""Similarity ratio at which a long option counts as a typo of the token."""
_LONG_OPTION_LENGTH = 3
"""Characters a flag needs to be a long option: two dashes and a name."""
_SHARED_WORD_LENGTH = 4
"""Letters a word needs to count as shared between a token and an option."""


__all__ = ["ArgumentParser", "suggest"]

# The parsers whose parse_known_args ran during the current parse_args call,
# in order: the top-level parser, then each subcommand parser it dispatched
# to. Module-level because a subparser has no link back to its parent; each
# CLI parses once per process, on one thread.
_active: list[ArgumentParser] = []


def _normalize(token: str) -> str:
    """Return ``--fetch-everything`` for ``--Fetch_Everything=yes`` and ``-fetch-everything``."""
    flag = token.split("=", 1)[0].lower().replace("_", "-")
    if not flag.startswith("--") and len(flag) >= _LONG_OPTION_LENGTH:
        flag = "-" + flag  # a long name typed with one dash
    return flag


def suggest(token: str, options: Iterable[str], n: int = 3) -> list[str]:
    """Return up to ``n`` long options close to ``token``, best first.

    String similarity comes first (typos, transpositions, a swapped verb such
    as ``--pull-`` against ``--fetch-``). Failing that, options that share a
    whole word with the token, so ``--everything`` still finds
    ``--fetch-everything``.
    """
    flag = _normalize(token)
    longs = [o for o in dict.fromkeys(options) if o.startswith("--")]
    ratios = sorted(
        ((difflib.SequenceMatcher(None, flag, o).ratio(), o) for o in longs),
        reverse=True,
    )
    if ratios and ratios[0][0] >= _SIMILARITY_FLOOR:
        # Only the near-best: a clear typo of one flag must not drag in
        # whatever else happens to share its prefix.
        best = ratios[0][0]
        return [o for r, o in ratios[:n] if r >= max(_SIMILARITY_FLOOR, best - 0.1)]
    words = {w for w in flag.strip("-").split("-") if len(w) >= _SHARED_WORD_LENGTH}
    if not words:
        return []
    scored = []
    for opt in longs:
        shared = len(words & set(opt[2:].split("-")))
        if shared:
            scored.append(
                (-shared, difflib.SequenceMatcher(None, flag, opt).ratio() * -1, opt)
            )
    return [opt for *_, opt in sorted(scored)[:n]]


def _or_list(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


class ArgumentParser(argparse.ArgumentParser):
    """argparse.ArgumentParser plus did-you-mean hints for unknown flags."""

    def parse_known_args(
        self,
        args: Iterable[str] | None = None,
        namespace: argparse.Namespace | None = None,
    ) -> tuple[argparse.Namespace, list[str]]:
        _active.append(self)
        if namespace is None:
            namespace = argparse.Namespace()
        return super().parse_known_args(args, namespace)

    def parse_args(
        self,
        args: Iterable[str] | None = None,
        namespace: argparse.Namespace | None = None,
    ) -> argparse.Namespace:
        _active.clear()
        parsed, extras = self.parse_known_args(args, namespace)
        if extras:
            self.error(self._unrecognized_message(extras))
        return parsed

    def _scope(self) -> list[ArgumentParser]:
        return list(_active) or [self]

    def _unrecognized_message(self, extras: Sequence[str]) -> str:
        lines = ["unrecognized arguments: " + " ".join(extras)]
        actions = {}  # option string -> action, to show one name per action
        for parser in self._scope():
            for opt, action in parser._option_string_actions.items():
                actions.setdefault(opt, action)
        for token in extras:
            if (
                not token.startswith("-")
                or len(token) < _LONG_OPTION_LENGTH
                or _looks_numeric(token)
            ):
                continue
            seen, picks = set(), []
            for opt in suggest(token, actions):
                if (
                    id(actions[opt]) not in seen
                ):  # --pull-everything = --fetch-everything
                    seen.add(id(actions[opt]))
                    picks.append(opt)
            if picks:
                lines.append(f"  {token}: did you mean {_or_list(picks)}?")
        return "\n".join(lines)

    def error(self, message: str) -> NoReturn:
        # Python 3.14+ can already suggest choices itself (suggest_on_error).
        match = re.search(r"invalid choice: '([^']*)'", message)
        if match and "maybe you meant" not in message:
            choices = [
                str(c)
                for p in self._scope()
                for a in p._actions
                if a.choices
                for c in a.choices
            ]
            picks = difflib.get_close_matches(match.group(1), choices, n=3, cutoff=0.6)
            if picks:
                message += f"\n  did you mean {_or_list(picks)}?"
        super().error(message)


def _looks_numeric(token: str) -> bool:
    try:
        float(token)
    except ValueError:
        return False
    return True
