// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0
import { familyDetailRoute } from "$lib/families";
import type { FamilyResponse } from "$lib/types/openapi";

export const PAGE_SIZE = 50;

export function auditPath(id: number, review: number | undefined): string {
  return review === undefined
    ? `artefacts/${id}`
    : `environment-reviews/${review}`;
}

export function changelogPath(
  family: FamilyResponse,
  id: number,
  review: number | undefined,
): string {
  const artefact = familyDetailRoute(family, id);
  return review === undefined
    ? `${artefact}/changelog`
    : `${artefact}/environments/${review}/changelog`;
}

export function snapshotValue(value: unknown): string {
  if (typeof value === "string") return value;
  // JSON.stringify returns undefined for undefined, functions and symbols.
  const json = JSON.stringify(value) as string | undefined;
  return json ?? String(value);
}

export function pageOffset(value: string | null): number {
  if (!value || !/^[1-9]\d*$/.test(value)) return 0;
  const page = Number(value);
  const offset = (page - 1) * PAGE_SIZE;
  return Number.isSafeInteger(offset) ? offset : 0;
}

export function operationLabel(operation: string): string {
  return (
    ({ I: "Created", U: "Updated", D: "Deleted" } as Record<string, string>)[
      operation
    ] ?? operation
  );
}

export function pageHref(url: string, page: number): string {
  const next = new URL(url);
  if (page <= 1) next.searchParams.delete("page");
  else next.searchParams.set("page", String(page));
  return `${next.pathname}${next.search}${next.hash}`;
}
