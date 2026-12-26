/* CSP-safe hover, focus, touch, and idle prefetching for static site pages */
const SIBLING_PAGES = ["index.html", "features.html", "interfaces.html", "changelog.html"];
const prefetched = new Set();

function canPrefetch() {
  const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
  return !(conn && conn.saveData);
}

function enqueuePrefetch(href) {
  if (!href || !canPrefetch()) return;
  let url;
  try {
    url = new URL(href, window.location.href);
  } catch {
    return;
  }
  if (url.origin !== window.location.origin) return;
  if (url.pathname === window.location.pathname && !url.search) return;
  const key = url.pathname + url.search;
  if (prefetched.has(key)) return;
  prefetched.add(key);

  const link = document.createElement("link");
  link.rel = "prefetch";
  link.href = url.href;
  link.as = "document";
  document.head.appendChild(link);
}

export async function initPrefetch() {
  if (!canPrefetch()) return;

  const onInteract = (e) => {
    const anchor = e.target?.closest?.("a[href]");
    if (!anchor) return;
    const href = anchor.getAttribute("href");
    if (!href || href.startsWith("#") || anchor.target === "_blank") return;
    enqueuePrefetch(href);
  };

  document.addEventListener("pointerenter", onInteract, { capture: true, passive: true });
  document.addEventListener("focusin", onInteract, { capture: true, passive: true });
  document.addEventListener("touchstart", onInteract, { capture: true, passive: true });

  const scheduleIdle = window.requestIdleCallback || ((cb) => setTimeout(cb, 1200));
  scheduleIdle(() => {
    const current = window.location.pathname.split("/").pop() || "index.html";
    for (const page of SIBLING_PAGES) {
      if (page !== current) enqueuePrefetch(page);
    }
  });
}
