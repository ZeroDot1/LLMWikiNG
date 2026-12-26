/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// search.js – Interaktivität auf der Suchseite (Keyboard-Navigation, Shortcuts, Tag-Autocomplete)
(function () {
  "use strict";

  // Matrix-Volltextsuche (SQLite-Shards) – asynchrone Suche über die REST-API.
  // Die Standard-Suche wird serverseitig gerendert; dieser Helfer ermöglicht
  // zusätzliche clientseitige Matrix-Suchen (z. B. Live-Nachschlagen).
  window.performMatrixSearch = async function (query, wiki) {
    const base = window.BASE_PATH || "/LLMWikiNG";
    const wikis = (wiki && wiki !== "all") ? wiki : "all";
    const searchTimeEl = document.getElementById("search-time");
    try {
      const url = base + "/api/v1/matrix/search?q=" + encodeURIComponent(query) +
        "&wikis=" + encodeURIComponent(wikis) + "&limit=30";
      const res = await fetch(url, { signal: AbortSignal.timeout?.(12000) });
      if (!res.ok) return null;
      const data = await res.json();
      if (searchTimeEl) {
        searchTimeEl.classList.remove("hidden");
        const n = (data.results || []).length;
        const ms = data.search_time_ms || 0;
        const shards = data.shards_queried || 0;
        const intent = data.magma_intent ? (" · MAGMA: " + data.magma_intent) : "";
        searchTimeEl.textContent = n + " Ergebnisse in " + ms + "ms (" + shards + " Shards)" + intent;
      }
      return data;
    } catch (e) {
      return null;
    }
  };

  function appendText(parent, tag, value, className) {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    parent.appendChild(node);
    return node;
  }

  async function loadBoundedContext(button) {
    const section = button.closest("[data-search-context]");
    const output = section && section.querySelector("[data-context-pack-output]");
    if (!section || !output) return;
    button.disabled = true;
    output.replaceChildren();
    output.classList.remove("hidden");
    appendText(output, "p", section.dataset.loadingLabel, "text-sm text-text-secondary");
    try {
      const response = await fetch(section.dataset.endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": window.CSRF_TOKEN || ""
        },
        body: JSON.stringify({ query: section.dataset.query }),
        signal: AbortSignal.timeout?.(12000)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || section.dataset.errorLabel);
      output.replaceChildren();
      appendText(output, "p", section.dataset.budgetLabel + ": " + data.used_tokens + " / " + data.max_tokens,
        "mb-2 text-xs text-text-muted");
      if (data.pages && data.pages.length) {
        var list = document.createElement("ul");
        list.className = "mb-3 list-disc space-y-1 pl-5 text-sm";
        data.pages.forEach(function (page) {
          var item = document.createElement("li");
          var link = document.createElement("a");
          link.href = page.url;
          link.textContent = page.title + " (" + page.wiki + "/" + page.slug + ")";
          link.className = "text-primary underline";
          item.appendChild(link);
          list.appendChild(item);
        });
        output.appendChild(list);
      } else {
        appendText(output, "p", section.dataset.emptyLabel, "mb-3 text-sm text-text-secondary");
      }
      var context = document.createElement("pre");
      context.className = "max-h-[32rem] overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-bg-sunken p-3 text-xs text-text";
      context.textContent = data.context_markdown || "";
      output.appendChild(context);
    } catch (error) {
      output.replaceChildren();
      appendText(output, "p", section.dataset.errorLabel + ": " + error.message, "text-sm text-warning");
    } finally {
      button.disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.querySelector(".search-input");
    const resultItems = document.querySelectorAll(".search-result-item");
    const autocompleteBox = document.getElementById("search-autocomplete");

    document.addEventListener("click", function (event) {
      var button = event.target.closest("[data-context-pack-load]");
      if (button) loadBoundedContext(button);
    });

    // Auto-Fokus auf das Eingabefeld, falls leer
    if (searchInput && !searchInput.value) {
      searchInput.focus();
    }

    // Tag-Autocomplete
    let autocompleteTimer = null;
    let autocompleteFocus = -1;

    if (searchInput && autocompleteBox) {
      const autocompleteUrl = searchInput.dataset.autocomplete || "";

      searchInput.addEventListener("input", function () {
        clearTimeout(autocompleteTimer);
        const val = this.value.trim();

        // Nur nach "#" oder "tag:" suchen
        const tagTrigger = val.match(/(?:^|\s)(?:tag:|#)(\w*)$/);
        if (!tagTrigger) {
          autocompleteBox.classList.add("hidden");
          autocompleteBox.innerHTML = "";
          return;
        }

        const partial = tagTrigger[1];
        if (partial.length < 1) {
          autocompleteBox.classList.add("hidden");
          autocompleteBox.innerHTML = "";
          return;
        }

        autocompleteTimer = setTimeout(function () {
          fetch(autocompleteUrl + "?q=" + encodeURIComponent(partial))
            .then(function (r) { return r.json(); })
            .then(function (data) {
              if (!data.tags || data.tags.length === 0) {
                autocompleteBox.classList.add("hidden");
                return;
              }
              autocompleteFocus = -1;
              autocompleteBox.replaceChildren();
              data.tags.forEach(function (t, idx) {
                var item = document.createElement("div");
                item.className = "px-3 py-2 cursor-pointer hover:bg-primary-subtle/20 text-sm border-b border-border last:border-b-0";
                item.dataset.index = idx;
                var tag = document.createElement("span");
                tag.className = "text-primary font-mono";
                tag.textContent = "#" + String(t.tag || "");
                var count = document.createElement("span");
                count.className = "text-text-muted text-xs";
                count.textContent = " (" + String(Number(t.count) || 0) + ")";
                item.append(tag, count);
                autocompleteBox.appendChild(item);
              });
              autocompleteBox.classList.remove("hidden");

              // Klick auf Autocomplete-Eintrag
              autocompleteBox.querySelectorAll("[data-index]").forEach(function (el) {
                el.addEventListener("click", function () {
                  var tag = this.querySelector(".font-mono").textContent.replace("#", "");
                  insertTag(tag);
                });
              });
            })
            .catch(function () {
              autocompleteBox.classList.add("hidden");
            });
        }, 200);
      });

      function insertTag(tag) {
        var val = searchInput.value;
        // Ersetze das letzte #partiell oder tag:partial durch tag:tag
        val = val.replace(/(?:^|\s)(?:tag:|#)\w*$/, function (match) {
          if (match.endsWith(":") || match.endsWith("#")) {
            return match + tag;
          }
          return match.replace(/[\w-]+$/, tag);
        });
        searchInput.value = val + " ";
        autocompleteBox.classList.add("hidden");
        autocompleteBox.innerHTML = "";
        searchInput.focus();
      }

      // Tastaturnavigation im Autocomplete
      searchInput.addEventListener("keydown", function (e) {
        var items = autocompleteBox.querySelectorAll("[data-index]");
        if (items.length === 0) return;

        if (e.key === "ArrowDown") {
          e.preventDefault();
          autocompleteFocus++;
          if (autocompleteFocus >= items.length) autocompleteFocus = 0;
          updateAutocompleteFocus(items);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          autocompleteFocus--;
          if (autocompleteFocus < 0) autocompleteFocus = items.length - 1;
          updateAutocompleteFocus(items);
        } else if (e.key === "Enter" && autocompleteFocus > -1) {
          e.preventDefault();
          items[autocompleteFocus].click();
        } else if (e.key === "Escape") {
          autocompleteBox.classList.add("hidden");
          autocompleteFocus = -1;
        }
      });

      function updateAutocompleteFocus(items) {
        items.forEach(function (el, idx) {
          if (idx === autocompleteFocus) {
            el.classList.add("bg-primary-subtle/20");
          } else {
            el.classList.remove("bg-primary-subtle/20");
          }
        });
      }
    }

    // Zusätzlicher Shortcut: "/" Taste fokussiert die Suche (falls kein Textfeld aktiv ist)
    document.addEventListener("keydown", function (e) {
      const active = document.activeElement;
      const isInput = active.tagName === "INPUT" || active.tagName === "TEXTAREA" || active.isContentEditable;
      if (e.key === "/" && !isInput) {
        e.preventDefault();
        if (searchInput) {
          searchInput.focus();
          searchInput.select();
        }
      }
    });

    // Pfeiltasten-Navigation durch Suchergebnisse (nur wenn Autocomplete nicht aktiv)
    let currentFocus = -1;

    document.addEventListener("keydown", function (e) {
      if (!resultItems || resultItems.length === 0) return;
      if (!autocompleteBox.classList.contains("hidden")) return;

      if (e.key === "ArrowDown") {
        e.preventDefault();
        currentFocus++;
        updateFocus(resultItems);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        currentFocus--;
        updateFocus(resultItems);
      } else if (e.key === "Enter" && currentFocus > -1) {
        const activeLink = resultItems[currentFocus].querySelector("a");
        if (activeLink) {
          e.preventDefault();
          activeLink.click();
        }
      }
    });

    function updateFocus(items) {
      removeFocus(items);
      if (currentFocus >= items.length) currentFocus = 0;
      if (currentFocus < 0) currentFocus = items.length - 1;

      const item = items[currentFocus];
      item.classList.add("border-primary", "bg-primary-subtle/10");
      item.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    function removeFocus(items) {
      items.forEach(function (item) {
        item.classList.remove("border-primary", "bg-primary-subtle/10");
      });
    }

    // Click outside closes autocomplete
    document.addEventListener("click", function (e) {
      if (autocompleteBox && !autocompleteBox.contains(e.target) && e.target !== searchInput) {
        autocompleteBox.classList.add("hidden");
      }
    });
  });
})();
