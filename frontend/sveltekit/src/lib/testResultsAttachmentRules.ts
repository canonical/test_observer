// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import type { AttachmentRuleFilters } from "$lib/testResultsBulk";
import { positiveId } from "$lib/testResultsPredicate";

export function ruleCriteria(
  filters: AttachmentRuleFilters,
  familyLabel: (value: string) => string,
) {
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
  } satisfies Record<
    Exclude<keyof AttachmentRuleFilters, "execution_metadata">,
    string
  >;
  return [
    ...Object.entries(labels).flatMap(([key, label]) => {
      const values = filters[key as keyof typeof labels];
      return values?.length
        ? [
            {
              label,
              kind: "values" as const,
              values: values.map((value) =>
                key === "families"
                  ? familyLabel(value)
                  : value ||
                    (key === "artefact_stages"
                      ? "(empty stage)"
                      : "(empty value)"),
              ),
            },
          ]
        : [];
    }),
    ...(filters.execution_metadata
      ? [
          {
            label: "Execution Metadata",
            kind: "metadata" as const,
            entries: Object.entries(filters.execution_metadata),
          },
        ]
      : []),
  ];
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
