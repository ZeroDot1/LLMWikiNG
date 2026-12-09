/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0-or-later.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// Poll a bounded background snapshot. Never reload while the worker is still running.
(function () {
  "use strict";

  const notice = document.querySelector("[data-snapshot-refresh]");
  if (!notice) return;

  const message = notice.querySelector("[data-refresh-message]");
  const retryLink = notice.querySelector("[data-refresh-retry]");
  const initialChecked = Number(notice.dataset.initialChecked);
  const initialExists = Number.isFinite(initialChecked) && notice.dataset.initialChecked !== "";
  const startedAt = Date.now();
  let attempts = 0;
  let failures = 0;
  let stopped = false;
  let inFlight = false;
  let timer = 0;

  function finishWithMessage(text) {
    stopped = true;
    notice.dataset.refreshState = "error";
    window.clearTimeout(timer);
    if (message) message.textContent = text;
    if (retryLink) {
      retryLink.hidden = false;
      retryLink.classList.remove("hidden");
    }
  }

  function schedule() {
    if (stopped) return;
    const delay = document.hidden ? 10000 : Math.min(8000, 1500 + attempts * 400);
    timer = window.setTimeout(poll, delay);
  }

  async function poll() {
    if (stopped || document.hidden || inFlight) return;
    if (Date.now() - startedAt > 120000) {
      finishWithMessage(notice.dataset.timeoutMessage || notice.dataset.errorMessage || "Refresh timed out.");
      return;
    }
    attempts += 1;

    inFlight = true;
    try {
      const response = await fetch(notice.dataset.refreshUrl, {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error("Refresh status request failed");
      const state = await response.json();
      failures = 0;

      if (state.refresh_error) {
        finishWithMessage(notice.dataset.errorMessage || "Refresh failed.");
        return;
      }

      const lastChecked = Number(state.last_checked);
      const hasNewSnapshot = Number.isFinite(lastChecked) &&
        (!initialExists || lastChecked > initialChecked);
      if (state.ready && !state.refreshing && hasNewSnapshot) {
        stopped = true;
        window.clearTimeout(timer);
        window.location.reload();
        return;
      }
      schedule();
    } catch (_) {
      failures += 1;
      if (failures >= 3) {
        finishWithMessage(notice.dataset.errorMessage || "Refresh failed.");
        return;
      }
      schedule();
    } finally {
      inFlight = false;
    }
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden || stopped) return;
    window.clearTimeout(timer);
    if (!inFlight) timer = window.setTimeout(poll, 150);
  });

  timer = window.setTimeout(poll, 1200);
})();
