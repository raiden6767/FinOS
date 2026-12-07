const canvas = document.querySelector("[data-series]");

if (canvas) {
  const bars = JSON.parse(canvas.dataset.series);
  const context = canvas.getContext("2d");
  const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  let frame = 0;

  function render() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height || !context) return;

    const ratio = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);

    const theme = getComputedStyle(canvas);
    const top = 16;
    const bottom = height - 30;
    const left = 12;
    const high = Math.max(...bars.map(bar => bar.close));
    const low = Math.min(...bars.map(bar => bar.close));
    const padding = Math.max((high - low) * 0.1, 1);
    context.font = "12px system-ui";
    const labelWidth = Math.max(
      context.measureText(currency.format((high + padding) / 100)).width,
      context.measureText(currency.format((low - padding) / 100)).width,
    );
    const right = width - labelWidth - 16;
    const x = index => left + index * (right - left) / (bars.length - 1);
    const y = close => top + (high + padding - close) * (bottom - top) / (high - low + 2 * padding);

    context.textBaseline = "middle";
    context.fillStyle = theme.getPropertyValue("--muted");
    context.strokeStyle = theme.getPropertyValue("--line");
    for (let index = 0; index <= 3; index++) {
      const price = high + padding - index * (high - low + 2 * padding) / 3;
      const row = y(price);
      context.beginPath();
      context.moveTo(left, row);
      context.lineTo(right, row);
      context.stroke();
      context.fillText(currency.format(price / 100), right + 7, row);
    }

    context.fillText(bars[0].date, left, height - 12);
    context.textAlign = "right";
    context.fillText(bars.at(-1).date, right, height - 12);
    context.strokeStyle = theme.getPropertyValue("--green");
    context.lineWidth = 2;
    context.lineJoin = "round";
    context.beginPath();
    bars.forEach((bar, index) => {
      if (index === 0) context.moveTo(x(index), y(bar.close));
      else context.lineTo(x(index), y(bar.close));
    });
    context.stroke();
  }

  function scheduleRender() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(render);
  }

  new ResizeObserver(scheduleRender).observe(canvas);
  new MutationObserver(scheduleRender).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  scheduleRender();
}
