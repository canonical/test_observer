<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script lang="ts">
  import ErrorModal from "$lib/components/ErrorModal.svelte";

  let {
    message,
    blocker,
    ondismiss,
    fallbackFocus,
  }: {
    message: string;
    blocker: string;
    ondismiss: () => void;
    fallbackFocus: () => HTMLElement | undefined;
  } = $props();

  let dismissedBlocker = $state("");
  $effect(() => {
    // A dismissed blocker still prevents submission. Only announce it again
    // if the blocking condition clears or changes and then comes back.
    void blocker;
    dismissedBlocker = "";
  });
  const detail = $derived(
    message || (blocker !== dismissedBlocker ? blocker : ""),
  );
</script>

{#if detail}
  <ErrorModal
    message={detail}
    {fallbackFocus}
    ondismiss={() => {
      dismissedBlocker = blocker;
      ondismiss();
    }}
  />
{/if}
