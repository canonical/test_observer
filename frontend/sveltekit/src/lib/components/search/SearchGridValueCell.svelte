<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  let {
    count,
    noun,
    owner,
    onshow,
  }: {
    count: number;
    noun: string;
    owner: string;
    onshow: (trigger: HTMLButtonElement) => void;
  } = $props();
</script>

{#if count}
  <button
    type="button"
    aria-haspopup="dialog"
    data-search-value-owner={owner}
    onpointerdown={(event) => event.stopPropagation()}
    onkeydown={(event) => event.stopPropagation()}
    onclick={(event) => {
      event.stopPropagation();
      onshow(event.currentTarget);
    }}>{count} {noun}{count === 1 ? "" : "s"}</button
  >
{:else}
  —
{/if}

<style>
  button {
    padding: 0.125rem 0.25rem;
    border: 0;
    color: var(--lp-color-text-link, #06c);
    background: transparent;
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }

  button:focus-visible {
    outline: 2px solid var(--lp-color-border-focus, #06c);
    outline-offset: -2px;
  }
</style>
