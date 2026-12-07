const stepForm = document.querySelector("[data-replay-step]");

if (stepForm) {
  const playback = stepForm.querySelector("[data-playback]");
  const speed = stepForm.querySelector("[data-replay-speed]");
  const toggle = stepForm.querySelector("[data-replay-toggle]");
  const key = "finos-replay-step-" + stepForm.dataset.replayStep;
  let timer = null;
  let playing = false;

  function updateTimer() {
    clearTimeout(timer);
    toggle.textContent = playing ? "Pause" : "Play";
    if (!playing || document.hidden) return;
    timer = setTimeout(() => {
      try {
        sessionStorage.setItem(key, speed.value);
      } catch {
        playing = false;
        updateTimer();
        return;
      }
      stepForm.requestSubmit();
    }, Number(speed.value));
  }

  try {
    const resume = sessionStorage.getItem(key);
    sessionStorage.removeItem(key);
    if (["5000", "2000", "1000"].includes(resume)) {
      speed.value = resume;
      playing = true;
    }
    playback.hidden = false;
    toggle.addEventListener("click", () => {
      playing = !playing;
      updateTimer();
    });
    speed.addEventListener("change", updateTimer);
    document.addEventListener("visibilitychange", updateTimer);
    document.querySelector("main").addEventListener("submit", () => {
      playing = false;
      updateTimer();
    });
    window.addEventListener("pagehide", () => {
      playing = false;
      updateTimer();
    });
    updateTimer();
  } catch {
    // Manual stepping is available if this browser disables session storage.
  }
}
