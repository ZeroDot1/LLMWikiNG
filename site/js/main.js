/* Async Application Bootstrapper */
import { initI18n } from "./i18n.js?v=3.3.1.7-1";
import { initGraphCanvas } from "./graph-canvas.js?v=3.3.1.7-1";
import { initAnimations } from "./animations.js?v=3.3.1.7-1";

async function bootstrap() {
  await Promise.all([
    initI18n(),
    initGraphCanvas(),
    initAnimations()
  ]);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => {
    bootstrap();
  });
} else {
  bootstrap();
}
