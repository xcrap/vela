/* Plain Signal 03 — read only from the recorded benchmark snapshot. */
const ownerSequence=(()=>{
 const {suite}=VELA_DATA;
 const host=one('#benchmarks'), dial=one('.spokes'), strip=one('.ticks'), box=one('#workload');
 const names=['Vela','Blood','Rust'];
 const two=x=>String(x).padStart(2,'0');
 const first=times=>times[0]<Math.min(times[1],times[2]);
 const repeat=suite.map(item=>item.runs.every(first));
 const ms=x=>x.toFixed(x<.01?5:x<.2?4:3);
 const number=x=>ms(x)+' ms';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const motion=()=>!reduced.matches;
 const pointer=matchMedia('(hover:hover) and (pointer:fine)');
 const notes={
  vec_sum_i64:'Add the elements of a signed 64-bit integer vector.',
  bytes_eq:'Compare two borrowed byte buffers with scan.equal.',
  str_split_lines:'Split a string into separate lines.',
  u64_to_str:'Format unsigned 64-bit integers as decimal strings.',
  str_to_u64:'Parse decimal text as unsigned 64-bit integers.',
  hex_encode:'Convert bytes to hexadecimal text.',
  hex_decode:'Decode hexadecimal pairs back into bytes.',
  json_parse:'Validate a JSON document and visit each key and value in source order.',
  blake3_16mb:'Hash a 16 MiB buffer with BLAKE3 using a native adapter.',
  arena_alloc_20k:'Allocate 20,000 records in a contiguous arena.',
  interner_100k:'Assign reusable integer IDs to repeated strings.',
  bitset_and:'Intersect two bitsets and count the bits they share.',
  map_u64_lookup:'Look up unsigned integer keys in a hash map.',
  map_str_insert:'Insert string keys into a dictionary.',
  diff_10k:'Compute a line-by-line edit script using the Myers diff algorithm.',
  str_push:'Append repeated text to a growing string, with periodic reads and clears.',
  map_count_words:'Count word occurrences using a dictionary.',
  vec_sort_str:'Sort a vector of strings and check the resulting order.',
  str_join:'Measure and join strings with a separator.',
  vec_sort_u64:'Sort unsigned 64-bit integers and check the resulting order.',
  bytes_push:'Append bytes to a growable vector.',
  map_insert_u64:'Insert unsigned integer keys into a hash map.',
  vec_index_write:'Vela skips overwritten stores. Only the last 4,096 of four million writes execute.',
  vec_push_pop:'Append values, then remove and sum elements from the end of a vector.',
  vec_push:'Append integers to a growing vector.',
  heapsort:'Build an integer heap and repeatedly extract its largest element.',
  nbody:'Simulate the motion of bodies under gravity.',
  particles:'Update particle positions and velocities over multiple time steps.',
  hashmap:'Probe a hash table with a fixed sequence of keys.',
  ast_enum_fold:'Traverse a tree and combine values from its nodes.',
  closure_hof_chain:'Filter, transform and reduce values in one loop.',
  fails_propagate:'Pass failures through a chain of fallible calls.',
  service_dispatch:'Choose a scoring function at runtime and apply it to the input.',
  alloc_churn_mixed:'Allocate a mix of byte and integer vectors and replace older allocations.',
  nested_map_vec_mut:'Group values by key, then sort and sum each group.',
  bytes_find_any:'Find keywords in a byte buffer and check the candidate matches.',
  utf8_validate_16mb:'Validate 16 MiB of UTF-8. Vela uses ARM64 SIMD to check adjacent bytes.',
  f64_parse_and_fmt:'Parse and format double-precision numbers using a native adapter.',
  wire_varint_codec:'Encode variable-length integers into a binary buffer and decode them again.',
  zstd_decompress:'Decompress a Zstandard frame with the native library.',
  sha256_16mb:'Compute a SHA-256 digest over 16 MiB with a native adapter.'
 };
 const plot=one('.focusPlot'), samples=[];
 let run=0, current=7, app=0, cpuRun=0;
 // Roll only real readings through a one-line mask. During a quick sweep, retarget
 // the incoming face instead of starting another animation on each mouse event.
 function timing(node){
   node.classList.add('timing');
   node.innerHTML='<span class="timeFace"><span></span> <small>ms</small></span><span class="lastTime" aria-hidden="true"></span>';
   const face=node.firstElementChild, prior=node.lastElementChild, amount=face.firstElementChild;
   let incoming,outgoing;
   return (value,instant=false)=>{
     const next=String(value),last=amount.textContent;
     if(last===next)return;
     amount.textContent=next;
     if(instant||!motion()||!last){
       incoming?.cancel();outgoing?.cancel();return;
     }
     if(incoming?.playState==='running'&&incoming.currentTime<120)return;
     incoming?.cancel();outgoing?.cancel();
     const sign=Number(next)>Number(last)?1:-1;
     const options={duration:220,easing:'cubic-bezier(.23,1,.32,1)'};
     const offset=y=>'translateY('+(sign*y*100)+'%)';
     prior.dataset.amount=last;
     outgoing=prior.animate([{transform:'none',opacity:1},{transform:offset(-1),opacity:.2}],options);
     incoming=face.animate([{transform:offset(1),opacity:.35},{transform:'none',opacity:1}],options);
   };
 }
 const readings=all('.readBar').map(el=>({time:timing(el.querySelector('strong')),bar:el.querySelector('i')}));
 // Keep the summary link and hit areas fixed while scrubbing. Only update the
 // two fields inside the floating readout, once per change of workload.
 const ticks=[],tag=one('.tickLabel'),readout=one('.tickReadout');
 let reading=-1,tabStop=0;
 function preview(i){
   if(i===reading)return;
   ticks[reading]?.classList.remove('reading');
   reading=i;
   if(i<0)return;
   const {name,runs}=suite[i];
   readout.firstElementChild.textContent=name;
   readout.lastElementChild.textContent=number(runs[0][0]);
   ticks[i].classList.add('reading');
 }
 function openTick(i){
   preview(-1);
   if(run!==0)changeRun(0,true);
   pick(i,true);
   tag.click();
 }
 strip.addEventListener('pointerleave',()=>preview(-1));
 strip.addEventListener('focusout',e=>{if(!strip.contains(e.relatedTarget))preview(-1)});
 document.addEventListener('keydown',e=>{if(e.key==='Escape')preview(-1)});
 window.addEventListener('blur',()=>preview(-1));
 const arc=360/suite.length;
 one('#repeated').textContent=repeat.filter(Boolean).length;
 suite.forEach(({name,runs},i)=>{
   box.add(new Option(name,i));
   const b=document.createElement('button');
   b.className='shaft';
   b.setAttribute('aria-label',name+(repeat[i]?', Vela led in both runs':', no repeated Vela lead'));
   const dash=document.createElement('i');
   dash.style.transform='rotate('+i*arc+'deg)';dash.className=repeat[i]?'led':'';
   one('.dialMini').append(dash);
   b.innerHTML='<span class="column"><i></i></span><b></b><small>'+two(i+1)+'</small>';
   b.firstElementChild.style.animationDelay=(i*10)+'ms';
   b.addEventListener('click',e=>pick(i,e.detail===0));
   b.addEventListener('pointermove',e=>{if(pointer.matches&&e.pointerType==='mouse'&&current!==i)pick(i)});
   b.addEventListener('focus',()=>{if(current!==i&&b.matches(':focus-visible'))pick(i,true)});
   b.addEventListener('keydown',e=>{
    const jump={ArrowRight:1,ArrowLeft:-1,ArrowUp:1,ArrowDown:-1,Home:-current,End:suite.length-current-1}[e.key];
    if(jump===undefined)return;
    e.preventDefault();pick(current+jump,true);samples[current].focus({preventScroll:true});
   });
   dial.append(b);samples.push(b);
   const tick=document.createElement('a');
   tick.href='#benchmarks';tick.tabIndex=i===tabStop?0:-1;
   tick.setAttribute('aria-label',name+', '+number(runs[0][0])+', view benchmark '+(i+1)+' of '+suite.length);
   tick.className=repeat[i]?'led':'';
   tick.innerHTML='<i></i>';
   tick.firstChild.style.height=(18+82*(Math.log10(runs[0][0])+3)/5)+'%';
   tick.firstChild.style.animationDelay=(i*10+350)+'ms';
   tick.addEventListener('pointerenter',e=>{
     if(pointer.matches&&e.pointerType==='mouse')preview(i);
   });
   tick.addEventListener('focus',()=>{
     ticks[tabStop].tabIndex=-1;
     tabStop=i;tick.tabIndex=0;
     if(tick.matches(':focus-visible'))preview(i);
   });
   tick.addEventListener('keydown',e=>{
     const next={ArrowLeft:i-1,ArrowRight:i+1,Home:0,End:suite.length-1}[e.key];
     if(next===undefined)return;
     e.preventDefault();
     const j=Math.max(0,Math.min(suite.length-1,next));
     ticks[j].focus({preventScroll:true});preview(j);
   });
   tick.addEventListener('click',ev=>{
     if(ev.metaKey||ev.altKey||ev.ctrlKey||ev.shiftKey)return;
     ev.preventDefault();openTick(i);
   });
   ticks.push(tick);strip.append(tick);
 });
 // Native touch targeting can shift a tap across two narrow columns.
 // Track the actual position for taps and horizontal scrubbing. Vertical pans stay native.
 function touchColumns(area,previewColumn,commit,cancel){
   let tap=null,lastTouch=-1000;
   const indexAt=x=>{
     const rect=area.getBoundingClientRect();
     return Math.max(0,Math.min(suite.length-1,Math.floor((x-rect.left)*suite.length/rect.width)));
   };
   area.addEventListener('touchstart',ev=>{
     const point=ev.touches[0];
     tap=ev.touches.length===1?{x:point.clientX,y:point.clientY,scrub:false}:null;
     if(!tap)cancel();
   },{passive:true});
   area.addEventListener('touchmove',ev=>{
     if(!tap)return;
     const point=ev.touches[0],x=Math.abs(point.clientX-tap.x),y=Math.abs(point.clientY-tap.y);
     if(!tap.scrub&&y>5&&y>x){tap=null;cancel();return}
     if(tap.scrub||x>5){tap.scrub=true;previewColumn(indexAt(point.clientX))}
   },{passive:true});
   area.addEventListener('touchend',ev=>{
     if(!tap)return;
     if(ev.cancelable)ev.preventDefault();
     lastTouch=performance.now();
     const index=indexAt(ev.changedTouches[0].clientX);
     if(tap.scrub){previewColumn(index);cancel()}else commit(index);
     tap=null;
   },{passive:false});
   area.addEventListener('touchcancel',()=>{tap=null;cancel()});
   area.addEventListener('click',ev=>{
     if(ev.detail!==0&&performance.now()-lastTouch<400){ev.preventDefault();ev.stopImmediatePropagation()}
   },true);
 }
 const inspectColumn=i=>{if(i!==current)pick(i)};
 touchColumns(dial,inspectColumn,inspectColumn,()=>{});
 touchColumns(strip,preview,openTick,()=>preview(-1));
 const compare=one('#rival');
 const currentBase=t=>Number(compare.value)|| (t[1]<t[2]?1:2);
 const difference=t=>100*(1-t[0]/t[currentBase(t)]);
 const deltas=[];
 function refresh(){
  suite.forEach(({name,runs},i)=>{
   const t=runs[run],base=currentBase(t),d=difference(t);
   deltas[i]=d;
   const node=samples[i],value=Math.abs(d).toFixed(1),slower=d<0;
   node.classList.toggle('slower',slower);
   node.style.setProperty('--extent',Math.abs(d)/1.5+'%');
   node.setAttribute('aria-label',name+', '+value+'% '+(slower?'more':'less')+' time than '+names[base]);
   node.querySelector('b').textContent=(slower?'+':'−')+value+'%';
   if(one('.blueprint')){
    const label=document.createElement('span');label.textContent=name;node.querySelector('b').prepend(label);
    node.dataset.edge=i<14?'l':i>26?'r':'c';
   }
   node.classList.toggle('nearEdge',i<3||i>=38);
  });
 }
 function pick(i,instant=false){
   current=(i+suite.length)%suite.length;
   box.value=String(current);
   const {name,runs}=suite[current],times=runs[run],max=Math.max(...times);
   box.dataset.length=name.length>15?'long':name.length>11?'mid':'short';
   one('#caseNo').textContent='Workload '+two(current+1)+' / '+suite.length;
   one('#explain').textContent=notes[name];
   samples.forEach((s,j)=>{
     s.classList.toggle('neighbor',Math.abs(j-current)===1);
     if(j===current||s.getAttribute('aria-pressed')!=='false'){
       s.setAttribute('aria-pressed',j===current);s.tabIndex=j===current?0:-1;
     }
   });
   plot.classList.toggle('instant',instant);
   readings.forEach(({time,bar},k)=>{
     time(ms(times[k]),instant);
     bar.style.clipPath='inset(0 '+(100-100*times[k]/max)+'% 0 0)';
   });
   const d=deltas[current];
   one('#delta').textContent='Vela took '+Math.abs(d).toFixed(1)+'% '+(d<0?'more':'less')+' time than '+names[currentBase(times)]+'.';
   host.dataset.workload=current;
 }
 compare.onchange=()=>{refresh();pick(current)};
 refresh();
 const method=one('#methodSheet');
 one('.methodBtn').onclick=()=>method.showModal();
 method.querySelector('.close').onclick=()=>method.close();
 method.onclick=e=>{if(e.target===method)method.close()};
 all('[data-step]').forEach(btn=>btn.onclick=e=>pick(current+Number(btn.dataset.step),e.detail===0));
 function changeRun(n,instant=false){
   run=n;refresh();select('[data-suite]',valueButton('suite',run));pick(current,instant);
   if(!one('#atlas').hidden)drawAtlas();
 }
 all('[data-suite]').forEach(btn=>btn.onclick=e=>changeRun(Number(btn.dataset.suite),e.detail===0));
 box.onchange=()=>pick(Number(box.value),box.matches(':focus-visible')&&keyboardSelect);
 let keyboardSelect=false;
 box.addEventListener('pointerdown',()=>keyboardSelect=false);
 box.addEventListener('keydown',()=>keyboardSelect=true);
 pick(current);
 // Both absolute and relative views use the same medians as the dial.
 const list=one('#atlasBody'),atlas=one('#atlas'),opener=one('#openAtlas');
 const rows=suite.map((item,i)=>{
   const row=document.createElement('button');
   row.className='dataRow';
   row.innerHTML='<span>'+item.name+'</span><span class="logAxis" aria-hidden="true"><i></i><i></i><i></i></span><span></span><span></span><span></span>';
   row.onclick=()=>{pick(i,true);one('.focusPlot').scrollIntoView({block:'center'});box.focus({preventScroll:true})};
   list.append(row);
   return row;
 });
 function drawAtlas(){
   const sort=one('#sort').value;
   const ranked=suite.map(({name,runs},i)=>{
     const t=runs[run];
     rows[i].setAttribute('aria-label',name+' · '+t.map((x,j)=>names[j]+' '+number(x)).join(', '));
     t.forEach((value,k)=>{
       rows[i].children[1].children[k].style.transform='translateX('+((Math.log10(value)+3)*20)+'%)';
       rows[i].children[2+k].textContent=ms(value);
     });
     return {i,name,time:t[0],gap:t[0]/Math.min(t[1],t[2]),order:i};
   });
   ranked.sort((a,b)=>sort==='name'?a.name.localeCompare(b.name):a[sort]-b[sort]);
   ranked.forEach(({i})=>list.append(rows[i]));
   one('#runCaption').textContent='Run '+(run+1)+' · ms';
 }
 function toggleAtlas(){
   atlas.hidden=!atlas.hidden;
   opener.setAttribute('aria-expanded',!atlas.hidden);
   if(!atlas.hidden)drawAtlas();
 }
 one('#sort').onchange=drawAtlas;
 opener.onclick=()=>{toggleAtlas();if(!atlas.hidden)opener.scrollIntoView({block:'start',behavior:motion()?'smooth':'instant'})};
 one('.foldAtlas').onclick=()=>{toggleAtlas();opener.focus({preventScroll:true});opener.scrollIntoView({block:'center'})};
 one('#exportSet').onclick=()=>{
   const out=['workload,run,vela_ms,blood_ms,rust_ms'];
   suite.forEach(item=>item.runs.forEach((times,r)=>out.push([item.name,r+1,...times].join(','))));
   const a=document.createElement('a');
   a.href=URL.createObjectURL(new Blob([out.join('\r\n')],{type:'text/csv;charset=utf-8'}));
   a.download='Vela-0.6.0-dev-elapsed-times.csv';
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
 };
 // Application chart. Same scale on all ten apps, including the repeat.
 const cpu=one('.cpuViz'), output=one('.cpuRead');
 const maxCPU=Math.ceil(Math.max(...runs.flat().flatMap(row=>row.slice(1,4).map(Number))));
 output.innerHTML='<strong></strong>'+names.map(l=>'<span>'+l+' <b></b></span>').join('');
 const cpuTimes=Array.from(output.querySelectorAll('b'),timing);
 function showApp(i,instant=false){
  app=i;
  const row=runs[cpuRun][app];
  all('.cpuItem').forEach((el,k)=>el.setAttribute('aria-pressed',k===app));
  output.firstElementChild.textContent=row[0];
  cpuTimes.forEach((time,k)=>time(row[k+1],instant));
 }
 runs[0].forEach((row,i)=>{
  const el=document.createElement('button');
  el.className='cpuItem';
  el.innerHTML='<span class="trio"><i></i><i></i><i></i></span><span class="appName">'+row[0]+'</span>';
  el.addEventListener('pointermove',e=>{if(pointer.matches&&e.pointerType==='mouse'&&i!==app)showApp(i)});
  el.onclick=e=>showApp(i,e.detail===0);
  el.onfocus=()=>{if(el.matches(':focus-visible'))showApp(i,true)};
  cpu.append(el);
 });
 function showCpu(n,instant=false){
   cpuRun=n;
   all('.cpuItem').forEach((el,i)=>{
     const row=runs[n][i];
     el.setAttribute('aria-label',row[0]+'. '+names.map((l,k)=>l+' '+row[k+1]+' ms').join(', '));
     el.querySelectorAll('i').forEach((bar,k)=>bar.style.clipPath='inset('+(100*(1-Number(row[k+1])/maxCPU))+'% 0 0)');
   });
   showApp(app,instant);
 }
 all('[data-run]').forEach(btn=>btn.addEventListener('click',e=>showCpu(Number(btn.dataset.run),e.detail===0)));
 showCpu(0);
 // Three octets in two named slots. The face indicators read from bit 7 to bit 0.
 const schematic=one('.diagram');
 const base=[9,127,255],raised=base.map(x=>Math.min(x+1,255));
 const stages=[
  ['Bind the bytes','The name original owns the buffer. Each block holds one unsigned byte.'],
  ['Change the values','brighten adds one to each byte below 255. The caller allows the change with mut.'],
  ['Transfer ownership','The buffer now belongs to finished. Reading finished[0] prints 10.'],
  ['Use after move','The compiler rejects this line. The name original can no longer access the buffer.']
 ];
 const tile='M0 0 106 53 0 106 -106 53Z';
 const positions=(fn)=>base.map((v,i)=>'<g transform="translate('+i*114+' '+i*57+')">'+fn(i)+'</g>').join('');
 const socket=(x,y,target)=>'<g class="socket '+target+'" transform="translate('+x+' '+y+')">'+positions(i=>'<path d="'+tile+'"/>')+
   '<path class="leadLine" d="M350 164H493"/><circle cx="350" cy="164" r="4"/><text x="375" y="151">'+target+'</text></g>';
 const block=i=>'<g class="blockUnit"><path class="baseShadow" d="'+tile+'"/>'+
  '<g class="upper"><path class="face" d="M-106 53 0 106V158L-106 105Z"/><path class="side" d="M106 53 0 106V158L106 105Z"/>'+
  '<path class="lid" d="'+tile+'"/><text class="byte" text-anchor="middle" transform="translate(0 53) matrix(.95 .475 -.95 .475 0 0)" y="16">'+base[i]+'</text>'+
  '<g transform="translate(-97 71) skewY(26.565)">'+Array.from({length:8},(_,k)=>'<rect x="'+k*11.4+'" y="0" width="7.5" height="25"/>').join('')+'</g>'+
  '<text class="addr" transform="translate(11 136) skewY(-26.565)">0'+i+'</text></g></g>';
 schematic.innerHTML='<svg viewBox="0 0 840 508" aria-hidden="true"><defs><pattern id="grid" width="96" height="48" patternUnits="userSpaceOnUse"><path d="M0 0 96 48M96 0 0 48" stroke="#181714" opacity=".07" stroke-width="1"/></pattern></defs>'+
 '<rect fill="url(#grid)" width="100%" height="100%"/>'+
 '<g transform="translate(315 75)">'+socket(0,0,'original')+socket(-194,116,'finished')+
 '<g class="cargo">'+positions(block)+'</g></g></svg>';
 schematic.querySelector('defs').insertAdjacentHTML('beforeend','<linearGradient id="copper"><stop stop-color="#f34407"/><stop offset="1" stop-color="#a01a00"/></linearGradient><linearGradient id="satin" x2=".88" y2="1"><stop stop-color="#ff9139"/><stop offset=".48" stop-color="#ff641d"/><stop offset="1" stop-color="#fa3900"/></linearGradient>');
 const phaseHost=one('#ownership');
 const cargo=one('.cargo'),progressLine=one('.transferProgress');
 let manual=false,scrollPhase=0;
 function setPhase(n,keyboard=false){
   phaseHost.classList.toggle('instant',keyboard);
   phaseHost.dataset.phase=n;
   select('button[data-phase]',all('button[data-phase]')[n]);
   const index=one('#stateIndex');
   index.textContent=two(n+1);
   one('#stateTitle').textContent=stages[n][0];
   one('#stateText').textContent=stages[n][1];
   all('.blockUnit').forEach((group,i)=>{
    const value=(n===0?base:raised)[i];
    group.querySelector('.byte').textContent=value;
    group.querySelectorAll('rect').forEach((r,j)=>r.classList.toggle('high',!!(value&(128>>j))));
   });
 }
 all('button[data-phase]').forEach(btn=>btn.onclick=e=>{
   manual=true;
   const n=Number(btn.dataset.phase);
   phaseHost.classList.remove('tracking');
   cargo.style.removeProperty('transform');
   if(progressLine)progressLine.style.transform='scaleX('+((n+1)/4)+')';
   setPhase(n,e.detail===0);
 });
 one('.exampleLink').addEventListener('click',()=>{
   if(phaseHost.dataset.phase==='3'&&!showError)one('#violation').click();
 });
 setPhase(0);
 // Manual line selection takes precedence until the scroll reaches another step.
 return function follow(p){
   const phase=p<.19?0:p<.54?1:p<.85?2:3;
   if(manual&&phase===scrollPhase)return;
   manual=false;scrollPhase=phase;
   if(Number(phaseHost.dataset.phase)!==phase)setPhase(phase);
   phaseHost.classList.add('tracking');
   const x=Math.min(1,Math.max(0,(p-.36)/.36));
   const k=x*x*(3-2*x);
   cargo.style.transform='translate('+(-194*k)+'px,'+(116*k-28*Math.sin(Math.PI*k))+'px)';
   progressLine.style.transform='scaleX('+(.25+p*.75)+')';
 };
})();
