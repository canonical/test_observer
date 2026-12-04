<!--
  SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
  SPDX-License-Identifier: Apache-2.0
-->
<script lang="ts">
  import { fetchApi } from "$lib/api/client";
  import { auditPath } from "$lib/utils/changelog";

  interface Props {
    artefactId: number;
    reviewId?: number;
    auditId: number;
  }
  let { artefactId, reviewId, auditId }: Props = $props();
  let loading = $state(false);
  let error = $state("");
  let pending: { tab: Window; controller: AbortController } | undefined;

  function cancelPending() {
    if (!pending) return;
    pending.controller.abort();
    pending.tab.close();
    pending = undefined;
    loading = false;
  }

  // Abandon any in-flight request when the audit entry changes or on destroy.
  $effect(() => {
    void [artefactId, reviewId, auditId];
    return () => {
      cancelPending();
      error = "";
    };
  });

  async function openJson() {
    error = "";
    let tab: Window | null;
    try {
      tab = window.open("", "_blank");
    } catch {
      error = "Could not open a new tab. Please allow pop-ups and try again.";
      return;
    }
    if (!tab) {
      error = "Could not open a new tab. Please allow pop-ups and try again.";
      return;
    }
    tab.opener = null;
    const controller = new AbortController();
    pending = { tab, controller };
    loading = true;
    let objectUrl: string | undefined;
    try {
      const response = await fetchApi(
        `/audit/${auditPath(artefactId, reviewId)}/${auditId}`,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;
      if (!response.ok) {
        error =
          response.status === 401 || response.status === 403
            ? "Could not open JSON: login or permission required."
            : "Could not load JSON. Please try again.";
        return;
      }
      const blob = await response.blob();
      if (controller.signal.aborted) return;
      if (tab.closed) {
        error = "The JSON tab was closed. Please try again.";
        return;
      }
      objectUrl = URL.createObjectURL(blob);
      tab.location.replace(objectUrl);
      const url = objectUrl;
      objectUrl = undefined;
      // Give the browser time to consume the URL before releasing it.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      if (!controller.signal.aborted)
        error = "Could not open JSON. Please try again.";
    } finally {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      if (pending?.controller === controller) {
        if (error) tab.close();
        pending = undefined;
        loading = false;
      }
    }
  }
</script>

<button
  type="button"
  aria-label={`Open JSON for audit entry ${auditId}`}
  disabled={loading}
  onclick={openJson}>JSON</button
>
{#if loading}<span role="status">Loading JSON…</span>{/if}
{#if error}<span role="alert">{error}</span>{/if}

<style>
  button {
    box-sizing: border-box;
    min-height: 2rem;
    padding: 0.25rem 0.625rem;
    border: 1px solid var(--lp-color-border-default, #ccc);
    border-radius: 0.25rem;
    color: var(--lp-color-text-default, #222);
    background: var(--lp-color-background-default, #fff);
    font: inherit;
    cursor: pointer;
  }
  button:focus-visible {
    outline: 2px solid var(--lp-color-brand-default, #06c);
    outline-offset: 1px;
  }
  button:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }
</style>
