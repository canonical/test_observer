<!--
  Copyright 2026 Canonical Ltd.

  This program is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License version 3, as
  published by the Free Software Foundation.
  This program is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.
  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <https://www.gnu.org/licenses/>.

  SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
  SPDX-License-Identifier: GPL-3.0-only
-->

<script lang="ts">
  import ErrorDialog from "./ErrorDialog.svelte";
  import { errorStore } from "$lib/stores/error.svelte";

  function handleOverlayKeydown(e: KeyboardEvent) {
    if (e.key === "Enter" || e.key === "Escape") {
      e.preventDefault();
      errorStore.clear();
    } else if (e.key === " " && e.target === e.currentTarget) {
      e.preventDefault();
      errorStore.clear();
    }
  }
</script>

{#if errorStore.hasError}
  <div
    class="overlay"
    role="button"
    tabindex="0"
    aria-label="Dismiss error"
    onclick={() => errorStore.clear()}
    onkeydown={handleOverlayKeydown}
  >
    <ErrorDialog
      open
      message={errorStore.message ?? ""}
      ondismiss={() => errorStore.clear()}
    />
  </div>
{/if}

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.4);
    display: grid;
    place-items: center;
    z-index: 1000;
  }

  .overlay :global(.error-dialog) {
    position: static;
    margin: 0;
    box-sizing: border-box;
  }
</style>
