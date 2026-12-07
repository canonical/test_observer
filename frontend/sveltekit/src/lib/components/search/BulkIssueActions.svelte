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
  import { ChevronDownIcon } from "@canonical/svelte-icons";
  import { silentApi } from "$lib/api/client";
  import {
    issueAttachmentPayload,
    executionIds,
    type BulkTarget,
    type Capability,
  } from "$lib/testResultsBulk";
  import {
    refreshBulkPermissions,
    type BulkPermissions,
  } from "$lib/testResultsBulkPermissions";
  import { userStore } from "$lib/stores/user.svelte";
  import {
    ambiguousMutationError,
    attachmentIsBulk,
    bulkTargetCount,
    bulkTargetIdentity,
    issueRequestError,
    pickedIssue,
    type IssueChoice,
    type IssueOperation,
    type IssueReviewStatus,
    type PickedIssue,
  } from "$lib/testResultsIssues";
  import BulkIssuePicker, {
    dismissIssueReferenceHelp,
  } from "./BulkIssuePicker.svelte";
  import BulkRerunReview from "./BulkRerunReview.svelte";
  import BulkReviewError from "./BulkReviewError.svelte";
  import { bulkReviewSubmission } from "./bulkReviewSubmission.svelte";
  import { rerunIsBulk, type RerunOperation } from "$lib/testResultsReruns";

  let {
    scope,
    reviewKey,
    origin,
    base,
    loginUrl,
    beforeOpen,
    onbusy,
    onreview,
    oncomplete,
    onrefresh,
    selectedCount,
    searchDestination,
    restoreFallback,
    blocked = false,
  }: {
    scope: (
      ownSubmission?: boolean,
      purpose?: "issue" | "rerun",
    ) => Capability<BulkTarget>;
    reviewKey: string;
    origin: string;
    base: string;
    loginUrl: string;
    beforeOpen: () => void;
    onbusy: (busy: boolean) => void;
    onreview: (open: boolean) => void;
    oncomplete: (key: string, message: string) => Promise<void>;
    onrefresh: () => Promise<void>;
    selectedCount: number;
    searchDestination?: string;
    restoreFallback: () => void;
    blocked?: boolean;
  } = $props();
  const id = $props.id();
  let menu: ReturnType<typeof Popover>;
  let menuButton = $state<HTMLButtonElement>();
  let submitButton = $state<HTMLButtonElement>();
  let cancelButton = $state<HTMLButtonElement>();
  let permissions = $state.raw<BulkPermissions | null>(null);
  let checking = $state(false);
  let retryingPermissions = $state(false);
  let authController: AbortController | undefined;
  let live = true;
  let open = $state(false);
  let rerunReview: ReturnType<typeof BulkRerunReview>;
  let rerunBusy = $state(false);
  let rerunOpen = $state(false);
  let target = $state.raw<BulkTarget | null>(null);
  let operation = $state<IssueOperation>("attach");
  let status = $state<IssueReviewStatus>("review");
  let choice = $state.raw<IssueChoice | null>(null);
  let retainedIssue = $state.raw<PickedIssue | null>(null);
  let acknowledged = $state(false);
  let message = $state("");
  let openedKey = $state("");
  // Revocation belongs to this review, not just the current scope/session value.
  // Once an observed change occurs, restoring the old values cannot authorize
  // a later continuation of a slow request. Reset only on a new user review.
  let reviewInvalidated = $state(false);
  const invalidReviewMessage =
    "The selection, applied query or session changed. Close this review and open Bulk actions again to review the current scope. Nothing further will be submitted from this review.";
  let reviewedSession = 0;
  let authorizationVersion = 0;
  const submission = bulkReviewSubmission((value) => {
    if (live) onbusy(value || rerunBusy);
  });
  const busy = $derived(submission.busy);
  const invalid = $derived(
    reviewInvalidated || status === "invalidated" || openedKey !== reviewKey,
  );
  const count = $derived(target ? bulkTargetCount(target) : 0);
  const capability = $derived(scope());

  function attachmentPermission(
    frozen = open ? target : capability.ok ? capability.value : null,
  ): Capability<true> {
    if (checking) return { ok: false, reason: "Checking permissions…" };
    return (
      permissions?.check(
        "issueAttachment",
        frozen
          ? attachmentIsBulk(frozen)
          : capability.ok
            ? attachmentIsBulk(capability.value)
            : true,
      ) ?? {
        ok: false,
        reason: "Could not verify permissions. Reload the page and try again.",
      }
    );
  }
  function lookupPermission(): Capability<true> {
    if (checking) return { ok: false, reason: "Checking permissions…" };
    return (
      permissions?.check("lookupIssue") ?? {
        ok: false,
        reason:
          "Could not verify issue lookup permissions. Reload the page and try again.",
      }
    );
  }
  const permission = $derived(attachmentPermission());
  const lookup = $derived(lookupPermission());
  const creation = $derived(
    permissions?.check("createIssue") ?? {
      ok: false as const,
      reason:
        "Could not verify issue creation permissions. Reload the page and try again.",
    },
  );
  const blocker = $derived(
    status === "unknown"
      ? ""
      : invalid
        ? invalidReviewMessage
        : checking
          ? ""
          : !permission.ok
            ? permission.reason
            : !lookup.ok
              ? lookup.reason
              : choice?.kind === "external" && !retainedIssue && !creation.ok
                ? creation.reason
                : "",
  );
  const menuReason = $derived(
    !capability.ok
      ? capability.reason
      : !permission.ok
        ? permission.reason
        : !lookup.ok
          ? lookup.reason
          : "",
  );
  function rerunScope(ownSubmission?: boolean) {
    return scope(ownSubmission, "rerun");
  }
  function rerunDisabledReason() {
    const capability = rerunScope();
    if (!capability.ok) return capability.reason;
    if (checking) return "Checking permissions…";
    if (capability.value.kind === "explicit") {
      const ids = executionIds(capability.value);
      if (!ids.ok) return ids.reason;
    }
    const gate = permissions?.check("rerun", rerunIsBulk(capability.value));
    if (!gate?.ok)
      return (
        gate?.reason ??
        (checking
          ? "Checking permissions…"
          : "Could not verify permissions. Reload the page and try again.")
      );
    return "";
  }
  const rerunReason = $derived(rerunDisabledReason());
  const canRetryPermissionCheck = $derived(permissions?.status === "unknown");
  const canSubmit = $derived(
    open &&
      !busy &&
      !message &&
      !checking &&
      !invalid &&
      status !== "unknown" &&
      Boolean(choice || retainedIssue) &&
      (canRetryPermissionCheck ||
        (permission.ok &&
          lookup.ok &&
          (retainedIssue || choice?.kind !== "external" || creation.ok))) &&
      (count <= 50 || acknowledged),
  );

  async function refreshPermissions() {
    authController?.abort();
    const controller = new AbortController();
    authController = controller;
    permissions = null;
    checking = true;
    const pending = refreshBulkPermissions(fetch, controller.signal);
    authorizationVersion = userStore.authorizationVersion;
    const result = await pending;
    if (!live || controller.signal.aborted) return;
    permissions = result;
    checking = false;
    if (open && status === "checking")
      status = retainedIssue ? "partial" : "review";
    await tick();
    const panel = document.getElementById(`${id}-menu`);
    if (
      !open &&
      panel?.matches(":popover-open") &&
      (document.activeElement === menuButton ||
        panel.contains(document.activeElement))
    )
      panel.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();
  }

  async function retryPermissions() {
    retryingPermissions = true;
    try {
      await refreshPermissions();
    } finally {
      retryingPermissions = false;
    }
  }

  $effect.pre(() => {
    if (open) currentScope();
    // Keep busy/close/navigation protection until the in-flight request settles,
    // but remember revocation immediately, including logout then same-user login.
    if (open && reviewInvalidated && !busy && status !== "unknown") {
      status = "invalidated";
      authController?.abort();
    }
  });
  $effect(() => {
    onbusy(busy || rerunBusy);
  });
  $effect(() => {
    onreview(open || rerunOpen);
  });
  onDestroy(() => {
    live = false;
    authController?.abort();
    onbusy(false);
    onreview(false);
  });

  function currentScope() {
    if (!open || !live || reviewInvalidated) return false;
    const fresh = scope(true);
    const current = Boolean(
      target &&
      openedKey === reviewKey &&
      fresh.ok &&
      bulkTargetIdentity(fresh.value) === bulkTargetIdentity(target) &&
      reviewedSession === userStore.sessionVersion &&
      authorizationVersion === userStore.authorizationVersion,
    );
    if (!current) reviewInvalidated = true;
    return current;
  }
  async function start(action: IssueOperation) {
    if (blocked || open || rerunOpen || busy || rerunBusy) return;
    const fresh = scope();
    if (!fresh.ok || !attachmentPermission(fresh.value).ok) return;
    beforeOpen();
    menu.hidePopover();
    menuButton?.focus({ preventScroll: true });
    operation = action;
    target = fresh.value;
    openedKey = reviewKey;
    reviewedSession = userStore.sessionVersion;
    authorizationVersion = userStore.authorizationVersion;
    reviewInvalidated = false;
    choice = null;
    retainedIssue = null;
    acknowledged = false;
    message = "";
    status = "checking";
    open = true;
    onreview(true);
    await refreshPermissions();
  }
  function startRerun(action: RerunOperation) {
    if (
      blocked ||
      open ||
      rerunOpen ||
      busy ||
      rerunBusy ||
      rerunDisabledReason()
    )
      return;
    beforeOpen();
    menu.hidePopover();
    menuButton?.focus({ preventScroll: true });
    void rerunReview.start(action);
  }
  function close() {
    if (busy || message) return;
    open = false;
    authController?.abort();
    void restoreTriggerFocus();
  }
  async function restoreTriggerFocus() {
    await tick();
    if (!live || open || rerunOpen) return;
    if (menuButton?.isConnected && !menuButton.disabled)
      menuButton.focus({ preventScroll: true });
    else restoreFallback();
  }
  async function submit() {
    if (!canSubmit || !target) return;
    const payload = issueAttachmentPayload(target);
    await submission.run(() => submitAttachment(payload));
  }
  async function submitAttachment(
    payload: ReturnType<typeof issueAttachmentPayload>,
  ) {
    message = "";
    let mutationStarted = false;
    let resolvedIssue: PickedIssue | undefined;
    try {
      await refreshPermissions();
      if (!currentScope()) {
        status = "invalidated";
        message =
          "Scope or session changed. Close and review the current selection again before submitting.";
        return;
      }
      for (const gate of [
        attachmentPermission(),
        lookupPermission(),
        ...(!retainedIssue && choice?.kind === "external"
          ? [
              permissions?.check("createIssue") ?? {
                ok: false as const,
                reason:
                  "Could not verify issue creation permissions. Reload the page and try again.",
              },
            ]
          : []),
      ]) {
        if (!gate.ok) {
          status = retainedIssue ? "partial" : "error";
          message = canRetryPermissionCheck
            ? "Could not verify permissions. Check that the API is available and try again."
            : gate.reason;
          return;
        }
      }
      let issue =
        retainedIssue ?? (choice?.kind === "existing" ? choice.issue : null);
      if (!issue && choice?.kind === "external") {
        mutationStarted = true;
        issue = pickedIssue(
          await silentApi("issues", {
            method: "PUT",
            body: JSON.stringify({ url: choice.url }),
          }),
        );
        if (!live) return;
        resolvedIssue = issue;
        if (!currentScope()) {
          status = "invalidated";
          return;
        }
        // PUT and attachment are separate requests. A slow creation response
        // is not fresh permission evidence for the subsequent POST.
        await refreshPermissions();
      }
      // Creation may have taken time. Never attach an old scope after navigation,
      // logout, an unrelated /me refresh or selection change during that request.
      if (!currentScope()) {
        status = "invalidated";
        message =
          "Scope or authorization changed before attachment. Close and review again. Any issue already created is retained below; attachment was not sent.";
        return;
      }
      for (const gate of [attachmentPermission(), lookupPermission()]) {
        if (!gate.ok) {
          status = retainedIssue || resolvedIssue ? "partial" : "error";
          message = canRetryPermissionCheck
            ? "Could not verify permissions. Check that the API is available and try again."
            : gate.reason;
          return;
        }
      }
      if (!issue) throw new Error("Choose one issue first.");
      mutationStarted = true;
      await silentApi(`issues/${issue.id}/${operation}`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (!live) return;
      if (!currentScope()) {
        status = "invalidated";
        message =
          "The submitted request completed, but its review was revoked while it was in flight. Refresh results to inspect the outcome; the current selection has not been cleared.";
        return;
      }
      const key = openedKey;
      status = "review";
      open = false;
      const success = `${operation === "attach" ? "Attach" : "Detach"} request completed for issue #${issue.id}. Refreshing current results. The API does not report a changed count; already-${operation === "attach" ? "attached" : "detached"} results may be unchanged.`;
      return async () => {
        await oncomplete(key, success);
        await restoreTriggerFocus();
      };
    } catch (cause) {
      const detail = await issueRequestError(cause);
      if (!live) return;
      if (mutationStarted && ambiguousMutationError(cause)) {
        status = "unknown";
        message = `Outcome unknown. The server may have completed the request even though its response failed. No automatic retry will be made. Refresh results and inspect the issue before starting a new review. ${detail}`;
      } else if (reviewInvalidated || !currentScope()) {
        status = "invalidated";
        message = detail;
      } else {
        status = retainedIssue || resolvedIssue ? "partial" : "error";
        message = `${retainedIssue || resolvedIssue ? "The issue was created or found, but attachment did not complete. Retrying explicitly uses this same issue ID, never creates it again. " : ""}${detail}`;
      }
    } finally {
      if (live && open && resolvedIssue) retainedIssue = resolvedIssue;
    }
  }

  async function menuToggle(event: ToggleEvent) {
    if (event.newState !== "open") return;
    await tick();
    const panel = document.getElementById(`${id}-menu`);
    if (!panel?.matches(":popover-open")) return;
    (
      panel.querySelector<HTMLButtonElement>("button:not(:disabled)") ?? panel
    ).focus();
  }
  function menuKeys(event: KeyboardEvent) {
    const root = document.getElementById(`${id}-menu`);
    const items = Array.from(
      root?.querySelectorAll<HTMLButtonElement>(
        "[role=menuitem]:not(:disabled)",
      ) ?? [],
    );
    if (event.key === "Escape" || event.key === "Tab") {
      menu.hidePopover();
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        menuButton?.focus();
      }
      return;
    }
    if (
      !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) ||
      !items.length
    )
      return;
    event.preventDefault();
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    items[
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? items.length - 1
          : (index + (event.key === "ArrowDown" ? 1 : items.length - 1)) %
            items.length
    ]?.focus();
  }
</script>

<Popover
  bind:this={menu}
  id={`${id}-menu`}
  class="bulk-actions-menu"
  role="menu"
  tabindex={-1}
  aria-label="Bulk actions"
  positionTryFallbacks="flip-block"
  onbeforetoggle={(event) => {
    if (event.newState === "open") {
      beforeOpen();
      void refreshPermissions();
    }
  }}
  ontoggle={menuToggle}
  onkeydown={menuKeys}
>
  {#snippet trigger(triggerProps, expanded)}
    <Button
      {...triggerProps}
      bind:ref={menuButton}
      type="button"
      density="dense"
      disabled={!selectedCount ||
        blocked ||
        busy ||
        rerunBusy ||
        open ||
        rerunOpen}
      aria-haspopup="menu"
      aria-expanded={expanded}
      onpointerdown={beforeOpen}
      onkeydown={(event) => {
        if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(event.key))
          beforeOpen();
        if (["ArrowDown", "ArrowUp"].includes(event.key)) {
          event.preventDefault();
          menu.showPopover();
        }
      }}>Bulk actions{#snippet iconRight()}<ChevronDownIcon />{/snippet}</Button
    >
  {/snippet}
  <Button
    type="button"
    role="menuitem"
    density="dense"
    disabled={Boolean(menuReason)}
    aria-describedby={menuReason ? `${id}-menu-reason` : undefined}
    onclick={() => start("attach")}>Attach Issue…</Button
  >
  <Button
    type="button"
    role="menuitem"
    density="dense"
    disabled={Boolean(menuReason)}
    aria-describedby={menuReason ? `${id}-menu-reason` : undefined}
    onclick={() => start("detach")}>Detach Issue…</Button
  >
  {#if menuReason}<p id={`${id}-menu-reason`} role="status">
      {menuReason}
    </p>{/if}
  <hr />
  <Button
    type="button"
    role="menuitem"
    density="dense"
    disabled={Boolean(rerunReason)}
    aria-describedby={rerunReason ? `${id}-create-rerun-reason` : undefined}
    onclick={() => startRerun("create")}>Create Rerun Requests…</Button
  >
  {#if rerunReason}<p id={`${id}-create-rerun-reason`} role="status">
      {rerunReason}
    </p>{/if}
  <Button
    type="button"
    role="menuitem"
    density="dense"
    disabled={Boolean(rerunReason)}
    aria-describedby={rerunReason ? `${id}-delete-rerun-reason` : undefined}
    onclick={() => startRerun("delete")}>Delete Rerun Requests…</Button
  >
  {#if rerunReason}<p id={`${id}-delete-rerun-reason`} role="status">
      {rerunReason}
    </p>{/if}
</Popover>
<BulkRerunReview
  bind:this={rerunReview}
  scope={rerunScope}
  {reviewKey}
  {loginUrl}
  {oncomplete}
  {onrefresh}
  {searchDestination}
  onbusy={(value) => {
    rerunBusy = value;
    onbusy(busy || value);
  }}
  onreview={(value) => {
    rerunOpen = value;
    onreview(open || value);
  }}
  onclose={restoreTriggerFocus}
/>

{#if open}
  <Modal
    class="bulk-issue-review"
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
    <Modal.Content class="bulk-issue-content">
      <Modal.Content.Header>
        <h2 id={`${id}-title`}>
          {operation === "attach" ? "Attach Issue" : "Detach Issue"}
        </h2>
      </Modal.Content.Header>
      <Modal.Content.Body class="bulk-issue-body">
        {#if target}
          <p class="issue-scope">
            {operation === "attach"
              ? "Attach the issue to"
              : "Detach the issue from"}
            {#if target.kind === "query"}
              all test results matching the applied filters. Currently
              {count.toLocaleString()}
              {count === 1 ? "result matches" : "results match"}; that count may
              change before you submit.
            {:else}
              the {count} selected {count === 1
                ? "test result"
                : "test results"}.
            {/if}
          </p>
        {/if}
        {#if permissions?.status === "unauthenticated"}<Link href={loginUrl}
            >Log in</Link
          >{/if}
        {#if retainedIssue}<p role="status">
            <strong>Issue #{retainedIssue.id} was created or found.</strong>
            {retainedIssue.label} It exists independently of attachment; this workflow
            is not atomic.
          </p>{/if}
        {#if choice || retainedIssue}
          <p class="chosen-issue">
            <strong>Issue:</strong>
            {retainedIssue?.label ??
              (choice?.kind === "existing" ? choice.issue.label : choice?.url)}
          </p>
          {#if choice?.kind === "external" && !retainedIssue}<p>
              This will find or create the issue in Test Observer, then attach
              it.
            </p>
          {/if}
          {#if !retainedIssue && !invalid && status !== "unknown"}<Button
              type="button"
              density="dense"
              disabled={busy}
              onclick={() => {
                choice = null;
                message = "";
                status = "review";
              }}>Choose another issue</Button
            >{/if}
        {:else if !busy && !invalid && status !== "unknown" && (retryingPermissions || canRetryPermissionCheck)}
          <Button
            type="button"
            disabled={retryingPermissions}
            onclick={retryPermissions}
            >{retryingPermissions
              ? "Checking permissions…"
              : "Retry permission check"}</Button
          >
        {:else if open && !busy && !invalid && status !== "unknown" && !checking && lookup.ok}
          <BulkIssuePicker
            {operation}
            {origin}
            {base}
            allowed={lookupPermission}
            canCreateIssue={() => creation.ok}
            onerror={(detail) => (message = detail)}
            onchoose={async (value) => {
              choice = value;
              message = "";
              await tick();
              const submitButton = document.getElementById(
                `${id}-submit`,
              ) as HTMLButtonElement | null;
              if (open && live && submitButton && !submitButton.disabled)
                submitButton.focus();
            }}
          />
        {/if}
        {#if count > 50}<label class="acknowledgment"
            ><input
              type="checkbox"
              bind:checked={acknowledged}
              disabled={busy || invalid || status === "unknown"}
            />{#if target?.kind === "query"}
              {operation === "attach"
                ? "I confirm I’m attaching this issue to the full result set."
                : "I confirm I’m detaching this issue from the full result set."}
            {:else}
              {operation === "attach"
                ? `I confirm I want to attach this issue to ${count.toLocaleString()} results.`
                : `I confirm I want to detach this issue from ${count.toLocaleString()} results.`}
            {/if}</label
          >{/if}
        {#if !busy && !message && (invalid || status === "unknown" || (!canRetryPermissionCheck && blocker))}
          <p class="recovery-note">
            {status === "unknown"
              ? "Check the issue and refresh results before submitting again."
              : invalid
                ? "This review is no longer current. Close it and start again."
                : "Attachment permissions are not available. Close and reopen the review after checking your access."}
          </p>
        {/if}
      </Modal.Content.Body>
      <Modal.Content.Footer>
        <Button
          bind:ref={submitButton}
          id={`${id}-submit`}
          type="button"
          severity="brand"
          disabled={!canSubmit}
          onclick={submit}
          >{busy
            ? "Submitting…"
            : retainedIssue
              ? "Retry attachment with this issue"
              : operation === "attach"
                ? "Attach issue"
                : "Detach issue"}</Button
        >
        {#if status === "unknown" || status === "partial" || status === "invalidated"}<Button
            type="button"
            disabled={busy}
            onclick={async () => {
              close();
              await onrefresh();
            }}>Close and refresh results</Button
          >{/if}
        <Button
          bind:ref={cancelButton}
          type="button"
          disabled={busy}
          onclick={close}>Cancel</Button
        >
      </Modal.Content.Footer>
    </Modal.Content>
  </Modal>
  <BulkReviewError
    message={busy ? "" : message}
    blocker={busy ? "" : blocker}
    ondismiss={() => (message = "")}
    fallbackFocus={() => (canSubmit ? submitButton : cancelButton)}
  />
{/if}

<style>
  /* Pragma's bare Popover is transparent; the complete menu owns its surface. */
  :global(.ds.popover.bulk-actions-menu) {
    width: min(24rem, calc(100vw - 2rem));
    max-height: calc(100dvh - 2rem);
    overflow: auto;
    padding: 0.5rem;
    box-sizing: border-box;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }
  :global(.ds.popover.bulk-actions-menu > button) {
    display: flex;
    width: 100%;
    justify-content: flex-start;
  }
  :global(.bulk-actions-menu p) {
    padding: 0.5rem;
    margin: 0;
    font-size: 0.875rem;
  }
  :global(html:has(dialog.bulk-issue-review[open])) {
    overflow: hidden;
  }
  :global(dialog.ds.modal.bulk-issue-review) {
    width: min(48rem, calc(100vw - 2rem));
    max-width: calc(100vw - 2rem);
    max-height: calc(100dvh - 2rem);
    padding: 0;
    overflow: hidden;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
  }
  :global(.bulk-issue-content) {
    display: flex;
    flex-direction: column;
    max-height: calc(100dvh - 2rem);
    min-height: 0;
    box-sizing: border-box;
  }
  :global(.bulk-issue-body) {
    min-height: 0;
    overflow: auto;
    overflow-wrap: anywhere;
    overscroll-behavior: contain;
  }
  :global(.bulk-issue-content .dialog-content-header),
  :global(.bulk-issue-content .dialog-content-footer) {
    flex-shrink: 0;
    flex-wrap: wrap;
  }
  h2 {
    font-size: 1.25rem;
    margin: 0;
  }
  .issue-scope {
    margin-block-end: 1rem;
  }
  .acknowledgment {
    display: flex;
    align-items: start;
    gap: 0.5rem;
    margin-block: 1rem;
  }
</style>
