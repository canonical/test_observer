// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

import { userStore } from "../src/lib/stores/user.svelte.ts";

/** @typedef {"authenticated" | "unauthenticated" | "unknown"} AuthStatus */
/** @typedef {(fetcher: typeof fetch) => Promise<AuthStatus>} AuthHandler */

/** @type {AuthStatus[]} */
export const authChecks = [];
/** @type {AuthHandler} */
let handler = () => Promise.resolve("unauthenticated");

let admin = false;
/** @type {string[]} */
let permissions = [];

const originalFetchDescriptor = Object.getOwnPropertyDescriptor(
  globalThis,
  "fetch",
);
const originalFetch = globalThis.fetch.bind(globalThis);

/** @param {RequestInfo | URL} input @param {RequestInit} [init] */
async function authFetch(input, init) {
  const url = new URL(
    input instanceof Request ? input.url : input.toString(),
    "http://localhost",
  );
  if (!url.pathname.endsWith("/v1/users/me")) {
    return originalFetch(input, init);
  }

  const status = await handler(originalFetch);
  authChecks.push(status);
  if (status === "authenticated") {
    return new Response(
      JSON.stringify({
        id: 5,
        email: "search-user@example.com",
        name: "Search User",
        launchpad_handle: null,
        teams: [{ permissions }],
        is_admin: admin,
      }),
      { headers: { "Content-Type": "application/json" } },
    );
  }
  return new Response("{}", {
    status: status === "unauthenticated" ? 401 : 503,
  });
}

globalThis.fetch = authFetch;

/** @param {AuthHandler} next @param {{ admin?: boolean, permissions?: string[] }} [options] */
export function setAuthHandler(next, options = {}) {
  handler = next;
  admin = options.admin ?? false;
  permissions = options.permissions ?? [];
}

export function resetAuth() {
  authChecks.length = 0;
  admin = false;
  permissions = [];
  handler = () => Promise.resolve("unauthenticated");
  userStore.current = null;
}

export function restoreAuthFetch() {
  if (originalFetchDescriptor) {
    Object.defineProperty(globalThis, "fetch", originalFetchDescriptor);
  } else {
    Reflect.deleteProperty(globalThis, "fetch");
  }
}

export { userStore };
