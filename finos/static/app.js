const ticket = document.querySelector("[data-trade]");

if (ticket) {
  const price = Number(ticket.dataset.price);
  const cash = Number(ticket.dataset.cash);
  const holding = Number(ticket.dataset.holding);
  const feeBps = Number(ticket.dataset.feeBps);
  const quantity = ticket.elements.units;
  const side = ticket.elements.side;
  const totalOutput = ticket.querySelector("[data-total]");
  const afterOutput = ticket.querySelector("[data-after]");
  const feeOutput = ticket.querySelector("[data-fee]");
  const preview = ticket.querySelector(".order-estimate");
  const formatter = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

  function updatePreview() {
    const amount = Number(quantity.value);
    quantity.setCustomValidity(quantity.value && (amount < 0.001 || amount > 10000)
      ? "Enter a quantity from 0.001 to 10,000."
      : "");
    if (!quantity.value || !quantity.validity.valid) {
      totalOutput.value = "—";
      afterOutput.value = "—";
      feeOutput.value = "—";
      return;
    }

    const units = Math.round(amount * 1000);
    const total = price * units / 1000;
    const buying = side.value === "buy";
    const fee = Math.floor((total * feeBps + 5000) / 10000);
    const remaining = cash + (buying ? -total : total) - fee;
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
