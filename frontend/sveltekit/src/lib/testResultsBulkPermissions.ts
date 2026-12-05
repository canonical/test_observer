// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import { userStore, type AuthStatus } from "$lib/stores/user.svelte";
import type { Capability } from "$lib/testResultsBulk";

export type BulkPermissionAction =
  | "issueAttachment"
  | "rerun"
  | "attachmentRule"
  | "createIssue"
  | "autoRerun"
  | "lookupIssue";
export interface BulkPermissions {
  readonly status: AuthStatus;
  /** Recheck after opening a dialog AND before submission. This gate is revoked
   * on cancellation or any subsequent session refresh, not a durable token. */
  check(action: BulkPermissionAction, bulk?: boolean): Capability<true>;
}

/** /me exposes global team permissions, not artefact-scoped grants or server
 * IGNORE_PERMISSIONS configuration. For reruns the client checks the session
 * and global bulk grant; the server checks permission on the actual scope. */
export async function refreshBulkPermissions(
  fetch: typeof globalThis.fetch,
  signal?: AbortSignal,
): Promise<BulkPermissions> {
  const pending = userStore.refresh(fetch, signal);
  const version = userStore.authorizationVersion;
  const status = await pending;
  return Object.freeze({
    status,
    check(action: BulkPermissionAction, bulk = true): Capability<true> {
      if (
        signal?.aborted ||
        version !== userStore.authorizationVersion ||
        status === "unknown"
      )
        return {
          ok: false,
          reason:
            "Could not verify permissions. Reload the page and try again.",
        };
      if (status !== "authenticated" || !userStore.current)
        return { ok: false, reason: "Log in again before using this action." };
      const user = userStore.current;
      if (user.is_admin && userStore.isConfirmedAdmin)
        return { ok: true, value: true };
      const required: string[] = [];
      switch (action) {
        case "issueAttachment":
          required.push("change_issue_attachment");
          if (bulk) required.push("change_issue_attachment_bulk");
          break;
        case "rerun":
          // A missing global change_rerun grant does not rule out an artefact
          // matching rule. The mutation endpoint checks every affected artefact.
          if (bulk) required.push("change_rerun_bulk");
          break;
        case "attachmentRule":
          required.push("change_attachment_rule");
          break;
        case "createIssue":
          required.push("change_issue");
          break;
        case "autoRerun":
          required.push("change_issue", "change_auto_rerun");
          break;
        case "lookupIssue":
          required.push("view_issue");
          break;
        default:
          return { ok: false, reason: "Unknown action permission." };
      }
      const granted = Array.isArray(user.teams)
        ? user.teams.flatMap((team) =>
            Array.isArray(team.permissions) ? team.permissions : [],
          )
        : [];
      const missing = required.filter(
        (permission) => !granted.includes(permission),
      );
      return missing.length
        ? {
            ok: false,
            reason: `Missing confirmed global permission: ${missing.join(", ")}.`,
          }
        : { ok: true, value: true };
    },
  });
}
