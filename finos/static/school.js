(() => {
  const root = document.documentElement.dataset;
  const lang = root.speech === "auto" ? "en-US" : root.speech;
  const format = value => "₹"+value.toLocaleString("en-IN",{maximumFractionDigits:2});
  for(const visual of document.querySelectorAll("#compound-demo,#risk-demo")){
    const [x,y] = visual.querySelectorAll("input");
    const [a,b] = visual.querySelectorAll("output");
    const caption = visual.querySelector("[aria-live]");
    const update = () => {
      const rate = Number(x.value)/100, n=Number(y.value);
      a.textContent=x.value+"%";
      if(visual.id==="compound-demo"){
        b.textContent=n;
        const end = 100*(1+rate)**n, simple=100*(1+rate*n);
        const points = fn => Array.from({length:n+1},(_,i)=>[10+340*i/n,146-132*fn(i)/end].join(",")).join(" ");
        const lines = visual.querySelectorAll("polyline");
        lines[0].setAttribute("points",points(i=>100*(1+rate*i)));
        lines[1].setAttribute("points",points(i=>100*(1+rate)**i));
        caption.textContent="Simple interest (dashed) ends at "+format(simple)+". Compounding (yellow) ends at "+format(end)+". Reinvesting adds "+format(end-simple)+".";
      } else {
        b.textContent=n+"%";
        const loss=rate*n/100;
        visual.querySelector("rect:last-child").setAttribute("width",340*(1-loss));
        caption.textContent="You lose "+format(loss*1000)+" and keep "+format(1000*(1-loss))+". The larger your position, the more each price change matters.";
      }
    };
    visual.addEventListener("input",update);
    update();
  }
  const exam=document.querySelector("#oral");
  if(!exam) return;
  const speak=text=>{
    if(!window.speechSynthesis) return;
    speechSynthesis.cancel();
    const voice=new SpeechSynthesisUtterance(text);
    voice.lang=lang;
    voice.rate=Number(root.pace)||1;
    speechSynthesis.speak(voice);
  };
  for(const article of exam.querySelectorAll("article")){
    const field=article.querySelector("textarea"), reply=article.querySelector(".exam-reply");
    const mic=article.querySelector("[data-mic]"), hear=article.querySelector("[data-hear]");
    const read=article.querySelector("[data-speak]"), assess=article.querySelector("[data-assess]");
    const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
    let recognition, reference="";
    read.hidden=!window.speechSynthesis;
    const translation=article.querySelector("[data-localized]"),translate=article.querySelector("[data-translate]");
    read.onclick=()=>speak(translation.textContent||article.querySelector("h2").textContent+" "+article.querySelector("p").textContent);
    if(translate)translate.onclick=async()=>{
      translate.disabled=true;
      try{
        const body=new URLSearchParams({csrf:exam.dataset.csrf,topic:exam.dataset.slug,index:article.dataset.item,subject:"oral_prompt"});
        const result=await (await fetch("/tutor/teach",{method:"POST",body,signal:AbortSignal.timeout(100000)})).json();
        translation.textContent=result.answer||result.error;
        if(result.answer)translate.hidden=true;
      }catch{translation.textContent="Translation unavailable. Try again.";}
      finally{translate.disabled=false;}
    };
    hear.onclick=()=>speak(reply.textContent);
    mic.hidden=!Speech;
    mic.onclick=()=>{
      if(recognition){recognition.stop();return;}
      if(!confirm("Your browser may send audio to its speech service. Start dictation?")) return;
      window.speechSynthesis?.cancel();
      recognition=new Speech();
      recognition.lang=lang;
      recognition.onresult=e=>{field.value=(field.value+" "+e.results[0][0].transcript).trim().slice(0,800);};
      recognition.onend=()=>{recognition=null;mic.textContent="Speak answer";};
      recognition.onerror=()=>{reply.textContent="Speech unavailable. You can type your answer.";};
      mic.textContent="Finish speaking";
      recognition.start();
    };
    article.querySelector("[data-next]")?.addEventListener("click",()=>{
      window.speechSynthesis?.cancel();
      recognition?.abort();
      article.hidden=true;
      article.nextElementSibling.hidden=false;
      article.nextElementSibling.querySelector("textarea").focus();
    });
    assess.onclick=async()=>{
      if(!field.value.trim()){field.focus();return;}
      assess.disabled=true;
      hear.hidden=true;
      const indicator=document.createElement("span");
      indicator.className="tutor-dots";
      indicator.setAttribute("aria-label","Examiner thinking");
      indicator.append(...Array.from({length:3},()=>document.createElement("i")));
      reply.replaceChildren(indicator);
      const controller=new AbortController();
      const timer=setTimeout(()=>controller.abort(),100000);
      try {
        const body=new URLSearchParams({csrf:exam.dataset.csrf,topic:exam.dataset.slug,index:article.dataset.item,
          subject:"oral",style:root.depthDefault,reasoning:field.value.trim(),reference});
        const res=await fetch("/tutor/teach",{method:"POST",body,signal:controller.signal});
        const result=await res.json();
        reply.textContent=result.error||result.answer;
        if(result.answer){
          reference=result.answer.slice(-500);
          field.value="";
          field.placeholder="Respond to the follow-up…";
          assess.textContent="Check follow-up";
          hear.hidden=!window.speechSynthesis;
        }
      }catch{reply.textContent="The examiner could not connect. Try again or use the reference answer.";}
      finally{clearTimeout(timer);assess.disabled=false;}
    };
  }
  window.addEventListener("pagehide",()=>window.speechSynthesis?.cancel());
})();
