<!--
  SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
  SPDX-License-Identifier: Apache-2.0
-->
<script lang="ts">
  import type { ArtefactStatus } from "$lib/types";
  import type { DecisionAuthorResponse } from "$lib/types/openapi";

  let {
    status,
    author,
  }: {
    status: ArtefactStatus;
    author: DecisionAuthorResponse | null | undefined;
  } = $props();
</script>

{#if status === "APPROVED" || status === "MARKED_AS_FAILED"}
  <span class="decision-author">
    {#if author === undefined}
      Loading author…
    {:else if author?.name}
      by {author.name}{author.kind === "application"
        ? " (application)"
        : author.kind === "automation"
          ? " (automation)"
          : ""}
    {:else}
      Author unavailable
    {/if}
  </span>
{/if}

<style>
  .decision-author {
    font-size: 0.875rem;
    color: var(--lp-color-text-muted);
  }
</style>
