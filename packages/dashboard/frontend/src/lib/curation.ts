/**
 * Pure helpers for the curation features: dismissal labels and scope, the
 * cardinality warning sentences, and grouping for the what-if preview.
 * Pages stay thin; everything testable lives here.
 */

import type {
  CardinalityWarningView,
  DiscrepancyRow,
  DismissReason,
  FusionChangeView,
} from "../api/types";
import { sourceInfo } from "./sources";

/** The four dismiss reasons in the words a curator reads in the form. */
export const DISMISS_REASON_LABELS: Record<DismissReason, string> = {
  source_error: "Source error",
  known_difference: "Known difference",
  not_relevant: "Not relevant",
  fixed_upstream: "Fixed upstream",
};

/**
 * The sources whose disagreement a row's dismissal covers: the chosen
 * sources plus the dissenting ones, sorted. Empty only when neither side
 * has a source, which the API stores as "any sources".
 */
export function disagreementSources(row: DiscrepancyRow): string[] {
  return [...new Set([...row.chosen, ...row.dissent])].sort();
}

/**
 * The entity page sentence for one cardinality warning: how many records a
 * source returned and what fusion did with them.
 */
export function cardinalitySentence(warning: CardinalityWarningView, kind: string): string {
  const title = sourceInfo(warning.source).title;
  const outcome = warning.merged ? "Their values were merged." : "Only the first was used.";
  return `${title} returned ${warning.count} records for this ${kind}. ${outcome}`;
}

/** How many records of a source fusion did not use, in the comparison text. */
export function unusedRecordsText(warning: CardinalityWarningView): string {
  const unused = warning.count - 1;
  return `${unused} more record${unused === 1 ? "" : "s"} not used`;
}

/** Group what-if changes by entity, in first-appearance order. */
export function groupChanges(
  changes: FusionChangeView[],
): { canonical_id: string; changes: FusionChangeView[] }[] {
  const groups = new Map<string, FusionChangeView[]>();
  for (const change of changes) {
    const existing = groups.get(change.canonical_id);
    if (existing === undefined) groups.set(change.canonical_id, [change]);
    else existing.push(change);
  }
  return [...groups].map(([canonical_id, grouped]) => ({ canonical_id, changes: grouped }));
}
