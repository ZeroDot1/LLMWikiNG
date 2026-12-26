/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// editor.js – live markdown preview + form sync, save via /edit/save
(function () {
  "use strict";

  const BASE_PATH = window.BASE_PATH || "";
  let currentMode = "wysiwyg";
  let previewTimer = null;
  let previewController = null;

  function getCsrfFallback() {
    return null;
  }

  function postPreview(content, callback) {
    if (previewController) previewController.abort();
    previewController = new AbortController();
    fetch(BASE_PATH + "/edit/preview", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "content=" + encodeURIComponent(content),
      signal: previewController.signal,
    })
      .then((r) => r.text())
      .then(callback)
      .catch(() => {});
  }

  function htmlToMarkdown(html) {
    let md = html;
    // The Markdown renderer adds these accessibility/permalink anchors to
    // headings. They are presentation-only and must not be saved as content.
    md = md.replace(/<a[^>]+href="# [^"]*"[^>]*>¶<\/a>/gi, "");
    md = md.replace(/<a[^>]+href="#[^"]*"[^>]*>¶<\/a>/gi, "");
    md = md.replace(/<blockquote[^>]*>([\s\S]*?)<\/blockquote>/gi, function (m, c) {
      return "\n" + c.trim().split(/<br\s*\/?>|\n/gi).map(function (l) { return "> " + l.replace(/<[^>]+>/g, "").trim(); }).join("\n") + "\n\n";
    });
    md = md.replace(/<h1[^>]*>(.*?)<\/h1>/gi, "# $1\n\n");
    md = md.replace(/<h2[^>]*>(.*?)<\/h2>/gi, "## $1\n\n");
    md = md.replace(/<h3[^>]*>(.*?)<\/h3>/gi, "### $1\n\n");
    md = md.replace(/<strong[^>]*>(.*?)<\/strong>/gi, "**$1**");
    md = md.replace(/<b[^>]*>(.*?)<\/b>/gi, "**$1**");
    md = md.replace(/<em[^>]*>(.*?)<\/em>/gi, "*$1*");
    md = md.replace(/<i[^>]*>(.*?)<\/i>/gi, "*$1*");
    md = md.replace(/<(strike|s|del)[^>]*>(.*?)<\/\1>/gi, "~~$2~~");
    md = md.replace(/<code[^>]*>(.*?)<\/code>/gi, "`$1`");
    md = md.replace(/<a[^>]+href="([^"]+)"[^>]*>(.*?)<\/a>/gi, "[$2]($1)");
    md = md.replace(/<img[^>]+src="([^"]+)"[^>]*alt="([^"]*)"[^>]*>/gi, "![$2]($1)");
    md = md.replace(/<img[^>]+src="([^"]+)"[^>]*>/gi, "![]($1)");
    md = md.replace(/<hr[^>]*>/gi, "\n---\n\n");
    md = md.replace(/<li[^>]*>(.*?)<\/li>/gi, "* $1\n");
    md = md.replace(/<ul[^>]*>/gi, "");
    md = md.replace(/<\/ul>/gi, "\n");
    md = md.replace(/<ol[^>]*>/gi, "");
    md = md.replace(/<\/ol>/gi, "\n");
    md = md.replace(/<p[^>]*>(.*?)<\/p>/gi, "$1\n\n");
    md = md.replace(/<br\s*\/?>/gi, "\n");
    md = md.replace(/<[^>]+>/g, "");
    const txt = document.createElement("textarea");
    txt.innerHTML = md;
    return txt.value.trim();
  }

  function execCmd(command, arg) {
    document.execCommand(command, false, arg);
    const el = document.getElementById("editor-wysiwyg");
    if (el) el.focus();
  }

  function wrapFrontmatter(body) {
    const today = new Date().toISOString().split("T")[0];
    return "---\ntype: Concept\ntitle: \"Neue Seite\"\ndescription: \"Beschreibung\"\nresource: \"\"\ntags: []\ntimestamp: " + today + "T00:00:00Z\n---\n\n" + body;
  }

  function switchTab(mode) {
    if (mode === currentMode) return;
    const tabW = document.getElementById("tab-wysiwyg");
    const tabM = document.getElementById("tab-markdown");
    const wrapW = document.getElementById("wysiwyg-editor-wrapper");
    const wrapM = document.getElementById("markdown-editor-wrapper");
    const toolbar = document.getElementById("editor-toolbar");
    const edW = document.getElementById("editor-wysiwyg");
    const edM = document.getElementById("editor-markdown");

    if (mode === "markdown") {
      const mdContent = htmlToMarkdown(edW.innerHTML);
      if (!edM.value.trim() && mdContent) {
        edM.value = wrapFrontmatter(mdContent);
      } else if (mdContent) {
        const fm = edM.value.match(/^---.*?---\s*/s);
        edM.value = (fm ? fm[0] : "") + mdContent;
      }
      wrapW.style.display = "none";
      if (toolbar) toolbar.style.display = "none";
      wrapM.style.display = "block";
      tabW.classList.remove("active");
      tabM.classList.add("active");
      currentMode = "markdown";
    } else {
      const content = edM.value;
      wrapM.style.display = "none";
      wrapW.style.display = "block";
      if (toolbar) toolbar.style.display = "flex";
      postPreview(content, function (html) { edW.innerHTML = html; });
      tabM.classList.remove("active");
      tabW.classList.add("active");
      currentMode = "wysiwyg";
    }
  }

  function initEditor() {
    const form = document.getElementById("editor-form");
    if (!form) return;

    const edW = document.getElementById("editor-wysiwyg");
    const edM = document.getElementById("editor-markdown");

    // Live preview while typing markdown
    if (edM) {
      edM.addEventListener("input", function () {
        clearTimeout(previewTimer);
        const val = edM.value;
        previewTimer = setTimeout(function () {
          if (currentMode === "markdown") {
            const prev = document.getElementById("preview");
            postPreview(val, function (html) { if (prev) prev.innerHTML = html; });
          }
        }, 400);
      });
    }

    // Submit: sync WYSIWYG -> markdown & send via window.savePage for 409 conflict handling
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      const filenameInput = form.querySelector("[name=filename]");
      const folderInput = form.querySelector("[name=folder]");
      const wikiInput = form.querySelector("[name=wiki]");
      const clientHashInput = form.querySelector("[name=client_hash]");
      const selectedWiki = new URLSearchParams(window.location.search).get("wiki");
      const filename = filenameInput ? filenameInput.value.replace(/\\/g, "/") : "";
      const baseFilename = filename.split("/").pop().toLowerCase();
      const isSystemPage = (folderInput ? folderInput.value : "wiki") === "wiki"
        && ["index", "index.md", "log", "log.md", "ingestlater", "ingestlater.md"].includes(baseFilename);

      if (currentMode === "wysiwyg") {
        const mdContent = htmlToMarkdown(edW.innerHTML);
        const fm = edM.value.match(/^---.*?---\s*/s);
        edM.value = (fm ? fm[0] : (isSystemPage ? "" : wrapFrontmatter(""))) + mdContent;
      }
      const sourcesInput = form.querySelector("[name=sources]");
      const sourcesJsonInput = form.querySelector("[name=sources_json]");

      const payload = {
        filename: filenameInput ? filenameInput.value : "",
        folder: folderInput ? folderInput.value : "wiki",
        // A query-string fallback keeps saves scoped correctly if a cached
        // editor form predates the hidden wiki field.
        wiki: (wikiInput && wikiInput.value) || selectedWiki || "",
        content: edM.value,
        client_hash: clientHashInput ? clientHashInput.value : null,
      };

      // Do not turn a no-op save into a source-metadata rewrite. The compact
      // textarea cannot represent OKF credibility signals or producer fields.
      // When it is edited, the server merges omitted fields by resource.
      if (sourcesJsonInput && sourcesJsonInput.value !== sourcesJsonInput.defaultValue) {
        try {
          const parsedSources = JSON.parse(sourcesJsonInput.value);
          if (!Array.isArray(parsedSources) || parsedSources.some(function (item) {
            return !item || typeof item !== "object" || Array.isArray(item);
          })) {
            throw new Error("Sources must be a JSON array of objects.");
          }
          payload.sources = parsedSources;
        } catch (err) {
          alert("Invalid source metadata JSON: " + err.message);
          return;
        }
      } else if (sourcesInput && sourcesInput.value !== sourcesInput.defaultValue) {
        payload.sources = sourcesInput.value;
      }
      window.savePage(payload);
    });


    // Initial render of existing content into WYSIWYG
    if (edM && edM.value.trim()) {
      postPreview(edM.value, function (html) { edW.innerHTML = html; });
    }

    window.switchTab = switchTab;
    window.execCmd = execCmd;
    window.insertLink = function () {
      const url = prompt("URL eingeben:");
      if (url) execCmd("createLink", url);
    };
    window.insertImage = function () {
      const url = prompt("Bild-URL eingeben:");
      if (url) execCmd("insertImage", url);
    };
    window.insertInlineCode = function () {
      const sel = window.getSelection();
      if (!sel || !sel.rangeCount) return;
      const range = sel.getRangeAt(0);
      const code = document.createElement("code");
      if (!sel.isCollapsed) { code.textContent = sel.toString(); range.deleteContents(); range.insertNode(code); }
      else { code.textContent = "code"; range.insertNode(code); }
      edW.focus();
    };
  }

  // Conflict-Dialog: 409 beim Speichern abfangen
  const saveUrl = BASE_PATH + "/edit/save";
  const origSave = window.savePage || null;
  window.savePage = async function (payload) {
    try {
      const res = await fetch(saveUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout?.(15000),
      });
      if (res.status === 409) {
        const data = await res.json();
        const overwrite = confirm(
          "The page was modified in the meantime.\n\n" +
          "OK = overwrite anyway\nCancel = reload and discard changes"
        );
        if (overwrite) {
          payload.force = true;
          return window.savePage(payload);
        }
        location.reload();
        return;
      }
      if (!res.ok) {
        alert("Save failed: HTTP " + res.status);
        return;
      }
      const result = await res.json();
      if (result.redirect) {
        window.location.href = result.redirect;
      }
    } catch (err) {
      alert("Network error while saving: " + err.message);
    }
  };

  document.addEventListener("DOMContentLoaded", initEditor);
})();
