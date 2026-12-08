// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

import { onMount } from "svelte";
import { SvelteSet, SvelteURL } from "svelte/reactivity";

let entries = [new SvelteURL("http://localhost/test-results")];
let index = 0;

export const page = $state({ url: entries[0] });
export const navigating = $state(
  /** @type {{ type: 'goto' | null }} */ ({ type: null }),
);

/** @type {Set<(event: {cancel: () => void}) => void>} */
const beforeNavigateCallbacks = new SvelteSet();
/** @type {Promise<boolean> | undefined} */
let navigationGate;

/** @param {Promise<boolean>} gate true to commit, false to abort */
export function deferNextNavigation(gate) {
  navigationGate = gate;
}

export function testResolve(path = "") {
  const base = "/custom/base";
  return path ? `${base}/${path}` : `${base}/`;
}

/**
 * @param {string | URL} target
 * @param {{ replace?: boolean }} [options]
 */
export function testGoto(target, options = {}) {
  const next = new SvelteURL(target, page.url);
  const request = { cancelled: false };
  for (const beforeNavigate of beforeNavigateCallbacks) {
    beforeNavigate({
      cancel: () => {
        request.cancelled = true;
      },
    });
  }
  if (request.cancelled) return Promise.resolve();

  const gate = navigationGate;
  navigationGate = undefined;
  navigating.type = "goto";
  const finish = (/** @type {boolean} */ accepted) => {
    if (accepted) {
      if (options.replace) {
        entries[index] = next;
      } else {
        entries = [...entries.slice(0, index + 1), next];
        index += 1;
      }
      page.url = next;
    }
    navigating.type = null;
  };
  if (gate) return gate.then(finish);
  finish(true);
  return Promise.resolve();
}

export function resetSearchUrl(target = "http://localhost/test-results") {
  const next = new SvelteURL(target, page.url);
  entries = [next];
  index = 0;
  page.url = next;
}

export function searchHistoryBack() {
  if (index > 0) {
    index -= 1;
    page.url = entries[index];
  }
}

export function searchHistoryForward() {
  if (index < entries.length - 1) {
    index += 1;
    page.url = entries[index];
  }
}

export function currentSearchUrl() {
  return page.url.href;
}

/** @type {string[]} */
export const invalidations = [];

/** @type {{ data: import("../src/routes/test-results/$types").PageData | null }} */
export const pageProps = $state({ data: null });

/**
 * Like SvelteKit, rerunning the loads hands the page a new data object.
 * @param {string} dependency
 */
export function testInvalidate(dependency) {
  invalidations.push(dependency);
  page.url = new SvelteURL(page.url.href);
  if (pageProps.data) {
    pageProps.data = {
      ...pageProps.data,
      apiFamilyNames: [...pageProps.data.apiFamilyNames],
    };
  }
  return Promise.resolve();
}

/** @param {(event: {cancel: () => void}) => void} callback */
export function testBeforeNavigate(callback) {
  onMount(() => {
    beforeNavigateCallbacks.add(callback);
    return () => {
      beforeNavigateCallbacks.delete(callback);
    };
  });
}
