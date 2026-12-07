// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import { SEARCH_FILTER_KEYS, type SearchFilters } from "$lib/searchPageFilters";
import {
  freezeValue,
  predicateFilters,
  type AppliedPredicate,
  type Frozen,
} from "$lib/testResultsPredicate";

export type Capability<T> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly reason: string };
const blocked = (reason: string): Capability<never> => ({ ok: false, reason });
const allowed = <T>(value: T): Capability<Frozen<T>> => ({
  ok: true,
  value: freezeValue(value),
});

/** Separate POST JSON contract: deliberately not the GET/Base64 wire codec or
 * the broader generated schema with pagination and the deprecated alias. */
export type TestResultMutationFilters = {
  readonly [K in Exclude<keyof SearchFilters, "execution_metadata">]?: Frozen<
    NonNullable<SearchFilters[K]>
  >;
} & {
  readonly execution_metadata?: Readonly<Record<string, readonly string[]>>;
};

export function mutationFilters(
  input: Frozen<SearchFilters>,
): TestResultMutationFilters {
  const filters = predicateFilters(input);
  const entries = SEARCH_FILTER_KEYS.flatMap((key): [string, unknown][] => {
    if (key === "execution_metadata") {
      return filters.execution_metadata.length
        ? [
            [
              key,
              Object.fromEntries(
                filters.execution_metadata.map(({ category, values }) => [
                  category,
                  [...values],
                ]),
              ),
            ],
          ]
        : [];
    }
    const value = filters[key];
    if (value === null || (Array.isArray(value) && !value.length)) return [];
    return [[key, Array.isArray(value) ? [...value] : value]];
  });
  return freezeValue(Object.fromEntries(entries));
}

export interface BulkReadiness {
  readonly available: boolean;
  readonly loading: boolean;
  readonly moving: boolean;
  readonly accessError: boolean;
  readonly unapplied: boolean;
  readonly mutating: boolean;
}

function readyReason(state: BulkReadiness): string | null {
  if (state.unapplied)
    return "Apply or discard draft changes with Search before using bulk actions.";
  if (state.loading || state.moving)
    return "Wait for the current search page to finish loading or moving.";
  if (state.accessError || !state.available)
    return "Load an accessible, successful current search response first.";
  if (state.mutating) return "Wait for the current operation to finish.";
  return null;
}

export interface AttachmentRuleFilters {
  readonly families?: readonly string[];
  readonly artefacts?: readonly string[];
  readonly artefact_versions?: readonly string[];
  readonly artefact_stages?: readonly string[];
  readonly artefact_tracks?: readonly string[];
  readonly environment_names?: readonly string[];
  readonly test_plans?: readonly string[];
  readonly test_case_names?: readonly string[];
  readonly template_ids?: readonly string[];
  readonly test_result_statuses?: readonly string[];
  readonly execution_metadata?: Readonly<Record<string, readonly string[]>>;
}
const RULE_FIELDS = [
  "families",
  "artefacts",
  "artefact_versions",
  "artefact_stages",
  "artefact_tracks",
  "environments",
  "test_plans",
  "test_cases",
  "template_ids",
  "test_result_statuses",
  "execution_metadata",
];

/** Query-level only. Persistent FUTURE conditions, not an attachment of the
 * current results. Pagination/view are absent; selection is not an argument. */
export function attachmentRuleFilters(
  applied: AppliedPredicate,
  state: BulkReadiness,
): Capability<AttachmentRuleFilters> {
  const reason = readyReason(state);
  if (reason) return blocked(reason);
  if (applied.problems.length)
    return blocked("Apply a valid, nonempty query before creating a rule.");
  let filters: TestResultMutationFilters;
  try {
    filters = mutationFilters(applied.filters);
  } catch {
    return blocked("Apply a valid, nonempty query before creating a rule.");
  }
  if (!Object.keys(filters).length)
    return blocked("Apply a valid, nonempty query before creating a rule.");
  const unsupported = Object.keys(filters).filter(
    (key) => !RULE_FIELDS.includes(key),
  );
  if (unsupported.length)
    return blocked(
      `Attachment rules cannot represent: ${unsupported.join(", ")}. Remove those conditions and apply Search first.`,
    );
  if (!Object.keys(filters).some((key) => key !== "test_result_statuses"))
    return blocked(
      "Attachment rules require at least one non-status condition.",
    );
  return allowed(
    Object.fromEntries(
      Object.entries(filters).map(([key, value]) => [
        key === "environments"
          ? "environment_names"
          : key === "test_cases"
            ? "test_case_names"
            : key,
        value,
      ]),
    ) as AttachmentRuleFilters,
  );
}
