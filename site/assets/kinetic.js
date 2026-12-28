/* Vela · light study. The logo is cut through every plate, including the bevels. */
(()=>{
 const orangeOpening=document.body.classList.contains('orange-opening');
 const surface=document.querySelector('.sculpt'),canvas=surface.querySelector('canvas'),splay=document.getElementById('splay');
 const pref=matchMedia('(prefers-reduced-motion: reduce)'),gl=canvas.getContext('webgl2',{alpha:true,antialias:true,premultipliedAlpha:true,powerPreference:'low-power'});
 if(!gl){surface.classList.add('still');return}
 const vertex=`#version 300 es
 precision highp float;
 layout(location=0) in vec3 position;
 layout(location=1) in vec3 normal;
 uniform vec4 pose;
 uniform vec4 motion;
 uniform float slices;
 out vec3 vNorm;
 out vec3 vPt;
 out vec3 vLocal;
 out float depth;
 out float zN;
 mat2 turn(float t){float c=cos(t),s=sin(t);return mat2(c,s,-s,c);}
 void main(){
   float f=float(gl_InstanceID)/(slices-1.);
   float d=f-.5;
   vec3 p=position/80.;
   vec3 n=normal;
   vLocal=p;
   zN=n.z;
   float t=motion.x;
   float a=pose.x;
   float b=pose.y;
   float bend=pose.z;
   float wing=pose.w;
   float twist=d*bend+.036*sin(t+f*3.4);
   float scallop=1.-.03*cos(6.283*f);
   p.xy*=scallop;
   float tip=smoothstep(0.,245.,p.y);
   p.x+=tip*tip*(sin(2.4*t+f*2.)*12.+cos(t*3.65+f*2.)*4.);
   p.y+=tip*tip*(sin(t*3.14+f)*7.);
   p.xy=turn(twist)*p.xy;n.xy=turn(twist)*n.xy;
   p.z+=d*wing;
   p.xz=turn(a)*p.xz;n.xz=turn(a)*n.xz;
   p.yz=turn(b)*p.yz;n.yz=turn(b)*n.yz;
   p.xy=turn(motion.y)*p.xy;n.xy=turn(motion.y)*n.xy;
   vPt=p;vNorm=n;depth=f;
   float w=1.-p.z/2250.;
   gl_Position=vec4((p.xy+vec2(motion.w,-2.))*motion.z/343.,-p.z/950.,w);
 }`;
 const frag=`#version 300 es
 precision highp float;
 in vec3 vNorm;
 in vec3 vPt;
 in vec3 vLocal;
 in float depth;
 in float zN;
 uniform float ink;
 out vec4 color;
 float sat(float a){return clamp(a,0.,1.);}
 void main(){
   vec3 N=normalize(vNorm),V=normalize(vec3(0.,0.,2250.)-vPt);
   float top=sat(vPt.y/480.+.52);
   float outmost=step(.999,depth);
   float face=smoothstep(.94,.997,abs(zN));
   float rim=1.-sat(dot(V,N));
   float light=sat(dot(N,normalize(vec3(-.72,.88,.25)))*.5+.5);
   vec3 R=reflect(-V,N);
   float edgeDistance=smoothstep(80.,160.,length(vLocal.xy*vec2(1.,.82)));
   float ao=sat(.06+top*.62+edgeDistance*.31);
   vec3 inner=mix(vec3(.33,.020,.003),vec3(.99,.33,.13),ao);
   inner=mix(inner,vec3(1.,.90,.81),.69*smoothstep(.55,1.,ao));
   float x=vPt.x*.002+.5;
   vec3 front=mix(vec3(.96,.75,.66),vec3(1.,.993,.98),smoothstep(.0,.88,top*.63+.04+x*.60));
   float bounce=smoothstep(.2,.8,sin(vPt.x*.012+vPt.y*.009+R.x*2.9));
   front+=.053*bounce;
   front=mix(front,vec3(1.,.78,.65),.23*smoothstep(.2,.94,x)*(1.-top));
   vec3 base=mix(inner,front,outmost);
   vec3 edge=mix(vec3(.40,.017,.002),vec3(.96,.35,.13),smoothstep(.035,.40,light));
   edge=mix(edge,vec3(1.,.985,.962),smoothstep(.30,.72,light));
   edge=mix(edge,vec3(.33,.035,.01),.65*smoothstep(.73,1.,R.y)*smoothstep(.0,.6,-N.x));
   vec3 c=mix(edge,base,face);
   float spec=pow(sat(dot(normalize(vec3(.55,.9,.42)),R)),12.);
   c+=vec3(.12,.22,.21)*spec;
   c+=vec3(.22,.62,.65)*pow(sat(dot(normalize(vec3(-.9,.05,.1)),R)),13.);
   c=mix(c,vec3(1.,.94,.86),.70*pow(rim,2.8));
   float silk=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
   c+=.014*(silk-.5);
   vec3 lacquer=mix(vec3(.58,.066,.015),vec3(1.,.32,.018),smoothstep(.0,1.10,c.r*.28+c.g*.72));
   lacquer+=vec3(.055,.27,.15)*spec;
   c=mix(c,lacquer,ink*mix(.56,1.,outmost*face));
   color=vec4(c,1.);
 }`;
 const shader=(type,code)=>{
   const m=gl.createShader(type);
   gl.shaderSource(m,code);gl.compileShader(m);
   if(!gl.getShaderParameter(m,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(m));
   return m;
 };
 const program=gl.createProgram();
 gl.attachShader(program,shader(gl.VERTEX_SHADER,vertex));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,frag));
 gl.linkProgram(program);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.useProgram(program);
 gl.enable(gl.DEPTH_TEST);gl.enable(gl.CULL_FACE);
 const upload=(target,str)=>{
   const data=Uint8Array.from(atob(str),c=>c.charCodeAt(0));
   gl.bindBuffer(target,gl.createBuffer());gl.bufferData(target,data,gl.STATIC_DRAW);return data.byteLength;
 };
 [VELA_CAST.p,VELA_CAST.n].forEach((data,k)=>{
   upload(gl.ARRAY_BUFFER,data);gl.enableVertexAttribArray(k);
   gl.vertexAttribPointer(k,3,k===0?gl.SHORT:gl.BYTE,k===1,0,0);
 });
 const count=upload(gl.ELEMENT_ARRAY_BUFFER,VELA_CAST.t)/2;
 const uniform=k=>gl.getUniformLocation(program,k),P=uniform('pose'),M=uniform('motion'),S=uniform('slices'),I=uniform('ink');
 function render(t,yaw,pitch,bend,wing,roll,scale,dx,slices=27){
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.uniform1f(S,slices);
   gl.uniform4f(P,yaw,pitch,bend,wing);gl.uniform4f(M,t,roll,scale,dx);
   gl.drawElementsInstanced(gl.TRIANGLES,count,gl.UNSIGNED_SHORT,0,slices);
 }
 let visible=true, frame=0, width=0, time=0, last=performance.now(), prev=last;
 let posX=0,posY=0,tx=0,ty=0,spread=0,wide=0,scroll=0,targetScroll=0,offset=0,rot=0,drag=null;
 const clamp=x=>Math.max(0,Math.min(1,x)), pi=Math.PI;
 const mobile=matchMedia('(max-width:760px)');
 const fine=matchMedia('(pointer:fine) and (hover:hover)');
 const ease=v=>v*v*(3-2*v);
 const floor=surface.querySelector('.floor');
 const limit=x=>Math.min(1,Math.max(-1,x));
 const calm=()=>pref.matches;
 function paint(){
  const s=ease(scroll),t=time;
  const intro=calm()?1:ease(clamp(t/1.2));
  const breath=.7*Math.sin(t*.64)+.3*Math.sin(t*.97);
  const x=-.693+.092*breath+posX*.25+s*.74+rot-1.11*(1-intro);
  const y=.32+.079*Math.cos(t*.56)+posY*.20-.39*s;
  const turn=.72+.27*Math.sin(t*.67)+.065*posY+wide*.7+s*1.72+(1-intro)*.81;
  const expanded=318+8*Math.cos(t*.8)+wide*165+s*98+(1-intro)*50;
  const size=1.054-.175*wide-.137*s-.07*(1-intro)-.025*Math.cos(t*.69);
  gl.uniform1f(I,orangeOpening?0:ease(clamp((scroll-.32)/.50)));render(t,x,y,turn,expanded,-.175-.09*Math.sin(t*.65)-.03*posX-.12*s,size,0,27);
  floor.style.opacity=String(.72+.13*breath-.25*wide);
  floor.style.transform='translateX('+(posX*4)+'%) scaleX('+(1+.08*breath+wide*.18)+')';
 }
 function resize(){
  const s=Math.min(1540,Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2)));
  if(!s||s===width)return;
  width=s;canvas.width=s;canvas.height=s;gl.viewport(0,0,s,s);
  paint();
 }
 function tick(now){
   frame=0;
   if(!visible||document.hidden||calm())return;
   if(now-last>15){
     const dt=Math.max(.001,Math.min(.075,(now-prev)/1000));
     last=now;prev=now;time+=dt;
     const a=1-Math.exp(-dt*7),smooth=1-Math.exp(-dt*12);
     posX+=(tx-posX)*a;posY+=(ty-posY)*a;
     rot+=(offset-rot)*(drag?smooth:a);
     wide+=(spread-wide)*a;scroll+=(targetScroll-scroll)*smooth;
     paint();
   }
   wake();
 }
 function wake(){if(visible&&!frame&&!document.hidden&&!calm())frame=requestAnimationFrame(tick)}
 function input(){
   if(calm()){rot=offset;wide=spread;posX=0;posY=0;scroll=0;paint()}
   else wake();
   canvas.setAttribute('aria-valuenow',Math.round(offset/pi*180));
 }
 function changeSpread(){
  spread=1-spread;
  splay.setAttribute('aria-pressed',String(!!spread));
  splay.title=spread?'Bring layers together':'Spread the layers';
  splay.setAttribute('aria-label',splay.title);
  input();
 }
 splay.onclick=changeSpread;
 canvas.onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight','Home','End',' ','Enter'].includes(e.key))return;
  e.preventDefault();
  if(e.key===' '||e.key==='Enter'){changeSpread();return}
  offset=e.key==='Home'?0:e.key==='End'?pi:limit(offset/pi+(e.key==='ArrowLeft'?-.075:.075))*pi;
  input();
 };
 canvas.onpointerdown=e=>{
  if(e.button!==0)return;
  canvas.setPointerCapture(e.pointerId);
  drag={x:e.clientX,y:e.clientY,start:offset};
 };
 canvas.onpointermove=e=>{
   if(drag){
     offset=limit(drag.start/pi+1.93*(e.clientX-drag.x)/canvas.clientWidth)*pi;
     input();
   }else if(fine.matches&&e.pointerType==='mouse'){
     const r=canvas.getBoundingClientRect();
     tx=limit((e.clientX-r.left)/r.width*2-1);ty=limit((e.clientY-r.top)/r.height*2-1);
   }
 };
 canvas.onpointerup=e=>{
   if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)changeSpread();
   drag=null;
 };
 canvas.onlostpointercapture=()=>drag=null;
 canvas.onpointerleave=()=>{tx=ty=0};
 canvas.addEventListener('webglcontextlost',()=>{visible=false;surface.classList.add('still')});
 const view=new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;wake()});
 view.observe(canvas);
 const onScroll=()=>{targetScroll=clamp(window.scrollY/(innerHeight*.83))};
 new ResizeObserver(resize).observe(surface);
 addEventListener('scroll',onScroll,{passive:true});
 addEventListener('resize',()=>{onScroll();resize()});
 pref.addEventListener('change',()=>{if(pref.matches)time=1.33;input()});
 document.addEventListener('visibilitychange',wake);
 if(calm())time=1.33;
 onScroll();resize();surface.classList.add('lit');wake();
})();
