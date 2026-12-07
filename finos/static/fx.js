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

// Reference-inspired interactions: nav glide, tilt + glare, magnetic buttons, ripple, toasts, staggered reveals.
document.addEventListener("DOMContentLoaded", () => {
  const nav = document.querySelector(".header nav");
  if (nav) {
    const glide = document.createElement("span");
    glide.className = "nav-glide";
    glide.setAttribute("aria-hidden", "true");
    nav.prepend(glide);
    nav.classList.add("glides");
    const move = link => {
      if (!link) return void (glide.style.opacity = "0");
      glide.style.width = `${link.offsetWidth}px`;
      glide.style.height = `${link.offsetHeight}px`;
      glide.style.transform = `translate(${link.offsetLeft}px, ${link.offsetTop}px)`;
      glide.style.opacity = "1";
    };
    const current = () => nav.querySelector("a[aria-current]");
    move(current());
    nav.querySelectorAll("a").forEach(link => {
      link.addEventListener("pointerenter", () => move(link));
      link.addEventListener("focus", () => move(link));
    });
    nav.addEventListener("pointerleave", () => move(current()));
    addEventListener("resize", () => move(current()));
  }

  document.querySelectorAll(".button, button").forEach(button => {
    button.addEventListener("pointerdown", event => {
      if (calm.matches) return;
      const box = button.getBoundingClientRect();
      const size = Math.max(box.width, box.height);
      const dot = document.createElement("span");
      dot.className = "ripple";
      dot.style.width = dot.style.height = `${size}px`;
      dot.style.left = `${event.clientX - box.left - size / 2}px`;
      dot.style.top = `${event.clientY - box.top - size / 2}px`;
      button.append(dot);
      dot.addEventListener("animationend", () => dot.remove());
    });
  });

  document.querySelectorAll(".notice").forEach(note => {
    if (note.classList.contains("error")) return;
    note.classList.add("toast");
    setTimeout(() => {
      note.classList.add("leaving");
      setTimeout(() => note.remove(), 320);
    }, 5000);
  });

  if (calm.matches) return;

  document.querySelectorAll(".hero-chart").forEach(card => {
    card.classList.add("tilt", "glare");
    card.addEventListener("pointermove", event => {
      const box = card.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width, y = (event.clientY - box.top) / box.height;
      card.style.transform = `perspective(900px) rotateX(${(.5 - y) * 5}deg) rotateY(${(x - .5) * 7}deg)`;
      card.style.setProperty("--gx", `${x * 100}%`);
      card.style.setProperty("--gy", `${y * 100}%`);
    });
    card.addEventListener("pointerleave", () => { card.style.transform = ""; });
  });

  document.querySelectorAll(".hero-actions .button").forEach(button => {
    button.classList.add("magnetic");
    button.addEventListener("pointermove", event => {
      const box = button.getBoundingClientRect();
      button.style.transform = `translate(${(event.clientX - box.left - box.width / 2) * .18}px, ${(event.clientY - box.top - box.height / 2) * .25}px)`;
    });
    button.addEventListener("pointerleave", () => { button.style.transform = ""; });
  });

  const tiles = [...document.querySelectorAll(".reveal-tile")];
  if (tiles.length) {
    const watcher = new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) {
        entry.target.style.setProperty("--d", `${tiles.indexOf(entry.target) * 90}ms`);
        entry.target.classList.add("in");
        watcher.unobserve(entry.target);
      }
    }, { threshold: .1 });
    tiles.forEach(tile => watcher.observe(tile));
  }
});
