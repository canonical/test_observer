// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import {
  SEARCH_FILTER_KEYS,
  SEARCH_FILTER_LIST_KEYS,
  emptySearchFilters,
  validateSearchFilters,
  validateMetadataPart,
  type SearchFilters,
} from "$lib/searchPageFilters";

export type Frozen<T> = T extends object
  ? { readonly [K in keyof T]: Frozen<T[K]> }
  : T;

/** Only JSON-shaped values, never Set/Map (Object.freeze does not protect them). */
export function freezeValue<T>(value: T): Frozen<T> {
  if (value !== null && typeof value === "object") {
    for (const child of Object.values(value)) freezeValue(child);
    Object.freeze(value);
  }
  return value as Frozen<T>;
}

export function positiveId(id: unknown): id is number {
  return (
    typeof id === "number" &&
    Number.isSafeInteger(id) &&
    id > 0 &&
    id <= 2_147_483_647
  );
}

/** Validate typed data directly, not via GET serialization/URL parsing. Unknown
 * constraints must block instead of being silently lost by a clone. */
export function predicateFilters(input: unknown): SearchFilters {
  if (
    !input ||
    typeof input !== "object" ||
    Array.isArray(input) ||
    Object.keys(input).some(
      (key) => !SEARCH_FILTER_KEYS.includes(key as keyof SearchFilters),
    )
  )
    throw new Error(
      "Unknown search constraint. Correct the applied query first.",
    );
  const copy = emptySearchFilters();
  const candidate = input as Record<string, unknown>;
  for (const key of SEARCH_FILTER_KEYS) {
    const value = candidate[key];
    const kind =
      key === "from_date" || key === "until_date"
        ? "instant"
        : key === "issues" || key === "reviewer_ids"
          ? "ids"
          : key === "execution_metadata"
            ? "metadata"
            : (SEARCH_FILTER_LIST_KEYS as readonly string[]).includes(key)
              ? "list"
              : "boolean";
    switch (kind) {
      case "boolean":
        if (value !== null && typeof value !== "boolean")
          throw new Error(`Invalid ${key}.`);
        Object.assign(copy, { [key]: value });
        break;
      case "instant":
        if (value !== null && typeof value !== "string")
          throw new Error(`Invalid ${key}.`);
        Object.assign(copy, {
          [key]: value,
        });
        break;
      case "ids":
        if (value === "any" || value === "none") {
          Object.assign(copy, { [key]: value });
        } else {
          if (
            !Array.isArray(value) ||
            ![...(value as unknown[])].every(positiveId)
          )
            throw new Error(`Invalid ${key}: use positive safe integer IDs.`);
          Object.assign(copy, { [key]: [...new Set(value)] });
        }
        break;
      case "list":
        if (
          !Array.isArray(value) ||
          ![...(value as unknown[])].every(
            (item: unknown) =>
              typeof item === "string" &&
              (key === "artefact_stages" || item.length > 0),
          )
        )
          throw new Error(`Invalid ${key}.`);
        if (
          key === "test_result_statuses" &&
          value.some(
            (item: string) => !["PASSED", "FAILED", "SKIPPED"].includes(item),
          )
        )
          throw new Error("Invalid test result status.");
        Object.assign(copy, { [key]: [...new Set(value)] });
        break;
      case "metadata": {
        if (!Array.isArray(value)) throw new Error("Invalid metadata.");
        const categories = new Map<string, Set<string>>();
        for (const item of value as unknown[]) {
          if (!item || typeof item !== "object")
            throw new Error("Invalid metadata condition.");
          const condition = item as Record<string, unknown>;
          if (
            typeof condition.category !== "string" ||
            Object.keys(condition).some(
              (key) => key !== "category" && key !== "values",
            ) ||
            !Array.isArray(condition.values) ||
            !condition.values.length
          )
            throw new Error("Invalid metadata condition.");
          validateMetadataPart(condition.category);
          const values =
            categories.get(condition.category) ?? new Set<string>();
          for (const item of condition.values as unknown[]) {
            if (typeof item !== "string")
              throw new Error("Invalid metadata value.");
            validateMetadataPart(item);
            values.add(item);
          }
          categories.set(condition.category, values);
        }
        copy.execution_metadata = [...categories].map(([category, values]) => ({
          category,
          values: [...values],
        }));
        break;
      }
    }
  }
  const problems = validateSearchFilters(copy);
  if (problems.length) throw new Error(problems.join(" "));
  return copy;
}

export interface AppliedPredicate {
  filters: Frozen<SearchFilters>;
  problems: readonly string[];
}
