// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import type { SvGridViewState } from "@svgrid/grid";
import type { createUserResizeViewHost } from "./gridViewUrl";

interface ColumnGrid {
  getColumns(): readonly { id: string; visible: boolean }[];
  setColumnVisible(id: string, visible: boolean): void;
}

interface ColumnPreferences {
  columnWidths: Record<string, number>;
  hiddenColumns: string[];
  shownColumns: string[];
}

type WidthHost = ReturnType<typeof createUserResizeViewHost>["host"];

export function gridColumnPreferences(scope: { family: string } | "search") {
  const key = `test-observer:column-preferences:v1:${scope === "search" ? "search" : `family:${scope.family}`}`;
  let fallback: ColumnPreferences = {
    columnWidths: {},
    hiddenColumns: [],
    shownColumns: [],
  };
  let memoryOnly = false;

  function read(): ColumnPreferences {
    if (memoryOnly) return fallback;
    try {
      const raw = localStorage.getItem(key);
      if (raw !== null) {
        const parsed: unknown = JSON.parse(raw);
        if (
          typeof parsed === "object" &&
          parsed !== null &&
          !Array.isArray(parsed)
        ) {
          const { columnWidths, hiddenColumns, shownColumns } =
            parsed as Record<string, unknown>;
          return {
            columnWidths: validWidths(columnWidths),
            hiddenColumns: validIds(hiddenColumns),
            shownColumns: validIds(shownColumns),
          };
        }
      }
    } catch {
      // Storage may be unavailable or contain invalid JSON.
    }
    return fallback;
  }

  function restore(
    grid: ColumnGrid,
    widthHost: WidthHost,
    hiddenByDefault: readonly string[],
  ) {
    const saved = read();
    const columns = grid.getColumns();
    widthHost.setState({
      columnWidths: Object.fromEntries(
        columns.flatMap(({ id }) =>
          Object.hasOwn(saved.columnWidths, id)
            ? [[id, saved.columnWidths[id]]]
            : [],
        ),
      ),
    });
    applyColumnVisibility(grid, hiddenByDefault, saved);
  }

  // Start after applying the shared URL so simply opening a link is not an edit.
  function track(
    grid: ColumnGrid,
    widthHost: WidthHost,
    hiddenByDefault: readonly string[],
  ) {
    const defaults = new Set(hiddenByDefault);
    const widths = () => validWidths(widthHost.getState().columnWidths);
    const visibility = () =>
      new Map(grid.getColumns().map(({ id, visible }) => [id, visible]));
    let previousWidths = widths();
    let previousVisibility = visibility();

    function flush() {
      const nextWidths = widths();
      const nextVisibility = visibility();
      const widthsChanged = [
        ...new Set([
          ...Object.keys(previousWidths),
          ...Object.keys(nextWidths),
        ]),
      ].filter((id) => previousWidths[id] !== nextWidths[id]);
      const visibilityChanged = [...nextVisibility].filter(
        ([id, visible]) => previousVisibility.get(id) !== visible,
      );
      previousWidths = nextWidths;
      previousVisibility = nextVisibility;
      if (!widthsChanged.length && !visibilityChanged.length) return;

      // Save only edits from this tab, not unchanged values from an older tab
      // or untouched visibility supplied by a shared link.
      const saved = read();
      const columnWidths = new Map(Object.entries(saved.columnWidths));
      const hiddenColumns = new Set(saved.hiddenColumns);
      const shownColumns = new Set(saved.shownColumns);
      for (const id of widthsChanged) {
        if (Object.hasOwn(nextWidths, id)) columnWidths.set(id, nextWidths[id]);
        else columnWidths.delete(id);
      }
      for (const [id, visible] of visibilityChanged) {
        hiddenColumns.delete(id);
        shownColumns.delete(id);
        if (visible && defaults.has(id)) shownColumns.add(id);
        if (!visible && !defaults.has(id)) hiddenColumns.add(id);
      }
      fallback = {
        columnWidths: Object.fromEntries(columnWidths),
        hiddenColumns: [...hiddenColumns],
        shownColumns: [...shownColumns],
      };
      try {
        localStorage.setItem(key, JSON.stringify(fallback));
      } catch {
        // Continue working in memory if persistence is unavailable.
        memoryOnly = true;
      }
    }

    const timer = setInterval(flush, 800);
    return {
      flush,
      stop() {
        clearInterval(timer);
        flush();
      },
    };
  }

  return { restore, track };
}

export function applyColumnVisibility(
  grid: ColumnGrid,
  hiddenByDefault: readonly string[],
  {
    hiddenColumns = [],
    shownColumns = [],
  }: { hiddenColumns?: string[]; shownColumns?: string[] },
) {
  const hidden = new Set([...hiddenByDefault, ...hiddenColumns]);
  for (const id of shownColumns) hidden.delete(id);
  // SvGrid setState adds declared-hidden columns back even when explicitly shown.
  for (const { id, visible } of grid.getColumns()) {
    if (visible === hidden.has(id)) grid.setColumnVisible(id, !visible);
  }
}

function validIds(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((id): id is string => typeof id === "string")
    : [];
}

function validWidths(
  value: unknown,
): NonNullable<SvGridViewState["columnWidths"]> {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    return {};
  return Object.fromEntries(
    Object.entries(value).filter(
      ([, width]) =>
        typeof width === "number" && Number.isFinite(width) && width > 0,
    ),
  );
}
