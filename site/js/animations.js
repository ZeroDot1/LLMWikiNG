/* Async UI Animations, Tabs, Mobile Menu & Clipboard */
import { getTranslation } from "./i18n.js";

export async function initAnimations() {
  setupScrollReveal();
  setupTabs();
  setupMobileMenu();
  setupCopyButton();
}

function setupScrollReveal() {
  const items = document.querySelectorAll(".reveal-item");
  if (!("IntersectionObserver" in window)) {
    items.forEach((el) => el.classList.add("is-visible"));
    return;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      }
    },
    { threshold: 0.12 }
  );

  items.forEach((el) => observer.observe(el));
}

function setupTabs() {
  const buttons = document.querySelectorAll(".tab-btn");
  const panels = document.querySelectorAll(".tab-panel");

  const tabList = Array.from(buttons);
  buttons.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateTab(btn));
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const nextIdx = e.key === "ArrowRight"
          ? (idx + 1) % tabList.length
          : (idx - 1 + tabList.length) % tabList.length;
        tabList[nextIdx].focus();
        activateTab(tabList[nextIdx]);
      }
    });
  });

  function activateTab(btn) {
    const target = btn.getAttribute("data-tab");
    buttons.forEach((b) => {
      b.classList.remove("active");
      b.setAttribute("aria-selected", "false");
    });
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");

    panels.forEach((panel) => {
      if (panel.id === `tab-${target}`) {
        panel.classList.remove("hidden");
      } else {
        panel.classList.add("hidden");
      }
    });
  }
}

function setupMobileMenu() {
  const btn = document.getElementById("mobile-menu-btn");
  const menu = document.getElementById("mobile-menu");
  if (!btn || !menu) return;

  btn.addEventListener("click", () => {
    const isHidden = menu.classList.toggle("hidden");
    btn.setAttribute("aria-expanded", String(!isHidden));
    menu.setAttribute("aria-hidden", String(isHidden));
  });

  menu.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      menu.classList.add("hidden");
      btn.setAttribute("aria-expanded", "false");
      menu.setAttribute("aria-hidden", "true");
    });
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.classList.contains("hidden")) {
      menu.classList.add("hidden");
      btn.setAttribute("aria-expanded", "false");
      menu.setAttribute("aria-hidden", "true");
      btn.focus();
    }
  });
}

function setupCopyButton() {
  const copyBtn = document.getElementById("copy-clone-btn");
  const cloneCmd = document.getElementById("clone-cmd");
  if (!copyBtn || !cloneCmd) return;

  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(cloneCmd.textContent.trim());
      copyBtn.textContent = getTranslation("quick.copied");
      const srStatus = document.getElementById("sr-status");
      if (srStatus) {
        srStatus.textContent = getTranslation("quick.copied");
      }
      setTimeout(() => {
        copyBtn.textContent = getTranslation("quick.copy");
      }, 2000);
    } catch (err) {
      console.error("Clipboard copy failed:", err);
    }
  });
}
