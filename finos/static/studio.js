document.querySelectorAll("[data-print]").forEach(button => button.onclick = () => window.print());
const shock = document.querySelector("#shock");
if (shock) {
  const exposure = document.querySelector("#exposure");
  const balance = document.querySelector("#balance");
  const money = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD", maximumFractionDigits:0});
  const net = document.querySelector("#net");
  let displayed, frame;
  function animateTotal(value) {
    cancelAnimationFrame(frame);
    const reduce = document.documentElement.dataset.motion === "paused" ||
      matchMedia("(prefers-reduced-motion: reduce)").matches;
    const initial = displayed ?? value;
    const start = performance.now();
    function render(now) {
      const t = reduce ? 1 : Math.min(1, Math.max(0, now - start) / 310);
      displayed = value + (initial - value) * (1 - t) ** 4;
      net.textContent = money.format(displayed);
      if (t < 1) frame = requestAnimationFrame(render);
    }
    render(start);
  }
  const update = () => {
    const loss = Number(exposure.value) * Number(shock.value);
    balance.value = 10000 - loss;
    animateTotal(balance.value);
    document.querySelector("#allocation").textContent = exposure.value + "%";
    document.querySelector("#impact").textContent =
      money.format(loss) + " lost · " + (100 * loss / balance.value).toFixed(2) + "% gain needed to recover";
  };
  shock.onchange = exposure.oninput = update;
  update();
}
const guess = document.querySelector("#guess");
if (guess) {
  guess.querySelectorAll("button").forEach(button => button.onclick = () => {
    const open = Number(guess.dataset.open), close = Number(guess.dataset.close);
    const result = close > open ? "Up" : close < open ? "Down" : "Flat";
    guess.querySelector("output").textContent =
      (result === button.textContent ? "Correct. " : "Actual direction · " + result + ". ") +
      "Open $" + (open / 100).toFixed(2) + " → close $" + (close / 100).toFixed(2);
    guess.querySelectorAll("button").forEach(b => b.disabled = true);
  });
}
