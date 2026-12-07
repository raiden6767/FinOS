const root = document.documentElement;
let theme = "dark";

try {
  if (localStorage.getItem("finos-theme") === "light") theme = "light";
} catch {
  // Theme switching still works when storage is unavailable.
}
root.dataset.theme = theme;

document.addEventListener("DOMContentLoaded", () => {
  const button = document.querySelector("[data-theme-control]");
  if (!button) return;

  function update() {
    root.dataset.theme = theme;
    button.textContent = theme === "light" ? "Dark theme" : "Light theme";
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
  update();
  button.hidden = false;
});
