<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import { onDestroy, tick } from "svelte";
  import {
    Button,
    Link,
    Modal,
    Popover,
  } from "@canonical/svelte-ds-app-launchpad";
  import { HelpIcon } from "@canonical/svelte-icons";
  import { FetchError, silentApi } from "$lib/api/client";
  import BulkReviewError from "./BulkReviewError.svelte";
  import { bulkReviewSubmission } from "./bulkReviewSubmission.svelte";
  import { userStore } from "$lib/stores/user.svelte";
  import type { AttachmentRuleFilters, Capability } from "$lib/testResultsBulk";
  import {
    refreshBulkPermissions,
    type BulkPermissions,
  } from "$lib/testResultsBulkPermissions";
  import {
    ambiguousMutationError,
    issueRequestError,
    pickedIssue,
    type IssueChoice,
    type PickedIssue,
  } from "$lib/testResultsIssues";
  import {
    confirmRuleIssue,
    createdRule,
    ruleCriteria,
  } from "$lib/testResultsAttachmentRules";
  import BulkIssuePicker, {
    dismissIssueReferenceHelp,
  } from "./BulkIssuePicker.svelte";

  let {
    scope,
    reviewKey,
    origin,
    base,
    familyLabel,
    loginUrl,
    blocked,
    beforeOpen,
    onbusy,
    onreview,
  }: {
    scope: (ownSubmission?: boolean) => Capability<AttachmentRuleFilters>;
    reviewKey: string;
    origin: string;
    base: string;
    familyLabel: (value: string) => string;
    loginUrl: string;
    blocked: boolean;
    beforeOpen: () => void;
    onbusy: (busy: boolean) => void;
    onreview: (open: boolean) => void;
  } = $props();
  const id = $props.id();
  let trigger = $state<HTMLButtonElement>();
  let submitButton = $state<HTMLButtonElement>();
  let cancelButton = $state<HTMLButtonElement>();
  let live = true;
  let open = $state(false);
  const submission = bulkReviewSubmission((value) => {
    if (live) onbusy(value);
  });
  const busy = $derived(submission.busy);
  let checking = $state(false);
  let retryingPermissions = $state(false);
  let invalidated = $state(false);
  let terminal = $state(false);
  let error = $state("");
  let success = $state("");
  $effect(() => {
    if (!success) return;
    const timer = setTimeout(() => (success = ""), 6000);
    return () => clearTimeout(timer);
  });
  let target = $state.raw<AttachmentRuleFilters | null>(null);
  let openedKey = $state("");
  let reviewedUser = $state<number | null | undefined>(undefined);
  let authorizationVersion = $state(userStore.authorizationVersion);
  let permissions = $state.raw<BulkPermissions | null>(null);
  let authController: AbortController | undefined;
  let choice = $state.raw<IssueChoice | null>(null);
  // A known partial issue is available for an explicit retry in this review
  // only. A new review must not inherit the previous issue choice.
  let retainedIssue = $state.raw<PickedIssue | null>(null);
  const capability = $derived(scope());
  const reason = $derived(
    blocked
      ? "Close the other action review first."
      : !capability.ok
        ? capability.reason
        : "",
  );
  function gate(
    action: "attachmentRule" | "lookupIssue" | "createIssue",
  ): Capability<true> {
    if (checking) return { ok: false, reason: "Checking permissions…" };
    if (permissions?.status === "unknown")
      return {
        ok: false,
        reason:
          "Could not verify permissions. Check that the API is available and try again.",
      };
    return (
      permissions?.check(action) ?? {
        ok: false,
        reason: "Could not verify permissions. Close and reopen this review.",
      }
    );
  }
  const rulePermission = $derived(gate("attachmentRule"));
  const lookupPermission = $derived(gate("lookupIssue"));
  const creationPermission = $derived(gate("createIssue"));
  const blocker = $derived(
    invalidated
      ? "The applied query, readiness or session changed. Close this review and open Create Attachment Rule again. Nothing further will be submitted; any in-flight request may already have completed."
      : terminal || checking
        ? ""
        : !rulePermission.ok
          ? rulePermission.reason
          : !lookupPermission.ok
            ? lookupPermission.reason
            : choice?.kind === "external" &&
                !retainedIssue &&
                !creationPermission.ok
              ? creationPermission.reason
              : "",
  );
  // An inconclusive /me check is not authorization. Allow another check, but
  // never allow an unknown mutation outcome to reach the write path again.
  const canRetryPermissionCheck = $derived(
    open &&
      !busy &&
      !checking &&
      !invalidated &&
      !terminal &&
      !error &&
      permissions?.status === "unknown",
  );
  const canSubmit = $derived(
    open &&
      !busy &&
      !checking &&
      !invalidated &&
      !terminal &&
      !error &&
      Boolean(retainedIssue || choice) &&
      (canRetryPermissionCheck ||
        (rulePermission.ok &&
          lookupPermission.ok &&
          (retainedIssue ||
            choice?.kind !== "external" ||
            creationPermission.ok))),
  );

  function currentScope() {
    if (!live || !open || invalidated) return false;
    const fresh = scope(true);
    if (
      openedKey !== reviewKey ||
      !fresh.ok ||
      JSON.stringify(fresh.value) !== JSON.stringify(target) ||
      (reviewedUser !== undefined &&
        reviewedUser !== (userStore.current?.id ?? null)) ||
      authorizationVersion !== userStore.authorizationVersion
    ) {
      invalidated = true;
      return false;
    }
    return true;
  }
  // Observe readiness as well as identity: changed-then-restored drafts/loading,
  // queries and sessions permanently revoke this review, even during a PUT/POST.
  $effect(() => {
    void reviewKey;
    void scope(true);
    void userStore.current?.id;
    void userStore.authorizationVersion;
    if (open) currentScope();
  });

  async function refreshPermissions() {
    if (!currentScope()) return;
    authController?.abort();
    const controller = new AbortController();
    authController = controller;
    checking = true;
    permissions = null;
    const pending = refreshBulkPermissions(fetch, controller.signal);
    // Only our own synchronous refresh is expected. ANY subsequent refresh,
    // including one leaving the cached profile unchanged, durably revokes us.
    authorizationVersion = userStore.authorizationVersion;
    const result = await pending;
    if (!live || controller.signal.aborted) return;
    checking = false;
    if (!currentScope()) return;
    reviewedUser = userStore.current?.id ?? null;
    permissions = result;
  }
  async function retryPermissions() {
    retryingPermissions = true;
    try {
      await refreshPermissions();
    } finally {
      retryingPermissions = false;
    }
  }
  async function start() {
    if (open || busy || blocked) return;
    const fresh = scope();
    if (!fresh.ok) return;
    beforeOpen();
    trigger?.focus({ preventScroll: true });
    target = fresh.value;
    openedKey = reviewKey;
    reviewedUser = userStore.current?.id;
    authorizationVersion = userStore.authorizationVersion;
    invalidated = false;
    terminal = false;
    error = "";
    success = "";
    choice = null;
    retainedIssue = null;
    open = true;
    onreview(true);
    await refreshPermissions();
  }
  async function restoreFocus() {
    await tick();
    if (!live || open) return;
    if (trigger?.isConnected && !trigger.disabled)
      trigger.focus({ preventScroll: true });
    else
      trigger
        ?.closest<HTMLElement>(".results-page")
        ?.focus({ preventScroll: true });
  }
  function close() {
    if (busy || error) return;
    open = false;
    choice = null;
    retainedIssue = null;
    checking = false;
    authController?.abort();
    onreview(false);
    void restoreFocus();
  }
  function pickerAllowed(): Capability<true> {
    return currentScope() && !busy && !terminal
      ? gate("lookupIssue")
      : { ok: false, reason: "This review is no longer available." };
  }
  async function submit() {
    if (!canSubmit || busy || !target || !currentScope()) return;
    const filters = target;
    const chosen = retainedIssue
      ? { kind: "existing" as const, issue: retainedIssue }
      : choice;
    await submission.run(async () => {
      let sent = false;
      let postAccepted = false;
      let resolvedIssue: PickedIssue | undefined;
      try {
        await refreshPermissions();
        if (!currentScope()) return;
        for (const permission of [
          gate("attachmentRule"),
          gate("lookupIssue"),
          ...(chosen?.kind === "external" ? [gate("createIssue")] : []),
        ]) {
          if (!permission.ok) {
            error = permission.reason;
            return;
          }
        }
        let issue = chosen?.kind === "existing" ? chosen.issue : null;
        if (!issue && chosen?.kind === "external") {
          sent = true;
          issue = pickedIssue(
            await silentApi("issues", {
              method: "PUT",
              body: JSON.stringify({ url: chosen.url }),
            }),
          );
          if (!live) return;
          resolvedIssue = issue;
          if (!currentScope()) return;
          await refreshPermissions();
          if (!currentScope()) return;
        }
        for (const permission of [
          gate("attachmentRule"),
          gate("lookupIssue"),
        ]) {
          if (!permission.ok) {
            error = permission.reason;
            return;
          }
        }
        if (!issue) throw new Error("Choose one issue first.");
        // No result IDs, attach endpoint, count request or result refresh belongs
        // to this workflow. The predicate is independent of row selection.
        sent = true;
        const body: unknown = await silentApi(
          `issues/${issue.id}/attachment-rules`,
          {
            method: "POST",
            body: JSON.stringify({ enabled: true, ...filters }),
          },
        );
        postAccepted = true;
        if (!live || !currentScope()) return;
        const ruleId = createdRule(body);
        // POST's actual response has no issue_id; confirm issue membership using
        // its existing read API rather than inventing one or claiming success.
        const issueBody: unknown = await silentApi(`issues/${issue.id}`);
        if (!live || !currentScope()) return;
        confirmRuleIssue(issueBody, issue.id, ruleId);
        success = `Enabled attachment rule #${ruleId} created for issue #${issue.id}.`;
        return close;
      } catch (cause) {
        const detail = await issueRequestError(cause);
        if (!live) return;
        currentScope();
        // A failed verification read is also unknown after a successful POST:
        // even an authoritative read denial must not enable duplicate rule POSTs.
        if ((sent && ambiguousMutationError(cause)) || postAccepted) {
          terminal = true;
          error = `Outcome unknown or unconfirmed. The server may have created the rule or issue. No automatic retry or same-review resubmission will be made. Inspect the issue, then close and start a new review if needed. ${detail}`;
        } else error = detail;
        // An explicit retry after a definite non-auth rejection rechecks
        // permissions in submit(). Authorization denials require a new review.
        if (
          sent &&
          cause instanceof FetchError &&
          (cause.status === 401 || cause.status === 403)
        ) {
          permissions = null;
        }
      } finally {
        checking = false;
        if (live && open && resolvedIssue) retainedIssue = resolvedIssue;
      }
    });
  }
  onDestroy(() => {
    live = false;
    authController?.abort();
    onbusy(false);
    onreview(false);
  });
</script>

<div class="query-rule-action">
  <Button
    bind:ref={trigger}
    type="button"
    density="dense"
    disabled={Boolean(reason) || open || busy}
    aria-describedby={reason && !open && !busy ? `${id}-reason` : undefined}
    onpointerdown={beforeOpen}
    onkeydown={(event) => {
      if (["Enter", " "].includes(event.key)) beforeOpen();
    }}
    onclick={start}>Create Attachment Rule…</Button
  >
  {#if reason && !open && !busy}
    <Popover
      class="rule-help"
      position="block-end span-inline-start"
      positionTryFallbacks="flip-block"
    >
      {#snippet trigger(triggerProps, expanded)}
        <Button
          {...triggerProps}
          type="button"
          density="dense"
          aria-expanded={expanded}
          aria-label="Why is Create Attachment Rule unavailable?"
          aria-describedby={`${id}-reason`}
          >{#snippet iconLeft()}<HelpIcon />{/snippet}</Button
        >
      {/snippet}
      <p id={`${id}-reason`}>{reason}</p>
    </Popover>
  {/if}
</div>

{#if open}
  <Modal
    class="attachment-rule-review"
    bind:open
    closeOnOutsideClick={false}
    aria-labelledby={`${id}-title`}
    oncancel={(event) => {
      if (busy) event.preventDefault();
    }}
    onkeydown={(event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (dismissIssueReferenceHelp(event.currentTarget)) return;
        close();
      }
    }}
    onclose={(event) => {
      if (!event.currentTarget.open) close();
    }}
  >
    <Modal.Content class="attachment-rule-content">
      <Modal.Content.Header>
        <h2 id={`${id}-title`}>Create Attachment Rule</h2>
      </Modal.Content.Header>
      <Modal.Content.Body class="attachment-rule-body">
        <p class="rule-note">
          <strong>Note:</strong> This rule uses the applied filters and also matches
          future results. Row selection and grid filters don’t limit it.
        </p>
        {#if permissions?.status === "unauthenticated"}<Link href={loginUrl}
            >Log in</Link
          >{/if}
        {#if retainedIssue}<p role="status">
            <strong>Issue #{retainedIssue.id} was created or found.</strong>
            {retainedIssue.label} It exists independently of the rule; these operations
            are not atomic. An explicit retry uses this same issue ID, not another
            creation PUT.
          </p>{/if}
        {#if choice || retainedIssue}
          <p>
            <strong>Issue:</strong>
            {retainedIssue?.label ??
              (choice?.kind === "existing" ? choice.issue.label : choice?.url)}
          </p>
          {#if choice?.kind === "external" && !retainedIssue}<p>
              This will find or create the issue in Test Observer, then create
              the rule.
            </p>
          {/if}
          {#if !retainedIssue && !terminal && !invalidated}<Button
              type="button"
              density="dense"
              disabled={busy}
              onclick={() => {
                choice = null;
              }}>Choose another issue</Button
            >{/if}
        {:else if !invalidated && (retryingPermissions || canRetryPermissionCheck)}
          <Button
            type="button"
            disabled={retryingPermissions}
            onclick={retryPermissions}
          >
            {retryingPermissions
              ? "Checking permissions…"
              : "Retry permission check"}
          </Button>
        {:else if !busy && !checking && !terminal && !invalidated && lookupPermission.ok}
          <BulkIssuePicker
            operation="attach"
            {origin}
            {base}
            allowed={pickerAllowed}
            canCreateIssue={() => creationPermission.ok}
            onerror={(message) => (error = message)}
            onchoose={async (value) => {
              if (!currentScope()) return;
              choice = value;
              await tick();
              if (currentScope())
                document
                  .getElementById(`${id}-submit`)
                  ?.focus({ preventScroll: true });
            }}
          />
        {/if}
        <h3>Applied filters</h3>
        {#if target}
          {#snippet values(items: readonly string[])}
            {#if items.length === 1}
              <span class="criterion-value">{items[0] || "(empty value)"}</span>
            {:else if items.length > 1}
              <ul class="criterion-values">
                {#each items as item, index (index)}
                  <li class="criterion-value">{item || "(empty value)"}</li>
                {/each}
              </ul>
            {/if}
          {/snippet}
          <dl>
            {#each ruleCriteria(target, familyLabel) as criterion (criterion.label)}<dt
              >
                {criterion.label}
              </dt>
              <dd>
                {#if criterion.kind === "values"}
                  {@render values(criterion.values)}
                {:else}
                  <dl>
                    {#each criterion.entries as [key, items] (key)}
                      <dt class="criterion-value">{key}</dt>
                      <dd>{@render values(items)}</dd>
                    {/each}
                  </dl>
                {/if}
              </dd>{/each}
          </dl>{/if}
        {#if !busy && !error}
          {#if invalidated}<p>
              This review is no longer current. Close it and start again.
            </p>
          {:else if terminal}<p>
              Check the issue for an existing rule before starting a new review.
            </p>
          {:else if blocker && !canRetryPermissionCheck}<p>
              Close and reopen the review after checking your access.
            </p>
          {/if}
        {/if}
      </Modal.Content.Body>
      <Modal.Content.Footer
        ><Button
          bind:ref={submitButton}
          id={`${id}-submit`}
          type="button"
          severity="brand"
          disabled={!canSubmit}
          onclick={submit}
          >{busy ? "Submitting…" : "Create attachment rule"}</Button
        ><Button
          bind:ref={cancelButton}
          type="button"
          disabled={busy}
          onclick={close}>Cancel</Button
        ></Modal.Content.Footer
      >
    </Modal.Content>
  </Modal>
{/if}

{#if open}
  <BulkReviewError
    message={busy ? "" : error}
    blocker={busy ? "" : blocker}
    ondismiss={() => (error = "")}
    fallbackFocus={() => (canSubmit ? submitButton : cancelButton)}
  />
{/if}

<div role="status" aria-atomic="true" class="attachment-rule-status">
  {#if success}<p class="attachment-rule-toast">{success}</p>{/if}
</div>

<style>
  .attachment-rule-status {
    position: fixed;
    inset-block-start: 1rem;
    inset-inline-end: 1rem;
    z-index: 20;
    max-inline-size: min(24rem, calc(100% - 2rem));
    pointer-events: none;
  }
  .attachment-rule-toast {
    margin: 0;
    padding: 0.75rem 1rem;
    background: var(--lp-color-background-default);
    color: var(--lp-color-text-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }
  .query-rule-action {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.25rem 0.75rem;
    min-width: 0;
  }
  :global(.ds.popover.rule-help) {
    max-width: min(20rem, calc(100vw - 2rem));
    padding: 0.5rem 0.75rem;
    box-sizing: border-box;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }
  .query-rule-action p {
    margin: 0;
    font-size: 0.875rem;
  }
  :global(html:has(dialog.attachment-rule-review[open])) {
    overflow: hidden;
  }
  :global(dialog.ds.modal.attachment-rule-review) {
    width: min(48rem, calc(100vw - 2rem));
    max-width: calc(100vw - 2rem);
    max-height: calc(100dvh - 2rem);
    padding: 0;
    overflow: hidden;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
  }
  :global(.attachment-rule-content) {
    display: flex;
    flex-direction: column;
    max-height: calc(100dvh - 2rem);
    min-height: 0;
    box-sizing: border-box;
  }
  :global(.attachment-rule-body) {
    min-height: 0;
    overflow: auto;
    overflow-wrap: anywhere;
    overscroll-behavior: contain;
  }
  :global(.attachment-rule-content .dialog-content-header),
  :global(.attachment-rule-content .dialog-content-footer) {
    flex-shrink: 0;
    flex-wrap: wrap;
  }
  :global(.attachment-rule-review .text-input) {
    width: 100%;
    box-sizing: border-box;
  }
  h2 {
    font-size: 1.25rem;
    margin: 0;
  }
  .rule-note {
    margin-block-end: 1rem;
  }
  h3 {
    font-size: 1rem;
    margin-block: 1rem 0.5rem;
  }
  dt {
    font-weight: 550;
  }
  dd {
    margin: 0 0 0.5rem;
  }
  dd dl,
  .criterion-values {
    margin: 0;
    padding-inline-start: 1.25rem;
  }
  .criterion-value {
    white-space: break-spaces;
  }
  .criterion-values {
    list-style: disc;
  }
</style>
