import { createRoot } from "react-dom/client";
import { createRef } from "react";
import CountUp from "./vendor/CountUp.jsx";
import ClickSpark from "./vendor/ClickSpark.jsx";

// React islands: server-rendered HTML stays as the no-JS / reduced-motion fallback.
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

function start() {
  if (calm) return;

  // Click sparks on buttons and links (imperative handle on an overlay).
  const sparks = createRef();
  const layer = document.createElement("div");
  layer.className = "spark-layer";
  document.body.append(layer);
  createRoot(layer).render(<ClickSpark ref={sparks} sparkColor="#25e583" sparkCount={10} sparkRadius={28} duration={550} />);
  addEventListener("pointerdown", e => { if (e.target.closest("button, a, .order-side")) sparks.current?.spark(e.clientX, e.clientY); });

  document.querySelectorAll(".stat-value, .quote-value").forEach(el => {
    const text = el.textContent.trim();
    const m = text.match(/^([−-]?)\$([\d,]+)\.(\d{2})$/);
    if (!m) return;
    el.setAttribute("aria-label", text);
    createRoot(el).render(<CountUp to={Number(m[2].replace(/,/g, "") + "." + m[3])} prefix={(m[1] ? "−" : "") + "$"}
                      separator="," decimals={2} duration={1.6} />);
    el.classList.add("island-ready");
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
