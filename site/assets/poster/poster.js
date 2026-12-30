'use strict';
// Run effects only on entry. Content is visible even if JS, animation or
// observation is unavailable. Focus and a motion preference change cancel it.
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const playing=new Map();
function reveal(el,{delay=0,duration=540,offset=14,side=false}={}){
  if(!el?.animate || reduced.matches || el.matches(':focus-within'))return;
  playing.get(el)?.cancel();
  const clip=side?'inset(-10% 100% -10% -10%)':'inset(-8% -8% 105% -8%)';
  const player=el.animate([
    {clipPath:clip,transform:'translateY('+offset+'px)'},
    {clipPath:'inset(-8%)',transform:'translateY(0)'}
  ],{duration,delay,fill:'backwards',easing:'cubic-bezier(.2,.8,.2,1)'});
  playing.set(el,player);
  player.onfinish=player.oncancel=()=>{if(playing.get(el)===player)playing.delete(el)};
}
function listenForReveals(){
  if(!('IntersectionObserver' in window)||reduced.matches)return;
  const observer=new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(!entry.isIntersecting)continue;
      observer.unobserve(entry.target);
      const el=entry.target;
      if(el.matches('.links,.stepnav,#map')){
        [...el.children].forEach((child,i)=>reveal(child,{delay:40*i,duration:470,offset:8}));
      }else if(el.matches('.line,.archiveRule,.install .terminal,.total,.reference')){
        reveal(el,{side:true,offset:0,duration:620});
      }else reveal(el,{delay:el.matches('h1,h2')?55:0,duration:620});
    }
  },{rootMargin:'0px 0px -3% 0px'});
  $$('.line,.heading h2,.total,.plot,.reference,.selection,.compare,#map,.moduleInfo,.links,.archiveRule,.timeline,.releaseHead,.install .terminal,.install p,footer').forEach(el=>observer.observe(el));
}
document.addEventListener('focusin',event=>{
  for(const [el,player] of playing)if(el.contains(event.target))player.cancel();
});
reduced.addEventListener('change',()=>{if(reduced.matches)for(const player of playing.values())player.cancel()});
document.addEventListener('DOMContentLoaded',listenForReveals);

document.addEventListener('click',async event=>{
  const b=event.target.closest('button[data-copy]');
  if(!b)return;
  const text=$('#'+b.dataset.copy).textContent;
  const old=b.innerHTML;
  b.disabled=true;
  try{await navigator.clipboard.writeText(text);b.textContent='Copied ✓'}
  catch{
    const code=document.createElement('pre');code.textContent=text;code.style.whiteSpace='pre-wrap';code.style.overflowWrap='anywhere';
    $('#body').replaceChildren(code);show('Copy the selected text');
    const selection=window.getSelection();selection.selectAllChildren(code);
  }
  setTimeout(()=>{b.innerHTML=old;b.disabled=false},1800);
});

// Intrinsic track sizing follows font loading, text zoom and viewport changes
// without reads during interaction or a fixed pixel-height guess.
function reserve(panel,items){
  for(const [name,description] of items){
    for(const [tag,text] of [['h3',name],['p',description]]){
      const size=document.createElement(tag);
      size.setAttribute('aria-hidden','true');
      size.textContent=text;
      panel.append(size);
    }
  }
}
const groups=[
 ['Parse','driver scanner literals tree types declarations syntax names'],
 ['Check','exprtypes typecheck callcheck callbackcheck buffercheck views numbers layout managed'],
 ['Lower','result_lower control flow ownership position quote text_slots reachability'],
 ['Optimize','peepholes branches integers inline memory_loops affine schedule periodic bulk_loops collection_loops'],
 ['Emit','liveness alu floating arithmetic conditions memory immediates registers frames data']
];
reserve($('.moduleInfo'),Object.entries(moduleNotes).map(([id,text])=>[id+'.vel',text]));
function inspect(id){
  if($('#moduleName').textContent===id+'.vel')return;
  $('#moduleName').textContent=id+'.vel';
  $('#moduleText').textContent=moduleNotes[id];
  reveal($('#moduleName'),{duration:250,offset:5});
  reveal($('#moduleText'),{duration:315,offset:7,delay:30});
  $$('[data-module]').forEach(b=>pressed(b,b.dataset.module===id));
}
let n=0;
for(const [group,modules] of groups){
  const el=document.createElement('div');el.className='mapline';
  el.innerHTML='<span>'+group+'</span><div></div>';
  for(const id of modules.split(' ')){
    const b=document.createElement('button');
    b.dataset.module=id;b.title=id+'.vel';b.setAttribute('aria-label',b.title);
    b.textContent=digits(++n);b.onclick=()=>inspect(id);
    b.onkeydown=e=>{
      const all=$$('[data-module]'),i=all.indexOf(b);
      const delta={ArrowLeft:-1,ArrowRight:1,Home:-i,End:all.length-i-1}[e.key];
      if(delta===undefined)return;
      e.preventDefault();
      const next=all[(i+delta+all.length)%all.length];
      next.focus();
      inspect(next.dataset.module);
    };
    el.lastChild.append(b);
  }
  $('#map').append(el);
}
inspect('collection_loops');

// Keyboard users enter the mobile menu at the first link, even though
// the toggle follows the links in the desktop tab order.
menu.addEventListener('click',event=>{
  if(event.detail===0 && menu.getAttribute('aria-expanded')==='true'){
    $('#nav a').focus();
  }
});
$('#nav').addEventListener('keydown',event=>{
  if(event.key==='Escape' && menu.getAttribute('aria-expanded')==='true')menu.focus();
});
document.addEventListener('focusin',event=>{
  if(!event.target.closest('header'))toggleMenu(false);
});
