// A globe of curved ceramic plates. Two arrows share a plane around it.
// Build the mesh once. Rotation and lighting run on the GPU.
(() => {
  const box = document.querySelector('.globe');
  const canvas = box.querySelector('canvas');
  const gl = canvas.getContext('webgl2', {alpha:true, antialias:true, powerPreference:'low-power'});
  if (!gl) return;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const toggle = box.querySelector('button');
  const PI = Math.PI, sin = Math.sin, cos = Math.cos;
  const vertices = [], indices = [];
  const sub = (a,b) => a.map((v,i) => v-b[i]);
  const unit = a => { const length = Math.hypot(...a) || 1; return a.map(x => x/length) };
  const cross = ([a,b,c],[x,y,z]) => [b*z-c*y, c*x-a*z, a*y-b*x];
  // Each patch has a parametric position, a surface normal and a material.
  function patch(w,h,point,normal,material) {
    const start = vertices.length/7;
    for(let j=0; j<=h; j++) for(let i=0; i<=w; i++) {
      const u=i/w, v=j/h;
      const p=point(u,v);
      const n=normal ? normal(u,v) : unit(cross(sub(point(u+.0001,v),p),sub(point(u,v+.0001),p)));
      vertices.push(...p,...n,material);
      if (i && j) {
        const a=start+j*(w+1)+i;
        indices.push(a-w-2,a-w-1,a, a-w-2,a,a-1);
      }
    }
  }
  const sphere = (a,b,r=1) => [sin(a)*cos(b)*r,sin(b)*r,cos(a)*cos(b)*r];
  const rows=12, cols=16;
  for(let j=0;j<rows;j++){
    const step=PI/rows, mid=(j+.5)*step-PI/2;
    const count=cols;
    for(let i=0;i<count;i++){
      const delta=2*PI/count, az=delta*i;
      function plate(u,v,r,inset=0){
        const lat=mid+(v-.5)*(step-.023-inset*2);
        const lon=az+(u-.5)*(delta-(.036+inset*2));
        return sphere(lon,lat,r);
      }
      const top=(u,v)=>plate(u,v,1,.005);
      patch(10,6,top,top,0);
      // A rounded lip catches the light on each of the four edges.
      for(const edge of [t=>[t,0],t=>[1,t],t=>[1-t,1],t=>[0,1-t]]) {
        const wall=(t,v)=>plate(...edge(t),.995-.155*v);
        patch(10,1,wall,null,1);
        patch(10,3,(t,v)=>plate(...edge(t),.995+.005*cos(v*PI/2),.005*(1-sin(v*PI/2))),null,0);
      }
    }
  }
  // Opposing arrowheads and tapered trails wrap around the equator.
  for(const start of [0,PI]){
    const band=(a,height,radius)=>[sin(a+start)*radius,height,cos(a+start)*radius];
    function ribbon(from,to,width,steps){
      const shape=(u,v,r)=>band(from+(to-from)*u,(v*2-1)*width(u),r);
      for(const r of [1.32,1.255]) patch(steps,1,(u,v)=>shape(u,v,r),null,2);
      for(const side of [0,1]) patch(steps,1,(u,v)=>shape(u,side,1.255+.065*v),null,3);
      for(const end of [0,1]) patch(1,1,(u,v)=>shape(end,u,1.255+.065*v),null,3);
    }
    ribbon(-2.41,.03,u=>.016+.056*Math.pow(u,.7),100);
    ribbon(.03,.38,u=>.207*(1-u)+.0001,18);
  }
  const shader=(type,source)=>{
    const s=gl.createShader(type);
    gl.shaderSource(s,source);
    gl.compileShader(s);
    if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    return s;
  };
  const program=gl.createProgram();
  gl.attachShader(program,shader(gl.VERTEX_SHADER,`#version 300 es
    precision highp float;
    layout(location=0) in vec3 position;
    layout(location=1) in vec3 normal;
    layout(location=2) in float kind;
    uniform vec3 pose;
    out vec3 N,P;
    out float material,depth;
    mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c);}
    void main(){
      vec3 p=position, n=normal;
      material=kind;
      depth=length(p);
      if(kind<1.5){
        p.xz=rot(pose.x)*p.xz; n.xz=rot(pose.x)*n.xz;
        p.yz=rot(.29+pose.y)*p.yz; n.yz=rot(.29+pose.y)*n.yz;
        p.xy=rot(-.26)*p.xy; n.xy=rot(-.26)*n.xy;
      }else{
        p.xz=rot(pose.z)*p.xz; n.xz=rot(pose.z)*n.xz;
        p.yz=rot(.31+pose.y*.56)*p.yz; n.yz=rot(.31+pose.y*.56)*n.yz;
        p.xy=rot(.45)*p.xy; n.xy=rot(.45)*n.xy;
      }
      P=p;N=n;
      gl_Position=vec4(p.xy*.697,-p.z*.45,1.-p.z*.102);
    }`));
  gl.attachShader(program,shader(gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float;
    in vec3 N,P;
    in float material,depth;
    out vec4 color;
    float sat(float x){return clamp(x,0.,1.);}
    void main(){
      vec3 n=normalize(N), eye=normalize(vec3(0.,0.,9.8)-P);
      if(dot(n,eye)<0.)n=-n;
      vec3 light=normalize(vec3(-.57,.82,.59));
      float diffuse=sat(dot(n,light)*.55+.45);
      vec3 reflected=reflect(-eye,n);
      float rim=1.-sat(dot(n,eye));
      float spec=pow(sat(dot(reflected,normalize(vec3(-.74,.65,.3)))),12.);
      float shine=pow(sat(dot(reflected,normalize(vec3(.82,.6,.3)))),6.);
      float height=sat(P.y*.48+.5);
      vec3 cream=mix(vec3(.88,.345,.098),vec3(1.,.992,.97),smoothstep(-.05,.91,diffuse*.65+height*.48));
      if(material<1.5){
        float ambient=smoothstep(.845,1.,depth);
        if(material>.5){
          vec3 sides=mix(vec3(.40,.062,.015),vec3(.89,.38,.16),diffuse);
          cream=mix(vec3(.36,.032,.008),sides,ambient);
        }else{
          float band=abs(P.y*.90-P.x*.435+P.z*.35);
          float shadow=.48*exp(-band*band*62.)*smoothstep(.45,1.,P.z);
          cream*=1.-shadow*vec3(.39,.55,.69);
        }
        cream=mix(cream,vec3(1.,.91,.76),pow(rim,3.)*.52);
        if(P.z<0.) cream*=vec3(.93,.61,.45);
      }else{
        cream=mix(vec3(1.,.83,.68),vec3(1.,.99,.955),smoothstep(.09,.75,diffuse));
        if(material>2.5)cream=mix(vec3(.55,.105,.03),vec3(.99,.53,.27),diffuse);
        if(P.z<-.3)cream*=vec3(1.,.80,.69);
      }
      cream+=.14*spec+.085*shine;
      float grain=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
      color=vec4(cream+.014*(grain-.5),1.);
    }`));
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)) return;
  gl.useProgram(program);
  gl.enable(gl.DEPTH_TEST);
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(vertices),gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(indices),gl.STATIC_DRAW);
  [3,3,1].forEach((size,i)=>{
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i,size,gl.FLOAT,false,28,[0,12,24][i]);
  });
  const count=indices.length;
  vertices.length=indices.length=0;
  const pose=gl.getUniformLocation(program,'pose');
  let frame=0, last=0, t=0, angle=0, drag, tilt=0;
  let visible=true, playing=!motion.matches;
  function paint() {
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform3f(pose,.1+t*.15+angle,tilt+.046*sin(t*.71),.56+t*.38+angle*.6);
    gl.drawElements(gl.TRIANGLES,count,gl.UNSIGNED_INT,0);
  }
  function resize(){
    const w=Math.min(1536,Math.round(canvas.clientWidth*Math.max(1.65,Math.min(devicePixelRatio,2))));
    if (!w) return;
    canvas.width=canvas.height=w; gl.viewport(0,0,w,w); paint();
  }
  function tick(now){
    frame=0;
    if(!playing || document.hidden || !visible) return;
    if(!drag) t+=Math.min(.045,(now-last)/1000);
    last=now; paint(); schedule();
  }
  function schedule(){
    if(!frame && playing && visible && !document.hidden) frame=requestAnimationFrame(tick);
  }
  function state(){
    toggle.setAttribute('aria-label',playing?'Pause rotation':'Play rotation');
    toggle.title=toggle.getAttribute('aria-label');
    toggle.classList.toggle('paused',!playing);
    schedule();
  }
  toggle.addEventListener('click',()=>{playing=!playing;state()});
  motion.addEventListener('change',()=>{playing=!motion.matches;state()});
  function turn(value){
    angle=value;
    canvas.setAttribute('aria-valuenow',Math.round((angle*180/PI%360+360)%360));
    paint();
  }
  canvas.addEventListener('pointerdown',e=>{
    drag=[e.clientX,e.clientY,angle,tilt];
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove',e=>{
    if(!drag)return;
    tilt=Math.max(-.55,Math.min(.55,drag[3]+(e.clientY-drag[1])*.004));
    turn(drag[2]+(e.clientX-drag[0])*.009);
  });
  canvas.addEventListener('lostpointercapture',()=>{drag=null});
  canvas.addEventListener('keydown',e=>{
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key))return;
    e.preventDefault();
    turn(e.key==='Home'?0:e.key==='End'?2*PI-.01:angle+(/Left|Down/.test(e.key)?-1:1)*PI/12);
  });
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;schedule()}).observe(box);
  new ResizeObserver(resize).observe(canvas);
  document.addEventListener('visibilitychange',schedule);
  canvas.addEventListener('webglcontextlost',()=>{playing=false;box.classList.remove('ready');canvas.tabIndex=-1});
  resize(); state(); box.classList.add('ready'); canvas.tabIndex=0;
})();
