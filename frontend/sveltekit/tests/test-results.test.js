// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { resolve } from "node:path";
import { build } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { Window } from "happy-dom";

/** @typedef {import("./test-results-api.js").RequestOptions} RequestOptions */
/** @typedef {{ path: string; options: RequestOptions }} TestRequest */
/** @typedef {(path: string, options: RequestOptions) => Promise<unknown>} ApiHandler */
/** @typedef {import("../src/lib/types/test-results-search-page").TestResultSearchPageRow} SearchPageRow */
/** @typedef {import("../src/lib/types/test-results-search-page").TestResultSearchPageResponse} SearchPage */
/** @typedef {import("../src/lib/types/test-results-search-page-details").SearchPageDetailsResponse} SearchPageDetails */
/**
 * @typedef {object} TestResultsHarness
 * @property {() => void} flushSync
 * @property {typeof import("./test-results-entry.js").mountPage} mountPage
 * @property {TestRequest[]} requests
 * @property {() => void} resetApi
 * @property {() => void} resetAuth
 * @property {() => void} restoreAuthFetch
 * @property {typeof import("./test-results-user.js").setAuthHandler} setAuthHandler
 * @property {string[]} authChecks
 * @property {typeof import("../src/lib/stores/user.svelte").userStore} userStore
 * @property {typeof import("./test-results-api.js").FetchError} FetchError
 * @property {(handler: ApiHandler) => void} setHandler
 * @property {(component: object) => Promise<void>} unmountPage
 * @property {() => string} currentSearchUrl
 * @property {typeof import("./test-results-entry.js").deferNextNavigation} deferNextNavigation
 * @property {(url?: string) => void} resetSearchUrl
 * @property {() => void} searchHistoryBack
 * @property {() => void} searchHistoryForward
 * @property {(params: URLSearchParams) => {page: number; pageSize: number; problems: string[]}} parseSearchPageState
 * @property {(params: URLSearchParams, familyNames?: string[]) => {filters: import("../src/lib/searchPageFilters.ts").SearchFilters; problems: string[]}} parseSearchFilters
 * @property {(row: SearchPageRow, families: import("../src/lib/types/openapi.ts").FamilyResponse[] | null, basePath: string) => string | null} searchRunPath
 * @property {() => import("../src/lib/searchPageFilters.ts").SearchFilters} emptySearchFilters
 * @property {(filters: import("../src/lib/searchPageFilters.ts").SearchFilters, source?: URLSearchParams) => URLSearchParams} serializeSearchFilters
 * @property {(filters: import("../src/lib/searchPageFilters.ts").SearchFilters) => URLSearchParams} searchFilterRequestParams
 * @property {(filters: import("../src/lib/searchPageFilters.ts").SearchFilters) => string[]} validateSearchFilters
 * @property {(value: string) => string} encodeMetadataPart
 * @property {string[]} invalidations
 * @property {(event: {fetch: typeof fetch; depends: (...deps: string[]) => void; parent: () => Promise<{artefactFamilies: import("../src/lib/types/openapi.ts").FamilyResponse[] | null; artefactFamiliesUnauthorized: boolean}>}) => Promise<{apiFamilyNames: string[]; familyNamesError: boolean}>} loadTestResultsPage
 * @property {(count: number, pageSize: number) => number} searchLastPage
 * @property {(currentPage: number, totalPages: number) => (number | "gap")[]} searchPageItems
 * @property {(source: URLSearchParams, page: number) => URLSearchParams} searchPageParams
 * @property {(response: SearchPage) => {start: number; end: number; count: number}} searchPageRange
 * @property {(range: {start: number; end: number; count: number}) => string} searchPageRangeLabel
 * @property {(page: number, pageSize: number) => URLSearchParams} searchPageRequestParams
 * @property {(source: URLSearchParams, pageSize: number) => URLSearchParams} searchPageSizeParams
 * @property {(count: number, pageSize: number) => number} searchTotalPages
 */
/** @type {TestResultsHarness | undefined} */
let harness;
/** @type {Window | undefined} */
let browserWindow;
/** @type {Map<string, PropertyDescriptor | undefined>} */
const originalGlobals = new Map();

before(async () => {
  const buildResult =
    /** @type {{ output: { type: string; code: string }[] }[]} */ (
      /** @type {unknown} */ (
        await build({
          configFile: false,
          logLevel: "silent",
          plugins: [
            svelte({ compilerOptions: { runes: true } }),
            {
              name: "test-results-sveltekit-modules",
              resolveId(id) {
                if (id === "$app/state") return "\0test:$app/state";
                if (id === "$app/navigation") return "\0test:$app/navigation";
                if (id === "$app/paths") return "\0test:$app/paths";
              },
              load(id) {
                if (id === "\0test:$app/state") {
                  return `export { navigating, page } from ${JSON.stringify(resolve("tests/test-results-runtime.svelte.js"))};`;
                }
                if (id === "\0test:$app/navigation") {
                  return `export { testGoto as goto, testInvalidate as invalidate, testBeforeNavigate as beforeNavigate } from ${JSON.stringify(resolve("tests/test-results-runtime.svelte.js"))};`;
                }
                if (id === "\0test:$app/paths") {
                  return `export { testResolve as resolve } from ${JSON.stringify(resolve("tests/test-results-runtime.svelte.js"))};`;
                }
              },
            },
          ],
          resolve: {
            alias: [
              {
                find: "$lib/api/client",
                replacement: resolve("tests/test-results-api.js"),
              },
              { find: "$lib", replacement: resolve("src/lib") },
            ],
          },
          build: {
            write: false,
            lib: { entry: "tests/test-results-entry.js", formats: ["es"] },
            rolldownOptions: { output: { codeSplitting: false } },
          },
        })
      )
    );
  const bundle = buildResult[0]?.output.find((item) => item.type === "chunk");
  assert.ok(bundle, "test results page bundle should be generated");

  browserWindow = new Window({ url: "http://localhost/test-results" });
  for (const name of [
    "window",
    "CSS",
    "document",
    "navigator",
    "customElements",
    "Comment",
    "Text",
    "Node",
    "Element",
    "HTMLElement",
    "HTMLButtonElement",
    "HTMLMediaElement",
    "HTMLDialogElement",
    "Event",
    "MouseEvent",
    "ResizeObserver",
    "MutationObserver",
    "getComputedStyle",
    "requestAnimationFrame",
    "cancelAnimationFrame",
  ]) {
    originalGlobals.set(
      name,
      Object.getOwnPropertyDescriptor(globalThis, name),
    );
    Object.defineProperty(globalThis, name, {
      configurable: true,
      value:
        name === "window" ? browserWindow : Reflect.get(browserWindow, name),
    });
  }

  const importedModule = /** @type {unknown} */ (
    await import(
      `data:text/javascript;base64,${Buffer.from(bundle.code).toString("base64")}`
    )
  );
  harness = /** @type {TestResultsHarness} */ (importedModule);
});

after(async () => {
  harness?.restoreAuthFetch();
  for (const [name, descriptor] of originalGlobals) {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor);
    else Reflect.deleteProperty(globalThis, name);
  }
  if (browserWindow) await browserWindow.happyDOM.abort();
});

/**
 * @param {number} id
 * @param {string} name
 * @returns {SearchPageRow}
 */
function makeRow(id, name) {
  return {
    test_result: {
      id,
      created_at: "2026-01-02T03:04:05+02:00",
      name,
      category: `category-${id}`,
      status: "PASSED",
      template_id: `template-${id}`,
      issues: [],
    },
    test_execution: {
      id: id + 100,
      environment: { name: `lab-${id}` },
      test_plan: `smoke-${id}`,
      status: "PASSED",
      rerun_is_requested: false,
      execution_is_latest: true,
      execution_metadata: [],
    },
    artefact: {
      id: id + 200,
      name: `artefact-${id}`,
      version: `1.${id}`,
      track: `stable-${id}`,
      family: "snap",
      stage: "edge",
      archived: false,
      reviewers: [],
    },
    artefact_build: { architecture: `amd64-${id}` },
  };
}

/** @param {number} id @param {string} name @returns {SearchPageDetails} */
function makeDetails(id, name) {
  return {
    test_result: {
      id,
      name,
      category: `category-${id}`,
      template_id: `template-${id}`,
      status: "PASSED",
      io_log: "",
      issues: [],
    },
    test_execution: {
      id: id + 100,
      status: "PASSED",
      environment: { name: `lab-${id}` },
      test_plan: `smoke-${id}`,
      created_at: "2026-01-02T03:04:05Z",
      execution_metadata: { hardware: [`amd64-${id}`] },
    },
    artefact: {
      id: id + 200,
      name: `artefact-${id}`,
      version: `1.${id}`,
      track: "stable",
      family: "snap",
    },
    artefact_build: { architecture: `amd64-${id}` },
  };
}

/**
 * @param {SearchPageRow[]} rows
 * @param {{limit?: number; offset?: number; count?: number}} [paging]
 * @returns {SearchPage}
 */
function makePage(rows, paging = {}) {
  return {
    limit: paging.limit ?? 50,
    offset: paging.offset ?? 0,
    count: paging.count ?? rows.length,
    test_results: rows,
  };
}

/** @param {number} count @param {number} limit @param {number} offset */
function makeRows(count, limit, offset) {
  return Array.from(
    { length: Math.min(limit, Math.max(0, count - offset)) },
    (_, index) => {
      const id = count - offset - index;
      return makeRow(id, `server-row-${id}`);
    },
  );
}

async function settlePromises() {
  for (let index = 0; index < 10; index += 1) await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
  harness?.flushSync();
}

/** @param {{querySelector: (selector: string) => unknown}} target @param {string} selector */
function clickButton(target, selector) {
  const button = target.querySelector(selector);
  assert.ok(button);
  /** @type {HTMLButtonElement} */ (/** @type {unknown} */ (button)).click();
}

/** @param {ReturnType<typeof mountInDocument>["target"]} target @param {string} field @param {string} value */
async function addExactLookupValue(target, field, value) {
  const input = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (target.querySelector(`[name="${field}"]`))
  );
  assert.ok(input);
  input.value = value;
  dispatchBrowserEvent(input, "input");
  await settlePromises();
  const picker = target.querySelector(`[data-suggestion-field="${field}"]`);
  const add = [...(picker?.querySelectorAll("button") ?? [])].find((button) =>
    button.textContent.trim().startsWith("Add exact value"),
  );
  assert.ok(add);
  add.click();
  await settlePromises();
}

/** @param {ReturnType<typeof mountInDocument>["target"]} target @param {string} value */
async function addExactArtefact(target, value) {
  await addExactLookupValue(target, "artefacts", value);
}

/** @param {ReturnType<typeof mountInDocument>["target"]} target @param {string} field */
function selectedLookupValues(target, field) {
  return [
    ...target.querySelectorAll(`[aria-label="Selected ${field}"] li > span`),
  ].map((item) => item.textContent);
}

/** @param {ReturnType<typeof mountInDocument>["target"]} target */
function selectedArtefacts(target) {
  return selectedLookupValues(target, "artefacts");
}

/** @param {{querySelector: (selector: string) => unknown}} target */
function openFilterDrawer(target) {
  const button = target.querySelector(
    'button[aria-controls="test-result-filter-drawer"]',
  );
  assert.ok(button);
  /** @type {HTMLButtonElement} */ (/** @type {unknown} */ (button)).click();
}

/** @param {unknown} target @param {"input" | "change"} type */
function dispatchBrowserEvent(target, type) {
  assert.ok(browserWindow);
  const eventTarget = /** @type {{dispatchEvent: (event: Event) => void}} */ (
    /** @type {unknown} */ (target)
  );
  eventTarget.dispatchEvent(
    /** @type {Event} */ (
      /** @type {unknown} */ (new browserWindow.Event(type, { bubbles: true }))
    ),
  );
}

/** @param {{artefactFamilies?: import("../src/lib/types/openapi.ts").FamilyResponse[] | null; artefactFamiliesUnauthorized?: boolean; apiFamilyNames?: string[]; familyNamesError?: boolean}} [data] */
function mountInDocument(data = {}) {
  assert.ok(harness);
  assert.ok(browserWindow);
  const target = browserWindow.document.createElement("div");
  browserWindow.document.body.append(target);
  const pageData = {
    artefactFamilies: [],
    artefactFamiliesUnauthorized: false,
    apiFamilyNames: ["snap", "deb", "charm", "image", "solution"],
    familyNamesError: false,
    ...data,
  };
  const component = harness.mountPage(
    /** @type {HTMLElement} */ (/** @type {unknown} */ (target)),
    pageData,
  );
  return { component, target };
}

/** @param {object} component @param {{ remove: () => void }} target */
async function unmountFromDocument(component, target) {
  assert.ok(harness);
  await harness.unmountPage(component);
  target.remove();
}

/** @param {TestRequest | undefined} request @param {{pageSize?: number; offset?: number}} [paging] */
function assertRequest(request, { pageSize = 50, offset = 0 } = {}) {
  assert.ok(request);
  assert.ok(request.options.signal);
  const url = new URL(request.path, "http://localhost/");
  assert.equal(url.pathname, "/test-results/search-page");
  assert.deepEqual(
    [...url.searchParams.entries()],
    [
      ["limit", String(pageSize)],
      ["offset", String(offset)],
      ["include_count", "true"],
    ],
  );
}

function deferred() {
  /** @type {((value: unknown) => void) | undefined} */
  let resolve;
  /** @type {((reason?: unknown) => void) | undefined} */
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return {
    promise,
    /** @param {unknown} value */
    resolve: (value) => {
      if (!resolve) throw new Error("Promise resolver is not set");
      resolve(value);
    },
    /** @param {unknown} reason */
    reject: (reason) => {
      if (!reject) throw new Error("Promise rejecter is not set");
      reject(reason);
    },
  };
}

void test("loads the first server page and preserves server row order", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler(() =>
    Promise.resolve(
      makePage([makeRow(5, "server-newest"), makeRow(2, "server-next")]),
    ),
  );
  const { component, target } = mountInDocument();
  await settlePromises();

  const region = target.querySelector(".results-page");
  assert.ok(region);
  assert.equal(region.getAttribute("aria-busy"), "false");
  assert.equal(target.querySelector("h1")?.textContent.trim(), "Search");
  const grid = target.querySelector(".sv-grid-root");
  assert.ok(grid, target.innerHTML);
  const gridShell = target.querySelector(".sv-grid-shell");
  assert.ok(gridShell);
  assert.match(gridShell.getAttribute("style") ?? "", /height:\s*100%/);
  assert.equal(grid.classList.contains("sv-grid-no-row-hover"), false);
  const resultRows = [...target.querySelectorAll("tbody tr.sv-grid-row")];
  assert.equal(resultRows.length, 2);
  assert.match(resultRows[0].textContent, /server-newest/);
  assert.match(resultRows[0].textContent, /2026-01-02 01:04:05/);
  assert.match(resultRows[1].textContent, /server-next/);
  const headers = [...target.querySelectorAll("thead th")].map((cell) =>
    cell.textContent.trim(),
  );
  assert.deepEqual(headers, [
    "",
    "Actions",
    "Created",
    "Artefact",
    "Test Case",
    "Category",
    "Test Execution ID",
    "Status",
    "Track",
    "Version",
    "Environment / Build Architecture",
    "Test Plan",
  ]);
  assert.equal(
    target.querySelectorAll(".sv-grid-resize-handle[role=separator]").length,
    11,
  );
  assert.equal(target.querySelectorAll('[aria-label^="Filter "]').length, 0);
  assert.equal(target.querySelectorAll('[role="checkbox"]').length, 3);
  assert.equal(resultRows[0].querySelectorAll("button").length, 2);

  const pager = target.querySelector('nav[aria-label="Test result pages"]');
  assert.ok(pager);
  assert.equal(pager.parentElement, region);
  assert.equal(target.querySelector(".pager")?.closest(".grid-wrapper"), null);
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 1–2 of 2 results · Ordered newest first",
  );
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "1",
  );
  assert.equal(
    target
      .querySelector('[aria-label="Previous page"]')
      ?.hasAttribute("disabled"),
    true,
  );
  assert.equal(
    target.querySelector('[aria-label="Next page"]')?.hasAttribute("disabled"),
    true,
  );
  assertRequest(harness.requests[0]);

  await unmountFromDocument(component, target);
});

void test("Run links use configured family routes and the deployment base", async () => {
  assert.ok(harness);
  const mapped = makeRow(5, "routed-case");
  mapped.artefact.family = "custom family";
  const unmapped = makeRow(2, "unmapped-case");
  unmapped.artefact.family = "deb";
  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler(() => Promise.resolve(makePage([mapped, unmapped])));

  const { component, target } = mountInDocument({
    artefactFamilies: [{ name: "custom family" }],
  });
  await settlePromises();

  const link = target.querySelector('a[aria-label="View Run for routed-case"]');
  assert.ok(link);
  assert.equal(
    link.getAttribute("href"),
    "/custom/base/family/custom%20family/205?testExecutionId=105&testResultId=5",
  );
  assert.match(target.textContent, /Run unavailable/);
  const unmappedRow = [...target.querySelectorAll("tbody tr")].find((row) =>
    row.textContent.includes("unmapped-case"),
  );
  assert.ok(unmappedRow);
  assert.equal(unmappedRow.querySelector("a"), null);
  assert.equal(
    harness.requests.length,
    1,
    "rendering links sends no extra request",
  );

  await unmountFromDocument(component, target);
});

void test("optional value columns open a local dialog and restore focus", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl();
  const row = makeRow(5, "value-case");
  row.test_result.issues = [{ id: 7, key: "ISSUE-7", title: "Attachment" }];
  row.artefact.reviewers = [
    { id: 8, name: "Reviewer", launchpad_handle: "user" },
  ];
  row.test_execution.execution_metadata = [
    { category: "device", value: "arm64" },
    { category: "device", value: "amd64" },
  ];
  harness.setHandler(() =>
    Promise.resolve(makePage([row, makeRow(2, "empty-case")])),
  );
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Created column menu"]');
    await settlePromises();
    const choose = [...target.querySelectorAll('button[role="menuitem"]')].find(
      (item) => item.textContent.trim() === "Choose columns",
    );
    assert.ok(choose);
    /** @type {HTMLElement} */ (/** @type {unknown} */ (choose)).click();
    await settlePromises();
    const options = [
      ...target.querySelectorAll(
        '.sv-grid-choose-columns-menu [role="option"]',
      ),
    ];
    assert.deepEqual(
      options.map((item) => item.textContent.trim()),
      [
        "Actions",
        "Created",
        "Family",
        "Artefact",
        "Stage",
        "Archived",
        "Test Case",
        "Category",
        "Test Execution ID",
        "Execution Status",
        "Rerun Requested",
        "Latest Execution",
        "Status",
        "Track",
        "Version",
        "Environment / Build Architecture",
        "Architecture",
        "Environment",
        "Test Plan",
        "Template ID",
        "Issues",
        "Reviewers",
        "Execution Metadata",
      ],
    );
    for (const name of ["Issues", "Reviewers", "Execution Metadata"]) {
      const option = options.find((item) => item.textContent.trim() === name);
      assert.ok(option, name);
      assert.equal(option.getAttribute("aria-selected"), "false");
      /** @type {HTMLElement} */ (/** @type {unknown} */ (option)).click();
      await settlePromises();
    }
    assert.equal(
      target.querySelectorAll("[data-search-value-owner]").length,
      3,
    );
    const cases = /** @type {const} */ ([
      ["issues", /ISSUE-7.*Attachment/s],
      ["reviewers", /Reviewer.*@user/s],
      ["executionMetadata", /arm64.*amd64/s],
    ]);
    for (const [field, content] of cases) {
      const selector = `[data-search-value-owner="5:${field}"]`;
      clickButton(target, selector);
      await settlePromises();
      const dialog = target.querySelector(
        "dialog.search-grid-value-dialog[open]",
      );
      assert.ok(dialog);
      assert.match(dialog.textContent, content);
      if (field === "issues") {
        assert.equal(
          dialog.querySelector('th[scope="row"] a')?.getAttribute("href"),
          "/custom/base/issues/7",
        );
        assert.equal(
          dialog.querySelector("tbody td")?.textContent.trim(),
          "Attachment",
        );
      }
      if (field === "reviewers") {
        assert.equal(
          dialog.querySelector('th[scope="row"]')?.textContent.trim(),
          "Reviewer",
        );
        assert.equal(
          dialog.querySelector("tbody td")?.textContent.trim(),
          "@user",
        );
      }
      if (field === "executionMetadata")
        assert.equal(dialog.querySelectorAll("tbody tr").length, 2);
      const close = [...dialog.querySelectorAll("button")].find(
        (button) => button.textContent.trim() === "Close",
      );
      assert.ok(close);
      close.click();
      await settlePromises();
      assert.equal(
        target.ownerDocument.activeElement,
        target.querySelector(selector),
      );
    }
    assert.equal(
      harness.requests.length,
      1,
      "value dialogs need no extra API requests",
    );
    clickButton(target, '[data-search-value-owner="5:reviewers"]');
    await settlePromises();
    harness.resetSearchUrl("http://localhost/test-results?artefacts=other");
    await settlePromises();
    assert.equal(
      target.querySelector("dialog.search-grid-value-dialog[open]"),
      null,
    );
    assert.equal(
      target.ownerDocument.activeElement,
      target.querySelector(".results-page"),
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("Run path uses API family names, encoded route names, and both IDs", () => {
  assert.ok(harness);
  const row = makeRow(5, "case");
  row.artefact.family = "custom route";
  assert.equal(
    harness.searchRunPath(row, [{ name: "custom route" }], "/custom/base/"),
    "/custom/base/family/custom%20route/205?testExecutionId=105&testResultId=5",
  );
  assert.equal(
    harness.searchRunPath(row, [{ name: "custom route" }], "/"),
    "/family/custom%20route/205?testExecutionId=105&testResultId=5",
  );
  assert.equal(
    harness.searchRunPath(row, [{ name: "another-family" }], ""),
    null,
  );
  assert.equal(harness.searchRunPath(row, null, ""), null);
});

void test("Details fetches on demand and renders complete text without breaking Run", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  const row = makeRow(5, "details-case");
  const details = makeDetails(5, "details-case");
  const log =
    "<script>globalThis.pwned = true</script>\n" + "x".repeat(100_000);
  details.test_result.io_log = log;
  details.test_result.issues = [
    {
      issue: {
        id: 700,
        source: "github",
        project: "org/project",
        key: "ISSUE-700",
        title: "Search detail issue",
        status: "open",
        url: "https://github.com/org/project/issues/700",
      },
    },
  ];
  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler((path) =>
    path === "test-results/search-page/5"
      ? Promise.resolve(details)
      : Promise.resolve(makePage([row])),
  );
  const { component, target } = mountInDocument({
    artefactFamilies: [{ name: "snap" }],
  });
  await settlePromises();

  assert.equal(
    harness.requests.length,
    1,
    "table loading does not fetch Details",
  );
  assert.equal(
    target.querySelector("dialog.search-result-details[open]"),
    null,
  );
  const trigger = /** @type {HTMLButtonElement | null} */ (
    target.querySelector('button[aria-label="View details for details-case"]')
  );
  assert.ok(trigger);
  assert.equal(trigger.getAttribute("aria-haspopup"), "dialog");
  trigger.click();
  await settlePromises();

  assert.equal(harness.requests.length, 2);
  assert.equal(harness.requests[1]?.path, "test-results/search-page/5");
  assert.equal(harness.requests[1]?.options.signal?.aborted, false);
  const dialog = /** @type {HTMLDialogElement | null} */ (
    target.querySelector("dialog.search-result-details[open]")
  );
  assert.ok(dialog, target.innerHTML);
  assert.match(dialog.textContent, /template-5/);
  assert.match(dialog.textContent, /Snap Testing/);
  assert.match(dialog.textContent, /Search detail issue/);
  assert.equal(
    dialog
      .querySelector('a[aria-label="View issue ISSUE-700"]')
      ?.getAttribute("href"),
    "https://github.com/org/project/issues/700",
  );
  assert.equal(
    dialog
      .querySelector('a[aria-label="View Run for details-case"]')
      ?.getAttribute("href"),
    "/custom/base/family/snap/205?testExecutionId=105&testResultId=5",
  );
  assert.equal(dialog.querySelector("script"), null);
  assert.equal(dialog.querySelector("pre")?.textContent, log);
  assert.equal(
    target
      .querySelector('a[aria-label="View Run for details-case"]')
      ?.getAttribute("href"),
    "/custom/base/family/snap/205?testExecutionId=105&testResultId=5",
  );

  const close = [...dialog.querySelectorAll("button")].find(
    (button) => button.textContent.trim() === "Close",
  );
  assert.ok(close);
  close.click();
  await settlePromises();
  assert.equal(dialog.open, false);
  assert.equal(browserWindow.document.activeElement, trigger);
  assert.equal(harness.requests.length, 2, "closing does not fetch or search");

  await unmountFromDocument(component, target);
});

void test("Details errors can be retried without an eager table request", async () => {
  assert.ok(harness);
  const details = makeDetails(8, "retry-case");
  let detailAttempts = 0;
  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler((path) => {
    if (path === "test-results/search-page/8") {
      detailAttempts += 1;
      return detailAttempts === 1
        ? Promise.reject(new Error("temporary details failure"))
        : Promise.resolve(details);
    }
    return Promise.resolve(makePage([makeRow(8, "retry-case")]));
  });
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  clickButton(target, 'button[aria-label="View details for retry-case"]');
  await settlePromises();
  let dialog = target.querySelector("dialog.search-result-details[open]");
  assert.ok(dialog);
  assert.match(dialog.textContent, /Could not load result details/);
  const retry = [...dialog.querySelectorAll("button")].find(
    (button) => button.textContent.trim() === "Retry",
  );
  assert.ok(retry);
  retry.click();
  await settlePromises();

  dialog = target.querySelector("dialog.search-result-details[open]");
  assert.ok(dialog);
  assert.match(dialog.textContent, /category-8/);
  assert.equal(detailAttempts, 2);
  assert.equal(harness.requests.length, 3);

  await unmountFromDocument(component, target);
});

void test("late Details responses are ignored after Search navigation", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  const lateDetails = deferred();
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=1&page_size=50");
  harness.setHandler((path) => {
    if (path === "test-results/search-page/5") return lateDetails.promise;
    const offset = Number(
      new URL(path, "http://localhost/").searchParams.get("offset"),
    );
    return Promise.resolve(
      makePage([makeRow(offset === 0 ? 5 : 2, `page-${offset}`)], {
        limit: 50,
        offset,
        count: 51,
      }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();
  clickButton(target, 'button[aria-label="View details for page-0"]');
  await settlePromises();
  const detailRequest = harness.requests.find(
    ({ path }) => path === "test-results/search-page/5",
  );
  assert.ok(detailRequest);

  harness.resetSearchUrl("http://localhost/test-results?page=2&page_size=50");
  await settlePromises();
  assert.equal(detailRequest.options.signal?.aborted, true);
  assert.equal(
    target.querySelector("dialog.search-result-details[open]"),
    null,
  );
  assert.equal(
    browserWindow.document.activeElement,
    target.querySelector(".results-page"),
  );

  lateDetails.resolve(makeDetails(5, "stale-details"));
  await settlePromises();
  assert.doesNotMatch(target.textContent, /stale-details/);
  assert.match(target.textContent, /page-50/);

  await unmountFromDocument(component, target);
});

void test("requests an applied page URL with only server paging parameters", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=3&page_size=25");
  harness.setHandler((path) => {
    const url = new URL(path, "http://localhost/");
    return Promise.resolve(
      makePage(
        makeRows(
          57,
          Number(url.searchParams.get("limit")),
          Number(url.searchParams.get("offset")),
        ),
        {
          limit: Number(url.searchParams.get("limit")),
          offset: Number(url.searchParams.get("offset")),
          count: 57,
        },
      ),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  assertRequest(harness.requests[0], { pageSize: 25, offset: 50 });
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 51–57 of 57 results · Ordered newest first",
  );
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "3",
  );

  await unmountFromDocument(component, target);
});

void test("invalid, duplicate, unsupported, and unsafe URL paging state sends no request", async () => {
  assert.ok(harness);
  const invalidUrls = [
    "?page=0",
    "?page=1tail",
    "?page=9007199254740992",
    "?page=900719925474099&page_size=100",
    "?page_size=10",
    "?page=1&page=2",
    "?page_size=25&page_size=50",
    "?families=unknown",
    "?test_result_statuses=UNKNOWN",
    "?from_date=not-a-date",
    "?from_date=2026-02-02T00%3A00%3A00Z&until_date=2026-02-01T00%3A00%3A00Z",
    "?unsupported_filter=value",
    "?artefacts=",
    "?artefact_is_archived=TRUE",
    "?execution_is_latest=true&execution_is_latest=false",
    "?issues=0",
    "?issues=any&issues=42",
    "?reviewer_ids=9007199254740992",
    "?execution_metadata=not-json",
    "?execution_metadata=",
    "?assignee_ids=any",
  ];
  for (const query of invalidUrls) {
    harness.resetApi();
    harness.resetSearchUrl(`http://localhost/test-results${query}`);
    const { component, target } = mountInDocument();
    await settlePromises();
    assert.equal(harness.requests.length, 0, query);
    const alert = target.querySelector('[role="alert"]');
    assert.ok(alert, query);
    assert.match(alert.textContent, /No request was sent/);
    await unmountFromDocument(component, target);
  }
});

void test("page navigation pushes history; size changes reset page one", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=1&page_size=25");
  harness.setHandler((_path) => {
    const params = new URL(_path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(
      makePage(makeRows(56, limit, offset), { limit, offset, count: 56 }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  clickButton(target, '[aria-label="Next page"]');
  await settlePromises();
  assertRequest(harness.requests[1], { pageSize: 25, offset: 25 });
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 26–50 of 56 results · Ordered newest first",
  );

  harness.searchHistoryBack();
  await settlePromises();
  assertRequest(harness.requests[2], { pageSize: 25, offset: 0 });
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "1",
  );
  harness.searchHistoryForward();
  await settlePromises();
  assertRequest(harness.requests[3], { pageSize: 25, offset: 25 });
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "2",
  );

  const pageSize = target.querySelector("#search-page-size");
  assert.ok(pageSize);
  assert.ok(browserWindow);
  const pageSizeSelect = /** @type {HTMLSelectElement} */ (
    /** @type {unknown} */ (pageSize)
  );
  pageSizeSelect.value = "100";
  pageSizeSelect.dispatchEvent(
    /** @type {Event} */ (
      /** @type {unknown} */ (
        new browserWindow.Event("change", { bubbles: true })
      )
    ),
  );
  await settlePromises();
  assertRequest(harness.requests[4], { pageSize: 100, offset: 0 });
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "1",
  );
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 1–56 of 56 results · Ordered newest first",
  );
  const searchUrl = target.querySelector(".results-page");
  assert.ok(searchUrl);
  assert.equal(searchUrl.getAttribute("aria-busy"), "false");

  await unmountFromDocument(component, target);
});

void test("out-of-range pages replace the URL with the last valid page and refetch", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=8&page_size=25");
  harness.setHandler((_path) => {
    const params = new URL(_path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(
      makePage(makeRows(57, limit, offset), { limit, offset, count: 57 }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.equal(harness.requests.length, 2);
  assertRequest(harness.requests[0], { pageSize: 25, offset: 175 });
  assertRequest(harness.requests[1], { pageSize: 25, offset: 50 });
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "3",
  );
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 51–57 of 57 results · Ordered newest first",
  );
  harness.searchHistoryBack();
  await settlePromises();
  assert.equal(
    harness.requests.length,
    2,
    "out-of-range correction replaces rather than pushes history",
  );
  assert.equal(
    target.querySelector('[aria-current="page"]')?.textContent.trim(),
    "3",
  );

  await unmountFromDocument(component, target);
});

void test("empty results keep the range and pager available", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results");
  harness.setHandler(() => Promise.resolve(makePage([], { count: 0 })));
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.match(
    target.textContent,
    /No test results match the applied filters\./,
  );
  assert.equal(target.querySelector(".sv-grid-root"), null);
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 0–0 of 0 results",
  );
  assert.ok(target.querySelector('nav[aria-label="Test result pages"]'));
  assert.equal(target.querySelector(".pager-jump"), null);
  assert.equal(
    target
      .querySelector('[aria-label="Previous page"]')
      ?.hasAttribute("disabled"),
    true,
  );
  assert.equal(
    target.querySelector('[aria-label="Next page"]')?.hasAttribute("disabled"),
    true,
  );

  await unmountFromDocument(component, target);
});

void test("an empty deep link is replaced with canonical page one", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=7&page_size=25");
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    return Promise.resolve(
      makePage([], {
        limit: Number(params.get("limit")),
        offset: Number(params.get("offset")),
        count: 0,
      }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.equal(harness.requests.length, 2);
  assertRequest(harness.requests[0], { pageSize: 25, offset: 150 });
  assertRequest(harness.requests[1], { pageSize: 25, offset: 0 });
  const correctedUrl = harness.currentSearchUrl();
  assert.equal(
    new URL(correctedUrl).searchParams.get("page"),
    "1",
    `${correctedUrl}: ${JSON.stringify(harness.requests.map(({ path }) => path))}`,
  );
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 0–0 of 0 results",
  );
  harness.searchHistoryBack();
  await settlePromises();
  assert.equal(
    harness.requests.length,
    2,
    "empty correction replaces the deep-link history entry",
  );

  await unmountFromDocument(component, target);
});

void test("loading, failure, and retry show no stale pager and retry the current URL", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=2&page_size=25");
  let attempts = 0;
  harness.setHandler((_path) => {
    attempts += 1;
    return attempts === 1
      ? Promise.reject(new Error("backend unavailable"))
      : Promise.resolve(
          makePage([makeRow(7, "after-retry")], {
            limit: 25,
            offset: 25,
            count: 26,
          }),
        );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.ok(target.querySelector('[role="alert"]'));
  assert.match(target.textContent, /could not be loaded/i);
  assert.equal(target.querySelector(".pager"), null);
  assert.equal(target.querySelector(".sv-grid-root"), null);
  clickButton(target, ".retry-button");
  await settlePromises();

  assertRequest(harness.requests[0], { pageSize: 25, offset: 25 });
  assertRequest(harness.requests[1], { pageSize: 25, offset: 25 });
  assert.equal(harness.requests[0]?.options.signal?.aborted, true);
  assert.match(
    target.querySelector("tbody tr")?.textContent ?? "",
    /after-retry/,
  );
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 26–26 of 26 results · Ordered newest first",
  );

  await unmountFromDocument(component, target);
});

void test("count missing, null, negative, or unsafe is treated as an invalid response", async () => {
  assert.ok(harness);
  const invalidCounts = [undefined, null, -1, Number.MAX_SAFE_INTEGER + 1];
  for (const count of invalidCounts) {
    harness.resetApi();
    harness.resetSearchUrl();
    harness.setHandler(() =>
      Promise.resolve({
        limit: 50,
        offset: 0,
        count,
        test_results: [],
      }),
    );
    const { component, target } = mountInDocument();
    await settlePromises();
    assert.ok(target.querySelector('[role="alert"]'));
    assert.equal(target.querySelector(".pager"), null);
    assert.equal(target.querySelector(".sv-grid-root"), null);
    await unmountFromDocument(component, target);
  }
});

void test("stale page responses cannot replace the active URL's rows", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=1&page_size=25");
  const oldPage = deferred();
  let secondRequest = false;
  harness.setHandler((path) => {
    const offset = Number(
      new URL(path, "http://localhost/").searchParams.get("offset"),
    );
    if (offset === 25) {
      secondRequest = true;
      return oldPage.promise;
    }
    return Promise.resolve(
      makePage([makeRow(100 - offset, `active-page-${offset}`)], {
        limit: 25,
        offset,
        count: 50,
      }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  const grid = target.querySelector(".sv-grid-root");
  assert.ok(grid);
  clickButton(target, '[aria-label="Next page"]');
  await settlePromises();
  assert.equal(secondRequest, true);
  assert.match(target.textContent, /Loading test results/);
  assert.ok(target.querySelector(".sv-grid-loading-overlay"));
  assert.ok(target.querySelector(".sv-grid-skeleton-row"));
  assert.ok(target.querySelector(".grid-wrapper[inert]"));
  assert.equal(target.querySelector(".sv-grid-root"), grid);
  assert.equal(target.querySelector(".pager"), null);
  assert.equal(target.querySelector("tbody tr"), null);

  harness.searchHistoryBack();
  await settlePromises();
  assert.equal(target.querySelector(".sv-grid-loading-overlay"), null);
  assert.equal(target.querySelector(".grid-wrapper[inert]"), null);
  assert.match(
    target.querySelector("tbody tr")?.textContent ?? "",
    /active-page-0/,
  );
  oldPage.resolve(
    makePage([makeRow(75, "stale-page-2")], {
      limit: 25,
      offset: 25,
      count: 50,
    }),
  );
  await settlePromises();
  assert.match(
    target.querySelector("tbody tr")?.textContent ?? "",
    /active-page-0/,
  );
  assert.doesNotMatch(target.textContent, /stale-page-2/);

  await unmountFromDocument(component, target);
});

void test("page parser, URL preservation, ranges, and compact page windows", () => {
  assert.ok(harness);
  assert.deepEqual(harness.parseSearchPageState(new URLSearchParams()), {
    page: 1,
    pageSize: 50,
    problems: [],
  });
  assert.deepEqual(
    harness.parseSearchPageState(new URLSearchParams("page=3&page_size=25")),
    {
      page: 3,
      pageSize: 25,
      problems: [],
    },
  );
  assert.equal(harness.searchPageRequestParams(3, 25).get("offset"), "50");
  assert.deepEqual(
    [
      ...harness
        .searchPageParams(new URLSearchParams("page_size=25&x=a&x=b"), 4)
        .entries(),
    ],
    [
      ["page_size", "25"],
      ["x", "a"],
      ["x", "b"],
      ["page", "4"],
    ],
  );
  assert.deepEqual(
    [
      ...harness
        .searchPageSizeParams(new URLSearchParams("page=8&other=keep"), 100)
        .entries(),
    ],
    [
      ["page", "1"],
      ["other", "keep"],
      ["page_size", "100"],
    ],
  );
  assert.deepEqual(harness.searchPageItems(5, 6), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(harness.searchPageItems(50, 100), [
    1,
    "gap",
    49,
    50,
    51,
    "gap",
    100,
  ]);
  assert.deepEqual(harness.searchPageItems(1, 100), [1, 2, "gap", 100]);
  assert.deepEqual(harness.searchPageItems(100, 100), [1, "gap", 99, 100]);
  assert.equal(harness.searchTotalPages(57, 25), 3);
  assert.equal(harness.searchLastPage(0, 25), 1);
  const range = harness.searchPageRange(
    makePage(makeRows(57, 25, 50), { limit: 25, offset: 50, count: 57 }),
  );
  assert.deepEqual(range, { start: 51, end: 57, count: 57 });
  assert.equal(
    harness.searchPageRangeLabel(range),
    "Showing 51–57 of 57 results",
  );
});

void test("session-only resize controls remain and no width persistence is introduced", async () => {
  const { readFile } = await import("node:fs/promises");
  const source = await readFile(
    new URL("../src/routes/test-results/+page.svelte", import.meta.url),
    "utf8",
  );
  assert.match(source, /columnResize/);
  assert.match(source, /fitColumns/);
  assert.match(source, /enableRowHover/);
  assert.doesNotMatch(source, /localStorage|sessionStorage/);
});

void test("filter drawer keeps results visible and requires explicit Search to apply drafts", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=2&page_size=25&families=snap&artefact_stages=edge",
  );
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(
      makePage(makeRows(75, limit, offset), { limit, offset, count: 75 }),
    );
  });
  const { component, target } = mountInDocument({
    artefactFamilies: [{ name: "snap" }],
  });
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  const toggle = target.querySelector(
    'button[aria-controls="test-result-filter-drawer"]',
  );
  assert.ok(toggle);
  openFilterDrawer(target);
  await settlePromises();
  const dialog = target.querySelector("dialog#test-result-filter-drawer");
  assert.ok(dialog);
  assert.equal(dialog.hasAttribute("open"), true);
  assert.equal(
    dialog.getAttribute("aria-labelledby"),
    "test-result-filter-title",
  );
  assert.equal(toggle.getAttribute("aria-haspopup"), "dialog");
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  assert.equal(dialog.contains(target.ownerDocument.activeElement), true);
  const created = dialog.querySelector(".created-section");
  assert.ok(created);
  assert.equal(
    created.lastElementChild.textContent.trim(),
    "All times are in UTC.",
  );
  assert.equal(
    created.querySelector('label[for="filter-until_date"]')?.textContent.trim(),
    "Until",
  );
  assert.match(
    dialog.querySelector('[data-search-filter-key="families"]')?.textContent ??
      "",
    /\bSnaps\b/,
  );
  assert.doesNotMatch(
    dialog.querySelector('[data-search-filter-key="families"]')?.textContent ??
      "",
    /Snap Testing/,
  );
  assert.equal(dialog.querySelector('button[type="submit"]'), null);
  assert.deepEqual(
    [...dialog.querySelectorAll(".filter-panel-body > *")].map(
      (group) =>
        group.getAttribute("data-search-filter-key") ??
        group.querySelector("h3")?.textContent.trim(),
    ),
    [
      "Created",
      "families",
      "artefacts",
      "artefact_stages",
      "artefact_is_archived",
      "test_cases",
      "test_execution_statuses",
      "rerun_is_requested",
      "execution_is_latest",
      "test_result_statuses",
      "artefact_tracks",
      "artefact_versions",
      "environments",
      "test_plans",
      "template_ids",
      "issues",
      "reviewer_ids",
      "execution_metadata",
    ],
  );

  const visibleRows = target.querySelectorAll("tbody tr.sv-grid-row");
  assert.ok(visibleRows.length > 0);
  assert.ok(visibleRows.length <= 25);
  assert.equal(target.querySelector(".grid-wrapper")?.closest("dialog"), null);
  assert.match(
    target.querySelector(".range")?.textContent ?? "",
    /of 75 results/,
  );
  assert.ok(target.querySelector('nav[aria-label="Test result pages"]'));

  for (const selector of [
    '[name="families"]',
    '[name="test_result_statuses"]',
    '[name="artefacts"]',
    '[name="artefact_versions"]',
    '[name="artefact_tracks"]',
    '[name="environments"]',
    '[name="test_cases"]',
    '[name="test_plans"]',
    '[name="from_date"]',
    '[name="until_date"]',
    '[name="template_ids"]',
    '[name="artefact_stages"][value=""]',
    '[name="artefact_stages"][value="edge"]',
    '[name="test_execution_statuses"]',
    '[name="artefact_is_archived"]',
    '[name="rerun_is_requested"]',
    '[name="execution_is_latest"]',
    '[name="issues-mode"]',
    '[name="reviewer_ids-mode"]',
    '[name="metadata-category"]',
    '[name="metadata-value"]',
  ]) {
    assert.ok(dialog.querySelector(selector), `drawer contains ${selector}`);
  }
  assert.equal(
    /** @type {HTMLInputElement} */ (
      /** @type {unknown} */ (
        dialog.querySelector('[name="artefact_stages"][value="edge"]')
      )
    ).checked,
    true,
  );
  assert.equal(
    dialog.querySelector('[name="artefact_stages"][value="stable"]'),
    null,
  );
  assert.doesNotMatch(dialog.textContent, /not configured/);

  clickButton(target, '[aria-label="Close filters"]');
  await settlePromises();
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(target.ownerDocument.activeElement, toggle);

  openFilterDrawer(target);
  await settlePromises();
  assert.equal(
    target.querySelector('[data-search-filter-key="artefacts"] textarea'),
    null,
  );
  await addExactArtefact(target, "draft-only");
  assert.equal(harness.requests.length, 1, "draft edits do not fetch");
  assert.equal(
    new URL(harness.currentSearchUrl()).searchParams.has("artefacts"),
    false,
  );
  assert.match(
    target.textContent,
    /Results for previous query\. Search to apply your changes\./,
  );

  assert.ok(browserWindow);
  dialog.dispatchEvent(
    new browserWindow.KeyboardEvent("keydown", {
      key: "Escape",
      bubbles: true,
    }),
  );
  await settlePromises();
  assert.equal(dialog.hasAttribute("open"), false);
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(target.ownerDocument.activeElement, toggle);
  assert.equal(harness.requests.length, 1, "Escape closes without applying");

  openFilterDrawer(target);
  await settlePromises();
  assert.deepEqual(
    selectedArtefacts(target),
    ["draft-only"],
    "closing preserves the unsubmitted draft",
  );
  const statusChoice = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (
      dialog.querySelector('[name="test_result_statuses"][value="FAILED"]')
    )
  );
  assert.equal(statusChoice.type, "checkbox");
  statusChoice.checked = true;
  dispatchBrowserEvent(statusChoice, "change");
  const createdFrom = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (dialog.querySelector('[name="from_date"]'))
  );
  assert.equal(createdFrom.type, "datetime-local");
  createdFrom.value = "2026-01-02T03:04";
  dispatchBrowserEvent(createdFrom, "input");
  await settlePromises();
  assert.equal(harness.requests.length, 1);
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  assert.equal(harness.requests.length, 2);
  const appliedUrl = new URL(harness.currentSearchUrl());
  assert.equal(appliedUrl.searchParams.get("page"), "1");
  assert.equal(appliedUrl.searchParams.get("page_size"), "25");
  assert.equal(appliedUrl.searchParams.get("families"), "snap");
  assert.deepEqual(appliedUrl.searchParams.getAll("artefact_stages"), ["edge"]);
  assert.deepEqual(appliedUrl.searchParams.getAll("artefacts"), ["draft-only"]);
  assert.equal(appliedUrl.searchParams.get("test_result_statuses"), "FAILED");
  assert.equal(
    appliedUrl.searchParams.get("from_date"),
    "2026-01-02T03:04:00Z",
  );
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(
    target.ownerDocument.activeElement,
    toggle,
    "applying Search restores focus after navigation completes",
  );
  await unmountFromDocument(component, target);
});

void test("filter URL parsing and canonical serialization use repeated exact values", () => {
  assert.ok(harness);
  const parsed = harness.parseSearchFilters(
    new URLSearchParams(
      "families=snap&families=deb&test_result_statuses=PASSED&artefacts=zeta&artefacts=alpha&from_date=2026-01-01T00%3A00%3A00Z",
    ),
  );
  assert.deepEqual(parsed.problems, []);
  assert.deepEqual(parsed.filters.families, ["snap", "deb"]);
  const serialized = harness.serializeSearchFilters(
    parsed.filters,
    new URLSearchParams("page=9&page_size=25"),
  );
  assert.deepEqual(
    [...serialized.entries()],
    [
      ["page_size", "25"],
      ["page", "1"],
      ["families", "deb"],
      ["families", "snap"],
      ["test_result_statuses", "PASSED"],
      ["artefacts", "alpha"],
      ["artefacts", "zeta"],
      ["from_date", "2026-01-01T00:00:00Z"],
    ],
  );
  const request = harness.searchFilterRequestParams(parsed.filters);
  assert.deepEqual(request.getAll("families"), ["deb", "snap"]);
  assert.equal(request.get("page"), null);
  assert.equal(request.get("page_size"), null);
});

void test("invalid filter values and unsupported URL keys fail closed", () => {
  assert.ok(harness);
  const futureFamily = harness.parseSearchFilters(
    new URLSearchParams("families=future-family"),
    ["snap", "deb", "charm", "image", "solution"],
  );
  assert.match(futureFamily.problems[0] ?? "", /unsupported family/);
  assert.deepEqual(futureFamily.filters.families, ["future-family"]);

  for (const query of [
    "test_result_statuses=UNKNOWN",
    "from_date=2026-02-02T00%3A00%3A00Z&until_date=2026-02-01T00%3A00%3A00Z",
    "from_date=not-a-date",
    "families=",
    "unsupported_filter=value",
  ]) {
    const parsed = harness.parseSearchFilters(new URLSearchParams(query));
    assert.ok(parsed.problems.length > 0, query);
  }
  assert.deepEqual(
    harness.validateSearchFilters(harness.emptySearchFilters()),
    [],
  );
});

void test("advanced filter URL codecs preserve false, empty stage, IDs, and Base64 metadata", () => {
  assert.ok(harness);
  const category = "device:🌱, category";
  const value = "arm64, revision: 1 — café";
  const metadata = `${harness.encodeMetadataPart(category)}:${harness.encodeMetadataPart(value)}`;
  const params = new URLSearchParams();
  params.append("artefact_stages", "");
  params.append("artefact_stages", "edge");
  params.append("artefact_is_archived", "false");
  params.append("rerun_is_requested", "true");
  params.append("execution_is_latest", "false");
  params.append("test_execution_statuses", "PASSED");
  params.append("test_execution_statuses", "FAILED");
  params.append("template_ids", "template,with punctuation");
  params.append("issues", "11");
  params.append("issues", "12");
  params.append("reviewer_ids", "any");
  params.append("execution_metadata", metadata);
  const parsed = harness.parseSearchFilters(params);
  assert.deepEqual(parsed.problems, []);
  assert.deepEqual(parsed.filters.artefact_stages, ["", "edge"]);
  assert.equal(parsed.filters.artefact_is_archived, false);
  assert.equal(parsed.filters.rerun_is_requested, true);
  assert.equal(parsed.filters.execution_is_latest, false);
  assert.deepEqual(parsed.filters.test_execution_statuses, [
    "PASSED",
    "FAILED",
  ]);
  assert.deepEqual(parsed.filters.template_ids, ["template,with punctuation"]);
  assert.deepEqual(parsed.filters.issues, [11, 12]);
  assert.equal(parsed.filters.reviewer_ids, "any");
  assert.deepEqual(parsed.filters.execution_metadata, [
    { category, values: [value] },
  ]);

  const serialized = harness.serializeSearchFilters(
    parsed.filters,
    new URLSearchParams("page=9&page_size=25"),
  );
  assert.equal(serialized.get("page"), "1");
  assert.equal(serialized.get("page_size"), "25");
  assert.deepEqual(serialized.getAll("artefact_stages"), ["", "edge"]);
  assert.equal(serialized.get("artefact_is_archived"), "false");
  assert.deepEqual(serialized.getAll("issues"), ["11", "12"]);
  assert.deepEqual(serialized.getAll("reviewer_ids"), ["any"]);
  assert.deepEqual(serialized.getAll("execution_metadata"), [metadata]);
});

void test("advanced filters reject malformed booleans, ID sentinels, and metadata pairs", () => {
  assert.ok(harness);
  for (const query of [
    "artefact_is_archived=TRUE",
    "rerun_is_requested=1",
    "execution_is_latest=yes",
    "execution_is_latest=true&execution_is_latest=false",
    "issues=any&issues=11",
    "reviewer_ids=none&reviewer_ids=any",
    "issues=0",
    "reviewer_ids=-1",
    "issues=9007199254740992",
    "reviewer_ids=2147483648",
    "execution_metadata=not-json",
    "execution_metadata=YQ==",
    "execution_metadata=:",
    `execution_metadata=${harness.encodeMetadataPart("x")}:`,
    `execution_metadata=${harness.encodeMetadataPart("x")}:${harness.encodeMetadataPart("🌱".repeat(201))}`,
  ]) {
    assert.ok(
      harness.parseSearchFilters(new URLSearchParams(query)).problems.length >
        0,
      query,
    );
  }
  assert.deepEqual(
    harness.parseSearchFilters(new URLSearchParams("artefact_stages="))
      .problems,
    [],
    "an explicitly empty stage is valid and distinct from omitted stage",
  );
  assert.deepEqual(
    harness.parseSearchFilters(new URLSearchParams("artefact_stages=%20%20"))
      .problems.length > 0,
    true,
  );
});

void test("an unfiltered Search page reuses layout families for draft validation", async () => {
  assert.ok(harness);
  const families = [{ name: "snap" }, { name: "future-family" }];
  /** @type {string[]} */
  const dependencies = [];
  const data = await harness.loadTestResultsPage({
    fetch: () => assert.fail("layout families should be reused"),
    depends: (...deps) => dependencies.push(...deps),
    parent: () =>
      Promise.resolve({
        artefactFamilies: families,
        artefactFamiliesUnauthorized: false,
      }),
  });
  assert.deepEqual(dependencies, ["app:families"]);
  assert.deepEqual(data.apiFamilyNames, ["snap", "future-family"]);
  assert.equal(data.familyNamesError, false);

  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    return Promise.resolve(
      makePage([], {
        limit: Number(params.get("limit")),
        offset: Number(params.get("offset")),
        count: 0,
      }),
    );
  });
  const { component, target } = mountInDocument({
    artefactFamilies: families,
    ...data,
  });
  await settlePromises();

  openFilterDrawer(target);
  await settlePromises();
  const familyInput = target.querySelector(
    '[name="families"][value="future-family"]',
  );
  assert.ok(familyInput);
  const checkbox = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (familyInput)
  );
  checkbox.checked = true;
  dispatchBrowserEvent(checkbox, "change");
  await settlePromises();
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();

  const searchRequests = harness.requests.filter(({ path }) =>
    path.startsWith("test-results/search-page?"),
  );
  assert.equal(searchRequests.length, 2);
  assert.deepEqual(
    new URL(searchRequests[1].path, "http://localhost/").searchParams.getAll(
      "families",
    ),
    ["future-family"],
  );
  await unmountFromDocument(component, target);
});

void test("family URL validation permits custom families from the API", async () => {
  assert.ok(harness);

  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?families=future-family&execution_is_latest=false&issues=42",
  );
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    assert.deepEqual(params.getAll("families"), ["future-family"]);
    assert.equal(params.get("execution_is_latest"), "false");
    assert.deepEqual(params.getAll("issues"), ["42"]);
    return Promise.resolve(makePage([], { count: 0 }));
  });
  const { component, target } = mountInDocument({
    apiFamilyNames: ["snap", "future-family"],
    familyNamesError: false,
  });
  await settlePromises();

  assert.equal(harness.requests.length, 1);
  assert.deepEqual(
    new URL(harness.requests[0].path, "http://localhost/").searchParams.getAll(
      "families",
    ),
    ["future-family"],
  );
  assert.equal(target.querySelector('[role="alert"]'), null);
  await unmountFromDocument(component, target);
});

for (const [
  description,
  layoutData,
] of /** @type {[string, {artefactFamilies: import("../src/lib/types/openapi.ts").FamilyResponse[] | null; artefactFamiliesUnauthorized: boolean}][]} */ ([
  [
    "failed to load",
    { artefactFamilies: null, artefactFamiliesUnauthorized: false },
  ],
  [
    "was unauthorized",
    { artefactFamilies: [], artefactFamiliesUnauthorized: true },
  ],
])) {
  void test(`Search refetches families when the layout family list ${description}`, async ({
    mock,
  }) => {
    assert.ok(harness);
    mock.method(console, "error", () => undefined);
    for (const [
      response,
      expected,
    ] of /** @type {[() => Response, {apiFamilyNames: string[]; familyNamesError: boolean}][]} */ ([
      [
        () => Response.json([{ name: "new-family" }]),
        { apiFamilyNames: ["new-family"], familyNamesError: false },
      ],
      [
        () => new Response(null, { status: 401 }),
        { apiFamilyNames: [], familyNamesError: true },
      ],
      [
        () => new Response(null, { status: 503 }),
        { apiFamilyNames: [], familyNamesError: true },
      ],
      [
        () => Response.json([{ name: 1 }]),
        { apiFamilyNames: [], familyNamesError: true },
      ],
    ])) {
      /** @type {string[]} */
      const requestedUrls = [];
      const data = await harness.loadTestResultsPage({
        fetch: (input) => {
          requestedUrls.push(
            input instanceof Request ? input.url : input.toString(),
          );
          return Promise.resolve(response());
        },
        depends: () => undefined,
        parent: () => Promise.resolve(layoutData),
      });
      assert.deepEqual(requestedUrls, ["http://localhost:30000/v1/families"]);
      assert.deepEqual(data, expected);
    }
  });
}

void test("family URLs fail closed when the API family list cannot be loaded", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?families=future-family",
  );
  const { component, target } = mountInDocument({
    apiFamilyNames: [],
    familyNamesError: true,
  });
  await settlePromises();

  assert.equal(harness.requests.length, 0);
  assert.match(
    target.querySelector('[role="alert"]')?.textContent ?? "",
    /API family list/,
  );
  assert.match(
    target.querySelector('[role="alert"]')?.textContent ?? "",
    /No request was sent/,
  );
  await unmountFromDocument(component, target);
});

void test("Retry reloads an unavailable family list", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.invalidations.length = 0;
  harness.resetSearchUrl(
    "http://localhost/test-results?families=future-family",
  );
  const { component, target } = mountInDocument({
    apiFamilyNames: [],
    familyNamesError: true,
  });
  await settlePromises();

  clickButton(target, '[role="alert"] .retry-button');
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);
  assert.equal(harness.requests.length, 0);
  await unmountFromDocument(component, target);
});

void test("unknown URL families refresh the family list once before being reported", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.invalidations.length = 0;
  harness.resetSearchUrl("http://localhost/test-results?families=new-family");
  const { component, target } = mountInDocument({
    apiFamilyNames: ["snap"],
    familyNamesError: false,
  });
  await settlePromises();

  assert.deepEqual(harness.invalidations, ["app:families"]);
  assert.equal(harness.requests.length, 0);
  assert.match(
    target.querySelector('[role="alert"]')?.textContent ?? "",
    /unsupported family value “new-family”/,
  );

  // Revisiting the same unknown value does not refresh again.
  harness.resetSearchUrl("http://localhost/test-results");
  await settlePromises();
  harness.resetSearchUrl("http://localhost/test-results?families=new-family");
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);
  await unmountFromDocument(component, target);
});

void test("opening the filter drawer refreshes the family list once per opening", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.invalidations.length = 0;
  harness.resetSearchUrl("http://localhost/test-results");
  const { component, target } = mountInDocument({ apiFamilyNames: ["snap"] });
  await settlePromises();
  assert.deepEqual(harness.invalidations, []);
  const initialRequests = harness.requests.length;

  openFilterDrawer(target);
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);

  assert.equal(
    target.querySelector('[name="families"][value="new-family"]'),
    null,
  );
  clickButton(target, '[name="families"][value="snap"]');
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);
  assert.equal(harness.requests.length, initialRequests);

  clickButton(target, '[aria-label="Close filters"]');
  await settlePromises();
  openFilterDrawer(target);
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families", "app:families"]);
  assert.equal(harness.requests.length, initialRequests);
  await unmountFromDocument(component, target);
});

void test("refreshing families keeps the results and an unsubmitted page jump", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.invalidations.length = 0;
  harness.resetSearchUrl("http://localhost/test-results?page_size=25");
  harness.setHandler((_path) => {
    const params = new URL(_path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(
      makePage(makeRows(57, limit, offset), { limit, offset, count: 57 }),
    );
  });
  const { component, target } = mountInDocument({ apiFamilyNames: ["snap"] });
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  const jump = /** @type {HTMLInputElement | null} */ (
    target.querySelector(".pager-jump-input")
  );
  assert.ok(jump);
  jump.value = "3";
  dispatchBrowserEvent(jump, "input");
  await settlePromises();

  openFilterDrawer(target);
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);
  assert.equal(harness.requests.length, 1);
  assert.equal(
    target.querySelector(".range")?.textContent.trim(),
    "Showing 1–25 of 57 results · Ordered newest first",
  );
  assert.equal(jump.value, "3");
  await unmountFromDocument(component, target);
});

void test("unavailable family choices can be refreshed without blocking unfiltered Search", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.invalidations.length = 0;
  harness.resetSearchUrl("http://localhost/test-results");
  const { component, target } = mountInDocument({
    apiFamilyNames: [],
    familyNamesError: true,
  });
  await settlePromises();
  const initialRequests = harness.requests.length;
  openFilterDrawer(target);
  await settlePromises();
  harness.invalidations.length = 0;
  assert.equal(target.querySelector(".filter-draft-errors"), null);

  const familyGroup = '[data-search-filter-key="families"]';
  assert.match(
    target.querySelector(familyGroup)?.textContent ?? "",
    /Could not load the available families/,
  );
  assert.equal(target.querySelector('[name="families"]'), null);
  const search = /** @type {HTMLButtonElement | null} */ (
    target.querySelector('.filter-actions button[type="submit"]')
  );
  assert.equal(search?.disabled, false);

  clickButton(target, `${familyGroup} button`);
  await settlePromises();
  assert.deepEqual(harness.invalidations, ["app:families"]);
  assert.equal(harness.requests.length, initialRequests);
  await unmountFromDocument(component, target);
});

void test("filter drafts do not fetch until Search; apply, clear, page-size, and history use applied state", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=3&page_size=25&families=snap&artefacts=old",
  );
  const requests = harness.requests;
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    const row = makeRow(10 + requests.length, "applied-row");
    return Promise.resolve(makePage([row], { limit, offset, count: 80 }));
  });
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.equal(harness.requests.length, 1);
  const firstRequest = new URL(harness.requests[0].path, "http://localhost/");
  assert.deepEqual(firstRequest.searchParams.getAll("families"), ["snap"]);
  assert.deepEqual(firstRequest.searchParams.getAll("artefacts"), ["old"]);

  openFilterDrawer(target);
  await settlePromises();
  clickButton(target, '[aria-label="Remove selected old"]');
  await addExactArtefact(target, "new");
  assert.equal(harness.requests.length, 1, "editing drafts must not fetch");
  assert.match(
    target.textContent,
    /Results for previous query\. Search to apply your changes\./,
  );
  assert.equal(
    new URL(harness.currentSearchUrl()).searchParams.get("artefacts"),
    "old",
  );

  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  assert.equal(harness.requests.length, 2);
  let appliedUrl = new URL(harness.currentSearchUrl());
  assert.equal(appliedUrl.searchParams.get("page"), "1");
  assert.equal(appliedUrl.searchParams.get("page_size"), "25");
  assert.deepEqual(appliedUrl.searchParams.getAll("families"), ["snap"]);
  assert.deepEqual(appliedUrl.searchParams.getAll("artefacts"), ["new"]);
  const appliedRequest = new URL(harness.requests[1].path, "http://localhost/");
  assert.deepEqual(appliedRequest.searchParams.getAll("artefacts"), ["new"]);

  clickButton(target, ".clear-all-button");
  await settlePromises();
  assert.equal(harness.requests.length, 3, "Clear all applies immediately");
  assert.deepEqual(selectedArtefacts(target), []);
  assert.doesNotMatch(target.textContent, /Changes not applied/);
  appliedUrl = new URL(harness.currentSearchUrl());
  assert.equal(appliedUrl.searchParams.get("page"), "1");
  assert.equal(appliedUrl.searchParams.get("page_size"), "25");
  assert.equal(appliedUrl.searchParams.has("families"), false);
  assert.equal(appliedUrl.searchParams.has("artefacts"), false);

  harness.searchHistoryBack();
  await settlePromises();
  assert.equal(harness.requests.length, 4);
  assert.deepEqual(selectedArtefacts(target), ["new"]);
  assert.equal(
    new URL(harness.requests[3].path, "http://localhost/").searchParams.get(
      "artefacts",
    ),
    "new",
  );
  harness.searchHistoryBack();
  await settlePromises();
  assert.equal(harness.requests.length, 5);
  assert.deepEqual(selectedArtefacts(target), ["old"]);
  assert.equal(
    new URL(harness.requests[4].path, "http://localhost/").searchParams.get(
      "artefacts",
    ),
    "old",
  );

  await unmountFromDocument(component, target);
});

void test("reordering equivalent list filters does not show unapplied changes", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?families=snap&families=deb",
  );
  harness.setHandler(() => Promise.resolve(makePage([], { count: 0 })));
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  openFilterDrawer(target);
  await settlePromises();
  const familiesField = target.querySelector('[name="families"]');
  assert.ok(familiesField);
  assert.ok(browserWindow);
  const field = /** @type {HTMLTextAreaElement} */ (
    /** @type {unknown} */ (familiesField)
  );
  field.value = "deb\nsnap";
  field.dispatchEvent(
    /** @type {Event} */ (
      /** @type {unknown} */ (
        new browserWindow.Event("input", { bubbles: true })
      )
    ),
  );
  await settlePromises();

  assert.equal(
    harness.requests.length,
    1,
    "equivalent filters must not refetch",
  );
  assert.doesNotMatch(target.textContent, /Changes not applied/);

  await unmountFromDocument(component, target);
});

void test("the Test Case editor preserves exact values and applies only selected values", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=2&page_size=25&test_cases=line%20one%0Aline%20two",
  );
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(makePage([], { limit, offset, count: 80 }));
  });
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  openFilterDrawer(target);
  await settlePromises();
  const editor = '[data-search-filter-key="test_cases"]';
  assert.equal(target.querySelector(`${editor} textarea`), null);
  assert.deepEqual(selectedLookupValues(target, "test_cases"), [
    "line one\nline two",
  ]);
  const input = /** @type {HTMLInputElement | null} */ (
    /** @type {unknown} */ (
      target.querySelector(`${editor} input[type="search"]`)
    )
  );
  assert.ok(input);
  input.value = "not added";
  dispatchBrowserEvent(input, "input");
  await settlePromises();
  assert.doesNotMatch(target.textContent, /Changes not applied/);

  for (const value of [
    "one, two",
    " leading and trailing ",
    "literal \\n text",
  ])
    await addExactLookupValue(target, "test_cases", value);
  assert.equal(target.ownerDocument.activeElement, input);
  assert.equal(input.value, "");
  input.value = "still not added";
  dispatchBrowserEvent(input, "input");
  await settlePromises();
  assert.equal(harness.requests.length, 1, "editing drafts must not fetch");

  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  assert.equal(harness.requests.length, 2);
  const expectedValues = [
    " leading and trailing ",
    "line one\nline two",
    "literal \\n text",
    "one, two",
  ];
  const applied = new URL(harness.currentSearchUrl()).searchParams;
  assert.deepEqual(applied.getAll("test_cases"), expectedValues);
  assert.equal(applied.get("page"), "1");
  assert.equal(applied.get("page_size"), "25");
  const request = new URL(harness.requests[1].path, "http://localhost/")
    .searchParams;
  assert.deepEqual(request.getAll("test_cases"), expectedValues);
  assert.equal(request.get("offset"), "0");
  assert.equal(request.get("limit"), "25");

  harness.searchHistoryBack();
  await settlePromises();
  assert.deepEqual(selectedLookupValues(target, "test_cases"), [
    "line one\nline two",
  ]);
  harness.searchHistoryForward();
  await settlePromises();
  assert.deepEqual(selectedLookupValues(target, "test_cases"), expectedValues);

  openFilterDrawer(target);
  await settlePromises();
  const requestCount = harness.requests.length;
  clickButton(target, `${editor} [aria-label="Remove selected one, two"]`);
  await settlePromises();
  assert.equal(target.ownerDocument.activeElement, input);
  assert.deepEqual(selectedLookupValues(target, "test_cases"), [
    " leading and trailing ",
    "line one\nline two",
    "literal \\n text",
  ]);
  assert.deepEqual(
    new URL(harness.currentSearchUrl()).searchParams.getAll("test_cases"),
    expectedValues,
  );
  assert.equal(harness.requests.length, requestCount);
  input.value = "discard on clear";
  dispatchBrowserEvent(input, "input");
  await settlePromises();

  clickButton(target, ".clear-all-button");
  await settlePromises();
  assert.deepEqual(selectedLookupValues(target, "test_cases"), []);
  const clearedInput = /** @type {HTMLInputElement | null} */ (
    /** @type {unknown} */ (
      target.querySelector(`${editor} input[type="search"]`)
    )
  );
  assert.ok(clearedInput);
  assert.equal(clearedInput.value, "");
  const cleared = new URL(harness.currentSearchUrl()).searchParams;
  assert.equal(cleared.has("test_cases"), false);
  assert.equal(cleared.get("page_size"), "25");

  await unmountFromDocument(component, target);
});

for (const [field, endpoint] of [
  ["environments", "environments"],
  ["test_plans", "test-plans"],
]) {
  void test(`${field} use one lookup and apply only added values`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetSearchUrl(
      `http://localhost/test-results?page=2&page_size=25&families=snap&${field}=sample-old`,
    );
    harness.setHandler((path) => {
      if (path.startsWith(`${endpoint}?`)) {
        return Promise.resolve({ [field]: ["sample-old", "sample-new"] });
      }
      const params = new URL(path, "http://localhost/").searchParams;
      return Promise.resolve(
        makePage([], {
          limit: Number(params.get("limit")),
          offset: Number(params.get("offset")),
          count: 80,
        }),
      );
    });
    const { component, target } = mountInDocument();
    await settlePromises();
    openFilterDrawer(target);
    await settlePromises();
    const editor = `[data-search-filter-key="${field}"]`;
    assert.equal(target.querySelector(`${editor} textarea`), null);
    assert.deepEqual(selectedLookupValues(target, field), ["sample-old"]);

    const input = /** @type {HTMLInputElement | null} */ (
      /** @type {unknown} */ (
        target.querySelector(`${editor} input[type="search"]`)
      )
    );
    assert.ok(input);
    input.value = "sample";
    dispatchBrowserEvent(input, "input");
    await new Promise((resolve) => setTimeout(resolve, 300));
    await settlePromises();
    const lookup = harness.requests.find(({ path }) =>
      path.startsWith(`${endpoint}?`),
    );
    assert.ok(lookup);
    const lookupParams = new URL(lookup.path, "http://localhost/").searchParams;
    assert.deepEqual(lookupParams.getAll("families"), ["snap"]);
    const options = target.querySelectorAll(
      `${editor} ul[aria-label$="suggestions"] button`,
    );
    assert.deepEqual(
      [...options].map((button) => button.textContent.trim()),
      ["sample-new"],
    );
    clickButton(target, `${editor} ul[aria-label$="suggestions"] button`);
    await addExactLookupValue(target, field, "exact, value");
    clickButton(target, `${editor} [aria-label="Remove selected sample-old"]`);
    await settlePromises();
    assert.equal(target.ownerDocument.activeElement, input);
    assert.deepEqual(selectedLookupValues(target, field), [
      "sample-new",
      "exact, value",
    ]);

    input.value = "discard this text";
    dispatchBrowserEvent(input, "input");
    await settlePromises();
    const clearInput = [...target.querySelectorAll(`${editor} button`)].find(
      (button) => button.textContent.trim() === "Clear input",
    );
    assert.ok(clearInput);
    /** @type {HTMLButtonElement} */ (
      /** @type {unknown} */ (clearInput)
    ).click();
    await settlePromises();
    assert.equal(input.value, "");
    assert.equal(target.ownerDocument.activeElement, input);
    assert.deepEqual(selectedLookupValues(target, field), [
      "sample-new",
      "exact, value",
    ]);

    input.value = "unconfirmed";
    dispatchBrowserEvent(input, "input");
    await settlePromises();
    const searches = () =>
      harness?.requests.filter(({ path }) =>
        path.startsWith("test-results/search-page?"),
      );
    assert.equal(searches()?.length, 1);
    clickButton(target, '.filter-actions button[type="submit"]');
    await settlePromises();
    assert.equal(searches()?.length, 2);
    const params = new URL(harness.currentSearchUrl()).searchParams;
    assert.deepEqual(params.getAll(field), ["exact, value", "sample-new"]);
    assert.equal(params.get("page"), "1");
    assert.equal(params.get("page_size"), "25");
    await unmountFromDocument(component, target);
  });
}

void test("list editors preserve literal commas, backslashes and whitespace", async () => {
  assert.ok(harness);
  harness.resetApi();
  const params = new URLSearchParams({
    artefact_versions: "v,1",
    artefact_tracks: " edge ",
    template_ids: "a\\,b\nc",
    page_size: "25",
  });
  harness.resetSearchUrl(`http://localhost/test-results?${params}`);
  harness.setHandler(() => Promise.resolve(makePage([])));
  const { component, target } = mountInDocument();
  await settlePromises();
  openFilterDrawer(target);
  await settlePromises();
  const versions = /** @type {HTMLTextAreaElement} */ (
    /** @type {unknown} */ (
      target.querySelector('textarea[name="artefact_versions"]')
    )
  );
  assert.ok(versions);
  assert.equal(versions.value, "v,1");
  versions.value += "\nv2";
  dispatchBrowserEvent(versions, "input");
  await settlePromises();
  assert.equal(harness.requests.length, 1);
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  const applied = new URL(harness.currentSearchUrl()).searchParams;
  assert.deepEqual(applied.getAll("artefact_versions"), ["v,1", "v2"]);
  assert.deepEqual(applied.getAll("artefact_tracks"), [" edge "]);
  assert.deepEqual(applied.getAll("template_ids"), ["a\\,b\nc"]);
  assert.ok(target.querySelector('textarea[name="template_ids"]'));
  await unmountFromDocument(component, target);
});

void test("page-size changes preserve applied common filters", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=2&page_size=25&families=deb&artefacts=kernel&test_cases=one%2C+two&test_cases=three&environments=lab&test_plans=smoke",
  );
  harness.setHandler((path) => {
    const params = new URL(path, "http://localhost/").searchParams;
    const limit = Number(params.get("limit"));
    const offset = Number(params.get("offset"));
    return Promise.resolve(
      makePage(makeRows(80, limit, offset), { limit, offset, count: 80 }),
    );
  });
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.equal(harness.requests.length, 1);

  const pageSize = target.querySelector("#search-page-size");
  assert.ok(pageSize);
  assert.ok(browserWindow);
  const select = /** @type {HTMLSelectElement} */ (
    /** @type {unknown} */ (pageSize)
  );
  select.value = "100";
  select.dispatchEvent(
    /** @type {Event} */ (
      /** @type {unknown} */ (
        new browserWindow.Event("change", { bubbles: true })
      )
    ),
  );
  await settlePromises();

  const searchRequests = harness.requests.filter(({ path }) =>
    path.startsWith("test-results/search-page?"),
  );
  assert.equal(searchRequests.length, 2);
  const url = new URL(harness.currentSearchUrl());
  assert.equal(url.searchParams.get("page"), "1");
  assert.equal(url.searchParams.get("page_size"), "100");
  assert.deepEqual(url.searchParams.getAll("families"), ["deb"]);
  const request = new URL(searchRequests[1].path, "http://localhost/");
  assert.deepEqual(request.searchParams.getAll("families"), ["deb"]);
  for (const [field, values] of Object.entries({
    artefacts: ["kernel"],
    test_cases: ["one, two", "three"],
    environments: ["lab"],
    test_plans: ["smoke"],
  })) {
    assert.deepEqual(url.searchParams.getAll(field), values);
    assert.deepEqual(request.searchParams.getAll(field), values);
  }
  assert.equal(request.searchParams.get("limit"), "100");
  assert.equal(request.searchParams.get("offset"), "0");

  await unmountFromDocument(component, target);
});

void test("advanced controls apply canonical filters, empty stage, and page-size preservation", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl("http://localhost/test-results?page=4&page_size=25");
  harness.setHandler((path) => {
    if (!path.startsWith("test-results/search-page?"))
      return Promise.resolve(null);
    const params = new URL(path, "http://localhost/").searchParams;
    return Promise.resolve(
      makePage([], {
        limit: Number(params.get("limit")),
        offset: Number(params.get("offset")),
        count: 100,
      }),
    );
  });
  const { component, target } = mountInDocument({
    artefactFamilies: null,
  });
  await settlePromises();
  assert.equal(
    harness.requests.filter(({ path }) =>
      path.startsWith("test-results/search-page?"),
    ).length,
    1,
  );

  openFilterDrawer(target);
  await settlePromises();
  assert.ok(browserWindow);
  const stage = target.querySelector('[name="artefact_stages"][value=""]');
  assert.ok(stage);
  const stageInput = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (stage)
  );
  stageInput.checked = true;
  dispatchBrowserEvent(stageInput, "change");
  await settlePromises();
  assert.equal(target.querySelector("#filter-stage-entry"), null);
  clickButton(target, "#filter-other-stage");
  await settlePromises();
  const stageEntry = target.querySelector("#filter-stage-entry");
  assert.ok(
    stageEntry,
    "exact stage entry remains available without family configuration",
  );
  /** @type {HTMLInputElement} */ (/** @type {unknown} */ (stageEntry)).value =
    "custom-stage";
  dispatchBrowserEvent(stageEntry, "input");
  await settlePromises();
  clickButton(target, '.advanced-control button[type="button"]');
  await settlePromises();
  assert.equal(target.querySelector("#filter-stage-entry"), null);
  assert.equal(
    target.ownerDocument.activeElement,
    target.querySelector("#filter-other-stage"),
  );

  const archived = target.querySelector('[name="artefact_is_archived"]');
  assert.ok(archived);
  const archivedSelect = /** @type {HTMLSelectElement} */ (
    /** @type {unknown} */ (archived)
  );
  archivedSelect.value = "false";
  dispatchBrowserEvent(archivedSelect, "change");

  const executionStatus = target.querySelector(
    '[name="test_execution_statuses"][value="PASSED"]',
  );
  assert.ok(executionStatus);
  const statusInput = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (executionStatus)
  );
  statusInput.checked = true;
  dispatchBrowserEvent(statusInput, "change");

  for (const [name, value] of [
    ["rerun_is_requested", "true"],
    ["execution_is_latest", "false"],
  ]) {
    const select = target.querySelector(`[name="${name}"]`);
    assert.ok(select);
    const input = /** @type {HTMLSelectElement} */ (
      /** @type {unknown} */ (select)
    );
    input.value = value;
    dispatchBrowserEvent(input, "change");
  }

  const template = target.querySelector('[name="template_ids"]');
  assert.ok(template);
  const templateInput = /** @type {HTMLTextAreaElement} */ (
    /** @type {unknown} */ (template)
  );
  templateInput.value = "template-42";
  dispatchBrowserEvent(templateInput, "input");

  for (const [field, mode] of [
    ["issues", "any"],
    ["reviewer_ids", "ids"],
  ]) {
    const select = /** @type {HTMLSelectElement | null} */ (
      /** @type {unknown} */ (
        target.querySelector(`select[name="${field}-mode"]`)
      )
    );
    assert.ok(select);
    assert.equal(select.value, "");
    assert.equal(
      target.querySelector(`[data-suggestion-field="${field}"] textarea`),
      null,
    );
    select.value = mode;
    dispatchBrowserEvent(select, "change");
  }
  await settlePromises();
  const reviewerInput = target.querySelector(
    '[data-suggestion-field="reviewer_ids"] textarea',
  );
  assert.ok(reviewerInput);
  const reviewerText = /** @type {HTMLTextAreaElement} */ (
    /** @type {unknown} */ (reviewerInput)
  );
  reviewerText.value = "42,43";
  dispatchBrowserEvent(reviewerInput, "input");
  await settlePromises();
  assert.match(target.textContent, /Enter positive integer IDs, one per line/);
  assert.ok(
    target.querySelector(
      '[data-suggestion-field="reviewer_ids"] button:disabled',
    ),
  );
  reviewerText.value = "42\n43\n42";
  dispatchBrowserEvent(reviewerInput, "input");
  await settlePromises();
  assert.equal(reviewerInput.getAttribute("rows"), "3");
  clickButton(target, '[data-suggestion-field="reviewer_ids"] button');
  assert.match(
    target.textContent,
    /AND across categories · OR within each category/,
  );

  for (const [name, value] of [
    ["metadata-category", "os"],
    ["metadata-value", "Ubuntu"],
  ]) {
    const input = target.querySelector(`[name="${name}"]`);
    assert.ok(input);
    /** @type {HTMLInputElement} */ (/** @type {unknown} */ (input)).value =
      value;
    dispatchBrowserEvent(input, "input");
  }
  await settlePromises();
  clickButton(target, '.metadata-control button[type="button"]');
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();

  const searchRequests = harness.requests.filter(({ path }) =>
    path.startsWith("test-results/search-page?"),
  );
  assert.equal(searchRequests.length, 2);
  const url = new URL(harness.currentSearchUrl());
  assert.equal(url.searchParams.get("page"), "1");
  assert.equal(url.searchParams.get("page_size"), "25");
  assert.deepEqual(url.searchParams.getAll("artefact_stages"), [
    "",
    "custom-stage",
  ]);
  assert.equal(url.searchParams.get("artefact_is_archived"), "false");
  assert.deepEqual(url.searchParams.getAll("test_execution_statuses"), [
    "PASSED",
  ]);
  assert.equal(url.searchParams.get("rerun_is_requested"), "true");
  assert.equal(url.searchParams.get("execution_is_latest"), "false");
  assert.deepEqual(url.searchParams.getAll("template_ids"), ["template-42"]);
  assert.deepEqual(url.searchParams.getAll("issues"), ["any"]);
  assert.deepEqual(url.searchParams.getAll("reviewer_ids"), ["42", "43"]);
  const metadata = url.searchParams.get("execution_metadata");
  assert.equal(
    metadata,
    `${harness.encodeMetadataPart("os")}:${harness.encodeMetadataPart("Ubuntu")}`,
  );
  const request = new URL(searchRequests[1].path, "http://localhost/");
  assert.deepEqual(request.searchParams.getAll("artefact_stages"), [
    "",
    "custom-stage",
  ]);
  assert.equal(request.searchParams.get("artefact_is_archived"), "false");
  assert.deepEqual(request.searchParams.getAll("reviewer_ids"), ["42", "43"]);
  assert.equal(target.querySelector('[role="alert"]'), null);

  openFilterDrawer(target);
  await settlePromises();
  for (const [field, mode] of [
    ["issues", "any"],
    ["reviewer_ids", "ids"],
  ]) {
    const select = /** @type {HTMLSelectElement | null} */ (
      /** @type {unknown} */ (
        target.querySelector(`select[name="${field}-mode"]`)
      )
    );
    assert.ok(select);
    assert.equal(select.value, mode);
    select.value = "";
    dispatchBrowserEvent(select, "change");
  }
  await settlePromises();
  assert.equal(
    target.querySelector('[data-suggestion-field="reviewer_ids"] textarea'),
    null,
  );
  assert.equal(
    new URL(harness.currentSearchUrl()).searchParams.get("reviewer_ids"),
    "42",
  );
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  const cleared = new URL(harness.currentSearchUrl()).searchParams;
  assert.equal(cleared.has("issues"), false);
  assert.equal(cleared.has("reviewer_ids"), false);
  assert.equal(cleared.get("execution_metadata"), metadata);
  await unmountFromDocument(component, target);
});

for (const { label, field, endpoint, payload } of [
  {
    label: "Issues",
    field: "issues",
    endpoint: "issues",
    payload: {
      issues: [
        { id: 11, title: "First" },
        { id: 12, title: "Second" },
      ],
    },
  },
  {
    label: "Reviewers",
    field: "reviewer_ids",
    endpoint: "users",
    payload: {
      users: [
        { id: 11, name: "First" },
        { id: 12, name: "Second" },
      ],
    },
  },
]) {
  void test(`${label} ID suggestions support arrow navigation without blocking exact entry`, async () => {
    assert.ok(harness);
    const window = browserWindow;
    assert.ok(window);
    harness.resetApi();
    harness.resetSearchUrl("http://localhost/test-results");
    harness.setHandler((path) =>
      Promise.resolve(path.startsWith(`${endpoint}?`) ? payload : makePage([])),
    );
    const { component, target } = mountInDocument();
    await settlePromises();
    openFilterDrawer(target);
    await settlePromises();

    const mode = target.querySelector(`select[name="${field}-mode"]`);
    assert.ok(mode instanceof window.HTMLSelectElement);
    mode.value = "ids";
    dispatchBrowserEvent(mode, "change");
    await settlePromises();

    const picker = target.querySelector(`[data-suggestion-field="${field}"]`);
    assert.ok(picker);
    const input = picker.querySelector("textarea");
    assert.ok(input);
    /** @param {import("happy-dom").HTMLElement} element @param {string} key */
    const press = (element, key) =>
      element.dispatchEvent(
        new window.KeyboardEvent("keydown", {
          key,
          bubbles: true,
          cancelable: true,
        }),
      );

    input.focus();
    input.value = "match";
    dispatchBrowserEvent(input, "input");
    await new Promise((resolve) => setTimeout(resolve, 300));
    await settlePromises();
    const [first, second] = picker.querySelectorAll(
      'ul[aria-label$="suggestions"] button',
    );
    assert.ok(first instanceof window.HTMLButtonElement);
    assert.ok(second instanceof window.HTMLButtonElement);
    assert.equal(
      press(input, "Enter"),
      true,
      "textarea Enter keeps its default action",
    );
    for (const [from, key, to] of /** @type {const} */ ([
      [input, "ArrowDown", first],
      [first, "ArrowDown", second],
      [second, "ArrowUp", first],
      [first, "ArrowUp", input],
      [input, "ArrowDown", first],
      [first, "ArrowDown", second],
    ])) {
      assert.equal(press(from, key), false, `${key} should be handled`);
      assert.equal(target.ownerDocument.activeElement, to);
    }
    assert.equal(
      press(second, "Enter"),
      true,
      "button Enter keeps its default action",
    );
    // Happy DOM does not synthesize the native click from a keyboard event.
    second.click();
    await settlePromises();
    assert.equal(target.ownerDocument.activeElement, input);
    assert.equal(input.value, "");

    input.value = "42\n43";
    dispatchBrowserEvent(input, "input");
    await settlePromises();
    assert.equal(picker.querySelector('ul[aria-label$="suggestions"]'), null);
    assert.equal(
      press(input, "ArrowDown"),
      true,
      "no options: preserve caret movement",
    );
    assert.equal(
      press(input, "ArrowUp"),
      true,
      "no options: preserve caret movement",
    );
    assert.equal(target.ownerDocument.activeElement, input);
    clickButton(picker, 'button[type="button"]');
    clickButton(target, '.filter-actions button[type="submit"]');
    await settlePromises();
    assert.deepEqual(
      new URL(harness.currentSearchUrl()).searchParams.getAll(field),
      ["12", "42", "43"],
    );
    await unmountFromDocument(component, target);
  });
}

for (const { label, field, endpoint, payload } of [
  {
    label: "Artefact",
    field: "artefacts",
    endpoint: "artefacts/search",
    payload: { artefacts: ["example-one", "example-two"] },
  },
  {
    label: "Test Case",
    field: "test_cases",
    endpoint: "test-cases",
    payload: {
      test_cases: [
        { test_case: "example-one", template_id: "template-1" },
        { test_case: "example-two", template_id: null },
      ],
    },
  },
]) {
  void test(`${label} suggestions use draft families, hide selected values and support keyboard selection`, async () => {
    assert.ok(harness);
    assert.ok(browserWindow);
    harness.resetApi();
    harness.resetSearchUrl(
      `http://localhost/test-results?families=snap&${field}=example-one`,
    );
    harness.setHandler((path) =>
      Promise.resolve(path.startsWith(`${endpoint}?`) ? payload : makePage([])),
    );
    const { component, target } = mountInDocument();
    await settlePromises();
    openFilterDrawer(target);
    await settlePromises();
    clickButton(target, 'input[name="families"][value="deb"]');
    await settlePromises();

    const input = /** @type {HTMLInputElement | null} */ (
      /** @type {unknown} */ (target.querySelector(`[name="${field}"]`))
    );
    assert.ok(input);
    input.value = "example";
    dispatchBrowserEvent(input, "input");
    await new Promise((resolve) => setTimeout(resolve, 300));
    await settlePromises();
    const lookup = harness.requests.find(({ path }) =>
      path.startsWith(`${endpoint}?`),
    );
    assert.ok(lookup);
    const query = new URL(lookup.path, "http://localhost/").searchParams;
    assert.equal(query.get("q"), "example");
    assert.equal(query.get("limit"), "50");
    assert.deepEqual(query.getAll("families"), ["deb", "snap"]);
    assert.deepEqual(
      new URL(harness.currentSearchUrl()).searchParams.getAll("families"),
      ["snap"],
    );

    const suggestions = target.querySelector(
      `[aria-label="${field.replaceAll("_", " ")} suggestions"]`,
    );
    assert.ok(suggestions);
    const buttons = [...suggestions.querySelectorAll("button")];
    assert.deepEqual(
      buttons.map((button) => button.textContent.trim()),
      ["example-two"],
    );
    input.focus();
    input.dispatchEvent(
      /** @type {Event} */ (
        /** @type {unknown} */ (
          new browserWindow.KeyboardEvent("keydown", {
            key: "ArrowDown",
            bubbles: true,
          })
        )
      ),
    );
    assert.equal(target.ownerDocument.activeElement, buttons[0]);
    buttons[0].dispatchEvent(
      new browserWindow.KeyboardEvent("keydown", {
        key: "ArrowUp",
        bubbles: true,
      }),
    );
    assert.equal(target.ownerDocument.activeElement, input);
    buttons[0].click();
    await settlePromises();
    assert.equal(target.ownerDocument.activeElement, input);
    assert.deepEqual(selectedLookupValues(target, field), [
      "example-one",
      "example-two",
    ]);
    assert.equal(input.value, "");
    assert.equal(
      harness.requests.filter(({ path }) =>
        path.startsWith("test-results/search-page?"),
      ).length,
      1,
    );

    input.value = "unconfirmed";
    dispatchBrowserEvent(input, "input");
    clickButton(target, '.filter-actions button[type="submit"]');
    await settlePromises();
    assert.deepEqual(
      new URL(harness.currentSearchUrl()).searchParams.getAll(field),
      ["example-one", "example-two"],
    );
    await unmountFromDocument(component, target);
  });
}

void test("failed suggestions do not prevent exact filter editing and applying", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl();
  harness.setHandler((path) => {
    if (path.startsWith("test-results/search-page?")) {
      return Promise.resolve(makePage([], { count: 0 }));
    }
    return Promise.reject(new Error("suggestion service unavailable"));
  });
  const { component, target } = mountInDocument();
  await settlePromises();

  openFilterDrawer(target);
  await settlePromises();
  assert.ok(browserWindow);
  const suggestionInput = target.querySelector(
    '[data-suggestion-field="artefacts"] input',
  );
  assert.ok(suggestionInput);
  const query = /** @type {HTMLInputElement} */ (
    /** @type {unknown} */ (suggestionInput)
  );
  query.value = "kernels";
  dispatchBrowserEvent(query, "input");
  await new Promise((resolve) => setTimeout(resolve, 300));
  await settlePromises();
  assert.match(target.textContent, /Suggestions unavailable/);

  await addExactArtefact(target, "exact, artefact name");
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();

  assert.deepEqual(
    new URL(harness.currentSearchUrl()).searchParams.getAll("artefacts"),
    ["exact, artefact name"],
  );
  const searchRequest = harness.requests
    .filter(({ path }) => path.startsWith("test-results/search-page?"))
    .at(-1);
  assert.ok(searchRequest);
  assert.deepEqual(
    new URL(searchRequest.path, "http://localhost/").searchParams.getAll(
      "artefacts",
    ),
    ["exact, artefact name"],
  );
  await unmountFromDocument(component, target);
});

void test("editing another field preserves malformed advanced URL conditions until Clear all", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=3&page_size=25&issues=any&issues=1&artefacts=old",
  );
  harness.setHandler(() => Promise.resolve(makePage([], { count: 0 })));
  const { component, target } = mountInDocument();
  await settlePromises();
  const requests = harness.requests;
  const searchRequests = () =>
    requests.filter(({ path }) => path.startsWith("test-results/search-page?"));
  assert.equal(searchRequests().length, 0);
  assert.match(target.textContent, /any\/none must be the sole value/);

  openFilterDrawer(target);
  await settlePromises();
  assert.match(
    target.querySelector("dialog [role=alert]")?.textContent ?? "",
    /any\/none must be the sole value/,
  );
  await addExactLookupValue(target, "test_plans", "new plan");
  clickButton(target, '.filter-actions button[type="submit"]');
  await settlePromises();
  assert.equal(
    searchRequests().length,
    0,
    "an unrelated edit must not erase the invalid issue condition",
  );
  assert.match(harness.currentSearchUrl(), /issues=any&issues=1/);

  clickButton(target, ".clear-all-button");
  await settlePromises();
  assert.equal(
    searchRequests().length,
    1,
    JSON.stringify(searchRequests().map(({ path }) => path)),
  );
  const cleared = new URL(harness.currentSearchUrl());
  assert.equal(cleared.searchParams.has("issues"), false);
  assert.equal(cleared.searchParams.has("artefacts"), false);
  assert.deepEqual(cleared.searchParams.getAll("test_plans"), []);
  assert.equal(cleared.searchParams.get("page_size"), "25");
  await unmountFromDocument(component, target);
});

void test("applied filter chips reflect valid URL state across filter types", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  const metadata = [
    `${harness.encodeMetadataPart("device: type")}:${harness.encodeMetadataPart("arm64, revision 1")}`,
    `${harness.encodeMetadataPart("meta; category")}:${harness.encodeMetadataPart("value; with comma, colon:")}`,
  ];
  const params = new URLSearchParams();
  params.append("families", "snap");
  params.append("families", "deb");
  params.append("test_result_statuses", "PASSED");
  params.append("artefacts", "artifact-a");
  params.append("artefact_versions", "1.2.3");
  params.append("artefact_tracks", "stable");
  params.append("environments", "lab-a");
  params.append("test_cases", "smoke-case");
  params.append("test_plans", "nightly-plan");
  params.append("from_date", "2026-01-01T00:00:00Z");
  params.append("until_date", "2026-01-31T23:59:59Z");
  params.append("artefact_stages", "");
  params.append("artefact_stages", "edge");
  params.append("artefact_stages", "(none)");
  params.append("artefact_stages", "explicitly empty stage");
  params.append("test_execution_statuses", "IN_PROGRESS");
  params.append("template_ids", "template-a");
  params.append("artefact_is_archived", "false");
  params.append("rerun_is_requested", "false");
  params.append("execution_is_latest", "false");
  params.append("issues", "11");
  params.append("issues", "12");
  params.append("reviewer_ids", "none");
  for (const pair of metadata) params.append("execution_metadata", pair);
  harness.resetSearchUrl(`http://localhost/test-results?${params}`);
  harness.setHandler(() => Promise.resolve(makePage([])));
  const { component, target } = mountInDocument();
  await settlePromises();

  const chips = [
    ...target.querySelectorAll(".applied-filters button[aria-label]"),
  ];
  const names = chips.map((chip) => chip.getAttribute("aria-label"));
  assert.deepEqual(names, [
    "Open Created — From filter: 2026-01-01T00:00:00Z",
    "Open Created — Until filter: 2026-01-31T23:59:59Z",
    'Open Family filter: ["snap","deb"]',
    'Open Artefact filter: ["artifact-a"]',
    'Open Stage filter: ["","edge","(none)","explicitly empty stage"]',
    "Open Archived filter: No",
    'Open Test Case filter: ["smoke-case"]',
    'Open Execution Status filter: ["IN_PROGRESS"]',
    "Open Rerun Requested filter: No",
    "Open Latest Execution filter: Older only",
    'Open Result status filter: ["PASSED"]',
    'Open Track filter: ["stable"]',
    'Open Version filter: ["1.2.3"]',
    'Open Environment filter: ["lab-a"]',
    'Open Test Plan filter: ["nightly-plan"]',
    'Open Template ID filter: ["template-a"]',
    "Open Issues filter: Issue #11, Issue #12",
    "Open Reviewers filter: Has no reviewer",
    'Open Execution metadata filter: [["device: type","arm64, revision 1"],["meta; category","value; with comma, colon:"]]',
  ]);
  assert.equal(chips.length, 19);
  const familyChip = chips.find(
    (chip) =>
      chip.getAttribute("aria-label") === 'Open Family filter: ["snap","deb"]',
  );
  assert.ok(familyChip);
  assert.ok(familyChip.matches("button.chip:not(.readonly)[type=button]"));
  assert.match(
    familyChip.textContent,
    /snap \+1/,
    "visual summaries may be concise while the accessible name has full values",
  );
  assert.equal(harness.requests.length, 1);

  await unmountFromDocument(component, target);

  const exactValues = [];
  for (const query of [
    "artefacts=one%2C%20two&artefacts=three",
    "artefacts=one&artefacts=two&artefacts=three",
  ]) {
    harness.resetApi();
    harness.resetSearchUrl(`http://localhost/test-results?${query}`);
    harness.setHandler(() => Promise.resolve(makePage([])));
    const view = mountInDocument();
    await settlePromises();
    const chip = view.target.querySelector(
      ".applied-filters button[aria-label]",
    );
    assert.ok(chip);
    exactValues.push(chip.getAttribute("aria-label"));
    await unmountFromDocument(view.component, view.target);
  }
  assert.deepEqual(exactValues, [
    'Open Artefact filter: ["one, two","three"]',
    'Open Artefact filter: ["one","two","three"]',
  ]);

  const stageNames = [];
  for (const query of [
    "artefact_stages=",
    "artefact_stages=explicitly%20empty%20stage",
  ]) {
    harness.resetApi();
    harness.resetSearchUrl(`http://localhost/test-results?${query}`);
    harness.setHandler(() => Promise.resolve(makePage([])));
    const view = mountInDocument();
    await settlePromises();
    const chip = view.target.querySelector(
      ".applied-filters button[aria-label]",
    );
    assert.ok(chip);
    stageNames.push(chip.getAttribute("aria-label"));
    await unmountFromDocument(view.component, view.target);
  }
  assert.deepEqual(stageNames, [
    'Open Stage filter: [""]',
    'Open Stage filter: ["explicitly empty stage"]',
  ]);

  for (const [query, expected] of [
    ["issues=any", "Open Issues filter: Has any issue"],
    ["issues=none", "Open Issues filter: Has no issue"],
    ["reviewer_ids=any", "Open Reviewers filter: Has any reviewer"],
    ["issues=42&reviewer_ids=7", "Open Issues filter: Issue #42"],
  ]) {
    harness.resetApi();
    harness.resetSearchUrl(`http://localhost/test-results?${query}`);
    harness.setHandler(() => Promise.resolve(makePage([])));
    const view = mountInDocument();
    await settlePromises();
    assert.ok(view.target.querySelector(`[aria-label="${expected}"]`), query);
    await unmountFromDocument(view.component, view.target);
  }
});

void test("filter chips open and focus their editor, preserve drafts, and scroll only the drawer", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  const geometryWindow = browserWindow;
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?families=snap&artefacts=applied&until_date=2026-01-31T23%3A59%3A59Z&execution_metadata=" +
      `${harness.encodeMetadataPart("category")}:${harness.encodeMetadataPart("value")}`,
  );
  harness.setHandler(() => Promise.resolve(makePage([])));
  const { component, target } = mountInDocument();
  await settlePromises();
  openFilterDrawer(target);
  await settlePromises();
  const body = /** @type {HTMLElement | null} */ (
    target.querySelector(".filter-panel-body")
  );
  assert.ok(body);
  const scrollCalls = /** @type {ScrollToOptions[]} */ ([]);
  Object.defineProperty(body, "clientHeight", {
    configurable: true,
    value: 120,
  });
  body.getBoundingClientRect = () => new geometryWindow.DOMRect(0, 100, 0, 120);
  body.scrollTo = (options) => {
    if (typeof options === "object") scrollCalls.push(options);
  };
  const untilGroup = target.querySelector(
    '[data-search-filter-key="until_date"]',
  );
  const metadataGroup = target.querySelector(
    '[data-search-filter-key="execution_metadata"]',
  );
  assert.ok(untilGroup);
  assert.ok(metadataGroup);
  const groupRect = () => new geometryWindow.DOMRect(0, 420, 0, 40);
  untilGroup.getBoundingClientRect = groupRect;
  metadataGroup.getBoundingClientRect = groupRect;
  const previousMatchMedia = browserWindow.matchMedia.bind(browserWindow);
  browserWindow.matchMedia = /** @type {Window["matchMedia"]} */ (
    /** @type {unknown} */ (() => ({ matches: true }))
  );
  clickButton(target, '[aria-label="Close filters"]');
  await settlePromises();

  const originalUrl = harness.currentSearchUrl();
  const fromChip = target.querySelector(
    '[aria-label="Open Created — Until filter: 2026-01-31T23:59:59Z"]',
  );
  assert.ok(fromChip);
  /** @type {HTMLElement} */ (/** @type {unknown} */ (fromChip)).click();
  await settlePromises();
  const dialog = target.querySelector("dialog#test-result-filter-drawer");
  assert.ok(dialog?.hasAttribute("open"));
  const untilInput = target.querySelector('[name="until_date"]');
  assert.ok(untilInput);
  assert.equal(target.ownerDocument.activeElement, untilInput);
  assert.ok(untilGroup.classList.contains("filter-group-highlighted"));
  assert.deepEqual(scrollCalls.at(-1), { top: 280, behavior: "auto" });

  await addExactArtefact(target, "draft-only");
  assert.equal(harness.currentSearchUrl(), originalUrl);
  assert.equal(
    harness.requests.length,
    1,
    "editing drafts does not fetch results",
  );

  browserWindow.matchMedia = /** @type {Window["matchMedia"]} */ (
    /** @type {unknown} */ (() => ({ matches: false }))
  );
  const familyGroup = target.querySelector(
    '[data-search-filter-key="families"]',
  );
  assert.ok(familyGroup);
  familyGroup.getBoundingClientRect = groupRect;
  const familyChip = [
    ...target.querySelectorAll(".applied-filters button[aria-label]"),
  ].find(
    (chip) =>
      chip.getAttribute("aria-label") === 'Open Family filter: ["snap"]',
  );
  assert.ok(familyChip);
  /** @type {HTMLElement} */ (/** @type {unknown} */ (familyChip)).click();
  await settlePromises();
  assert.equal(
    target.ownerDocument.activeElement,
    target.querySelector('[name="families"]'),
  );
  assert.equal(scrollCalls.at(-1)?.behavior, "smooth");
  browserWindow.matchMedia = /** @type {Window["matchMedia"]} */ (
    /** @type {unknown} */ (() => ({ matches: true }))
  );

  const metadataChip = target.querySelector(
    '[aria-label^="Open Execution metadata filter:"]',
  );
  assert.ok(metadataChip);
  /** @type {HTMLElement} */ (/** @type {unknown} */ (metadataChip)).click();
  await settlePromises();
  assert.equal(
    target.ownerDocument.activeElement,
    target.querySelector('[name="metadata-value"]'),
  );
  assert.equal(
    harness.requests.length,
    1,
    "opening the metadata editor does not trigger a suggestion or result request",
  );
  assert.equal(harness.currentSearchUrl(), originalUrl);
  assert.deepEqual(selectedArtefacts(target), ["applied", "draft-only"]);
  assert.deepEqual(scrollCalls.at(-1), { top: 280, behavior: "auto" });

  clickButton(target, '[aria-label="Close filters"]');
  await settlePromises();
  assert.equal(target.ownerDocument.activeElement, metadataChip);
  assert.equal(harness.requests.length, 1);
  assert.equal(harness.currentSearchUrl(), originalUrl);
  browserWindow.matchMedia = previousMatchMedia;

  await unmountFromDocument(component, target);
});

void test("closing after a chip opener disappears falls back to the Filters button", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?families=snap");
  harness.setHandler(() => Promise.resolve(makePage([])));
  const { component, target } = mountInDocument();
  await settlePromises();
  const chip = [
    ...target.querySelectorAll(".applied-filters button[aria-label]"),
  ].find(
    (item) =>
      item.getAttribute("aria-label") === 'Open Family filter: ["snap"]',
  );
  assert.ok(chip);
  /** @type {HTMLElement} */ (/** @type {unknown} */ (chip)).click();
  await settlePromises();
  assert.equal(
    target.ownerDocument.activeElement,
    target.querySelector('[name="families"]'),
  );

  harness.resetSearchUrl("http://localhost/test-results");
  await settlePromises();
  assert.equal(chip.isConnected, false);
  clickButton(target, '[aria-label="Close filters"]');
  await settlePromises();
  assert.equal(
    target.ownerDocument.activeElement,
    target.querySelector('button[aria-controls="test-result-filter-drawer"]'),
  );

  await unmountFromDocument(component, target);
});

void test("invalid Search URLs suppress applied filter chips", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?families=snap&from_date=invalid",
  );
  const { component, target } = mountInDocument();
  await settlePromises();
  assert.ok(target.querySelector('[role="alert"]'));
  assert.equal(target.querySelector(".applied-filters"), null);
  assert.equal(harness.requests.length, 0);
  await unmountFromDocument(component, target);
});

void test("Search request 401 distinguishes unauthenticated users and returns to the current URL", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=2&page_size=25&families=snap",
  );
  const SearchFetchError = harness.FetchError;
  harness.setHandler(() =>
    Promise.reject(
      new SearchFetchError("FetchError", 401, /** @type {Response} */ ({})),
    ),
  );
  harness.setAuthHandler(() => Promise.resolve("unauthenticated"));
  const currentUrl = harness.currentSearchUrl();
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.match(target.textContent, /need to be logged in/i);
  const link = /** @type {HTMLAnchorElement | null} */ (
    target.querySelector(".login-link")
  );
  assert.ok(link);
  assert.equal(
    link.href,
    `http://localhost:30000/v1/auth/saml/login?return_to=${encodeURIComponent(currentUrl)}`,
  );
  assert.equal(harness.authChecks.length, 1);
  assert.equal(harness.userStore.current, null);
  assert.equal(target.querySelector(".retry-button"), null);
  assert.equal(target.querySelector(".pager"), null);

  await unmountFromDocument(component, target);
});

void test("authenticated Search 403 is forbidden and can be retried", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl();
  const SearchFetchError = harness.FetchError;
  let requests = 0;
  harness.setHandler(() => {
    requests += 1;
    return requests === 1
      ? Promise.reject(
          new SearchFetchError("FetchError", 403, /** @type {Response} */ ({})),
        )
      : Promise.resolve(makePage([makeRow(3, "after-forbidden-retry")]));
  });
  harness.setAuthHandler(() => Promise.resolve("authenticated"));
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.match(target.textContent, /don't have permission/i);
  assert.equal(target.querySelector(".login-link"), null);
  assert.ok(target.querySelector(".retry-button"));
  assert.equal(harness.authChecks.length, 1);
  assert.equal(harness.userStore.current?.email, "search-user@example.com");
  clickButton(target, ".retry-button");
  await settlePromises();
  assert.equal(requests, 2);
  assert.match(target.textContent, /after-forbidden-retry/);
  assert.equal(target.querySelector(".retry-button"), null);

  await unmountFromDocument(component, target);
});

void test("Search session-check failure is distinct and retryable", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl();
  const SearchFetchError = harness.FetchError;
  let requests = 0;
  harness.setHandler(() => {
    requests += 1;
    return requests === 1
      ? Promise.reject(
          new SearchFetchError("FetchError", 401, /** @type {Response} */ ({})),
        )
      : Promise.resolve(makePage([]));
  });
  harness.setAuthHandler(() => Promise.resolve("unknown"));
  const { component, target } = mountInDocument();
  await settlePromises();

  assert.match(target.textContent, /couldn't verify your session/i);
  assert.ok(target.querySelector(".retry-button"));
  clickButton(target, ".retry-button");
  await settlePromises();
  assert.equal(requests, 2);
  assert.equal(harness.authChecks.length, 1);
  assert.equal(target.querySelector(".retry-button"), null);
  assert.match(target.textContent, /Showing 0–0 of 0 results/);

  await unmountFromDocument(component, target);
});

void test("Search 5xx and malformed result responses remain retryable request errors", async () => {
  assert.ok(harness);
  const SearchFetchError = harness.FetchError;
  const failures = [
    () =>
      Promise.reject(
        new SearchFetchError(
          "UnexpectedFetchError",
          503,
          /** @type {Response} */ ({}),
        ),
      ),
    () =>
      Promise.resolve({ limit: 50, offset: 0, count: 0, test_results: null }),
  ];
  for (const fail of failures) {
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl();
    let attempts = 0;
    harness.setHandler(() => {
      attempts += 1;
      return attempts === 1 ? fail() : Promise.resolve(makePage([]));
    });
    const { component, target } = mountInDocument();
    await settlePromises();
    assert.match(target.textContent, /could not be loaded/i);
    assert.ok(target.querySelector(".retry-button"));
    clickButton(target, ".retry-button");
    await settlePromises();
    assert.equal(attempts, 2);
    assert.equal(harness.authChecks.length, 0);
    assert.match(target.textContent, /Showing 0–0 of 0 results/);
    await unmountFromDocument(component, target);
  }
});

void test("stale Search 401 session checks cannot mutate shared auth state", async () => {
  assert.ok(harness);
  const authCheck = deferred();
  const existingUser = {
    id: 42,
    email: "existing-user@example.com",
    name: "Existing User",
    launchpad_handle: null,
    teams: [],
    is_admin: true,
  };
  let sessionCheckStarted = false;
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?page=1&page_size=25");
  assert.equal(
    await harness.userStore.refresh(() =>
      Promise.resolve(
        new Response(JSON.stringify(existingUser), {
          headers: { "Content-Type": "application/json" },
        }),
      ),
    ),
    "authenticated",
  );
  assert.equal(harness.userStore.isConfirmedAdmin, true);
  const SearchFetchError = harness.FetchError;
  harness.setHandler((path) => {
    const offset = Number(
      new URL(path, "http://localhost/").searchParams.get("offset"),
    );
    return offset === 0
      ? Promise.reject(
          new SearchFetchError("FetchError", 401, /** @type {Response} */ ({})),
        )
      : Promise.resolve(
          makePage([makeRow(75, "active-newer-url")], {
            limit: 25,
            offset,
            count: 50,
          }),
        );
  });
  harness.setAuthHandler(() => {
    sessionCheckStarted = true;
    return authCheck.promise;
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    assert.equal(sessionCheckStarted, true);

    harness.resetSearchUrl("http://localhost/test-results?page=2&page_size=25");
    await settlePromises();
    assert.match(target.textContent, /active-newer-url/);
    authCheck.resolve("unauthenticated");
    await settlePromises();
    assert.match(target.textContent, /active-newer-url/);
    assert.doesNotMatch(target.textContent, /need to be logged in/i);
    assert.equal(target.querySelector(".login-link"), null);
    assert.deepEqual(harness.userStore.current, existingUser);
    assert.equal(harness.userStore.isConfirmedAdmin, true);
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("overlapping cancelled Search session checks restore the settled admin state", async () => {
  assert.ok(harness);
  harness.resetAuth();
  const admin = {
    id: 42,
    email: "admin@example.com",
    name: "Admin User",
    launchpad_handle: null,
    teams: [],
    is_admin: true,
  };
  /** @param {typeof admin} user */
  const responseFor = (user) =>
    new Response(JSON.stringify(user), {
      headers: { "Content-Type": "application/json" },
    });
  assert.equal(
    await harness.userStore.refresh(() => Promise.resolve(responseFor(admin))),
    "authenticated",
  );
  assert.equal(harness.userStore.isConfirmedAdmin, true);

  const earlierResponse = deferred();
  const latestResponse = deferred();
  const earlierController = new AbortController();
  const latestController = new AbortController();
  const earlierRefresh = harness.userStore.refresh(
    () => earlierResponse.promise,
    earlierController.signal,
  );
  const latestRefresh = harness.userStore.refresh(
    () => latestResponse.promise,
    latestController.signal,
  );

  earlierController.abort();
  latestController.abort();
  earlierResponse.resolve(responseFor(admin));
  assert.equal(await earlierRefresh, "unknown");
  latestResponse.resolve(responseFor(admin));
  assert.equal(await latestRefresh, "unknown");

  assert.deepEqual(harness.userStore.current, admin);
  assert.equal(harness.userStore.isConfirmedAdmin, true);
});

void test("a cancelled superseded Search session check cannot replace a newer settled result", async () => {
  assert.ok(harness);
  harness.resetAuth();
  const existingUser = {
    id: 7,
    email: "user@example.com",
    name: "Regular User",
    launchpad_handle: null,
    teams: [],
    is_admin: false,
  };
  const admin = { ...existingUser, is_admin: true };
  /** @param {typeof existingUser} user */
  const responseFor = (user) =>
    new Response(JSON.stringify(user), {
      headers: { "Content-Type": "application/json" },
    });
  assert.equal(
    await harness.userStore.refresh(() =>
      Promise.resolve(responseFor(existingUser)),
    ),
    "authenticated",
  );

  const earlierResponse = deferred();
  const earlierController = new AbortController();
  const earlierRefresh = harness.userStore.refresh(
    () => earlierResponse.promise,
    earlierController.signal,
  );
  assert.equal(
    await harness.userStore.refresh(() => Promise.resolve(responseFor(admin))),
    "authenticated",
  );
  assert.equal(harness.userStore.isConfirmedAdmin, true);

  earlierController.abort();
  earlierResponse.resolve(new Response("{}", { status: 401 }));
  assert.equal(await earlierRefresh, "unknown");
  assert.deepEqual(harness.userStore.current, admin);
  assert.equal(harness.userStore.isConfirmedAdmin, true);
});

/** @typedef {ReturnType<typeof mountInDocument>["target"]} PageTarget */
/** @param {PageTarget} target @param {string} label */
function bulkButton(target, label) {
  const button = [...target.querySelectorAll("button")].find(
    (node) =>
      !node.closest("dialog:not([open])") && node.textContent.trim() === label,
  );
  assert.ok(button, `Expected a visible ${label} button`);
  return button;
}

/** Happy DOM doesn't implement the Popover top layer. Drive the real component's
 * beforetoggle handler and leave actual top-layer behavior to browser QA.
 * @param {PageTarget} target
 */
async function openBulkMenu(target) {
  assert.ok(browserWindow);
  const button = bulkButton(target, "Bulk actions");
  assert.equal(button.disabled, false);
  const panel = target.querySelector(
    '[role="menu"][aria-label="Bulk actions"]',
  );
  assert.ok(panel);
  Object.defineProperty(panel, "hidePopover", {
    configurable: true,
    value: () => undefined,
  });
  const event = new browserWindow.Event("beforetoggle");
  Object.defineProperty(event, "newState", { value: "open" });
  panel.dispatchEvent(event);
  await settlePromises();
}

/** @param {PageTarget} target @param {string} message */
function assertBulkSuccess(target, message) {
  const toasts = target.querySelectorAll(".bulk-success-toast");
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0].textContent, message);
  assert.equal(toasts[0].parentElement?.getAttribute("role"), "status");
  assert.equal(target.querySelector(".bulk-message"), null);
}

/** @param {PageTarget} target @param {string} [reference] */
async function chooseIssue42(target, reference = "/custom/base/issues/42") {
  const field = target.querySelector('dialog[open] [name="bulk-issue"]');
  assert.ok(field);
  /** @type {HTMLInputElement} */ (/** @type {unknown} */ (field)).value =
    reference;
  dispatchBrowserEvent(field, "input");
  await settlePromises();
  bulkButton(target, "Use issue reference").click();
  await settlePromises();
}

void test("selection spans server pages, header is tri-state, and reapply and Clear all clear its context", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetSearchUrl(
    "http://localhost/test-results?page=1&page_size=25&artefacts=one",
  );
  harness.setHandler((path) => {
    const offset = Number(
      new URL(path, "http://localhost").searchParams.get("offset"),
    );
    return Promise.resolve(
      makePage(makeRows(57, 25, offset), { offset, limit: 25, count: 57 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    const toolbar = target.querySelector('[aria-label="Results actions"]');
    assert.ok(toolbar);
    assert.ok(toolbar.contains(bulkButton(target, "Bulk actions")));
    assert.ok(toolbar.contains(bulkButton(target, "Create Attachment Rule…")));
    assert.doesNotMatch(toolbar.textContent, /0 selected|Persistent rule/);
    assert.ok(target.querySelector(".page-title + .applied-filters"));
    const header = () =>
      target
        .querySelector('[aria-label="Select all rows"]')
        ?.getAttribute("aria-checked");
    assert.equal(header(), "false");
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    assert.equal(header(), "mixed");
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    assert.equal(header(), "true");
    assert.match(
      target.querySelector(".selection-actions")?.textContent ?? "",
      /25 selected/,
    );
    bulkButton(target, "Select all 57 matches");
    clickButton(target, '[aria-label="Next page"]');
    await settlePromises();
    assert.equal(header(), "false");
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    assert.match(
      target.querySelector(".selection-actions")?.textContent ?? "",
      /26 selected/,
    );
    harness.searchHistoryBack();
    await settlePromises();
    assert.equal(header(), "true");
    bulkButton(target, "Search").click();
    await settlePromises();
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    assert.equal(header(), "false");
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    bulkButton(target, "Clear all").click();
    await settlePromises();
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const mode of ["explicit", "all matches with an exclusion"]) {
  void test(`retry after a page failure clears ${mode} selection before reloading`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl(
      "http://localhost/test-results?page=1&page_size=25&artefacts=one",
    );
    harness.setAuthHandler(() => Promise.resolve("authenticated"), {
      admin: true,
    });
    const pendingRetry = deferred();
    let searchRequests = 0;
    harness.setHandler((path, options) => {
      if (options.method) return Promise.resolve(null);
      if (++searchRequests === 2) return Promise.reject(new Error("Offline"));
      if (searchRequests === 3) return pendingRetry.promise;
      return Promise.resolve(
        makePage(makeRows(27, 25, 0), { limit: 25, count: 27 }),
      );
    });
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      if (mode === "explicit") {
        clickButton(target, '[aria-label="Select row"]');
      } else {
        clickButton(target, '[aria-label="Select all rows"]');
        await settlePromises();
        bulkButton(target, "Select all 27 matches").click();
        await settlePromises();
        clickButton(target, '[aria-label="Select row"]');
      }
      await settlePromises();
      assert.match(
        target.querySelector(".selection-actions")?.textContent ?? "",
        mode === "explicit" ? /1 selected/ : /26 selected.*1 excluded/,
      );
      clickButton(target, '[aria-label="Next page"]');
      await settlePromises();
      assert.ok(target.querySelector(".retry-button"));
      await openBulkMenu(target);
      assert.equal(bulkButton(target, "Create Rerun Requests…").disabled, true);

      clickButton(target, ".retry-button");
      await settlePromises();
      assert.equal(searchRequests, 3);
      assert.equal(bulkButton(target, "Bulk actions").disabled, true);
      assert.doesNotMatch(
        target.querySelector(".selection-actions")?.textContent ?? "",
        /selected|excluded/,
      );

      // A selected result can move onto this page with a different execution.
      const refreshed = makeRow(27, "refreshed-row");
      refreshed.test_execution.id = 9999;
      pendingRetry.resolve(
        makePage([refreshed, makeRow(99, "new-row")], {
          offset: 25,
          limit: 25,
          count: 27,
        }),
      );
      await settlePromises();
      assert.match(target.textContent, /refreshed-row/);
      assert.equal(bulkButton(target, "Bulk actions").disabled, true);
      assert.equal(
        target
          .querySelector('[aria-label="Select row"]')
          ?.getAttribute("aria-checked"),
        "false",
      );
      assert.equal(
        harness.requests.filter(({ options }) => options.method).length,
        0,
      );

      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, "Create Rerun Requests…").click();
      await settlePromises();
      bulkButton(target, "Create rerun requests").click();
      await settlePromises();
      const write = harness.requests.find(({ options }) => options.method);
      assert.ok(write?.options.body);
      assert.deepEqual(JSON.parse(write.options.body), {
        test_execution_ids: [9999],
        priority: 0,
      });
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("all-matches exclusions expose disabled reasons and never send a broadened mutation", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?page_size=25&artefacts=one",
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler(() =>
    Promise.resolve(makePage(makeRows(29, 25, 0), { limit: 25, count: 29 })),
  );
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 29 matches").click();
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    assert.match(
      target.querySelector(".selection-actions")?.textContent ?? "",
      /28 selected.*1 excluded/,
    );
    await openBulkMenu(target);
    for (const action of target.querySelectorAll('[role="menuitem"]')) {
      assert.ok(action.hasAttribute("disabled"));
      const description = browserWindow?.document.getElementById(
        action.getAttribute("aria-describedby") ?? "",
      );
      assert.match(
        description?.textContent ?? "",
        /exclusions are not supported/,
      );
    }
    assert.deepEqual(
      harness.requests.map(({ path }) => path),
      [
        "test-results/search-page?limit=25&offset=0&include_count=true&artefacts=one",
      ],
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("attach sends cross-page result IDs and refreshes the current page without remounting its grid", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?page_size=25&artefacts=one",
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    permissions: [
      "view_issue",
      "change_issue_attachment",
      "change_issue_attachment_bulk",
      "change_rerun_bulk",
    ],
  });
  let searchRequests = 0;
  harness.setHandler((path) => {
    if (path === "issues/42")
      return Promise.resolve({ id: 42, title: "Local issue" });
    if (path === "issues/42/attach") return Promise.resolve(null);
    if (path === "test-executions/reruns?silent=true")
      return Promise.resolve(null);
    const offset = Number(
      new URL(path, "http://localhost").searchParams.get("offset"),
    );
    const rows = makeRows(28, 25, offset);
    if (++searchRequests >= 3) rows[0].test_execution.id = 9999;
    return Promise.resolve(makePage(rows, { offset, limit: 25, count: 28 }));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    clickButton(target, '[aria-label="Next page"]');
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    const grid = target.querySelector(".sv-grid-root");
    const applied = harness.currentSearchUrl();
    await openBulkMenu(target);
    assert.equal(bulkButton(target, "Attach Issue…").disabled, false);
    bulkButton(target, "Attach Issue…").click();
    await settlePromises();
    const review = target.querySelector("dialog.bulk-issue-review[open]");
    assert.ok(review);
    assert.ok(!review.querySelector("header button"));
    assert.equal(bulkButton(target, "Cancel").disabled, false);
    assert.match(
      review.textContent.replace(/\s+/g, " "),
      /Attach the issue to the 2 selected test results\./,
    );
    assert.doesNotMatch(
      review.textContent,
      /Refresh permissions|Result IDs|Show scope details/,
    );
    const help = review.querySelector(".issue-reference-help");
    assert.ok(help);
    assert.match(help.textContent, /#42/);
    assert.doesNotMatch(help.textContent, /GitHub/);
    await chooseIssue42(target, "https://github.com/org/repo/issues/42");
    assert.equal(bulkButton(target, "Use issue reference").disabled, true);
    await chooseIssue42(target);
    bulkButton(target, "Attach issue").click();
    await settlePromises();
    const mutation = harness.requests.find(
      ({ options }) => options.method === "POST",
    );
    assert.equal(mutation?.path, "issues/42/attach");
    assertBulkSuccess(target, "Attach request for issue #42 completed.");
    assert.equal(mutation.options.body, '{"test_results":[3,28]}');
    assert.equal(
      harness.requests.at(-1)?.path,
      "test-results/search-page?limit=25&offset=25&include_count=true&artefacts=one",
    );
    assert.ok(
      harness.authChecks.length >= 3,
      "menu, open and submit authorize separately",
    );
    assert.equal(harness.currentSearchUrl(), applied);
    assert.equal(target.querySelector(".sv-grid-root"), grid);
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    assert.equal(
      browserWindow?.document.activeElement,
      target.querySelector(".results-page"),
    );
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Create Rerun Requests…").click();
    await settlePromises();
    bulkButton(target, "Create rerun requests").click();
    await settlePromises();
    const rerun = harness.requests.find(({ path }) =>
      path.startsWith("test-executions/reruns"),
    );
    assert.ok(rerun?.options.body);
    assert.deepEqual(JSON.parse(rerun.options.body), {
      test_execution_ids: [9999],
      priority: 0,
    });
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("a detach refresh retains the grid only until it returns no matches", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?issues=42");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  const refresh = deferred();
  let detached = false;
  harness.setHandler((path, options) => {
    if (path === "issues/42") return Promise.resolve({ id: 42 });
    if (path === "issues/42/detach" && options.method === "POST") {
      detached = true;
      return Promise.resolve(null);
    }
    return detached
      ? refresh.promise
      : Promise.resolve(makePage([makeRow(1, "Last match")]));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    const grid = target.querySelector(".sv-grid-root");
    assert.ok(grid);
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Detach Issue…").click();
    await settlePromises();
    await chooseIssue42(target);
    bulkButton(target, "Detach issue").click();
    await settlePromises();
    assert.equal(detached, true);
    assert.equal(target.querySelector(".sv-grid-root"), grid);
    assert.doesNotMatch(target.textContent, /No test results match/);
    refresh.resolve(makePage([]));
    await settlePromises();
    assert.equal(target.querySelector(".sv-grid-root"), null);
    assert.match(
      target.textContent,
      /No test results match the applied filters/,
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("invalid rerun priority explains how to recover without opening an error modal", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?artefacts=one");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler(() =>
    Promise.resolve(makePage([makeRow(1, "One match")])),
  );
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Create Rerun Requests…").click();
    await settlePromises();
    const input = target.querySelector(
      "dialog.bulk-rerun-review input.priority-input",
    );
    assert.ok(input);
    const field = /** @type {HTMLInputElement} */ (
      /** @type {unknown} */ (input)
    );
    const submit = bulkButton(target, "Create rerun requests");
    for (const [value, valid] of /** @type {const} */ ([
      ["1000001", false],
      ["-1000001", false],
      ["1.5", false],
      ["", false],
      ["-1000000", true],
      ["1000000", true],
    ])) {
      field.value = value;
      dispatchBrowserEvent(input, "input");
      await settlePromises();
      assert.equal(submit.disabled, !valid, value);
      assert.equal(input.getAttribute("aria-invalid"), String(!valid));
      const description = input.getAttribute("aria-describedby");
      if (valid) assert.equal(description, null);
      else {
        assert.ok(description);
        assert.equal(
          target.querySelector(`[id="${description}"]`)?.textContent.trim(),
          "Enter a whole number from −1,000,000 to 1,000,000.",
        );
      }
      assert.equal(target.querySelector("dialog.error-dialog[open]"), null);
    }
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const action of ["Attach", "Detach"]) {
  void test(`${action} issue lookup and submission failures appear only in the error modal`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl("http://localhost/test-results?artefacts=one");
    harness.setAuthHandler(() => Promise.resolve("authenticated"), {
      admin: true,
    });
    const { FetchError } = harness;
    let lookupFailed = true;
    const reject = (/** @type {string} */ detail) =>
      Promise.reject(
        new FetchError(
          "FetchError",
          409,
          new Response(JSON.stringify({ detail }), { status: 409 }),
        ),
      );
    harness.setHandler((path) => {
      if (path === "issues/42")
        return lookupFailed
          ? reject("Issue lookup failed")
          : Promise.resolve({ id: 42 });
      if (path === `issues/42/${action.toLowerCase()}`)
        return reject("Issue mutation failed");
      return Promise.resolve(makePage(makeRows(2, 50, 0)));
    });
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, `${action} Issue…`).click();
      await settlePromises();
      const review = target.querySelector("dialog.bulk-issue-review[open]");
      assert.ok(review);
      await chooseIssue42(target);
      assert.match(
        target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
        /Issue lookup failed/,
      );
      assert.doesNotMatch(review.textContent, /Issue lookup failed/);
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      lookupFailed = false;
      await chooseIssue42(target);
      const submit = bulkButton(target, `${action} issue`);
      submit.click();
      await settlePromises();
      assert.match(
        target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
        /Issue mutation failed/,
      );
      assert.doesNotMatch(review.textContent, /Issue mutation failed/);
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      assert.equal(target.querySelector("dialog.error-dialog"), null);
      assert.equal(submit.disabled, false);
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("attachment rule on a compatible zero-result applied query persists independently of selection", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?environments=lab&artefact_stages=",
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  const pendingRule = deferred();
  harness.setHandler((path, options) => {
    if (path === "issues/42")
      return Promise.resolve({
        id: 42,
        attachment_rules: [{ id: 12, enabled: true }],
      });
    if (path === "issues/42/attachment-rules" && options.method === "POST")
      return pendingRule.promise;
    return Promise.resolve(makePage([]));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    const rule = bulkButton(target, "Create Attachment Rule…");
    rule.click();
    await settlePromises();
    const review = target.querySelector("dialog.attachment-rule-review[open]");
    assert.ok(review);
    const note = review.querySelector("p strong");
    assert.equal(note?.textContent, "Note:");
    assert.match(
      note.parentElement?.textContent ?? "",
      /also matches\s+future results/,
    );
    assert.match(
      review.textContent,
      /Use issue reference[\s\S]*Applied filters/,
    );
    assert.match(
      target.querySelector(".issue-reference-help")?.textContent ?? "",
      /GitHub:.*Jira:.*Launchpad:/s,
    );
    assert.equal(
      target.querySelector(".attachment-rule-review dd")?.textContent.trim(),
      "(empty stage)",
    );
    await chooseIssue42(target);
    bulkButton(target, "Create attachment rule").click();
    await settlePromises();
    assert.equal(bulkButton(target, "Submitting…").disabled, true);
    assert.equal(bulkButton(target, "Cancel").disabled, true);
    assert.doesNotMatch(
      review.querySelector(".attachment-rule-body")?.textContent ?? "",
      /Submitting|in flight/,
    );
    assert.equal(target.querySelector(".bulk-success-toast"), null);
    pendingRule.resolve({ id: 12, enabled: true });
    await settlePromises();
    const mutation = harness.requests.find(
      ({ options }) => options.method === "POST",
    );
    assert.ok(mutation?.options.body);
    assert.deepEqual(JSON.parse(mutation.options.body), {
      enabled: true,
      artefact_stages: [""],
      environment_names: ["lab"],
    });
    assert.equal(mutation.path, "issues/42/attachment-rules");
    assert.equal(
      harness.requests.filter(({ path }) =>
        path.startsWith("test-results/search-page?"),
      ).length,
      1,
    );
    assert.equal(
      target.querySelector("dialog.attachment-rule-review[open]"),
      null,
    );
    assert.equal(browserWindow.document.activeElement, rule);
    assert.equal(target.querySelector("dialog.error-dialog"), null);
    assertBulkSuccess(
      target,
      "Enabled attachment rule #12 created for issue #42.",
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("attachment rule picker allows existing issues without issue creation permission", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?artefacts=one&artefacts=two%2C%20candidate",
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    permissions: ["view_issue", "change_attachment_rule"],
  });
  harness.setHandler((path) =>
    Promise.resolve(
      path === "issues/42"
        ? { id: 42, title: "Local issue" }
        : path.startsWith("issues?")
          ? { issues: [] }
          : makePage([]),
    ),
  );
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    bulkButton(target, "Create Attachment Rule…").click();
    await settlePromises();
    assert.deepEqual(
      [...target.querySelectorAll(".criterion-values li")].map((item) =>
        item.textContent.trim(),
      ),
      ["one", "two, candidate"],
    );
    const help = target.querySelector(".issue-reference-help");
    assert.match(help?.textContent ?? "", /#42/);
    assert.doesNotMatch(help?.textContent ?? "", /GitHub|Jira|Launchpad/);
    await chooseIssue42(target, "https://github.com/org/repo/issues/42");
    assert.equal(bulkButton(target, "Use issue reference").disabled, true);
    assert.match(target.textContent, /Choose an existing issue instead/);
    assert.equal(
      harness.requests.some(({ options }) => options.method === "PUT"),
      false,
    );
    await chooseIssue42(target, "a search term");
    assert.doesNotMatch(target.textContent, /That issue reference isn’t valid/);
    await chooseIssue42(target);
    assert.equal(bulkButton(target, "Create attachment rule").disabled, false);
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("detach all matches keeps false, newer predicates and raw metadata in the applied JSON", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  const url = new URL(
    "http://localhost/test-results?page_size=25&artefact_is_archived=false&execution_is_latest=false&test_execution_statuses=ENDED_PREMATURELY",
  );
  url.searchParams.append(
    "execution_metadata",
    `${harness.encodeMetadataPart("serial:🐧")}:${harness.encodeMetadataPart("a,b ")}`,
  );
  harness.resetSearchUrl(url.href);
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    permissions: [
      "view_issue",
      "change_issue_attachment",
      "change_issue_attachment_bulk",
    ],
  });
  harness.setHandler((path) => {
    if (path.startsWith("issues?")) {
      const url = "https://github.com/org/repo/issues/42";
      const issues =
        new URL(path, "http://localhost").searchParams.get("q") === url
          ? [{ id: 42, url }]
          : [];
      return Promise.resolve({ issues, count: issues.length });
    }
    if (path === "issues/42/detach") return Promise.resolve(null);
    return Promise.resolve(
      makePage(makeRows(23_040, 25, 0), { limit: 25, count: 23_040 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 23040 matches").click();
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Detach Issue…").click();
    await settlePromises();
    const review = target.querySelector("dialog.bulk-issue-review[open]");
    assert.ok(review);
    assert.ok(!review.querySelector("header button"));
    assert.equal(bulkButton(target, "Cancel").disabled, false);
    assert.match(
      review.textContent.replace(/\s+/g, " "),
      /Detach the issue from all test results matching the applied filters\. Currently .+ results match; that count may change before you submit\./,
    );
    assert.ok(review.textContent.includes((23_040).toLocaleString()));
    assert.doesNotMatch(
      review.textContent,
      /Refresh permissions|Show scope details|Grid filters/,
    );
    assert.match(
      review.querySelector(".issue-reference-help")?.textContent ?? "",
      /must match an existing Test Observer issue/,
    );
    await chooseIssue42(target, "https://github.com/org/repo/issues/404");
    assert.match(
      target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
      /No exact existing issue/,
    );
    assert.doesNotMatch(review.textContent, /No exact existing issue/);
    assert.equal(bulkButton(target, "Detach issue").disabled, true);
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    await chooseIssue42(target, "https://github.com/org/repo/issues/42");
    assert.match(
      review.textContent,
      /I confirm I’m detaching this issue from the full result set\./,
    );
    assert.equal(bulkButton(target, "Detach issue").disabled, true);
    clickButton(review, '.acknowledgment input[type="checkbox"]');
    await settlePromises();
    assert.equal(bulkButton(target, "Detach issue").disabled, false);
    bulkButton(target, "Detach issue").click();
    await settlePromises();
    const mutation = harness.requests.find(
      ({ options }) => options.method === "POST",
    );
    assert.equal(mutation?.path, "issues/42/detach");
    assertBulkSuccess(target, "Detach request for issue #42 completed.");
    assert.equal(
      harness.requests.some(({ options }) => options.method === "PUT"),
      false,
    );
    assert.ok(mutation.options.body);
    assert.deepEqual(JSON.parse(mutation.options.body), {
      test_results_filters: {
        artefact_is_archived: false,
        execution_is_latest: false,
        test_execution_statuses: ["ENDED_PREMATURELY"],
        execution_metadata: { "serial:🐧": ["a,b "] },
      },
    });
    assert.equal(harness.currentSearchUrl(), url.href);
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const operation of /** @type {const} */ (["Attach", "Detach"])) {
  void test(`${operation} confirms the count for a large explicit selection`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl(
      "http://localhost/test-results?artefacts=one&page_size=100",
    );
    harness.setAuthHandler(() => Promise.resolve("authenticated"), {
      admin: true,
    });
    harness.setHandler(() =>
      Promise.resolve(
        makePage(makeRows(75, 100, 0), { limit: 100, count: 100 }),
      ),
    );
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      clickButton(target, '[aria-label="Select all rows"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, `${operation} Issue…`).click();
      await settlePromises();
      const label = target.querySelector(
        "dialog.bulk-issue-review[open] label.acknowledgment",
      );
      assert.ok(label);
      const action =
        operation === "Attach"
          ? "attach this issue to"
          : "detach this issue from";
      assert.equal(
        label.textContent.trim(),
        `I confirm I want to ${action} 75 results.`,
      );
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

for (const operation of /** @type {const} */ (["Create", "Delete"])) {
  void test(`${operation} rerun confirms above 50 selected results even when they share one execution`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl(
      "http://localhost/test-results?artefacts=one&page_size=100",
    );
    harness.setAuthHandler(() => Promise.resolve("authenticated"), {
      // The server can authorize this single execution via an artefact rule.
      permissions: [],
    });
    const rows = makeRows(51, 100, 0);
    const executionId = rows[0].test_execution.id;
    for (const row of rows) row.test_execution.id = executionId;
    harness.setHandler((path) =>
      Promise.resolve(
        path.startsWith("test-executions/reruns")
          ? null
          : makePage(rows, { limit: 100 }),
      ),
    );
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      clickButton(target, '[aria-label="Select all rows"]');
      await settlePromises();
      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, `${operation} Rerun Requests…`).click();
      await settlePromises();
      assert.ok(
        !target.querySelector("dialog.bulk-rerun-review[open] .acknowledgment"),
      );
      assert.equal(
        bulkButton(target, `${operation} rerun requests`).disabled,
        false,
      );
      bulkButton(target, "Cancel").click();
      await settlePromises();
      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, `${operation} Rerun Requests…`).click();
      await settlePromises();
      const review = target.querySelector("dialog.bulk-rerun-review[open]");
      assert.ok(review);
      assert.ok(!review.querySelector("header button"));
      assert.equal(bulkButton(target, "Cancel").disabled, false);
      assert.doesNotMatch(review.textContent, /Refresh permissions/);
      assert.match(
        review.querySelector(".rerun-scope")?.textContent ?? "",
        /51 selected test results\s+→\s+1 unique execution/,
      );
      assert.equal(
        Boolean(review.querySelector('[aria-label="About rerun priority"]')),
        operation === "Create",
      );
      const submit = bulkButton(target, `${operation} rerun requests`);
      assert.equal(submit.disabled, true);
      const note = review.querySelector(".rerun-scope .exact-scope-note");
      assert.ok(note);
      assert.match(
        note.textContent,
        /filters don’t apply to explicitly\s+selected\s+rows/,
      );
      assert.equal(
        note.textContent
          .replace(/\s+/g, " ")
          .includes("its priority will be set"),
        operation === "Create",
      );
      clickButton(review, '.acknowledgment input[type="checkbox"]');
      await settlePromises();
      assert.equal(submit.disabled, false);
      submit.click();
      submit.click();
      await settlePromises();
      const mutations = harness.requests.filter(
        ({ options }) => options.method,
      );
      assert.equal(mutations.length, 1);
      const [mutation] = mutations;
      assert.equal(
        mutation.options.method,
        operation === "Create" ? "POST" : "DELETE",
      );
      assert.equal(
        mutation.path,
        operation === "Create"
          ? "test-executions/reruns?silent=true"
          : "test-executions/reruns",
      );
      assert.ok(mutation.options.body);
      assert.deepEqual(JSON.parse(mutation.options.body), {
        test_execution_ids: [executionId],
        ...(operation === "Create" ? { priority: 0 } : {}),
      });
      assertBulkSuccess(
        target,
        operation === "Create"
          ? "Bulk rerun creation completed."
          : "Bulk rerun deletion completed.",
      );
      assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("rerun count preview failure stays in the error modal", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl(
    "http://localhost/test-results?page_size=25&artefacts=one",
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  const { FetchError } = harness;
  harness.setHandler((path) => {
    if (path.startsWith("test-results?"))
      return Promise.reject(
        new FetchError("FetchError", 503, new Response(null, { status: 503 })),
      );
    return Promise.resolve(
      makePage(makeRows(51, 25, 0), { limit: 25, count: 51 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 51 matches").click();
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Create Rerun Requests…").click();
    await settlePromises();
    const review = target.querySelector("dialog.bulk-rerun-review[open]");
    assert.ok(review);
    assert.match(
      target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
      /Count preview failed/,
    );
    assert.doesNotMatch(review.textContent, /Count preview failed/);
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    assert.equal(target.querySelector("dialog.error-dialog"), null);
    assert.equal(bulkButton(target, "Create rerun requests").disabled, true);
    assert.equal(
      bulkButton(target, "Close and refresh results").disabled,
      false,
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const { operation, searchCount, previewCount } of [
  { operation: "Create", searchCount: 40, previewCount: 50 },
  { operation: "Create", searchCount: 40, previewCount: 51 },
  { operation: "Delete", searchCount: 60, previewCount: 50 },
  { operation: "Delete", searchCount: 60, previewCount: 51 },
]) {
  void test(`${operation} query rerun confirms based on ${previewCount} eligible results, not ${searchCount} Search results`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl(
      "http://localhost/test-results?page_size=25&artefacts=one&execution_is_latest=false&rerun_is_requested=true",
    );
    harness.setAuthHandler(() => Promise.resolve("authenticated"), {
      admin: true,
    });
    const pendingPreview = deferred();
    harness.setHandler((path, options) => {
      if (options.method) return Promise.resolve(null);
      if (path.startsWith("test-results?")) return pendingPreview.promise;
      return Promise.resolve(
        makePage(makeRows(searchCount, 25, 0), {
          limit: 25,
          count: searchCount,
        }),
      );
    });
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      clickButton(target, '[aria-label="Select all rows"]');
      await settlePromises();
      bulkButton(target, `Select all ${searchCount} matches`).click();
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, `${operation} Rerun Requests…`).click();
      await settlePromises();
      const review = target.querySelector("dialog.bulk-rerun-review[open]");
      assert.ok(review);
      const submit = bulkButton(target, `${operation} rerun requests`);
      assert.equal(submit.disabled, true);
      submit.click();
      assert.equal(
        harness.requests.filter(({ options }) => options.method).length,
        0,
      );
      pendingPreview.resolve({ count: previewCount });
      await settlePromises();
      assert.match(
        review.textContent,
        new RegExp(
          `${searchCount} Search results\\s+→\\s+${previewCount} eligible results`,
        ),
      );
      const confirmation = review.querySelector(
        '.acknowledgment input[type="checkbox"]',
      );
      assert.equal(Boolean(confirmation), previewCount > 50);
      assert.equal(submit.disabled, previewCount > 50);
      if (confirmation) {
        clickButton(review, '.acknowledgment input[type="checkbox"]');
        await settlePromises();
        assert.equal(submit.disabled, false);
      }
      submit.click();
      await settlePromises();
      assert.equal(
        harness.requests.filter(({ options }) => options.method).length,
        1,
      );
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("all-matches rerun uses the same Flutter overrides for preview, link and submission", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  const url =
    "http://localhost/test-results?page_size=25&artefacts=one&execution_is_latest=false&artefact_is_archived=true&rerun_is_requested=true";
  harness.resetSearchUrl(url);
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  const updatedPreview = deferred();
  harness.setHandler((path) => {
    if (path.startsWith("test-results?")) {
      return new URL(path, url).searchParams.get("execution_is_latest") ===
        "false"
        ? updatedPreview.promise
        : Promise.resolve({ count: 60 });
    }
    if (path.startsWith("test-executions/reruns")) return Promise.resolve(null);
    return Promise.resolve(
      makePage(makeRows(51, 25, 0), { limit: 25, count: 51 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 51 matches").click();
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Create Rerun Requests…").click();
    await settlePromises();
    const review = target.querySelector("dialog.bulk-rerun-review[open]");
    assert.ok(review);
    assert.match(review.textContent, /Latest only replaces Older only/);
    assert.match(
      review.textContent,
      /No rerun requested replaces Rerun requested/,
    );
    const latest = [...review.querySelectorAll("label")].find((label) =>
      label.textContent.includes("Only latest test executions"),
    );
    assert.ok(latest);
    assert.match(
      review.textContent,
      /Rerun priority[\s\S]*Only latest test executions/,
    );
    const confirmation = '.acknowledgment input[type="checkbox"]';
    clickButton(review, confirmation);
    await settlePromises();
    const submit = bulkButton(target, "Create rerun requests");
    assert.equal(submit.disabled, false);
    clickButton(latest, 'input[type="checkbox"]');
    await settlePromises();
    const scope = review.querySelector(".rerun-scope");
    assert.ok(scope);
    assert.match(scope.textContent, /51 Search results\s+→\s+Counting…/);
    assert.doesNotMatch(scope.textContent, /60 eligible results/);
    assert.match(
      scope.textContent,
      /Only groups without a rerun request qualify/,
    );
    assert.ok(
      scope.querySelector('.matching-link-placeholder[aria-hidden="true"]'),
    );
    assert.ok(!scope.querySelector("a"));
    assert.ok(!scope.querySelector(confirmation));
    assert.equal(submit.disabled, true);
    updatedPreview.resolve({ count: 55 });
    await settlePromises();
    assert.ok(!scope.querySelector(`${confirmation}:checked`));
    assert.doesNotMatch(review.textContent, /Latest only replaces Older only/);
    assert.match(
      review.querySelector(".rerun-scope")?.textContent ?? "",
      /51 Search results\s+→ 55\s+eligible results/,
    );
    const preview = harness.requests
      .filter(({ path }) => path.startsWith("test-results?"))
      .at(-1);
    assert.ok(preview);
    const link = review.querySelector(".rerun-scope a")?.getAttribute("href");
    assert.ok(link);
    for (const [field, expected] of [
      ["execution_is_latest", "false"],
      ["artefact_is_archived", "false"],
      ["rerun_is_requested", "false"],
    ]) {
      assert.equal(
        new URL(preview.path, url).searchParams.get(field),
        expected,
      );
      assert.equal(new URL(link, url).searchParams.get(field), expected);
    }
    assert.equal(submit.disabled, true);
    clickButton(review, confirmation);
    await settlePromises();
    assert.equal(submit.disabled, false);
    submit.click();
    await settlePromises();
    const mutation = harness.requests.find(
      ({ options }) => options.method === "POST",
    );
    assert.ok(mutation?.options.body);
    assert.deepEqual(JSON.parse(mutation.options.body), {
      test_results_filters: {
        artefacts: ["one"],
        execution_is_latest: false,
        artefact_is_archived: false,
        rerun_is_requested: false,
      },
      priority: 0,
    });
    assert.equal(harness.currentSearchUrl(), url);
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("date-only all matches enables reruns without enabling issue mutations", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  const date = "2026-01-01T00:00:00Z";
  harness.resetSearchUrl(
    `http://localhost/test-results?page_size=25&from_date=${encodeURIComponent(date)}`,
  );
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    permissions: [
      "view_issue",
      "change_issue_attachment",
      "change_issue_attachment_bulk",
      "change_rerun_bulk",
    ],
  });
  harness.setHandler((path) => {
    if (path.startsWith("test-results?")) return Promise.resolve({ count: 10 });
    if (path === "test-executions/reruns") return Promise.resolve(null);
    return Promise.resolve(
      makePage(makeRows(30, 25, 0), { limit: 25, count: 30 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 30 matches").click();
    await settlePromises();
    await openBulkMenu(target);
    assert.equal(bulkButton(target, "Attach Issue…").disabled, true);
    assert.equal(bulkButton(target, "Detach Issue…").disabled, true);
    assert.equal(bulkButton(target, "Create Rerun Requests…").disabled, false);
    bulkButton(target, "Delete Rerun Requests…").click();
    await settlePromises();
    const preview = harness.requests.find(({ path }) =>
      path.startsWith("test-results?"),
    );
    assert.ok(preview);
    const params = new URL(preview.path, "http://localhost").searchParams;
    assert.equal(params.get("from_date"), date);
    assert.equal(params.get("rerun_is_requested"), "true");
    const submit = bulkButton(target, "Delete rerun requests");
    assert.equal(submit.disabled, false);
    submit.click();
    await settlePromises();
    const mutation = harness.requests.find(
      ({ options }) => options.method === "DELETE",
    );
    assert.ok(mutation?.options.body);
    assert.deepEqual(JSON.parse(mutation.options.body), {
      test_results_filters: { from_date: date, rerun_is_requested: true },
    });
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const action of /** @type {const} */ (["Create", "Delete"])) {
  void test(`${action} rerun permission denial opens an error modal and permits only manual retry`, async () => {
    assert.ok(harness);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl("http://localhost/test-results?artefacts=one");
    const pendingPermissions = deferred();
    let delayPermissions = false;
    harness.setAuthHandler(
      async () => {
        if (delayPermissions) await pendingPermissions.promise;
        return "authenticated";
      },
      {
        permissions: ["change_rerun_bulk"],
      },
    );
    const { FetchError } = harness;
    const method = action === "Create" ? "POST" : "DELETE";
    const pendingDenial = deferred();
    let allowed = false;
    harness.setHandler((path) => {
      if (path.startsWith("test-executions/reruns"))
        return allowed ? Promise.resolve(null) : pendingDenial.promise;
      return Promise.resolve(makePage(makeRows(2, 50, 0)));
    });
    const { component, target } = mountInDocument();
    try {
      await settlePromises();
      clickButton(target, '[aria-label="Select all rows"]');
      await settlePromises();
      const header = () =>
        target
          .querySelector('[aria-label="Select all rows"]')
          ?.getAttribute("aria-checked");
      const selectedRow = () =>
        target
          .querySelector('[aria-label="Select row"]')
          ?.getAttribute("aria-checked");
      assert.equal(header(), "true");
      await openBulkMenu(target);
      bulkButton(target, `${action} Rerun Requests…`).click();
      await settlePromises();
      const submit = bulkButton(target, `${action} rerun requests`);
      assert.equal(submit.disabled, false);
      assert.equal(header(), "true");
      assert.equal(selectedRow(), "true");
      delayPermissions = true;
      submit.focus();
      submit.click();
      await settlePromises();
      assert.equal(submit.disabled, true);
      assert.equal(submit.textContent.trim(), "Submitting…");
      assert.equal(bulkButton(target, "Cancel").disabled, true);
      assert.doesNotMatch(
        target.querySelector(".bulk-rerun-body")?.textContent ?? "",
        /Submitting|in flight|Checking permissions/,
      );
      assert.equal(header(), "true");
      assert.equal(selectedRow(), "true");
      assert.equal(
        harness.requests.some(({ options }) => options.method === method),
        false,
      );
      delayPermissions = false;
      pendingPermissions.resolve(undefined);
      await settlePromises();
      pendingDenial.reject(
        new FetchError("FetchError", 403, new Response(null, { status: 403 })),
      );
      await settlePromises();
      assert.match(
        target.querySelector('dialog.error-dialog[open][role="alertdialog"]')
          ?.textContent ?? "",
        /server denied permission to modify rerun requests for this selection \(403\)/,
      );
      submit.click();
      await settlePromises();
      const writes = () =>
        harness?.requests.filter(({ options }) => options.method === method) ??
        [];
      assert.equal(writes().length, 1);
      assert.equal(target.querySelector(".bulk-success-toast"), null);
      assert.ok(
        !target.querySelector("dialog.bulk-rerun-review[open] [role=alert]"),
      );
      assert.doesNotMatch(
        target.querySelector("dialog.bulk-rerun-review[open]")?.textContent ??
          "",
        /Close and refresh results/,
      );
      assert.ok(
        target.querySelector("dialog.error-dialog[open] footer button"),
      );
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      assert.ok(!target.querySelector("dialog.error-dialog"));
      assert.ok(target.querySelector("dialog.bulk-rerun-review[open]"));
      assert.equal(submit.disabled, false);
      assert.ok(submit === browserWindow?.document.activeElement);
      assert.equal(writes().length, 1);
      assert.equal(header(), "true");
      assert.equal(selectedRow(), "true");
      allowed = true;
      submit.click();
      await settlePromises();
      assert.equal(writes().length, 2);
      assert.equal(writes()[0].options.body, writes()[1].options.body);
      assert.ok(!target.querySelector("dialog.bulk-rerun-review[open]"));
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("rerun submits for a server-authorized artefact scope without global change_rerun", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?artefacts=amr-test");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    permissions: ["change_rerun_bulk"],
  });
  const rows = makeRows(2, 50, 0);
  harness.setHandler((path) => {
    if (path === "test-executions/reruns?silent=true")
      // Simulate the server accepting an artefact-matching-rule grant.
      return Promise.resolve(null);
    return Promise.resolve(makePage(rows));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    await openBulkMenu(target);
    assert.equal(bulkButton(target, "Create Rerun Requests…").disabled, false);
    bulkButton(target, "Create Rerun Requests…").click();
    await settlePromises();
    const submit = bulkButton(target, "Create rerun requests");
    assert.equal(submit.disabled, false);
    submit.click();
    await settlePromises();
    const write = harness.requests.find(
      ({ path, options }) =>
        path === "test-executions/reruns?silent=true" &&
        options.method === "POST",
    );
    assert.ok(write?.options.body);
    assert.deepEqual(JSON.parse(write.options.body), {
      test_execution_ids: [101, 102],
      priority: 0,
    });
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("a review permanently revokes on an observed page change, and Escape restores focus", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  harness.resetApi();
  harness.resetAuth();
  const initialUrl =
    "http://localhost/test-results?page=1&page_size=25&artefacts=one";
  harness.resetSearchUrl(initialUrl);
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler((path) => {
    if (path === "issues/42") return Promise.resolve({ id: 42 });
    const offset = Number(
      new URL(path, "http://localhost").searchParams.get("offset"),
    );
    return Promise.resolve(
      makePage(makeRows(29, 25, offset), { limit: 25, offset, count: 29 }),
    );
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Attach Issue…").click();
    await settlePromises();
    await chooseIssue42(target);
    assert.equal(bulkButton(target, "Attach issue").disabled, false);
    harness.resetSearchUrl(initialUrl.replace("page=1", "page=2"));
    await settlePromises();
    harness.resetSearchUrl(initialUrl);
    await settlePromises();
    assert.equal(bulkButton(target, "Attach issue").disabled, true);
    const review = target.querySelector("dialog.bulk-issue-review[open]");
    assert.ok(review);
    const error = target.querySelector("dialog.error-dialog[open]");
    assert.ok(error);
    assert.match(error.textContent, /Nothing further will be submitted/);
    assert.doesNotMatch(
      review.textContent,
      /Nothing further will be submitted/,
    );
    error.dispatchEvent(
      new browserWindow.KeyboardEvent("keydown", {
        key: "Escape",
        bubbles: true,
      }),
    );
    await settlePromises();
    assert.equal(target.querySelector("dialog.error-dialog"), null);
    assert.equal(
      browserWindow.document.activeElement,
      bulkButton(target, "Cancel"),
    );
    review.dispatchEvent(
      new browserWindow.KeyboardEvent("keydown", {
        key: "Escape",
        bubbles: true,
      }),
    );
    await settlePromises();
    assert.equal(
      browserWindow.document.activeElement,
      bulkButton(target, "Bulk actions"),
    );
    assert.equal(
      harness.requests.some(({ options }) => options.method === "POST"),
      false,
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("a rule retry retains its issue only until the review closes", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?environments=first");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  const { FetchError } = harness;
  harness.setHandler((path, options) => {
    if (path === "issues" && options.method === "PUT")
      return Promise.resolve({ id: 41 });
    if (path === "issues/41/attachment-rules") {
      return Promise.reject(
        new FetchError(
          "FetchError",
          409,
          new Response('{"detail":"Known rule failure"}', { status: 409 }),
        ),
      );
    }
    if (path === "issues/42")
      return Promise.resolve({
        id: 42,
        attachment_rules: [{ id: 12, enabled: true }],
      });
    if (path === "issues/42/attachment-rules")
      return Promise.resolve({ id: 12, enabled: true });
    return Promise.resolve(makePage([]));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    bulkButton(target, "Create Attachment Rule…").click();
    await settlePromises();
    const review = target.querySelector("dialog.attachment-rule-review[open]");
    assert.ok(review);
    assert.equal(review.querySelector("header button"), null);
    assert.doesNotMatch(review.textContent, /Refresh permissions/);
    await chooseIssue42(target, "https://github.com/proj/repo/issues/41");
    const submit = bulkButton(target, "Create attachment rule");
    submit.click();
    await settlePromises();
    assert.match(
      target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
      /Known rule failure/,
    );
    assert.doesNotMatch(review.textContent, /Known rule failure/);
    assert.match(target.textContent, /Issue #41 was created or found/);
    assert.equal(submit.disabled, true);
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    assert.equal(target.querySelector("dialog.error-dialog"), null);
    assert.equal(browserWindow.document.activeElement, submit);
    const checksBeforeRetry = harness.authChecks.length;
    assert.equal(bulkButton(target, "Create attachment rule").disabled, false);
    bulkButton(target, "Create attachment rule").click();
    await settlePromises();
    assert.equal(harness.authChecks.length, checksBeforeRetry + 1);
    assert.deepEqual(
      harness.requests
        .filter(({ options }) => options.method)
        .map(({ path }) => path),
      ["issues", "issues/41/attachment-rules", "issues/41/attachment-rules"],
    );

    bulkButton(target, "Dismiss").click();
    await settlePromises();
    bulkButton(target, "Cancel").click();
    await settlePromises();
    harness.resetSearchUrl("http://localhost/test-results?environments=second");
    await settlePromises();
    bulkButton(target, "Create Attachment Rule…").click();
    await settlePromises();
    assert.equal(bulkButton(target, "Create attachment rule").disabled, true);
    assert.doesNotMatch(target.textContent, /Issue #41 was created or found/);
    await chooseIssue42(target);
    bulkButton(target, "Create attachment rule").click();
    await settlePromises();
    const write = harness.requests
      .filter(({ options }) => options.method)
      .at(-1);
    assert.equal(write?.path, "issues/42/attachment-rules");
    assert.ok(write.options.body);
    assert.deepEqual(JSON.parse(write.options.body), {
      enabled: true,
      environment_names: ["second"],
    });
    assert.match(target.textContent, /rule #12 created for issue #42/);
  } finally {
    await unmountFromDocument(component, target);
  }
});

for (const reopen of [false, true]) {
  void test(`a failed attachment-rule permission check recovers ${reopen ? "after reopening" : "in the same review"}`, async () => {
    assert.ok(harness);
    assert.ok(browserWindow);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl("http://localhost/test-results?environments=lab");
    let apiUp = true;
    const pendingRetry = deferred();
    let delayRetry = false;
    harness.setAuthHandler(
      async () => {
        if (delayRetry) await pendingRetry.promise;
        return apiUp ? "authenticated" : "unknown";
      },
      { admin: true },
    );
    harness.setHandler((path) => {
      if (path === "issues/42")
        return Promise.resolve({
          id: 42,
          attachment_rules: [{ id: 12, enabled: true }],
        });
      if (path === "issues/42/attachment-rules")
        return Promise.resolve({ id: 12, enabled: true });
      return Promise.resolve(makePage([]));
    });
    const { component, target } = mountInDocument();
    try {
      const writes = () =>
        harness?.requests.filter(({ options }) => options.method) ?? [];
      await settlePromises();
      bulkButton(target, "Create Attachment Rule…").click();
      await settlePromises();
      await chooseIssue42(target);
      const submit = bulkButton(target, "Create attachment rule");
      apiUp = false;
      submit.click();
      await settlePromises();
      assert.match(
        target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
        /Could not verify permissions/,
      );
      assert.equal(writes().length, 0);
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      assert.equal(submit.disabled, false);
      assert.equal(browserWindow.document.activeElement, submit);
      assert.equal(target.querySelector("dialog.error-dialog"), null);
      assert.doesNotMatch(
        target.querySelector(".attachment-rule-body")?.textContent ?? "",
        /Could not verify permissions/,
      );

      if (reopen) {
        bulkButton(target, "Cancel").click();
        await settlePromises();
        bulkButton(target, "Create Attachment Rule…").click();
        await settlePromises();
        assert.match(
          target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
          /Could not verify permissions/,
        );
        bulkButton(target, "Dismiss").click();
        await settlePromises();
        assert.equal(target.querySelector("dialog.error-dialog"), null);
        assert.equal(
          bulkButton(target, "Create attachment rule").disabled,
          true,
        );
        apiUp = true;
        delayRetry = true;
        bulkButton(target, "Retry permission check").click();
        await settlePromises();
        assert.equal(
          bulkButton(target, "Checking permissions…").disabled,
          true,
        );
        assert.doesNotMatch(
          target.querySelector(".attachment-rule-body [role=status]")
            ?.textContent ?? "",
          /Checking permissions/,
        );
        delayRetry = false;
        pendingRetry.resolve(undefined);
        await settlePromises();
        assert.equal(writes().length, 0);
        await chooseIssue42(target);
      } else {
        apiUp = true;
      }

      bulkButton(target, "Create attachment rule").click();
      await settlePromises();
      assert.deepEqual(
        writes().map(({ path }) => path),
        ["issues/42/attachment-rules"],
      );
      assertBulkSuccess(
        target,
        "Enabled attachment rule #12 created for issue #42.",
      );
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

for (const action of ["Attach", "Detach", "Create", "Delete"]) {
  void test(`${action} review thaws after a failed preflight and blocks retry after an uncertain write`, async () => {
    assert.ok(harness);
    assert.ok(browserWindow);
    harness.resetApi();
    harness.resetAuth();
    harness.resetSearchUrl("http://localhost/test-results?artefacts=one");
    let reserved = true;
    let delayAuth = false;
    const opening = deferred();
    const submitting = deferred();
    let pendingAuth = opening;
    harness.setAuthHandler(
      async () => {
        if (delayAuth) await pendingAuth.promise;
        return reserved ? "authenticated" : "unknown";
      },
      { admin: true },
    );
    const pendingWrite = deferred();
    const pendingRefresh = deferred();
    let searchRequests = 0;
    let writeRequests = 0;
    const isIssue = action === "Attach" || action === "Detach";
    const label = `${action}${isIssue ? " issue" : " rerun requests"}`;
    harness.setHandler((path, options) => {
      if (options.method) {
        writeRequests++;
        return writeRequests === 1
          ? pendingWrite.promise
          : Promise.resolve(null);
      }
      if (path === "issues/42") return Promise.resolve({ id: 42 });
      if (++searchRequests === 2) return pendingRefresh.promise;
      return Promise.resolve(makePage(makeRows(2, 50, 0)));
    });
    const { component, target } = mountInDocument();
    try {
      const writes = () =>
        harness?.requests.filter(({ options }) => options.method).length;
      await settlePromises();
      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      delayAuth = true;
      bulkButton(
        target,
        `${action}${isIssue ? " Issue" : " Rerun Requests"}…`,
      ).click();
      await settlePromises();
      const body = target.querySelector(
        isIssue ? ".bulk-issue-body" : ".bulk-rerun-body",
      );
      assert.ok(body);
      assert.doesNotMatch(body.textContent, /Checking permissions/);
      delayAuth = false;
      opening.resolve(undefined);
      await settlePromises();
      if (isIssue) await chooseIssue42(target);
      const submit = bulkButton(target, label);
      assert.equal(submit.disabled, false);
      reserved = false;
      submit.click();
      await settlePromises();
      assert.match(
        target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
        /Could not verify permissions/,
      );
      assert.equal(writes(), 0);
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      assert.equal(submit.disabled, false);
      assert.equal(browserWindow.document.activeElement, submit);
      assert.equal(writes(), 0);

      reserved = true;
      pendingAuth = submitting;
      delayAuth = true;
      const chooseAnother = isIssue
        ? bulkButton(target, "Choose another issue")
        : null;
      submit.click();
      submit.click();
      await settlePromises();
      assert.doesNotMatch(body.textContent, /Checking permissions/);
      assert.equal(writes(), 0);
      if (chooseAnother) {
        assert.equal(bulkButton(target, "Choose another issue"), chooseAnother);
        assert.equal(chooseAnother.disabled, true);
      }
      delayAuth = false;
      submitting.resolve(undefined);
      await settlePromises();
      assert.equal(writes(), 1);
      assert.equal(bulkButton(target, "Cancel").disabled, true);
      pendingWrite.reject(new Error("Response lost"));
      await settlePromises();
      assert.match(
        target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
        /Outcome unknown/,
      );
      bulkButton(target, "Dismiss").click();
      await settlePromises();
      assert.equal(submit.disabled, true);
      assert.equal(bulkButton(target, "Cancel").disabled, false);
      assert.equal(
        bulkButton(target, "Close and refresh results").disabled,
        false,
      );
      assert.match(
        target.querySelector(isIssue ? ".bulk-issue-body" : ".bulk-rerun-body")
          ?.textContent ?? "",
        /refresh results before submitting again/i,
      );
      submit.click();
      await settlePromises();
      assert.equal(writes(), 1);

      bulkButton(target, "Close and refresh results").click();
      await settlePromises();
      assert.equal(searchRequests, 2);
      assert.equal(bulkButton(target, "Bulk actions").disabled, true);
      assert.equal(
        target
          .querySelector('[aria-label="Select row"]')
          ?.getAttribute("aria-checked"),
        "false",
      );
      const refreshedRows = makeRows(2, 50, 0);
      refreshedRows[0].test_execution.id = 9999;
      pendingRefresh.resolve(makePage(refreshedRows));
      await settlePromises();
      assert.equal(bulkButton(target, "Bulk actions").disabled, true);
      assert.equal(
        target
          .querySelector('[aria-label="Select row"]')
          ?.getAttribute("aria-checked"),
        "false",
      );
      assert.equal(writes(), 1);

      // Reselecting captures the refreshed execution rather than the old one.
      clickButton(target, '[aria-label="Select row"]');
      await settlePromises();
      await openBulkMenu(target);
      bulkButton(target, "Create Rerun Requests…").click();
      await settlePromises();
      bulkButton(target, "Create rerun requests").click();
      await settlePromises();
      const secondWrite = harness.requests.filter(
        ({ options }) => options.method,
      )[1];
      assert.ok(secondWrite.options.body);
      assert.deepEqual(JSON.parse(secondWrite.options.body), {
        test_execution_ids: [9999],
        priority: 0,
      });
    } finally {
      await unmountFromDocument(component, target);
    }
  });
}

void test("uncertain all-matches mutation refresh clears the selection rule", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?artefacts=one");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler((path, options) => {
    if (options.method) return Promise.reject(new Error("Response lost"));
    if (path === "issues/42") return Promise.resolve({ id: 42 });
    return Promise.resolve(makePage(makeRows(3, 2, 0), { count: 3 }));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select all rows"]');
    await settlePromises();
    bulkButton(target, "Select all 3 matches").click();
    await settlePromises();
    await openBulkMenu(target);
    bulkButton(target, "Attach Issue…").click();
    await settlePromises();
    await chooseIssue42(target);
    bulkButton(target, "Attach issue").click();
    await settlePromises();
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    bulkButton(target, "Close and refresh results").click();
    await settlePromises();
    assert.equal(bulkButton(target, "Bulk actions").disabled, true);
    assert.equal(
      target
        .querySelector('[aria-label="Select all rows"]')
        ?.getAttribute("aria-checked"),
      "false",
    );
    assert.equal(
      harness.requests.filter(({ options }) => options.method).length,
      1,
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("an unconfirmed attachment rule stays non-retryable after dismissing its error modal", async () => {
  assert.ok(harness);
  assert.ok(browserWindow);
  harness.resetApi();
  harness.resetAuth();
  harness.resetSearchUrl("http://localhost/test-results?environments=lab");
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler((path) => {
    if (path === "issues/42")
      return Promise.resolve({ id: 42, attachment_rules: [] });
    if (path === "issues/42/attachment-rules")
      return Promise.resolve({ id: 12, enabled: true });
    return Promise.resolve(makePage([]));
  });
  const { component, target } = mountInDocument();
  try {
    await settlePromises();
    bulkButton(target, "Create Attachment Rule…").click();
    await settlePromises();
    await chooseIssue42(target);
    const submit = bulkButton(target, "Create attachment rule");
    submit.click();
    await settlePromises();
    assert.match(
      target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
      /Outcome unknown or unconfirmed/,
    );
    assert.equal(target.querySelector(".bulk-success-toast"), null);
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    const cancel = bulkButton(target, "Cancel");
    assert.equal(browserWindow.document.activeElement, cancel);
    assert.equal(submit.disabled, true);
    submit.click();
    await settlePromises();
    assert.equal(
      harness.requests.filter(({ options }) => options.method === "POST")
        .length,
      1,
    );
    assert.ok(target.querySelector("dialog.attachment-rule-review[open]"));
    cancel.click();
    await settlePromises();
    assert.equal(
      target.querySelector("dialog.attachment-rule-review[open]"),
      null,
    );
  } finally {
    await unmountFromDocument(component, target);
  }
});

void test("pending accepted paging blocks stale selection and writes before the URL commits", async () => {
  assert.ok(harness);
  harness.resetApi();
  harness.resetAuth();
  const initialUrl =
    "http://localhost/test-results?page=1&page_size=25&artefacts=one";
  harness.resetSearchUrl(initialUrl);
  harness.setAuthHandler(() => Promise.resolve("authenticated"), {
    admin: true,
  });
  harness.setHandler((path) => {
    if (path === "issues/42") return Promise.resolve({ id: 42 });
    const offset = Number(
      new URL(path, "http://localhost").searchParams.get("offset"),
    );
    return Promise.resolve(
      makePage(makeRows(29, 25, offset), { count: 29, limit: 25, offset }),
    );
  });
  const { component, target } = mountInDocument();
  const first = deferred();
  const second = deferred();
  const third = deferred();
  try {
    await settlePromises();
    clickButton(target, '[aria-label="Select row"]');
    await settlePromises();
    await openBulkMenu(target);
    const header = target.querySelector('[aria-label="Select all rows"]');
    assert.ok(header);
    const attach = bulkButton(target, "Attach Issue…");
    const rule = bulkButton(target, "Create Attachment Rule…");
    const clear = bulkButton(target, "Clear selection");
    assert.equal(attach.disabled, false);
    harness.deferNextNavigation(first.promise.then(Boolean));
    clickButton(target, '[aria-label="Next page"]');
    // Invoke callbacks immediately, before the next render disables the buttons.
    clickButton(target, '[aria-label="Select all rows"]');
    clickButton(target, 'tbody [aria-label="Select row"]');
    clear.click();
    rule.click();
    attach.click();
    await settlePromises();
    assert.equal(harness.currentSearchUrl(), initialUrl);
    assert.equal(header.isConnected, true);
    assert.equal(attach.disabled, true);
    assert.equal(rule.disabled, true);
    assert.equal(target.querySelector("dialog[open]"), null);
    assert.match(
      target.querySelector(".selection-actions")?.textContent ?? "",
      /\b1 selected\b/,
    );
    first.resolve(false);
    await settlePromises();

    // An open review is permanently revoked even if the accepted navigation
    // aborts and both the committed response and the selected IDs stay put.
    await openBulkMenu(target);
    attach.click();
    await settlePromises();
    await chooseIssue42(target);
    const submit = bulkButton(target, "Attach issue");
    assert.equal(submit.disabled, false);
    harness.deferNextNavigation(second.promise.then(Boolean));
    clickButton(target, '[aria-label="Next page"]');
    submit.click();
    await settlePromises();
    assert.equal(harness.currentSearchUrl(), initialUrl);
    assert.equal(submit.disabled, true);
    assert.match(
      target.querySelector("dialog.error-dialog[open]")?.textContent ?? "",
      /Scope or session changed/,
    );
    second.resolve(false);
    await settlePromises();
    assert.equal(submit.disabled, true);
    assert.equal(
      harness.requests.some(({ options }) => options.method),
      false,
    );
    bulkButton(target, "Dismiss").click();
    await settlePromises();
    bulkButton(target, "Cancel").click();
    await settlePromises();

    harness.deferNextNavigation(third.promise.then(Boolean));
    clickButton(target, '[aria-label="Next page"]');
    third.resolve(true);
    await settlePromises();
    assert.match(harness.currentSearchUrl(), /page=2/);
    assert.match(
      target.querySelector(".selection-actions")?.textContent ?? "",
      /\b1 selected\b/,
    );
    assert.equal(
      target
        .querySelector('[aria-label="Select all rows"]')
        ?.getAttribute("aria-checked"),
      "false",
    );
  } finally {
    first.resolve(false);
    second.resolve(false);
    third.resolve(false);
    await unmountFromDocument(component, target);
  }
});
