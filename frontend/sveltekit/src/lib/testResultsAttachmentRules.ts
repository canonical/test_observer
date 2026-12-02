// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import type { AttachmentRuleFilters } from "$lib/testResultsBulk";
import { positiveId } from "$lib/testResultsPredicate";

export function ruleCriteria(filters: AttachmentRuleFilters) {
  const labels = {
    families: "Family",
    artefacts: "Artefact",
    artefact_versions: "Artefact Version",
    artefact_stages: "Artefact Stage",
    artefact_tracks: "Artefact Track",
    environment_names: "Environment",
    test_plans: "Test Plan",
    test_case_names: "Test Case",
    template_ids: "Template ID",
    test_result_statuses: "Test Result Status",
    execution_metadata: "Execution Metadata",
  } satisfies Record<keyof AttachmentRuleFilters, string>;
  return Object.entries(filters).map(([key, value]) => ({
    label: labels[key as keyof AttachmentRuleFilters],
    // Keep JSON quoting so the empty stage and literal metadata are readable.
    value: JSON.stringify(value),
  }));
}

/** The minimal POST response omits issue_id. Verify membership separately via
 * GET /issues/{chosenId} before claiming success, not a guessed response field. */
export function createdRule(body: unknown): number {
  if (
    !body ||
    typeof body !== "object" ||
    !("id" in body) ||
    !positiveId(body.id) ||
    !("enabled" in body) ||
    body.enabled !== true
  )
    throw new Error(
      "The server did not confirm a valid enabled attachment rule.",
    );
  return body.id;
}

export function confirmRuleIssue(
  body: unknown,
  issueId: number,
  ruleId: number,
) {
  if (
    !body ||
    typeof body !== "object" ||
    !("id" in body) ||
    body.id !== issueId ||
    !("attachment_rules" in body) ||
    !Array.isArray(body.attachment_rules) ||
    !body.attachment_rules.some(
      (rule: unknown) =>
        rule !== null &&
        typeof rule === "object" &&
        "id" in rule &&
        rule.id === ruleId &&
        "enabled" in rule &&
        rule.enabled === true,
    )
  )
    throw new Error(
      "Could not confirm the enabled rule belongs to the chosen issue. Inspect the issue before creating another rule.",
    );
}
