/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// audit.js – Interaktivitaet fuer das Audit-Logbuch
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {

    // ── 1. Prune-Form Confirmation ──────────────────────────────────────────
    const pruneForm = document.getElementById("pruneForm");
    if (pruneForm) {
      pruneForm.addEventListener("submit", function (e) {
        const year = document.getElementById("prune-year").value;
        const monthSelect = document.getElementById("prune-month");
        const monthName = monthSelect.options[monthSelect.selectedIndex].text.trim();
        const hasMonth = !!monthSelect.value;

        const msg = hasMonth
          ? `[WARN] Alle Audit-Logs VOR ${monthName} ${year} unwiderruflich loeschen?\n\nDiese Aktion kann nicht rueckgaengig gemacht werden.`
          : `[WARN] Alle Audit-Logs vor dem Jahr ${year} unwiderruflich loeschen?\n\nDiese Aktion kann nicht rueckgaengig gemacht werden.`;

        if (!confirm(msg)) {
          e.preventDefault();
        }
      });
    }

    // ── 2. Timestamp Relative Formatting (locale-aware) ────────────────────
    const locale = document.documentElement.lang || navigator.language || "de-DE";
    document.querySelectorAll(".audit-date[data-ts]").forEach(function (el) {
      const raw = el.getAttribute("data-ts");
      if (!raw) return;
      try {
        const d = new Date(raw);
        const now = new Date();
        const diffMs = now - d;
        const diffMin = Math.floor(diffMs / 60000);
        const diffH = Math.floor(diffMs / 3600000);
        const diffD = Math.floor(diffMs / 86400000);

        let relative = "";
        if (diffMin < 1) relative = locale.startsWith("de") ? "gerade eben" : "just now";
        else if (diffMin < 60) relative = locale.startsWith("de") ? `vor ${diffMin} Min.` : `${diffMin}m ago`;
        else if (diffH < 24) relative = locale.startsWith("de") ? `vor ${diffH} Std.` : `${diffH}h ago`;
        else if (diffD < 7) {
          if (locale.startsWith("de")) relative = `vor ${diffD} Tag${diffD !== 1 ? "en" : ""}`;
          else relative = `${diffD}d ago`;
        } else {
          relative = d.toLocaleDateString(locale, { day: "2-digit", month: "short", year: "numeric" });
        }

        el.title = raw;
        el.textContent = raw.replace("T", " ").replace(/\.\d+Z?$/, "");

        const relSpan = document.createElement("span");
        relSpan.className = "block text-text-muted text-xs";
        relSpan.textContent = relative;
        el.parentNode.appendChild(relSpan);
      } catch (_) {}
    });

    // ── 3. Keyboard Shortcut: Ctrl/Cmd+Shift+F focuses action filter ───────
    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === "f" && e.shiftKey) {
        e.preventDefault();
        const filterAction = document.getElementById("filter-action");
        if (filterAction) filterAction.focus();
      }
    });

    // ── 4. Action Badge Summary Cards ──────────────────────────────────────
    const summaryContainer = document.getElementById("audit-action-summary");
    if (summaryContainer) {
      const rows = document.querySelectorAll(".audit-row");
      if (rows.length > 0) {
        const counts = {};
        rows.forEach(function (row) {
          const category = row.getAttribute("data-category") || "system";
          counts[category] = (counts[category] || 0) + 1;
        });

        const sorted = Object.entries(counts).sort((a, b) => b[1] - a[1]);
        sorted.forEach(function ([category, count]) {
          const card = document.createElement("a");
          card.href = `?category=${encodeURIComponent(category)}`;
          card.className = "rounded-lg border border-border bg-surface p-2 text-center hover:border-primary transition-colors flex flex-col justify-center";
          const countEl = document.createElement("div");
          countEl.className = "text-lg font-bold text-text";
          countEl.textContent = String(count);
          const categoryEl = document.createElement("div");
          categoryEl.className = "text-[10px] font-semibold uppercase tracking-wider text-text-muted mt-1 truncate";
          categoryEl.title = category;
          categoryEl.textContent = category;
          card.append(countEl, categoryEl);
          summaryContainer.appendChild(card);
        });

        summaryContainer.classList.remove("hidden");
      }
    }

    // ── 5. Click-to-expand Details (Spalte 6 = Details, 1-basiert) ────────
    document.querySelectorAll("#audit-tbody tr.audit-row").forEach(function (row) {
      // Spalte 6 (Details) — nicht Spalte 5 (Action)!
      const detailCell = row.querySelector("td:nth-child(6) span");
      if (!detailCell) return;
      const fullText = detailCell.getAttribute("title");
      if (!fullText || fullText.length <= 55) return;

      detailCell.style.cursor = "pointer";
      detailCell.classList.add("ring-hover");
      detailCell.title = locale.startsWith("de") ? "Klicken zum Anzeigen" : "Click to expand";

      detailCell.addEventListener("click", function () {
        if (detailCell.classList.contains("truncate")) {
          detailCell.classList.remove("truncate");
          detailCell.style.whiteSpace = "normal";
          detailCell.textContent = fullText;
          detailCell.title = locale.startsWith("de") ? "Klicken zum Einklappen" : "Click to collapse";
        } else {
          detailCell.classList.add("truncate");
          detailCell.style.whiteSpace = "";
          detailCell.textContent = fullText;
          detailCell.title = locale.startsWith("de") ? "Klicken zum Anzeigen" : "Click to expand";
        }
      });
    });

  });
})();
