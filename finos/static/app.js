const ticket = document.querySelector("[data-trade]");

if (ticket) {
  const price = Number(ticket.dataset.price);
  const cash = Number(ticket.dataset.cash);
  const holding = Number(ticket.dataset.holding);
  const feeBps = Number(ticket.dataset.feeBps);
  const quantity = ticket.elements.units;
  const side = ticket.elements.side;
  const orderType = ticket.elements.order_type;
  const limitField = ticket.querySelector("[data-limit-field]");
  const limit = ticket.elements.limit_price;
  const stop = ticket.elements.stop_price;
  const stopField = ticket.querySelector("[data-stop-field]");
  const stopHelp = ticket.querySelector("[data-stop-help]");
  const totalOutput = ticket.querySelector("[data-total]");
  const afterOutput = ticket.querySelector("[data-after]");
  const feeOutput = ticket.querySelector("[data-fee]");
  const preview = ticket.querySelector(".order-estimate");
  const formatter = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

  function updatePreview() {
    const warning = ticket.querySelector("[data-exposure]");
    if (warning) warning.hidden = true;
    const amount = Number(quantity.value);
    const usingLimit = orderType.value === "limit" || orderType.value === "stop_limit";
    const usingStop = orderType.value.startsWith("stop_");
    const limitPrice = Math.round(Number(limit.value) * 100);
    const stopPrice = Math.round(Number(stop.value) * 100);
    limitField.hidden = !usingLimit;
    limit.required = usingLimit;
    limit.disabled = !usingLimit;
    stopField.hidden = stopHelp.hidden = !usingStop;
    stop.required = usingStop;
    stop.disabled = !usingStop;
    quantity.setCustomValidity(quantity.value && (amount < 0.001 || amount > 10000)
      ? "Enter a quantity from 0.001 to 10,000."
      : "");
    if (!quantity.value || !quantity.validity.valid || (usingLimit && (!limit.validity.valid || limitPrice <= 0))
        || (usingStop && (!stop.validity.valid || stopPrice <= 0))) {
      totalOutput.value = "—";
      afterOutput.value = "—";
      feeOutput.value = "—";
      return;
    }

    const units = Math.round(amount * 1000);
    const buying = side.value === "buy";
    const waiting = usingStop || (usingLimit && (buying ? price > limitPrice : price < limitPrice));
    const estimatePrice = waiting ? (usingLimit ? limitPrice : stopPrice) : price;
    const total = Math.floor((estimatePrice * units + 500) / 1000);
    const fee = Math.floor((total * feeBps + 5000) / 10000);
    const remaining = buying ? cash - total - fee : waiting ? cash : cash + total - fee;
    if (warning && buying && total + fee > cash / 4) {
      warning.hidden = false;
      warning.textContent = "Large purchase · Over a quarter of available cash. A 10% fall would cost about " + formatter.format(total / 1000) + " before fees at this estimate. Try reducing the quantity.";
    }
    totalOutput.value = formatter.format(total / 100);
    feeOutput.value = formatter.format(fee / 100);
    if (buying && remaining < 0) {
      afterOutput.value = "Insufficient cash";
    } else if (!buying && units > holding) {
      afterOutput.value = "Insufficient units";
    } else {
      afterOutput.value = formatter.format(remaining / 100);
    }
  }

  ticket.addEventListener("input", updatePreview);
  ticket.addEventListener("change", updatePreview);
  updatePreview();
  preview.hidden = false;
}
