(() => {
  const get = selector => document.querySelector(selector)
  const menu = get('.navbutton')
  const nav = get('#nav')
  function openMenu(open) {
    menu.setAttribute('aria-expanded', open)
    nav.classList.toggle('open',open)
    if(open)nav.querySelector('a').focus({preventScroll:true})
  }
  menu.addEventListener('click',()=>openMenu(!nav.classList.contains('open')))
  document.addEventListener('click',event=>{if(!menu.contains(event.target))openMenu(false)})
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape' && nav.classList.contains('open')){openMenu(false);menu.focus()}
  })
  document.addEventListener('focusin',event=>{
    if (!get('header').contains(event.target)) openMenu(false)
  })
  const header = get('header')
  const root = document.documentElement
  const theme = get('meta[name=theme-color]')
  const footer = get('footer')
  const showBar = () => {
    header.classList.toggle('offtop',window.scrollY>1)
    const atEnd = window.scrollY + window.innerHeight >= root.scrollHeight - footer.offsetHeight / 2
    if (atEnd !== root.classList.contains('at-end')) {
      root.classList.toggle('at-end',atEnd)
      theme.content = getComputedStyle(root).getPropertyValue(atEnd?'--closing':'--accent').trim()
    }
  }
  if ('ResizeObserver' in window) {
    new ResizeObserver(() => {
      footer.style.setProperty('--depth',footer.offsetHeight+'px')
      showBar()
    }).observe(footer)
  }
  showBar()
  addEventListener('scroll',showBar,{passive:true})
  addEventListener('resize',showBar)
  const diagram = document.querySelectorAll('.node')
  const compact = matchMedia('(max-width:800px),(max-aspect-ratio:4/5)')
  function tabs(selector,items,stacked,onChange) {
    const group = get(selector)
    const buttons = Array.from(group.querySelectorAll('button'))
    const panels = Array.from(document.querySelectorAll(items))
    group.setAttribute('role','tablist')
    function orient() {
      group.setAttribute('aria-orientation', stacked && !compact.matches ? 'vertical' : 'horizontal')
    }
    orient()
    if (stacked) compact.addEventListener('change',orient)
    const select = i=>{
      panels.forEach((panel,index)=>{
        const current = i === index
        panel.hidden = !current
        buttons[index].tabIndex = current ? 0 : -1
        buttons[index].setAttribute('aria-selected',current)
      })
      onChange?.(i)
    }
    buttons.forEach((btn,i)=>{
      const panel = panels[i]
      btn.id=panel.id+'-tab'
      btn.setAttribute('role','tab')
      btn.setAttribute('aria-controls',panel.id)
      panel.setAttribute('role','tabpanel')
      panel.setAttribute('aria-labelledby',btn.id)
      panel.tabIndex=0
      btn.onclick=()=>select(i)
      btn.onkeydown=event=>{
        let next
        const vertical = group.getAttribute('aria-orientation') === 'vertical'
        const backward=vertical?'ArrowUp':'ArrowLeft'
        const forward=vertical?'ArrowDown':'ArrowRight'
        if(event.key===backward)next=(i+buttons.length-1)%buttons.length
        else if(event.key===forward)next=(i+1)%buttons.length
        else if(event.key==='Home')next=0
        else if(event.key==='End')next=buttons.length-1
        else return
        event.preventDefault()
        select(next)
        buttons[next].focus()
      }
    })
    select(0)
  }
  tabs('.steps','.stage-detail',true,index=>{
    diagram.forEach((node,i)=>node.classList.toggle('active',i===index))
    get('.wire').style.strokeDashoffset=3-index
  })
  tabs('.tabs','.install',false)
  const pool = get('.pool')
  const trigger = get('#fail')
  const worker = get('.process:nth-child(2) small')
  const stages = [
    ['crashed','Failed','500 · Internal Server Error','Worker 02 exits','The supervisor discards the incomplete response. The other three workers remain available.'],
    ['replacing','Starting','GET /notes/1','A new process starts','The supervisor replaces the failed worker. It never retries the request, because a write may already have succeeded.'],
    ['','Ready','200 · OK','A new request succeeds','All four workers are available again. If a stream had already started, the client would see an incomplete response.']
  ]
  function update([state,status,code,title,description]){
    pool.className='pool '+state
    worker.textContent=status
    get('.explain span').textContent=code
    get('.explain h3').textContent=title
    get('.explain p').textContent=description
  }
  trigger.onclick=()=>{
    if(trigger.getAttribute('aria-disabled')==='true')return
    trigger.setAttribute('aria-disabled','true')
    update(stages[0])
    setTimeout(()=>update(stages[1]),2300)
    setTimeout(()=>{update(stages[2]);trigger.removeAttribute('aria-disabled')},5150)
  }
  for(const button of document.querySelectorAll('.copy')){
    let timer
    button.onclick=async()=>{
      const code=button.closest('.terminal').querySelector('code')
      try{
        await navigator.clipboard.writeText(code.textContent)
        button.textContent='Copied'
      }catch{
        const selection=getSelection()
        selection.selectAllChildren(code)
        button.textContent='Text selected'
      }
      clearTimeout(timer)
      timer=setTimeout(()=>button.textContent='Copy',2000)
    }
  }
  document.querySelectorAll('.meter i').forEach((line,i)=>line.style.setProperty('--delay',(-.41*i%2)+'s'))
  if('IntersectionObserver' in window){
    const observer = new IntersectionObserver(entries=>{
      for(const entry of entries){
        if(!entry.isIntersecting)continue
        entry.target.classList.add('seen')
        observer.unobserve(entry.target)
      }
    },{rootMargin:'0px 0px 50px'})
    document.querySelectorAll('.section').forEach(el=>observer.observe(el))
    document.documentElement.classList.add('js')
  }
})()
