// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

void test("shared error dialog styles follow the theme instead of hard-coded colours", async () => {
  const source = await readFile(
    new URL("../src/lib/components/ErrorDialog.svelte", import.meta.url),
    "utf8",
  );
  const style = source.slice(source.indexOf("<style>"));
  assert.doesNotMatch(style, /background:\s*white/);
  assert.doesNotMatch(style, /#c7162b/i);
  assert.match(style, /background:\s*var\(--lp-color-background-default\)/);
  assert.match(style, /color:\s*var\(--lp-color-negative\)/);
  assert.match(style, /color:\s*var\(--lp-color-text-default\)/);
});
