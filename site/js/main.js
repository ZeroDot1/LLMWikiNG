/* ES2025/2026 Async Application Bootstrapper */
import { initI18n } from "./i18n.js?v=3.3.2.1-2";
import { initGraphCanvas } from "./graph-canvas.js?v=3.3.2.1-2";
import { initAnimations } from "./animations.js?v=3.3.2.1-2";
import { initChangelog } from "./changelog.js?v=3.3.2.1-2";
import { initPrefetch } from "./prefetch.js?v=3.3.2.1-2";

async function bootstrap() {
  const run = Promise.try ? Promise.try.bind(Promise) : (fn) => Promise.resolve().then(fn);
  await run(() => Promise.allSettled([
    initI18n(),
    initGraphCanvas(),
    initAnimations(),
    initChangelog(),
    initPrefetch()
  ]));
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => {
    bootstrap();
  });
} else {
  bootstrap();
}
