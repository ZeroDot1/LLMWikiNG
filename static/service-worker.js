/* LLMWikiNG public-shell service worker.
 * Dynamic and authenticated HTML, API, MCP, search, and settings responses are
 * never stored. Only same-origin static assets and the generic offline page
 * enter Cache Storage.
 */
const CACHE_PREFIX = "llmwiking-public-shell-";
const CACHE_NAME = `${CACHE_PREFIX}__APP_VERSION__`;

function assetUrl(path) {
  return new URL(path, self.registration.scope).href;
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      cache.addAll([
        assetUrl("static/offline.html"),
        assetUrl("static/css/tailwind-build.css"),
        assetUrl("static/css/tags.css"),
        assetUrl("static/js/app.js"),
        assetUrl("static/js/navigation.js"),
        assetUrl("static/js/pwa.js"),
        assetUrl("static/images/pwa-icon-192.png"),
        assetUrl("static/images/pwa-icon-512.png"),
      ]),
    ),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key)),
      ),
    ),
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Never cache any dynamic navigation document. On network failure, serve a
  // generic offline page that contains no user, wiki, or session data.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const offline = await caches.match(assetUrl("static/offline.html"));
        return offline || new Response("Offline", {
          status: 503,
          headers: { "Content-Type": "text/plain; charset=utf-8" },
        });
      }),
    );
    return;
  }

  const staticRoot = new URL("static/", self.registration.scope).pathname;
  if (!url.pathname.startsWith(staticRoot)) return;

  event.respondWith(
    caches.open(CACHE_NAME).then(async (cache) => {
      const cached = await cache.match(request);
      if (cached) return cached;
      return fetch(request).then((response) => {
        const cacheControl = response.headers.get("Cache-Control") || "";
        if (response.ok && !/\bno-store\b/i.test(cacheControl)) {
          cache.put(request, response.clone()).catch(() => {});
        }
        return response;
      });
    }),
  );
});
