const prompt = document.getElementById("claim-spot-agent-prompt");
const copyButton = document.querySelector("[data-copy-spot-prompt]");
const copyStatus = document.querySelector("[data-copy-spot-status]");

copyButton?.addEventListener("click", async () => {
  if (!prompt) return;
  try {
    await navigator.clipboard.writeText(prompt.value);
  } catch {
    prompt.focus();
    prompt.select();
    document.execCommand("copy");
    prompt.setSelectionRange(0, 0);
  }
  if (copyStatus) copyStatus.textContent = copyButton.dataset.copied || "Copied.";
});

const state = document.querySelector("[data-spot-check-state]");
if (state && state.dataset.spotCheckPoll === "1" && ["building", "not_started"].includes(state.dataset.spotCheckState)) {
  const endpoint = state.dataset.spotCheckApi;
  let attempts = 0;
  const poll = async () => {
    attempts += 1;
    try {
      const response = await fetch(endpoint, { credentials: "same-origin", headers: { Accept: "application/json" } });
      if (response.ok) {
        const sample = await response.json();
        if (["ready", "empty"].includes(sample.state)) {
          window.location.reload();
          return;
        }
      }
    } catch {
      // The page remains usable; users can refresh manually if polling is unavailable.
    }
    if (attempts < 5) window.setTimeout(poll, Math.min(3000 * (2 ** (attempts - 1)), 20000));
  };
  window.setTimeout(poll, 3000);
}
