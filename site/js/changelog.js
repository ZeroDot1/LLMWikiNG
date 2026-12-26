/* Native JS 2025 Markdown Changelog Parser & Viewer (Zero External CDNs) */
export async function initChangelog() {
  const container = document.getElementById("changelog-content");
  if (!container) return;

  try {
    const res = await fetch("CHANGELOG.md?v=3.3.1.8", { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const md = await res.text();
    renderMarkdown(md, container);
  } catch (err) {
    container.textContent = "Failed to load CHANGELOG.md.";
    console.error("Changelog load error:", err);
  }
}

function renderMarkdown(md, container) {
  container.replaceChildren();
  const lines = md.split(/\r?\n/);
  let currentList = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      currentList = null;
      continue;
    }

    if (line.startsWith("### ")) {
      currentList = null;
      const h4 = document.createElement("h4");
      h4.className = "font-mono text-sm font-bold text-turquoise mt-4 mb-1";
      h4.textContent = line.slice(4);
      container.appendChild(h4);
    } else if (line.startsWith("## ")) {
      currentList = null;
      const h3 = document.createElement("h3");
      h3.className = "font-mono text-base font-bold text-amber mt-6 mb-2 border-b border-white/15 pb-1";
      h3.textContent = line.slice(3);
      container.appendChild(h3);
    } else if (line.startsWith("# ")) {
      currentList = null;
      const h2 = document.createElement("h2");
      h2.className = "font-mono text-lg font-bold text-white mb-3";
      h2.textContent = line.slice(2);
      container.appendChild(h2);
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      if (!currentList) {
        currentList = document.createElement("ul");
        currentList.className = "list-disc pl-5 space-y-1 text-xs sm:text-sm text-white/90";
        container.appendChild(currentList);
      }
      const li = document.createElement("li");
      li.textContent = line.slice(2).replaceAll("`", "");
      currentList.appendChild(li);
    } else {
      currentList = null;
      const p = document.createElement("p");
      p.className = "text-xs sm:text-sm text-white/90 leading-relaxed";
      p.textContent = line.replaceAll("`", "");
      container.appendChild(p);
    }
  }
}
