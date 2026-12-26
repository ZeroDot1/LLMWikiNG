/* Async Internationalization (DE / EN) */
const STORAGE_KEY = "llmwiking_lang";
let translations = {};
let currentLang = "en";

export async function initI18n() {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved === "de" || saved === "en") {
    currentLang = saved;
  } else {
    currentLang = "en";
  }

  try {
    const response = await fetch("data/i18n.json?v=3.3.2.1-1", {
      cache: "no-cache",
      signal: AbortSignal.timeout?.(8000),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    translations = await response.json();
    applyTranslations(currentLang);
  } catch (err) {
    console.error("Failed to load i18n.json:", err);
  }

  const toggleBtn = document.getElementById("lang-toggle");
  if (toggleBtn) {
    toggleBtn.addEventListener("click", async () => {
      currentLang = currentLang === "de" ? "en" : "de";
      localStorage.setItem(STORAGE_KEY, currentLang);
      applyTranslations(currentLang);
    });
  }
}

export function getTranslation(key) {
  const dict = translations[currentLang] || {};
  return dict[key] || key;
}

function applyTranslations(lang) {
  const dict = translations[lang];
  if (!dict) return;

  document.documentElement.lang = lang;
  const elements = document.querySelectorAll("[data-i18n]");
  for (const el of elements) {
    const key = el.getAttribute("data-i18n");
    if (Object.hasOwn(dict, key)) {
      el.textContent = dict[key];
    }
  }

  const placeholders = document.querySelectorAll("[data-i18n-placeholder]");
  for (const el of placeholders) {
    const key = el.getAttribute("data-i18n-placeholder");
    if (Object.hasOwn(dict, key)) {
      el.placeholder = dict[key];
    }
  }

  const toggleBtn = document.getElementById("lang-toggle");
  if (toggleBtn) {
    toggleBtn.textContent = lang === "de" ? "EN / DE" : "DE / EN";
  }

  const srStatus = document.getElementById("sr-status");
  if (srStatus) {
    srStatus.textContent = lang === "de" ? "Sprache auf Deutsch gewechselt." : "Language switched to English.";
  }
}
