// Live ticks (indicative), heatmap intensity, and the command palette.
document.addEventListener("DOMContentLoaded", () => {
  // Drag to reorder: containers marked data-drag with draggable children carrying data-id; order persists locally.
  document.querySelectorAll("[data-drag]").forEach(box => {
    const key = "finos-order:" + box.dataset.drag;
    const items = () => [...box.querySelectorAll(":scope > [data-id]")];
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "[]");
      saved.forEach(id => { const el = items().find(i => i.dataset.id === id); if (el) box.append(el); });
    } catch (_) { /* ignore corrupt saved order */ }
    const save = () => { try { localStorage.setItem(key, JSON.stringify(items().map(i => i.dataset.id))); } catch (_) { /* storage off */ } };
    let drag = null;
    box.addEventListener("dragstart", e => { drag = e.target.closest("[data-id]"); if (drag) { drag.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", drag.dataset.id); } });
    box.addEventListener("dragover", e => { const t = e.target.closest("[data-id]"); if (drag && t && t !== drag) { e.preventDefault(); t.classList.add("drop-target"); } });
    box.addEventListener("dragleave", e => { const t = e.target.closest("[data-id]"); if (t) t.classList.remove("drop-target"); });
    box.addEventListener("drop", e => {
      const t = e.target.closest("[data-id]");
      if (!drag || !t || t === drag) return;
      e.preventDefault(); t.classList.remove("drop-target");
      const all = items();
      all.indexOf(drag) < all.indexOf(t) ? t.after(drag) : t.before(drag);
      save();
    });
    box.addEventListener("dragend", () => { drag?.classList.remove("dragging"); box.querySelectorAll(".drop-target").forEach(i => i.classList.remove("drop-target")); drag = null; });
    // Keyboard alternative: Alt+Arrow moves the focused tile.
    box.addEventListener("keydown", e => {
      const el = e.target.closest("[data-id]");
      if (!el || !e.altKey || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
      e.preventDefault();
      const back = e.key === "ArrowLeft" || e.key === "ArrowUp";
      const sib = back ? el.previousElementSibling : el.nextElementSibling;
      if (sib) { back ? sib.before(el) : sib.after(el); el.focus(); save(); }
    });
    items().forEach(i => { if (!i.hasAttribute("tabindex") && i.tagName !== "A") i.tabIndex = 0; });
  });
  document.querySelectorAll("[data-palette-open]").forEach(b => b.addEventListener("click", () => document.dispatchEvent(new Event("palette:open"))));
  document.querySelectorAll("[data-heat]").forEach(el => el.style.setProperty("--i", el.dataset.heat));
  const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const fmt = cents => currency.format(cents / 100);
  let symbols = [];
  const last = {};

  let pending = false;
  async function poll() {
    if (pending || document.hidden) return;
    pending = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      // First load populates the command palette. Subsequent ticks only update visible instruments.
      const tickers = new Set(Array.from(document.querySelectorAll("[data-live],[data-live-line]"),
        el => el.dataset.live || el.dataset.liveLine));
      const filter = symbols.length && tickers.size && tickers.size < 100
        ? "?" + new URLSearchParams({symbols:[...tickers].join(",")}) : "";
      const response = await fetch("/api/quotes" + filter, { signal: controller.signal, headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const { quotes } = await response.json();
      if (document.hidden) return;
      if (!filter) symbols = Object.keys(quotes);
      document.querySelectorAll("[data-live]").forEach(el => {
        const q = quotes[el.dataset.live];
        if (!q) return;
        const prev = last[el.dataset.live];
        if (prev === q.price) return;
        el.textContent = fmt(q.price);
        if (prev !== undefined && prev !== q.price) {
          el.classList.remove("tick-up", "tick-down");
          el.classList.add(q.price > prev ? "tick-up" : "tick-down");
          clearTimeout(el._tick);
          el._tick = setTimeout(() => el.classList.remove("tick-up", "tick-down"), 900); // flash, then settle back
        }
      });
      for (const [k, q] of Object.entries(quotes)) last[k] = q.price;
      document.querySelectorAll("[data-live-line]").forEach(svg => {
        const q = quotes[svg.dataset.liveLine];
        if (!q) return;
        const points = (svg._pts = (svg._pts || []).concat(q.price).slice(-60));
        if (points.length > 1) svg.parentElement.querySelector("[data-live-caption]").textContent = "Live ticks since you opened this page";
        const lo = Math.min(...points), hi = Math.max(...points), span = hi - lo || 1;
        svg.querySelector("polyline").setAttribute("points", points.map((v, i) =>
          `${(i * 200 / 59).toFixed(1)},${(38 - (v - lo) * 34 / span).toFixed(1)}`).join(" "));
      });
    } catch (_) { /* offline: keep static prices */ } finally { clearTimeout(timer); pending = false; }
  }
  if (document.body.dataset.auth) {
    poll();
    const active = document.querySelector("main [data-live-line], main :not(.tape, .tape *)[data-live]");
    setInterval(poll, active ? 2500 : 15000);
    document.addEventListener("visibilitychange", poll);
  }

  // Command palette
  if (!document.body.dataset.auth) return;
  const pages = [["Overview", "/overview"], ["Markets", "/markets"], ["Portfolio", "/portfolio"], ["IPO calendar", "/ipo"],
    ["Alerts", "/alerts"], ["Options", "/options"], ["Short selling", "/shorts"], ["Analytics", "/analytics"], ["Leaderboard", "/leaderboard"], ["Funding", "/funding"],
    ["Replay", "/replay"], ["Labs", "/labs"], ["Learn", "/learn/"], ["Study plan", "/learn/workshop/plan"],
    ["Technical analysis", "/learn/workshop/chart"], ["Indian options and costs", "/learn/workshop/india"],
    ["Blind portfolios", "/learn/workshop/career"], ["Performance calendar", "/learn/workshop/review"],
    ["Trading campaign", "/learn/academy/campaign"], ["Strategy builder", "/learn/academy/builder"],
    ["Database health", "/learn/workshop/system"], ["Settings", "/settings"]];
  const box = document.createElement("dialog");
  box.className = "palette-card";
  box.setAttribute("aria-label", "Command palette");
  box.innerHTML = '<input type="text" placeholder="Jump to a page or symbol…" aria-label="Search" autofocus><ul></ul>';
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
      const link = document.createElement("a");
      link.href = url;
      link.textContent = name;
      li.append(link);
      if (i === index) li.className = "on";
      return li;
    }));
  };
  const open = () => {
    if (box.open) return;
    input.value = "";
    index = 0;
    render();
    box.showModal();
  };
  document.addEventListener("keydown", event => {
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if ((event.key === "k" && (event.metaKey || event.ctrlKey)) || (event.key === "/" && !typing)) {
      event.preventDefault();
      box.open ? box.close() : open();
    } else if (box.open && document.activeElement === input) {
      if (event.key === "ArrowDown") { index = Math.min(index + 1, shown.length - 1); render(); event.preventDefault(); }
      if (event.key === "ArrowUp") { index = Math.max(index - 1, 0); render(); event.preventDefault(); }
      if (event.key === "Enter" && shown[index]) location.href = shown[index][1];
    }
  });
  document.addEventListener("palette:open", open);
  input.addEventListener("input", () => { index = 0; render(); });
  box.addEventListener("click", event => {
    if (event.target !== box) return;
    const bounds = box.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom) box.close();
  });
});
