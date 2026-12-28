(()=>{
const body=document.body, feature=one('.cover'), stage=one('.stage'), hero=one('.hero');
const signal=body.classList.contains('signal'),wave=one('.wave'),art=one('.art');
const intro=one('.intro'), mast=one('.mast'),edge=one('.edge');
const pref=matchMedia('(prefers-reduced-motion: reduce)');
let reduce=pref.matches,frame=0,last=-1,progress=0,energy=0,hot=false,heroActive=true;
let start=performance.now(),prev=start;
const clamp=t=>Math.max(0,Math.min(1,t));
const ease=t=>t*t*(3-2*t);
const fade=(node,p)=>{if(node)node.style.opacity=clamp(p)};
const elements=Array.from(document.querySelectorAll('.brand,.bigLogo,.stamp'));
const fires=elements.map(el=>el.querySelector('path'));
const original=fires[0].getAttribute('d');
const cutout=original.slice(original.indexOf(' M367'));
const f=(v)=>v.toFixed(2);
function flicker(t){
 const s=Math.sin;
 const drift=.55*s(t*3.2)+.32*s(t*5.7+1.6)+.13*s(t*10.4),h=.61*s(t*4.9+1.4)+.26*s(t*7.7)+.13*s(t*12);
 const pulse=.6*s(t*6.4-1.6)+.4*s(t*9.1);
 const x=drift*(34+21*energy),y=h*17-38*energy;
 const right=pulse*13;
 const path='M'+f(446+x)+' '+f(169+y)+' C'+f(466+x*1.3)+' '+f(253+y*1.18)+' '+f(392-14*pulse)+' 296 337 365C311 397 299 428 299 461C299 552 389 633 481 633C567 633 659 550 659 447C659 379 '+f(631-right)+' 326 '+f(588+right)+' '+f(281+13*drift-16*energy)+'C'+f(594+right*.7)+' 309 575 343 548 361C'+f(568+14*pulse)+' '+f(275+y*.48)+' '+f(509+x)+' '+f(211+y)+' '+f(446+x)+' '+f(169+y)+'Z'+cutout;
 fires.forEach(node=>node.setAttribute('d',path));
}
elements.forEach(element=>{
 element.addEventListener('pointerenter',()=>hot=true);
 element.addEventListener('pointerleave',()=>hot=false);
 element.addEventListener('focus',()=>hot=true);
 element.addEventListener('blur',()=>hot=false);
});
let pointerX=.6,pointerY=.4,aimX=.6,aimY=.4;
document.addEventListener('pointermove',ev=>{aimX=ev.clientX/innerWidth;aimY=ev.clientY/innerHeight},{passive:true});
const canvas=one('.art canvas, .wave canvas'),ctx=canvas?.getContext('2d');
let W=0,H=0,dpr=1;
function size(){
 if(canvas){
  dpr=Math.min(2,window.devicePixelRatio||1);W=canvas.clientWidth;H=canvas.clientHeight;
  canvas.width=W*dpr;canvas.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
 }
 if(reduce){if(wave)plot(1);fires.forEach(path=>path.setAttribute('d',original))}
 onScroll();
}
function plot(time){
 ctx.clearRect(0,0,W,H);
 ctx.save();ctx.translate(0,H*.16);ctx.scale(1,.89);
 const u=pointerX-.5,v=pointerY-.5,n=innerWidth<700?48:91;
 ctx.strokeStyle='#ff581d';ctx.lineWidth=innerWidth<700?1:1.32;
 for(let j=0;j<n;j++){
  const t=j/(n-1);
  ctx.beginPath();

  const middle=.58+.14*Math.sin(t*5+time*.65+v);
  const midX=.5+.09*Math.sin(time*.49+t*2+u);
  const slope=.31*Math.cos(time*.61+5*t);
  ctx.moveTo(-2,H*(.15+t*.97));
  ctx.bezierCurveTo(W*.24,H*(-.44+1.57*t+.18*Math.sin(time*.8)),W*(midX-.17),H*(middle+slope),W*midX,H*middle);
  ctx.bezierCurveTo(W*(midX+.17),H*(middle-slope),W*(.75+u*.24),H*(1.7-2*t+.28*Math.sin(time*.69+t*2)),W+3,H*(.07+t*1.07));
  ctx.stroke();
 }
 ctx.restore();
}
const seed=x=>Math.abs(Math.sin(x*8539.63+3.46)*932.253)%1;
const streams=[
 [[.12,1.08],[.26,.75],[.79,.74],[.45,.42]],
 [[.45,.42],[.25,.25],[.16,.19],[.59,.138]],
 [[.59,.138],[.86,.142],[.86,-.02],[.91,-.1]],
 [[.07,1.1],[.49,.62],[1.33,.75],[.95,.4]],
 [[.95,.4],[.88,.27],[.26,.22],[.317,.225]]
];
function glow(t){
 ctx.clearRect(0,0,W,H);
 ctx.globalCompositeOperation='lighter';
 const count=W<600?460:950;
 for(let n=0;n<count;n++){
  const row=streams[n%5],phase=(seed(n+52)+t*(.045+seed(n+158)*.15))%1;
  const r=1-phase;
  const k=[r*r*r,3*r*r*phase,3*r*phase*phase,phase**3];
  let x=0,y=0;
  for(let j=0;j<4;j++){x+=k[j]*row[j][0];y+=k[j]*row[j][1]}
  const bias=seed(n+751)-.5;
  x+=bias*.075+.014*Math.sin(t+25*y+n)+(pointerX-.5)*.021;
  y+=(seed(n+121)-.5)*.05+.01*Math.sin(3*t+13*x+n);
  const rad=(.38+seed(n+44)*1.06)*Math.min(1.3,W/700+.36);
  ctx.fillStyle='rgba(255,87,16,'+f(.9*Math.sin(phase*Math.PI)*(.55+.35*Math.sin(5.1*t+n)))+')';
  ctx.beginPath();ctx.arc(x*W,y*H,rad,0,Math.PI*2);ctx.fill();
 }
}
function onScroll(){
 if(signal){
  heroActive = scrollY < stage.offsetHeight;
  return;
 }
 const travel=feature.offsetHeight-stage.clientHeight;
 const p=reduce?0:clamp(scrollY/Math.max(1,travel));
 progress=p;
 heroActive=scrollY<feature.offsetHeight;
 feature.classList.toggle('off',p>=.995);
 const safe=!reduce;
 {
  const reveal=safe?ease(clamp((p-.08)/.92)):p;
  const n=1-reveal;
  const slope=Math.sin(reveal*Math.PI)*19;
  hero.style.clipPath=p===0?'none':'polygon(0 0,100% 0,100% '+f(n*100-slope)+'%,0 '+f(n*100+slope)+'%)';
  fade(intro,1-p*2.8);fade(mast,1-p*5);fade(edge,1-p*6);
  if(wave)wave.style.transform='translateY('+f(-p*140)+'%)';
  if(art){art.style.transform='scale('+f(1+.22*p)+')';fade(art,1-p*.77)}
  if(safe)intro.style.transform='translate3d(0,'+f(-p*78)+'px,0)';
 }
 if(p===1)feature.style.visibility='hidden';
 else feature.style.visibility='';
}
function draw(now){
 frame=0;
 if(reduce||document.hidden)return;
 if(now-last>15){
  const dt=Math.max(0,Math.min(80,now-prev));
  last=now;prev=now;
  const t=(now-start)*.001;
  energy+=((hot?1:0)-energy)*(1-Math.exp(-dt*.008));
  pointerX+=(aimX-pointerX)*(1-Math.exp(-dt*.006));
  pointerY+=(aimY-pointerY)*(1-Math.exp(-dt*.006));
  if(heroActive&&progress<1){
   flicker(t);
   if(wave)plot(t*.72);if(art)glow(t);
  }else if(scrollY+innerHeight>document.body.offsetHeight-(signal?innerWidth*.5:250))flicker(t);
 }
 frame=requestAnimationFrame(draw);
}
function resume(){if(!frame&&!reduce&&!document.hidden)frame=requestAnimationFrame(draw)}
pref.addEventListener('change',()=>{reduce=pref.matches;size();resume()});
document.addEventListener('visibilitychange',resume);
addEventListener('scroll',onScroll,{passive:true});addEventListener('resize',size);
document.fonts.ready.then(size);size();resume();
const motionOK=()=>!reduce;
const io=new IntersectionObserver(events=>events.forEach(e=>{
 if(!e.isIntersecting)return;
 io.unobserve(e.target);
 if(motionOK())e.target.classList.add('rise');
}),{threshold:.18});
if(!signal)all('.guide,.bench').forEach(section=>io.observe(section));
const sparkHost=one('.giant');
if(sparkHost){
 const burst=()=>{
  if(!motionOK()||progress>.1||!matchMedia('(hover:hover) and (pointer:fine)').matches)return;
  sparkHost.querySelectorAll('b').forEach(x=>x.remove());
  for(let n=0;n<11;n++){
   const spark=document.createElement('b');
   sparkHost.append(spark);
   const length=(.5+seed(n)*.7)*sparkHost.clientHeight;
   const move=spark.animate([{opacity:0,transform:'translate(0,0) scale(.5)'},{opacity:1,offset:.12},{opacity:0,transform:'translate('+((seed(31+n)-.4)*length*.3)+'px,'+(-length*.18)+'px) scale(.15)'}],{duration:480+seed(n+19)*680,delay:seed(n+9)*240,easing:'ease-out',fill:'both'});
   move.onfinish=()=>spark.remove();
  }
 };
 sparkHost.addEventListener('pointerenter',burst);
}

all('[data-detail]').forEach(a=>a.addEventListener('click',()=>all('.accordion details')[a.dataset.detail].open=true));
all('a[href^="#"]').forEach(a=>a.addEventListener('click',ev=>{
 if(ev.metaKey||ev.altKey||ev.ctrlKey||ev.shiftKey)return;
 const target=one(a.hash);
 if(!target)return;
 ev.preventDefault();closeMenu();
 if(location.hash!==a.hash)history.pushState(null,'',a.hash);
 document.querySelectorAll('.curtain').forEach(el=>el.remove());
 const distance=target.getBoundingClientRect().top;
 const go=()=>{
  target.scrollIntoView({behavior:motionOK()?'smooth':'instant'});
  if(!target.matches('a,button'))target.tabIndex=-1;
  target.focus({preventScroll:true});
 };
 if(!signal&&motionOK()&&Math.abs(distance)>innerHeight*1.5){
  const screen=document.createElement('div');screen.className='curtain';
  document.body.appendChild(screen);
  const anim=screen.animate([{clipPath:'polygon(0 110%,100% 140%,100% 160%,0 160%)'},{clipPath:'polygon(0 -35%,100% -5%,100% 130%,0 101%)',offset:.48},{clipPath:'polygon(0 -35%,100% -5%,100% 130%,0 101%)',offset:.52},{clipPath:'polygon(0 -40%,100% -40%,100% -5%,0 -35%)'}],{duration:615,easing:'cubic-bezier(.58,0,.32,1)'});
  const swap=()=>{if(!screen.isConnected)return;if(anim.currentTime>=290)go();else requestAnimationFrame(swap)};
  requestAnimationFrame(swap);
  anim.onfinish=()=>screen.remove();
 }else go();
}));
all('[data-ex],[data-mode],#violation,[data-run]').forEach(btn=>btn.addEventListener('click',()=>{
 const part=btn.hasAttribute('data-run')?one('#results'):btn.dataset.mode?one('#result'):one('#source');
 if(motionOK()){
  part.classList.remove('swapping');void part.offsetWidth;part.classList.add('swapping');
 }
}));
})();
