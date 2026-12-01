<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script module lang="ts">
  export interface SearchGridValues {
    heading: string;
    noun: string;
    items: { label: string; detail?: string }[];
    metadata: boolean;
  }
</script>

<script lang="ts">
  import { Button, Modal } from "@canonical/svelte-ds-app-launchpad";

  let {
    values,
    onclose,
  }: {
    values: SearchGridValues | null;
    onclose: () => void;
  } = $props();
  const id = $props.id();
  let open = $derived(values !== null);
</script>

<Modal
  class="search-grid-value-dialog"
  aria-labelledby={`${id}-heading`}
  bind:open
  onclose={(event) => {
    if (!event.currentTarget.open) onclose();
  }}
>
  {#snippet children(commandfor, close)}
    <Modal.Content class="search-value-content">
      <Modal.Content.Header>
        <h2 id={`${id}-heading`}>{values?.heading ?? "Values"}</h2>
        <Modal.Content.Header.CloseButton
          {commandfor}
          command="close"
          aria-label="Close values"
        />
      </Modal.Content.Header>
      <Modal.Content.Body
        class="search-value-body"
        role="region"
        aria-label="Values"
        tabindex={0}
      >
        {#if values}
          {#if values.metadata}
            <table aria-labelledby={`${id}-heading`}>
              <thead
                ><tr><th scope="col">Category</th><th scope="col">Value</th></tr
                ></thead
              >
              <tbody>
                {#each values.items as { label, detail }, index (index)}
                  <tr><th scope="row">{label}</th><td>{detail}</td></tr>
                {/each}
              </tbody>
            </table>
          {:else}
            <ul>
              {#each values.items as { label, detail }, index (index)}
                <li>
                  <strong>{label}</strong>{#if detail}
                    <span>{detail}</span>{/if}
                </li>
              {/each}
            </ul>
          {/if}
        {/if}
      </Modal.Content.Body>
      <Modal.Content.Footer>
        {#if values}
          <span
            >{values.items.length}
            {values.noun}{values.items.length === 1 ? "" : "s"}</span
          >
        {/if}
        <Button type="button" density="dense" onclick={close}>Close</Button>
      </Modal.Content.Footer>
    </Modal.Content>
  {/snippet}
</Modal>

<style>
  :global(html:has(dialog.search-grid-value-dialog[open])) {
    overflow: hidden;
  }

  :global(dialog.ds.modal.search-grid-value-dialog) {
    width: min(900px, calc(100vw - 2rem));
    max-width: calc(100vw - 2rem);
    max-height: calc(100dvh - 2rem);
    padding: 0;
    overflow: hidden;
  }

  :global(.search-grid-value-dialog .search-value-content) {
    box-sizing: border-box;
    max-height: calc(100dvh - 2rem);
    min-height: 0;
  }

  :global(.search-grid-value-dialog .dialog-content-header),
  :global(.search-grid-value-dialog .dialog-content-footer) {
    flex-shrink: 0;
  }

  :global(.search-grid-value-dialog .search-value-body) {
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
    overflow-wrap: anywhere;
  }

  h2 {
    margin: 0;
  }

  ul {
    margin: 0;
    padding-inline-start: 1.25rem;
  }

  li + li {
    margin-top: 0.5rem;
  }

  table {
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
  }

  th,
  td {
    padding: 0.5rem;
    border-bottom: 1px solid var(--lp-color-border-low-contrast, #ccc);
    text-align: start;
    vertical-align: top;
    white-space: pre-wrap;
  }

  th:first-child {
    width: 35%;
  }
</style>
