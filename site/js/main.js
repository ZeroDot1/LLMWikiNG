/* ES2025/2026 Async Application Bootstrapper */
import { initI18n } from "./i18n.js?v=3.3.1.8-23";
import { initGraphCanvas } from "./graph-canvas.js?v=3.3.1.8-23";
import { initAnimations } from "./animations.js?v=3.3.1.8-23";
import { initChangelog } from "./changelog.js?v=3.3.1.8-23";

async function bootstrap() {
  const run = Promise.try ? Promise.try.bind(Promise) : (fn) => Promise.resolve().then(fn);
  await run(() => Promise.all([
    initI18n(),
    initGraphCanvas(),
    initAnimations(),
    initChangelog()
  ]));
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => {
    bootstrap();
  });
} else {
  bootstrap();
}
