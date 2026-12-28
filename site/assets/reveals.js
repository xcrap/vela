/* Each mask is driven by the position of its own section. No wheel or touch interception. */
(()=>{
 const Q=selector=>document.querySelector(selector), A=selector=>Array.from(document.querySelectorAll(selector));
 const reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const clamp=x=>Math.max(0,Math.min(1,x)), smooth=x=>x*x*(3-2*x);
 const pct=x=>(x*100).toFixed(2)+'%';
 const body=document.body,deck=Q('main');
 const art=Q('.artFrame'), lead=Q('.copyLead'),bar=Q('.previewLine');
 const orangeOpening=body.classList.contains('orange-opening');
 const ownership=Q('#ownership'),frameEl=Q('.ownFrame');
 const ground=document.createElement('div');
 ground.className='openingField';ground.setAttribute('aria-hidden','true');
 (orangeOpening?Q('.stage'):Q('.cover')).prepend(ground);
 const clip=(el,d)=>{if(el.style.clipPath!==d)el.style.clipPath=d};
 const entries=[];
 function scene(el,height,draw,shift=0){
  entries.push({el,draw,height,shift,previous:-1});
 }
 const polygon=(el,p,slope=.16)=>{
   if(p===1){clip(el,'none');return}
   const x=(1+slope)*p;
   clip(el,'polygon(-1% -2%,'+pct(x)+' -2%,'+pct(x-slope)+' 102%,-1% 102%)');
 };
 // The two scenes share a single field of color. No moving boundary.
 scene(deck,.78,p=>{
  const calm=reduce.matches;
  const fade=smooth(clamp((p-.025)/.965));
  if(orangeOpening){
   // Let the first sheet settle as the next one rises.
   lead.style.transform=calm?'none':'translate3d(0,'+(-2.2*fade).toFixed(2)+'svh,0)';
   art.style.transform=calm?'none':'translate3d(0,'+(-1.25*fade).toFixed(2)+'svh,0)';
   return;
  }
  ground.style.opacity=calm?'1':String(1-fade);
  lead.style.transform=calm?'none':'translate3d(0,'+(-2.2*fade).toFixed(2)+'svh,0)';
  art.style.transform=calm?'none':'translate3d(0,'+(7.6*fade).toFixed(2)+'svh,0)';
  bar.style.opacity=calm?'':String(1-smooth(clamp(p*6.6)));
 },0);
 // Separate line masks avoid moving the page as text is revealed.
 for(const h of A('.ownIntro h2,.lab h2,.suiteTop h2,.horizon h2,#agentsTitle,.guide h2,.closer h2')){
  if(orangeOpening&&h.closest('footer'))continue;
  const lines=h.innerHTML.split(/<br\s*\/?>/i);
  h.innerHTML=lines.map((l,i)=>'<span class="lineFrame"><span>'+l+(i+1<lines.length?' ':'')+'</span></span>').join('');
  const text=[...h.querySelectorAll('.lineFrame span')];
  scene(h,.30,p=>{
    text.forEach((l,i)=>{
     const x=smooth(clamp(p*(1+.14*(text.length-1))-i*.14));
     l.style.transform=p===1?'none':'translate3d(0,'+pct((1-x)*1.21)+',0)';
    });
  });
 }
 const units=A('.blockUnit'),leads=A('.leadLine');
 scene(Q('.diagram'),orangeOpening?.69:.46,(p,el)=>{
  el.style.opacity=String(smooth(clamp(p*2.35)));
  units.forEach((item,k)=>{
   const v=smooth(clamp(p*1.52-k*.19-.075));
   item.style.opacity=String(v);
   item.style.transform=v===1?'none':'translate('+(orangeOpening?95*(1-v):0).toFixed(2)+'px,'+((orangeOpening?-116:64)*(1-v)).toFixed(2)+'px)';
  });
  if(orangeOpening)leads.forEach((line,i)=>{
   const v=smooth(clamp(p*2.1-.6-i*.27));
   line.style.transformOrigin='350px 164px';
   line.style.transform='scaleX('+v+')';
  });
 });
 if(orangeOpening){
  const steps=A('.program button,.exampleLink');
  scene(Q('.ownSteps'),.27,p=>{
   steps.forEach((row,i)=>{
    const part=smooth(clamp(p*2.7-i*.405));
    row.style.opacity=String(part);
    row.style.transform=part===1?'none':'translate3d(0,'+((1-part)*13)+'px,0)';
   });
  });
 }else scene(Q('.ownSteps'),.26,(p,el)=>polygon(el,smooth(p),.08));
 // The same edge, radius and travel for every sheet. Only the mask changes
 // width, so code and type keep their dimensions as the page opens.
 const sheets=orangeOpening?A('main>section'):[Q('.examples')];
 let parent=deck;
 for(const sheet of sheets){
   let surface=sheet;
   if(orangeOpening){
     const layer=document.createElement('div');
     layer.className='pageLayer';
     layer.dataset.paper=sheet.id;
     parent.appendChild(layer);layer.appendChild(sheet);
     parent=surface=layer;
   }
   scene(sheet,.38,p=>{
     if(p===1){clip(surface,'none');return}
     const x=1-smooth(p);
     const inset=pct(.056*x);
     const radius=(5.25*x).toFixed(2)+'vw';
     clip(surface,'inset(0 '+inset+' 0 round '+radius+' '+radius+' 0 0)');
   },0);
 }
 const closing=Q('footer');
 const root=document.documentElement, theme=Q('meta[name="theme-color"]');
 const openingColor=theme?.content;
 let closingStart=Infinity;
 function matchPageEdge(y){
   if(!orangeOpening)return;
   const dark=y>=closingStart;
   if(root.classList.contains('at-closing')===dark)return;
   root.classList.toggle('at-closing',dark);
   if(theme)theme.content=dark?getComputedStyle(root).getPropertyValue('--closing-color').trim():openingColor;
 }
 if(orangeOpening){
   closing.setAttribute('role','contentinfo');
   parent.appendChild(closing);
   closing.addEventListener('focusin',e=>{
     if(!e.target.matches(':focus-visible'))return;
     const overlap=Q('#guide').getBoundingClientRect().bottom-e.target.getBoundingClientRect().top;
     if(overlap>0)window.scrollBy(0,overlap+32);
   });
 }
 scene(Q('.codepanel'),.42,(p,el)=>polygon(el,smooth(p),.21));
 const columns=A('.shaft .column i');
 scene(Q('.spectrum'),.41,p=>{
   columns.forEach((el,k)=>{
    const v=smooth(clamp(p*1.72-.72*k/(columns.length-1)));
    el.style.transform=v===1?'none':'scaleY('+(v*.98+.02)+')';
   });
 });
 const bars=A('.readBar>div');
 scene(Q('.focusPlot'),.22,p=>bars.forEach((e,i)=>polygon(e,smooth(clamp(p*1.3-.15*i)),.02)));
 const cpu=A('.cpuItem .trio');
 scene(Q('.cpuViz'),.38,p=>cpu.forEach((el,k)=>{
   const v=smooth(clamp(p*1.42-.42*k/(cpu.length-1)));
   clip(el,v===1?'none':'inset('+pct(1-v)+' 0 0)');
 }));
 scene(Q('.chipArt'),.33,(p,el)=>{
  const x=pct((1-smooth(p))*.5);
  clip(el,p===1?'none':'inset(0 '+x+')');
 });
 const agentStage=Q('.agentStage');
 if(agentStage){
  const portrait=Q('.agentBody');
  scene(Q('.agentArt'),.29,p=>{
   const t=smooth(p);
   portrait.style.transform=t===1?'none':'translate3d(0,'+pct(.13*(1-t))+',0)';
   clip(portrait,t===1?'none':'inset(0 0 '+pct(1-t)+' 0)');
  });
 }
 const logotype=Q('.closing .brand');
 if(!orangeOpening)scene(logotype,.14,(p,el)=>{
  if(p===1){clip(el,'none');return}
  const reach=1.28*smooth(p);
  clip(el,'ellipse(106% '+pct(reach)+' at 50% 108%)');
 });
 const dock=Q('.quickNav'),ecosystem=Q('#ecosystem');
 const toggle=dock?.querySelector('button');
 const shortcuts=dock?[...dock.querySelectorAll('.quickLinks a[href^="#"]')]:[];
 let headerEnd=0,stops=[],current;
 function menu(open){
   dock.classList.toggle('expanded',open);
   toggle.setAttribute('aria-expanded',String(open));
 }
 if(dock){
   toggle.onclick=()=>menu(!dock.classList.contains('expanded'));
   document.addEventListener('keydown',e=>{
     if(e.key==='Escape'&&dock.classList.contains('expanded')){menu(false);toggle.focus()}
   });
   document.addEventListener('click',e=>{if(!toggle.contains(e.target))menu(false)});
   dock.addEventListener('focusout',e=>{if(!dock.contains(e.relatedTarget))menu(false)});
 }
 function updateDock(y){
   if(!dock)return;
   const hidden=y<headerEnd;
   if(dock.inert!==hidden){dock.inert=hidden;if(hidden)menu(false)}
   const active=shortcuts.findLast((link,i)=>stops[i]<y+h*.35);
   if(active===current)return;
   current?.removeAttribute('aria-current');
   active?.setAttribute('aria-current','location');
   current=active;
 }
 let h=innerHeight,travel=0,frame=0,last=0;
 let start=0,span=1,position=-1;
 function measure(){
   h=innerHeight;
   const bodyY=window.scrollY;
   if(dock){
     headerEnd=Q('.mast').offsetHeight+12;
     // Keep the group in view without scrolling back above the guide on tall screens.
     if(ecosystem){
       const guide=Q('#guide').getBoundingClientRect(),top=ecosystem.getBoundingClientRect().top;
       const margin=Math.min(top-guide.top,h-(guide.bottom-top),h*.82);
       ecosystem.style.scrollMarginTop=Math.max(78,Math.floor(margin))+'px';
     }
     stops=shortcuts.map(link=>{
       const target=Q(link.hash);
       const top=target.getBoundingClientRect().top+bodyY;
       if(target!==ecosystem)return top;
       const landing=Math.min(top-parseFloat(getComputedStyle(target).scrollMarginTop),document.documentElement.scrollHeight-h);
       return Math.min(top,landing+h*.33);
     });
   }
   if(orangeOpening){
     const depth=closing.offsetHeight+'px';
     if(closing.style.getPropertyValue('--footer-depth')!==depth)closing.style.setProperty('--footer-depth',depth);
   }
   let displacement=0;
   if(frameEl){
     const section=ownership.getBoundingClientRect(),box=frameEl.getBoundingClientRect();
     const pin=getComputedStyle(frameEl).position==='sticky';
     const overflow=pin?Math.max(0,box.height-h):0;
     frameEl.style.setProperty('--pin-top',-overflow+'px');
     displacement=pin?frameEl.getBoundingClientRect().top-section.top:0;
     start=section.top+bodyY+overflow;
     span=(sheets[1]||Q('#examples')).getBoundingClientRect().top-section.top-box.height;
     if(!pin||span<80){
       const diagram=Q('.diagram').getBoundingClientRect();
       start=bodyY+diagram.top-displacement+diagram.height*.55-h*.62;
       span=h*.51;
     }
   }
   for(const e of entries){
    e.top=e.el.getBoundingClientRect().top+bodyY-(frameEl?.contains(e.el)?displacement:0);
     e.previous=-1;
   }
   travel=Math.max(0,document.documentElement.scrollHeight-h);
   // Use the footer's normal position, independent of the sticky mask.
   if(orangeOpening)closingStart=travel-closing.offsetHeight;
   matchPageEdge(bodyY);
   schedule();
 }
 function draw(now){
   frame=0;
   const dt=Math.max(.001,Math.min(.075,(now-last)/1000));
   last=now;
   const y=window.scrollY,paused=reduce.matches;
   matchPageEdge(y);
   updateDock(y);
   let more=false;
   if(frameEl&&!paused){
     const target=clamp((y-start)/span);
     if(position!==target){
       const delta=target-position;
       position=position<0||Math.abs(delta)<.001||y<start-h*.2||y>start+span+h*.2
        ?target:position+delta*(1-Math.exp(-dt*20));
       ownerSequence(position);
       if(position!==target)more=true;
     }
   }
   for(const e of entries){
     const dist=e.height*h,top=e.top-y;
     const end=Math.min(dist,Math.max(18,travel-e.top+h-6));
     const target=paused||y>=travel-2||e.el.matches(':focus-within')&&e.el!==deck?1:clamp((h-top-e.shift*h)/end);
     if(e.previous===target)continue;
     const delta=target-e.previous;
     const p=paused||sheets.includes(e.el)||e.el===deck||e.previous===-1||Math.abs(delta)<.002||top<.29*h||top>h*1.07||e.el.contains(document.activeElement)&&e.el!==deck?
       target:e.previous+delta*(1-Math.exp(-dt*17));
     e.draw(p,e.el);e.previous=p;
     if(p!==target)more=true;
   }
   if(more)schedule();
 }
 function schedule(){if(!frame)frame=requestAnimationFrame(draw)}
 const observer=new ResizeObserver(measure);
 [Q('.cover'),...A('main section,footer')].forEach(e=>observer.observe(e));
 addEventListener('resize',measure);
 addEventListener('scroll',schedule,{passive:true});
 addEventListener('pageshow',measure);
 document.addEventListener('focusin',schedule);
 document.addEventListener('focusout',schedule);
 reduce.addEventListener('change',measure);
 document.fonts.ready.then(measure);measure();
})();
