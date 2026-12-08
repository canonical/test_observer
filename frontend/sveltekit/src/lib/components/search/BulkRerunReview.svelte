<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import {
    Button,
    Checkbox,
    Link,
    Modal,
    Popover,
    TextInput,
  } from "@canonical/svelte-ds-app-launchpad";
  import { HelpIcon } from "@canonical/svelte-icons";
  import { FetchError, silentApi } from "$lib/api/client";
  import BulkReviewError from "./BulkReviewError.svelte";
  import { bulkReviewSubmission } from "./bulkReviewSubmission.svelte";
  import { userStore } from "$lib/stores/user.svelte";
  import {
    executionIds,
    rerunPlan,
    type BulkTarget,
    type Capability,
  } from "$lib/testResultsBulk";
  import {
    refreshBulkPermissions,
    type BulkPermissions,
  } from "$lib/testResultsBulkPermissions";
  import {
    ambiguousMutationError,
    issueRequestError,
  } from "$lib/testResultsIssues";
  import {
    previewRerunCount,
    rerunIsBulk,
    rerunSearchUrl,
    type RerunOperation,
  } from "$lib/testResultsReruns";

  let {
    scope,
    reviewKey,
    loginUrl,
    searchDestination,
    onbusy,
    onreview,
    oncomplete,
    onrefresh,
    onclose,
  }: {
    scope: (ownSubmission?: boolean) => Capability<BulkTarget>;
    reviewKey: string;
    loginUrl: string;
    /** Explicit opt-in; unrelated consumers must not infer Search from login. */
    searchDestination?: string;
    onbusy: (busy: boolean) => void;
    onreview: (open: boolean) => void;
    oncomplete: (key: string, message: string) => Promise<void>;
    onrefresh: () => Promise<void>;
    onclose: () => void;
  } = $props();
  const id = $props.id();
  let live = true;
  let open = $state(false);
  const submission = bulkReviewSubmission((value) => {
    if (live) onbusy(value);
  });
  const busy = $derived(submission.busy);
  let target = $state.raw<BulkTarget | null>(null);
  let operation = $state<RerunOperation>("create");
  let onlyLatest = $state(true);
  let excludeArchived = $state(true);
  let priority = $state("0");
  let acknowledged = $state(false);
  let permissions = $state.raw<BulkPermissions | null>(null);
  let checking = $state(false);
  let retryingPermissions = $state(false);
  let authController: AbortController | undefined;
  let countController: AbortController | undefined;
  let countGeneration = 0;
  let lastPreview = "";
  let preview = $state.raw<{
    key: string;
    count: number | null;
    error: string;
  }>({ key: "", count: null, error: "" });
  let message = $state("");
  let submitButton = $state<HTMLButtonElement>();
  let cancelButton = $state<HTMLButtonElement>();
  let terminal = $state(false);
  let invalidated = $state(false);
  let openedKey = $state("");
  let reviewedUser = $state<number | null>(null);
  let reviewedSession = $state(0);
  let authorizationVersion = 0;
  let reviewGeneration = 0;
  const currentUserId = $derived(userStore.current?.id ?? null);
  const priorityValue = $derived(
    /^-?\d+$/.test(priority) ? Number(priority) : NaN,
  );
  const priorityValid = $derived(
    Number.isSafeInteger(priorityValue) && Math.abs(priorityValue) <= 1_000_000,
  );
  const plan = $derived(
    target
      ? rerunPlan(target, operation, {
          onlyLatestExecutions: target.kind === "query" ? onlyLatest : false,
          excludeArchivedArtefacts:
            target.kind === "query" ? excludeArchived : false,
          explicitMode: "exact",
          ...(operation === "create" ? { priority: priorityValue } : {}),
        })
      : null,
  );
  const ids = $derived(
    target?.kind === "explicit" ? executionIds(target) : null,
  );
  const overrides = $derived(
    target?.kind === "query"
      ? [
          onlyLatest &&
            target.filters.execution_is_latest === false &&
            "Latest only replaces Older only",
          excludeArchived &&
            target.filters.artefact_is_archived === true &&
            "Non-archived replaces Archived only",
          target.filters.rerun_is_requested === (operation === "create") &&
            (operation === "create"
              ? "No rerun requested replaces Rerun requested"
              : "Rerun requested replaces No rerun requested"),
        ].filter(Boolean)
      : [],
  );
  const permission = $derived(
    checking
      ? { ok: false as const, reason: "Checking permissions…" }
      : (permissions?.check("rerun", target ? rerunIsBulk(target) : true) ?? {
          ok: false as const,
          reason:
            "Could not verify permissions. Reload the page and try again.",
        }),
  );
  const blocker = $derived(
    invalidated
      ? "The selection, applied query or session changed. Close this review and open rerun actions again. Nothing further will be submitted from this review. If a request was already sent, it may still complete; refresh results to inspect its outcome."
      : terminal || checking
        ? ""
        : !permission.ok
          ? permission.reason
          : ids && !ids.ok
            ? ids.reason
            : plan && !plan.ok && (operation === "delete" || priorityValid)
              ? plan.reason
              : preview.error,
  );
  const previewKey = $derived(
    plan?.ok && "test_results_filters" in plan.value.payload
      ? JSON.stringify(plan.value.payload.test_results_filters)
      : "",
  );
  const count = $derived(
    target?.kind === "explicit"
      ? target.resultIds.length
      : preview.key === previewKey
        ? preview.count
        : null,
  );
  // Query overrides can broaden the original Search scope; use the current
  // effective preview, while explicit selections count selected result IDs.
  const needsAcknowledgment = $derived((count ?? 0) > 50);
  const counting = $derived(
    target?.kind === "query" &&
      plan?.ok &&
      count === null &&
      !preview.error &&
      !terminal &&
      !invalidated,
  );
  const canSubmit = $derived(
    open &&
      !busy &&
      !message &&
      !checking &&
      !invalidated &&
      !terminal &&
      plan?.ok &&
      (permission.ok || permissions?.status === "unknown") &&
      count !== null &&
      count > 0 &&
      (!needsAcknowledgment || acknowledged),
  );
  const matchingResultsUrl = $derived(
    open &&
      !busy &&
      !checking &&
      !invalidated &&
      !terminal &&
      permission.ok &&
      plan?.ok &&
      target?.kind === "query" &&
      preview.key === previewKey &&
      count !== null &&
      !preview.error &&
      searchDestination &&
      plan.value.payload.test_results_filters
      ? rerunSearchUrl(
          plan.value.payload.test_results_filters,
          searchDestination,
        )
      : null,
  );

  function inspectMatches(event: MouseEvent) {
    // Recheck synchronously too: a previously rendered link cannot outlive its
    // scope/session, even if an external change precedes Svelte's next flush.
    if (!matchingResultsUrl || !currentScope()) event.preventDefault();
  }

  // Revocation is durable: restoring a selection or logging in as the same user
  // cannot revive a review observed to have changed while an await was pending.
  $effect.pre(() => {
    const user = currentUserId;
    const session = userStore.sessionVersion;
    const fresh = scope(true);
    if (
      open &&
      (openedKey !== reviewKey ||
        user !== reviewedUser ||
        session !== reviewedSession ||
        authorizationVersion !== userStore.authorizationVersion ||
        !fresh.ok ||
        JSON.stringify(fresh.value) !== JSON.stringify(target))
    ) {
      invalidated = true;
      acknowledged = false;
    }
  });
  $effect(() => {
    const active = open && !invalidated && !terminal;
    const key = previewKey;
    const user = currentUserId;
    // Priority and independent options are review changes even when their
    // resulting filters happen to stay identical to an applied constraint.
    const signature = JSON.stringify([
      active,
      key,
      user,
      priority,
      onlyLatest,
      excludeArchived,
    ]);
    untrack(() => {
      if (signature === lastPreview) return;
      lastPreview = signature;
      countController?.abort();
      const generation = ++countGeneration;
      acknowledged = false;
      preview = { key, count: null, error: "" };
      if (!active || !key || !target || target.kind !== "query" || !plan?.ok)
        return;
      const filters = plan.value.payload.test_results_filters;
      if (!filters) return;
      const controller = new AbortController();
      countController = controller;
      void (async () => {
        try {
          const count = await previewRerunCount(filters, controller.signal);
          if (
            !live ||
            controller.signal.aborted ||
            generation !== countGeneration ||
            !currentScope() ||
            user !== userStore.current?.id
          )
            return;
          preview = { key, count, error: "" };
          acknowledged = false;
        } catch (cause) {
          const error = await issueRequestError(cause);
          if (
            !live ||
            controller.signal.aborted ||
            generation !== countGeneration ||
            !currentScope()
          )
            return;
          preview = {
            key,
            count: null,
            error: `Count preview failed. ${error}`,
          };
        }
      })();
    });
  });

  function currentScope() {
    if (!live || !open || invalidated) return false;
    const fresh = scope(true);
    if (
      openedKey !== reviewKey ||
      reviewedUser !== (userStore.current?.id ?? null) ||
      reviewedSession !== userStore.sessionVersion ||
      authorizationVersion !== userStore.authorizationVersion ||
      !fresh.ok ||
      JSON.stringify(fresh.value) !== JSON.stringify(target)
    ) {
      invalidated = true;
      return false;
    }
    return true;
  }
  async function refreshPermissions() {
    authController?.abort();
    const controller = new AbortController();
    authController = controller;
    checking = true;
    permissions = null;
    const generation = reviewGeneration;
    const pending = refreshBulkPermissions(fetch, controller.signal);
    authorizationVersion = userStore.authorizationVersion;
    const result = await pending;
    if (
      !live ||
      controller.signal.aborted ||
      generation !== reviewGeneration ||
      !currentScope()
    )
      return;
    permissions = result;
    checking = false;
  }
  async function retryPermissions() {
    retryingPermissions = true;
    try {
      await refreshPermissions();
    } finally {
      retryingPermissions = false;
    }
  }
  export async function start(action: RerunOperation) {
    if (open || busy) return;
    const fresh = scope();
    if (!fresh.ok) return;
    target = fresh.value;
    operation = action;
    onlyLatest = action === "create";
    excludeArchived = action === "create";
    lastPreview = "";
    priority = "0";
    acknowledged = false;
    preview = { key: "", count: null, error: "" };
    openedKey = reviewKey;
    reviewedUser = userStore.current?.id ?? null;
    reviewedSession = userStore.sessionVersion;
    authorizationVersion = userStore.authorizationVersion;
    ++reviewGeneration;
    invalidated = false;
    terminal = false;
    message = "";
    open = true;
    onreview(true);
    await refreshPermissions();
  }
  function close() {
    if (busy || message) return;
    open = false;
    ++reviewGeneration;
    authController?.abort();
    countController?.abort();
    ++countGeneration;
    onreview(false);
    onclose();
  }
  async function submit() {
    if (!canSubmit || busy || !target || !plan?.ok || !currentScope()) return;
    // The entire effective plan, scope and acknowledgment are frozen BEFORE
    // reauthorization; no mutable controls are read after awaiting /me.
    const payload = plan.value.payload;
    const action = operation;
    const key = openedKey;
    const bulk = rerunIsBulk(target);
    const generation = reviewGeneration;
    await submission.run(async () => {
      message = "";
      let sent = false;
      try {
        await refreshPermissions();
        if (!currentScope()) return;
        const gate = permissions?.check("rerun", bulk);
        if (!gate?.ok) {
          message =
            permissions?.status === "unknown"
              ? "Could not verify permissions. Check that the API is available and try again."
              : (gate?.reason ??
                "Authorization is unknown. Start a new review.");
          return;
        }
        sent = true;
        await silentApi(
          `test-executions/reruns${action === "create" ? "?silent=true" : ""}`,
          {
            method: action === "create" ? "POST" : "DELETE",
            body: JSON.stringify(payload),
          },
        );
        if (!live) return;
        if (generation !== reviewGeneration || !currentScope()) return;
        open = false;
        onreview(false);
        return async () => {
          await oncomplete(
            key,
            `Bulk rerun ${action === "create" ? "creation" : "deletion"} completed.`,
          );
          onclose();
        };
      } catch (cause) {
        const detail = await issueRequestError(cause);
        // Parsing an HTTP error body is asynchronous too. An obsolete issue or
        // session must not receive the old request's message or completion.
        if (generation !== reviewGeneration || !currentScope()) return;
        if (sent && cause instanceof FetchError && cause.status === 403) {
          message =
            "The server denied permission to modify rerun requests for this selection (403).";
          return;
        }
        terminal = true;
        message =
          sent && ambiguousMutationError(cause)
            ? `Outcome unknown. The server may have completed the request. No automatic retry or same-review resubmission will be made. Refresh results and inspect rerun state before opening a new review. ${detail}`
            : `${detail} Refresh results or reload the page, then open a new review before submitting again.`;
      }
    });
  }
  onDestroy(() => {
    live = false;
    authController?.abort();
    countController?.abort();
    ++countGeneration;
    onbusy(false);
    onreview(false);
  });
</script>

{#if open}
  <Modal
    class="bulk-rerun-review"
    bind:open
    closeOnOutsideClick={false}
    aria-labelledby={`${id}-title`}
    oncancel={(event) => {
      if (busy || message) event.preventDefault();
    }}
    onkeydown={(event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;
        const help = event.currentTarget.querySelector<HTMLElement>(
          ".rerun-priority-help:popover-open",
        );
        if (help) {
          help.hidePopover();
          event.currentTarget
            .querySelector<HTMLButtonElement>(".rerun-priority-help-trigger")
            ?.focus();
          return;
        }
        close();
      }
    }}
    onclose={(event) => {
      if (!event.currentTarget.open) close();
    }}
  >
    <Modal.Content class="bulk-rerun-content">
      <Modal.Content.Header>
        <h2 id={`${id}-title`}>
          {operation === "create" ? "Create" : "Delete"} Rerun Requests
        </h2>
      </Modal.Content.Header>
      <Modal.Content.Body class="bulk-rerun-body">
        {#if operation === "create"}
          <label for={`${id}-priority`}>Rerun priority</label>
          <div class="priority">
            <TextInput
              id={`${id}-priority`}
              class="priority-input"
              type="text"
              inputmode="numeric"
              aria-invalid={!priorityValid}
              aria-describedby={!priorityValid
                ? `${id}-priority-error`
                : undefined}
              value={priority}
              oninput={(event) => {
                priority = event.currentTarget.value;
                acknowledged = false;
              }}
              disabled={busy || invalidated || terminal}
            />
            <Popover
              class="rerun-priority-help"
              positionTryFallbacks="flip-block, flip-inline, flip-inline flip-block"
            >
              {#snippet trigger(props, expanded)}
                <Button
                  {...props}
                  class="rerun-priority-help-trigger"
                  type="button"
                  density="dense"
                  aria-label="About rerun priority"
                  disabled={busy}
                  aria-expanded={expanded}
                  aria-describedby={expanded
                    ? `${id}-priority-help`
                    : undefined}
                >
                  {#snippet iconLeft()}<HelpIcon />{/snippet}
                </Button>
              {/snippet}
              <p id={`${id}-priority-help`}>
                Higher-priority reruns appear first in the queue. Priority is an
                ordering hint; your scheduler may not honor it. Use a whole
                number from −1,000,000 to 1,000,000 (default 0).
              </p>
            </Popover>
          </div>
          {#if !priorityValid}
            <p id={`${id}-priority-error`}>
              Enter a whole number from −1,000,000 to 1,000,000.
            </p>
          {/if}
        {/if}
        {#if target?.kind === "query"}
          <label class="option"
            ><Checkbox
              bind:checked={onlyLatest}
              onchange={() => (acknowledged = false)}
              disabled={busy || invalidated || terminal}
            />Only latest test executions</label
          >
          <label class="option"
            ><Checkbox
              bind:checked={excludeArchived}
              onchange={() => (acknowledged = false)}
              disabled={busy || invalidated || terminal}
            />Exclude archived artefacts</label
          >
          {#each overrides as override (override)}
            <p role="status">For this action, {override} from Search.</p>
          {/each}
        {/if}
        {#if permissions?.status === "unauthenticated"}<Link href={loginUrl}
            >Log in</Link
          >{/if}
        <div class="rerun-scope">
          {#if target?.kind === "explicit" && ids?.ok}
            <p>
              <strong
                >{target.resultIds.length.toLocaleString()} selected test {target
                  .resultIds.length === 1
                  ? "result"
                  : "results"}
                → {ids.value.length.toLocaleString()} unique {ids.value
                  .length === 1
                  ? "execution"
                  : "executions"}</strong
              >
            </p>
          {:else if target?.kind === "query"}
            {#if counting || count !== null}
              <p role="status">
                <strong
                  >{target.count.toLocaleString()} Search results → {count ===
                  null
                    ? "Counting…"
                    : `${count.toLocaleString()} eligible results`}</strong
                >
              </p>
              <p>
                {operation === "create"
                  ? "Only groups without a rerun request qualify."
                  : "Only groups with a rerun request qualify."}
                {#if matchingResultsUrl}<Link
                    href={matchingResultsUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    onclick={inspectMatches}
                    onauxclick={inspectMatches}
                    >View matching results (opens in a new tab)</Link
                  >{:else}<span
                    class="matching-link-placeholder"
                    aria-hidden="true"
                    >View matching results (opens in a new tab)</span
                  >{/if}
              </p>
            {/if}
          {/if}
          <p>
            Rerun requests are grouped by artefact build, environment and test
            plan.
          </p>
          {#if target?.kind === "explicit"}
            <p class="exact-scope-note">
              The latest-execution and archive filters don’t apply to explicitly
              selected rows.
              {#if operation === "create"}
                If a rerun is already queued for one of these groups, its
                priority will be set to the value above.
              {/if}
            </p>
          {/if}
          {#if needsAcknowledgment && (counting || count !== null)}<label
              class="option acknowledgment"
              ><Checkbox
                bind:checked={acknowledged}
                disabled={busy ||
                  invalidated ||
                  terminal ||
                  count === null ||
                  count === 0}
              />I confirm I’m {operation === "create" ? "creating" : "deleting"} rerun
              requests for these results.</label
            >{/if}
        </div>
        {#if !busy && !message}
          {#if invalidated}<p>
              This review is no longer current. Close it and start again.
            </p>
          {:else if terminal || preview.error}<p>
              Close and refresh results before submitting again.
            </p>
          {:else if !checking && !permission.ok && permissions?.status !== "unknown"}<p
            >
              Close and reopen the review after checking your access.
            </p>
          {:else if count === 0}<p>No results qualify for this action.</p>
          {/if}
        {/if}
      </Modal.Content.Body>
      <Modal.Content.Footer>
        {#if !busy && !message && !invalidated && !terminal && (retryingPermissions || (!checking && permissions?.status === "unknown" && !canSubmit))}
          <Button
            type="button"
            disabled={retryingPermissions}
            onclick={retryPermissions}
            >{retryingPermissions
              ? "Checking permissions…"
              : "Retry permission check"}</Button
          >
        {/if}
        <Button
          bind:ref={submitButton}
          type="button"
          severity="brand"
          disabled={!canSubmit}
          onclick={submit}
          >{busy
            ? "Submitting…"
            : operation === "create"
              ? "Create rerun requests"
              : "Delete rerun requests"}</Button
        >
        {#if terminal || invalidated || preview.error}<Button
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
  :global(html:has(dialog.bulk-rerun-review[open])) {
    overflow: hidden;
  }
  :global(dialog.ds.modal.bulk-rerun-review) {
    width: min(48rem, calc(100vw - 2rem));
    max-width: calc(100vw - 2rem);
    max-height: calc(100dvh - 2rem);
    padding: 0;
    overflow: hidden;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
  }
  :global(.bulk-rerun-content) {
    display: flex;
    flex-direction: column;
    max-height: calc(100dvh - 2rem);
    min-height: 0;
    box-sizing: border-box;
  }
  :global(.bulk-rerun-body) {
    min-height: 0;
    overflow: auto;
    overflow-wrap: anywhere;
    overscroll-behavior: contain;
  }
  :global(.bulk-rerun-content .dialog-content-header),
  :global(.bulk-rerun-content .dialog-content-footer) {
    flex-shrink: 0;
    flex-wrap: wrap;
  }
  :global(.bulk-rerun-content .dialog-content-header) {
    justify-content: space-between;
    gap: var(--lp-dimension-spacing-inline-s);
  }
  h2 {
    font-size: 1.25rem;
    margin: 0;
  }
  .rerun-scope {
    margin-block-start: 1rem;
  }
  .matching-link-placeholder {
    visibility: hidden;
  }
  .exact-scope-note {
    margin-block-start: var(--lp-dimension-spacing-block-xs);
  }
  .option {
    display: flex;
    align-items: start;
    gap: var(--lp-dimension-spacing-inline-s);
    margin-block: var(--lp-dimension-spacing-block-m);
  }
  .priority {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    max-width: 15rem;
  }
  .priority :global(.priority-input) {
    flex: 1 1 0;
    min-width: 0;
  }
  .priority :global(.rerun-priority-help-trigger) {
    flex: 0 0 auto;
  }
  :global(.ds.popover.rerun-priority-help) {
    max-width: min(24rem, calc(100vw - 2rem));
    padding: 0.75rem;
    box-sizing: border-box;
    overflow-wrap: anywhere;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }
</style>
