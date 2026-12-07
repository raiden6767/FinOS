const ticket = document.querySelector("[data-trade]");

if (ticket) {
  const price = Number(ticket.dataset.price);
  const cash = Number(ticket.dataset.cash);
  const holding = Number(ticket.dataset.holding);
  const quantity = ticket.elements.units;
  const side = ticket.elements.side;
  const totalOutput = ticket.querySelector("[data-total]");
  const afterOutput = ticket.querySelector("[data-after]");
  const formatter = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

  function updatePreview() {
    if (!quantity.value || !quantity.validity.valid) {
      totalOutput.value = "—";
      afterOutput.value = "—";
      return;
    }

    const units = Math.round(Number(quantity.value) * 1000);
    const total = price * units / 1000;
    const buying = side.value === "buy";
    const remaining = cash + (buying ? -total : total);
    totalOutput.value = formatter.format(total / 100);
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
}
