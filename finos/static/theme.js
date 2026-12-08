document.documentElement.classList.add("js");
document.documentElement.dataset.theme = "dark";
try {
  if (localStorage.getItem("finos-motion") === "paused") {
    document.documentElement.dataset.motion = "paused";
  }
} catch {
  // Use the system motion preference if storage is unavailable.
}
document.documentElement.style.setProperty("--t", -((Date.now() / 1000) % 120) + "s"); // aurora keeps its phase between pages
