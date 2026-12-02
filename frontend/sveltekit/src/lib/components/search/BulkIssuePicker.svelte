<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import {
    Button,
    Popover,
    TextInput,
  } from "@canonical/svelte-ds-app-launchpad";
  import { HelpIcon } from "@canonical/svelte-icons";
  import { userStore } from "$lib/stores/user.svelte";
  import {
    issueRequestError,
    parseIssueReference,
    resolveExistingIssue,
    suggestIssues,
    type IssueChoice,
    type IssueOperation,
    type PickedIssue,
  } from "$lib/testResultsIssues";
  import type { Capability } from "$lib/testResultsBulk";
  let {
    operation,
    origin,
    base,
    allowed,
    canCreateIssue,
    onchoose,
  }: {
    operation: IssueOperation;
    origin: string;
    base: string;
    allowed: () => Capability<true>;
    /** Attachment-rule picker uses compact, permission-aware reference help. */
    canCreateIssue?: () => boolean;
    onchoose: (choice: IssueChoice) => void;
  } = $props();
  const id = $props.id();
  let query = $state("");
  let options = $state<PickedIssue[]>([]);
  let status = $state("");
  let error = $state("");
  let resolving = $state(false);
  let retry = $state(0);
  const compact = $derived(canCreateIssue !== undefined);
  const externalAllowed = $derived(
    canCreateIssue?.() ?? operation === "attach",
  );
  const reference = $derived(parseIssueReference(query, origin, base));
  const referenceLike = $derived(
    /^(?:[a-z][\w+.-]*:\/\/|https?:|\/|#?\d+$)/i.test(query.trim()),
  );
  const externalBlocked = $derived(
    compact &&
      !externalAllowed &&
      reference.ok &&
      reference.value.kind === "external",
  );
  $effect(() => {
    const text = query.trim();
    const scope = userStore.sessionVersion;
    const permission = allowed();
    void retry;
    const controller = new AbortController();
    const current = () =>
      !controller.signal.aborted &&
      scope === userStore.sessionVersion &&
      allowed().ok;
    options = [];
    error = "";
    resolving = false;
    status =
      !compact && text.length < 2
        ? "Type at least 2 characters for suggestions, or enter an issue ID/link."
        : "";
    const timer =
      permission.ok && text.length >= 2 && !/^https?:|^\//i.test(text)
        ? setTimeout(() => {
            status = "Loading suggestions…";
            void suggestIssues(text, controller.signal).then(
              (items) => {
                if (!current()) return;
                options = items;
                status = compact
                  ? items.length
                    ? ""
                    : "No matching issues."
                  : items.length
                    ? "Choose one existing issue (up to 10 suggestions)."
                    : "No suggestions. Enter an internal ID or supported issue URL.";
              },
              (cause: unknown) => {
                if (current())
                  void issueRequestError(cause).then((message) => {
                    if (current()) error = message;
                  });
              },
            );
          }, 250)
        : undefined;
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  });
  let resolveController: AbortController | undefined;
  $effect(() => {
    void query;
    void userStore.sessionVersion;
    return () => resolveController?.abort();
  });
  function choose(item: PickedIssue) {
    if (!allowed().ok) return;
    onchoose({
      kind: "existing",
      issue: item,
    });
  }
  async function useReference() {
    if (resolving || !reference.ok || externalBlocked || !allowed().ok) return;
    const frozen = reference.value;
    if (operation === "attach" && frozen.kind === "external") {
      onchoose({ kind: "external", url: frozen.url });
      return;
    }
    const controller = new AbortController();
    resolveController = controller;
    resolving = true;
    error = "";
    try {
      const issue = await resolveExistingIssue(frozen, controller.signal);
      if (!controller.signal.aborted && allowed().ok) {
        onchoose({ kind: "existing", issue });
      }
    } catch (cause) {
      const message = await issueRequestError(cause);
      if (!controller.signal.aborted) error = message;
    } finally {
      if (!controller.signal.aborted) resolving = false;
    }
  }
  function keyboard(event: KeyboardEvent) {
    if (event.key === "Enter" && event.target === document.getElementById(id))
      event.preventDefault();
    if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
    const root = document.getElementById(`${id}-picker`);
    const targets = [
      document.getElementById(id),
      ...Array.from(
        root?.querySelectorAll<HTMLButtonElement>(".issue-options button") ??
          [],
      ),
    ];
    const index = targets.indexOf(document.activeElement as HTMLElement);
    if (index < 0) return;
    event.preventDefault();
    targets[
      Math.max(
        0,
        Math.min(
          targets.length - 1,
          index + (event.key === "ArrowDown" ? 1 : -1),
        ),
      )
    ]?.focus();
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div id={`${id}-picker`} onkeydown={keyboard}>
  <label for={id}>{compact ? "Issue" : "Find issue or enter ID / URL"}</label>
  <TextInput
    {id}
    name="bulk-issue"
    type="search"
    bind:value={query}
    disabled={!allowed().ok || resolving}
    aria-describedby={`${id}-hint`}
  />
  <p id={`${id}-hint`}>
    {#if compact}
      {externalAllowed
        ? "Search for an issue or paste an issue link."
        : "Search for an existing issue or enter its Test Observer ID."}
    {:else}
      Select one existing issue. Internal links must belong to this site. {operation ===
      "attach"
        ? "A supported tracker URL can create or find an issue only when you submit; this needs change_issue permission."
        : "External URLs must resolve to one exact existing issue. Detach never creates issues."}
    {/if}
  </p>
  <p role="status">{status}</p>
  <ul class="issue-options" aria-label="Issue suggestions">
    {#each options as item (item.id)}<li>
        <Button
          type="button"
          density="dense"
          onclick={() => choose(item)}
          disabled={!allowed().ok}>{item.label}</Button
        >
      </li>{/each}
  </ul>
  <div class="reference-actions">
    <Button
      type="button"
      density="dense"
      disabled={!reference.ok || externalBlocked || !allowed().ok || resolving}
      onclick={useReference}
      >{resolving ? "Resolving issue…" : "Use issue reference"}</Button
    >
    {#if compact}
      <Popover
        class="issue-reference-help"
        positionTryFallbacks="flip-block, flip-inline, flip-inline flip-block"
      >
        {#snippet trigger(props, expanded)}
          <Button
            {...props}
            class="issue-reference-help-trigger"
            type="button"
            density="dense"
            aria-label="Accepted issue references"
            aria-expanded={expanded}
            aria-describedby={expanded ? `${id}-formats` : undefined}
            >{#snippet iconLeft()}<HelpIcon />{/snippet}</Button
          >
        {/snippet}
        <div id={`${id}-formats`}>
          <p>
            Use a Test Observer ID like <code>#42</code> or a link from this
            site like <code>{base}/issues/42</code>.
          </p>
          {#if externalAllowed}
            <p>You can also paste a tracker issue link:</p>
            <ul class="tracker-examples">
              <li>
                GitHub: <code>https://github.com/org/repo/issues/42</code>
              </li>
              <li>
                Jira: <code>https://warthogs.atlassian.net/browse/ABC-42</code>
              </li>
              <li>
                Launchpad: <code
                  >https://bugs.launchpad.net/project/+bug/42</code
                >
              </li>
            </ul>
          {/if}
        </div>
      </Popover>
    {/if}
  </div>
  {#if compact && externalBlocked}
    <p>
      Choose an existing issue instead. You can’t add issues from tracker links.
    </p>
  {:else if query && !reference.ok && (!compact || referenceLike)}
    <p>
      {compact
        ? "That issue reference isn’t valid. See the accepted formats."
        : reference.reason}
    </p>
  {/if}
  {#if error}<p role="alert">{error}</p>
    <Button type="button" density="dense" onclick={() => retry++}
      >Retry suggestions</Button
    >{/if}
</div>

<style>
  label {
    display: block;
    margin-bottom: 0.5rem;
  }
  p {
    font-size: 0.875rem;
  }
  :global(.bulk-issue-review .text-input) {
    width: 100%;
    box-sizing: border-box;
  }
  ul {
    list-style: none;
    padding: 0;
    overflow-wrap: anywhere;
  }
  li {
    margin: 0.4rem 0;
  }
  .issue-options :global(button) {
    width: 100%;
    justify-content: flex-start;
    white-space: normal;
    text-align: left;
    overflow-wrap: anywhere;
  }
  .reference-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }
  :global(.ds.popover.issue-reference-help) {
    max-width: min(27rem, calc(100vw - 2rem));
    padding: 0.75rem;
    box-sizing: border-box;
    overflow-wrap: anywhere;
    color: var(--lp-color-text-default);
    background: var(--lp-color-background-default);
    border: 1px solid var(--lp-color-border-default);
    border-radius: 0.25rem;
    box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
  }
  .tracker-examples {
    list-style: disc;
    padding-inline-start: 1.25rem;
    font-size: 0.875rem;
  }
</style>
