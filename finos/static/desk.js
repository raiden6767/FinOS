(() => {
  const desk = document.querySelector('#desk');
  const panels = [...desk.children];
  const view = new URL(location.href);
  const single = panels.find(p=>p.id===view.searchParams.get('panel'));
  if (single) {
    document.body.classList.add('single-panel');
    single.classList.add('detached');
    const back = document.createElement('a');
    view.searchParams.delete('panel');
    back.href = view.href;
    back.textContent = 'Return to full desk';
    single.prepend(back);
  } else {
    for (const panel of panels) {
      const link = document.createElement('a');
      view.searchParams.set('panel',panel.id);
      view.hash = panel.id;
      link.href = view.href;
      link.target = '_blank';
      link.rel = 'noopener';
      link.textContent = 'Detach ↗';
      link.setAttribute('aria-label','Detach '+panel.querySelector('h2').textContent);
      panel.prepend(link);
    }
  }
  const layout = document.querySelector('#layout');
  const prefix = 'finos.desk.' + desk.dataset.owner + '.';
  const restore = () => {
    let sizes = [];
    try {
      localStorage.setItem(prefix+'current',layout.value);
      sizes = JSON.parse(localStorage.getItem(prefix+layout.value)) || [];
    } catch {}
    panels.forEach((panel,i) => {
      panel.style.width = sizes[i]?.[0] || '';
      panel.style.height = sizes[i]?.[1] || '';
    });
  };
  try {
    const last = localStorage.getItem(prefix+'current');
    if ([...layout.options].some(o=>o.value===last)) layout.value = last;
  } catch {}
  layout.onchange = restore;
  restore();
  const save = document.querySelector('#save-layout');
  save.onclick = () => {
    try {
      localStorage.setItem(prefix+layout.value,JSON.stringify(panels.map(p=>[p.style.width,p.style.height])));
      save.textContent='Saved';
    } catch { save.textContent='Storage unavailable'; }
    setTimeout(()=>save.textContent='Save sizes',1500);
  };
  document.querySelector('#restore-layout').onclick = () => {
    try { localStorage.removeItem(prefix+layout.value); } catch {}
    restore();
  };
  const focus = document.querySelector('[data-focus]');
  focus.onclick = () => {
    const active = document.body.classList.toggle('desk-focus');
    focus.textContent = active ? 'Exit focus · F8' : 'Focus charts · F8';
    focus.scrollIntoView({block:'nearest'});
  };
  document.addEventListener('keydown',e=>{
    if (!single && e.key==='F8' && !document.querySelector('dialog[open]')) { e.preventDefault(); focus.click(); }
  });
  const cursor = document.querySelector('#cursor');
  if (!cursor) return;
  const daily = JSON.parse(cursor.dataset.series);
  let series = daily;
  const scale = document.querySelector('#timescale');
  const status = document.querySelector('#chart-status');
  const cache = new Map();
  scale.onchange = async () => {
    const period = scale.value;
    scale.disabled = true;
    status.textContent = '';
    try {
      if (period==='1D') series = daily;
      else {
        const cached = cache.get(period);
        if (!cached || Date.now()-cached.time>15000) {
          const response = await fetch('/api/market/'+encodeURIComponent(scale.dataset.symbol)+'/candles?tf='+period);
          if (!response.ok) throw Error();
          const result = await response.json();
          if (!Array.isArray(result.data) || result.data.length<2) throw Error();
          cache.set(period,{data:result.data,time:Date.now()});
        }
        series = cache.get(period).data;
        status.textContent = 'Simulated intraday snapshot · latest bar may be incomplete';
      }
    } catch {
      scale.value = '1D';
      series = daily;
      status.textContent = 'Intraday data unavailable. Showing session closes.';
    } finally {
      scale.disabled = false;
      cursor.max = series.length-1;
      cursor.value = cursor.max;
      cursor.oninput();
    }
  };
  cursor.oninput = () => {
    const end = Number(cursor.value)+1;
    const mark = series[end-1];
    document.querySelector('#readout').textContent = mark.date+' · $'+(mark.close/100).toFixed(2);
    for (const canvas of desk.querySelectorAll('canvas')) {
      const values = series.slice(Math.max(0,end-Number(canvas.dataset.period)),end).map(b=>b.close);
      const low = Math.min(...values), high = Math.max(...values);
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0,0,760,210);
      ctx.strokeStyle='#ffdf36';
      ctx.lineWidth=4;
      ctx.beginPath();
      values.forEach((v,i)=>ctx.lineTo(5+750*i/(values.length-1),high===low?105:200-190*(v-low)/(high-low)));
      ctx.stroke();
      canvas.nextElementSibling.textContent = values.length+' closes · Low $'+(low/100).toFixed(2)+' · High $'+(high/100).toFixed(2)+' · Change '+((mark.close/values[0]-1)*100).toFixed(2)+'%';
    }
  };
  cursor.oninput();
})();
