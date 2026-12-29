'use strict';
const one = (selector) => document.querySelector(selector);
const all = (selector) => Array.from(document.querySelectorAll(selector));
const {examples, runs} = VELA_DATA;
const onBlack = document.body.classList.contains('filament');
const onWhite = document.body.classList.contains('pulse');
let active = 1;
let mode = onBlack ? 'assembly' : 'output';
let showError=false;
const modal = one('dialog[aria-labelledby]');
const menu = one('.menu');
const statusBox = one('#status');
const escapeHTML = text => text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
const select = (query, el) => all(query).forEach(btn=>btn.setAttribute('aria-pressed', btn===el?'true':'false'));
const valueButton = (key, value) => one('[data-'+key+'="'+value+'"]');

function colorCode(text, lang) {
  const pattern = lang==='assembly'
   ? /([._]\w+:?|\b(?:mov|str|ret|stp|ldr|ldp|add|sub|bl|adrp|b|cmp|lsl|cbz|cbnz)\b|#-?\d+)/g
   : /(\/\/.*$|"[^"]*"|\b(?:fn|for|return|mut|if|in|import|struct|move)\b|\b(?:u8|u64|string|print|text|heap)\b|\b\d+\b)/g;
  return text.split('\n').map((line,i)=>{
    const code = escapeHTML(line).replace(pattern, token=>{
      let type='keyword';
      if(token.startsWith('//')) type='comment';
      else if(/^[".]/.test(token)) type='string';
      else if(/^[#\d]/.test(token)) type='number';
      else if(/^(?:u8|u64|string|print|text|heap|_)/.test(token)) type='call';
      return '<span class="'+type+'">'+token+'</span>';
    });
    return '<span class="line" data-num="'+(i+1)+'">'+code+'</span>';
  }).join('\n');
}
let trialFrame,step=-1;
const replay=one('#playTrace'),trace=one('#tracePreview');
const prefersCalm=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
const models=[
 ['Print a line','The program starts in <code>main</code>. The <code>print</code> call writes a string to the terminal.'],
 ['Count the digits','Each column shows one byte of <code>Vela64</code>. Only <code>6</code> and <code>4</code> fall between ASCII 48 and 57.'],
 ['Change the owner','The <code>move</code> on line 12 transfers the buffer to <code>finished</code>. Try reading the original name on line 14.'],
 ['Advance the sequence','The loop adds two unsigned integers at a time. After 90 steps, <code>a</code> holds the 90th Fibonacci number.']
];
function stateTrace(i){
  step=i;
  const cells=Array.from(trace.querySelectorAll('button'));
  const allDone=i===-1;
  cells.forEach((c,j)=>{
   c.classList.toggle('now',j===i);
   c.classList.toggle('faint',!allDone&&j>i);
   c.setAttribute('aria-pressed',j===i);
  });
  const line=allDone?-1:[2,('Vela64'[i]>='0'&&'Vela64'[i]<='9'?6:5),[10,11,12][i],7][active];
  all('#source .line').forEach(l=>l.classList.toggle('highlighted',Number(l.dataset.num)===line));
  const tip=one('#traceNote');
  if(tip){
   if(active===1)tip.textContent=allDone?'2 digits in 6 bytes':'Byte '+(i+1)+' · ASCII '+('Vela64'.charCodeAt(i))+' · '+(i<4?'Skip':i===4?'1 digit':'2 digits');
   if(active===2)tip.textContent=allDone?'finished owns the buffer':['original owns the buffer','brighten increments two values','finished owns the buffer'][i];
   if(active===3)tip.textContent=allDone?'90 iterations':'Step '+((i+1)*10)+' · '+cells[i].dataset.val;
  }
}
function stopTrace(){
 cancelAnimationFrame(trialFrame);trialFrame=0;
 replay.lastChild.textContent=' Replay';
}
replay.onclick=()=>{
 if(trialFrame){stopTrace();stateTrace(-1);return}
 const cells=Array.from(trace.querySelectorAll('button'));
 if(!cells.length)return;
 if(prefersCalm()){stateTrace((step+1)%cells.length);return}
 let t0=performance.now();
 const update=now=>{
   let i=Math.floor((now-t0)/(active===2?850:470));
   if(i>=cells.length||prefersCalm()){
    stopTrace();stateTrace(-1);return;
   }
   if(i!==step)stateTrace(i);
   trialFrame=requestAnimationFrame(update);
 };
 replay.lastChild.textContent=' Stop';
 trialFrame=requestAnimationFrame(update);
};
function diagram(){
 replay.hidden=active===0;
 if(active===0)trace.innerHTML='<div class="bigHello" aria-hidden="true">'+[...'Hello, Vela!'].map((l,i)=>'<b style="animation-delay:'+i*50+'ms">'+l+'</b>').join('')+'</div>';
 if(active===1){
  const cells=Array.from('Vela64',(letter,i)=>{
   const bits=letter.charCodeAt(0).toString(2).padStart(8,'0');
   return '<button aria-label="'+letter+', ASCII '+letter.charCodeAt(0)+'" class="'+(i>3?'digit':'')+'"><b>'+letter+'</b><span>'+[...bits].map(bit=>'<i class="bit'+bit+'"></i>').join('')+'</span><small>'+letter.charCodeAt(0)+'</small></button>';
  }).join('');
  trace.innerHTML='<div class="byteMap">'+cells+'</div><div id="traceNote"></div>';
 }
 if(active===2){
  trace.innerHTML='<div class="moveSeq">'+['original','brighten','finished'].map((line,i)=>'<button><span>'+line+'</span><b>'+(i===0?'9':'10')+'</b><small>'+['Bind','Mutate','Move'][i]+'</small></button>').join('')+'</div><div id="traceNote"></div>';
 }
 if(active===3){
   let a=0n,b=1n,html='';
   for(let j=1;j<=90;j++){
    if(j%10===1)html+='<button>';
    [a,b]=[b,a+b];
    html+='<i style="height:'+(3+Math.log(Number(a))/Math.log(Number(examples[3].output))*94)+'%"></i>';
    if(j%10===0){
     const idx=html.lastIndexOf('<button>');
     html=html.slice(0,idx)+'<button aria-label="Fibonacci '+j+'" data-val="'+a+'">'+html.slice(idx+8)+'</button>';
    }
   }
   trace.innerHTML='<div class="sequence">'+html+'</div><div id="traceNote"></div><small>Fibonacci values · logarithmic scale</small>';
 }
 trace.querySelectorAll('button').forEach((btn,i)=>btn.onclick=()=>{stopTrace();stateTrace(i===step?-1:i)});
 stateTrace(-1);
}
function renderCode(){
 stopTrace();
 const example=examples[active],invalid=showError&&active===2,isAssembly=!invalid&&mode==='assembly';
 select('[data-ex]',valueButton('ex',active));
 one('#lesson-title').textContent=models[active][0];
 one('#lesson-text').innerHTML=models[active][1];
 one('#mainfile').textContent=example.file+'.vel';
 const error=one('#violation');
 error.hidden=active!==2;error.setAttribute('aria-pressed',String(invalid));
 error.textContent=invalid?'Restore code':'Test use after move';
 one('.source').classList.toggle('error',invalid);
 const src=invalid?example.source.replace('// print(original[0])','print(original[0])'):example.source;
 one('#source').innerHTML=colorCode(src,'source');
 one('.cmd').hidden=invalid;
 one('[data-mode=assembly]').hidden=invalid;
 one('[data-mode=output]').textContent=invalid?'Compiler diagnostic':'Output';
 select('[data-mode]',valueButton('mode',invalid?'output':mode));
 one('#result').innerHTML=invalid?"<span class='keyword'>use_after_move</span> · line 14, column 11\nownership of 'original' was already transferred":isAssembly?colorCode(example.assembly,'assembly'):escapeHTML(example.output);
 one('.pane.result').classList.toggle('assembly',isAssembly);
 one('.pane.result').classList.toggle('diagnostic',invalid);
 one('.pane.result pre').setAttribute('aria-label',invalid?'Recorded diagnostic':isAssembly?'Assembly of the full program':'Captured output of the full program');
 one('.outTag').hidden=isAssembly;
 one('.outTag').textContent=invalid?'Compilation stopped':'Standard output';
 trace.hidden=invalid||isAssembly;
 if(!trace.hidden)diagram();else replay.hidden=true;
 for(const p of all('.pane pre'))p.scrollTop=p.scrollLeft=0;
}
one('#violation').onclick=()=>{showError=!showError;renderCode()};
function showExample(n){
  active=Number(n);mode='output';
  showError=false;
  renderCode();
}
for(const btn of all('[data-ex]')) btn.onclick=()=>showExample(btn.dataset.ex);
for(const btn of all('[data-mode]')) btn.onclick=()=>{mode=btn.dataset.mode;renderCode()};

for(const link of all('[data-jump]')) link.onclick=()=>showExample(link.dataset.jump);

renderCode();

function renderResults(n){
  select('[data-run]',valueButton('run',n));
  let wins = 0;
  one('#results').innerHTML = runs[n].map(row=>{
    const verdict = (index)=>{
      if(row[index]!=='win') return '<span class="sr"> (inconclusive)</span>';
      wins++;
      return '<i title="Vela met the win criteria"></i><span class="sr"> (Vela won)</span>';
    };
    return '<tr><th scope="row">'+row[0]+'</th><td>'+row[1]+'</td><td>'+row[2]+verdict(6)+'</td><td>'+row[3]+verdict(7)+'</td></tr>';
  }).join('');
  one('#verdict').textContent = 'Run '+(n+1)+' · '+wins+' wins, 0 losses, '+(20-wins)+' inconclusive';
}
for(const btn of all('[data-run]'))btn.onclick=()=>renderResults(Number(btn.dataset.run));
renderResults(0);

function closeMenu(){
  menu.setAttribute('aria-expanded','false');
  one('.mast').classList.remove('open');
}
menu.onclick=()=>{
  const open = menu.getAttribute('aria-expanded')==='true';
  menu.setAttribute('aria-expanded',!open);
  one('.mast').classList.toggle('open',!open);
};
document.addEventListener('keydown',e=>{
  if(e.key==='Escape' && menu.getAttribute('aria-expanded')==='true'){closeMenu();menu.focus()}
});
document.addEventListener('click',e=>{if(!menu.contains(e.target))closeMenu()});
document.addEventListener('focusin',e=>{if(!one('.mast').contains(e.target))closeMenu()});
const setup = {
 mac:'Install Rust and the Xcode Command Line Tools on macOS.',
 linux:'Experimental support for GNU/Linux on ARM64. Install Rust, GCC, glibc development headers and GNU binutils.'
};
for(const btn of all('[data-os]'))btn.onclick=()=>{
  select('[data-os]',btn);
  one('#os-info').textContent=setup[btn.dataset.os];
};
for(const btn of all('[data-start]'))btn.onclick=()=>{
  const e=examples[btn.closest('.codepanel')?active:0];
  one('#command').textContent='git clone --recurse-submodules https://github.com/xcrap/vela.git\ncd vela\n./vela run examples/'+e.file+'.vel'+(e.id==='bytes'?' -- Vela64':'');
  one('#expected').textContent=e.output;
  modal.showModal();
};
modal.querySelector('.close').onclick=()=>modal.close();
modal.onclick=e=>{if(e.target===modal)modal.close()};
let feedbackTimer;
function notify(msg) {
  (modal.open?modal:document.body).append(statusBox);
  statusBox.textContent=msg;
  statusBox.classList.add('visible');
  clearTimeout(feedbackTimer);
  feedbackTimer=setTimeout(()=>statusBox.classList.remove('visible'),1900);
}
modal.onclose=()=>statusBox.classList.remove('visible');
for(const btn of all('[data-copy]')) btn.onclick=async()=>{
  const target=one('#'+btn.dataset.copy);
  const old=btn.getAttribute('aria-label');
  const text=target.textContent;
  try{
    await navigator.clipboard.writeText(text);
    notify('Copied');
  }catch{
    const selection=window.getSelection();
    const range=document.createRange();
    range.selectNodeContents(target);
    selection.removeAllRanges();
    selection.addRange(range);
    if(document.execCommand('copy')){notify('Copied');selection.removeAllRanges()}
    else {notify('Text selected · Press ⌘C or Ctrl+C');return}
  }
  btn.classList.add('copied');
  btn.setAttribute('aria-label','Copied');
  setTimeout(()=>{btn.classList.remove('copied');btn.setAttribute('aria-label',old)},1700);
};
