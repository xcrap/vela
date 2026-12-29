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
      }else if(el.matches('.sectionline,.archiveRule')){
        reveal(el,{side:true,offset:0,duration:620});
      }else reveal(el,{delay:el.matches('h1,h2')?55:0,duration:620});
    }
  },{rootMargin:'0px 0px -3% 0px'});
  $$('.opening h1,.sectionline,.title h2,#strip,.codebox,#map,.stepnav,.links,.big,footer h2,.archiveTitle h1,.archiveRule').forEach(el=>observer.observe(el));
}
document.addEventListener('focusin',event=>{
  for(const [el,player] of playing)if(el.contains(event.target))player.cancel();
});
reduced.addEventListener('change',()=>{if(reduced.matches)for(const player of playing.values())player.cancel()});
document.addEventListener('DOMContentLoaded',listenForReveals);
