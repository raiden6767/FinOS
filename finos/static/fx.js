// Keep ambient motion controllable without pausing data or interactions.
const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
const motionControl = document.querySelector("[data-motion-toggle]");
const root = document.documentElement;

function syncMotionControl() {
  if (!motionControl) return;
  motionControl.hidden = motionPreference.matches;
  motionControl.textContent = root.dataset.motion === "paused" ? "Resume motion" : "Pause motion";
}

motionControl?.addEventListener("click", () => {
  const paused = root.dataset.motion !== "paused";
  root.dataset.motion = paused ? "paused" : "running";
  try {
    localStorage.setItem("finos-motion", root.dataset.motion);
  } catch {
    // The current page can still be paused if storage is unavailable.
  }
  syncMotionControl();
});

motionPreference.addEventListener("change", syncMotionControl);
syncMotionControl();

const helpButton = document.querySelector("[data-help-open]");
const helpPanel = document.querySelector("#help-panel");
if (helpPanel?.hasAttribute("data-infer-help")) {
  const main = document.querySelector("#content");
  const title = main?.querySelector("h1")?.textContent.trim() || document.title.split("·")[0].trim();
  const intro = main?.querySelector(".section-heading p, h1 + p, .lede");
  const topics = [...(main?.querySelectorAll("h2") || [])].slice(0,4).map(h => h.textContent.trim());
  helpPanel.querySelector("h2").textContent = title;
  helpPanel.setAttribute("aria-label", "Help for " + title);
  helpPanel.querySelector("p").textContent = intro?.textContent.trim() || "Explore " + title + " in your practice workspace.";
  if (topics.length) helpPanel.querySelector("ol li").textContent = "Work through these sections in order — " + topics.join(", ") + ".";
}
helpButton?.addEventListener("click", () => helpPanel.showModal());
helpPanel?.addEventListener("click", event => {
  if (event.target === helpPanel && event.clientX < helpPanel.getBoundingClientRect().left) {
    helpPanel.close();
  }
});
