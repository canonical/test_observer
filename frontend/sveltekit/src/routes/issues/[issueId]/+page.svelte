<!-- SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd. -->
<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script lang="ts">
  import type { PageProps } from "./$types";

  let { params }: PageProps = $props();
</script>

<div class="stub-page">
  <h1 class="page-title">Issue #{params.issueId}</h1>
  <p class="stub-notice">Coming soon — this page is under active development.</p>
</div>

<style>
  .stub-page {
    padding: 2rem 0;
  }
  .page-title {
    font-size: 1.75rem;
    font-weight: 500;
    margin: 0 0 1rem;
  }
  .stub-notice {
    color: var(--lp-color-text-muted);
    font-size: 1rem;
    margin: 0;
  }
</style>
