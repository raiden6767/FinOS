// Live ticks (indicative), heatmap intensity, and the command palette.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-heat]").forEach(el => el.style.setProperty("--i", el.dataset.heat));
  const fmt = cents => "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  let symbols = [];
  const last = {};

  async function poll() {
    try {
      const response = await fetch("/api/quotes", { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const { quotes } = await response.json();
      symbols = Object.keys(quotes);
      document.querySelectorAll("[data-live]").forEach(el => {
        const q = quotes[el.dataset.live];
        if (!q) return;
        el.textContent = fmt(q.price);
        const prev = last[el.dataset.live];
        if (prev !== undefined && prev !== q.price) {
          el.classList.remove("tick-up", "tick-down");
          void el.offsetWidth;
          el.classList.add(q.price > prev ? "tick-up" : "tick-down");
        }
      });
      for (const [k, q] of Object.entries(quotes)) last[k] = q.price;
    } catch (_) { /* offline: keep static prices */ }
  }
  if (document.querySelector("[data-live]") || document.body.dataset.auth) {
    poll();
    setInterval(() => { if (!document.hidden) poll(); }, 2500);
  }

  // Command palette
  if (!document.body.dataset.auth) return;
  const pages = [["Overview", "/overview"], ["Markets", "/markets"], ["Portfolio", "/portfolio"], ["IPO calendar", "/ipo"],
    ["Alerts", "/alerts"], ["Options", "/options"], ["Short selling", "/shorts"], ["Analytics", "/analytics"], ["Leaderboard", "/leaderboard"], ["Funding", "/funding"],
    ["Replay", "/replay"], ["Labs", "/labs"]];
  const box = document.createElement("div");
  box.className = "palette";
  box.hidden = true;
  box.innerHTML = '<div class="palette-card" role="dialog" aria-modal="true" aria-label="Command palette"><input type="text" placeholder="Jump to a page or symbol…" aria-label="Search"><ul></ul></div>';
  document.body.append(box);
  const input = box.querySelector("input"), list = box.querySelector("ul");
  let index = 0, shown = [];
  const render = () => {
    const q = input.value.trim().toLowerCase();
    shown = [...pages.map(([n, u]) => [n, u]), ...symbols.map(s => [s, "/markets/" + s])]
      .filter(([n]) => !q || n.toLowerCase().includes(q)).slice(0, 8);
    index = Math.min(index, Math.max(shown.length - 1, 0));
    list.replaceChildren(...shown.map(([name, url], i) => {
      const li = document.createElement("li");
      li.textContent = name;
      if (i === index) li.className = "on";
      li.addEventListener("click", () => { location.href = url; });
      return li;
    }));
  };
  const open = () => { box.hidden = false; input.value = ""; index = 0; render(); input.focus(); };
  const close = () => { box.hidden = true; };
  document.addEventListener("keydown", event => {
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if ((event.key === "k" && (event.metaKey || event.ctrlKey)) || (event.key === "/" && !typing)) {
      event.preventDefault();
      box.hidden ? open() : close();
    } else if (!box.hidden) {
      if (event.key === "Escape") close();
      if (event.key === "ArrowDown") { index = Math.min(index + 1, shown.length - 1); render(); event.preventDefault(); }
      if (event.key === "ArrowUp") { index = Math.max(index - 1, 0); render(); event.preventDefault(); }
      if (event.key === "Enter" && shown[index]) location.href = shown[index][1];
    }
  });
  input.addEventListener("input", () => { index = 0; render(); });
  box.addEventListener("click", event => { if (event.target === box) close(); });
});
