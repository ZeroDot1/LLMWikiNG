// LLMWikiNG – Copyright (C) 2026 ZeroDot1 | AGPL-3.0-or-later | SPDX-License-Identifier: AGPL-3.0-or-later
(function () {
  "use strict";

  window.renderMatrixRamCacheStats = function (stats) {
    var target = document.getElementById("matrix-ram-cache-usage");
    if (!target) return;
    var bytes = Math.max(0, Number(stats.estimated_bytes) || 0);
    var entries = (Number(stats.search_cache_entries) || 0) +
      (Number(stats.shard_path_cache_entries) || 0) +
      (Number(stats.bloom_entries) || 0) +
      (Number(stats.bitmap_entries) || 0);
    var size = bytes < 1024 * 1024
      ? Math.round(bytes / 1024) + " KiB"
      : (bytes / (1024 * 1024)).toFixed(1) + " MiB";
    target.textContent = size + " · " + entries;
  };

  window.renderMatrixBloomBackfill = function (stats) {
    var target = document.getElementById("matrix-bloom-backfill");
    if (!target) return;
    var state = String(stats.state || "idle");
    var done = Number(stats.done) || 0;
    var total = Number(stats.total) || 0;
    target.textContent = (state === "running" || state === "scanning")
      ? state + " · " + done + "/" + total + " · " + (Number(stats.built) || 0)
      : state + " · " + (Number(stats.built) || 0) + " · " + (Number(stats.failed) || 0);
  };
})();
