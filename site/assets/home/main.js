'use strict';
const suites={
  full:{label:'Workloads',clock:'Elapsed time',note:'Median of six process medians. Elapsed times are descriptive.',
    picks:['utf8_validate_16mb','particles','closure_hof_chain','hex_decode','arena_alloc_20k','f64_parse_and_fmt']},
  kernels:{label:'Kernels',clock:'Thread CPU',note:'24 rounds per kernel. Strict wins require a 3% margin and a paired sign test.',
    picks:['heap','strings','structs','hailstone','smooth','remainder']},
  apps:{label:'Apps',clock:'Child CPU',note:'30 rounds per app, including startup. Strict wins require a 3% margin and a paired sign test.',
    picks:['ledger','tokens','expenses','balance','textstat','manifest']}
};
const titles={utf8_validate_16mb:'UTF-8 validation',closure_hof_chain:'Closure chain',f64_parse_and_fmt:'Float parsing & formatting',
 arena_alloc_20k:'Arena allocation',textstat:'Text statistics',zstd_decompress:'Zstandard decode',
 json_parse:'JSON parsing',hex_decode:'Hex decode',hex_encode:'Hex encode',fib:'Fibonacci',lcg:'LCG',nbody:'N-body',
 sha256_16mb:'SHA-256 · 16 MB',blake3_16mb:'BLAKE3 · 16 MB',ast_enum_fold:'AST enum fold',u64_to_str:'u64 to string',
 str_to_u64:'String to u64',bytes_eq:'Byte equality',vec_sum_i64:'Vector sum · i64',str_split_lines:'Split lines',
 map_str_insert:'Map string insert',interner_100k:'String interning',str_push:'String push',str_join:'String join'};
const title=k=>titles[k]||k.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
const time=ns=>(ns/1e6).toFixed(ns<1e6?4:3);
const ratio=row=>Math.min(row.ns[1],row.ns[2])/row.ns[0];
const gap=r=>100*(1-Math.min(ratio(r),1/ratio(r)));
const leads=row=>row.vs.every(v=>v==='lower'||v==='win');
let suite='full',run=0,choice=suites.full.picks[0];
const ids=()=>Object.keys(DATA[suite]);
const row=k=>DATA[suite][k][run];
const currentRun=()=>run?'Run B':'Run A';
function buttons(){
  const cfg=suites[suite],keys=ids();
  $$('[data-suite]').forEach(b=>pressed(b,b.dataset.suite===suite));
  $$('[data-run]').forEach(b=>pressed(b,+b.dataset.run===run));
  const count=keys.filter(k=>DATA[suite][k].every(leads)).length;
  $('#number').innerHTML=count+'<span> / '+keys.length+'</span>';
  $('#what').textContent=suite==='full'?'Lowest median in both runs':'Strict wins in both runs';
  $('#max').textContent=digits(keys.length);
  $('#plotTitle').textContent='Time gap to the faster rival · %';
  $('#methodText').textContent=cfg.note;
  $('#clock').textContent=cfg.clock+' · '+currentRun()+' · ms';
  $('#all').innerHTML='View all '+keys.length+' results '+icon('out');
  const strip=$('#strip');
  if(strip.dataset.suite!==suite){
    strip.replaceChildren();
    strip.dataset.suite=suite;
    for(const k of keys){
      const b=document.createElement('button');
      b.dataset.key=k;
      b.onclick=()=>select(k);
      b.onpointerenter=()=>readout(k);
      b.onpointerleave=()=>readout(choice);
      b.onkeydown=e=>{
        const i=keys.indexOf(k),jump={Home:0,End:keys.length-1,ArrowRight:(i+1)%keys.length,ArrowLeft:(i+keys.length-1)%keys.length};
        if(!(e.key in jump))return;
        e.preventDefault();
        select(keys[jump[e.key]]);
        strip.children[jump[e.key]].focus();
      };
      strip.append(b);
    }
  }

  [...strip.children].forEach(b=>{
    const k=b.dataset.key,r=row(k),v=gap(r);
    b.classList.toggle('won',leads(r));
    b.style.setProperty('--h',v+'%');
    b.title=title(k)+' · '+time(r.ns[0])+' ms · '+r.vs[0]+' vs Blood, '+r.vs[1]+' vs Rust';
    b.setAttribute('aria-label',b.title);
  });
  select(choice);
}
function readout(k){
  $('#focusName').textContent=digits(ids().indexOf(k)+1)+' / '+title(k)+' · '+gap(row(k)).toFixed(1)+'%';
}
function select(k){
  choice=k;
  const r=row(k),keys=ids();
  const picks=[...suites[suite].picks];
  if(!picks.includes(k))picks[picks.length-1]=k;
  const list=$('#list');
  if(list.dataset.keys!==picks.join('|')){
    list.dataset.keys=picks.join('|');
    list.replaceChildren();
    picks.forEach(id=>{
      const b=document.createElement('button');b.dataset.key=id;b.onclick=()=>select(id);list.append(b);
    });
  }
  [...list.children].forEach(b=>{
    const id=b.dataset.key;
    pressed(b,id===k);
    b.innerHTML=title(id)+(id===k?icon('arrow'):'');
  });
  $$('#strip button').forEach(b=>{
    pressed(b,b.dataset.key===k);
    b.tabIndex=b.dataset.key===k?0:-1;
  });
  readout(k);
  $('#idx').textContent=digits(keys.indexOf(k)+1)+' / '+keys.length;
  const heading=$('#caseName');
  if(heading.textContent!==title(k)){
    heading.textContent=title(k);
    reveal(heading,{duration:310,offset:6});
  }
  const max=Math.max(...r.ns);
  const labels=['Vela','Blood','Rust'];
  if(!$('#bars').children.length)$('#bars').innerHTML=labels.map(l=>'<div class="bar"><strong>'+l+'</strong><i aria-hidden="true"><b></b></i><span></span></div>').join('');
  $$('#bars .bar').forEach((el,i)=>{
    el.querySelector('b').style.width=(100*r.ns[i]/max)+'%';
    el.querySelector('span').textContent=time(r.ns[i])+' ms';
  });
  const high=Math.max(...r.points.flat());
  const samples=$('#observations');
  samples.replaceChildren();
  r.points.forEach((xs,i)=>{
    const line=document.createElement('div');line.className='bar';
    line.innerHTML='<strong>'+labels[i]+'</strong><i></i><span>'+xs.length+' values</span>';
    const track=line.querySelector('i');
    xs.forEach((x,j)=>{
      const dot=document.createElement('em');
      dot.className='dot';dot.style.left=100*x/high+'%';dot.style.top=17+13*(j%6)+'%';
      dot.title=labels[i]+' · '+digits(j+1)+' · '+time(x)+' ms';
      track.append(dot);
    });
    const tick=document.createElement('b');
    tick.style.left=100*r.ns[i]/high+'%';tick.title='Median · '+time(r.ns[i])+' ms';
    track.append(tick);
    line.querySelector('span').textContent=time(r.ns[i])+' ms';
    line.setAttribute('aria-label',labels[i]+' · '+xs.length+' values, median '+time(r.ns[i])+' ms');
    samples.append(line);
  });
  const axis=document.createElement('div');axis.className='axis mono';
  axis.innerHTML='<span>0</span><span>'+r.points[0].length+' samples</span><span>'+time(high)+' ms</span>';
  samples.append(axis);
  $('#finding').innerHTML=r.vs.map((v,i)=>{
    const pct=(r.ns[0]/r.ns[i+1]-1)*100;
    const desc=suite==='full'?(pct===0?'Same median':(Math.abs(pct)<.05?'<0.1':Math.abs(pct).toFixed(1))+'% '+(pct<0?'less':'more')+' time'):
      ({win:'Strict win',loss:'Strict loss',inconclusive:'Inconclusive'})[v];
    return '<span>'+desc+' vs '+labels[i+1]+'</span>';
  }).join('');
}
function showSamples(enabled){
  pressed($('#samples'),enabled);pressed($('#median'),!enabled);
  $('#observations').hidden=!enabled;$('#bars').hidden=enabled;
}
$('#samples').onclick=()=>showSamples(true);
$('#median').onclick=()=>showSamples(false);
$$('[data-suite]').forEach(b=>b.onclick=()=>{suite=b.dataset.suite;choice=suites[suite].picks[0];buttons()});
$$('[data-run]').forEach(b=>b.onclick=()=>{run=+b.dataset.run;buttons()});
buttons();

const modal=$('#modal');
function show(name){
  $('#modalHeading').textContent=name;
  modal.showModal();modal.scrollTop=0;
}
$('#close').onclick=()=>modal.close();
modal.onclick=e=>{if(e.target===modal){
  const b=modal.getBoundingClientRect();
  if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)modal.close();
}};
$('#method').onclick=()=>{
  $('#body').replaceChildren($('#about').content.cloneNode(true));
  show('How we measure');
};
$('#all').onclick=()=>{
  $('#body').innerHTML='<input type="search" placeholder="Find a result…" aria-label="Filter results"><div class="thead"><span>Median · ms</span><span>Vela</span><span>Blood</span><span>Rust</span></div><div class="results"></div>';
  const list=$('.results'),field=$('#body input');
  function filter(){
    list.replaceChildren();
    const query=field.value.trim().toLowerCase();
    for(const k of ids().filter(k=>(title(k)+' '+k).toLowerCase().includes(query))){
      const b=document.createElement('button');
      b.innerHTML='<span>'+title(k)+'</span>'+row(k).ns.map(n=>'<span>'+time(n)+'</span>').join('');
      b.onclick=()=>{select(k);modal.close();$('#caseName').scrollIntoView({block:'center'})};
      pressed(b,k===choice);list.append(b);
    }
    if(!list.children.length)list.innerHTML='<p>No matching results.</p>';
  }
  field.oninput=filter;filter();
  show(suites[suite].label+' · '+currentRun());field.focus();
};
$('#download').onclick=()=>{
  const header='version,revision,suite,clock,run,case,vela_ns,blood_ns,rust_ns,vs_blood,vs_rust';
  const lines=ids().flatMap(k=>DATA[suite][k].map((r,i)=>
    [DATA.version,DATA.revision,suite,suites[suite].clock,i?'B':'A',k,...r.ns,...r.vs].join(',')));
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([[header,...lines].join('\r\n')+'\r\n'],{type:'text/csv'}));
  a.download='vela-'+DATA.version+'-'+suite+'.csv';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),10000);
};
const phases=[
 ['packet · data','Allocate four bytes.','heap(4) reserves four zeroed bytes. The local name data owns this buffer.'],
 ['packet · data','Write the letters.','The four assignments store the byte values for V, e, l and a. Vela checks the index and the byte range.'],
 ['main · bytes','Move the same buffer.','return move data hands ownership to the caller. The name changes to bytes. The four bytes stay in place.'],
 ['main · bytes','Read the length.','bytes.len is 4. The program prints 4 and releases the buffer when main returns.']
];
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
reserve($('.caption'),phases.map(([,title,description])=>[title,description]));
function phase(i){
  if($('#model').dataset.mode===String(i))return;
  $$('[data-step]').forEach(b=>pressed(b,+b.dataset.step===i));
  const [owner,title,description]=phases[i];
  $('#model').dataset.mode=i;
  $('#owner').textContent=owner;
  $('#stepName').textContent=title;
  $('#stepText').textContent=description;
  reveal($('#stepName'),{duration:280,offset:5});
  reveal($('#stepText'),{duration:320,offset:5,delay:35});
  $$('.cell').forEach((el,j)=>{
    el.querySelector('strong').textContent=i?'Vela'[j]:'0';
    el.querySelector('small').textContent=i?'Vela'.charCodeAt(j):'00';
  });
}
$('.cells').innerHTML=[0,1,2,3].map(n=>'<div class="cell" style="--n:'+n+'"><span><strong></strong></span><small></small></div>').join('');
$$('[data-step]').forEach(b=>b.onclick=()=>phase(+b.dataset.step));
phase(2);
$$('[data-copy]').forEach(b=>b.onclick=async()=>{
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
const groups=[
 ['Parse','driver scanner literals tree types declarations syntax names'],
 ['Check','exprtypes typecheck callcheck callbackcheck buffercheck views numbers layout'],
 ['Lower','result_lower control flow ownership position quote text_slots'],
 ['Optimize','peepholes branches integers inline memory_loops affine schedule'],
 ['Emit','liveness alu floating arithmetic conditions memory immediates registers frames data']
];
reserve($('.moduleInfo'),Object.entries(DATA.modules).map(([id,text])=>[id+'.vel',text]));
function inspect(id){
  if($('#moduleName').textContent===id+'.vel')return;
  $('#moduleName').textContent=id+'.vel';
  $('#moduleText').textContent=DATA.modules[id];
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
    el.lastChild.append(b);
  }
  $('#map').append(el);
}
inspect('affine');

const installButtons = $$('[data-install]');
const instructions = $('#commands');
const stable = instructions.textContent;
const preview = stable.replace('git clone ', 'git clone --branch dev/0.8 ');
for (const button of installButtons) {
  button.onclick = () => {
    const dev = button.dataset.install === 'preview';
    installButtons.forEach(b => pressed(b, button === b));
    instructions.textContent = dev ? preview : stable;
    const guide = $('#setup');
    guide.href = 'https://github.com/xcrap/vela/blob/' + (dev ? 'dev/0.8' : 'main') + '/README.md#run-a-project';
    $('#platforms').textContent = dev ? 'Apple Silicon, Linux ARM64 and Linux x86-64' : 'Apple Silicon and Linux ARM64';
  };
}
