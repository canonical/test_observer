// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

/** Freeze the review for one attempt. A successful attempt can return work
 * (closing, refreshing, restoring focus) to run after the freeze is released.
 * The callback owns its error message and any persistent submission blocker. */
export function bulkReviewSubmission(onbusy: (busy: boolean) => void) {
  let busy = $state(false);
  return {
    get busy() {
      return busy;
    },
    async run(
      attempt: () => Promise<undefined | (() => void | Promise<void>)>,
    ) {
      if (busy) return;
      busy = true;
      let complete;
      try {
        onbusy(true);
        complete = await attempt();
      } finally {
        busy = false;
        onbusy(false);
      }
      await complete?.();
    },
  };
}
