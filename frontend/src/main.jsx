import { createRoot } from "react-dom/client";
import Aurora from "./vendor/Aurora.jsx";
import BlurText from "./vendor/BlurText.jsx";
import CountUp from "./vendor/CountUp.jsx";
import Magnet from "./vendor/Magnet.jsx";
import StarBorder from "./vendor/StarBorder.jsx";
import Particles from "./vendor/Particles.jsx";
import FloatingLines from "./vendor/FloatingLines.jsx";
import LineWaves from "./vendor/LineWaves.jsx";
import GridScan from "./vendor/GridScan.jsx";
import LightRays from "./vendor/LightRays.jsx";
import Galaxy from "./vendor/Galaxy.jsx";
import DarkVeil from "./vendor/DarkVeil.jsx";
import Beams from "./vendor/Beams.jsx";
import FluxLines from "./vendor/FluxLines.jsx";
import ClickSpark from "./vendor/ClickSpark.jsx";
import ScrollReveal from "./vendor/ScrollReveal.jsx";
import { createRef } from "react";

// React islands: server-rendered HTML stays as the no-JS / reduced-motion fallback.
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const light = () => document.documentElement.dataset.theme === "light";
const props = el => JSON.parse(el.dataset.props || "{}");

function mount(el, node) {
  createRoot(el).render(node);
  el.classList.add("island-ready");
}

const BACKGROUNDS = {
  aurora: <Aurora colorStops={["#4c7bff", "#7a5cff", "#f4b640"]} amplitude={0.8} blend={0.8} height={0.45} opacity={0.5} />,
  appwaves: <LineWaves color1="#f4b640" color2="#4c7bff" color3="#2fe3a4" lineCount={48} glow={0.4} brightness={0.45} opacity={0.2} edgeFade={0.5} rotation={-24} speed={0.2} />,
  particles: <Particles particleColors={["#f4b640", "#7a9bff", "#2fe3a4"]} particleCount={220} particleBaseSize={130} connectionDistance={140} connections speed={0.06} />,
  floating: <FloatingLines />,
  waves: <LineWaves color1="#f4b640" color2="#4c7bff" color3="#2fe3a4" lineCount={64} glow={0.5} brightness={0.5} opacity={0.42} edgeFade={0.35} rotation={-24} />,
  scan: <GridScan />,
  rays: <LightRays />,
  galaxy: <Galaxy />,
  veil: <DarkVeil />,
  beams: <Beams />,
  flux: <FluxLines />
};

function start() {
  if (calm) return;
  document.querySelectorAll('[data-island="bg"]').forEach(el => {
    const name = new URLSearchParams(location.search).get("bg") || el.dataset.bg;
    if (BACKGROUNDS[name]) mount(el, BACKGROUNDS[name]);
  });

  document.querySelectorAll('[data-island="aurora"]').forEach(el => mount(el,
    <Aurora colorStops={["#4c7bff", "#7a5cff", "#f4b640"]} amplitude={0.7} blend={0.8} height={0.35} glow={0.3} brightness={0.8}
            opacity={light() ? 0.18 : 0.28} lightMode={light()} {...props(el)} />));

  document.querySelectorAll('[data-island="scroll-reveal"]').forEach(el =>
    mount(el, <ScrollReveal baseOpacity={0.12} enableBlur baseRotation={2} blurStrength={6}>{props(el).text}</ScrollReveal>));

  // Click sparks anywhere on the page (imperative handle on an overlay).
  const sparks = createRef();
  const layer = document.createElement("div");
  layer.className = "spark-layer";
  document.body.append(layer);
  createRoot(layer).render(<ClickSpark ref={sparks} sparkColor="#f4b640" sparkCount={10} sparkRadius={28} duration={550} />);
  addEventListener("pointerdown", e => { if (e.target.closest("button, a, .order-side")) sparks.current?.spark(e.clientX, e.clientY); });

  document.querySelectorAll('[data-island="blur-text"]').forEach(el => {
    const lines = props(el).lines || [];
    mount(el, <>{lines.map((line, i) => (
      <BlurText key={i} text={line.text} delay={120} stepDuration={0.45} animateBy="words"
                direction="top" trigger="load" color={line.color || (light() ? "#0e1624" : "#eef2f8")} fromColor={line.color || (light() ? "#0e1624" : "#eef2f8")} />
    ))}</>);
  });

  document.querySelectorAll('[data-island="cta"]').forEach(el => {
    const { href, label } = props(el);
    mount(el, (
      <Magnet padding={80} magnetStrength={3}>
        <StarBorder as="a" href={href} color="#ffd27a" radius={10} duration={5} glow={0.7}
                    backgroundColor="#f4b640" textColor="#1b1204" borderColor="#f4b640">{label}</StarBorder>
      </Magnet>
    ));
  });

  document.querySelectorAll(".stat-value, .quote-value").forEach(el => {
    const text = el.textContent.trim();
    const m = text.match(/^([−-]?)\$([\d,]+)\.(\d{2})$/);
    if (!m) return;
    el.setAttribute("aria-label", text);
    mount(el, <CountUp to={Number(m[2].replace(/,/g, "") + "." + m[3])} prefix={(m[1] ? "−" : "") + "$"}
                      separator="," decimals={2} duration={1.6} />);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
