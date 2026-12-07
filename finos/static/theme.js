const root = document.documentElement;
let theme = "dark";
let paused = false;

try {
  if (localStorage.getItem("finos-theme") === "light") theme = "light";
  paused = localStorage.getItem("finos-motion") === "paused";
} catch {
  // Theme switching still works when storage is unavailable.
}
root.classList.add("js");
root.dataset.theme = theme;
root.dataset.motion = paused ? "paused" : "active";

document.addEventListener("DOMContentLoaded", () => {
  const button = document.querySelector("[data-theme-control]");
  if (!button) return;
  const motion = document.querySelector("[data-motion-control]");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");

  function update() {
    root.dataset.theme = theme;
    button.textContent = theme === "light" ? "Dark theme" : "Light theme";
    root.dataset.motion = paused ? "paused" : "active";
    motion.textContent = paused ? "Resume motion" : "Pause motion";
    motion.hidden = reduced.matches;
  }

  button.addEventListener("click", () => {
    theme = theme === "light" ? "dark" : "light";
    update();
    try {
      localStorage.setItem("finos-theme", theme);
    } catch {
      // Storage can be disabled by browser policy.
    }
  });
  motion.addEventListener("click", () => {
    paused = !paused;
    update();
    try {
      localStorage.setItem("finos-motion", paused ? "paused" : "active");
    } catch {
      // The setting still applies to the current page.
    }
  });
  reduced.addEventListener("change", update);
  update();
  button.hidden = false;
});
