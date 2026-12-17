(() => {
  const quiet = () => matchMedia("(prefers-reduced-motion: reduce)").matches || document.documentElement.dataset.motion==="paused";
  const makeButton=(label,fn)=>{
    const b=document.createElement("button");
    b.type="button"; b.className="secondary"; b.textContent=label; b.onclick=fn;
    return b;
  };
  const store=(key,value)=>{
    try { if(value!==undefined) localStorage.setItem(key,value); return localStorage.getItem(key); } catch {return null;}
  };
  const chart=document.querySelector("[data-chart]");
  const full=chart?.querySelector("[data-full]");
  if(full) {
    full.onclick=async()=>{
      if(document.fullscreenElement) await document.exitFullscreen();
      else if(chart.requestFullscreen) await chart.requestFullscreen();
      else chart.classList.toggle("expanded");
      full.textContent=chart.classList.contains("expanded")||document.fullscreenElement?"Exit full screen":"Full screen";
    };
    document.addEventListener("fullscreenchange",()=>{full.textContent=document.fullscreenElement?"Exit full screen":"Full screen";});
  }
  document.addEventListener("keydown",event=>{
    if(event.ctrlKey||event.altKey||event.metaKey||event.target.closest("input,textarea,select,dialog,[contenteditable]"))return;
    if(event.key==="f" && full)full.click();
    if(event.key==="Escape" && chart?.classList.contains("expanded"))full.click();
    if(event.shiftKey&&event.key==="L")location.assign("/learn/workshop/plan");
    if(event.shiftKey&&event.key==="M")location.assign("/markets");
  });
  const grid=document.querySelector('[data-drag="overview"]');
  if(grid){
    const choose=makeButton("Customize layout",()=>{options.hidden=!options.hidden;});
    const options=document.createElement("div");
    options.className="layout-controls";options.hidden=true;
    grid.before(choose,options);
    for(const el of grid.querySelectorAll("section[data-id]")){
      const key="finos-visible-"+el.dataset.id;
      const label=document.createElement("label"), box=document.createElement("input");
      box.type="checkbox";box.checked=store(key)!=="no";el.hidden=!box.checked;
      box.onchange=()=>{el.hidden=!box.checked;store(key,box.checked?"yes":"no");};
      label.append(box,el.querySelector("h2")?.textContent||el.getAttribute("aria-label"));
      options.append(label);
    }
  }
  const layout=document.querySelector(".trade-layout");
  if(layout){
    const slider=document.createElement("input"),label=document.createElement("label");
    slider.type="range";slider.min=40;slider.max=70;slider.value=store("panel-width")||60;
    label.className="panel-width";label.append("Chart / ticket split",slider);layout.before(label);
    slider.oninput=()=>{layout.style.setProperty("--split",slider.value+"%");store("panel-width",slider.value);};
    slider.oninput();
  }
  const alloc=[...document.querySelectorAll("[data-amount]")];
  if(alloc.length){
    const output=document.createElement("output");output.className="allocation-detail";
    alloc.at(-1).after(output);
    for(const el of alloc){
      el.onclick=el.onfocus=el.onmouseenter=()=>{output.textContent=el.firstElementChild.textContent+" · "+el.dataset.amount+" · "+el.lastElementChild.textContent;};
      el.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();el.click();}};
    }
    alloc[0].click();
  }
  const depth=[...document.querySelectorAll("[data-depth]")];
  const max=Math.max(1,...depth.map(el=>Number(el.dataset.depth)));
  depth.forEach(el=>el.style.setProperty("--depth",el.dataset.depth/max*100+"%"));
  if(!quiet()){
    document.querySelectorAll("[data-pnl]").forEach(el=>{
      const last=el.textContent, t=performance.now();
      const frame=now=>{
        const f=Math.min(1,Math.max(0,(now-t)/550));
        el.textContent=f===1?last:(el.dataset.pnl/100*(1-(1-f)**3)).toLocaleString("en-US",{style:"currency",currency:"USD"});
        if(f<1)requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    });
    if(location.pathname==="/markets" && document.querySelector(".session-steps") && !document.querySelector(".tour:not([hidden])")){
      const banner=document.createElement("div");banner.className="opening-bell";
      banner.textContent="FinOS   /   "+document.querySelector(".market-heading p").textContent;
      document.body.append(banner);setTimeout(()=>banner.remove(),1550);
    }
  }
  const coach=document.querySelector("#coach");
  if(coach){
    const bar=Object.assign(document.createElement("div"),{className:"coach-tools"});coach.querySelector(".coach-form").before(bar);
    const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(Speech){
      bar.append(makeButton("Dictate",()=>{
        if(!confirm("Your browser may send audio to its speech service. Start dictation?"))return;
        const rec=new Speech();rec.onresult=e=>{coach.querySelector("[name=message]").value=e.results[0][0].transcript.slice(0,600);};
        rec.onerror=()=>alert("Dictation unavailable. Type your question instead.");rec.start();
      }));
    }
    if(window.speechSynthesis) {
      bar.append(makeButton("Read answer",()=>{
        speechSynthesis.cancel();
        speechSynthesis.speak(new SpeechSynthesisUtterance([...coach.querySelectorAll("li.tutor")].at(-1).textContent));
      }),makeButton("Stop audio",()=>speechSynthesis.cancel()));
      coach.addEventListener("close",()=>speechSynthesis.cancel());
    }
  }
})();
document.querySelectorAll("[data-stage]").forEach(button=>{
  button.onclick=()=>{
    document.querySelectorAll("[data-flow]").forEach((panel,i)=>panel.open=i===Number(button.dataset.stage));
  };
});
const activeWorkshop = document.querySelector('[aria-label="Workshop"] [aria-current]');
if(activeWorkshop) activeWorkshop.parentElement.scrollLeft = Math.max(0,activeWorkshop.offsetLeft-32);
