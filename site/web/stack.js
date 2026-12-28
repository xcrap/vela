// Orthographic model. The same two rotating axes project every plate,
// connector, vent and the recess made from the site's flame outline.
(() => {
  const canvas = document.querySelector('#server')
  const ctx = canvas.getContext('2d')
  if (!ctx || !window.Path2D || !ctx.roundRect) return
  const spread = document.querySelector('#layers')
  const pause = document.querySelector('#pause')
  const flame = new Path2D(document.querySelector('.fallback path').getAttribute('d'))
  const media = matchMedia('(prefers-reduced-motion: reduce)')
  let angle = .62, target = angle, openness = 0, expanded = false
  let paused = media.matches, visible = true, frame = 0, tick = 0, time = 0, drag = null
  let cos, sin, tilt, float, phase
  const size = 660, half = 182
  const gradient = (x1,y1,x2,y2,stops) => {
    const color = ctx.createLinearGradient(x1,y1,x2,y2)
    for (const [stop, value] of stops) color.addColorStop(stop, value)
    return color
  }
  function world(y) {
    ctx.setTransform(canvas.width/size,0,0,canvas.height/size,0,0)
    ctx.translate(size/2, y)
  }
  function plane(y) {
    world(y)
    ctx.transform(cos, sin*tilt, -sin, cos*tilt, 0, 0)
  }
  function face(y, inset, radius, fill) {
    const side = half-inset
    plane(y)
    ctx.fillStyle = fill
    ctx.beginPath()
    ctx.roundRect(-side,-side,2*side,2*side,radius)
    ctx.fill()
  }
  // Center of the nearest vertical corner, with symmetry every quarter turn.
  function wall(y, height, inset, radius, colors) {
    const a = Math.abs(cos), b = Math.abs(sin)
    const w = (half-inset-radius)*(a+b)+radius
    const front = (half-inset-radius)*(a-b)*Math.sign(cos*sin)
    const t = (front+w)/(2*w)
    const r = radius/(2*w)
    const coat = gradient(-w,0,w,0,[
      [0,colors[0]],[.05,colors[1]],[Math.max(.06,t-r),colors[2]],
      [t,colors[3]],[Math.min(.94,t+r),colors[4]],[.95,colors[5]],[1,colors[6]]
    ])
    // The projected silhouette is a rounded diamond swept vertically.
    // Paint a single contour from the four tangent points and their arcs.
    const corners = []
    for(const x of [-1,1]) for(const z of [-1,1]){
      const k = half-inset-radius
      corners.push([(cos*x-sin*z)*k,(sin*x+cos*z)*k])
    }
    const edges = Array.from({length:129},(_,i)=>{
      const u = i*Math.PI/128
      const x = Math.cos(u), z = Math.sin(u)
      let best = corners[0]
      for(const p of corners) if(p[0]*x+p[1]*z>best[0]*x+best[1]*z) best=p
      return [best[0]+radius*x,(best[1]+radius*z)*tilt]
    })
    world(y)
    ctx.beginPath()
    for(const [x,z] of edges) ctx.lineTo(x,z+height)
    for(const [x,z] of edges.reverse()) ctx.lineTo(x,z-1)
    ctx.closePath()
    ctx.fillStyle = coat
    ctx.fill()
  }
  const porcelain = ['#fff0dd','#ffdac0','#ffbe98','#ff955f','#e56f3e','#ff9761','#ffdac2']
  const edge = ['#fff9ee','#ffe4cd','#ffcca7','#ffb18e','#ff8b57','#fda06f','#ffe1c1']
  const rim = ['#df5f28','#ff9c6a','#e06c3d','#d95121','#b74115','#ed6731','#fa8956']
  const core = ['#fa743a','#e9501f','#bb4018','#9d2a09','#6c200a','#a52e0f','#d8460e']
  function badge(y) {
    const transform = height => {
      plane(height)
      ctx.scale(.49,.49)
      ctx.translate(-480,-411)
    }
    transform(y)
    ctx.save()
    ctx.translate(0,4)
    ctx.fillStyle='#fffbf2'
    ctx.fill(flame,'evenodd')
    ctx.restore()
    ctx.fillStyle='#d85a25'
    ctx.fill(flame,'evenodd')
    ctx.save()
    ctx.clip(flame,'evenodd')
    transform(y+1)
    ctx.fillStyle=gradient(280,300,620,470,[[0,'#e96e35'],[.47,'#ffa675'],[.65,'#bf410c'],[1,'#ffb68f']])
    ctx.fill(flame,'evenodd')
    transform(y+8)
    ctx.fillStyle=gradient(340,195,610,585,[[0,'#ff581d'],[.6,'#ff6829'],[1,'#ff8141']])
    ctx.fill(flame,'evenodd')
    ctx.restore()
  }
  function details(y,index) {
    // Surface coordinates for the four edges, culling the far two.
    for(let i=0;i<4;i++){
      const a = phase+i*Math.PI/2, x=Math.cos(a), z=Math.sin(a)
      if(x<.06) continue
      world(y)
      ctx.transform(x,z*tilt,0,1,-z*half,x*half*tilt)
      if(i%2 === 0) {
        for(let j=0;j<3;j++){
          ctx.beginPath()
          ctx.arc(104+j*14,12,3.8,0,Math.PI*2)
          ctx.fillStyle='#b64114'
          ctx.fill()
          ctx.beginPath()
          ctx.arc(104+j*14,12.4,2.7,0,Math.PI*2)
          ctx.fillStyle=j===0||Math.sin(time*1.6+index*2+j*3)>.32?'#fffde8':'#ff793b'
          ctx.fill()
        }
        ctx.fillStyle='#b3491b'
        ctx.font='12px Plex,monospace'
        ctx.fillText('0'+(index+1),-136,16.3)
      } else {
        for(let j=0;j<34;j++){
          ctx.fillStyle=j%3===0?'#ab360d':'#cc4e1f'
          ctx.beginPath()
          ctx.roundRect(-126+5.25*j,7,2.75,10,1.37)
          ctx.fill()
        }
      }
    }
  }
  function plate(y,i) {
    const shine = gradient(-150,-195,100,182,[[0,'#ffd9b6'],[.28,'#fff6e8'],[.62,'#fffdf7'],[1,'#ffead9']])
    wall(y+19,6,2,38,rim)
    wall(y+2,21,0,40,porcelain)
    wall(y,3.2,0,40,edge)
    face(y,0,40,'#fff8e9')
    face(y,2.1,38,shine)
    if(i===0) badge(y)
    else {
      const shadow=gradient(-155,-150,114,186,[[0,'#c74310'],[.75,'#fe9557'],[1,'#fff3d9']])
      ctx.globalAlpha=.78-openness*.44
      face(y,2,38,shadow)
      ctx.globalAlpha=1
    }
    details(y,i)
  }
  function draw(){
    const t = time
    float = 6*Math.sin(t*1.1)
    phase=angle+.061*Math.sin(t*.57)
    cos=Math.cos(phase)
    sin=Math.sin(phase)
    tilt=.55+.023*Math.sin(t*.8)-.052*openness
    ctx.resetTransform()
    ctx.clearRect(0,0,canvas.width,canvas.height)
    world(566)
    ctx.scale(1,.17)
    const shade=ctx.createRadialGradient(0,0,5,0,0,225)
    shade.addColorStop(0,'#a1240a8c')
    shade.addColorStop(.59,'#b2330a45')
    shade.addColorStop(1,'#b5360700')
    ctx.fillStyle=shade
    ctx.fillRect(-226,-226,452,452)
    const gap=51+32*openness
    for(let i=3;i>=0;i--){
      const y=303+float+(i-1.5)*gap + (3-i)*Math.sin(t*1.4)*1.4
      if(i<3) {
        const d=gap-20
        wall(y+18,d,27,31,core)
        for(let n=0;n<3;n++) {
          const top=y+20+(d-6)*(1-n/3)
          wall(top,3,14,34,rim)
          face(top,14,34,'#ffd2b5')
        }
      }
      plate(y,i)
    }
  }
  function run(now){
    frame=0
    const dt=Math.max(0,Math.min(.04,(now-tick)/1000))
    tick=now
    if(!paused&&!drag) time+=dt
    const e=media.matches?1:1-Math.exp(-dt*11)
    angle += (target-angle)*e
    openness += (Number(expanded)-openness)*e
    draw()
    if(!paused||Math.abs(target-angle)>.0005||Math.abs(Number(expanded)-openness)>.0005) wake()
  }
  function wake(){
    if(!frame&&visible&&!document.hidden) frame=requestAnimationFrame(run)
  }
  function rotate(value) {
    target=value
    const degrees=Math.round((target-.62)*180/Math.PI)
    const wrapped = ((degrees+180)%360+360)%360-180
    canvas.setAttribute('aria-valuenow', wrapped === -180 && degrees > 0 ? 180 : wrapped)
    wake()
  }
  function resize(){
    const n=Math.ceil(canvas.getBoundingClientRect().width*Math.min(devicePixelRatio||1,2))
    if(n&&canvas.width!==n) canvas.width=canvas.height=n
    wake()
  }
  function update(){
    pause.setAttribute('aria-label',paused?'Resume motion':'Pause motion')
    pause.title=pause.getAttribute('aria-label')
    pause.classList.toggle('paused',paused)
    document.body.classList.toggle('still',paused)
    wake()
  }
  pause.onclick=()=>{paused=!paused;update()}
  spread.onclick=()=>{
    expanded=!expanded
    spread.setAttribute('aria-pressed',expanded)
    spread.title=expanded?'Close the layers':'Spread the layers'
    wake()
  }
  canvas.addEventListener('keydown',e=>{
    if(!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp','Home','End'].includes(e.key))return
    e.preventDefault()
    if(e.key==='Home'||e.key==='End')rotate(.62+(e.key==='Home'?-Math.PI:Math.PI))
    else rotate(target+(['ArrowLeft','ArrowDown'].includes(e.key)?-1:1)*Math.PI/12)
  })
  canvas.addEventListener('pointerdown',e=>{
    if(!e.isPrimary||e.button!==0)return
    drag={x:e.clientX,angle:target}
    canvas.setPointerCapture(e.pointerId)
  })
  canvas.addEventListener('pointermove',e=>{if(drag&&e.isPrimary)rotate(drag.angle+(e.clientX-drag.x)*.012)})
  canvas.addEventListener('lostpointercapture',()=>{drag=null;wake()})
  media.addEventListener('change',()=>{paused=media.matches;update()})
  new ResizeObserver(resize).observe(canvas)
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;wake()}).observe(canvas)
  document.addEventListener('visibilitychange',wake)
  resize()
  draw()
  canvas.parentElement.parentElement.classList.add('mounted')
  update()
})()
