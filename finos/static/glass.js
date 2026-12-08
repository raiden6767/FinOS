// Liquid-glass behaviour: pointer light, sliding nav pill, headline words, scroll reveal, tilt, count-up.
(() => {
  const root = document.documentElement;
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches || root.dataset.motion === "paused";
  const GLASS = ".panel, .terminal, .metrics, .session-card, .account, .auth, .tape, .landing-preview, .landing-stats, .bar";

  // Pointer light: surfaces glow where the cursor is; a soft ambient glow trails it across the page.
  const aurora = document.querySelector(".aurora");
  let gx = innerWidth / 2, gy = innerHeight / 3, tx = gx, ty = gy, raf = 0;
  const follow = () => {
    gx += (tx - gx) * .12; gy += (ty - gy) * .12;
    aurora.style.setProperty("--gx", gx + "px"); aurora.style.setProperty("--gy", gy + "px");
    raf = Math.abs(tx - gx) + Math.abs(ty - gy) > .5 ? requestAnimationFrame(follow) : 0;
  };
  addEventListener("pointermove", e => {
    if (e.pointerType === "touch") return;
    const el = e.target.closest?.(GLASS);
    if (el) {
      const r = el.getBoundingClientRect();
      el.style.setProperty("--mx", e.clientX - r.left + "px");
      el.style.setProperty("--my", e.clientY - r.top + "px");
    }
    if (aurora && !still()) { tx = e.clientX; ty = e.clientY; aurora.classList.add("live"); raf ||= requestAnimationFrame(follow); }
  }, { passive: true });

  // Sliding hover pill behind the sidebar links.
  const nav = document.querySelector(".workspace .bar nav");
  if (nav) {
    const pill = nav.appendChild(Object.assign(document.createElement("span"), { className: "nav-hover" }));
    const moveTo = a => {
      const n = nav.getBoundingClientRect(), r = a.getBoundingClientRect();
      pill.style.height = r.height + "px";
      pill.style.transform = `translateY(${r.top - n.top + nav.scrollTop}px)`;
      pill.classList.add("on");
    };
    nav.addEventListener("pointerover", e => { const a = e.target.closest("a"); if (a) moveTo(a); });
    nav.addEventListener("pointerleave", () => pill.classList.remove("on"));
    nav.addEventListener("focusin", e => { const a = e.target.closest("a"); if (a) moveTo(a); });
    nav.addEventListener("focusout", () => pill.classList.remove("on"));
    const cur = nav.querySelector("[aria-current]");
    if (cur) nav.scrollTop = cur.offsetTop - nav.clientHeight / 2 + cur.offsetHeight / 2;
  }

  // Headline resolves word by word.
  document.querySelectorAll(".landing-copy h1, .section-heading h1, .auth-layout h1").forEach(h => {
    let i = 0;
    const walk = node => [...node.childNodes].forEach(n => {
      if (n.nodeType === 3 && n.textContent.trim()) {
        const f = document.createDocumentFragment();
        n.textContent.split(/(\s+)/).forEach(w => {
          if (!w) return;
          if (/^\s+$/.test(w)) return f.append(w);
          const s = document.createElement("span"); s.className = "w"; s.style.setProperty("--i", i++); s.textContent = w; f.append(s);
        });
        n.replaceWith(f);
      } else if (n.nodeType === 1 && n.tagName !== "BR") walk(n);
    });
    walk(h);
  });

  // Blocks below the first screen reveal as they scroll in.
  if (!still() && "IntersectionObserver" in window) {
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add("rv-in"); io.unobserve(e.target); }
    }), { rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll("main > section, main > .panel, main > .terminal, main .portfolio-section, main .landing-guide").forEach(el => {
      if (el.getBoundingClientRect().top > innerHeight * .9) { el.classList.add("rv"); io.observe(el); }
    });
  }

  // Landing preview tilts toward the pointer.
  const tilt = document.querySelector(".landing-preview");
  if (tilt && matchMedia("(hover: hover)").matches) {
    tilt.addEventListener("pointermove", e => {
      if (still()) return;
      const r = tilt.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      tilt.style.transform = `perspective(1400px) rotateX(${(-y * 3.2).toFixed(2)}deg) rotateY(${(x * 4.2).toFixed(2)}deg)`;
    });
    tilt.addEventListener("pointerleave", () => { tilt.style.transform = ""; });
  }

  // Primary buttons lean toward the pointer.
  document.querySelectorAll(".lp-cta .button, .auth .stack > button").forEach(b => {
    b.addEventListener("pointermove", e => {
      if (still()) return;
      const r = b.getBoundingClientRect();
      b.style.translate = `${((e.clientX - r.left) / r.width - .5) * 8}px ${((e.clientY - r.top) / r.height - .5) * 6}px`;
    });
    b.addEventListener("pointerleave", () => { b.style.translate = ""; });
  });

  // Landing figures count up once.
  document.querySelectorAll(".landing-stats dd").forEach(el => {
    const end = parseInt(el.textContent, 10);
    if (still() || !end) return;
    const t0 = performance.now() + 500;
    const step = now => {
      const p = Math.min(1, Math.max(0, (now - t0) / 1400));
      el.textContent = Math.round(end * (1 - Math.pow(1 - p, 4)));
      if (p < 1) requestAnimationFrame(step);
    };
    el.textContent = "0"; requestAnimationFrame(step);
  });
})();
