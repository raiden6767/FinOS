const activeTool = document.querySelector(".academy-links [aria-current]");
if (activeTool) activeTool.parentElement.scrollLeft = Math.max(0, activeTool.offsetLeft - activeTool.parentElement.offsetLeft - 24);
const rulesForm = document.querySelector("#rules");
if (rulesForm) {
  const preview = () => {
    const field = name => rulesForm.elements.namedItem(name);
    const selected = name => field(name).selectedOptions[0].textContent;
    const condition = side => selected(side+"_indicator")+" "+selected(side+"_operator").toLowerCase()+" "+field(side+"_threshold").value;
    document.querySelector("#summary").textContent =
      "Buy with "+field("allocation").value+"% of cash when "+condition("entry")+
      ". Sell when "+condition("exit")+(Number(field("stop").value) ? " or at a "+field("stop").value+"% closing loss." : ".");
  };
  rulesForm.addEventListener("input",preview);
  preview();
}
