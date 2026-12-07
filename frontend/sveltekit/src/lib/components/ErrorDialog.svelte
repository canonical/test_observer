<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script lang="ts">
  import { Button } from "@canonical/svelte-ds-app-launchpad";

  let {
    message,
    ondismiss,
    ref = $bindable(),
    open = false,
    oncancel,
    onkeydown,
  }: {
    message: string;
    ondismiss: () => void;
    ref?: HTMLDialogElement;
    open?: boolean;
    oncancel?: (event: Event) => void;
    onkeydown?: (event: KeyboardEvent) => void;
  } = $props();
  const id = $props.id();
</script>

<dialog
  bind:this={ref}
  class="error-dialog"
  {open}
  role="alertdialog"
  aria-modal="true"
  aria-labelledby={`${id}-title`}
  aria-describedby={`${id}-message`}
  onclick={(event) => event.stopPropagation()}
  {oncancel}
  {onkeydown}
>
  <h2 id={`${id}-title`}>Error</h2>
  <p id={`${id}-message`}>{message}</p>
  <footer>
    <Button severity="negative" type="button" onclick={ondismiss}
      >Dismiss</Button
    >
  </footer>
</dialog>

<style>
  .error-dialog {
    background: var(--lp-color-background-default);
    color: var(--lp-color-text-default);
    border: none;
    border-radius: 8px;
    padding: 24px;
    max-width: 480px;
    width: 90%;
    box-shadow: 0 8px 32px rgb(0 0 0 / 20%);
  }

  .error-dialog h2 {
    margin: 0 0 12px;
    color: var(--lp-color-negative);
  }

  .error-dialog footer {
    display: flex;
    justify-content: flex-end;
    margin-block-start: 1rem;
  }

  .error-dialog:modal {
    position: fixed;
    inset: 0;
    margin: auto;
    box-sizing: border-box;
    width: calc(100% - 2rem);
    block-size: fit-content;
    max-block-size: calc(100dvh - 2rem);
    overflow: auto;
  }

  .error-dialog::backdrop {
    background: rgb(0 0 0 / 40%);
  }
</style>
