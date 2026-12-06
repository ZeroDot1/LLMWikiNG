/* LLMWikiNG PWA installation and service-worker update UI. */
(function () {
  "use strict";

  const basePath = (window.BASE_PATH || "").replace(/\/$/, "");
  let installPrompt = null;
  let activateUpdateOnControllerChange = false;

  function show(button, visible) {
    if (button) button.hidden = !visible;
  }

  async function registerWorker() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    try {
      const registration = await navigator.serviceWorker.register(
        `${basePath}/service-worker.js`,
        { scope: `${basePath}/` },
      );
      const updateButton = document.querySelector("[data-pwa-update]");
      const refreshUpdateButton = () => show(updateButton, Boolean(registration.waiting));
      refreshUpdateButton();
      registration.addEventListener("updatefound", () => {
        const worker = registration.installing;
        if (!worker) return;
        worker.addEventListener("statechange", refreshUpdateButton);
      });
      if (updateButton) {
        updateButton.addEventListener("click", () => {
          if (!registration.waiting) return;
          activateUpdateOnControllerChange = true;
          registration.waiting.postMessage("SKIP_WAITING");
        });
      }
      navigator.serviceWorker.addEventListener("controllerchange", () => {
        if (!activateUpdateOnControllerChange) return;
        activateUpdateOnControllerChange = false;
        window.location.reload();
      });
    } catch (error) {
      // The app remains a normal website when service workers are unavailable.
      console.warn("LLMWikiNG service worker registration failed", error);
    }
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    show(document.querySelector("[data-pwa-install]"), true);
  });

  window.addEventListener("appinstalled", () => {
    installPrompt = null;
    show(document.querySelector("[data-pwa-install]"), false);
  });

  document.addEventListener("DOMContentLoaded", () => {
    const installButton = document.querySelector("[data-pwa-install]");
    if (installButton) {
      installButton.addEventListener("click", async () => {
        if (!installPrompt) return;
        await installPrompt.prompt();
        await installPrompt.userChoice;
        installPrompt = null;
        show(installButton, false);
      });
    }
    registerWorker();
  });
})();
