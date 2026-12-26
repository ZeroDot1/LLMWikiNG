/* ES2025/2026 Async Application Bootstrapper */
import { initI18n } from "./i18n.js?v=3.3.1.9-5";
import { initGraphCanvas } from "./graph-canvas.js?v=3.3.1.9-5";
import { initAnimations } from "./animations.js?v=3.3.1.9-5";
import { initChangelog } from "./changelog.js?v=3.3.1.9-5";
import { initPrefetch } from "./prefetch.js?v=3.3.1.9-5";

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
