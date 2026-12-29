'use strict';
(()=>{
  const host=$('#changelog');
  const log=$('.journal');
  const search=$('#findNote');
  const areas=$$('[data-filter]');
  const releases=$$('.release');
  const versions=$$('.timeline a');
  const records=$$('.journal article');
  const full=document.body.classList.contains('archive');
  const portable=location.protocol==='file:';
  const names=new Map(records.map(article=>[article,[
    article.closest('.release').querySelector('.releaseHead').textContent,
    article.textContent
  ].join(' ').toLowerCase().replace(/\s+/g,' ')]));
  let active='',area='all';
  if(portable&&!full){
    $$('a[href="changelog/"]').forEach(a=>a.href='#changelog');
    $('.expandHistory').hidden=true;
  }
  function mark(version){
    active=version;
    versions.forEach(a=>{
      if(a.hash==='#'+active)a.setAttribute('aria-current','location');
      else a.removeAttribute('aria-current');
    });
  }
  function target(){
    const node=document.getElementById(location.hash.slice(1));
    return node?.closest('.release');
  }
  function display(preferred,animate=false){
    const query=search.value.trim().toLowerCase();
    const counts=new Map();
    const builds=[];
    let total=0;
    for(const entry of records){
      const matches=names.get(entry).includes(query);
      if(matches)for(const tag of ['all',entry.dataset.area])counts.set(tag,(counts.get(tag)||0)+1);
      entry.hidden=!matches||(area!=='all'&&entry.dataset.area!==area);
      if(!entry.hidden)total++;
    }
    areas.forEach(b=>{
      pressed(b,b.dataset.filter===area);
      b.querySelector('small').textContent=counts.get(b.dataset.filter)||0;
    });
    releases.forEach((build,i)=>{
      const available=!!build.querySelector('article:not([hidden])');
      versions[i].hidden=!available;
      if(available)builds.push(build.id);
    });
    mark(builds.includes(preferred)?preferred:builds[0]);
    for(const build of releases)build.hidden=full?!builds.includes(build.id):build.id!==active;
    $('#found').textContent=total+(total===1?' entry':' entries');
    $('.noNotes').hidden=total!==0;
    if(animate&&active)reveal(document.getElementById(active).querySelector('.releaseHead'),{duration:290,offset:8});
    if(!full&&!portable)$('.expandHistory').href='changelog/'+(active?'#'+active:'');
  }
  function save(hash){
    const url=new URL(location.href);
    if(!portable){
      for(const [key,value] of [['area',area==='all'?'':area],['q',search.value]]){
        if(value)url.searchParams.set(key,value);
        else url.searchParams.delete(key);
      }
    }
    url.hash=hash;
    history.replaceState(null,'',url);
  }
  function change(){
    display('',true);
    save('changelog');
  }
  function restore(){
    const params=new URLSearchParams(location.search);
    const requested=params.get('area');
    area=areas.some(b=>b.dataset.filter===requested)?requested:'all';
    search.value=params.get('q')||'';
    const build=target();
    display(build?.id);
    if(build){
      const el=document.getElementById(location.hash.slice(1));
      if(build.hidden||el.hidden){area='all';search.value='';display(build.id)}
      requestAnimationFrame(()=>el.scrollIntoView({block:'start',behavior:'instant'}));
    }
  }
  areas.forEach(b=>b.onclick=()=>{area=b.dataset.filter;change()});
  search.oninput=change;
  $('.noNotes button').onclick=()=>{area='all';search.value='';change();search.focus()};
  if(!full){
    versions.forEach(a=>a.addEventListener('click',e=>{
      if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
      e.preventDefault();
      display(a.hash.slice(1),true);
      save(a.hash);
    }));
  }else{
    // Native release links scroll the document. Reflect the current one in
    // the pinned index without touching browser history while reading.
    let queued=false;
    const sync=()=>{
      queued=false;
      const visible=releases.filter(r=>!r.hidden);
      const current=visible.filter(r=>r.getBoundingClientRect().top<=innerHeight*.28).pop();
      const last=scrollY+innerHeight>=document.documentElement.scrollHeight-2;
      const next=(last?visible.at(-1):current||visible[0])?.id;
      if(next!==active)mark(next);
    };
    addEventListener('scroll',()=>{if(!queued){queued=true;requestAnimationFrame(sync)}},{passive:true});
  }
  addEventListener('hashchange',restore);
  restore();
  log.classList.add('ready');
})();
