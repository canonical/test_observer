<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script module lang="ts">
  export function dismissIssueReferenceHelp(dialog: HTMLDialogElement) {
    const help = dialog.querySelector<HTMLElement>(
      ".issue-reference-help:popover-open",
    );
    if (!help) return false;
    help.hidePopover();
    dialog
      .querySelector<HTMLButtonElement>(".issue-reference-help-trigger")
      ?.focus();
    return true;
  }
</script>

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
    onerror,
  }: {
    operation: IssueOperation;
    origin: string;
    base: string;
    allowed: () => Capability<true>;
    canCreateIssue?: () => boolean;
    onchoose: (choice: IssueChoice) => void;
    onerror: (message: string) => void;
  } = $props();
  const id = $props.id();
  let query = $state("");
  let options = $state<PickedIssue[]>([]);
  let status = $state("");
  let suggestionsFailed = $state(false);
  let resolving = $state(false);
  let retry = $state(0);
  const externalAllowed = $derived(
    operation === "detach" || canCreateIssue?.() === true,
  );
  const reference = $derived(parseIssueReference(query, origin, base));
  const referenceLike = $derived(
    /^(?:[a-z][\w+.-]*:\/\/|https?:|\/|#?\d+$)/i.test(query.trim()),
  );
  const externalBlocked = $derived(
    !externalAllowed && reference.ok && reference.value.kind === "external",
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
    suggestionsFailed = false;
    resolving = false;
    status = "";
    let progressTimer: ReturnType<typeof setTimeout> | undefined;
    const timer =
      permission.ok && text.length >= 2 && !/^https?:|^\//i.test(text)
        ? setTimeout(() => {
            progressTimer = setTimeout(() => {
              if (current()) status = "Loading suggestions…";
            }, 300);
            void suggestIssues(text, controller.signal).then(
              (items) => {
                clearTimeout(progressTimer);
                if (!current()) return;
                options = items;
                status = items.length ? "" : "No matching issues.";
              },
              (cause: unknown) => {
                clearTimeout(progressTimer);
                if (current())
                  void issueRequestError(cause).then((message) => {
                    if (current()) {
                      status = "";
                      suggestionsFailed = true;
                      onerror(message);
                    }
                  });
              },
            );
          }, 250)
        : undefined;
    return () => {
      clearTimeout(timer);
      clearTimeout(progressTimer);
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
    try {
      const issue = await resolveExistingIssue(frozen, controller.signal);
      if (!controller.signal.aborted && allowed().ok) {
        onchoose({ kind: "existing", issue });
      }
    } catch (cause) {
      const message = await issueRequestError(cause);
      if (!controller.signal.aborted && allowed().ok) onerror(message);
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
  <label for={id}>Issue</label>
  <TextInput
    {id}
    name="bulk-issue"
    type="search"
    bind:value={query}
    disabled={!allowed().ok || resolving}
    aria-describedby={`${id}-hint`}
  />
  <p id={`${id}-hint`}>
    {externalAllowed
      ? "Search for an issue or paste an issue link."
      : "Search for an existing issue or enter its Test Observer ID."}
  </p>
  <p class="suggestion-status" role="status">{status}</p>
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
          Use a Test Observer ID like <code>#42</code> or a link from this site
          like <code>{base}/issues/42</code>.
        </p>
        {#if externalAllowed}
          <p>
            {operation === "detach"
              ? "A tracker link must match an existing Test Observer issue:"
              : "You can also paste a tracker issue link:"}
          </p>
          <ul class="tracker-examples">
            <li>
              GitHub: <code>https://github.com/org/repo/issues/42</code>
            </li>
            <li>
              Jira: <code>https://warthogs.atlassian.net/browse/ABC-42</code>
            </li>
            <li>
              Launchpad: <code>https://bugs.launchpad.net/project/+bug/42</code>
            </li>
          </ul>
        {/if}
      </div>
    </Popover>
  </div>
  {#if externalBlocked}
    <p>
      Choose an existing issue instead. You can’t add issues from tracker links.
    </p>
  {:else if query && !reference.ok && referenceLike}
    <p>That issue reference isn’t valid. See the accepted formats.</p>
  {/if}
  {#if suggestionsFailed}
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
  .suggestion-status {
    min-block-size: 1.5em;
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
