<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import { Chip } from "@canonical/svelte-ds-app-launchpad";
  import type { SearchFilters } from "$lib/searchPageFilters";

  type FilterKey = keyof SearchFilters;

  let {
    filters,
    familyLabel,
    onselect,
  }: {
    filters: SearchFilters;
    familyLabel: (value: string) => string;
    onselect: (key: FilterKey, trigger: HTMLButtonElement) => void;
  } = $props();

  // Match the drawer's top-to-bottom order, including both Created bounds.
  const filterGroups: { key: FilterKey; label: string }[] = [
    { key: "from_date", label: "Created — From" },
    { key: "until_date", label: "Created — Until" },
    { key: "families", label: "Family" },
    { key: "artefacts", label: "Artefact" },
    { key: "artefact_stages", label: "Stage" },
    { key: "artefact_is_archived", label: "Archived" },
    { key: "test_cases", label: "Test Case" },
    { key: "test_execution_statuses", label: "Execution Status" },
    { key: "rerun_is_requested", label: "Rerun Requested" },
    { key: "execution_is_latest", label: "Latest Execution" },
    { key: "test_result_statuses", label: "Result status" },
    { key: "artefact_tracks", label: "Track" },
    { key: "artefact_versions", label: "Version" },
    { key: "environments", label: "Environment" },
    { key: "test_plans", label: "Test Plan" },
    { key: "template_ids", label: "Template ID" },
    { key: "issues", label: "Issues" },
    { key: "reviewer_ids", label: "Reviewers" },
    { key: "execution_metadata", label: "Execution metadata" },
  ];

  function valuesFor(key: FilterKey): string[] {
    switch (key) {
      case "from_date":
      case "until_date": {
        const value = filters[key];
        return value === null ? [] : [value];
      }
      case "families":
        return filters.families.map(familyLabel);
      case "test_result_statuses":
      case "artefacts":
      case "artefact_versions":
      case "artefact_tracks":
      case "environments":
      case "test_cases":
      case "test_plans":
      case "template_ids":
        return filters[key];
      case "artefact_stages":
        return filters.artefact_stages.map((value) =>
          value === "" ? "(none)" : value,
        );
      case "test_execution_statuses":
        return filters.test_execution_statuses.map((value) =>
          value.replaceAll("_", " "),
        );
      case "artefact_is_archived":
        return filters.artefact_is_archived === null
          ? []
          : [filters.artefact_is_archived ? "Yes" : "No"];
      case "rerun_is_requested":
        return filters.rerun_is_requested === null
          ? []
          : [filters.rerun_is_requested ? "Yes" : "No"];
      case "execution_is_latest":
        return filters.execution_is_latest === null
          ? []
          : [filters.execution_is_latest ? "Latest only" : "Older only"];
      case "issues":
        if (filters.issues === "any") return ["Has any issue"];
        if (filters.issues === "none") return ["Has no issue"];
        return filters.issues.map((id) => `Issue #${id}`);
      case "reviewer_ids":
        if (filters.reviewer_ids === "any") return ["Has any reviewer"];
        if (filters.reviewer_ids === "none") return ["Has no reviewer"];
        return filters.reviewer_ids.map((id) => `Reviewer #${id}`);
      case "execution_metadata":
        return filters.execution_metadata.flatMap(({ category, values }) =>
          values.map(
            (value) => `${JSON.stringify(category)}: ${JSON.stringify(value)}`,
          ),
        );
    }
  }

  function fullValueFor(key: FilterKey, displayValues: string[]): string {
    switch (key) {
      case "families":
      case "test_result_statuses":
      case "artefacts":
      case "artefact_versions":
      case "artefact_tracks":
      case "environments":
      case "test_cases":
      case "test_plans":
      case "template_ids":
        return JSON.stringify(filters[key]);
      case "artefact_stages":
        return JSON.stringify(filters.artefact_stages);
      case "test_execution_statuses":
        return JSON.stringify(filters.test_execution_statuses);
      case "execution_metadata":
        return JSON.stringify(
          filters.execution_metadata.flatMap(({ category, values }) =>
            values.map((value) => [category, value]),
          ),
        );
      default:
        return displayValues.join(", ");
    }
  }

  const conditions = $derived.by(() =>
    filterGroups.flatMap(({ key, label }) => {
      const values = valuesFor(key);
      const firstValue = values[0];
      if (firstValue === undefined) return [];
      return [
        {
          key,
          label,
          summary:
            values.length > 1
              ? `${firstValue} +${values.length - 1}`
              : firstValue,
          fullValue: fullValueFor(key, values),
        },
      ];
    }),
  );
</script>

{#if conditions.length}
  <section class="applied-filters" aria-labelledby="applied-filters-title">
    <h2 id="applied-filters-title">Applied filters</h2>
    <ul>
      {#each conditions as condition (condition.key)}
        <li>
          <button
            class="chip-button"
            type="button"
            aria-label={`Open ${condition.label} filter: ${condition.fullValue}`}
            title={`${condition.label}: ${condition.fullValue}`}
            onclick={(event) => onselect(condition.key, event.currentTarget)}
          >
            <Chip
              lead={condition.label}
              value={condition.summary}
              readonly
              density="dense"
            />
          </button>
        </li>
      {/each}
    </ul>
  </section>
{/if}

<style>
  .applied-filters {
    min-width: 0;
    margin: 0 0 0.75rem;
  }

  h2 {
    margin: 0 0 0.35rem;
    font-size: 0.875rem;
    font-weight: 500;
  }

  ul {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    min-width: 0;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    max-width: min(24rem, 100%);
    overflow: hidden;
  }

  li :global(.chip) {
    box-sizing: border-box;
    max-width: 100%;
  }

  li :global(.value) {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .chip-button {
    display: block;
    max-width: 100%;
    padding: 0;
    border: 0;
    border-radius: 0.25rem;
    color: inherit;
    background: transparent;
    font: inherit;
    cursor: pointer;
  }

  .chip-button:hover {
    background: var(--lp-color-background-hover);
  }

  .chip-button:focus-visible {
    outline: 2px solid var(--lp-color-border-focus);
    outline-offset: 2px;
  }
</style>
