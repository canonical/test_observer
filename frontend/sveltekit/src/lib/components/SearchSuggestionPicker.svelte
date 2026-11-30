<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import { SvelteURLSearchParams } from "svelte/reactivity";
  import { Button, TextInput } from "@canonical/svelte-ds-app-launchpad";
  import { silentApi } from "$lib/api/client";

  type LookupField =
    | "artefacts"
    | "environments"
    | "test_plans"
    | "test_cases"
    | "issues"
    | "reviewer_ids";
  interface Suggestion {
    value: string;
    label: string;
  }
  let {
    field,
    families = [],
    onselect,
    selection,
  }: {
    field: LookupField;
    families?: string[];
    onselect: (values: string[]) => void;
    selection?: { values: string[]; onremove: (value: string) => void };
  } = $props();
  const id = $props.id();
  let query = $state("");
  let suggestions = $state<Suggestion[]>([]);
  let status = $state<"idle" | "loading" | "ready" | "error">("idle");
  let retry = $state(0);
  let generation = 0;
  let picker: HTMLDivElement;
  let suggestionList = $state<HTMLUListElement>();
  const options = $derived(
    selection
      ? suggestions.filter(({ value }) => !selection.values.includes(value))
      : suggestions,
  );
  const isId = $derived(field === "issues" || field === "reviewer_ids");
  const useExactValueHint = $derived(
    field === "artefacts" || field === "test_cases",
  );
  const invalidIdQuery = $derived(
    isId &&
      query.trim() !== "" &&
      query.split(",").some((part) => {
        const value = part.trim();
        const idValue = Number(value);
        return (
          !/^[1-9]\d*$/.test(value) ||
          !Number.isSafeInteger(idValue) ||
          idValue > 2_147_483_647
        );
      }),
  );
  const helper = $derived(
    status === "error"
      ? "Suggestions unavailable. You can still add an exact entry."
      : status === "loading"
        ? "Loading suggestions…"
        : status === "ready" && query.trim().length >= 2 && options.length === 0
          ? selection
            ? "No unselected matches."
            : "No suggestions found; exact entry is still available."
          : selection && status === "ready" && options.length
            ? "Select a suggestion (up to 50 results)."
            : null,
  );

  $effect(() => {
    const text = query.trim();
    const familyValues = [...new Set(families)].sort();
    void retry;
    const current = ++generation;
    const controller = new AbortController();
    suggestions = [];
    status = text.length < 2 ? "idle" : "loading";
    if (text.length < 2) return () => controller.abort();

    const timer = setTimeout(() => {
      void loadSuggestions(text, familyValues, controller.signal).then(
        (items) => {
          if (controller.signal.aborted || current !== generation) return;
          suggestions = items;
          status = "ready";
        },
        () => {
          if (controller.signal.aborted || current !== generation) return;
          suggestions = [];
          status = "error";
        },
      );
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  });

  async function loadSuggestions(
    text: string,
    familyValues: string[],
    signal: AbortSignal,
  ): Promise<Suggestion[]> {
    const endpoint: { path: string; key: string; limit: number } =
      field === "artefacts"
        ? { path: "artefacts/search", key: "artefacts", limit: 50 }
        : field === "environments"
          ? { path: "environments", key: "environments", limit: 50 }
          : field === "test_plans"
            ? { path: "test-plans", key: "test_plans", limit: 50 }
            : field === "test_cases"
              ? { path: "test-cases", key: "test_cases", limit: 50 }
              : field === "issues"
                ? { path: "issues", key: "issues", limit: 10 }
                : { path: "users", key: "users", limit: 10 };
    const { path, key, limit } = endpoint;
    const params = new SvelteURLSearchParams({ q: text, limit: String(limit) });
    if (!isId)
      for (const family of familyValues) params.append("families", family);
    const result = await silentApi<unknown>(`${path}?${params}`, { signal });
    if (!result || typeof result !== "object" || Array.isArray(result))
      return [];
    const values = (result as Record<string, unknown>)[key];
    if (!Array.isArray(values)) return [];
    const items: Suggestion[] = [];
    for (const raw of values.slice(0, limit)) {
      if (isId) {
        if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
        const detail = raw as Record<string, unknown>;
        const value = detail.id;
        if (
          typeof value !== "number" ||
          !Number.isSafeInteger(value) ||
          value <= 0 ||
          value > 2_147_483_647
        )
          continue;
        const idValue = String(value);
        let label = `#${idValue}`;
        if (field === "reviewer_ids") {
          // Names/handles are useful, but never render user email addresses.
          const name =
            typeof detail.name === "string" ? detail.name.trim() : "";
          const handle =
            typeof detail.launchpad_handle === "string"
              ? detail.launchpad_handle.trim()
              : "";
          if (name || handle)
            label += ` ${[name, handle ? `@${handle}` : ""].filter(Boolean).join(" ")}`;
        } else {
          const project = [detail.project, detail.key]
            .filter((part) => typeof part === "string" && part)
            .join("/");
          const title = typeof detail.title === "string" ? detail.title : "";
          if (project || title)
            label += ` ${[project, title].filter(Boolean).join(" — ")}`;
        }
        items.push({ value: idValue, label });
      } else {
        const value =
          field === "test_cases" &&
          raw &&
          typeof raw === "object" &&
          !Array.isArray(raw)
            ? (raw as Record<string, unknown>).test_case
            : raw;
        if (typeof value === "string") items.push({ value, label: value });
      }
    }
    return [...new Map(items.map((item) => [item.value, item])).values()];
  }

  function selectExact(value: string) {
    if (isId) {
      if (
        !/^[1-9]\d*$/.test(value) ||
        !Number.isSafeInteger(Number(value)) ||
        Number(value) > 2_147_483_647
      )
        return;
    } else if (value.trim() === "") return;
    onselect([value]);
    query = "";
    if (selection) lookupInput()?.focus();
  }

  function lookupInput() {
    return picker.querySelector<HTMLInputElement>('input[type="search"]');
  }

  function clearInput() {
    query = "";
    lookupInput()?.focus();
  }

  function navigateSuggestions(event: KeyboardEvent) {
    if (!selection || (event.key !== "ArrowDown" && event.key !== "ArrowUp"))
      return;
    const buttons =
      suggestionList?.querySelectorAll<HTMLButtonElement>("button");
    if (!buttons?.length) return;
    const targets = [lookupInput(), ...buttons];
    const index = targets.findIndex((target) => target === event.currentTarget);
    if (index < 0) return;
    event.preventDefault();
    const next = index + (event.key === "ArrowDown" ? 1 : -1);
    targets[Math.max(0, Math.min(next, targets.length - 1))]?.focus();
  }

  function addExact() {
    if (!query.trim()) return;
    if (isId) {
      const ids = query.split(",").map((value) => value.trim());
      if (
        ids.some(
          (value) =>
            !/^[1-9]\d*$/.test(value) ||
            !Number.isSafeInteger(Number(value)) ||
            Number(value) > 2_147_483_647,
        )
      )
        return;
      onselect([...new Set(ids)]);
      query = "";
      return;
    }
    selectExact(query);
  }
</script>

<div class="suggestion-picker" data-suggestion-field={field} bind:this={picker}>
  <label for={id}
    >Find {field === "reviewer_ids"
      ? "reviewers"
      : field === "issues"
        ? "issues"
        : field.replaceAll("_", " ")}</label
  >
  <TextInput
    {id}
    density="dense"
    name={selection ? field : undefined}
    type="search"
    autocomplete="off"
    aria-describedby={selection ? `${id}-hint` : undefined}
    bind:value={query}
    onkeydown={(event) => {
      if (event.key === "Enter") event.preventDefault();
      else navigateSuggestions(event);
    }}
  />
  {#if selection}
    <p id={`${id}-hint`} class="hint">
      Type at least 2 characters for suggestions.
    </p>
  {/if}
  {#if helper}
    <p class="hint" role="status">{helper}</p>
  {/if}
  {#if status === "error"}
    <Button type="button" density="dense" onclick={() => retry++}
      >Retry suggestions</Button
    >
  {/if}
  {#if options.length}
    <ul
      bind:this={suggestionList}
      aria-label={`${field.replaceAll("_", " ")} suggestions`}
    >
      {#each options as item (item.value)}
        <li>
          <Button
            class="lookup-option"
            type="button"
            density="dense"
            onclick={() => selectExact(item.value)}
            onkeydown={navigateSuggestions}>{item.label}</Button
          >
        </li>
      {/each}
    </ul>
  {/if}
  <div class="lookup-actions">
    <Button
      type="button"
      density="dense"
      onclick={addExact}
      disabled={!query.trim()}
    >
      {isId
        ? "Add exact ID"
        : useExactValueHint
          ? "Add exact value (if not shown)"
          : "Add exact value"}
    </Button>
    {#if selection && query}
      <Button type="button" density="dense" onclick={clearInput}
        >Clear input</Button
      >
    {/if}
  </div>
  {#if selection && query}
    <p class="hint">
      Choose a suggestion or add an exact value.{#if !useExactValueHint}
        Only added values are used in Search.{/if}
    </p>
  {/if}
  {#if selection}
    {#if selection.values.length}
      <ul class="selected-values" aria-label={`Selected ${field}`}>
        {#each selection.values as value (value)}
          <li>
            <span>{value}</span>
            <Button
              type="button"
              density="dense"
              class="lookup-remove"
              aria-label={`Remove selected ${value}`}
              onclick={() => {
                selection?.onremove(value);
                lookupInput()?.focus();
              }}>Remove</Button
            >
          </li>
        {/each}
      </ul>
    {:else}
      <p class="hint">No selected values.</p>
    {/if}
  {/if}
  {#if invalidIdQuery}
    <p class="hint" role="alert">
      Use positive supported integer IDs; comma-separated IDs are allowed.
    </p>
  {/if}
</div>

<style>
  .suggestion-picker {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    justify-items: start;
    min-width: 0;
    gap: 0.25rem;
  }
  label {
    font-size: 0.8125rem;
  }
  .suggestion-picker :global(.text-input) {
    width: min(100%, 17.5rem);
  }
  .lookup-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }
  ul {
    width: 100%;
    max-height: 10rem;
    overflow: auto;
    margin: 0.25rem 0;
    padding: 0;
    list-style: none;
  }
  li {
    margin: 0.25rem 0;
  }
  li :global(.lookup-option) {
    max-width: 100%;
    text-align: left;
  }
  li :global(.lookup-option .button-content) {
    min-width: 0;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .selected-values li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }
  .selected-values span {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .selected-values :global(.lookup-remove) {
    flex-shrink: 0;
  }
  .hint {
    margin: 0.25rem 0;
    color: var(--lp-color-text-muted, #666);
    font-size: 0.8rem;
  }
</style>
