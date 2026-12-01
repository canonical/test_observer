// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";
import { Window } from "happy-dom";

/** @type {import("vite").ViteDevServer | undefined} */
let vite;
/** @type {typeof import("../src/lib/gridViewUrl").createUserResizeViewHost | undefined} */
let createUserResizeViewHost;
/** @type {typeof import("../src/lib/gridViewUrl").familyViewStorage | undefined} */
let familyViewStorage;
/** @type {typeof import("../src/lib/gridColumnPreferences").gridColumnPreferences | undefined} */
let gridColumnPreferences;
/** @type {typeof import("../src/lib/gridViewUrl").encodeView | undefined} */
let encodeView;
/** @type {typeof import("../src/lib/components/dashboard/trackColumnWidthActions").createTrackColumnWidthActions | undefined} */
let createTrackColumnWidthActions;

before(async () => {
  vite = await createServer({
    configFile: "vite.config.ts",
    appType: "custom",
    logLevel: "silent",
    server: { middlewareMode: true },
  });
  ({ createUserResizeViewHost, familyViewStorage, encodeView } =
    await vite.ssrLoadModule("/src/lib/gridViewUrl.ts"));
  ({ gridColumnPreferences } = await vite.ssrLoadModule(
    "/src/lib/gridColumnPreferences.ts",
  ));
  ({ createTrackColumnWidthActions } = await vite.ssrLoadModule(
    "/src/lib/components/dashboard/trackColumnWidthActions.ts",
  ));
});

after(async () => {
  await vite?.close();
});

void test("durable preferences restore only explicit widths and visibility overrides", (t) => {
  assert.ok(gridColumnPreferences);
  assert.ok(createUserResizeViewHost);
  const local = new MemorySessionStorage();
  setStorageForTest(t, "localStorage", local);
  const key = "test-observer:column-preferences:v1:search";
  const defaults = ["updated"];
  const grid = createFittingGrid(900);
  const host = createUserResizeViewHost(grid.api);
  const prefs = gridColumnPreferences("search");
  prefs.restore(grid.api, host.host, defaults);
  const tracker = prefs.track(grid.api, host.host, defaults);
  t.after(() => {
    tracker.stop();
  });
  tracker.flush();
  assert.equal(local.getItem(key), null);
  grid.resizeUserColumn("name", 240);
  host.recordResize("name", 240);
  grid.api.setColumnVisible("updated", true);
  grid.api.setColumnVisible("status", false);
  tracker.flush();
  assert.deepEqual(JSON.parse(local.getItem(key) ?? "null"), {
    columnWidths: { name: 240 },
    hiddenColumns: ["status"],
    shownColumns: ["updated"],
  });

  const reloaded = createFittingGrid(1200);
  const reloadedHost = createUserResizeViewHost(reloaded.api);
  gridColumnPreferences("search").restore(
    reloaded.api,
    reloadedHost.host,
    defaults,
  );
  assert.deepEqual(reloaded.api.getState().columnWidths, {
    name: 240,
    status: 480,
    updated: 480,
  });
  assert.deepEqual(reloaded.api.getState().hiddenColumns, ["status"]);
  reloaded.setContainerWidth(1500);
  assert.deepEqual(reloaded.api.getState().columnWidths, {
    name: 240,
    status: 630,
    updated: 630,
  });

  const family = createFittingGrid(900);
  gridColumnPreferences({ family: "snaps" }).restore(
    family.api,
    createUserResizeViewHost(family.api).host,
    defaults,
  );
  assert.deepEqual(family.api.getState().hiddenColumns, ["updated"]);
  assert.deepEqual(family.api.getState().columnWidths, {
    name: 300,
    status: 300,
    updated: 300,
  });
  assert.equal(
    encodeView?.(
      /** @type {import("../src/lib/gridViewUrl").SharedGridView} */ ({
        ...{ columnWidths: { name: 240 } },
      }),
    ),
    null,
  );
});

void test("family working views discard old layout without migrating it", (t) => {
  assert.ok(familyViewStorage);
  const session = new MemorySessionStorage();
  setStorageForTest(t, "sessionStorage", session);
  const key = "test-observer-grid-view:snaps";
  const old = JSON.stringify({
    version: 2,
    views: [
      {
        name: "__autosave",
        createdAt: 1,
        state: {
          globalFilter: "working query",
          columnWidths: { name: 240 },
          hiddenColumns: ["status"],
        },
      },
    ],
  });
  session.setItem(key, old);
  const storage = familyViewStorage("snaps");
  const views = storage.read();
  assert.equal(views[0]?.state.globalFilter, "working query");
  assert.deepEqual(views[0]?.state.columnWidths, {});
  assert.deepEqual(views[0]?.state.hiddenColumns, []);
  assert.equal(session.getItem(key), old);
  storage.write(views);
  assert.doesNotMatch(session.getItem(key) ?? "", /columnWidths|hiddenColumns/);
});

void test("unchanged tabs and shared views do not overwrite local edits", (t) => {
  assert.ok(gridColumnPreferences);
  assert.ok(createUserResizeViewHost);
  const local = new MemorySessionStorage();
  setStorageForTest(t, "localStorage", local);
  const key = "test-observer:column-preferences:v1:family:snaps";
  const defaults = ["updated"];
  local.setItem(
    key,
    JSON.stringify({
      columnWidths: {},
      hiddenColumns: [],
      shownColumns: ["updated"],
    }),
  );
  const grid = createFittingGrid(900);
  const host = createUserResizeViewHost(grid.api);
  const prefs = gridColumnPreferences({ family: "snaps" });
  prefs.restore(grid.api, host.host, defaults);
  grid.api.setColumnVisible("updated", false); // shared link overlay
  const tracker = prefs.track(grid.api, host.host, defaults);
  t.after(() => {
    tracker.stop();
  });
  tracker.flush();
  assert.deepEqual(JSON.parse(local.getItem(key) ?? "null"), {
    columnWidths: {},
    hiddenColumns: [],
    shownColumns: ["updated"],
  });
  local.setItem(
    key,
    JSON.stringify({
      columnWidths: { status: 321 },
      hiddenColumns: ["name"],
      shownColumns: ["updated"],
    }),
  );
  tracker.flush();
  assert.deepEqual(JSON.parse(local.getItem(key) ?? "null"), {
    columnWidths: { status: 321 },
    hiddenColumns: ["name"],
    shownColumns: ["updated"],
  });
  host.recordResize("name", 240);
  tracker.flush();
  assert.deepEqual(JSON.parse(local.getItem(key) ?? "null"), {
    columnWidths: { status: 321, name: 240 },
    hiddenColumns: ["name"],
    shownColumns: ["updated"],
  });
});

void test("invalid or blocked storage leaves a usable column layout", (t) => {
  assert.ok(gridColumnPreferences);
  assert.ok(createUserResizeViewHost);
  const key = "test-observer:column-preferences:v1:search";
  const storage = new MemorySessionStorage();
  storage.setItem(
    key,
    JSON.stringify({
      columnWidths: { removed: 99, status: -1 },
      shownColumns: ["removed"],
      hiddenColumns: ["removed"],
    }),
  );
  setStorageForTest(t, "localStorage", {
    getItem: (id) => storage.getItem(id),
    setItem() {
      throw new Error("browser storage unavailable");
    },
  });
  const preferences = gridColumnPreferences("search");
  const original = createFittingGrid(900);
  const host = createUserResizeViewHost(original.api);
  preferences.restore(original.api, host.host, ["updated"]);
  assert.deepEqual(original.api.getState().hiddenColumns, ["updated"]);
  assert.deepEqual(host.host.getState().columnWidths, {});
  const tracker = preferences.track(original.api, host.host, ["updated"]);
  original.api.setColumnVisible("updated", true);
  tracker.stop();
  const remounted = createFittingGrid(900);
  preferences.restore(
    remounted.api,
    createUserResizeViewHost(remounted.api).host,
    ["updated"],
  );
  assert.deepEqual(remounted.api.getState().hiddenColumns, []);
});

/** @param {import("node:test").TestContext} t @param {string} name @param {Pick<Storage, "getItem" | "setItem">} storage */
function setStorageForTest(t, name, storage) {
  const original = Object.getOwnPropertyDescriptor(globalThis, name);
  Object.defineProperty(globalThis, name, {
    configurable: true,
    value: storage,
  });
  t.after(() => {
    if (original) Object.defineProperty(globalThis, name, original);
    else Reflect.deleteProperty(globalThis, name);
  });
}

void test("family grid menu actions persist only measured width overrides", async () => {
  if (
    !createUserResizeViewHost ||
    !gridColumnPreferences ||
    !createTrackColumnWidthActions
  ) {
    throw new Error("Grid view helpers were not loaded");
  }

  const originalLocalStorage = Object.getOwnPropertyDescriptor(
    globalThis,
    "localStorage",
  );
  const originalElement = Object.getOwnPropertyDescriptor(
    globalThis,
    "Element",
  );
  const browserWindow = new Window();
  const localStorage = new MemorySessionStorage();
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: localStorage,
  });
  Object.defineProperty(globalThis, "Element", {
    configurable: true,
    value: browserWindow.Element,
  });

  const grid = createFittingGrid(900);
  const persistence = createUserResizeViewHost(grid.api);
  const preferences = gridColumnPreferences({ family: "snaps" });
  const tracking = preferences.track(grid.api, persistence.host, []);
  const savedWidths = () => {
    const raw = /** @type {unknown} */ (
      JSON.parse(
        localStorage.getItem(
          "test-observer:column-preferences:v1:family:snaps",
        ) ?? "null",
      )
    );
    const saved =
      /** @type {{ columnWidths: Record<string, number> } | null} */ (raw);
    return saved?.columnWidths;
  };
  const wrapper = browserWindow.document.createElement("div");
  wrapper.innerHTML = `
    <div class="sv-grid-root">
      <header data-svgrid-header-col="name"><button class="sv-grid-col-menu-btn"></button></header>
      <header data-svgrid-header-col="status"><button class="sv-grid-col-menu-btn is-open"></button></header>
      <header data-svgrid-header-col="updated"><button class="sv-grid-col-menu-btn"></button></header>
      <div data-col-id="name"></div>
      <div data-col-id="status"></div>
    </div>
    <div role="menu">
      <button role="menuitem"><span>Autosize</span> this column</button>
      <button role="menuitem">Autosize all columns</button>
      <button role="menuitem">Reset columns</button>
    </div>
  `;
  browserWindow.document.body.append(wrapper);

  const trackColumnWidthActions = createTrackColumnWidthActions({
    getPersistence: () => persistence,
    getCurrentApi: () => grid.api,
  });
  const action = trackColumnWidthActions(
    /** @type {HTMLDivElement} */ (/** @type {unknown} */ (wrapper)),
  );
  const waitForAutosave = async () => {
    await Promise.resolve(); // menu handler captures widths in a microtask
    tracking.flush();
  };
  /**
   * @param {string} label
   * @param {() => void} applyGridAction
   */
  const clickMenuItem = (label, applyGridAction) => {
    const menuItem = Array.from(
      wrapper.querySelectorAll('[role="menuitem"]'),
    ).find((item) => item.textContent.replace(/\s+/g, " ").trim() === label);
    assert.ok(menuItem, `menu should contain ${label}`);
    menuItem.addEventListener("click", applyGridAction, { once: true });
    menuItem.dispatchEvent(
      new browserWindow.MouseEvent("click", { bubbles: true }),
    );
  };

  try {
    // User drags are already tracked by onColumnResize; menu actions must add
    // their widths without turning untouched fitted widths into overrides.
    grid.resizeUserColumn("name", 240);
    persistence.recordResize("name", 240);
    await waitForAutosave();
    assert.deepEqual(savedWidths(), { name: 240 });

    clickMenuItem("Autosize this column", () => {
      grid.resizeUserColumn("status", 360);
    });
    await waitForAutosave();
    assert.deepEqual(savedWidths(), {
      name: 240,
      status: 360,
    });

    clickMenuItem("Autosize all columns", () => {
      grid.resizeUserColumn("name", 250);
      grid.resizeUserColumn("status", 350);
      // The updated column has no rendered cell, so SvGrid cannot measure it.
    });
    await waitForAutosave();
    assert.deepEqual(savedWidths(), {
      name: 250,
      status: 350,
    });
    assert.equal(
      Object.hasOwn(savedWidths() ?? {}, "updated"),
      false,
      "unmeasurable fitted columns must not become persisted overrides",
    );

    clickMenuItem("Reset columns", () => {
      grid.resetColumns();
    });
    await waitForAutosave();
    assert.deepEqual(savedWidths(), {});

    const resetReload = createFittingGrid(1200);
    preferences.restore(
      resetReload.api,
      createUserResizeViewHost(resetReload.api).host,
      [],
    );
    assert.deepEqual(resetReload.api.getState().columnWidths, {
      name: 400,
      status: 400,
      updated: 400,
    });
  } finally {
    tracking.stop();
    action.destroy();
    wrapper.remove();
    await browserWindow.happyDOM.abort();
    if (originalLocalStorage) {
      Object.defineProperty(globalThis, "localStorage", originalLocalStorage);
    } else {
      Reflect.deleteProperty(globalThis, "localStorage");
    }
    if (originalElement) {
      Object.defineProperty(globalThis, "Element", originalElement);
    } else {
      Reflect.deleteProperty(globalThis, "Element");
    }
  }
});

/**
 * Minimal SvGrid API double: getState reports effective fitColumns widths while
 * setState treats supplied columnWidths as explicit resize overrides.
 * @param {number} initialContainerWidth
 */
function createFittingGrid(initialContainerWidth) {
  const columns = ["name", "status", "updated"];
  let containerWidth = initialContainerWidth;
  let userWidths = /** @type {Record<string, number>} */ ({});
  let globalFilter = "";
  const hidden = new Set();

  const effectiveWidths = () => {
    const untouched = columns.filter((id) => !Object.hasOwn(userWidths, id));
    const remaining =
      containerWidth - Object.values(userWidths).reduce((a, b) => a + b, 0);
    const fittedWidth = untouched.length > 0 ? remaining / untouched.length : 0;
    return Object.fromEntries(
      columns.map((id) => [id, userWidths[id] ?? fittedWidth]),
    );
  };

  const api = {
    getColumns() {
      return columns.map((id) => ({ id, visible: !hidden.has(id) }));
    },
    /** @param {string} id @param {boolean} visible */
    setColumnVisible(id, visible) {
      if (visible) hidden.delete(id);
      else hidden.add(id);
    },
    getState() {
      return {
        sorting: [],
        grouping: [],
        pagination: { pageIndex: 0, pageSize: 10 },
        columnWidths: effectiveWidths(),
        columnPinning: { left: [], right: [] },
        columnOrder: [...columns],
        hiddenColumns: [...hidden],
        globalFilter,
        columnFilters: {},
        facetFilters: {},
      };
    },
    /** @param {Partial<import("@svgrid/grid").SvGridViewState>} state */
    setState(state) {
      if (state.columnWidths !== undefined) {
        userWidths = { ...state.columnWidths };
      }
      if (state.globalFilter !== undefined) {
        globalFilter = state.globalFilter;
      }
    },
  };

  return {
    api,
    /** @param {string} columnId @param {number} width */
    resizeUserColumn(columnId, width) {
      userWidths = { ...userWidths, [columnId]: width };
    },
    resetColumns() {
      userWidths = {};
      hidden.clear();
    },
    /** @param {number} width */
    setContainerWidth(width) {
      containerWidth = width;
    },
  };
}

class MemorySessionStorage {
  /** @type {Map<string, string>} */
  #values = new Map();

  /** @param {string} key */
  getItem(key) {
    return this.#values.get(key) ?? null;
  }

  /** @param {string} key @param {string} value */
  setItem(key, value) {
    this.#values.set(key, value);
  }
}
