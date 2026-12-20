"""Offline TruthFinder-style per-field source trust report (BC-78).

Computes per-field trustworthiness scores from pairwise :class:`Agreement`
counts so curators can review proposed ``DEFAULT_FIELD_ORDER`` updates by
hand. Runtime fusion remains strictly rule-based.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from .discrepancies import Agreement
from .model import EntityKind


class SourceTrustScore(BaseModel):
    """Estimated trustworthiness of one source for one field of one kind."""

    model_config = ConfigDict(frozen=True)

    kind: EntityKind
    field: str
    source: str
    trust: float
    comparisons: int
    weighted_agreement: float


class TrustReport(BaseModel):
    """Per-field trust rankings derived from pairwise agreement counts."""

    model_config = ConfigDict(frozen=True)

    scores: list[SourceTrustScore]
    suggested_orders: dict[str, list[str]]
    iterations: int


def compute_trust_report(
    agreements: Iterable[Agreement],
    *,
    prior: float = 0.8,
    damping: float = 0.85,
    max_iter: int = 50,
    tol: float = 1e-6,
) -> TrustReport:
    """Estimate per-field source trust iteratively from pairwise agreements.

    Uses a damped TruthFinder-style fixed-point update where each source's
    trust for ``(kind, field)`` converges toward the trust-weighted agreement
    rate against its peers. Ties break lexicographically by source name.
    """
    by_field: dict[tuple[EntityKind, str], list[Agreement]] = defaultdict(list)
    for row in agreements:
        if row.compared > 0 and row.left != row.right:
            by_field[(row.kind, row.field)].append(row)

    all_scores: list[SourceTrustScore] = []
    suggested_orders: dict[str, list[str]] = {}
    max_steps = 0

    for (kind, field), rows in sorted(by_field.items()):
        sources = sorted({s for row in rows for s in (row.left, row.right)})
        comparisons: dict[str, int] = dict.fromkeys(sources, 0)
        for row in rows:
            comparisons[row.left] += row.compared
            comparisons[row.right] += row.compared

        trust: dict[str, float] = dict.fromkeys(sources, prior)
        steps = 0
        for step in range(1, max_iter + 1):
            steps = step
            numerator: dict[str, float] = dict.fromkeys(sources, 0.0)
            denominator: dict[str, float] = dict.fromkeys(sources, 0.0)
            for row in rows:
                rate = (row.agreed + 0.5 * row.minor) / row.compared
                w_left = row.compared * trust[row.right]
                w_right = row.compared * trust[row.left]
                numerator[row.left] += w_left * rate
                denominator[row.left] += w_left
                numerator[row.right] += w_right * rate
                denominator[row.right] += w_right
            delta = 0.0
            updated: dict[str, float] = {}
            for src in sources:
                weighted = (
                    numerator[src] / denominator[src] if denominator[src] else prior
                )
                new_val = (1.0 - damping) * prior + damping * weighted
                new_val = max(0.0, min(1.0, new_val))
                delta = max(delta, abs(new_val - trust[src]))
                updated[src] = new_val
            trust = updated
            if delta < tol:
                break
        max_steps = max(max_steps, steps)

        field_scores: list[SourceTrustScore] = []
        for src in sources:
            num = 0.0
            den = 0.0
            for row in rows:
                rate = (row.agreed + 0.5 * row.minor) / row.compared
                if row.left == src:
                    num += row.compared * trust[row.right] * rate
                    den += row.compared * trust[row.right]
                elif row.right == src:
                    num += row.compared * trust[row.left] * rate
                    den += row.compared * trust[row.left]
            field_scores.append(
                SourceTrustScore(
                    kind=kind,
                    field=field,
                    source=src,
                    trust=round(trust[src], 4),
                    comparisons=comparisons[src],
                    weighted_agreement=round(num / den, 4) if den else 0.0,
                )
            )
        field_scores.sort(
            key=lambda item: (-item.trust, -item.comparisons, item.source)
        )
        all_scores.extend(field_scores)
        suggested_orders[f"{kind}.{field}"] = [item.source for item in field_scores]

    return TrustReport(
        scores=all_scores,
        suggested_orders=suggested_orders,
        iterations=max_steps,
    )


def format_trust_report(report: TrustReport) -> str:
    """Render a :class:`TrustReport` as Markdown for curator review."""
    lines = [
        "# Per-field source trust report (advisory)",
        "",
        "Curators must review and approve any `DEFAULT_FIELD_ORDER` changes manually.",
        "",
        "| Field | Source | Trust | Weighted agreement | Comparisons |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    lines.extend(
        f"| `{item.kind}.{item.field}` | `{item.source}` | "
        f"{item.trust:.4f} | {item.weighted_agreement:.4f} | {item.comparisons} |"
        for item in report.scores
    )
    if report.suggested_orders:
        lines.extend(["", "## Suggested order (for manual review)", ""])
        for key, order in sorted(report.suggested_orders.items()):
            lines.append(f"- `{key}`: {', '.join(f'`{s}`' for s in order)}")
    return "\n".join(lines) + "\n"


__all__ = [
    "SourceTrustScore",
    "TrustReport",
    "compute_trust_report",
    "format_trust_report",
]
