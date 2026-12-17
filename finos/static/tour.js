// First-visit quick tour. Shown once per browser; dismiss with Skip or finish.
(() => {
  const box = document.getElementById("tour");
  if (!box || localStorage.getItem("finos-tour")) return;
  const steps = [
    "1 of 4 · New to trading? Start with Learn. In Markets, open a company to see its price and practice order form.",
    "2 of 4 · Press Advance market to move through the four sessions. Prices change and your orders can fill.",
    "3 of 4 · Portfolio shows what you own, your profit and loss, and your risk. Options and Short selling are under Instruments.",
    "4 of 4 · Press the Info button on any page for step-by-step guidance, or open Learn for short lessons.",
  ];
  let i = 0;
  const text = box.querySelector("[data-tour-text]"), next = box.querySelector("[data-tour-next]");
  const done = () => {
    localStorage.setItem("finos-tour", "1");
    box.hidden = true;
    document.getElementById("content").focus();
  };
  const show = () => { text.textContent = steps[i]; next.textContent = i === steps.length - 1 ? "Done" : "Next"; };
  next.addEventListener("click", () => { i === steps.length - 1 ? done() : (i++, show()); });
  box.querySelector("[data-tour-skip]").addEventListener("click", done);
  box.addEventListener("keydown", event => {
    if (event.key === "Escape") done();
  });
  show();
  box.hidden = false;
  box.focus();
})();
