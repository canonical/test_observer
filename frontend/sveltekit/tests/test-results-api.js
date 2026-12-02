// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0

/** @typedef {{ signal?: AbortSignal, method?: string, body?: string }} RequestOptions */
/** @typedef {{ path: string; options: RequestOptions }} TestRequest */
/** @typedef {(path: string, options: RequestOptions) => Promise<unknown>} ApiHandler */

/** @type {TestRequest[]} */
export const requests = [];

export class FetchError extends Error {
  /** @param {"FetchError" | "UnexpectedFetchError"} name @param {number} status @param {Response} res */
  constructor(name, status, res) {
    super(name);
    this.name = name;
    this.status = status;
    this.res = res;
  }
}
/** @type {ApiHandler} */
let handler = () => Promise.resolve(null);

/** @param {ApiHandler} next */
export function setHandler(next) {
  handler = next;
}

export function resetApi() {
  requests.length = 0;
  handler = () => Promise.resolve(null);
}

/**
 * @param {string} path
 * @param {RequestOptions} [options]
 * @returns {Promise<unknown>}
 */
export function silentApi(path, options = {}) {
  requests.push({ path, options });
  return handler(path, options);
}
