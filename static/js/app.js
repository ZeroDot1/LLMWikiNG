/* LLMWikiNG – Copyright (C) 2026 ZeroDot1
 * Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
// app.js – global UI helpers (mobile menu, back-to-top, search shortcut)
(function () {
  "use strict";

  function initMenu() {
    const toggle = document.querySelector("[data-menu-toggle]");
    const menu = document.querySelector("[data-menu]");
    const backdrop = document.querySelector("[data-menu-backdrop]");
    if (!toggle || !menu) return;
    function close(restoreFocus) {
      menu.classList.add("hidden");
      if (backdrop) backdrop.classList.add("hidden");
      document.body.classList.remove("overflow-hidden");
      toggle.setAttribute("aria-expanded", "false");
      if (restoreFocus) toggle.focus();
    }
    function open() {
      menu.classList.remove("hidden");
      if (backdrop) backdrop.classList.remove("hidden");
      document.body.classList.add("overflow-hidden");
      toggle.setAttribute("aria-expanded", "true");
      menu.focus();
    }
    toggle.addEventListener("click", function () {
      if (menu.classList.contains("hidden")) open();
      else close(true);
    });
    if (backdrop) backdrop.addEventListener("click", function () { close(true); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !menu.classList.contains("hidden")) close(true);
      if (event.key !== "Tab" || menu.classList.contains("hidden")) return;
      const focusable = menu.querySelectorAll('a[href], button:not([disabled]), select:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])');
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === menu)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === menu)) {
        event.preventDefault();
        first.focus();
      }
    });
    // Close drawer when a nav link is clicked (mobile)
    menu.querySelectorAll("a").forEach(function (a) {
      a.addEventListener("click", function () {
        if (window.matchMedia("(max-width: 767px)").matches) close(false);
      });
    });
  }

  function initBackToTop() {
    const btn = document.getElementById("backToTop");
    if (!btn) return;
    window.addEventListener("scroll", function () {
      btn.classList.toggle("visible", window.scrollY > 300);
    });
    btn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  function initSearchShortcut() {
    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && (e.key === "/" || e.key.toLowerCase() === "k")) {
        e.preventDefault();
        const input = document.querySelector('.search-input, input[name="q"]');
        if (input) {
          input.focus();
          if (typeof input.select === "function") input.select();
        }
      }
    });
  }

  function initShowLoading() {
    window.showLoading = function (btn) {
      const overlay = document.getElementById("loading-overlay");
      if (!overlay) return;
      if (btn) {
        const form = btn.closest("form");
        if (form && typeof form.checkValidity === "function" && !form.checkValidity()) return;
      }
      overlay.classList.remove("hidden");
    };
  }

  function initNavigationMotion() {
    let resetTimer;
    function showProgress() {
      document.body.classList.add("is-navigating");
      window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(function () {
        document.body.classList.remove("is-navigating");
      }, 2400);
    }

    document.addEventListener("click", function (event) {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target : event.target && event.target.parentElement;
      const link = target && target.closest("a[href]");
      if (!link || link.hasAttribute("download") || link.target && link.target !== "_self") return;
      let destination;
      try { destination = new URL(link.href, window.location.href); } catch (_) { return; }
      if (destination.origin !== window.location.origin || destination.protocol !== "http:" && destination.protocol !== "https:") return;
      if (destination.pathname === window.location.pathname && destination.search === window.location.search && destination.hash) return;
      showProgress();
    });

    document.addEventListener("submit", function (event) {
      const form = event.target;
      if (event.defaultPrevented || !(form instanceof HTMLFormElement) || form.target && form.target !== "_self") return;
      showProgress();
    });
    window.addEventListener("pagehide", function () { window.clearTimeout(resetTimer); });
    window.addEventListener("pageshow", function () {
      document.body.classList.remove("is-navigating");
      window.clearTimeout(resetTimer);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initMenu();
    initBackToTop();
    initSearchShortcut();
    initShowLoading();
    initNavigationMotion();
  });
})();
