<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script lang="ts">
  import { onMount, tick } from "svelte";
  import ErrorDialog from "./ErrorDialog.svelte";

  let {
    message,
    ondismiss,
    fallbackFocus,
  }: {
    message: string;
    ondismiss: () => void;
    fallbackFocus?: () => HTMLElement | undefined;
  } = $props();

  let dialog = $state<HTMLDialogElement>();
  let previousFocus: HTMLElement | undefined;

  onMount(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement && active !== document.body)
      previousFocus = active;
    dialog?.showModal();
  });

  async function dismiss() {
    dialog?.close();
    ondismiss();
    await tick();
    if (previousFocus?.isConnected && !previousFocus.matches(":disabled")) {
      previousFocus.focus({ preventScroll: true });
      if (document.activeElement === previousFocus) return;
    }
    fallbackFocus?.()?.focus({ preventScroll: true });
  }
</script>

<ErrorDialog
  bind:ref={dialog}
  {message}
  ondismiss={dismiss}
  oncancel={(event) => {
    event.preventDefault();
    void dismiss();
  }}
  onkeydown={(event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    // Holding Escape must not also dismiss the dialog beneath this one.
    if (!event.repeat) void dismiss();
  }}
/>
