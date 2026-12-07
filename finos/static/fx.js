// Presentation-only motion: count-ups, pointer spotlight, scroll reveals.
const calm = matchMedia("(prefers-reduced-motion: reduce)");

function countUp(el) {
  const text = el.textContent.trim();
  const match = text.match(/^([−-]?)\$([\d,]+)\.(\d{2})$/);
  if (!match) return;
  const target = Number(match[2].replace(/,/g, "") + "." + match[3]);
  const sign = match[1];
  const start = performance.now(), duration = 900;
  const fmt = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const tick = now => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 4);
    el.textContent = (sign ? "−" : "") + fmt.format(target * eased);
    if (t < 1) requestAnimationFrame(tick);
    else el.textContent = text;
  };
  requestAnimationFrame(tick);
}

document.addEventListener("DOMContentLoaded", () => {
  if (calm.matches) return;
  document.querySelectorAll("[data-count], .stat-value, .quote-value").forEach(countUp);

  document.querySelectorAll(".terminal, .panel, .metrics").forEach(card => {
    card.classList.add("spotlight");
    card.addEventListener("pointermove", event => {
      const box = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${event.clientX - box.left}px`);
      card.style.setProperty("--my", `${event.clientY - box.top}px`);
    });
  });

  const seen = new IntersectionObserver(entries => {
    for (const entry of entries) if (entry.isIntersecting) {
      entry.target.classList.add("in");
      seen.unobserve(entry.target);
    }
  }, { threshold: .08 });
  document.querySelectorAll(".portfolio-section, .practice-review, .chart-data").forEach(el => {
    if (el.getBoundingClientRect().top > innerHeight) {
      el.classList.add("reveal");
      seen.observe(el);
    }
  });
});
