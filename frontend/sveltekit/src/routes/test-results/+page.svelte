<!--
  Copyright 2026 Canonical Ltd.

  This program is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License version 3, as
  published by the Free Software Foundation.

  This program is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.
  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <https://www.gnu.org/licenses/>.

  SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
  SPDX-License-Identifier: GPL-3.0-only
-->

<script lang="ts">
  import type { PageProps } from "./$types";
  import { onDestroy, tick, untrack } from "svelte";
  import { navigating, page } from "$app/state";
  import { SvelteSet, SvelteURL } from "svelte/reactivity";
  import { beforeNavigate, goto, invalidate } from "$app/navigation";
  import { resolve } from "$app/paths";
  import {
    Button,
    Checkbox,
    Select,
    Textarea,
    TextInput,
  } from "@canonical/svelte-ds-app-launchpad";
  import { SearchIcon } from "@canonical/svelte-icons";
  import {
    SvGrid,
    renderComponent,
    type GridColumns,
    type SvGridApi,
  } from "@svgrid/grid";
  import { FetchError, silentApi } from "$lib/api/client";
  import { getApiRoot } from "$lib/config";
  import { userStore } from "$lib/stores/user.svelte";
  import SearchSuggestionPicker from "$lib/components/SearchSuggestionPicker.svelte";
  import SearchMetadataEditor from "$lib/components/SearchMetadataEditor.svelte";
  import SearchGridActions from "$lib/components/search/SearchGridActions.svelte";
  import SearchGridValueCell from "$lib/components/search/SearchGridValueCell.svelte";
  import SearchGridValueDialog, {
    type SearchGridValues,
  } from "$lib/components/search/SearchGridValueDialog.svelte";
  import SearchResultDetails from "$lib/components/search/SearchResultDetails.svelte";
  import AppliedSearchFilterChips from "$lib/components/search/AppliedSearchFilterChips.svelte";
  import BulkIssueActions from "$lib/components/search/BulkIssueActions.svelte";
  import CreateAttachmentRule from "$lib/components/search/CreateAttachmentRule.svelte";
  import {
    attachmentRuleFilters,
    freezeBulkTarget,
  } from "$lib/testResultsBulk";
  import {
    selectionQuery,
    TestResultsSelection,
  } from "$lib/testResultsSelection.svelte";
  import { createTrackColumnWidthActions } from "$lib/components/dashboard/trackColumnWidthActions";
  import { createUserResizeViewHost } from "$lib/gridViewUrl";
  import { gridColumnPreferences } from "$lib/gridColumnPreferences";
  import type {
    TestResultSearchPageResponse,
    TestResultSearchPageRow,
  } from "$lib/types/test-results-search-page";
  import type { SearchPageDetailsResponse } from "$lib/types/test-results-search-page-details";
  import {
    emptySearchFilters,
    formatSearchFilterText,
    parseSearchFilters,
    searchFilterQueryKey,
    searchFilterRequestParams,
    searchFiltersEqual,
    SEARCH_RESULT_STATUSES,
    serializeSearchFilters,
    splitSearchFilterText,
    validateSearchFilters,
    type SearchFilterListKey,
    type SearchFilters,
  } from "$lib/searchPageFilters";
  import {
    hasValidSearchPageCount,
    parseSearchPageState,
    searchLastPage,
    searchPageItems,
    searchPageParams,
    searchPageRange,
    searchPageRangeLabel,
    searchPageRequestParams,
    searchPageSizeParams,
    searchTotalPages,
  } from "$lib/searchPagination";
  import { searchRunPath } from "$lib/searchRunPath";
  import { FAMILIES_DEPENDENCY } from "$lib/familiesApi";
  import { familyNavLabel } from "$lib/families";

  const optionalColumns = {
    family: "Family",
    stage: "Stage",
    archived: "Archived",
    executionStatus: "Execution Status",
    rerunRequested: "Rerun Requested",
    latestExecution: "Latest Execution",
    templateId: "Template ID",
    issues: "Issues",
    reviewers: "Reviewers",
    executionMetadata: "Execution Metadata",
    environment: "Environment",
    architecture: "Architecture",
  } as const;

  function optionalColumn(field: keyof typeof optionalColumns) {
    return { id: field, field, header: optionalColumns[field], visible: false };
  }

  type ValueColumn = "issues" | "reviewers" | "executionMetadata";
  const valueNouns = {
    issues: "issue",
    reviewers: "reviewer",
    executionMetadata: "metadata pair",
  } as const;

  type TestResultGridRow = Record<string, unknown> & {
    id: number;
    createdAt: string;
    artefact: string;
    testCase: string;
    category: string;
    execution: number;
    status: string;
    track: string;
    version: string;
    environmentBuildArchitecture: string;
    testPlan: string;
    runHref: string | null;
    issues: TestResultSearchPageRow["test_result"]["issues"];
    reviewers: TestResultSearchPageRow["artefact"]["reviewers"];
    executionMetadata: TestResultSearchPageRow["test_execution"]["execution_metadata"];
  } & Record<Exclude<keyof typeof optionalColumns, ValueColumn>, string>;

  let { data }: PageProps = $props();
  const searchBasePath = resolve("").replace(/\/$/, "");

  let gridApi: SvGridApi<never, TestResultGridRow> | null = null;
  const columnPreferences = gridColumnPreferences("search");
  let columnTracking: ReturnType<typeof columnPreferences.track> | null = null;
  let resizeWidthPersistence: ReturnType<
    typeof createUserResizeViewHost
  > | null = null;

  function handleColumnResize(event: { columnId: string; width: number }) {
    resizeWidthPersistence?.recordResize(event.columnId, event.width);
  }

  const trackColumnWidthActions = createTrackColumnWidthActions({
    getPersistence: () => resizeWidthPersistence,
    getCurrentApi: () => gridApi,
  });

  function clearGridPersistence() {
    columnTracking?.stop();
    columnTracking = null;
    resizeWidthPersistence = null;
    gridApi = null;
  }

  function cleanupGridPersistence(_node: HTMLDivElement) {
    return { destroy: clearGridPersistence };
  }

  function handleApiReady(ready: SvGridApi<never, TestResultGridRow>) {
    clearGridPersistence();
    gridApi = ready;
    // Keep fitColumns' effective widths out of autosaved state; only the
    // explicit widths reported by user resize actions belong in this view.
    resizeWidthPersistence = createUserResizeViewHost(ready);
    const widthHost = resizeWidthPersistence.host;
    const defaults = Object.keys(optionalColumns);
    columnPreferences.restore(ready, widthHost, defaults);
    columnTracking = columnPreferences.track(ready, widthHost, defaults);
  }

  function toGridRows(results: TestResultSearchPageRow[]): TestResultGridRow[] {
    return results.map((row) => ({
      id: row.test_result.id,
      createdAt: row.test_result.created_at,
      artefact: row.artefact.name,
      testCase: row.test_result.name,
      category: row.test_result.category,
      execution: row.test_execution.id,
      status: row.test_result.status,
      track: row.artefact.track || "—",
      version: row.artefact.version,
      environmentBuildArchitecture: `${row.test_execution.environment.name} / ${row.artefact_build.architecture}`,
      testPlan: row.test_execution.test_plan,
      family: familyLabel(row.artefact.family),
      stage: row.artefact.stage === "" ? "(none)" : row.artefact.stage,
      archived: row.artefact.archived ? "Yes" : "No",
      executionStatus: row.test_execution.status.replaceAll("_", " "),
      rerunRequested: row.test_execution.rerun_is_requested ? "Yes" : "No",
      latestExecution: row.test_execution.execution_is_latest ? "Yes" : "No",
      templateId: row.test_result.template_id || "—",
      issues: row.test_result.issues,
      reviewers: row.artefact.reviewers,
      executionMetadata: row.test_execution.execution_metadata,
      environment: row.test_execution.environment.name || "—",
      architecture: row.artefact_build.architecture || "—",
      runHref: searchRunPath(row, data.artefactFamilies, searchBasePath),
    }));
  }

  type LoadState = "invalid" | "loading" | "loaded" | "failed";
  type ResultsFailure =
    "request" | "login-required" | "forbidden" | "session-check";
  let response = $state.raw<TestResultSearchPageResponse | null>(null);
  let loadState = $state<LoadState>("loading");
  let resultsFailure = $state<ResultsFailure | null>(null);
  let retryGeneration = $state(0);
  let mutationRefresh = $state.raw<{ url: string; attempt: number } | null>(
    null,
  );
  let navigationError = $state(false);
  // The URL tag guards against painting a prior response during client navigation.
  let requestUrlState = $state<string | null>(null);
  let requestGeneration = 0;
  let live = true;
  let detailsGeneration = 0;
  let detailsRequest: AbortController | null = null;
  let detailsResult = $state<SearchPageDetailsResponse | null>(null);
  let detailsLoading = $state(false);
  let detailsError = $state<string | null>(null);
  interface DetailsSelection {
    resultId: number;
    key: string;
    trigger: HTMLButtonElement;
  }
  let selectedDetails = $state<DetailsSelection | null>(null);
  let invalidatedDetails = $state<DetailsSelection | null>(null);
  let tableRegion = $state<HTMLElement | null>(null);
  interface ValueSelection {
    dataset: TestResultSearchPageResponse;
    owner: string;
    trigger: HTMLButtonElement;
    values: SearchGridValues;
  }
  let valueSelection = $state.raw<ValueSelection | null>(null);
  let invalidatedValueSelection: ValueSelection | null = null;

  type DraftKey =
    | "families"
    | "test_result_statuses"
    | "artefacts"
    | "artefact_versions"
    | "artefact_tracks"
    | "environments"
    | "test_cases"
    | "test_plans"
    | "template_ids"
    | "from_date"
    | "until_date";
  type TextListKey = Extract<DraftKey, SearchFilterListKey>;
  type ListEntryKey = "artefact_versions" | "artefact_tracks" | "template_ids";
  type SelectionLookupKey =
    "artefacts" | "test_cases" | "environments" | "test_plans";

  function draftTextFor(filters: SearchFilters): Record<DraftKey, string> {
    return {
      families: formatSearchFilterText(filters.families),
      test_result_statuses: formatSearchFilterText(
        filters.test_result_statuses,
      ),
      artefacts: formatSearchFilterText(filters.artefacts),
      artefact_versions: formatSearchFilterText(filters.artefact_versions),
      artefact_tracks: formatSearchFilterText(filters.artefact_tracks),
      environments: formatSearchFilterText(filters.environments),
      test_cases: formatSearchFilterText(filters.test_cases),
      test_plans: formatSearchFilterText(filters.test_plans),
      template_ids: formatSearchFilterText(filters.template_ids),
      from_date: filters.from_date ?? "",
      until_date: filters.until_date ?? "",
    };
  }

  const filterFields: { key: TextListKey; label: string }[] = [
    { key: "families", label: "Family" },
    { key: "test_result_statuses", label: "Result status" },
    { key: "artefacts", label: "Artefact" },
    { key: "artefact_versions", label: "Version" },
    { key: "artefact_tracks", label: "Track" },
    { key: "environments", label: "Environment" },
    { key: "test_cases", label: "Test case" },
    { key: "test_plans", label: "Test plan" },
    { key: "template_ids", label: "Template ID" },
  ];
  const choiceLabels = {
    families: "Family",
    test_result_statuses: "Result status",
  } as const;
  type ChoiceKey = keyof typeof choiceLabels;
  type DateKey = "from_date" | "until_date";
  const dateBounds: { key: DateKey; label: string }[] = [
    { key: "from_date", label: "From" },
    { key: "until_date", label: "Until" },
  ];
  let draftAdvanced = $state<SearchFilters>(emptySearchFilters());
  type IdFilterKey = "issues" | "reviewer_ids";
  let specificIdEntry = $state<Record<IdFilterKey, boolean>>({
    issues: false,
    reviewer_ids: false,
  });
  let stageEntryText = $state("");
  let customStageOpen = $state(false);
  let draftValues = $state<Record<DraftKey, string>>(
    draftTextFor(emptySearchFilters()),
  );
  let draftFilterKey = $state<string | null>(null);
  let editedDraftKeys = $state<string[]>([]);
  let clearAllRequested = $state(false);
  let filterDrawerOpen = $state(false);
  let selectionPickerGeneration = $state(0);
  let searchNavigationPending = $state(false);
  let filterDrawerTrigger: HTMLButtonElement | null = null;
  let filterDrawerBody: HTMLDivElement | null = null;
  let filterDrawerFocusGeneration = 0;
  let highlightedFilterKey = $state<string | null>(null);
  let filterHighlightTimer: ReturnType<typeof setTimeout> | null = null;
  let filterHighlightGeneration = 0;
  const filterDrawerId = "test-result-filter-drawer";
  const filterDrawerTitleId = "test-result-filter-title";

  // Refreshing families hands the page new data objects even when the list is
  // unchanged; derive by value so that doesn't rerun the results request.
  const familyNamesKey = $derived(
    data.familyNamesError
      ? null
      : JSON.stringify([...data.apiFamilyNames].sort()),
  );
  const validatedFamilyNames = $derived<string[] | undefined>(
    familyNamesKey === null ? undefined : JSON.parse(familyNamesKey),
  );

  // Invalidation also replaces page.url with an equal URL, so derive URL state
  // from its value to avoid resetting state or rerunning the request.
  const pageHref = $derived(page.url.href);
  const pageSearchParams = $derived(new URL(pageHref).searchParams);
  const pageState = $derived(parseSearchPageState(pageSearchParams));
  const filterState = $derived(
    parseSearchFilters(
      pageSearchParams,
      data.familyNamesError ? undefined : data.apiFamilyNames,
    ),
  );
  const appliedFilters = $derived(filterState.filters);
  const draftFilters = $derived.by(() => {
    const filters = { ...draftAdvanced };
    for (const { key } of filterFields) {
      filters[key] = splitSearchFilterText(
        draftValues[key],
      ) as SearchFilters[typeof key];
    }
    filters.from_date = draftValues.from_date.trim() || null;
    filters.until_date = draftValues.until_date.trim() || null;
    return filters;
  });
  const stageOptions = $derived(
    [...new Set(["", ...draftAdvanced.artefact_stages])].sort((left, right) =>
      left.localeCompare(right),
    ),
  );
  const familyOptions = $derived([
    ...new Set([...data.apiFamilyNames, ...draftFilters.families]),
  ]);
  const resultStatusOptions = $derived([
    ...new Set([
      ...SEARCH_RESULT_STATUSES,
      ...draftFilters.test_result_statuses,
    ]),
  ]);
  const executionStatuses = [
    "NOT_STARTED",
    "NOT_TESTED",
    "IN_PROGRESS",
    "ENDED_PREMATURELY",
    "FAILED",
    "PASSED",
  ] as const;
  const draftFamilyValidationFailed = $derived(
    !clearAllRequested &&
      data.familyNamesError &&
      draftFilters.families.some((value) => value.trim() !== ""),
  );
  const draftProblems = $derived.by(() => {
    const problems = validateSearchFilters(
      draftFilters,
      data.familyNamesError ? undefined : data.apiFamilyNames,
    );
    if (draftFamilyValidationFailed) {
      problems.push(
        "Could not validate family values against the API family list. No request was sent.",
      );
    }
    if (clearAllRequested) return problems;
    for (const problem of filterState.problems) {
      if (problem.startsWith("Unsupported search parameter:")) continue;
      const field = problem.match(/^Invalid ([a-z_]+):/)?.[1];
      const isDateRange = problem.startsWith("Invalid date range:");
      const wasEdited = isDateRange
        ? editedDraftKeys.includes("from_date") ||
          editedDraftKeys.includes("until_date")
        : field !== undefined && editedDraftKeys.includes(field);
      if (wasEdited) continue;
      const duplicateProblem = problems.some((draftProblem) =>
        isDateRange
          ? draftProblem.startsWith("Invalid date range:")
          : field !== undefined && draftProblem.startsWith(`Invalid ${field}:`),
      );
      if (!duplicateProblem) problems.push(problem);
    }
    return problems;
  });
  const unknownAppliedFilter = $derived(
    filterState.problems.some((problem) =>
      problem.startsWith("Unsupported search parameter:"),
    ),
  );
  const canApplySearch = $derived(
    draftProblems.length === 0 && (!unknownAppliedFilter || clearAllRequested),
  );
  const unapplied = $derived(
    !searchFiltersEqual(draftFilters, appliedFilters) ||
      (unknownAppliedFilter && clearAllRequested),
  );
  let jumpValue = $derived<number | null>(pageState.page);
  const familyValidationProblem = $derived(
    data.familyNamesError &&
      page.url.searchParams
        .getAll("families")
        .some((value) => value.trim() !== "")
      ? [
          "Could not validate family values against the API family list. No request was sent.",
        ]
      : [],
  );
  const problems = $derived([
    ...pageState.problems,
    ...filterState.problems,
    ...familyValidationProblem,
  ]);
  const isInvalid = $derived(problems.length > 0);

  // The family list is loaded once per app start, so a family created since
  // then looks unknown. Refresh it once per set of unknown URL values before
  // reporting them as invalid; a repeat of the same set is reported directly.
  let familyRefreshCount = $state(0);
  const familyRefreshPending = $derived(familyRefreshCount > 0);
  const refreshedUnknownFamilies = new SvelteSet<string>();
  const unknownUrlFamilies = $derived(
    data.familyNamesError
      ? []
      : [
          ...new Set(
            appliedFilters.families.filter(
              (family) => !data.apiFamilyNames.includes(family),
            ),
          ),
        ].sort(),
  );

  async function refreshFamilies() {
    familyRefreshCount += 1;
    try {
      await invalidate(FAMILIES_DEPENDENCY);
    } finally {
      familyRefreshCount -= 1;
    }
  }

  $effect(() => {
    if (unknownUrlFamilies.length === 0) return;
    const key = JSON.stringify(unknownUrlFamilies);
    if (refreshedUnknownFamilies.has(key)) return;
    refreshedUnknownFamilies.add(key);
    void untrack(refreshFamilies);
  });
  const isLoading = $derived(
    !isInvalid &&
      (requestUrlState !== page.url.href || loadState === "loading"),
  );
  const isFailed = $derived(
    !isInvalid && requestUrlState === page.url.href && loadState === "failed",
  );
  const currentResponse = $derived(
    requestUrlState === page.url.href && loadState === "loaded"
      ? response
      : null,
  );
  const refreshingResults = $derived(
    mutationRefresh?.url === pageHref &&
      mutationRefresh.attempt === retryGeneration,
  );
  const gridResponse = $derived(
    currentResponse ??
      (refreshingResults && requestUrlState === pageHref ? response : null),
  );
  const rows = $derived(
    gridResponse ? toGridRows(gridResponse.test_results) : [],
  );
  const range = $derived(
    currentResponse ? searchPageRange(currentResponse) : null,
  );
  const totalPages = $derived(
    range ? searchTotalPages(range.count, pageState.pageSize) : 0,
  );
  const pageItems = $derived(searchPageItems(pageState.page, totalPages));
  const jumpTarget = $derived(
    jumpValue === null || !Number.isFinite(jumpValue) || totalPages === 0
      ? null
      : Math.min(Math.max(1, Math.trunc(jumpValue)), totalPages),
  );

  const selection = new TestResultsSelection();
  const appliedPredicate = $derived({ filters: appliedFilters, problems });
  const predicate = $derived(selectionQuery(appliedPredicate));
  let selectionBusy = $state(false);
  let ruleBusy = $state(false);
  let selectionReview = $state(false);
  let ruleReview = $state(false);
  let bulkSuccess = $state.raw<{ message: string } | null>(null);
  function showBulkSuccess(message: string) {
    bulkSuccess = { message };
  }
  $effect(() => {
    if (!bulkSuccess) return;
    const timer = setTimeout(() => (bulkSuccess = null), 6000);
    return () => clearTimeout(timer);
  });
  const reviewOpen = $derived(selectionReview || ruleReview);
  const bulkBusy = $derived(selectionBusy || ruleBusy);
  // The committed URL and response can remain unchanged while the router loads
  // an accepted page, history or route change. They are not an actionable scope.
  const searchMoving = $derived(
    searchNavigationPending || navigating.type !== null,
  );
  const datasetKey = $derived(JSON.stringify([pageHref, retryGeneration]));
  const bulkReviewKey = $derived(
    JSON.stringify([datasetKey, selection.snapshot()]),
  );

  beforeNavigate(({ cancel }) => {
    if (bulkBusy) cancel();
  });

  $effect.pre(() => {
    const query = predicate;
    const count = currentResponse?.count;
    untrack(() => {
      selection.setQuery(query);
      if (typeof count === "number") selection.updateCount(count);
    });
  });

  const selectionPage = $derived.by(() => {
    const owner = currentResponse;
    const key = datasetKey;
    if (!owner || !predicate || selection.query?.key !== predicate.key)
      return null;
    // The epoch also revokes callbacks from before a same-query reapply or clear.
    const ids = owner.test_results.map(({ test_result }) => test_result.id);
    const capability = selection.page(
      ids,
      () =>
        live &&
        currentResponse === owner &&
        datasetKey === key &&
        selection.query?.key === predicate?.key &&
        !searchMoving,
      owner.test_results.map(({ test_result, test_execution }) => ({
        resultId: test_result.id,
        executionId: test_execution?.id,
      })),
      () => !reviewOpen && !bulkBusy,
    );
    return {
      ids,
      capability,
      model: {
        isSelected: (_id: string, row: TestResultGridRow) =>
          capability.isSelected(row.id),
        headerState: () => capability.headerState(ids),
        toggle: (_id: string, row: TestResultGridRow, next: boolean) => {
          if (rows.includes(row)) capability.toggle([row.id], next);
        },
        toggleAll: (next: boolean) => capability.toggle(ids, next),
        selectedCount: () => selection.selectedCount,
      },
    };
  });

  function bulkReadiness(mutating: boolean) {
    return {
      available: live && currentResponse !== null && !isInvalid,
      loading: isLoading,
      moving: searchMoving,
      accessError: resultsFailure !== null,
      unapplied: unapplied || draftProblems.length > 0,
      mutating,
    };
  }

  function bulkScope(
    ownSubmission = false,
    purpose: "issue" | "rerun" = "issue",
  ) {
    return freezeBulkTarget(
      selection.snapshot(),
      appliedPredicate,
      bulkReadiness(ruleBusy || (selectionBusy && !ownSubmission)),
      purpose,
    );
  }

  function ruleScope(ownSubmission = false) {
    return attachmentRuleFilters(
      appliedPredicate,
      bulkReadiness(selectionBusy || (ruleBusy && !ownSubmission)),
    );
  }

  function prepareReview() {
    discardDetails();
    valueSelection = null;
    if (filterDrawerOpen) {
      filterDrawerOpen = false;
      ++filterDrawerFocusGeneration;
      clearFilterHighlight();
    }
  }

  async function refreshResults() {
    if (!live) return;
    prepareReview();
    // A mutation may have changed the dataset even when the predicate has not.
    // Discard both result IDs and their captured execution context before reload.
    selection.clear();
    mutationRefresh = { url: pageHref, attempt: retryGeneration + 1 };
    ++retryGeneration;
    await tick();
  }

  async function bulkComplete(_key: string, message: string) {
    if (!live) return;
    showBulkSuccess(message);
    await refreshResults();
    if (live) tableRegion?.focus({ preventScroll: true });
  }

  const columns: GridColumns<TestResultGridRow> = [
    {
      id: "actions",
      header: "Actions",
      sortable: false,
      filterable: false,
      cell: ({ row }) =>
        renderComponent(SearchGridActions, {
          row: row.original,
          ondetails: showDetails,
        }),
    },
    {
      id: "created",
      header: "Created",
      field: "createdAt",
      cell: ({ row }) => {
        const timestamp = row.original.createdAt;
        const date = new Date(timestamp);
        return Number.isNaN(date.getTime())
          ? timestamp
          : date
              .toISOString()
              .replace("T", " ")
              .replace(/\.\d{3}Z$/, "");
      },
    },
    optionalColumn("family"),
    {
      id: "artefact",
      header: "Artefact",
      field: "artefact",
    },
    optionalColumn("stage"),
    optionalColumn("archived"),
    {
      id: "testCase",
      header: "Test Case",
      field: "testCase",
    },
    {
      id: "category",
      header: "Category",
      field: "category",
    },
    {
      id: "execution",
      header: "Test Execution ID",
      field: "execution",
    },
    optionalColumn("executionStatus"),
    optionalColumn("rerunRequested"),
    optionalColumn("latestExecution"),
    {
      id: "status",
      header: "Status",
      field: "status",
    },
    {
      id: "track",
      header: "Track",
      field: "track",
    },
    {
      id: "version",
      header: "Version",
      field: "version",
    },
    {
      id: "environmentBuildArchitecture",
      header: "Environment / Build Architecture",
      field: "environmentBuildArchitecture",
    },
    optionalColumn("architecture"),
    optionalColumn("environment"),
    {
      id: "testPlan",
      header: "Test Plan",
      field: "testPlan",
    },
    optionalColumn("templateId"),
    valueColumn("issues"),
    valueColumn("reviewers"),
    valueColumn("executionMetadata"),
  ];

  function valueColumn(
    field: ValueColumn,
  ): GridColumns<TestResultGridRow>[number] {
    return {
      ...optionalColumn(field),
      cell: ({ row }) => {
        const result = row.original;
        const owner = `${result.id}:${field}`;
        return renderComponent(SearchGridValueCell, {
          count: result[field].length,
          noun: valueNouns[field],
          owner,
          onshow: (trigger: HTMLButtonElement) =>
            showValues(result, field, owner, trigger),
        });
      },
    };
  }

  function showValues(
    row: TestResultGridRow,
    field: ValueColumn,
    owner: string,
    trigger: HTMLButtonElement,
  ) {
    if (!live || reviewOpen || !currentResponse || !rows.includes(row)) return;
    // Snapshot the items so reusing a virtualized cell cannot change the modal.
    const items =
      field === "issues"
        ? row.issues.map(({ id, key, title }) => ({
            label: key ? `#${id} · ${key}` : `#${id}`,
            detail: title,
            href: `${searchBasePath}/issues/${id}`,
          }))
        : field === "reviewers"
          ? row.reviewers.map(({ id, name, launchpad_handle }) => ({
              label: name || `#${id}`,
              detail: launchpad_handle ? `@${launchpad_handle}` : undefined,
            }))
          : row.executionMetadata.map(({ category, value }) => ({
              label: category,
              detail: value,
            }));
    if (!items.length) return;
    trigger.focus({ preventScroll: true });
    invalidatedValueSelection = null;
    valueSelection = {
      dataset: currentResponse,
      owner,
      trigger,
      values: {
        heading: optionalColumns[field],
        noun: valueNouns[field],
        items,
        headers:
          field === "executionMetadata"
            ? ["Category", "Value"]
            : field === "issues"
              ? ["Issue", "Title"]
              : ["Reviewer", "Launchpad handle"],
      },
    };
  }

  function closeValues() {
    const previous = valueSelection ?? invalidatedValueSelection;
    valueSelection = null;
    invalidatedValueSelection = null;
    if (!live || !previous) return;
    const { dataset, owner, trigger } = previous;
    const target =
      dataset === currentResponse &&
      trigger.isConnected &&
      trigger.dataset.searchValueOwner === owner
        ? trigger
        : tableRegion;
    if (target?.isConnected) target.focus({ preventScroll: true });
  }

  $effect.pre(() => {
    if (valueSelection && valueSelection.dataset !== currentResponse) {
      invalidatedValueSelection = valueSelection;
      valueSelection = null;
    }
  });

  $effect.pre(() => {
    const key = searchFilterQueryKey(page.url.searchParams);
    if (key === draftFilterKey) return;
    const parsed = parseSearchFilters(page.url.searchParams);
    untrack(() => {
      draftFilterKey = key;
      draftValues = draftTextFor(parsed.filters);
      draftAdvanced = parsed.filters;
      specificIdEntry = { issues: false, reviewer_ids: false };
      stageEntryText = "";
      customStageOpen = false;
      editedDraftKeys = [];
      clearAllRequested = false;
    });
  });

  $effect.pre(() => {
    const selection = selectedDetails;
    if (selection && selection.key !== page.url.href) {
      invalidatedDetails = selection;
      discardDetails();
    }
  });

  $effect(() => {
    const requestUrl = pageHref;
    const parsed = parseSearchPageState(pageSearchParams);
    const parsedFilters = parseSearchFilters(
      pageSearchParams,
      validatedFamilyNames,
    );
    const familyValidationUnavailable =
      validatedFamilyNames === undefined &&
      parsedFilters.filters.families.some((value) => value.trim() !== "");
    const attempt = retryGeneration;
    const generation = ++requestGeneration;
    if (untrack(() => mutationRefresh && !refreshingResults))
      mutationRefresh = null;
    if (!untrack(() => refreshingResults && requestUrlState === requestUrl))
      response = null;
    resultsFailure = null;
    requestUrlState = requestUrl;
    navigationError = false;

    if (
      parsed.problems.length > 0 ||
      parsedFilters.problems.length > 0 ||
      familyValidationUnavailable
    ) {
      loadState = "invalid";
      return;
    }

    const controller = new AbortController();
    const params = searchPageRequestParams(parsed.page, parsed.pageSize);
    for (const [key, value] of searchFilterRequestParams(
      parsedFilters.filters,
    )) {
      params.append(key, value);
    }
    loadState = "loading";
    void silentApi<TestResultSearchPageResponse>(
      `test-results/search-page?${params}`,
      { signal: controller.signal },
    )
      .then(async (result) => {
        if (
          generation !== requestGeneration ||
          attempt !== retryGeneration ||
          requestUrl !== page.url.href ||
          controller.signal.aborted
        )
          return;
        if (!result || !hasValidSearchPageCount(result)) {
          throw new Error(
            "The search page did not return its exact result count.",
          );
        }
        if (!Array.isArray(result.test_results)) {
          throw new Error(
            "The search page response did not contain result rows.",
          );
        }

        const lastPage = searchLastPage(result.count, parsed.pageSize);
        if (parsed.page > lastPage) {
          const corrected = new SvelteURL(page.url.href);
          corrected.search = searchPageParams(
            corrected.searchParams,
            lastPage,
          ).toString();
          await goto(corrected, { replace: true });
          return;
        }

        response = result;
        loadState = "loaded";
        mutationRefresh = null;
      })
      .catch(async (requestError: unknown) => {
        if (
          generation !== requestGeneration ||
          attempt !== retryGeneration ||
          requestUrl !== page.url.href ||
          controller.signal.aborted
        )
          return;

        if (
          requestError instanceof FetchError &&
          (requestError.status === 401 || requestError.status === 403)
        ) {
          let authStatus: "authenticated" | "unauthenticated" | "unknown";
          try {
            authStatus = await userStore.refresh(
              globalThis.fetch,
              controller.signal,
            );
          } catch {
            authStatus = "unknown";
          }
          if (
            generation !== requestGeneration ||
            attempt !== retryGeneration ||
            requestUrl !== page.url.href ||
            controller.signal.aborted
          )
            return;
          resultsFailure =
            authStatus === "unknown"
              ? "session-check"
              : requestError.status === 403 && authStatus === "authenticated"
                ? "forbidden"
                : "login-required";
        } else {
          resultsFailure = "request";
        }
        response = null;
        loadState = "failed";
        mutationRefresh = null;
      });
    return () => controller.abort();
  });

  onDestroy(() => {
    live = false;
    selection.clear();
    requestGeneration += 1;
    clearFilterHighlight();
    discardDetails();
    clearGridPersistence();
  });

  function navigateToPage(targetPage: number, replace = false) {
    const target = new SvelteURL(page.url.href);
    target.search = searchPageParams(
      target.searchParams,
      targetPage,
    ).toString();
    navigationError = false;
    void goto(target, { replace }).catch(() => {
      navigationError = true;
    });
  }

  function changePageSize(event: Event) {
    const size = Number((event.currentTarget as HTMLSelectElement).value);
    try {
      const target = new SvelteURL(page.url.href);
      target.search = searchPageSizeParams(
        target.searchParams,
        size,
      ).toString();
      navigationError = false;
      void goto(target).catch(() => {
        navigationError = true;
      });
    } catch {
      // Ignore values that are not one of the supported page sizes.
    }
  }

  function submitPageJump(event: SubmitEvent) {
    event.preventDefault();
    if (jumpTarget === null || jumpTarget === pageState.page) return;
    navigateToPage(jumpTarget);
  }

  function retry() {
    // Without a family list the page stays fail-closed, so reload the list too.
    if (data.familyNamesError) void refreshFamilies();
    // The retried dataset may differ even when its predicate is unchanged.
    selection.clear();
    resultsFailure = null;
    retryGeneration += 1;
  }

  const loginUrl = $derived(
    `${getApiRoot()}/v1/auth/saml/login?return_to=${encodeURIComponent(page.url.href)}`,
  );

  function discardDetails() {
    detailsGeneration += 1;
    detailsRequest?.abort();
    detailsRequest = null;
    selectedDetails = null;
    detailsResult = null;
    detailsLoading = false;
    detailsError = null;
  }

  async function loadDetails(resultId: number, trigger: HTMLButtonElement) {
    detailsRequest?.abort();
    const generation = ++detailsGeneration;
    const key = page.url.href;
    const request = new AbortController();
    detailsRequest = request;
    selectedDetails = { resultId, key, trigger };
    detailsResult = null;
    detailsError = null;
    detailsLoading = true;
    try {
      const details = await silentApi<SearchPageDetailsResponse>(
        `test-results/search-page/${resultId}`,
        { signal: request.signal },
      );
      if (!details) throw new Error("The details endpoint returned no result.");
      if (details.test_result.id !== resultId)
        throw new Error("The details endpoint returned a different result.");
      if (
        !live ||
        generation !== detailsGeneration ||
        selectedDetails?.resultId !== resultId ||
        selectedDetails.key !== page.url.href ||
        !hasLoadedResult(resultId)
      )
        return;
      detailsResult = details;
    } catch {
      if (!live || request.signal.aborted || generation !== detailsGeneration)
        return;
      detailsError =
        "Could not load result details. Check your connection and try again.";
    } finally {
      if (generation === detailsGeneration) {
        detailsLoading = false;
        detailsRequest = null;
      }
    }
  }

  function showDetails(resultId: number, trigger: HTMLButtonElement) {
    if (!live || reviewOpen || isLoading || !hasLoadedResult(resultId)) return;
    trigger.focus({ preventScroll: true });
    invalidatedDetails = null;
    void loadDetails(resultId, trigger);
  }

  function hasLoadedResult(resultId: number): boolean {
    return (
      currentResponse?.test_results.some(
        (row) => row.test_result.id === resultId,
      ) ?? false
    );
  }

  function closeDetails() {
    const previous = selectedDetails ?? invalidatedDetails;
    invalidatedDetails = null;
    if (selectedDetails) discardDetails();
    if (!previous || !live) return;
    const sameDataset = previous.key === page.url.href;
    const target =
      sameDataset &&
      previous.trigger.isConnected &&
      previous.trigger.dataset.testResultId === String(previous.resultId)
        ? previous.trigger
        : tableRegion;
    if (target?.isConnected) target.focus({ preventScroll: true });
  }

  function editDraft(
    key:
      | DraftKey
      | "artefact_stages"
      | "test_execution_statuses"
      | "artefact_is_archived"
      | "rerun_is_requested"
      | "execution_is_latest"
      | "issues"
      | "reviewer_ids"
      | "execution_metadata",
  ) {
    if (!editedDraftKeys.includes(key))
      editedDraftKeys = [...editedDraftKeys, key];
  }

  function clearDrafts() {
    const empty = emptySearchFilters();
    draftValues = draftTextFor(empty);
    draftAdvanced = empty;
    specificIdEntry = { issues: false, reviewer_ids: false };
    stageEntryText = "";
    customStageOpen = false;
    editedDraftKeys = [];
    clearAllRequested = true;
    selectionPickerGeneration += 1;
  }

  function addExactStage() {
    if (stageEntryText.trim() === "") return;
    toggleStage(stageEntryText, true);
    stageEntryText = "";
    customStageOpen = false;
    filterDrawerBody
      ?.querySelector<HTMLInputElement>("#filter-other-stage")
      ?.focus();
  }

  function familyLabel(value: string) {
    const family = data.artefactFamilies?.find(
      (family) => family.name === value,
    );
    return family ? familyNavLabel(family) : value;
  }

  function toggleStage(stage: string, checked: boolean) {
    const values = draftAdvanced.artefact_stages;
    draftAdvanced.artefact_stages = checked
      ? [...new Set([...values, stage])]
      : values.filter((value) => value !== stage);
    editDraft("artefact_stages");
  }

  function toggleExecutionStatus(
    status: (typeof executionStatuses)[number],
    checked: boolean,
  ) {
    const values = draftAdvanced.test_execution_statuses;
    draftAdvanced.test_execution_statuses = checked
      ? [...new Set([...values, status])]
      : values.filter((value) => value !== status);
    editDraft("test_execution_statuses");
  }

  function setBooleanFilter(
    key: "artefact_is_archived" | "rerun_is_requested" | "execution_is_latest",
    value: string,
  ) {
    draftAdvanced[key] = value === "" ? null : value === "true";
    editDraft(key);
  }

  function setIdMode(key: IdFilterKey, mode: string) {
    specificIdEntry[key] = mode === "ids";
    draftAdvanced[key] = mode === "any" || mode === "none" ? mode : [];
    editDraft(key);
  }

  function addIds(key: "issues" | "reviewer_ids", values: string[]) {
    const existing = Array.isArray(draftAdvanced[key])
      ? draftAdvanced[key]
      : [];
    draftAdvanced[key] = [...new Set([...existing, ...values.map(Number)])];
    editDraft(key);
  }

  function removeId(key: "issues" | "reviewer_ids", id: number) {
    const existing = Array.isArray(draftAdvanced[key])
      ? draftAdvanced[key]
      : [];
    draftAdvanced[key] = existing.filter((value) => value !== id);
    specificIdEntry[key] = true;
    editDraft(key);
  }

  function addSuggestedValues(key: TextListKey, values: string[]) {
    const current = splitSearchFilterText(draftValues[key]);
    draftValues[key] = formatSearchFilterText([
      ...new Set([...current, ...values]),
    ]);
    editDraft(key);
  }

  function toggleListChoice(key: ChoiceKey, value: string, checked: boolean) {
    if (checked) addSuggestedValues(key, [value]);
    else {
      draftValues[key] = formatSearchFilterText(
        splitSearchFilterText(draftValues[key]).filter(
          (item) => item !== value,
        ),
      );
      editDraft(key);
    }
  }

  function datePickerValue(value: string) {
    return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value)
      ? value.slice(0, -1)
      : "";
  }

  function setDateBound(key: DateKey, value: string) {
    draftValues[key] = value
      ? `${value.length === 16 ? `${value}:00` : value}Z`
      : "";
    editDraft(key);
  }

  function clearFilterHighlight() {
    ++filterHighlightGeneration;
    if (filterHighlightTimer) clearTimeout(filterHighlightTimer);
    filterHighlightTimer = null;
    highlightedFilterKey = null;
  }

  function highlightFilter(key: string) {
    const generation = ++filterHighlightGeneration;
    if (filterHighlightTimer) clearTimeout(filterHighlightTimer);
    filterHighlightTimer = null;
    highlightedFilterKey = key;
    filterHighlightTimer = setTimeout(() => {
      if (generation === filterHighlightGeneration) highlightedFilterKey = null;
      filterHighlightTimer = null;
    }, 1800);
  }

  function scrollFilterDrawerTo(target: HTMLElement) {
    const body = filterDrawerBody;
    if (!body) return;
    const bodyRect = body.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const delta =
      targetRect.top -
      bodyRect.top -
      (body.clientHeight - targetRect.height) / 2;
    const reduceMotion =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    body.scrollTo({
      top: body.scrollTop + delta,
      behavior: reduceMotion ? "auto" : "smooth",
    });
  }

  async function showFilterDrawer(
    trigger: HTMLButtonElement,
    filterKey?: string,
  ) {
    const generation = ++filterDrawerFocusGeneration;
    filterDrawerTrigger = trigger;
    const opening = !filterDrawerOpen;
    filterDrawerOpen = true;
    // Draft families are validated against the cached list, so refresh it
    // once per opening to accept families created since it was loaded.
    if (opening) void refreshFamilies();
    await tick();
    if (!filterDrawerOpen || generation !== filterDrawerFocusGeneration) return;

    const group = filterKey
      ? filterDrawerBody?.querySelector<HTMLElement>(
          `[data-search-filter-key="${filterKey}"]`,
        )
      : null;
    if (group && filterKey) {
      scrollFilterDrawerTo(group);
      highlightFilter(filterKey);
    } else if (filterDrawerBody) {
      filterDrawerBody.scrollTop = 0;
    }
    const target =
      filterKey === "execution_metadata"
        ? group?.querySelector<HTMLElement>('input[name="metadata-value"]')
        : group?.querySelector<HTMLElement>(
            'input:not([type="hidden"]), textarea, select, button',
          );
    (
      target ??
      filterDrawerBody?.querySelector<HTMLElement>(
        "input, textarea, select, button",
      )
    )?.focus({ preventScroll: true });
  }

  async function openFilterDrawer(event: MouseEvent) {
    if (filterDrawerOpen) restoreFilterDrawerFocus();
    else await showFilterDrawer(event.currentTarget as HTMLButtonElement);
  }

  function openFilterForFilter(key: string, trigger: HTMLButtonElement) {
    void showFilterDrawer(trigger, key);
  }

  function restoreFilterDrawerFocus() {
    filterDrawerOpen = false;
    clearFilterHighlight();
    const generation = ++filterDrawerFocusGeneration;
    void tick().then(() => {
      if (generation !== filterDrawerFocusGeneration || filterDrawerOpen)
        return;
      const trigger = filterDrawerTrigger?.isConnected
        ? filterDrawerTrigger
        : document.querySelector<HTMLButtonElement>(
            `button[aria-controls="${filterDrawerId}"]`,
          );
      trigger?.focus({ preventScroll: true });
    });
  }

  function handleFilterDrawerKeydown(event: KeyboardEvent) {
    if (event.key !== "Escape" || !filterDrawerOpen) return;
    event.preventDefault();
    restoreFilterDrawerFocus();
  }

  async function applySearch(filters: SearchFilters) {
    if (searchMoving || bulkBusy) return;
    selection.clear();
    const target = new SvelteURL(page.url.href);
    target.search = serializeSearchFilters(
      filters,
      page.url.searchParams,
    ).toString();
    navigationError = false;
    if (target.href === page.url.href) {
      retryGeneration += 1;
      if (filterDrawerOpen) restoreFilterDrawerFocus();
      return;
    }
    searchNavigationPending = true;
    try {
      await goto(target);
      if (filterDrawerOpen) restoreFilterDrawerFocus();
    } catch {
      navigationError = true;
    } finally {
      searchNavigationPending = false;
    }
  }

  function submitSearch(event: SubmitEvent) {
    event.preventDefault();
    if (canApplySearch) void applySearch(draftFilters);
  }

  function clearSearch() {
    if (searchMoving || bulkBusy) return;
    clearDrafts();
    void applySearch(emptySearchFilters());
  }

  const canClearSearch = $derived(
    isInvalid ||
      pageState.page > 1 ||
      !searchFiltersEqual(draftFilters, emptySearchFilters()) ||
      !searchFiltersEqual(appliedFilters, emptySearchFilters()),
  );
</script>

{#snippet choices(key: ChoiceKey, options: string[])}
  <fieldset
    class="filter-control advanced-control"
    data-search-filter-key={key}
    class:filter-group-highlighted={highlightedFilterKey === key}
  >
    <legend class="filter-heading">{choiceLabels[key]}</legend>
    {#if key === "families" && data.familyNamesError}
      <p class="filter-hint">Could not load the available families.</p>
      <Button
        type="button"
        density="dense"
        disabled={familyRefreshPending}
        onclick={refreshFamilies}>Retry family list</Button
      >
    {/if}
    <div class="choice-list">
      {#each options as option (option)}
        <label>
          <Checkbox
            name={key}
            value={option}
            checked={draftFilters[key].includes(option)}
            onchange={(event) =>
              toggleListChoice(key, option, event.currentTarget.checked)}
          />
          {key === "families"
            ? familyLabel(option)
            : SEARCH_RESULT_STATUSES.some((status) => status === option)
              ? option[0]?.toUpperCase() + option.slice(1).toLowerCase()
              : `Unsupported: ${option}`}
        </label>
      {/each}
    </div>
  </fieldset>
{/snippet}

{#snippet textFilter(key: ListEntryKey, label: string)}
  <div
    class="filter-control"
    data-search-filter-key={key}
    class:filter-group-highlighted={highlightedFilterKey === key}
  >
    <label class="filter-heading" for="filter-{key}">{label}</label>
    <Textarea
      id="filter-{key}"
      name={key}
      rows={[1, 8]}
      aria-describedby="filter-{key}-hint"
      bind:value={draftValues[key]}
      oninput={() => editDraft(key)}
    />
    <p id="filter-{key}-hint" class="filter-hint">Enter one value per line.</p>
  </div>
{/snippet}

{#snippet idFilter(
  key: IdFilterKey,
  title: string,
  label: string,
  singular: string,
)}
  {@const value = draftAdvanced[key]}
  {@const mode = Array.isArray(value)
    ? value.length || specificIdEntry[key]
      ? "ids"
      : ""
    : value}
  <fieldset
    class="filter-control advanced-control"
    data-search-filter-key={key}
    class:filter-group-highlighted={highlightedFilterKey === key}
  >
    <legend class="filter-heading">{title}</legend>
    <Select
      name={`${key}-mode`}
      aria-label={`${title} filter mode`}
      density="dense"
      value={mode}
      onchange={(event) => setIdMode(key, event.currentTarget.value)}
    >
      <option value="">No filter</option>
      <option value="any">Has any {singular}</option>
      <option value="none">Has no {singular}</option>
      <option value="ids">Specific IDs</option>
    </Select>
    {#if mode === "ids" && Array.isArray(value)}
      <SearchSuggestionPicker
        field={key}
        onselect={(values) => addIds(key, values)}
      />
      {#if value.length}
        <ul class="selected-ids" aria-label={`Selected ${singular} IDs`}>
          {#each value as id (id)}
            <li>
              {label} #{id}
              <Button
                type="button"
                density="dense"
                aria-label={`Remove ${singular} ${id}`}
                onclick={() => removeId(key, id)}>Remove</Button
              >
            </li>
          {/each}
        </ul>
      {/if}
    {/if}
  </fieldset>
{/snippet}

{#snippet selectionLookup(key: SelectionLookupKey, label: string)}
  <section
    class="filter-control"
    data-search-filter-key={key}
    class:filter-group-highlighted={highlightedFilterKey === key}
    aria-labelledby="search-{key}-label"
  >
    <h3 id="search-{key}-label" class="filter-heading">{label}</h3>
    {#key selectionPickerGeneration}
      <SearchSuggestionPicker
        field={key}
        families={draftFilters.families}
        onselect={(values) => addSuggestedValues(key, values)}
        selection={{
          values: draftFilters[key],
          onremove: (value) => {
            draftValues[key] = formatSearchFilterText(
              draftFilters[key].filter((item) => item !== value),
            );
            editDraft(key);
          },
        }}
      />
    {/key}
  </section>
{/snippet}

<svelte:head><title>Search | Test Observer</title></svelte:head>

<svelte:window onpagehide={() => columnTracking?.flush()} />

<div class="search-loading-status" role="status" aria-live="polite">
  {isLoading ? "Loading test results…" : ""}
</div>

<section
  class="results-page"
  class:filters-open={filterDrawerOpen}
  aria-labelledby="page-title"
  aria-busy={isLoading}
  tabindex="-1"
  bind:this={tableRegion}
>
  <h1 id="page-title" class="page-title">Search</h1>

  {#if !isInvalid}
    <AppliedSearchFilterChips
      filters={appliedFilters}
      {familyLabel}
      onselect={openFilterForFilter}
    />
  {/if}

  <div class="filter-toolbar" role="group" aria-label="Test result filters">
    <Button
      density="dense"
      type="button"
      aria-haspopup="dialog"
      aria-controls={filterDrawerId}
      aria-expanded={filterDrawerOpen}
      onclick={openFilterDrawer}>Filters</Button
    >
    <form
      class="filter-actions"
      aria-label="Apply search filters"
      onsubmit={submitSearch}
    >
      <Button
        type="submit"
        density="dense"
        severity="brand"
        disabled={!canApplySearch || searchMoving || bulkBusy}
      >
        {#snippet iconLeft()}<SearchIcon />{/snippet}
        Search
      </Button>
      {#if canClearSearch}
        <Button
          type="button"
          density="dense"
          class="clear-all-button"
          onclick={clearSearch}
          disabled={searchMoving || bulkBusy}>Clear all</Button
        >
      {/if}
    </form>
  </div>

  <div class="results-actions" role="group" aria-label="Results actions">
    <div class="selection-actions" role="group" aria-label="Result selection">
      <BulkIssueActions
        scope={bulkScope}
        reviewKey={bulkReviewKey}
        origin={page.url.origin}
        base={searchBasePath}
        {loginUrl}
        selectedCount={selection.selectedCount}
        searchDestination={resolve("test-results")}
        restoreFallback={() => tableRegion?.focus({ preventScroll: true })}
        blocked={ruleReview || ruleBusy}
        beforeOpen={prepareReview}
        onbusy={(value) => {
          selectionBusy = value;
        }}
        onreview={(value) => {
          selectionReview = value;
        }}
        oncomplete={bulkComplete}
        onrefresh={refreshResults}
      />
      <span
        role="status"
        class:empty-selection={!selection.selectedCount &&
          !selection.allMatches}
      >
        {#if selection.selectedCount || selection.allMatches}
          {selection.selectedCount} selected{selection.allMatches
            ? " across the applied search"
            : ""}{selection.exclusions.size
            ? ` (${selection.exclusions.size} excluded)`
            : ""}
        {/if}
      </span>
      {#if selection.selectedCount > 0 || selection.allMatches}
        <Button
          type="button"
          density="dense"
          disabled={searchMoving || bulkBusy || reviewOpen}
          onclick={() => {
            if (!searchMoving && !bulkBusy && !reviewOpen) selection.clear();
          }}>Clear selection</Button
        >
      {/if}
      {#if selectionPage && !selection.allMatches && selection.matchCount > selectionPage.ids.length && selectionPage.capability.allLoadedSelected()}
        <Button
          type="button"
          density="dense"
          disabled={!selectionPage.capability.enabled()}
          onclick={selectionPage.capability.toggleAllMatches}
          >Select all {selection.matchCount} matches</Button
        >
      {/if}
    </div>
    <div class="rule-actions">
      <CreateAttachmentRule
        scope={ruleScope}
        {familyLabel}
        reviewKey={datasetKey}
        origin={page.url.origin}
        base={searchBasePath}
        {loginUrl}
        blocked={selectionReview || selectionBusy}
        beforeOpen={prepareReview}
        onbusy={(value) => {
          ruleBusy = value;
        }}
        onreview={(value) => {
          ruleReview = value;
        }}
        oncomplete={showBulkSuccess}
      />
    </div>
  </div>
  <div role="status" aria-atomic="true" class="bulk-success-status">
    {#each bulkSuccess ? [bulkSuccess] : [] as notice (notice)}
      <p class="bulk-success-toast">{notice.message}</p>
    {/each}
  </div>

  <dialog
    id={filterDrawerId}
    class="search-filter-panel"
    aria-labelledby={filterDrawerTitleId}
    open={filterDrawerOpen}
    onkeydown={handleFilterDrawerKeydown}
  >
    <header class="filter-panel-header">
      <h2 id={filterDrawerTitleId}>Test result filters</h2>
      <Button
        type="button"
        density="dense"
        aria-label="Close filters"
        onclick={restoreFilterDrawerFocus}>Close</Button
      >
    </header>
    <div class="filter-panel-body" bind:this={filterDrawerBody}>
      {#if draftProblems.length > 0}
        <div
          class="state-message error-message filter-draft-errors"
          role="alert"
        >
          <h2>Invalid filter draft</h2>
          <ul>
            {#each draftProblems as problem (problem)}<li>
                {problem}
              </li>{/each}
          </ul>
          <p>
            No request was sent. Correct the filter values before searching.
          </p>
          {#if draftFamilyValidationFailed}
            <button
              class="retry-button"
              type="button"
              disabled={familyRefreshPending}
              onclick={refreshFamilies}>Retry</button
            >
          {/if}
        </div>
      {/if}
      <section class="created-section" aria-labelledby="search-created-label">
        <h3 id="search-created-label" class="filter-heading">Created</h3>
        <div class="date-bounds">
          {#each dateBounds as { key, label } (key)}
            <div
              class="filter-control"
              data-search-filter-key={key}
              class:filter-group-highlighted={highlightedFilterKey === key}
            >
              <label for="filter-{key}">{label}</label>
              <input
                id="filter-{key}"
                name={key}
                type="datetime-local"
                step="1"
                aria-describedby="search-created-note"
                value={datePickerValue(draftValues[key])}
                oninput={(event) =>
                  setDateBound(key, event.currentTarget.value)}
              />
              {#if draftValues[key]}
                {#if !datePickerValue(draftValues[key])}
                  <span class="filter-hint"
                    >Current value: <code>{draftValues[key]}</code></span
                  >
                {/if}
                <button
                  type="button"
                  class="clear-date"
                  onclick={() => setDateBound(key, "")}
                  >Clear {label.toLowerCase()} date</button
                >
              {/if}
            </div>
          {/each}
        </div>
        <p id="search-created-note" class="filter-hint">
          All times are in UTC.
        </p>
      </section>

      {@render choices("families", familyOptions)}

      {@render selectionLookup("artefacts", "Artefact")}

      <fieldset
        class="filter-control advanced-control"
        data-search-filter-key="artefact_stages"
        class:filter-group-highlighted={highlightedFilterKey ===
          "artefact_stages"}
      >
        <legend class="filter-heading">Stage</legend>
        <div class="choice-list">
          {#each stageOptions as stage (stage)}
            <label>
              <Checkbox
                name="artefact_stages"
                value={stage}
                checked={draftAdvanced.artefact_stages.includes(stage)}
                onchange={(event) =>
                  toggleStage(stage, event.currentTarget.checked)}
              />
              {stage === "" ? "(none)" : stage}
            </label>
          {/each}
          <label>
            <Checkbox
              id="filter-other-stage"
              checked={customStageOpen}
              onchange={(event) => {
                customStageOpen = event.currentTarget.checked;
                if (!customStageOpen) stageEntryText = "";
              }}
            />
            Other
          </label>
          {#if customStageOpen}
            <div class="inline-entry other-stage-entry">
              <TextInput
                id="filter-stage-entry"
                aria-label="Custom stage"
                density="dense"
                autocomplete="off"
                bind:value={stageEntryText}
                onkeydown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addExactStage();
                  }
                }}
              />
              <Button
                type="button"
                density="dense"
                onclick={addExactStage}
                disabled={!stageEntryText.trim()}>Add</Button
              >
            </div>
          {/if}
        </div>
        <p class="filter-hint">
          Note: (none) matches an explicitly empty stage.
        </p>
      </fieldset>

      <div
        class="filter-control"
        data-search-filter-key="artefact_is_archived"
        class:filter-group-highlighted={highlightedFilterKey ===
          "artefact_is_archived"}
      >
        <label class="filter-heading" for="filter-artefact-is-archived"
          >Archived</label
        >
        <Select
          id="filter-artefact-is-archived"
          name="artefact_is_archived"
          density="dense"
          value={draftAdvanced.artefact_is_archived === null
            ? ""
            : String(draftAdvanced.artefact_is_archived)}
          onchange={(event) =>
            setBooleanFilter("artefact_is_archived", event.currentTarget.value)}
        >
          <option value="">Any</option>
          <option value="false">No</option>
          <option value="true">Yes</option>
        </Select>
      </div>

      {@render selectionLookup("test_cases", "Test Case")}

      <fieldset
        class="filter-control advanced-control"
        data-search-filter-key="test_execution_statuses"
        class:filter-group-highlighted={highlightedFilterKey ===
          "test_execution_statuses"}
      >
        <legend class="filter-heading">Execution Status</legend>
        <div class="choice-list">
          {#each executionStatuses as status (status)}
            <label>
              <Checkbox
                name="test_execution_statuses"
                value={status}
                checked={draftAdvanced.test_execution_statuses.includes(status)}
                onchange={(event) =>
                  toggleExecutionStatus(status, event.currentTarget.checked)}
              />
              {status.charAt(0) +
                status.slice(1).toLowerCase().replaceAll("_", " ")}
            </label>
          {/each}
          {#each draftAdvanced.test_execution_statuses.filter((status) => !executionStatuses.includes(status as (typeof executionStatuses)[number])) as status (status)}
            <label>
              <Checkbox
                checked
                onchange={(event) =>
                  toggleExecutionStatus(
                    status as (typeof executionStatuses)[number],
                    event.currentTarget.checked,
                  )}
              />
              Unsupported: {status}
            </label>
          {/each}
        </div>
      </fieldset>

      <div
        class="filter-control"
        data-search-filter-key="rerun_is_requested"
        class:filter-group-highlighted={highlightedFilterKey ===
          "rerun_is_requested"}
      >
        <label class="filter-heading" for="filter-rerun-is-requested"
          >Rerun Requested</label
        >
        <Select
          id="filter-rerun-is-requested"
          name="rerun_is_requested"
          density="dense"
          value={draftAdvanced.rerun_is_requested === null
            ? ""
            : String(draftAdvanced.rerun_is_requested)}
          onchange={(event) =>
            setBooleanFilter("rerun_is_requested", event.currentTarget.value)}
        >
          <option value="">Any</option>
          <option value="false">No</option>
          <option value="true">Yes</option>
        </Select>
      </div>

      <div
        class="filter-control"
        data-search-filter-key="execution_is_latest"
        class:filter-group-highlighted={highlightedFilterKey ===
          "execution_is_latest"}
      >
        <label class="filter-heading" for="filter-execution-is-latest"
          >Latest Execution</label
        >
        <Select
          id="filter-execution-is-latest"
          name="execution_is_latest"
          density="dense"
          value={draftAdvanced.execution_is_latest === null
            ? ""
            : String(draftAdvanced.execution_is_latest)}
          onchange={(event) =>
            setBooleanFilter("execution_is_latest", event.currentTarget.value)}
        >
          <option value="">Any</option>
          <option value="false">No</option>
          <option value="true">Yes</option>
        </Select>
      </div>

      {@render choices("test_result_statuses", resultStatusOptions)}

      {@render textFilter("artefact_tracks", "Track")}

      {@render textFilter("artefact_versions", "Version")}

      {@render selectionLookup("environments", "Environment")}

      {@render selectionLookup("test_plans", "Test Plan")}

      {@render textFilter("template_ids", "Template ID")}

      {@render idFilter("issues", "Issues", "Issue", "issue")}

      {@render idFilter("reviewer_ids", "Reviewers", "Reviewer", "reviewer")}

      <section
        class="filter-control metadata-control"
        aria-labelledby="search-metadata-heading"
        data-search-filter-key="execution_metadata"
        class:filter-group-highlighted={highlightedFilterKey ===
          "execution_metadata"}
      >
        <h3 id="search-metadata-heading" class="filter-heading">
          Execution Metadata
        </h3>
        <SearchMetadataEditor
          bind:value={draftAdvanced.execution_metadata}
          onedit={() => editDraft("execution_metadata")}
        />
      </section>
    </div>
  </dialog>

  {#if unapplied}
    <p class="draft-notice" role="status">
      {rows.length > 0
        ? "Results for previous query. Search to apply your changes."
        : "Changes not applied. Search to update results."}
    </p>
  {/if}
  {#if draftProblems.length > 0 && !filterDrawerOpen}
    <div class="state-message error-message" role="alert">
      <h2>Invalid filter draft</h2>
      <ul>
        {#each draftProblems as problem (problem)}<li>{problem}</li>{/each}
      </ul>
      <p>No request was sent. Correct the filter values before searching.</p>
    </div>
  {/if}

  {#if familyRefreshPending && unknownUrlFamilies.length > 0}
    <p class="state-message" role="status" aria-live="polite">
      Refreshing the family list…
    </p>
  {:else if isInvalid}
    <div
      class="state-message error-message"
      role="alert"
      aria-labelledby="url-error-title"
    >
      <h2 id="url-error-title">Invalid search page URL</h2>
      <ul>
        {#each problems as problem (problem)}
          <li>{problem}</li>
        {/each}
      </ul>
      <p>
        No request was sent. Correct the page, page_size, and filter values in
        the URL, or clear all filters.
      </p>
      {#if familyValidationProblem.length > 0}
        <button
          class="retry-button"
          type="button"
          disabled={familyRefreshPending}
          onclick={retry}>Retry</button
        >
      {/if}
    </div>
  {:else}
    <div class="grid-region" aria-busy={isLoading}>
      {#if isFailed}
        <div class="state-message error-message" role="alert">
          {#if resultsFailure === "login-required"}
            <p>You need to be logged in to search test results.</p>
            <!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
            <a class="login-link" href={loginUrl}>Log in</a>
          {:else if resultsFailure === "forbidden"}
            <p>
              You don't have permission to view these test results. Contact an
              administrator if this is a mistake.
            </p>
            <button class="retry-button" type="button" onclick={retry}
              >Retry</button
            >
          {:else if resultsFailure === "session-check"}
            <p>
              We couldn't verify your session. Check your connection and try
              again.
            </p>
            <button class="retry-button" type="button" onclick={retry}
              >Retry</button
            >
          {:else}
            <p>
              Test results could not be loaded. Check your connection and try
              again.
            </p>
            <button class="retry-button" type="button" onclick={retry}
              >Retry</button
            >
          {/if}
        </div>
      {:else if isLoading || rows.length > 0 || refreshingResults}
        <div
          class="grid-wrapper"
          role="region"
          aria-label="Search results table"
          inert={isLoading}
          use:trackColumnWidthActions
          use:cleanupGridPersistence
        >
          <SvGrid
            data={rows}
            {columns}
            loading={isLoading}
            loadingOverlay
            containerHeight="100%"
            fitColumns
            getRowId={(row) => String(row.id)}
            sortable={false}
            filterable={false}
            filterMode="none"
            showGlobalFilter={false}
            showColumnFilters={false}
            showFilterRow={false}
            showPagination={false}
            pageable={false}
            selectionMode="row"
            showRowSelection
            selectionBar={false}
            rowSelectionModel={selectionPage?.model}
            contextMenu={false}
            virtualization
            columnVirtualization={false}
            columnResize
            onColumnResize={handleColumnResize}
            onApiReady={handleApiReady}
            enableRowHover
            rowResize={false}
          />
        </div>
      {/if}
      {#if currentResponse && rows.length === 0}
        <p class="state-message" role="status">
          No test results match the applied filters.
        </p>
      {/if}
    </div>

    {#if currentResponse && range}
      <nav class="pager" aria-label="Test result pages">
        <span class="range" role="status" aria-live="polite">
          {searchPageRangeLabel(range)}
          {#if rows.length > 0}
            · Ordered newest first{/if}
        </span>
        <div class="pager-controls">
          <button
            class="pager-button"
            type="button"
            aria-label="Previous page"
            onclick={() => navigateToPage(pageState.page - 1)}
            disabled={pageState.page <= 1}>Previous</button
          >
          <ul class="pager-pages" aria-label="Page numbers">
            {#each pageItems as item, index (index)}
              {#if item === "gap"}
                <li class="pager-gap" aria-hidden="true">…</li>
              {:else}
                <li>
                  <button
                    class="pager-button"
                    type="button"
                    aria-label="Page {item}"
                    aria-current={item === pageState.page ? "page" : undefined}
                    disabled={item === pageState.page}
                    onclick={() => navigateToPage(item)}>{item}</button
                  >
                </li>
              {/if}
            {/each}
          </ul>
          <button
            class="pager-button"
            type="button"
            aria-label="Next page"
            onclick={() => navigateToPage(pageState.page + 1)}
            disabled={totalPages === 0 || pageState.page >= totalPages}
            >Next</button
          >
        </div>
        {#if totalPages > 0}
          <form class="pager-jump" novalidate onsubmit={submitPageJump}>
            <label for="search-page-jump">Go to page</label>
            <input
              id="search-page-jump"
              class="pager-jump-input"
              type="number"
              min="1"
              max={totalPages}
              step="1"
              inputmode="numeric"
              bind:value={jumpValue}
            />
            <span>of {totalPages}</span>
            <button
              class="pager-button"
              type="submit"
              disabled={jumpTarget === null || jumpTarget === pageState.page}
              >Go</button
            >
          </form>
        {/if}
        <label class="page-size-label" for="search-page-size">
          Results per page
          <select
            id="search-page-size"
            value={pageState.pageSize}
            onchange={changePageSize}
          >
            <option value={25}>25</option>
            <option value={50}>50</option>
            <option value={100}>100</option>
          </select>
        </label>
      </nav>
    {/if}
  {/if}

  {#if navigationError}
    <p class="state-message error-message" role="alert">
      Could not update the search URL. Please try again.
    </p>
  {/if}
</section>

<SearchGridValueDialog
  values={valueSelection?.values ?? null}
  onclose={closeValues}
/>

<SearchResultDetails
  result={detailsResult}
  active={selectedDetails !== null}
  loading={detailsLoading}
  error={detailsError}
  families={data.artefactFamilies}
  basePath={searchBasePath}
  onclose={closeDetails}
  onretry={() => {
    if (selectedDetails)
      void loadDetails(selectedDetails.resultId, selectedDetails.trigger);
  }}
/>

<style>
  .search-loading-status {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  .results-page {
    display: flex;
    flex-direction: column;
    min-width: 0;
    height: calc(100vh - 3rem);
    height: calc(100dvh - 3rem);
    min-height: 0;
  }

  .page-title {
    flex: 0 0 auto;
    font-size: 1.75rem;
    font-weight: 500;
    margin: 0 0 0.75rem;
  }

  .filter-toolbar,
  .filter-actions {
    display: flex;
    flex: 0 0 auto;
    flex-wrap: wrap;
    gap: 0.5rem;
  }

  .filter-toolbar {
    margin-bottom: 0.5rem;
  }

  .results-actions {
    flex: 0 0 auto;
    margin-bottom: 0.5rem;
  }

  .bulk-success-status {
    position: fixed;
    inset-block-start: 1rem;
    inset-inline-end: 1rem;
    z-index: 20;
    max-inline-size: min(24rem, calc(100% - 2rem));
    pointer-events: none;
  }
  .bulk-success-toast {
    margin: 0;
    padding: 0.75rem 1rem;
    background: var(--lp-color-background-default);
    color: var(--lp-color-text-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }

  .results-actions,
  .selection-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
  }

  .selection-actions {
    position: relative;
    min-width: 0;
    font-size: 0.875rem;
  }

  .empty-selection {
    position: absolute;
  }

  .rule-actions {
    margin-inline-start: auto;
  }

  .search-filter-panel {
    --filter-panel-top: 0px;
    position: fixed;
    inset: var(--filter-panel-top) 0 auto auto;
    z-index: 20;
    box-sizing: border-box;
    width: min(33.5rem, 100vw);
    height: calc(100dvh - var(--filter-panel-top));
    max-width: none;
    max-height: none;
    margin: 0;
    padding: 0;
    border: 0;
    color: var(--lp-color-text-default, #222);
    background: var(--lp-color-background-default, #fff);
    box-shadow: -0.25rem 0 1rem #0002;
  }

  .search-filter-panel[open] {
    display: flex;
    flex-direction: column;
  }

  @media (width > 68rem) {
    /* Wrap chips before the drawer so the next chip remains clickable. */
    .filters-open :global(.applied-filters) {
      max-width: calc(100% - 33.5rem);
    }
  }

  .filter-panel-header {
    display: flex;
    flex: 0 0 auto;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    padding: 1rem 1.25rem;
    border-bottom: 1px solid var(--lp-color-border-default, #ccc);
  }

  .filter-panel-header h2 {
    margin: 0;
    font-size: 1.75rem;
    font-weight: 400;
  }

  .filter-panel-body {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    flex: 1 1 auto;
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
    padding: 0.75rem 1.25rem 1rem;
  }

  .filter-hint {
    margin: 0;
    color: var(--lp-color-text-muted, #666);
    font-size: 0.8125rem;
    line-height: 1.4;
  }

  .filter-panel-body > .filter-control,
  .created-section {
    min-width: 0;
    padding: 0 0 0.75rem;
    border-bottom: 1px solid var(--lp-color-border-default, #ccc);
  }

  .filter-heading {
    margin: 0;
    padding: 0;
    font-size: 0.95rem;
    font-weight: 500;
    line-height: 1.4;
  }

  legend.filter-heading {
    margin-bottom: 0.25rem;
  }

  .date-bounds {
    display: grid;
    gap: 0.5rem;
    margin-top: 0.25rem;
  }

  .clear-date {
    align-self: flex-start;
    font: inherit;
  }

  .filter-control {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.875rem;
  }

  .filter-control input:not([type="checkbox"]):not([type="radio"]) {
    box-sizing: border-box;
    width: 100%;
    min-height: 2rem;
    padding: 0.25rem 0.5rem;
    color: var(--lp-color-text-default, #222);
    background: var(--lp-color-background-default, #fff);
    border: 1px solid var(--lp-color-border-default, #ccc);
    border-radius: 0.25rem;
    font: inherit;
  }

  .filter-control > :global(.textarea) {
    width: 100%;
    resize: vertical;
  }

  .advanced-control {
    box-sizing: border-box;
    min-width: 0;
    margin: 0;
    border: 0;
  }

  .choice-list label,
  .selected-ids li {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0.3rem 0;
  }

  .choice-list:has(:global(input[type="checkbox"])) {
    display: flex;
    flex-wrap: wrap;
    column-gap: 0.75rem;
    padding: 0.25rem 0.5rem;
    border: 1px solid var(--lp-color-border-default, #ccc);
  }

  .inline-entry {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }

  .inline-entry :global(.text-input) {
    flex: 1 1 auto;
    min-width: 0;
  }

  .other-stage-entry {
    flex-basis: 100%;
  }

  [data-search-filter-key] {
    transition:
      background-color 200ms ease,
      box-shadow 200ms ease;
  }

  [data-search-filter-key].filter-group-highlighted {
    background-color: var(--lp-color-background-active, #f3f3f3);
    box-shadow:
      0 0 0.25rem 0.125rem
        color-mix(in srgb, var(--lp-color-brand-default, #06c) 45%, transparent),
      0 0 1rem 0.375rem
        color-mix(in srgb, var(--lp-color-brand-default, #06c) 24%, transparent);
  }

  @media (prefers-reduced-motion: reduce) {
    [data-search-filter-key] {
      transition: none;
    }
  }

  .login-link {
    display: inline-block;
    margin-top: 0.25rem;
    color: var(--lp-color-brand-default, #06c);
    font-weight: 500;
  }

  .filter-control input:focus-visible,
  .filter-control button:focus-visible {
    outline: 2px solid var(--lp-color-brand-default, #06c);
    outline-offset: 1px;
  }

  .draft-notice {
    margin: 0 0 0.5rem;
    color: var(--lp-color-text-muted, #666);
    font-size: 0.8125rem;
  }

  .filter-draft-errors {
    margin: 0 0 1rem;
  }

  .grid-region {
    /* Keep sticky grid cells and scrollbars below the non-modal filter panel. */
    isolation: isolate;
    display: flex;
    flex: 1 1 0;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }

  .state-message {
    margin: 1rem 0;
    color: var(--lp-color-text-muted, #666);
  }

  .error-message {
    color: var(--lp-color-text-default, #222);
  }

  .error-message h2 {
    margin: 0 0 0.5rem;
    font-size: 1.125rem;
    font-weight: 500;
  }

  .retry-button,
  .pager-button {
    box-sizing: border-box;
    border: 1px solid var(--lp-color-border-default, #ccc);
    border-radius: 0.25rem;
    background: var(--lp-color-background-default, #fff);
    color: var(--lp-color-text-default, #222);
    cursor: pointer;
    font: inherit;
    min-height: 2rem;
    padding: 0.25rem 0.625rem;
  }

  .retry-button {
    padding: 0.375rem 0.75rem;
  }

  .pager-button[aria-current="page"] {
    background: var(--lp-color-brand-default, #06c);
    border-color: var(--lp-color-brand-default, #06c);
    color: var(--lp-color-text-inverted, #fff);
  }

  .pager-button:disabled {
    cursor: default;
    opacity: 0.55;
  }

  .grid-wrapper {
    flex: 1 1 auto;
    max-width: 100%;
    min-height: 0;
    overflow: auto;
    width: 100%;
  }

  .pager {
    display: flex;
    align-items: center;
    flex: 0 0 auto;
    flex-wrap: wrap;
    gap: 0.75rem;
    margin-top: 0.75rem;
  }

  .range {
    display: flex;
    align-items: center;
    margin-right: auto;
    color: var(--lp-color-text-muted, #666);
    font-size: 0.875rem;
  }

  .pager-controls,
  .pager-pages,
  .pager-jump {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    min-width: 0;
    max-width: 100%;
  }

  .pager-pages {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .pager-gap {
    padding: 0 0.125rem;
    color: var(--lp-color-text-muted, #666);
  }

  .pager-jump,
  .page-size-label {
    color: var(--lp-color-text-muted, #666);
    font-size: 0.875rem;
  }

  .pager-jump-input {
    width: 4rem;
    min-height: 2rem;
    padding: 0.25rem 0.5rem;
    font: inherit;
    color: var(--lp-color-text-default, #222);
    background: var(--lp-color-background-default, #fff);
    border: 1px solid var(--lp-color-border-default, #ccc);
    border-radius: 0.25rem;
  }

  .pager-jump-input:focus-visible,
  .pager-button:focus-visible,
  .retry-button:focus-visible {
    outline: 2px solid var(--lp-color-brand-default, #06c);
    outline-offset: 1px;
  }

  .page-size-label {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    min-width: 0;
    max-width: 100%;
    margin-left: 0.5rem;
  }

  .page-size-label select {
    min-height: 2rem;
    font: inherit;
  }

  /* Keep the scrollable grid independently usable in the bounded viewport. */
  .grid-wrapper :global(.sv-grid-container) {
    overscroll-behavior-y: auto;
  }

  @media (max-width: 50rem) {
    .range {
      flex-basis: 100%;
    }

    .pager-controls {
      gap: 0.25rem;
    }
  }

  /* Below this width the docked panel can overlap the page-level actions. */
  @media (max-width: 68rem) {
    .filters-open .filter-toolbar {
      position: fixed;
      inset: 0 0 auto;
      z-index: 21;
      box-sizing: border-box;
      min-height: 3rem;
      align-items: center;
      padding: 0.25rem 0.5rem;
      background: var(--lp-color-background-default, #fff);
      border-bottom: 1px solid var(--lp-color-border-default, #ccc);
    }

    .search-filter-panel {
      --filter-panel-top: 3rem;
      width: 100%;
    }
  }
</style>
