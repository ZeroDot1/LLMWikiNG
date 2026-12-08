/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// update.js – "Check for update" helper shared by update.html and settings.html
(function () {
  "use strict";

  function checkUpdate() {
    var BASE = window.BASE_PATH || "";
    var btn = document.getElementById("checkUpdateBtn");
    var result = document.getElementById("checkResult");
    if (!btn || !result) return;

    var cfg = result.dataset;
    btn.disabled = true;
    btn.textContent = btn.dataset.checking || "…";
    result.classList.remove("hidden");
    result.replaceChildren(makeTextElement("p", "text-text-muted text-sm", cfg.checkingText || ""));

    var tokenInput = document.getElementById("github_token_input");
    var token = tokenInput ? tokenInput.value.trim() : "";
    var checkUrl = BASE + "/admin/update/check";
    var csrfMeta = document.querySelector('meta[name="csrf-token"]');

    fetch(checkUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfMeta ? csrfMeta.content : ""
      },
      body: JSON.stringify({ github_token: token })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data.success) {
          showMessage(result, "rounded-lg border border-warning/40 bg-warning-subtle p-3 text-sm", cfg.errorPrefix || "", data.error || "");
          return;
        }
        if (data.up_to_date) {
          showVersionStatus(result, "rounded-lg border border-success/40 bg-success-subtle p-4 text-sm", "text-success", cfg.upToDate || "", cfg, data);
        } else {
          var box = showVersionStatus(result, "rounded-lg border border-warning/40 bg-warning-subtle p-4 text-sm", "text-warning", cfg.updateAvailable || "", cfg, data);
          var link = document.createElement("a");
          link.href = BASE + "/settings?tab=update";
          link.className = "rounded-lg bg-success px-3 py-1.5 text-white no-underline";
          link.textContent = cfg.runButton || "";
          box.appendChild(document.createElement("br"));
          box.appendChild(document.createElement("br"));
          box.appendChild(link);
        }
      })
      .catch(function (err) {
        showMessage(result, "rounded-lg border border-warning/40 bg-warning-subtle p-3 text-sm", cfg.errorPrefix || "", err && err.message ? err.message : "");
      })
      .finally(function () {
        btn.disabled = false;
        btn.textContent = btn.dataset.label || cfg.checkButton || "Check for Update";
      });
  }

  function makeTextElement(tag, className, value) {
    var element = document.createElement(tag);
    element.className = className;
    element.textContent = String(value);
    return element;
  }

  function showMessage(result, className, heading, message) {
    var box = document.createElement("div");
    box.className = className;
    var strong = makeTextElement("strong", "", heading);
    box.appendChild(strong);
    box.appendChild(document.createTextNode(" " + String(message)));
    result.replaceChildren(box);
  }

  function showVersionStatus(result, boxClass, headingClass, heading, cfg, data) {
    var box = document.createElement("div");
    box.className = boxClass;
    box.appendChild(makeTextElement("strong", headingClass, heading));
    box.appendChild(document.createElement("br"));

    var versions = document.createElement("span");
    versions.className = "text-text-secondary";
    versions.appendChild(document.createTextNode((cfg.localLabel || "") + " "));
    versions.appendChild(makeTextElement("strong", "", data.local_version || ""));
    versions.appendChild(document.createTextNode(" " + (data.up_to_date ? "–" : "→") + " " + (cfg.githubLabel || "") + " "));
    versions.appendChild(makeTextElement("strong", "", data.github_version || ""));
    box.appendChild(versions);

    result.replaceChildren(box);
    return box;
  }

  window.checkUpdate = checkUpdate;
})();
