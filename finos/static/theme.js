document.documentElement.classList.add("js");
document.documentElement.dataset.theme = "dark";
try {
  if (localStorage.getItem("finos-motion") === "paused") {
    document.documentElement.dataset.motion = "paused";
  }
} catch {
  // Use the system motion preference if storage is unavailable.
}
