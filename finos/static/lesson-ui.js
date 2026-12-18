// Construct plain DOM nodes only. Provider text never supplies HTML, URLs or scripts.
window.lessonUI = (() => {
  const node=(name,text)=>Object.assign(document.createElement(name),{textContent:text});
  function inline(el,str) {
    for(const part of str.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|\\\(.+?\\\))/g)){
      if(part.startsWith('**') && part.endsWith('**') && part.length>4) el.append(node('strong',part.slice(2,-2)));
      else if(part.startsWith('`') && part.endsWith('`') && part.length>2) el.append(node('code',part.slice(1,-1)));
      else if(part.startsWith('\\(') && part.endsWith('\\)')) el.append(node('code',math(part.slice(2,-2))));
      else el.append(part);
    }
  }
  function math(s){
    return s.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g,'($1) ÷ ($2)').replace(/\\times|\\cdot/g,'×').replace(/\\div/g,'÷').replace(/\\(?:text|mathrm)\{([^{}]+)\}/g,'$1').replace(/\\%/g,'%').replace(/\^2\b/g,'²').replace(/\^3\b/g,'³');
  }
  function format(el,text){
    const lines=text.split('\n');
    const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(v=>v.trim());
    el.replaceChildren();
    for(let i=0;i<lines.length;i++){
      const line=lines[i];
      if(line.includes('|') && lines[i+1]?.includes('|') && cells(lines[i+1]).every(v=>/^:?-{3,}:?$/.test(v))){
        const wrap=node('div',''),table=node('table','');
        wrap.className='table-wrap';wrap.tabIndex=0;
        const append=(line,tag)=>{
          const tr=node('tr','');
          for(const cell of cells(line)){
            const td=node(tag,'');inline(td,cell);tr.append(td);
          }
          table.append(tr);
        };
        append(line,'th');i++;
        while(lines[i+1]?.includes('|'))append(lines[++i],'td');
        wrap.append(table);el.append(wrap);
      }else if(/^#{1,4} /.test(line))el.append(node('strong',line.replace(/^#+ /,'')));
      else if(/^\$\$.*\$\$$/.test(line))el.append(node('code',math(line.slice(2,-2))));
      else inline(el,line.replace(/^[-*] /,'• '));
      if(i<lines.length-1)el.append('\n');
    }
  }
  function visual(step){
    const fund=step.title==='Mutual funds';
    const details=node('details','');
    details.className='worked-chart';
    details.append(node('summary',fund?'Explore fund value':'Explore a gain or loss'));
    const label=node('label',fund?'Fund value after debts (₹)':'Change on $100 (%)');
    const slider=Object.assign(node('input',''),{type:'range',min:fund?500:-50,max:fund?2000:50,step:fund?50:1,value:fund?1200:10});
    const graph=node('div',''),output=node('output','');
    graph.className='mini-bars';
    function update(){
      const n=Number(slider.value),end=fund?n:100+n;
      graph.replaceChildren();
      for(const v of [fund?1000:100,end]){
        const bar=node('meter','');bar.min=0;bar.max=fund?2000:150;bar.value=v;
        bar.setAttribute('aria-label',graph.children.length?'After':'Before');
        graph.append(bar);
      }
      output.textContent=fund?'₹'+n+' ÷ 100 units = ₹'+(n/100).toFixed(2)+' per unit':'$100 × (1 + '+n+'/100) = $'+end;
    }
    slider.oninput=update;update();label.append(slider);details.append(label,node('small','Before / after'),graph,output);
    return details;
  }
  const dock=document.querySelector('#coach');
  if(dock){
    const expand=dock.querySelector('[data-expand-tutor]');
    expand.onclick=()=>{
      const full=dock.classList.toggle('tutor-full');
      expand.textContent=full?'Restore':'Full screen';
      expand.setAttribute('aria-pressed',String(full));
    };
    const grip=node('div','');grip.className='tutor-grip';grip.tabIndex=0;
    grip.setAttribute('role','separator');grip.setAttribute('aria-orientation','vertical');
    grip.setAttribute('aria-label','Tutor width');
    dock.append(grip);
    const resize=value=>{
      const width=Math.min(innerWidth,Math.max(440,Math.round(value)));
      dock.style.setProperty('--tutor-width',width+'px');
      grip.setAttribute('aria-valuenow',Math.round(width/innerWidth*100));
    };
    grip.setAttribute('aria-valuenow',Math.round(Math.min(innerWidth,544)/innerWidth*100));
    grip.onpointerdown=e=>grip.setPointerCapture(e.pointerId);
    grip.onpointermove=e=>{if(grip.hasPointerCapture(e.pointerId))resize(innerWidth-e.clientX);};
    grip.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();resize(dock.offsetWidth+(e.key==='ArrowLeft'?32:-32));
    }};
    const filter=document.querySelector('#library-filter');
    if(filter)filter.oninput=()=>{
      let hits=0;
      for(const row of document.querySelectorAll('[data-saved-topic]')){
        row.hidden=!row.dataset.savedTopic.toLowerCase().includes(filter.value.trim().toLowerCase());
        if(!row.hidden) hits++;
      }
      document.querySelector('#library-empty').hidden=!!hits;
    };
  }
  // Local rolling diagnostics, with no requests, message content or browsing history.
  if(window.PerformanceObserver && PerformanceObserver.supportedEntryTypes?.includes('longtask')){
    const stats=node('small','');stats.className='tutor-health';
    const controls=document.querySelector("[data-browser-health]");
    if(controls){
      const panel=node('details','');panel.className='tutor-metrics';
      const summary=node('summary','Performance');
      panel.append(summary,stats);controls.after(panel);
    }
    let count=0,peak=0;
    try{
      count=Number(sessionStorage.getItem("finos.longTasks"))||0;
      peak=Number(sessionStorage.getItem("finos.peakTask"))||0;
    }catch{}
    const update=()=>{
      if(controls)stats.textContent=count+' browser tasks over 50 ms in this tab · longest '+Math.round(peak)+' ms';
    };
    update();
    new PerformanceObserver(list=>{
      for(const task of list.getEntries()){count++;peak=Math.max(peak,task.duration);}
      try{
        sessionStorage.setItem("finos.longTasks",String(count));
        sessionStorage.setItem("finos.peakTask",String(peak));
      }catch{}
      update();
    }).observe({type:'longtask',buffered:true});
  }
  return {format,visual};
})();
