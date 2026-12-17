// AI tutor dock: page-aware chat plus an optional hint after each trade. Text is always inserted as text.
(() => {
  const dock = document.querySelector("#coach");
  if (!dock) return;
  const log = dock.querySelector(".coach-log"), form = dock.querySelector(".coach-form"), input = form.elements.message;
  const hint = document.querySelector(".coach-hint"), turns = [];
  const add = (role, text) => {
    const li = Object.assign(document.createElement("li"), { className: role, textContent: text });
    log.append(li); log.scrollTop = log.scrollHeight; return li;
  };
  const call = async (url, fields) => {
    const body = new URLSearchParams({ csrf: dock.dataset.csrf, ...fields });
    const r = await fetch(url, { method: "POST", body });
    return r.json().catch(() => ({ error: r.status === 400 ? "This page expired. Reload it and ask again." : `The server returned an unexpected reply (HTTP ${r.status}).` }));
  };
  const pageFields = () => ({
    page: location.pathname + location.search,
    page_title: document.title,
    page_text: (document.querySelector("main")?.innerText || "").replace(/\s+/g, " ").trim().slice(0, 8000),
  });
  document.querySelector("[data-coach-open]").addEventListener("click", () => { dock.showModal(); input.focus(); });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const message = input.value.trim(); if (!message) return;
    input.value = ""; add("learner", message);
    const wait = add("tutor wait", "Thinking…"); form.querySelector("button").disabled = true;
    const data = await call(dock.dataset.chat, { message, history: JSON.stringify(turns), ...pageFields(), targets: JSON.stringify(collect()) });
    wait.remove(); form.querySelector("button").disabled = false;
    const text = data.answer || data.error || "No answer.";
    add(data.answer ? "tutor" : "tutor error", text);
    if (data.actions?.length) {
      const row = Object.assign(document.createElement("li"), { className: "coach-actions" });
      for (const a of data.actions) row.append(Object.assign(document.createElement("a"), { className: "button secondary", href: a.url, textContent: a.label }));
      log.append(row); log.scrollTop = log.scrollHeight;
    }
    if (data.answer) turns.push({ role: "learner", text: message }, { role: "tutor", text });
    input.focus();
    if (data.steps?.length) { steps = data.steps; dock.close(); show(0); }   // a how-to question becomes a popup walkthrough
  });
  
  const card = document.querySelector(".coach-step"), $ = q => card.querySelector(q);
  let steps = [], items = [], at = 0, spot = null;
  const collect = () => {
    const seen = new Set();
    items = [...document.querySelectorAll("main h1, main h2, main h3, main label, main summary, main form button, main .metrics > *")]
      .filter(el => { const r = el.getBoundingClientRect(), t = el.innerText.trim(); return r.width && r.height && t && !seen.has(t) && seen.add(t); }).slice(0, 40);
    return items.map((el, i) => ({ i, text: el.innerText.trim().replace(/\s+/g, " ").slice(0, 80) }));
  };
  const show = n => {
    at = n; spot?.classList.remove("coach-spot");
    const s = steps[n]; spot = items[s.target]; spot.classList.add("coach-spot");
    spot.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    $(".coach-count").textContent = `Step ${n + 1} of ${steps.length}`; $("h3").textContent = s.title; $(".coach-text").textContent = s.text;
    $("[data-guide-back]").disabled = n === 0; $("[data-guide-next]").textContent = n === steps.length - 1 ? "Done" : "Next";
    card.hidden = false; card.focus({ preventScroll: true });
  };
  const end = () => { spot?.classList.remove("coach-spot"); card.hidden = true; };
  $("[data-guide-next]").addEventListener("click", () => at === steps.length - 1 ? end() : show(at + 1));
  $("[data-guide-back]").addEventListener("click", () => show(at - 1));
  $("[data-guide-end]").addEventListener("click", end);
  card.addEventListener("keydown", e => { if (e.key === "Escape") end(); });
  if (dock.dataset.auto === "1") call(dock.dataset.hint, {}).then(data => {
    if (!data.answer) return;
    hint.querySelector("p").textContent = data.answer; hint.hidden = false;
    add("tutor", data.answer); turns.push({ role: "tutor", text: data.answer });
  });
  hint.querySelector("[data-coach-hint-close]").addEventListener("click", () => { hint.hidden = true; });
})();
