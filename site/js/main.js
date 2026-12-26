/* Async Application Bootstrapper */
import { initI18n } from "./i18n.js";
import { initGraphCanvas } from "./graph-canvas.js";
import { initAnimations } from "./animations.js";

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
