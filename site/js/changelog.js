/* Native JS 2026 Markdown Changelog Parser & Filterable Viewer (Zero External CDNs) */
const CHANGELOG_URL = "https://raw.githubusercontent.com/ZeroDot1/LLMWikiNG/main/CHANGELOG.md";
const CACHE_KEY = "llmwiking_changelog_cache_v1";
const INITIAL_RENDER_LIMIT = 15;

function readCachedMarkdown() {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    return raw ? JSON.parse(raw)?.md || "" : "";
  } catch {
    return "";
  }
}

async function fetchFreshMarkdown() {
  const res = await fetch(CHANGELOG_URL, {
    cache: "no-cache",
    signal: AbortSignal.timeout?.(10000),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const md = await res.text();
  try {
    sessionStorage.setItem(CACHE_KEY, JSON.stringify({ ts: Date.now(), md }));
  } catch { /* ignore quota errors */ }
  return md;
}

function renderView(sections, container, showAll) {
  const list = showAll ? sections : sections.slice(0, INITIAL_RENDER_LIMIT);
  renderReleases(list, container);
  if (!showAll && sections.length > INITIAL_RENDER_LIMIT) {
    const moreBtn = document.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "w-full py-3 rounded-xl bg-card border border-amber/40 font-mono text-xs sm:text-sm text-white hover:bg-amber/15 transition-colors";
    moreBtn.textContent = `Show all ${sections.length} releases`;
    moreBtn.addEventListener("click", () => renderView(sections, container, true));
    container.appendChild(moreBtn);
  }
}

export async function initChangelog() {
  const container = document.getElementById("changelog-content");
  if (!container) return;

  let sections = [];
  const applyMarkdown = (md) => {
    sections = parseReleases(md);
    const searchInput = document.getElementById("changelog-search");
    const q = searchInput?.value.trim().toLowerCase() || "";
    const hasHash = Boolean(window.location.hash.replace(/^#/, ""));
    if (q) {
      const filtered = sections.filter((s) => s.title.toLowerCase().includes(q) || s.raw.toLowerCase().includes(q));
      renderView(filtered, container, true);
    } else {
      renderView(sections, container, hasHash);
    }
    scrollToHashTarget();
  };

  const cachedMd = readCachedMarkdown();
  if (cachedMd) applyMarkdown(cachedMd);

  try {
    const freshMd = await fetchFreshMarkdown();
    if (freshMd !== cachedMd) applyMarkdown(freshMd);
  } catch (err) {
    if (!cachedMd) container.textContent = "Failed to load CHANGELOG.md.";
    console.error("Changelog load error:", err);
  }

  const searchInput = document.getElementById("changelog-search");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      const q = searchInput.value.trim().toLowerCase();
      if (q) {
        const filtered = sections.filter((s) => s.title.toLowerCase().includes(q) || s.raw.toLowerCase().includes(q));
        renderView(filtered, container, true);
      } else {
        renderView(sections, container, false);
      }
    });
  }

  window.addEventListener("hashchange", () => {
    const id = window.location.hash.replace(/^#/, "");
    if (id && !document.getElementById(id) && sections.length) {
      renderView(sections, container, true);
    }
    scrollToHashTarget();
  });
}

function parseReleases(md) {
  const lines = md.split(/\r?\n/);
  const sections = [];
  let current = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line.startsWith("## ")) {
      if (current) sections.push(current);
      current = { title: line.slice(3), lines: [], raw: line };
    } else if (current) {
      current.lines.push(line);
      current.raw += `\n${line}`;
    }
  }
  if (current) sections.push(current);
  return sections;
}

function makeAnchorId(title) {
  const m = title.match(/\[([^\]]+)\]/);
  const raw = m ? m[1].trim() : title.trim();
  if (/^\d/.test(raw)) return `v${raw.toLowerCase().replace(/[^a-z0-9._-]+/g, "-")}`;
  return raw.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-|-$/g, "") || "release";
}

function scrollToHashTarget() {
  const id = window.location.hash.replace(/^#/, "");
  if (!id) return;
  const target = document.getElementById(id);
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "start" });
    const heading = target.querySelector("h2");
    if (heading && heading.textContent) {
      const label = heading.textContent.trim();
      document.title = `${label} — Changelog — LLMWikiNG`;
      const srStatus = document.getElementById("sr-status");
      if (srStatus) srStatus.textContent = label;
    }
  }
}

function renderReleases(sections, container) {
  container.replaceChildren();
  if (!sections.length) {
    const empty = document.createElement("p");
    empty.className = "font-mono text-sm text-white/90 p-6 bg-card rounded-xl border border-white/15";
    empty.textContent = "No matching release entries found.";
    container.appendChild(empty);
    return;
  }

  for (const sec of sections) {
    const anchorId = makeAnchorId(sec.title);
    const card = document.createElement("article");
    card.id = anchorId;
    card.className = "reveal-item is-visible bg-card p-5 sm:p-6 rounded-xl border border-turquoise-glow space-y-2 scroll-mt-20";

    const h2 = document.createElement("h2");
    h2.className = "font-mono text-base sm:text-lg font-bold text-amber border-b border-white/15 pb-2";
    const link = document.createElement("a");
    link.href = `#${anchorId}`;
    link.className = "inline-flex items-center gap-2 hover:text-turquoise transition-colors";
    link.textContent = `# ${sec.title}`;
    h2.appendChild(link);
    card.appendChild(h2);

    let list = null;
    for (const line of sec.lines) {
      if (!line) {
        list = null;
        continue;
      }
      if (line.startsWith("### ")) {
        list = null;
        const h3 = document.createElement("h3");
        h3.className = "font-mono text-xs sm:text-sm font-bold text-turquoise pt-2";
        h3.textContent = line.slice(4);
        card.appendChild(h3);
      } else if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!list) {
          list = document.createElement("ul");
          list.className = "list-disc pl-5 space-y-1 text-xs sm:text-sm text-white/90";
          card.appendChild(list);
        }
        const li = document.createElement("li");
        li.textContent = line.slice(2).replaceAll("`", "");
        list.appendChild(li);
      } else {
        list = null;
        const p = document.createElement("p");
        p.className = "text-xs sm:text-sm text-white/90 leading-relaxed";
        p.textContent = line.replaceAll("`", "");
        card.appendChild(p);
      }
    }
    container.appendChild(card);
  }
}
