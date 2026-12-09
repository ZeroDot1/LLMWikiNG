/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// ingest.js – tab switching for the ingest page (showLoading is global in app.js)
(function () {
  "use strict";

  function appendText(parent, tag, text, className) {
    var node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    parent.appendChild(node);
    return node;
  }

  function loadRelatedContext(button) {
    var panel = button.closest("[data-ingest-context]");
    var output = panel && panel.querySelector("[data-context-results]");
    if (!panel || !output) return;
    button.disabled = true;
    output.replaceChildren();
    appendText(output, "p", panel.dataset.loadingLabel, "text-sm text-text-secondary");
    var slugs = (panel.dataset.slugs || "").split(",").filter(Boolean);
    fetch(panel.dataset.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": window.CSRF_TOKEN || "" },
      body: JSON.stringify({ wiki: panel.dataset.wiki, slugs: slugs })
    }).then(function (response) {
      return response.json().then(function (body) {
        if (!response.ok) throw new Error(body.detail || "Context lookup failed");
        return body;
      });
    }).then(function (data) {
      output.replaceChildren();
      appendText(output, "p", panel.dataset.estimateLabel + ": " + data.used_tokens + " / " + data.max_tokens, "text-xs text-text-muted");
      if (data.pages && data.pages.length) {
        var list = document.createElement("ul");
        list.className = "list-disc space-y-1 pl-5 text-sm";
        data.pages.forEach(function (page) {
          var li = document.createElement("li");
          var link = document.createElement("a");
          link.href = page.url;
          link.textContent = page.title + " (" + page.wiki + "/" + page.slug + ")";
          link.className = "text-primary underline";
          li.appendChild(link);
          list.appendChild(li);
        });
        output.appendChild(list);
      } else {
        appendText(output, "p", panel.dataset.noMatchesLabel, "text-sm text-text-secondary");
      }
      appendText(output, "p", panel.dataset.warningLabel, "text-xs text-warning");
      var prompt = document.createElement("textarea");
      prompt.readOnly = true;
      prompt.rows = 10;
      prompt.value = data.related_prompt || "";
      prompt.className = "block w-full rounded-lg border border-border bg-bg-sunken p-3 font-mono text-xs";
      prompt.setAttribute("aria-label", "Agent consolidation prompt");
      output.appendChild(prompt);
      var copy = appendText(output, "button", panel.dataset.copyLabel, "rounded-lg border border-border bg-surface px-3 py-2 text-sm hover:bg-bg-sunken");
      copy.type = "button";
      copy.addEventListener("click", function () {
        navigator.clipboard.writeText(prompt.value).then(function () {
          copy.textContent = panel.dataset.copiedLabel;
          window.setTimeout(function () { copy.textContent = panel.dataset.copyLabel; }, 1400);
        });
      });
    }).catch(function (error) {
      output.replaceChildren();
      appendText(output, "p", error.message, "text-sm text-warning");
    }).finally(function () { button.disabled = false; });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-context-load]");
    if (button) loadRelatedContext(button);
  });

  window.switchTab = function (tabId, btn) {
    var panels = document.querySelectorAll(".tab-content");
    panels.forEach(function (el) { el.style.display = "none"; });
    var btns = document.querySelectorAll(".tab-btn");
    btns.forEach(function (el) {
      el.classList.remove("border-primary", "text-text");
      el.classList.add("border-transparent", "text-text-muted");
    });
    var target = document.getElementById(tabId);
    if (target) target.style.display = "block";
    if (btn) {
      btn.classList.add("border-primary", "text-text");
      btn.classList.remove("border-transparent", "text-text-muted");
    }
  };
})();
