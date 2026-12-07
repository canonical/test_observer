// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { before, test } from "node:test";
import { resolve } from "node:path";
import { build } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

/** @type {typeof import('./test-results-bulk-entry')} */
let model;
const families = ["generic"];
const ready = {
  available: true,
  loading: false,
  moving: false,
  accessError: false,
  unapplied: false,
  mutating: false,
};
const parse = (
  /** @type {string | URLSearchParams} */ input = "artefacts=one",
) => model.parseSearchFilters(new URLSearchParams(input), families);
const pair = (/** @type {string} */ category, /** @type {string} */ value) =>
  `${Buffer.from(category).toString("base64")}:${Buffer.from(value).toString("base64")}`;
/** @template T @param {import('../src/lib/testResultsBulk').Capability<T>} result @returns {T} */
function value(result) {
  assert.ok(result.ok, result.ok ? "" : result.reason);
  return result.value;
}
/** @param {import('../src/lib/testResultsBulk').Capability<unknown>} result @param {RegExp} reason */
function denied(result, reason) {
  assert.equal(result.ok, false);
  assert.match(result.reason, reason);
}
const json = (/** @type {unknown} */ body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
/** @param {string} [input] */
function selected(input) {
  const query = parse(input);
  const selection = new model.TestResultsSelection();
  selection.setQuery(model.selectionQuery(query));
  selection.updateCount(100);
  const page = selection.page([11, 12], () => true, [
    { resultId: 11, executionId: 501 },
    { resultId: 12, executionId: 501 },
  ]);
  page.toggle([11, 12], true);
  return { selection, page, query };
}
/** @param {string} [input] */
function queryTarget(input) {
  const { selection, page, query } = selected(input);
  page.toggleAllMatches();
  return value(model.freezeBulkTarget(selection.snapshot(), query, ready));
}

before(async () => {
  const built = /** @type {{output: {type: string; code: string}[]}[]} */ (
    /** @type {unknown} */ (
      await build({
        configFile: false,
        logLevel: "silent",
        plugins: [svelte({ compilerOptions: { runes: true } })],
        resolve: { alias: { $lib: resolve("src/lib") } },
        build: {
          write: false,
          lib: { entry: "tests/test-results-bulk-entry.js", formats: ["es"] },
          rolldownOptions: { output: { codeSplitting: false } },
        },
      })
    )
  );
  const bundle = built[0].output.find((item) => item.type === "chunk");
  assert.ok(bundle);
  // eslint-disable-next-line @typescript-eslint/no-unsafe-assignment
  model = await import(
    `data:text/javascript;base64,${Buffer.from(bundle.code).toString("base64")}`
  );
});

void test("rule confirmation requires a positive ID, enabled state and verified chosen-issue membership", () => {
  assert.equal(model.createdRule({ id: 10, enabled: true }), 10);
  for (const body of [
    null,
    {},
    { id: 0, enabled: true },
    { id: 10, enabled: false },
    { id: 10, enabled: "true" },
  ])
    assert.throws(() => model.createdRule(body), /valid enabled/);
  model.confirmRuleIssue(
    { id: 123, attachment_rules: [{ id: 10, enabled: true }] },
    123,
    10,
  );
  for (const body of [
    null,
    { id: 99, attachment_rules: [{ id: 10, enabled: true }] },
    { id: 123, attachment_rules: [] },
    { id: 123, attachment_rules: [{ id: 10, enabled: false }] },
  ])
    assert.throws(() => {
      model.confirmRuleIssue(body, 123, 10);
    }, /belongs to the chosen issue/);
  assert.deepEqual(
    model.ruleCriteria(
      {
        families: ["charm"],
        artefacts: ["first", "second, candidate"],
        artefact_stages: [""],
        environment_names: ["lab"],
        test_case_names: ["case"],
        execution_metadata: { "literal:🐧": ["value, "] },
      },
      (value) => (value === "charm" ? "Charms" : value),
    ),
    [
      { label: "Family", kind: "values", values: ["Charms"] },
      {
        label: "Artefact",
        kind: "values",
        values: ["first", "second, candidate"],
      },
      { label: "Artefact Stage", kind: "values", values: ["(empty stage)"] },
      { label: "Environment", kind: "values", values: ["lab"] },
      { label: "Test Case", kind: "values", values: ["case"] },
      {
        label: "Execution Metadata",
        kind: "metadata",
        entries: [["literal:🐧", ["value, "]]],
      },
    ],
  );
});

void test("issue references accept only positive safe internal IDs at this origin/base or exact legacy routes", () => {
  for (const input of [
    "123",
    "#123",
    "/wip/issues/123",
    "https://observer.test/wip/issues/123",
    "https://observer.test/#/issues/123",
    "/wip/#/issues/123",
  ])
    assert.deepEqual(
      value(model.parseIssueReference(input, "https://observer.test", "/wip")),
      { kind: "internal", id: 123 },
    );
  for (const input of [
    "0",
    "-1",
    "9007199254740992",
    "1,2",
    "1.2",
    "javascript:alert(1)",
    "https://foreign.test/wip/issues/123",
    "https://foreign.test/#/issues/123",
    "/issues/123",
    "/wip/issues/123/extra",
    "/wip/issues/123?other=1",
    "/wip/issues/123#extra",
    "/wip/issues/%31",
    "//observer.test/wip/issues/123",
    "https://u:p@observer.test/wip/issues/123",
    "/other/../wip/issues/123",
    "/wip\\issues\\123",
    "data:text/html,123",
  ])
    denied(
      model.parseIssueReference(input, "https://observer.test", "/wip"),
      /positive issue ID/,
    );
  assert.deepEqual(
    value(model.parseIssueReference("/issues/1", "https://observer.test", "")),
    { kind: "internal", id: 1 },
  );
});

void test("supported tracker references canonicalize like existing backend source/project/key, without arbitrary HTTP(S) URLs", () => {
  for (const [input, canonical] of [
    [
      "http://github.com/ORG/Repo/issues/123",
      "https://github.com/org/repo/issues/123",
    ],
    [
      "https://warthogs.atlassian.net/browse/team-123",
      "https://warthogs.atlassian.net/browse/TEAM-123",
    ],
    [
      "https://bugs.launchpad.net/Ubuntu/+source/linux/+bug/123",
      "https://bugs.launchpad.net/ubuntu/+bug/123",
    ],
  ])
    assert.deepEqual(
      value(model.parseIssueReference(input, "https://observer.test", "/wip")),
      { kind: "external", url: canonical },
    );
  for (const input of [
    "https://example.test/issue/123",
    "ftp://github.com/a/b/issues/1",
    "https://github.com.evil.test/a/b/issues/1",
    "https://github.com:444/a/b/issues/1",
    "https://github.com/a/b/pull/1",
    "https://github.com/a/b/issues/1?x=1",
    "https://github.com/a/b/issues/1#comment",
    "https://evil@github.com/a/b/issues/1",
    "https://jira.example/browse/TEAM-1",
  ])
    denied(
      model.parseIssueReference(input, "https://observer.test", "/wip"),
      /supported/,
    );
});

void test("detach lookup is bounded and exact, never fuzzy first, never enumerates and never creates", async () => {
  const original = globalThis.fetch;
  const canonical = "https://github.com/org/repo/issues/123";
  const reference = { kind: /** @type {const} */ ("external"), url: canonical };
  const exact = {
    id: 7,
    url: canonical,
    source: "github",
    project: "org/repo",
    key: "123",
    title: "Exact issue",
  };
  const fuzzy = { ...exact, id: 8, url: `${canonical}4`, title: "Fuzzy issue" };
  try {
    for (const [body, accepted] of [
      [{ issues: [fuzzy, exact], count: 2 }, true],
      [{ issues: [fuzzy], count: 1 }, false],
      [{ issues: [], count: 0 }, false],
      [{ issues: [exact, { ...exact, id: 9 }], count: 2 }, false],
      [{ issues: [exact], count: 11 }, false],
      [{ issues: [exact], count: 2 }, false],
    ]) {
      /** @type {{url: URL; options: RequestInit}[]} */
      const calls = [];
      globalThis.fetch = (input, options = {}) => {
        calls.push({
          url: new URL(input instanceof Request ? input.url : input),
          options,
        });
        return Promise.resolve(json(body));
      };
      const pending = model.resolveExistingIssue(
        reference,
        new AbortController().signal,
      );
      if (accepted)
        assert.deepEqual(await pending, {
          id: 7,
          label: "#7 org/repo/123 — Exact issue",
        });
      else await assert.rejects(pending, /exact|unique|existing/);
      assert.equal(calls.length, 1);
      assert.equal(calls[0].url.pathname, "/v1/issues");
      assert.equal(calls[0].url.searchParams.get("q"), canonical);
      assert.equal(calls[0].url.searchParams.get("limit"), "10");
      assert.equal(calls[0].options.method ?? "GET", "GET");
      assert.equal(calls[0].url.searchParams.has("offset"), false);
    }
    globalThis.fetch = () => Promise.resolve(json({ ...exact, id: 8 }));
    await assert.rejects(
      model.resolveExistingIssue(
        { kind: "internal", id: 7 },
        new AbortController().signal,
      ),
      /different issue ID/,
    );
  } finally {
    globalThis.fetch = original;
  }
});

void test("attachment permission mode/count/identity distinguish verified single IDs, cross-page IDs and all-query previews", () => {
  const { selection, page, query } = selected();
  page.toggle([12], false);
  const single = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  assert.equal(model.attachmentIsBulk(single), false);
  assert.equal(model.bulkTargetCount(single), 1);
  page.toggle([12], true);
  const multiple = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  assert.equal(model.attachmentIsBulk(multiple), true);
  assert.equal(model.bulkTargetCount(multiple), 2);
  assert.notEqual(
    model.bulkTargetIdentity(single),
    model.bulkTargetIdentity(multiple),
  );
  const all = queryTarget();
  assert.equal(all.kind, "query");
  assert.equal(model.attachmentIsBulk(all), true);
  assert.equal(model.bulkTargetCount(all), 100);
  assert.notEqual(
    model.bulkTargetIdentity(all),
    model.bulkTargetIdentity({ ...all, count: 101 }),
  );
});

void test("POST JSON preserves every active field without GET encoding, pagination, alias or presentation", () => {
  const params = new URLSearchParams({
    families: "generic",
    artefacts: "one",
    artefact_versions: "1+2",
    artefact_stages: "",
    artefact_tracks: "stable",
    environments: "lab",
    test_plans: "plan",
    test_cases: "case",
    template_ids: "id",
    test_result_statuses: "FAILED",
    artefact_is_archived: "false",
    execution_is_latest: "false",
    rerun_is_requested: "false",
    issues: "1",
    reviewer_ids: "none",
    test_execution_statuses: "ENDED_PREMATURELY",
    from_date: "2026-01-01T01:00:00.1234560+01:00",
    until_date: "2026-02-01T00:00:00.999999Z",
    page: "2",
    page_size: "25",
  });
  params.append("artefacts", "two");
  params.append("artefact_stages", "candidate");
  params.append("issues", "2");
  params.append("execution_metadata", pair("c:at, 🐧", "literal,:"));
  params.append("execution_metadata", pair("__proto__", "constructor"));
  const query = parse(params);
  assert.deepEqual(query.problems, []);
  const body = model.mutationFilters(query.filters);
  assert.deepEqual(JSON.parse(JSON.stringify(body)), {
    families: ["generic"],
    artefacts: ["one", "two"],
    artefact_versions: ["1+2"],
    artefact_stages: ["", "candidate"],
    artefact_tracks: ["stable"],
    environments: ["lab"],
    test_plans: ["plan"],
    test_cases: ["case"],
    template_ids: ["id"],
    test_result_statuses: ["FAILED"],
    test_execution_statuses: ["ENDED_PREMATURELY"],
    artefact_is_archived: false,
    execution_is_latest: false,
    rerun_is_requested: false,
    issues: [1, 2],
    reviewer_ids: "none",
    from_date: "2026-01-01T01:00:00.1234560+01:00",
    until_date: "2026-02-01T00:00:00.999999Z",
    execution_metadata: {
      "c:at, 🐧": ["literal,:"],
      ["__proto__"]: ["constructor"],
    },
  });
  assert.deepEqual(
    model.mutationFilters(parse("issues=any&reviewer_ids=none").filters),
    { issues: "any", reviewer_ids: "none" },
  );
  assert.deepEqual(model.mutationFilters(model.emptySearchFilters()), {});
  query.filters.execution_metadata[0].values.push("later");
  assert.deepEqual(body.execution_metadata?.["c:at, 🐧"], ["literal,:"]);
  assert.ok(Object.isFrozen(body.execution_metadata["c:at, 🐧"]));
});

void test("semantic frozen predicates normalize duplicates, order, timezone and exact fractions without mutating input", () => {
  const a = parse(
    `artefacts=b&artefacts=a&artefacts=a&from_date=2026-01-01T01:00:00.123456%2B01:00&execution_metadata=${pair("c", "two")}&execution_metadata=${pair("c", "one")}`,
  );
  const b = parse(
    `artefacts=a&artefacts=b&from_date=2026-01-01T00:00:00.1234560Z&page=3&page_size=25&execution_metadata=${pair("c", "one")}&execution_metadata=${pair("c", "two")}`,
  );
  const snapshot = model.selectionQuery(a);
  assert.ok(snapshot);
  assert.equal(snapshot.key, model.selectionQuery(b)?.key);
  assert.notEqual(
    snapshot.key,
    model.selectionQuery(
      parse("artefacts=a&artefacts=b&from_date=2026-01-01T00:00:00.123457Z"),
    )?.key,
  );
  assert.ok(Object.isFrozen(snapshot));
  assert.throws(
    () =>
      Reflect.apply(
        Array.prototype.push,
        snapshot.filters.execution_metadata[0].values,
        ["no"],
      ),
    TypeError,
  );
  a.filters.artefacts.push("draft");
  assert.deepEqual(snapshot.filters.artefacts, ["b", "a"]);
});

void test("explicit and opted-in query snapshots are defensive and mutually exclusive; empty selection never means all", () => {
  const { selection, page, query } = selected();
  const target = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  assert.equal(target.kind, "explicit");
  const wire = model.issueAttachmentPayload(target);
  assert.deepEqual(wire, { test_results: [11, 12] });
  assert.ok(Object.isFrozen(wire.test_results));
  assert.deepEqual(value(model.executionIds(target)), [501]);
  const leaked = /** @type {Set<number>} */ (selection.explicitIds);
  leaked.add(99);
  assert.equal(selection.explicitIds.has(99), false);
  page.toggleAllMatches();
  const all = value(model.freezeBulkTarget(selection.snapshot(), query, ready));
  assert.deepEqual(model.issueAttachmentPayload(all), {
    test_results_filters: { artefacts: ["one"] },
  });
  assert.deepEqual(wire, { test_results: [11, 12] });
  assert.ok(Object.isFrozen(all));
  selection.clear();
  denied(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
    /Select at least one/,
  );
  assert.deepEqual(model.issueAttachmentPayload(all), {
    test_results_filters: { artefacts: ["one"] },
  });
});

void test("all exclusions block instead of enumerating or broadening, including zero selected count", () => {
  const { selection, page, query } = selected();
  page.toggleAllMatches();
  page.toggle([11], false);
  denied(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
    /exclusions.*Remove all exclusions/,
  );
  selection.updateCount(0);
  denied(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
    /exclusions/,
  );
});

void test("date-only selections allow reruns but not query-based issue changes", () => {
  const { selection, page, query } = selected(
    "from_date=2026-01-01T00:00:00.000001Z",
  );
  assert.equal(
    value(model.freezeBulkTarget(selection.snapshot(), query, ready)).kind,
    "explicit",
  );
  page.toggleAllMatches();
  denied(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
    /date-only/,
  );
  const target = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready, "rerun"),
  );
  assert.equal(target.kind, "query");
  for (const operation of /** @type {const} */ (["create", "delete"])) {
    /** @type {import("../src/lib/testResultsBulk").RerunPlan} */
    const plan = value(
      model.rerunPlan(target, operation, {
        onlyLatestExecutions: false,
        excludeArchivedArtefacts: false,
      }),
    );
    assert.deepEqual(plan.payload, {
      test_results_filters: {
        from_date: "2026-01-01T00:00:00.000001Z",
        rerun_is_requested: operation === "delete",
      },
    });
  }
  denied(
    model.rerunPlan({ ...target, filters: {} }, "create"),
    /at least one search filter/,
  );
});

void test("invalid IDs and invalid, unknown, empty, stale or unavailable predicates fail closed", () => {
  const { selection, query } = selected();
  for (const id of [0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1, NaN])
    denied(
      model.freezeBulkTarget(
        { ...selection.snapshot(), explicitIds: [11, id] },
        query,
        ready,
      ),
      /invalid result IDs/,
    );
  for (const input of [
    "unknown=x&artefacts=one",
    "issues=0",
    "from_date=bad",
    "",
    "view=x&limit=1",
    "families=unknown",
  ])
    denied(
      model.freezeBulkTarget(selection.snapshot(), parse(input), ready),
      /valid applied query/,
    );
  denied(
    model.freezeBulkTarget(selection.snapshot(), parse("artefacts=two"), ready),
    /valid applied query/,
  );
  const bad = { ...query, filters: { ...query.filters, unknown: ["x"] } };
  denied(
    model.freezeBulkTarget(selection.snapshot(), bad, ready),
    /valid applied query/,
  );
  assert.throws(() => model.mutationFilters(bad.filters), /Unknown/);
  for (const state of [
    { loading: true },
    { moving: true },
    { accessError: true },
    { available: false },
    { unapplied: true },
    { mutating: true },
  ])
    assert.equal(
      model.freezeBulkTarget(selection.snapshot(), query, {
        ...ready,
        ...state,
      }).ok,
      false,
    );
});

void test("selected execution context retains cross-page IDs, prunes unselected rows and has no response/private state", () => {
  const { selection, page, query } = selected();
  page.toggle([12], false);
  const row = { resultId: 21, executionId: 600, io_log: "private" };
  const second = selection.page([21, 22], () => true, [
    row,
    { resultId: 22, executionId: 601 },
  ]);
  second.toggle([21], true);
  row.executionId = 999;
  assert.deepEqual(selection.snapshot().executions, [
    { resultId: 11, executionId: 501 },
    { resultId: 21, executionId: 600 },
  ]);
  assert.deepEqual(
    value(
      model.executionIds(
        value(model.freezeBulkTarget(selection.snapshot(), query, ready)),
      ),
    ),
    [501, 600],
  );
  second.toggle([21], false);
  assert.deepEqual(selection.snapshot().executions, [
    { resultId: 11, executionId: 501 },
  ]);
  assert.throws(() => {
    Object.defineProperty(selection.snapshot().executions[0], "executionId", {
      value: 1,
    });
  }, TypeError);
  selection.clear();
  second.toggle([21], true);
  assert.deepEqual(selection.snapshot().executions, []);
  assert.equal(
    second.enabled(),
    false,
    "clear revokes even same-query capabilities",
  );
});

void test("an edit lock preserves row and header state without allowing selection writes", () => {
  const { selection } = selected();
  let editable = false;
  let current = true;
  const page = selection.page(
    [11, 13],
    () => current,
    [],
    () => editable,
  );
  assert.equal(page.enabled(), false);
  assert.equal(page.isSelected(11), true);
  assert.equal(page.headerState([11, 13]), "some");
  page.toggle([11], false);
  page.toggle([13], true);
  page.clear();
  assert.equal(page.headerState([11, 13]), "some");
  editable = true;
  page.toggle([13], true);
  assert.equal(page.headerState([11, 13]), "all");
  current = false;
  assert.equal(page.enabled(), false);
  assert.equal(page.headerState([11, 13]), "none");
});

void test("stale pages and stale queries cannot import context; all mode stores no enumerated execution IDs", () => {
  const { selection, page, query } = selected();
  let current = false;
  const stale = selection.page([22], () => current, [
    { resultId: 22, executionId: 700 },
  ]);
  stale.toggle([22], true);
  assert.equal(
    selection.snapshot().executions.some((item) => item.executionId === 700),
    false,
  );
  page.toggleAllMatches();
  assert.deepEqual(selection.snapshot().executions, []);
  selection.setQuery(model.selectionQuery(parse("artefacts=two")));
  current = true;
  stale.toggle([22], true);
  assert.deepEqual(selection.snapshot().executions, []);
  denied(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
    /current valid applied/,
  );
});

void test("missing/invalid/conflicting execution context never sends result IDs as executions", () => {
  const { selection, query } = selected();
  const base = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  assert.equal(base.kind, "explicit");
  for (const executions of [
    [],
    [{ resultId: 11, executionId: -1 }],
    [
      { resultId: 11, executionId: 500 },
      { resultId: 11, executionId: 501 },
    ],
  ])
    assert.equal(model.executionIds({ ...base, executions }).ok, false);
});

void test("query reruns use Flutter defaults without IDs or pagination", () => {
  const target = queryTarget("artefacts=one&page=2&page_size=50");
  assert.deepEqual(value(model.rerunPlan(target, "create")), {
    payload: {
      test_results_filters: {
        artefacts: ["one"],
        rerun_is_requested: false,
        execution_is_latest: true,
        artefact_is_archived: false,
      },
    },
    silent: true,
    scope: "effective-query",
  });
  assert.deepEqual(value(model.rerunPlan(target, "delete")), {
    payload: {
      test_results_filters: { artefacts: ["one"], rerun_is_requested: true },
    },
    silent: true,
    scope: "effective-query",
  });
  assert.equal(
    "test_execution_ids" in value(model.rerunPlan(target, "create")).payload,
    false,
  );
  const priority = value(model.rerunPlan(target, "create", { priority: 0 }));
  assert.equal(priority.payload.priority, 0);
  assert.ok(Object.isFrozen(priority.payload.test_results_filters?.artefacts));
});

void test("checked rerun options override conflicting Search values and unchecked options preserve them", () => {
  for (const operation of /** @type {const} */ (["create", "delete"])) {
    const target = queryTarget(
      `artefacts=one&artefact_is_archived=true&execution_is_latest=false&rerun_is_requested=${operation === "create"}`,
    );
    for (const latest of [false, true]) {
      for (const exclude of [false, true]) {
        assert.deepEqual(
          value(
            model.rerunPlan(target, operation, {
              onlyLatestExecutions: latest,
              excludeArchivedArtefacts: exclude,
            }),
          ).payload.test_results_filters,
          {
            artefacts: ["one"],
            artefact_is_archived: !exclude,
            execution_is_latest: latest,
            rerun_is_requested: operation === "delete",
          },
        );
      }
    }
    assert.equal(target.kind, "query");
    assert.equal(target.filters.execution_is_latest, false);
    assert.equal(target.filters.artefact_is_archived, true);
  }
});

void test("rerun latest and archive options are independent with a legacy eligibleOnly fallback", () => {
  for (const operation of /** @type {const} */ (["create", "delete"])) {
    for (const latest of [false, true]) {
      for (const archived of [false, true]) {
        const filters = value(
          model.rerunPlan(queryTarget(), operation, {
            onlyLatestExecutions: latest,
            excludeArchivedArtefacts: archived,
          }),
        ).payload.test_results_filters;
        assert.deepEqual(filters, {
          artefacts: ["one"],
          rerun_is_requested: operation === "delete",
          ...(latest ? { execution_is_latest: true } : {}),
          ...(archived ? { artefact_is_archived: false } : {}),
        });
      }
    }
    assert.deepEqual(
      value(
        model.rerunPlan(queryTarget(), operation, {
          eligibleOnly: true,
          onlyLatestExecutions: false,
        }),
      ).payload.test_results_filters,
      {
        artefacts: ["one"],
        rerun_is_requested: operation === "delete",
        artefact_is_archived: false,
      },
    );
  }
  const applied = queryTarget(
    "execution_is_latest=false&artefact_is_archived=true",
  );
  assert.deepEqual(
    value(
      model.rerunPlan(applied, "create", {
        onlyLatestExecutions: false,
        excludeArchivedArtefacts: false,
      }),
    ).payload.test_results_filters,
    {
      execution_is_latest: false,
      artefact_is_archived: true,
      rerun_is_requested: false,
    },
  );
});

void test("exact rerun guards cannot be combined with either independent eligibility option and bulk uses deduplicated execution IDs", () => {
  const { selection, query } = selected();
  const target = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  assert.equal(target.kind, "explicit");
  assert.equal(
    model.rerunIsBulk(target),
    false,
    "two results share one execution",
  );
  for (const option of [
    { onlyLatestExecutions: true },
    { excludeArchivedArtefacts: true },
  ])
    denied(
      model.rerunPlan(target, "create", { explicitMode: "exact", ...option }),
      /use exact execution groups/,
    );
  assert.equal(
    model.rerunIsBulk({
      ...target,
      executions: [
        { resultId: 11, executionId: 501 },
        { resultId: 12, executionId: 502 },
      ],
    }),
    true,
  );
  assert.equal(model.rerunIsBulk({ ...target, executions: [] }), true);
  assert.equal(model.rerunIsBulk(queryTarget()), true);
});

void test("count-only rerun GET encodes raw Unicode metadata as repeated Base64 pairs, keeps dates/status/false and excludes page/view", async () => {
  /** @type {import("../src/lib/testResultsBulk").TestResultMutationFilters} */
  const filters = {
    artefact_stages: [""],
    execution_metadata: { "cat:🐧, ": ["val:1,2", " two "] },
    from_date: "2026-01-01T01:00:00.123456+01:00",
    until_date: "2026-02-01T00:00:00Z",
    test_result_statuses: ["FAILED", "PASSED"],
    rerun_is_requested: false,
    artefact_is_archived: false,
    execution_is_latest: true,
    issues: "none",
    reviewer_ids: [7, 8],
  };
  const params = model.rerunCountParams(filters);
  assert.deepEqual(params.getAll("execution_metadata"), [
    pair("cat:🐧, ", " two "),
    pair("cat:🐧, ", "val:1,2"),
  ]);
  assert.equal(params.get("from_date"), filters.from_date);
  assert.equal(params.get("until_date"), filters.until_date);
  assert.deepEqual(params.getAll("test_result_statuses"), ["FAILED", "PASSED"]);
  assert.equal(params.get("rerun_is_requested"), "false");
  assert.equal(params.get("artefact_is_archived"), "false");
  assert.equal(params.get("artefact_stages"), "");
  assert.deepEqual(params.getAll("reviewer_ids"), ["7", "8"]);
  assert.equal(params.get("issues"), "none");
  assert.equal(params.get("limit"), "0");
  for (const key of [
    "offset",
    "view",
    "test_execution_ids",
    "test_results_filters",
  ])
    assert.equal(params.has(key), false);
  const link = model.rerunSearchUrl(filters, "/wip/test-results");
  assert.ok(link);
  assert.deepEqual(
    model.parseSearchFilters(
      new URL(link, "http://localhost").searchParams,
      families,
    ).problems,
    [],
  );
  const original = globalThis.fetch;
  try {
    for (const count of [0, 99, -1, 1.5, "99", null]) {
      globalThis.fetch = () => Promise.resolve(json({ count }));
      const pending = model.previewRerunCount(
        filters,
        new AbortController().signal,
      );
      if (
        typeof count === "number" &&
        Number.isSafeInteger(count) &&
        count >= 0
      )
        assert.equal(await pending, count);
      else await assert.rejects(pending, /invalid result count/);
    }
  } finally {
    globalThis.fetch = original;
  }
});

void test("explicit reruns require honest exact-group opt-in with no eligibility/request-state filters", () => {
  const { selection, query } = selected();
  const target = value(
    model.freezeBulkTarget(selection.snapshot(), query, ready),
  );
  denied(model.rerunPlan(target, "create"), /use exact execution groups/);
  denied(model.rerunPlan(target, "delete"), /use exact execution groups/);
  denied(
    model.rerunPlan(target, "create", {
      explicitMode: "exact",
      eligibleOnly: true,
    }),
    /use exact execution groups/,
  );
  assert.deepEqual(
    value(model.rerunPlan(target, "create", { explicitMode: "exact" })),
    {
      payload: { test_execution_ids: [501] },
      scope: "exact-execution-groups",
      silent: true,
    },
  );
  assert.deepEqual(
    value(model.rerunPlan(target, "delete", { explicitMode: "exact" })).payload,
    { test_execution_ids: [501] },
  );
  for (const priority of [1.1, NaN, 1_000_001])
    denied(
      model.rerunPlan(target, "create", { explicitMode: "exact", priority }),
      /priority/,
    );
  denied(
    model.rerunPlan(target, "delete", { explicitMode: "exact", priority: 0 }),
    /priority/,
  );
});

void test("query-level future rule adapter maps every supported field and ignores presentation/pagination", () => {
  const params = new URLSearchParams({
    families: "generic",
    artefacts: "one",
    artefact_versions: "1",
    artefact_stages: "",
    artefact_tracks: "track",
    environments: "lab",
    test_plans: "plan",
    test_cases: "case",
    template_ids: "template",
    test_result_statuses: "FAILED",
    execution_metadata: pair("cat", "value"),
    page: "3",
    page_size: "100",
  });
  const rules = value(model.attachmentRuleFilters(parse(params), ready));
  assert.deepEqual(rules, {
    families: ["generic"],
    artefacts: ["one"],
    artefact_versions: ["1"],
    artefact_stages: [""],
    artefact_tracks: ["track"],
    environment_names: ["lab"],
    test_plans: ["plan"],
    test_case_names: ["case"],
    template_ids: ["template"],
    test_result_statuses: ["FAILED"],
    execution_metadata: { cat: ["value"] },
  });
  assert.ok(Object.isFrozen(rules.execution_metadata.cat));
});

void test("rule adapter rejects each unsupported active condition and status-only, never drops filters", () => {
  for (const condition of [
    "artefact_is_archived=false",
    "execution_is_latest=false",
    "rerun_is_requested=false",
    "issues=none",
    "reviewer_ids=any",
    "from_date=2026-01-01T00:00:00Z",
    "until_date=2026-01-01T00:00:00Z",
  ])
    denied(
      model.attachmentRuleFilters(parse(`artefacts=one&${condition}`), ready),
      /cannot represent/,
    );
  denied(
    model.attachmentRuleFilters(parse("test_result_statuses=FAILED"), ready),
    /non-status/,
  );
  denied(
    model.attachmentRuleFilters(parse("artefacts=one&unknown=x"), ready),
    /valid/,
  );
  denied(
    model.attachmentRuleFilters(parse(), { ...ready, unapplied: true }),
    /draft/,
  );
});

const permissions = [
  "change_issue_attachment",
  "change_issue_attachment_bulk",
  "change_rerun",
  "change_rerun_bulk",
  "change_attachment_rule",
  "change_issue",
  "view_issue",
];
const user = (grants = permissions, is_admin = false) => ({
  id: 1,
  email: "a@example.invalid",
  name: "User",
  launchpad_handle: null,
  is_admin,
  teams: [{ permissions: grants }],
});
/** @param {unknown} body @param {number} [status] */
const auth = (body, status = 200) =>
  model.refreshBulkPermissions(() => Promise.resolve(json(body, status)));

void test("refreshed global team grants allow every action including reruns without admin or AMR inference", async () => {
  const gate = await auth(user());
  for (const action of /** @type {const} */ ([
    "issueAttachment",
    "rerun",
    "attachmentRule",
    "createIssue",
    "lookupIssue",
  ]))
    assert.equal(gate.check(action).ok, true);
  const restricted = await auth(
    user(["change_rerun", "change_issue_attachment"]),
  );
  assert.equal(restricted.check("rerun", false).ok, true);
  assert.equal(restricted.check("issueAttachment", false).ok, true);
  denied(restricted.check("rerun"), /change_rerun_bulk/);
  denied(restricted.check("issueAttachment"), /change_issue_attachment_bulk/);
  denied(restricted.check("lookupIssue"), /view_issue/);
  denied(restricted.check("createIssue"), /change_issue/);
});

void test("rerun preflight leaves artefact-scoped authorization to the server but requires the global bulk grant", async () => {
  const noGlobalGrants = await auth(user([]));
  assert.equal(noGlobalGrants.check("rerun", false).ok, true);
  denied(noGlobalGrants.check("rerun", true), /change_rerun_bulk/);
  const bulkOnly = await auth(user(["change_rerun_bulk"]));
  assert.equal(bulkOnly.check("rerun", true).ok, true);
  denied(bulkOnly.check("issueAttachment", false), /change_issue_attachment/);
});

void test("cached admin is not authorization; only a fresh confirmed admin can allow", async () => {
  model.userStore.current = user([], true);
  const unknown = await auth(null, 500);
  assert.equal(
    model.userStore.current.is_admin,
    true,
    "display cache is retained",
  );
  denied(unknown.check("rerun"), /Reload the page/);
  const confirmed = await auth(user([], true));
  assert.equal(confirmed.check("rerun").ok, true);
  assert.equal(confirmed.check("createIssue").ok, true);
});

void test("unknown and expired sessions fail closed for team grants and admin; older gates are revoked", async () => {
  for (const profile of [user(), user([], true)]) {
    const prior = await auth(profile);
    const unknown = await auth(null, 503);
    denied(unknown.check("rerun"), /Reload the page/);
    denied(prior.check("rerun"), /Reload the page/);
    for (const status of [401, 403]) {
      const gate = await auth(profile);
      const expired = await auth(null, status);
      denied(expired.check("issueAttachment"), /Log in/);
      denied(gate.check("rerun"), /Reload the page/);
      assert.equal(model.userStore.current, null);
    }
  }
  denied((await auth(null)).check("lookupIssue"), /Log in/);
});

void test("superseded/aborted permission refreshes and any subsequent refresh cannot authorize", async () => {
  /** @type {(response: Response) => void} */
  let complete = (response) => {
    throw new Error(`Unexpected completion: ${response.status}`);
  };
  const pending = model.refreshBulkPermissions(
    () =>
      new Promise((resolve) => {
        complete = resolve;
      }),
  );
  const newer = await auth(user([]));
  complete(json(user([], true)));
  denied((await pending).check("rerun"), /Reload the page/);
  denied(newer.check("rerun"), /Missing/);
  const controller = new AbortController();
  const gate = await model.refreshBulkPermissions(
    () => Promise.resolve(json(user())),
    controller.signal,
  );
  controller.abort();
  denied(gate.check("rerun"), /Reload the page/);
  const aborted = new AbortController();
  const delayed = model.refreshBulkPermissions(
    () =>
      new Promise((resolve) => {
        complete = resolve;
      }),
    aborted.signal,
  );
  aborted.abort();
  complete(json(user([], true)));
  denied((await delayed).check("rerun"), /Reload the page/);
  const valid = await auth(user());
  const other = model.userStore.refresh(
    () =>
      new Promise((resolve) => {
        complete = resolve;
      }),
  );
  denied(valid.check("rerun"), /Reload the page/);
  complete(json(user()));
  await other;
});
