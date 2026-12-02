// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import { silentApi } from "$lib/api/client";
import {
  emptySearchFilters,
  parseSearchFilters,
  searchFilterRequestParams,
} from "$lib/searchPageFilters";
import { predicateFilters, selectionQuery } from "$lib/testResultsPredicate";
import {
  executionIds,
  type BulkTarget,
  type TestResultMutationFilters,
} from "$lib/testResultsBulk";

export type RerunOperation = "create" | "delete";

/** The server's bulk gate counts deduplicated execution IDs, not result IDs. */
export function rerunIsBulk(target: BulkTarget): boolean {
  if (target.kind === "query") return true;
  const ids = executionIds(target);
  return !ids.ok || ids.value.length > 1;
}

/** Count-only GET codec, deliberately separate from page pagination (limit>=1).
 * Mutation metadata is raw JSON; GET requires repeated UTF-8 Base64 pairs. */
export function rerunCountParams(
  filters: TestResultMutationFilters,
): URLSearchParams {
  const params = searchFilterRequestParams(asSearchFilters(filters));
  params.set("limit", "0");
  return params;
}

function asSearchFilters(filters: TestResultMutationFilters) {
  return predicateFilters({
    ...emptySearchFilters(),
    ...filters,
    execution_metadata: Object.entries(filters.execution_metadata ?? {}).map(
      ([category, values]) => ({ category, values: [...values] }),
    ),
  });
}

/** Opt-in local Search destination and effective operation filters only. Search
 * parses list commas/whitespace, unlike mutation JSON: never offer a link that
 * would silently split, trim or drop a constraint. Keep the count GET's shared
 * metadata codec, but not its count-only pagination. */
export function rerunSearchUrl(
  filters: TestResultMutationFilters,
  destination: string,
): string | null {
  if (!/^\/(?!\/)[^?#\\\s]*$/.test(destination)) return null;
  try {
    const typed = asSearchFilters(filters);
    const params = searchFilterRequestParams(typed);
    const parsed = selectionQuery(parseSearchFilters(params));
    // Both sides use the strict typed predicate normalizer, not a serialized
    // comparison (which could hide a lossy UTF-8 metadata round trip).
    if (
      !parsed ||
      parsed.key !== selectionQuery({ filters: typed, problems: [] })?.key
    )
      return null;
    return `${destination}?${params}`;
  } catch {
    return null;
  }
}

export async function previewRerunCount(
  filters: TestResultMutationFilters,
  signal: AbortSignal,
): Promise<number> {
  const body = await silentApi<{ count: number }>(
    `test-results?${rerunCountParams(filters)}`,
    { signal },
  );
  if (!body || !Number.isSafeInteger(body.count) || body.count < 0)
    throw new Error(
      "The server returned an invalid result count. Start a new preview.",
    );
  return body.count;
}
