// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

/** @typedef {"authenticated" | "unauthenticated" | "unknown"} AuthStatus */
/** @typedef {(fetcher: typeof fetch) => Promise<AuthStatus>} AuthHandler */

/** @type {AuthStatus[]} */
export const authChecks = [];
/** @type {AuthHandler} */
let handler = () => Promise.resolve("unauthenticated");

/** @param {AuthHandler} next */
export function setAuthHandler(next) {
  handler = next;
}

export function resetAuth() {
  authChecks.length = 0;
  handler = () => Promise.resolve("unauthenticated");
}

export const userStore = {
  /** @param {typeof fetch} fetcher @returns {Promise<AuthStatus>} */
  refresh(fetcher) {
    return handler(fetcher).then((status) => {
      authChecks.push(status);
      return status;
    });
  },
};
