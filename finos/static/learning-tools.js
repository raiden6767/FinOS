(() => {
  const generate = document.querySelector('#generate-session');
  if (generate) {
    generate.onsubmit = event => {
      if (generate.ariaBusy === 'true') { event.preventDefault(); return; }
      generate.ariaBusy = 'true';
      const dots = document.createElement('span');
      dots.className = 'tutor-dots';
      dots.setAttribute('aria-label','Waiting for tutor');
      dots.setAttribute('role','status');
      for (let i=0;i<3;i++) dots.append(document.createElement('i'));
      event.submitter?.append(dots);
    };
    window.addEventListener('pageshow',()=>{
      generate.ariaBusy = 'false';
      generate.querySelector('.tutor-dots')?.remove();
    });
  }
  const calc = document.querySelector('#inline-growth');
  if (calc) {
    const update = () => {
      const {principal,rate,years,balance} = calc.elements;
      balance.value = calc.checkValidity()
        ? (Number(principal.value)*(1+Number(rate.value)/100)**Number(years.value)).toLocaleString(undefined,{maximumFractionDigits:2})
        : 'Check your assumptions';
    };
    calc.oninput = update;
    calc.onsubmit = e=>e.preventDefault();
    update();
  }
  const estimate = document.querySelector('[data-estimate]');
  if (estimate) {
    const input = document.querySelector('.coach-form textarea');
    input.addEventListener('input',()=>{
      const tokens = Math.ceil(input.value.length/4)+1500;
      estimate.textContent = input.value ? '≈ USD '+(tokens*Number(estimate.dataset.estimate)/1e6).toFixed(5)+' at your blended rate. Assumes 1,500 tokens beyond your question. Files, reasoning and tool calls can add more.' : '';
    });
  }
  const links = document.querySelector('.school-nav[aria-label="Learning labs"]');
  if (!links) return;
  const key = 'finos.lastLab.'+links.dataset.learner;
  try {
    const current = links.querySelector('[aria-current="page"]');
    if (current) localStorage.setItem(key,current.pathname);
    else {
      const path = localStorage.getItem(key);
      const last = [...links.querySelectorAll('a')].find(a=>a.pathname===path);
      if (last) {
        const resume = last.cloneNode(true);
        resume.textContent = 'Resume · '+last.textContent;
        resume.className = 'button secondary';
        links.before(resume);
      }
    }
  } catch {}
})();
