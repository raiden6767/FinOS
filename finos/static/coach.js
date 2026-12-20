// AI tutor dock: page-aware chat plus an optional hint after each trade. Text is always inserted as text.
(() => {
  const dock = document.querySelector("#coach");
  if (!dock) return;
  // Wheel events over fixed controls have no scrollable ancestor inside the dock.
  function containWheel(panel) {
    panel.addEventListener("wheel", event => {
      if (event.ctrlKey || !event.deltaY) return;
      for (let node = event.target; panel.contains(node); node = node.parentElement) {
        if (node.scrollHeight <= node.clientHeight ||
            !/^(auto|scroll)$/.test(getComputedStyle(node).overflowY)) continue;
        const available = event.deltaY < 0
          ? node.scrollTop
          : node.scrollHeight - node.clientHeight - node.scrollTop;
        if (available > 0) return;
      }
      event.preventDefault();
    }, { passive: false });
  }
  containWheel(dock);
  const log = dock.querySelector(".coach-log"), form = dock.querySelector(".coach-form"), input = form.elements.message;
  const hint = document.querySelector(".coach-hint"), turns = [];
  // On mobile, the keyboard can shrink the visual viewport without changing 100dvh.
  const viewport = window.visualViewport;
  if (viewport) {
    const fitViewport = () => {
      if (viewport.scale !== 1) {
        dock.style.removeProperty("--tutor-viewport-height");
        dock.style.removeProperty("--tutor-viewport-top");
        return;
      }
      dock.style.setProperty("--tutor-viewport-height", `${Math.floor(viewport.height)}px`);
      dock.style.setProperty("--tutor-viewport-top", `${Math.max(0, viewport.offsetTop)}px`);
    };
    viewport.addEventListener("resize", fitViewport);
    viewport.addEventListener("scroll", fitViewport);
    fitViewport();
  }
  function revealInLog(node, align = "nearest") {
    const bounds = node.getBoundingClientRect(), frame = log.getBoundingClientRect();
    if (align === "start" || bounds.top < frame.top) log.scrollTop += bounds.top - frame.top - 8;
    else if (bounds.bottom > frame.bottom) log.scrollTop += Math.min(bounds.top - frame.top, bounds.bottom - frame.bottom + 8);
  }
  const nearEnd = el => el.scrollHeight - el.clientHeight - el.scrollTop <= 32;
  const pinToEnd = el => { el.scrollTop = el.scrollHeight; };
  const add = (role, text, forceFollow = false) => {
    const follow = forceFollow || nearEnd(log);
    const li = Object.assign(document.createElement("li"), { className: role, textContent: text });
    if (log.childElementCount >= 60) log.firstElementChild.remove();
    log.append(li);
    if (follow) pinToEnd(log);
    return li;
  };
  const call = async (url, fields, controller = new AbortController()) => {
    const {attachments=[],...params}=fields;
    const body = attachments.length ? new FormData() : new URLSearchParams();
    for(const [key,value] of Object.entries({csrf:dock.dataset.csrf,...params})) body.append(key,value);
    attachments.forEach(file=>body.append("attachments",file));
    const timer = setTimeout(() => controller.abort(), 100000);
    try {
      const r = await fetch(url, { method: "POST", body, signal: controller.signal });
      return await r.json().catch(() => ({ error: r.status === 400 ? "This page expired. Reload it and ask again." : `The server returned an unexpected reply (HTTP ${r.status}).` }));
    } catch {
      if(controller.signal.aborted) return {error:"Request stopped or timed out."};
      return { error: "The tutor connection was interrupted. Try again or use Study partner offline." };
    } finally { clearTimeout(timer); }
  };
  document.querySelector("[data-coach-open]").addEventListener("click", () => { dock.showModal(); input.focus({preventScroll:true}); });
  const make = (tag, props) => Object.assign(document.createElement(tag), props);
  function dots(node) {
    const indicator=make("span",{className:"tutor-dots"});
    indicator.setAttribute("role","status");
    indicator.setAttribute("aria-label","Waiting for tutor");
    indicator.append(make("i"),make("i"),make("i"));
    node.replaceChildren(indicator);
  }
  function picker(parent) {
    const field=parent.elements.attachments, list=parent.querySelector(".tutor-files");
    let picked=[];
    function render(error="") {
      const transfer=new DataTransfer();
      list.replaceChildren();
      picked.forEach((file,index)=>{
        transfer.items.add(file);
        const chip=make("span"), remove=make("button",{type:"button",textContent:"×"});
        remove.setAttribute("aria-label","Remove "+file.name);
        remove.onclick=()=>{ picked.splice(index,1); render(); field.focus(); };
        chip.append(make("b",{textContent:file.name}),remove);
        list.append(chip);
      });
      field.files=transfer.files;
      if(picked.length) list.append(make("small",{textContent:"Shared with your model for this message only. Images require vision support."}));
      if(error) list.append(make("small",{textContent:error,role:"alert"}));
    }
    function select(files) {
      const next=picked.concat(Array.from(files));
      if(next.length>3 || next.reduce((n,f)=>n+f.size,0)>4194304) return render("Choose up to 3 files totaling 4 MB.");
      if(next.some(f=>!f.size || !/\.(pdf|docx|xlsx|txt|md|csv|tsv|json|png|jpe?g)$/i.test(f.name))) return render("Choose a nonempty document, spreadsheet, text file, PNG or JPEG.");
      picked=next;
      render();
    }
    field.onchange=()=>select(field.files);
    parent.ondragover=e=>{ e.preventDefault(); };
    parent.ondrop=e=>{ e.preventDefault(); select(e.dataTransfer.files); };
    parent.onpaste=e=>{ if(e.clipboardData.files.length) {e.preventDefault(); select(e.clipboardData.files);} };
    return {files:()=>picked.slice(),clear:()=>{picked=[]; render();},select};
  }
  const uploads=picker(form);
  const lesson=document.querySelector("#lesson-chat");
  if(lesson) {
    picker(lesson);
    lesson.onsubmit=()=>{
      lesson.querySelector("button[type=submit]").hidden=true;
      dots(lesson.querySelector(".lesson-wait"));
    };
    window.addEventListener("pageshow",()=>{
      lesson.querySelector("button[type=submit]").hidden=false;
      lesson.querySelector(".lesson-wait").replaceChildren();
    });
  }
  input.onkeydown=e=>{
    if(e.key==="Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  };
  const dismiss = row => {
    const button = make("button", { type: "button", className: "secondary", textContent: "Dismiss" });
    button.onclick = () => row.remove();
    return button;
  };
  const proposal = ({ label, token, reset, direct }) => {
    const follow = nearEnd(log);
    const row = add("tutor", label);
    const confirm = make("form", { method: "post", action: dock.dataset.confirm, className: "coach-actions" });
    for (const [name, value] of Object.entries({ token, csrf: dock.dataset.csrf })) {
      confirm.append(make("input", { type: "hidden", name, value }));
    }
    if (reset) confirm.append(make("input", {name:"confirm", placeholder:"Type RESET", required:true, pattern:"RESET", autocomplete:"off", ariaLabel:"Type RESET to confirm"}));
    const submit = make("button", { type: "submit", textContent: reset ? "Confirm reset" : "Confirm virtual action" });
    confirm.append(submit, dismiss(row));
    confirm.onsubmit = () => { submit.disabled = true; };
    row.append(confirm);
    if (direct && !reset) confirm.requestSubmit();
    if (follow) pinToEnd(log);
  };

  const $ = selector => document.querySelector(selector);
  const button = (parent, text, click) => {
    const follow = nearEnd(log);
    const b = make("button",{type:"button",className:"secondary",textContent:text,onclick:click});
    let actions=parent.querySelector(".reply-actions");
    if (!actions) {
      actions=make("div",{className:"reply-actions"});
      parent.append(actions);
    }
    actions.append(b);
    if (follow) pinToEnd(log);
  };
  const stop = $("[data-stop]");
  let current;
  async function task(url, fields) {
    if (current) return { error:"Finish the current task first." };
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), x=>x.toString(16).padStart(2,"0")).join("");
    current = id;
    const row = add("tutor","");
    dots(row);
    const send=form.querySelector("button[type=submit]");
    send.disabled=true;

    form.setAttribute("aria-busy","true");
    const endpoint = "/agent/run/"+id;
    const controller=new AbortController();
    stop.hidden = false;
    stop.onclick = () => {
      controller.abort();
      if (!fields.attachments?.length) call(endpoint,{});
    };
    try { return await call(url,{...fields,task_id:id},controller); }
    finally {
      current=null; stop.hidden=true; row.remove();
      send.disabled=false; form.removeAttribute("aria-busy");
    }
  }
  const depth = dock.querySelector("[data-depth]");
  depth.value = document.documentElement.dataset.depthDefault || "auto";

  function showLesson(step, row=add("tutor","")) {
    row.classList.add("lesson-step");
    row.dataset.activeStep="true";
    try {sessionStorage.setItem(storageKey+"-lesson",step.resume_key);} catch {}
    const source = step.generated ? "AI lesson · Verify examples" : "FinOS lesson";
    row.replaceChildren(
      make("small",{textContent:source+" · "+step.number+" of "+step.total}),
      make("progress",{value:step.number,max:step.total,ariaLabel:"Lesson step"}),
      make("strong",{textContent:step.title+" · "+step.heading}),
      make("span",{textContent:(step.simplified?"One idea at a time\n":"")+step.explanation}),
      make("strong",{textContent:step.question})
    );
    const support=make("div",{className:"step-tools"});
    const ask=make("details"),question=make("input",{maxLength:500,placeholder:"What is confusing?",required:true,ariaLabel:"Question about this step"});
    const questionForm=make("form",{className:"stack"});
    const response=make("div",{role:"status"});
    const send=make("button",{type:"submit",textContent:"Ask tutor"});
    questionForm.append(question,send);
    ask.append(make("summary",{textContent:"Ask about this step"}),questionForm,response);
    support.append(ask,lessonUI.visual(step));
    questionForm.onsubmit=async event=>{
      event.preventDefault();
      if(current || !question.value.trim()) return;
      send.disabled=true; dots(response);
      const reply=await call("/tutor/lesson-question",{token:step.token,question:question.value.trim()});
      send.disabled=false;
      lessonUI.format(response,reply.answer||reply.error||"Could not load an answer.");
    };
    row.append(support);
    step.choices.forEach((choice,pick)=>button(row,choice,async()=>{
      if(current) return;
      const options=row.querySelectorAll("button");
      options.forEach(b=>b.disabled=true);
      const result=await call("/tutor/lesson-check",{token:step.token,pick});
      if(result.error){
        options.forEach(b=>b.disabled=false);
        add("tutor",result.error);
        return;
      }
      delete row.dataset.activeStep;
      row.querySelectorAll(".reply-actions button")[pick].setAttribute("aria-pressed","true");
      const note=add("tutor",(result.correct?"Correct. ":"The answer is "+result.answer+". ")+result.why);
      if(result.hint){
        note.append(make("p",{textContent:result.hint}),make("p",{textContent:result.example}));
        const practice=make("details");
        practice.append(make("summary",{textContent:"Try a follow-up"}));
        if(result.solution)practice.append(make("p",{textContent:result.solution}));
        practice.append(make("p",{textContent:result.retry.question}));
        const verdict=make("p",{role:"status"});
        result.retry.choices.forEach((choice,index)=>button(practice,choice,()=>{
          verdict.textContent=index===result.retry.correct?"Correct. "+result.retry.why:"Try another choice. "+result.retry.why;
        }));
        practice.append(verdict);note.append(practice);
      }
      if(result.next){
        note.dataset.pendingNext="true";
        button(note,"Next step",event=>{
          delete note.dataset.pendingNext;
          event.currentTarget.disabled=true;
          showLesson(result.next);
        });
      } else {
        note.append(make("strong",{className:"lesson-score",textContent:"Lesson complete · "+result.score+" of "+result.total+" correct"}));
        try{sessionStorage.removeItem(storageKey+"-lesson");}catch{}
        note.append(make("p",{textContent:"Review "+result.due+(result.weak.length?" · Revisit "+result.weak.join(", "):"")}));
        if(result.quiz) note.append(make("a",{href:result.quiz,textContent:"Take the graded quiz"}));
        if(result.destination) note.append(make("a",{href:result.destination,textContent:result.practice}));
        else note.append(make("p",{textContent:"Try it yourself — "+result.practice}));
        note.append(make("a",{href:"/learn/fieldwork",textContent:"Cases and homework"}));
        button(note,"Guide a virtual trade",()=>start("ticket"));
      }
      log.scrollTop=log.scrollHeight;
    }));
    revealInLog(row,"start");
  }
  function practiceCheck(check) {
    const row = add("tutor",check.prompt);
    check.choices.forEach((choice, pick) => button(row, choice, async () => {
      if (current) return;
      const buttons = row.querySelectorAll("button");
      buttons.forEach(b => b.disabled = true);
      const grade = await call("/tutor/check",{token:check.token,pick});
      if (grade.error) {
        buttons.forEach(b => b.disabled = false);
        add("tutor",grade.error);
        return;
      }
      buttons[pick].setAttribute("aria-pressed","true");
      const note = add("tutor",(grade.correct ? "Correct. " : "Let’s revisit that. ") + grade.why);
      button(note,"Explain my answer",()=>teach({subject:"quiz",topic:grade.topic,index:grade.index,pick}));
      if (grade.support) {
        const help=grade.support;
        const prompt=add("tutor",help.example+" "+help.prediction);
        const reveal=make("details");
        reveal.append(make("summary",{textContent:"Check my prediction"}),make("p",{textContent:help.solution}));
        prompt.append(reveal);
        if(help.repeat) {
          prompt.append(make("a",{href:help.practice,textContent:"Try it hands-on before the next question"}));
          prompt.append(make("a",{href:"/learn/lab/visual",textContent:"Explore risk and growth visually"}));
        }
      }
      if (grade.next) button(note,"Next question",()=>practiceCheck(grade.next));
      else note.append(make("a",{href:"/learn/"+grade.topic,textContent:"Take the lesson quiz"}));
    }));
  }
  function teachBack(row,fields) {
    const panel = make("details",{className:"teach-back"});
    const draft = make("textarea",{rows:3,maxLength:800,required:true,
      placeholder:"I think this works because…",ariaLabel:"My explanation"});
    const review = make("form",{className:"stack"});
    review.append(draft,make("button",{type:"submit",className:"secondary",textContent:"Check my reasoning"}));
    review.onsubmit = event => {
      event.preventDefault();
      if (current || !draft.value.trim()) return;
      panel.open=false;
      teach({...fields,reasoning:draft.value.trim(),reference:fields.subject==="drill" ? row.firstChild.textContent.slice(0,500) : ""});
    };
    panel.append(make("summary",{textContent:"Explain it in my own words"}),review);
    panel.ontoggle = () => {
      if (panel.open) {
        draft.focus({preventScroll:true});
        revealInLog(panel);
      }
    };
    row.append(panel);
  }
  async function teach(fields, style=depth.value) {
    if (current) return;
    if (!dock.open) dock.showModal();
    const title = fields.subject==="memo" ? "Review my saved "+fields.company+" memo" : fields.subject==="drill" ? "Give me a new practice question" : fields.term || (["quiz","desk","lab"].includes(fields.subject) ? "Review my answer" :
      fields.subject === "lesson" ? "Teach this lesson" : "Teach this page");
    add("learner", fields.reasoning || title, true);
    const result = await task("/tutor/teach",{...fields,style});
    const follow = nearEnd(log);
    const row = add("tutor",result.error || result.answer);
    if (result.error) {
      row.setAttribute("role","alert");
      button(row,"Retry",()=>teach(fields,style));
      row.append(make("a",{href:"/learn/lab/course",textContent:"Continue with local lessons"}));
      return;
    }
    const tokens = result.audit?.reported_tokens;
    row.append(make("small",{textContent:"\n"+result.source+(tokens ? " · "+tokens+" reported tokens" : "")}));
    if (dock.dataset.memory==="1") {
      turns.push({role:"learner",text:title},{role:"tutor",text:result.answer.slice(0,240)});
      turns.splice(0,Math.max(0,turns.length-6));
    }
    if (result.source==="Saved explanation") button(row,"New explanation",()=>teach({...fields,fresh:"1"},style));
    if (result.source!=="Offline notes") {
      if (result.style!=="simple") button(row,"Make it simpler",()=>teach(fields,"simple"));
      if (result.style!=="analyst") button(row,"Go deeper",()=>teach(fields,"analyst"));
    }
    if (result.check) button(row,"Check my understanding",()=>practiceCheck(result.check));
    if (result.source!=="Offline notes" && fields.subject!=="memo") teachBack(row,fields);
    if (result.lesson) {
      const links=make("div",{className:"reply-actions"});
      links.append(make("a",{href:result.lesson,textContent:"Read lesson"}),make("a",{href:result.practice,textContent:"Try it in FinOS"}));
      row.append(links);
    }
    if (follow) revealInLog(row,"start");
    input.focus({preventScroll:true});
  }
  document.querySelectorAll("[data-teach]").forEach(el=>el.addEventListener("click",()=>{
    const {teach:subject,topic,term,index,pick} = el.dataset;
    const fields = {subject,topic:topic || dock.dataset.topic,term:term || "",index:index ?? "",pick:pick ?? ""};
    if (subject==="memo") fields.company=el.dataset.company;
    if (subject==="lab") Object.assign(fields,{order:el.dataset.order,fill:el.dataset.fill,settle:el.dataset.settle});
    if (subject==="page") Object.assign(fields,{screen:dock.dataset.screen,module:dock.dataset.module});
    if (fields.module==="quant") {
      const query=new URLSearchParams(location.search);
      for(const key of ["symbol","cap","rf","bps"]) if(query.has(key)) fields[key]=query.get(key);
    }
    teach(fields);
  }));
  async function demo(key) {
    if (!dock.open) dock.showModal();
    const data = await task("/agent/demo/"+encodeURIComponent(key),{});
    add("tutor",data.error || "Separate demonstration · "+data.status);
    for (const step of data.result?.steps || []) add("tutor",step);
  }
  const topicForm = document.querySelector("#topic-lesson");
  topicForm?.addEventListener("submit", event=>{
    event.preventDefault();
    const topic=topicForm.elements.topic.value.trim();
    if (!topic || current) return;
    if (!dock.open) dock.showModal();
    input.value="Teach me "+topic;
    form.requestSubmit();
  });
  document.querySelectorAll("[data-question]").forEach(b=>b.onclick=()=>{
    if (!dock.open) dock.showModal();
    input.value=b.dataset.question; form.requestSubmit();
  });
  // Only describe editable field names. Values and hidden fields stay in the tab.
  function pageForms() {
    if (/^\/(settings|admin|account|agent|replay|learn\/workshop\/system)(\/|$)/.test(location.pathname)) return [];
    return Array.from(document.querySelectorAll("main form")).filter(f =>
      new URL(f.getAttribute("action") || location.href,location.href).origin === location.origin &&
      !f.querySelector('[type=password],[type=file],[name=confirm],[name=tutor_key]')).map(f => {
      const fields = Array.from(f.elements).filter(el =>
        el.matches("input,select,textarea") && !el.disabled && el.getClientRects().length &&
        !/^(hidden|submit|button|file|password|reset|image|email)$/.test(el.type) &&
        /^[a-zA-Z0-9_-]{1,48}$/.test(el.name) && !/password|token|key|csrf|secret|email|recovery/i.test(el.name));
      const buttonText = f.querySelector("button[type=submit]")?.textContent.trim().toLowerCase();
      const purpose = ["deposit","withdraw","calculate","save","buy","sell","search","compare"].includes(buttonText) ? buttonText : "";
      return {f,fields,purpose};
    }).filter(item=>item.fields.length).slice(0,30);
  }
  function offerFill(row, item, values) {
    if (!item) return;
    const entries=Object.entries(values);
    row.append(make("p",{textContent:entries.map(([k,v])=>k+" = "+v).join(" · ")}));
    button(row,"Fill and review",()=>{
      const updates=entries.map(([name,value])=>[item.fields.find(el=>el.name===name &&
        (el.type!=="radio" || el.value===value)),value]);
      if (!updates.length || updates.some(([el])=>!el?.isConnected || el.form!==item.f || el.disabled || el.type==="hidden")) {
        add("tutor","The form changed. Please ask again."); return;
      }
      for (const [el,value] of updates) {
        if(el.type==="checkbox") el.checked=["true","on","1","yes"].includes(value.toLowerCase());
        else if(el.type==="radio") el.checked=true;
        else el.value=value;
      }
      dock.close();
      item.f.scrollIntoView({block:"center"});
      updates[0][0].focus();
    });
  }
  form.onsubmit = async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || current) return;
    log.querySelectorAll("button").forEach(b=>{ if (b.textContent==="Start walkthrough") b.remove(); });
    const attachments=uploads.files();
    input.value="";
    uploads.clear();
    add("learner",[message,...attachments.map(f=>"File · "+f.name)].join("\n"),true);
    const items = /^(?:(?:please|can you|could you|would you|help me|i want (?:you )?to) )*(control|fill|set|submit|create|make|update|change|enter|configure|adjust|put|use|show me the controls)\b/i.test(message) ? pageForms() : [];
    const forms = JSON.stringify(items.map(({fields,purpose})=>({purpose,fields:fields.map(el=>el.name)})));
    const data = await task(dock.dataset.chat,{message,attachments,forms,page:location.pathname,
      screen:dock.dataset.screen,subject:"page",module:dock.dataset.module,topic:dock.dataset.topic,
      style:depth.value,history:JSON.stringify(turns.slice(-2))});
    const follow = nearEnd(log);
    const row = add("tutor",data.error || data.answer || data.result?.answer || "Check recent tasks for results.");
    if (data.error) {
      row.setAttribute("role","alert");
      if(!input.value) input.value=message;
      row.append(make("a",{href:"/learn/study",textContent:"Open offline Study partner"}));
      if(!uploads.files().length) uploads.select(attachments);
      return;
    }
    if(data.answer && !data.lesson_card) lessonUI.format(row,data.answer);
    if (data.audit?.sources) {
      const sources=data.audit.sources.map(s=>[s.provider,s.as_of,s.currency].filter(Boolean).join(" "));
      const usage=data.audit.reported_tokens;
      if (sources.length || usage) row.append(make("small",{textContent:"\n"+[...sources,usage && usage+" reported tokens"].filter(Boolean).join(" · ")}));
    }
    if (dock.dataset.memory==="1" && data.summary) {
      turns.push(...data.summary);
      turns.splice(0,Math.max(0,turns.length-6));
      try { sessionStorage.setItem(storageKey+"-summary",JSON.stringify(turns)); } catch {}
    }
    if (data.lesson_card) { showLesson(data.lesson_card,row); return; }
    if (data.delegated) {
      $("[data-access]").textContent="Delegated execution recorded. Check Tutor controls for your remaining grant.";
      button(row,"Refresh wallet",()=>location.reload());
    }
    if (data.answer && !data.proposal) button(row,"Explain more",()=>{input.value=data.detail_question || "Explain more about that."; form.requestSubmit();});
    for (const question of data.choices || []) button(row,question,()=>{input.value=question; form.requestSubmit();});
    if (data.check) button(row,"Check my understanding",()=>practiceCheck(data.check));
    if (data.proposal) proposal(data.proposal);
    if (data.fill) offerFill(row,items[data.fill.form],data.fill.values);
    for (const action of data.actions || []) {
      row.append(document.createTextNode(" "),make("a",{href:action.url,textContent:action.label}));
    }
    if (follow) pinToEnd(log);
    if (data.guide) button(row,"Start walkthrough",()=>start(data.guide));
    if (data.demo) button(row,"Run example",()=>demo(data.demo));
    if (data.automatic) await demo(data.demo);
  };
  const card = $(".coach-step"), resume = $("[data-resume]");
  const storageKey = "finos-guide-"+dock.dataset.tab;
  let state, target, guide;
  document.querySelector("[data-coach-open]").addEventListener("click",async()=>{
    let key;
    try{key=sessionStorage.getItem(storageKey+"-lesson");}catch{}
    if(!key || current || log.querySelector("[data-active-step]") || log.querySelector("[data-pending-next]"))return;
    const reply=await call("/tutor/lesson-resume",{key});
    if(reply.lesson_card && !current && dock.open)showLesson(reply.lesson_card);
    else if(reply.finished){try{sessionStorage.removeItem(storageKey+"-lesson");}catch{}}
  });
  document.querySelectorAll("[data-refresh-topic]").forEach(b=>b.onclick=async()=>{
    if(current || !confirm("Replace this lesson and its progress with a new AI lesson?"))return;
    dock.showModal();
    const result=await task("/tutor/lesson-refresh",{topic:b.dataset.refreshTopic,version:b.form.elements.version.value,style:depth.value});
    if(result.lesson_card){
      showLesson(result.lesson_card);
      b.closest("article").replaceChildren(make("a",{href:"/learn/",textContent:"Refresh lesson library"}));
    }else add("tutor",result.error||result.answer||"Lesson unavailable.");
  });
  try {
    for (let i=sessionStorage.length-1;i>=0;i--) {
      const key=sessionStorage.key(i);
      if (key.startsWith("finos-guide-") && !key.startsWith(storageKey)) sessionStorage.removeItem(key);
    }
    if (dock.dataset.memory==="1") {
      const previous=JSON.parse(sessionStorage.getItem(storageKey+"-summary") || "[]");
      for (const turn of previous.slice(-6)) {
        if (["learner","tutor"].includes(turn.role) && typeof turn.text==="string") {
          turns.push(turn);
          add(turn.role,turn.text);
        }
      }
    }
  } catch {}
  try { state = JSON.parse(sessionStorage.getItem(storageKey)); } catch { state=null; }
  function save() {
    try {
      if (state) sessionStorage.setItem(storageKey,JSON.stringify(state));
      else sessionStorage.removeItem(storageKey);
    } catch { /* Current page only if storage is unavailable. */ }
  }
  const askStep = card.querySelector(".guide-ask"), chat = $("#step-chat");
  const stepForm = chat.querySelector("form"), stepInput = stepForm.elements.message;
  containWheel(chat);
  const stepLog = chat.querySelector("ol"), stepSend = stepForm.querySelector("button");
  const stepUploads=picker(stepForm);
  let thread = [], stepRequest, threadKey;
  function expandChat(open) {
    chat.hidden=!open;
    askStep.setAttribute("aria-expanded", String(open));
    askStep.querySelector("span").textContent=open ? "Close chat" : "Ask tutor";
    if (open) {
      stepLog.scrollTop=stepLog.scrollHeight;
      stepInput.focus({preventScroll:true});
    }
  }
  function resetChat() {
    stepRequest?.abort();
    stepRequest=null;
    thread=[];
    stepLog.replaceChildren();
    stepUploads.clear();
    stepInput.value="";
    stepSend.disabled=false;
    expandChat(false);
  }
  askStep.onclick=()=>expandChat(chat.hidden);
  function line(role,text) {
    const follow = role === "learner" || nearEnd(stepLog);
    const li=make("li",{className:role,textContent:text});
    stepLog.append(li);
    if(stepLog.children.length>24) stepLog.firstChild.remove();
    if (follow) pinToEnd(stepLog);
    return li;
  }
  stepForm.onsubmit=async event=>{
    event.preventDefault();
    const message=stepInput.value.trim();
    if(!message || stepRequest || !state) return;
    const controller=stepRequest=new AbortController();
    stepInput.value="";
    stepSend.disabled=true;
    stepInput.focus({preventScroll:true});
    const attachments=stepUploads.files();
    stepUploads.clear();
    line("learner",[message,...attachments.map(f=>"File · "+f.name)].join("\n"));
    const pending=line("tutor","");
    dots(pending);
    const data=await call(stepForm.action,{message,attachments,guide:state.key,step:state.index,
      history:JSON.stringify(thread)},controller);
    if (controller!==stepRequest) return;
    stepRequest=null;
    stepSend.disabled=false;
    const follow = nearEnd(stepLog);
    pending.textContent=data.error || (data.source ? data.source+" · " : "")+data.answer;
    if(data.error) {
      pending.setAttribute("role","alert");
      if(!stepInput.value) stepInput.value=message;
      if(!stepUploads.files().length) stepUploads.select(attachments);
    } else if(!attachments.length && dock.dataset.memory==="1") {
      thread=[...thread.slice(-2),{role:"learner",text:message},{role:"tutor",text:data.answer}];
    }
    if (follow) pinToEnd(stepLog);
  };
  function hide() { expandChat(false); target?.classList.remove("coach-spot"); card.hidden=true; }
  function end() { resetChat(); hide(); state=null; save(); resume.hidden=true; }
  function pause() { hide(); state.paused=true; save(); resume.hidden=false; }
  async function start(key) {
    resetChat();
    state={key,index:0};
    await show(true);
  }
  async function show(navigate=false) {
    if (!state) return;
    resume.hidden=false;
    if (state.paused) return;
    try {
      guide = await (await fetch("/agent/guide/"+encodeURIComponent(state.key))).json();
    } catch { end(); add("tutor","Guide unavailable. Reopen Tutor controls."); return; }
    const replay = guide.key==="replay";
    const result = replay && $("#replay-results");
    const stress = guide.key==="stress" && $("#stress-book");
    const exam = guide.key==="exam" && $("#exam-form");
    if (location.pathname!==guide.url && (!(result || stress || exam) || navigate)) {
      if (navigate) { save(); if (dock.open) dock.close(); location.assign(guide.url); }
      else pause();
      return;
    }
    hide();
    if (dock.open) dock.close();
    const steps=guide.steps;
    let ids = steps.map(()=>guide.target);
    const guided = ["stress","exam"].includes(guide.key);
    if (guided) {
      ids=guide.key==="stress" ? ["stress-start","stress-actions","stress-book"] : ["exam-start","exam-form","exam-result"];
      state.index=stress ? (Number(stress.dataset.year)>0?2:1) : exam ? ($("#exam-result")?2:1) : 0;
    }
    if (guide.key==="ticket") {
      ids=["order-kind","order-size","order-send"];
    }
    if (replay) {
      ids=["replay-pick","replay-date","replay-create","replay-order","replay-advance","replay-results"];
      if (result) {
        if (state.path!==location.pathname) { state.path=location.pathname; state.date=result.dataset.date; }
        state.index = result.dataset.date!==state.date && result.dataset.pending!=="1" ? 5 :
          result.dataset.pending==="1" ? 4 : 3;
      } else if (state.index>2) state.index=0;
    }
    save();
    const n=state.index;
    if(threadKey!==guide.key+":"+n) resetChat();
    threadKey=guide.key+":"+n;
    target=document.getElementById(ids[n]);
    card.querySelector("h3").textContent=guide.name;
    $(".coach-count").textContent="Step "+(n+1)+" of "+steps.length;
    $(".coach-text").textContent=target ? steps[n] : guide.caution;
    if (!target && replay && !result) $(".coach-text").append(make("a",{href:"/learn/academy/history",textContent:" Open built-in event practice"}));
    const back=$("[data-guide-back]"),next=$("[data-guide-next]");
    back.disabled=n===0 || !!result || guided;
    back.onclick=()=>{ state.index--; show(); };
    const last=n===steps.length-1 || !target;
    next.hidden=!!target && ((replay && n>=2 && n<5) || (guided && n<2));
    next.textContent=last ? "Done":"Next";
    next.onclick=()=>{ if(last) end(); else { state.index++; show(); } };
    card.hidden=false;
    target?.classList.add("coach-spot");
    target?.scrollIntoView({block:target.offsetHeight>innerHeight/2 ? "start":"center"});
    card.focus({preventScroll:true});
  }
  resume.onclick=()=>{ state.paused=false; show(!$("#replay-results, #stress-book, #exam-form") && location.pathname!==guide?.url); };
  $("[data-pause]").onclick=pause;
  $("[data-guide-end]").onclick=end;
  card.onkeydown=e=>{
    if(e.key!=="Escape") return;
    if(chat.hidden) pause();
    else { expandChat(false); askStep.focus(); }
  };
  document.querySelectorAll("[data-tour]").forEach(b=>b.onclick=()=>start(b.dataset.tour));
  document.querySelectorAll("[data-demo]").forEach(b=>b.onclick=()=>demo(b.dataset.demo));
  show();
  const tip = text => {
    if (!text) return;
    hint.querySelector("p").textContent=text;
    hint.hidden=false;
  };
  try { if (dock.dataset.nudge && !sessionStorage.getItem(storageKey+"-dismiss")) tip(dock.dataset.nudge); } catch {}
  if (dock.dataset.auto==="1") call(dock.dataset.hint,{}).then(data=>tip(data.error || data.answer));
  $("[data-coach-hint-close]").onclick=()=>{ hint.hidden=true; try { sessionStorage.setItem(storageKey+"-dismiss","1"); } catch {} };
})();
