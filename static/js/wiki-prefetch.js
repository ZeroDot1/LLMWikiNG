/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */

export function eligibleHtmlUrl(href, currentHref, basePath) {
  const current = new URL(currentHref);
  const target = new URL(href, current);
  if (target.origin !== current.origin || target.hash) return null;
  if (target.href === current.href) return null;
  const prefix = `${basePath.replace(/\/$/, "")}/`;
  if (!target.pathname.startsWith(prefix)) return null;
  const path = target.pathname.slice(prefix.length);
  if (/^(?:api\/|static\/|mcp(?:\/|$)|matrix\/|service-worker\.js$)/.test(path)) return null;
  if (/(?:\/delete|\/assets|\/download)(?:\/|$)/.test(target.pathname)) return null;
  if (/^wiki\/.*\/export(?:\/|$)/.test(path)) return null;
  if (target.searchParams.get("download") === "1") return null;
  if (/^(?:logout|lang\/|pending\/(?:ingest|delete|ingest-all)|admin\/(?:sync|clear-log))/.test(path)) return null;
  return target.href;
}

export function eligibleWikiSwap(href, currentHref, basePath) {
  const eligible = eligibleHtmlUrl(href, currentHref, basePath);
  if (!eligible) return false;
  const current = new URL(currentHref);
  const target = new URL(eligible);
  const prefix = `${basePath.replace(/\/$/, "")}/wiki/`;
  if (!current.pathname.startsWith(prefix) || !target.pathname.startsWith(prefix)) return false;
  const currentWiki = current.pathname.slice(prefix.length).split("/")[0];
  const targetWiki = target.pathname.slice(prefix.length).split("/")[0];
  return Boolean(currentWiki && currentWiki !== "all" && targetWiki === currentWiki);
}

if (typeof document !== "undefined") {
  const cache = new Map();
  const maxEntries = 3;
  const ttlMs = 10000;
  let hoverTimer;
  let navigationInProgress = false;
  const speculationSupported = typeof HTMLScriptElement !== "undefined" && HTMLScriptElement.supports?.("speculationrules");
  const speculativeRules = [];

  function candidate(link) {
    if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return null;
    return eligibleHtmlUrl(link.href, location.href, window.BASE_PATH || "");
  }

  function prefetch(url) {
    const canSwap = eligibleWikiSwap(url, location.href, window.BASE_PATH || "") && document.querySelector(".wiki-article");
    if (!canSwap && speculationSupported) {
      if (speculativeRules.some((entry) => entry.url === url)) return;
      const rule = document.createElement("script");
      rule.type = "speculationrules";
      rule.textContent = JSON.stringify({ prefetch: [{ source: "list", urls: [url] }] });
      document.head.appendChild(rule);
      speculativeRules.push({ url, rule });
      if (speculativeRules.length > 3) speculativeRules.shift().rule.remove();
      return;
    }
    const now = Date.now();
    const existing = cache.get(url);
    if (existing && now - existing.at < ttlMs) return existing.promise;
    if (cache.size >= maxEntries) cache.delete(cache.keys().next().value);
    const promise = fetch(url, { credentials: "same-origin", cache: "no-store" })
      .then(async (response) => {
        if (!response.ok || response.url !== url || !response.headers.get("content-type")?.includes("text/html")) return null;
        const html = await response.text();
        if (html.length > 2_000_000) return null;
        const parsed = new DOMParser().parseFromString(html, "text/html");
        if (!parsed.querySelector("main#main-content")) return null;
        return parsed;
      })
      .catch(() => null);
    cache.set(url, { at: now, promise });
    return promise;
  }

  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch" || navigator.connection?.saveData) return;
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    const url = candidate(link);
    if (!url || (event.relatedTarget instanceof Node && link.contains(event.relatedTarget))) return;
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => { prefetch(url); }, 90);
  });
  document.addEventListener("pointerout", () => { clearTimeout(hoverTimer); });

  document.addEventListener("click", async (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || navigationInProgress) return;
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    const url = candidate(link);
    const cached = url && eligibleWikiSwap(url, location.href, window.BASE_PATH || "") && cache.get(url);
    if (!cached || Date.now() - cached.at >= ttlMs) return;
    event.preventDefault();
    navigationInProgress = true;
    const parsed = await cached.promise;
    if (!parsed || !parsed.querySelector(".wiki-article") || !document.querySelector(".wiki-article")) {
      location.assign(url);
      return;
    }
    const nextMain = document.importNode(parsed.querySelector("main#main-content"), true);
    document.querySelector("main#main-content").replaceWith(nextMain);
    document.title = parsed.title;
    history.pushState({ wikiPrefetch: true }, "", url);
    window.scrollTo(0, 0);
    document.body.classList.remove("is-navigating");
    cache.clear();
    navigationInProgress = false;
  });

  window.addEventListener("popstate", () => { location.reload(); });
  window.addEventListener("pagehide", () => { cache.clear(); speculativeRules.forEach((entry) => entry.rule.remove()); });
}
