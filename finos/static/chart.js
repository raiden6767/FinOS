const chart = document.querySelector("[data-chart]");

if (chart) {
  const percentileChart = chart.hasAttribute("data-percentile-chart");
  const canvas = chart.querySelector("canvas");
  const toolbar = chart.querySelector(".chart-toolbar");
  const mode = chart.querySelector("[data-chart-mode]");
  const range = chart.querySelector("[data-chart-range]");
  const overlay = chart.querySelector("[data-chart-overlay]");
  const readout = chart.querySelector("[data-chart-readout]");
  const data = JSON.parse(canvas.dataset.series);
  const context = canvas.getContext("2d");
  const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  const format = cents => currency.format(cents / 100);
  let frame = 0;
  let selected = null;
  const draw = chart.querySelector("[data-line]");
  const lines = [];
  let drawing = false, start = null;
  let plot;
  if (draw) {
    if (chart.closest("#forecast")) mode.value = "candles";
    const kind = chart.querySelector("[data-draw-kind]");
    const erase = chart.querySelector("[data-erase]");
    const label = draw.querySelector("span");
    const reset = () => {
      draw.setAttribute("aria-pressed", "false");
      erase.disabled = !lines.length;
      drawing = false;
      start = null;
      label.textContent = "Draw " + kind.selectedOptions[0].textContent.toLowerCase();
      scheduleRender();
    };
    draw.onclick = () => {
      if (drawing) return reset();
      drawing = true;
      draw.setAttribute("aria-pressed", "true");
      canvas.focus({ preventScroll: true });
      readout.textContent = kind.value === "trend" ? "Pick two points or use arrow keys and Enter at each close. Escape cancels." : "Pick one level or use arrow keys and Enter. Escape cancels.";
      label.textContent = "Cancel drawing";
    };
    kind.onchange = reset;
    erase.onclick = () => { lines.length = 0; reset(); };
    const pick = point => {
      if (kind.value !== "trend") {
        lines.push([[0,point[1]],[data.length-1,point[1]],kind.value]);
        reset();
      } else if (!start) {
        start = point;
        label.textContent = "Pick end · Cancel";
        scheduleRender();
      } else {
        lines.push([start, point]);
        reset();
      }
    };
    canvas.addEventListener("click", event => {
      if (!drawing || !plot) return;
      const rect = canvas.getBoundingClientRect();
      pick(plot.point(event.clientX - rect.left, event.clientY - rect.top));
    });
    canvas.addEventListener("keydown", event => {
      if (!drawing) return;
      if (event.key === "Escape") reset();
      if (event.key === "Enter" && bars) {
        event.preventDefault();
        const i = selected ?? bars.length - 1;
        pick([data.length - bars.length + i, bars[i].close]);
      }
    });
  }
  let bars;

  function overlayFields() {
    const selection = overlay?.value;
    if (selection === "bands") return ["band_low", "sma", "band_high"];
    return selection ? [selection] : [];
  }

  function render() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height || !context) return;
    bars = data.slice(-(Number(range.value) || data.length));
    const detailed = mode.value === "candles" || mode.value === "ohlc";
    const ratio = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(4000000 / (width * height)));
    const w = Math.round(width * ratio), h = Math.round(height * ratio);
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    if (context.reset) context.reset();
    else {
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.clearRect(0, 0, w, h);
      context.lineWidth = 1;
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);

    const theme = getComputedStyle(canvas);
    const color = token => theme.getPropertyValue(token).trim();
    const top = 16, left = 12, bottom = height - 32;
    const overlays = overlayFields();
    const overlayValues = bars.flatMap(bar => overlays.map(key => bar.indicators[key])).filter(value => value !== null);
    let high = -Infinity, low = Infinity;
    for (const bar of bars) {
      high = Math.max(high, detailed || percentileChart ? bar.high : bar.close);
      low = Math.min(low, detailed || percentileChart ? bar.low : bar.close);
    }
    for (const value of overlayValues) {
      high = Math.max(high, value);
      low = Math.min(low, value);
    }
    const padding = Math.max((high - low) * .12, 1);
    context.font = "12px system-ui";
    const labelWidth = Math.max(context.measureText(format(high + padding)).width,
      context.measureText(format(low - padding)).width);
    const right = Math.max(left + 12, width - labelWidth - 16);
    const step = (right - left) / bars.length;
    const x = index => left + (index + .5) * step;
    const y = price => top + (high + padding - price) * (bottom - top) / (high - low + 2 * padding);
    const offset = data.length - bars.length;
    plot = { left, step, point: (px, py) => [
      offset + (px-left)/step - .5,
      high + padding - (py-top)*(high-low+2*padding)/(bottom-top)
    ] };

    context.textBaseline = "middle";
    context.fillStyle = color("--muted");
    context.strokeStyle = color("--line");
    for (let index = 0; index <= 3; index++) {
      const price = high + padding - index * (high - low + 2 * padding) / 3;
      const row = y(price);
      context.beginPath();
      context.moveTo(left, row);
      context.lineTo(right, row);
      context.stroke();
      context.fillText(format(price), right + 7, row);
    }
    context.fillText(bars[0].date, left, height - 13);
    if (bars.length > 1) {
      context.textAlign = "right";
      context.fillText(bars.at(-1).date, right, height - 13);
    }

    if (detailed) {
      const body = Math.min(step * .35, 13);
      bars.forEach((bar, index) => {
        const center = x(index);
        const opening = y(bar.open), closing = y(bar.close);
        context.fillStyle = context.strokeStyle = color(bar.close >= bar.open ? "--green" : "--sell-ink");
        context.beginPath();
        context.moveTo(center, y(bar.high));
        context.lineTo(center, y(bar.low));
        if (mode.value === "ohlc") {
          context.moveTo(center - body, opening);
          context.lineTo(center, opening);
          context.moveTo(center, closing);
          context.lineTo(center + body, closing);
        } else {
          context.fillRect(center - body, Math.min(opening, closing), body * 2, Math.max(1.5, Math.abs(closing - opening)));
        }
        context.stroke();
      });
    } else {
      function trace() {
        context.beginPath();
        bars.forEach((bar, index) => {
          if (index === 0) context.moveTo(x(index), y(bar.close));
          else context.lineTo(x(index), y(bar.close));
        });
      }
      if (percentileChart && bars.length > 1) {
        context.beginPath();
        context.moveTo(x(0), y(bars[0].high));
        bars.forEach((bar, index) => context.lineTo(x(index), y(bar.high)));
        for (let index = bars.length - 1; index >= 0; index--) {
          context.lineTo(x(index), y(bars[index].low));
        }
        context.closePath();
        context.fillStyle = color("--chart-fill");
        context.fill();
      }
      if (mode.value === "area" && bars.length > 1) {
        const gradient = context.createLinearGradient(0, top, 0, bottom);
        gradient.addColorStop(0, color("--chart-fill"));
        gradient.addColorStop(1, "transparent");
        trace();
        context.lineTo(x(bars.length - 1), bottom);
        context.lineTo(x(0), bottom);
        context.closePath();
        context.fillStyle = gradient;
        context.fill();
      }
      context.strokeStyle = context.fillStyle = color("--accent");
      context.lineWidth = 2;
      context.lineJoin = "round";
      if (bars.length === 1) {
        context.beginPath();
        context.arc(x(0), y(bars[0].close), 3, 0, Math.PI * 2);
        context.fill();
      } else {
        trace();
        context.stroke();
      }
    }

    context.strokeStyle = color("--chart-overlay");
    context.fillStyle = color("--chart-overlay");
    context.lineWidth = 1.5;
    overlays.forEach((key, index) => {
      const points = bars.flatMap((bar, barIndex) => bar.indicators[key] === null
        ? [] : [[x(barIndex), y(bar.indicators[key])]]);
      if (!points.length) return;
      context.beginPath();
      context.setLineDash(overlays.length === 3 && index !== 1 ? [5, 3] : []);
      context.moveTo(...points[0]);
      points.slice(1).forEach(point => context.lineTo(...point));
      context.stroke();
      if (points.length === 1) context.fillRect(points[0][0] - 2, points[0][1] - 2, 4, 4);
      context.setLineDash([]);
    });
    context.save();
    context.beginPath();
    context.rect(left, top, right-left, bottom-top);
    context.clip();
    context.strokeStyle = context.fillStyle = color("--accent");
    context.lineWidth = 2;
    for (const [a,b,type] of lines) {
      context.strokeStyle = color(type === "support" ? "--green" : type === "resistance" ? "--sell-ink" : "--accent");
      context.setLineDash(type ? [6,4] : []);
      context.beginPath();
      context.moveTo(x(a[0]-offset), y(a[1]));
      context.lineTo(x(b[0]-offset), y(b[1]));
      context.stroke();
    }
    if (start) context.fillRect(x(start[0]-offset)-3, y(start[1])-3, 6, 6);
    context.restore();
    if (selected !== null) {
      const cursor = x(selected);
      context.beginPath();
      context.strokeStyle = color("--muted");
      context.lineWidth = 1;
      context.setLineDash([4, 4]);
      context.moveTo(cursor, top);
      context.lineTo(cursor, bottom);
      context.stroke();
      context.setLineDash([]);
    }
  }

  function scheduleRender() {
    if (!frame && !document.hidden) frame = requestAnimationFrame(() => { frame=0; render(); });
  }

  function inspect(index) {
    if (!bars) return;
    const next = Math.min(bars.length - 1, Math.max(0, index));
    if (selected === next) return;
    selected = next;
    const bar = bars[next];
    const prices = percentileChart
      ? [["10th percentile", bar.low], ["Median", bar.close], ["90th percentile", bar.high]]
      : bar.open === undefined
      ? [["Equity", bar.close]]
      : [["Open", bar.open], ["High", bar.high], ["Low", bar.low], ["Close", bar.close]];
    const labels = { sma: "SMA", ema: "EMA", wma: "WMA", band_low: "Lower band", band_high: "Upper band" };
    for (const key of overlayFields()) {
      if (bar.indicators[key] !== null) prices.push([labels[key], bar.indicators[key]]);
    }
    readout.textContent = [bar.label || bar.date, ...prices.map(([label, value]) => label + " " + format(value)),
      ...(bar.volume === undefined ? [] : ["Volume " + bar.volume.toLocaleString("en-US")])].join(" · ");
    scheduleRender();
  }

  if (context && data.length) {
    toolbar.hidden = false;
    mode.addEventListener("change", scheduleRender);
    overlay?.addEventListener("change", () => {
      if (selected !== null) {
        const index = selected;
        selected = null;
        inspect(index);
      } else scheduleRender();
    });
    range.addEventListener("change", () => {
      selected = null;
      readout.textContent = "";
      scheduleRender();
    });
    let pointerFrame=0, pointerX=0;
    canvas.addEventListener("pointermove", event => {
      pointerX=event.clientX;
      if (!pointerFrame) pointerFrame=requestAnimationFrame(()=>{
        pointerFrame=0;
        if (plot) inspect(Math.floor((pointerX - canvas.getBoundingClientRect().left - plot.left) / plot.step));
      });
    });
    document.addEventListener("visibilitychange",scheduleRender);
    canvas.addEventListener("keydown", event => {
      if (bars && ["Home","End"].includes(event.key)) {
        event.preventDefault(); inspect(event.key==="Home"?0:bars.length-1); return;
      }
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      if (bars) inspect((selected ?? bars.length - 1) + (event.key === "ArrowLeft" ? -1 : 1));
    });
    new ResizeObserver(scheduleRender).observe(canvas);
    new MutationObserver(scheduleRender).observe(document.documentElement, {
      attributes: true, attributeFilter: ["data-theme"],
    });
    scheduleRender();
  }
}
