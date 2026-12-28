(() => {
  const find = s => document.querySelector(s);
  const menu = find('.menu');
  const nav = find('#nav');
  const close = () => menu.setAttribute('aria-expanded','false');
  menu.addEventListener('click', () => {
    menu.setAttribute('aria-expanded',menu.getAttribute('aria-expanded') !== 'true');
  });
  document.addEventListener('keydown',e => {
    if(e.key==='Escape' && menu.getAttribute('aria-expanded')==='true'){
      close();
      menu.focus();
    }
  });
  document.addEventListener('click',e => { if (!menu.contains(e.target)) close() });
  document.addEventListener('focusin',e => { if (!menu.contains(e.target) && !nav.contains(e.target)) close() });

  const replies = JSON.parse(find('#captures').textContent);
  const methods = find('#method'), wire=find('.wire');
  const protocols = [...document.querySelectorAll('[data-protocol]')];
  let version = '1.1';
  function reply(){
    const [code,fields,body] = replies[version+' '+methods.value];
    for(const button of protocols)button.setAttribute('aria-pressed',button.dataset.protocol===version);
    find('#transport').textContent = version==='3'?'QUIC + TLS 1.3':'TCP + TLS';
    find('.status span').textContent='HTTP/'+version;
    find('.status strong').textContent=code+' '+({200:'OK',404:'Not Found',405:'Method Not Allowed'})[code];
    find('#fields').textContent=fields.join('\n');
    find('#payload').textContent=body.trimEnd() || (methods.value==='HEAD /'?'HEAD returns headers only.':'This response has an empty body.');
    find('#payload').classList.toggle('empty',!body);
    wire.classList.remove('running');
    requestAnimationFrame(()=>requestAnimationFrame(()=>wire.classList.add('running')));
  }
  methods.addEventListener('change',reply);
  protocols.forEach(button=>button.addEventListener('click',()=>{ version=button.dataset.protocol; reply() }));
  new IntersectionObserver(([entry],observer)=>{
    if(entry.isIntersecting){reply();observer.disconnect()}
  },{threshold:.35}).observe(wire);

  const samples = [...document.querySelectorAll('.example')];
  const choices = [...document.querySelectorAll('[data-choice]')];
  const section = find('#examples');
  function choose(id){
    const active=samples.find(example=>example.id===id);
    if(!active)return false;
    samples.forEach(example=>example.hidden=example!==active);
    for(const choice of choices){
      if(choice.dataset.choice===id)choice.setAttribute('aria-current','true');
      else choice.removeAttribute('aria-current');
    }
    return true;
  }
  section.classList.add('enhanced');
  const readHash=()=>{if(choose(location.hash.slice(1)))section.scrollIntoView({behavior:'instant'})};
  choose('client');
  readHash();
  window.addEventListener('hashchange',readHash);
  choices.forEach(link=>link.addEventListener('click',e=>{
    if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
    e.preventDefault();
    choose(link.dataset.choice);
    history.replaceState(null,'',link.hash);
  }));

  const notice = find('#notice');
  let timer;
  document.querySelectorAll('.copy').forEach(button=>button.addEventListener('click',async ()=>{
    const text=button.closest('.editor,.import').querySelector('code');
    try{
      await navigator.clipboard.writeText(text.textContent);
      notice.textContent=button.getAttribute('aria-label').slice(5)+' copied';
    }catch{
      const range=document.createRange(),selection=getSelection();
      range.selectNodeContents(text);
      selection.removeAllRanges();
      selection.addRange(range);
      notice.textContent='Text selected. Use your copy command.';
    }
    clearTimeout(timer);
    timer=setTimeout(()=>notice.textContent='',1800);
  }));
})();
