/* Vela studio. The head and torso are separate Blender meshes in a shared
   buffer. Coordinates are in the local frame of the neck or torso joint. */
(()=>{
 const canvas=document.querySelector('#robot');
 if(!canvas)return;
 const media=matchMedia('(prefers-reduced-motion: reduce)');
 const scene=document.querySelector('#agents');
 // Draw the same articulated mesh from the light and the camera.
 const studio=`
 uniform vec2 light;
 vec3 keyDirection(){return normalize(vec3(-.34+.72*light.x,-.94,1.15-.23*light.y));}
 vec3 projectLight(vec3 p){
   vec3 L=keyDirection(),U=normalize(cross(vec3(0,0,1),L)),V=cross(L,U);
   p+=vec3(0,.63,.74);
   return vec3(dot(p,U)/3.45,dot(p,V)/4.,-dot(p,L)/5.);
 }`;
 const vertex=`#version 300 es
 precision highp float;
 layout(location=0) in vec3 p;
 layout(location=1) in vec3 n;
 layout(location=2) in vec3 tags;
 uniform vec4 pose;
 ${studio}
 uniform bool depthOnly;
 out vec3 local,normal,point;
 out float ao;
 flat out int mat;
 mat2 turn(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
 void main(){
   local=p/5600.;
   point=local;
   mat=int(tags.x);
   // The print meshes are projected into the fleece material once at setup.
   if(mat==9){gl_Position=vec4(2.,2.,2.,1.);return;}
   ao=tags.z/255.;
   normal=n;
   if(tags.y==1.){
     point.yz=turn(pose.y)*point.yz;
     normal.yz=turn(pose.y)*normal.yz;
     point.xz=turn(pose.z)*point.xz;
     normal.xz=turn(pose.z)*normal.xz;
     point.xy=turn(pose.x)*point.xy;
     normal.xy=turn(pose.x)*normal.xy;
     point.z+=1.07;
   }
   if(tags.y!=1.&&(mat==0||mat==10||mat==12)){
     float pull=smoothstep(.28,1.58,abs(point.x))*smoothstep(-2.32,-.52,point.z);
     point.z+=pull*(.017+.017*sin(pose.w*1.73+point.x*.18)+.019*light.x*sign(point.x));
     float chest=smoothstep(-3.,-1.6,point.z)*(1.-smoothstep(-.7,.1,point.z));
     point.y-=chest*.023*(1.+sin(pose.w*1.73));
   }
   mat2 body=turn(.068*light.x+.008*sin(pose.w*.86));
   point.xy=body*point.xy;
   normal.xy=body*normal.xy;
   point.z+=.018*sin(pose.w*1.73)*smoothstep(-2.2,-.25,point.z);
   float w=1.+point.y*.006;
   gl_Position=depthOnly?vec4(projectLight(point),1.):vec4(point.x/3.02,(point.z+1.024)/3.775,point.y*.21,w);
 }`;
 const fragment=`#version 300 es
 precision highp float;
 in vec3 local,normal,point;
 in float ao;
 flat in int mat;
 ${studio}
 uniform highp sampler2DShadow shade;
 uniform highp sampler2D prints;
 uniform highp sampler2D yarn;
 uniform vec4 pose;
 out vec4 result;

 float sat(float x){return clamp(x,0.,1.);}
 // Seconds relative to the nearest print change, including the long first hold.
 // The eyes and the light travelling over the shirt follow the same clock.
 vec2 change(){
   float time=mod(pose.w,17.);
   float index=clamp(floor((time-5.8)/3.5+.5),0.,3.);
   return vec2(time-5.8-3.5*index,index);
 }
 // Fold the lettering into a filament and let the next phrase rise out of it.
 // Both halves of the transition share one displaced crease on the actual mesh.
 vec3 printOnCloth(vec3 cloth,float pigment){
   vec2 tick=change();
   vec2 q=local.xz-vec2(.068,-1.603);
   float t=tick.x;
   float x=q.x/1.39;
   float on=1.-smoothstep(.06,.68,abs(t));
   float beat=exp(-19.*t*t);
   float ripple=sin(x*4.3-t*8.)*.047*on;
   float crease=q.y-ripple;
   float delay=.15*x*sign(t)*smoothstep(0.,.21,abs(t));
   float phase=smoothstep(.04,.54,abs(t)-delay);
   float fold=mix(.018,1.,phase);
   float along=q.x*(1.+.045*(1.-phase));
   vec2 sampleAt=vec2(along,crease/fold)/vec2(3.2,.64)+.5;
   vec2 width=vec2(1./3.2,1./.64);
   // Limit filtering across the travelling fold, especially on high-DPI phones.
   vec4 masks=textureGrad(prints,sampleAt,dFdx(local.xz)*width,dFdy(local.xz)*width);
   int id=int(mod(tick.y+step(0.,t),4.));
   float coverage=masks[id]*smoothstep(.025,.16,phase);
   float roll=exp(-52.*crease*crease)*on;
   float filament=exp(-abs(crease)*106.)*beat;
   float flick=exp(-20.*pow(abs(x-4.1*t),2.))*beat;
   float taper=1.-smoothstep(.81,1.04,abs(x));
   vec3 cotton=cloth*(1.+taper*roll*.16);
   vec3 ink=vec3(1.,.992,.98)*pigment;
   vec3 dye=mix(cotton,ink,coverage);
   vec3 light=vec3(1.,.35,.055)*roll*(.33+.54*flick)
             +vec3(1.,.93,.78)*filament*(1.+1.8*flick);
   return dye+taper*light;
 }
 float gloss(vec3 r,vec3 v,float k){return pow(max(0.,dot(r,normalize(v))),k);}
 void main(){
   vec3 N=normalize(normal), V=normalize(vec3(-.043*point.x,-1.,-.043*point.z));
   vec3 L=keyDirection(),B=normalize(vec3(.81,.28,.35));
   vec3 uv=projectLight(point+N*.019)*.5+.5;
   uv.z-=.00065;
   // A disk of overlapping samples softens occlusion across the folded sleeves.
   float visibility=0.;
   vec2 v=vec2(.62,.78);
   float radius=mat==0?.0052:.0025;
   for(int i=0;i<9;i++){
     visibility+=texture(shade,uv+vec3(radius*v*sqrt((float(i)+.5)/9.),0.));
     v=mat2(-.73737,.67549,-.67549,-.73737)*v;
   }
   visibility=.14+.86*visibility/9.;
   float sun=sat(.10+.9*dot(N,L)),sky=.5+.5*N.z,edge=sat(dot(N,B));
   float rim=pow(1.-sat(dot(N,V)),3.);
   vec3 r=reflect(-V,N);
   vec3 bounce=vec3(1.,.276,.065);
   float ambient=mix(.085,1.,pow(ao,1.65));
   vec3 diff=vec3(.17,.135,.12)+vec3(.82,.846,.875)*sun+vec3(.34,.38,.42)*sky+
     vec3(1.7,1.17,.82)*edge*edge+bounce*(.20-.16*N.z);
   float line=exp(-abs(r.x+.57)*27.)*smoothstep(.08,.47,r.z);
   float glint=gloss(r,vec3(-.68,-.7,.64),22.)+gloss(r,vec3(.94,.48,.12),37.);
   float soft=gloss(r,vec3(-.47,-.38,1.),6.);
   float band=1.-smoothstep(.025,.05,abs(r.z-.56));
   vec3 env=vec3(.8,.87,1.)*(line*1.3+glint*2.+soft*.48+band*.33+sky*.082)+bounce*pow(sat(-r.z),4.)*.52;
   vec3 color=vec3(.008,.007,.008)*diff+.135*env;
   if(mat==0||mat==10||mat==7||mat==13){
     // Filtered cotton nap and knitted loops, anchored to model coordinates.
     // Blend tangent planes through the elbows so the nap never stretches
     // into stripes along the contour. Keep it attached as the body turns.
     vec3 tangent=abs(normal);
     vec3 weights=tangent*tangent;
     weights=normalize(weights);
     vec3 yarnUV=local*vec3(.46,.456,.39);
     float fiber=dot(weights,vec3(texture(yarn,yarnUV.yz).r,
                  texture(yarn,yarnUV.xz+.31).r,texture(yarn,yarnUV.xy+.67).r)-.5);
     vec2 thread=vec2(local.x+.32*local.y,local.z-.15*local.x-.27*local.y);
     float tuft=texture(yarn,thread*vec2(.188,.207)).r-.5;
     float fleck=texture(yarn,thread*vec2(.81,.94)-.13).r-.5;
     vec2 grid=thread*vec2(294.,347.)+tuft*1.35;
     float loop=sin(grid.y+1.9*sin(grid.x+.76*cos(grid.y*.5)));
     float fleece=.21*tuft+.69*fiber+.86*fleck+.078*loop;
     float w=atan(local.x,.05-local.y);
     bool hat=(mat==7||mat==13);
     float knit=hat?.044*sin(w*(mat==7?84.:80.))+.024*cos(330.*local.z+sin(w*148.)):.0;
     float facing=sat(dot(N,V));
     float key=dot(N,L);
     float skyFill=sat(dot(N,normalize(vec3(.71,-.68,.64))));
     // A broad diffuse response with a short, warm rim from the raised fibers.
     float irradiance=.351+.435*key+.146*skyFill+.129*edge*edge;
     float h=hat?.95:mix(.824,.977,smoothstep(-3.,-1.6,point.z));
     float occlusion=(.66+.34*visibility)*(.46+.54*ao);
     float tone=(.65+1.22*(irradiance-.65))*h*occlusion;
     float nap=pow(1.-facing,2.)*sat(.28+key);
     tone=clamp(tone+.117*nap+.061*edge*edge+knit,.01,1.1);
     // Continuous transitions keep folds soft even at grazing angles.
     vec3 textile=vec3(52.,5.,1.)+vec3(112.,33.,1.)*pow(sat(tone/.63),.88);
     textile+=vec3(71.,40.,9.)*smoothstep(.385,.91,tone);
     textile+=vec3(23.,44.,29.)*smoothstep(.745,1.085,tone);
     textile+=vec3(14.,21.,13.)*rim*(.27+.62*sun);
     textile+=vec3(1.,.72,.38)*fleece*(17.+27.*tone);
     if(mat==10){
       float dash=smoothstep(.04,.5,sin(176.*(local.x+.71*local.z)+35.*local.y));
       textile=mix(textile,vec3(255.,174.,110.),(.22+.39*dash)*(.42+.58*sun));
     }
     vec3 dye=textile/255.;
     if(mat==0&&local.y<-.6&&abs(local.z+1.603)<.45&&abs(local.x-.068)<1.53){
       float pigment=.80+.121*sun+.049*visibility+.042*fleece;
       dye=printOnCloth(dye,pigment);
     }
     result=vec4(clamp(dye,0.,1.),1.);
     return;
   }else if(mat==12){
     color=vec3(.23,.008,.001)*(.47+.39*sun)*(.5+.5*visibility);
   }else if(mat==1){
     color=vec3(.85,.84,.82)*diff*.8+env*.44+rim*.1;
   }else if(mat==3||mat==8){
     color=(.038*diff+env+rim*.17+vec3(.085)*sky)*(mat==8?.39:1.);
   }else if(mat==4){
     color=vec3(.87,.073,.006)*diff+env*.36;
   }else if(mat==5){
     color=.008*diff+env*.22+rim*.04;
     float scan=sin(pose.w*1.45)*.55;
     float glow=exp(-abs(local.z)*32.-pow(abs(local.x-scan)*4.,2.));
     float pulse=exp(-13.*pow(abs(change().x),2.));
     color+=vec3(1.,.085,.002)*glow*.91;
     color+=vec3(1.,.27,.065)*pulse*exp(-abs(local.z)*27.);
   }else if(mat==6||mat==11){
     float bright=.5+.5*sin(pose.w*2.35);
     if(mat==11)bright=exp(-pow(abs(local.x-sin(pose.w*1.45)*.55)*4.,2.));
     color=vec3(1.4,.046,.001)+vec3(3.,.29,.033)*bright;
   }
   if(mat==1)color*=.93+.07*smoothstep(-.4,.15,point.x);
   if(mat==7||mat==13)color*=.82+.14*smoothstep(-1.,1.,point.z);
   if(mat==1)ambient=(.4+.6*ambient)*(.48+.52*visibility);
   if(mat==0||mat==10||mat==7||mat==13)ambient=.107+.893*pow(ao,1.08);
   color*=ambient;
   color=color/(1.+.21*color);
   result=vec4(pow(max(color,vec3(0)),vec3(.4545)),1.);
 }`;
 const resolution=1024;
 let shadowMap,depthBuffer,depthOnly;
 let gl,pose,light,count,type,buffer,visible=false,started=false,frame=0,last=0,clock=0;
 let x=0,y=0,gx=0,gy=0;
 function link(fragment,source=vertex){
   const program=gl.createProgram();
   for(const [kind,text] of [[gl.VERTEX_SHADER,source],[gl.FRAGMENT_SHADER,fragment]]){
     const sh=gl.createShader(kind);gl.shaderSource(sh,text);gl.compileShader(sh);
     if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
     gl.attachShader(program,sh);gl.deleteShader(sh);
   }
   gl.linkProgram(program);
   if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
   return program;
 }
 let program,depthProgram;
 // Each RGBA channel holds the exact outline of one Blender print. Rasterize
 // the four meshes once so the ink can bend and shrink without lifting off
 // the folds. No additional downloads or text rendering during animation.
 function fabric(){
   const bake=link(`#version 300 es
   precision highp float;
   flat in int id;
   out vec4 mask;
   void main(){mask=vec4(equal(ivec4(0,1,2,3),ivec4(id)));}`,`#version 300 es
   layout(location=0) in vec3 p;
   layout(location=2) in vec3 tags;
   flat out int id;
   void main(){
     id=int(tags.y)-2;
     vec2 q=p.xz/5600.-vec2(.068,-1.603);
     gl_Position=tags.x==9.?vec4(q/vec2(1.6,.32),0.,1.):vec4(2.,2.,2.,1.);
   }`);
   const target=gl.createFramebuffer(),ink=gl.createTexture();
   gl.activeTexture(gl.TEXTURE1);
   gl.bindTexture(gl.TEXTURE_2D,ink);
   gl.texStorage2D(gl.TEXTURE_2D,11,gl.RGBA8,1600,320);
   for(const axis of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,axis,gl.CLAMP_TO_EDGE);
   gl.bindFramebuffer(gl.FRAMEBUFFER,target);
   gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,ink,0);
   gl.useProgram(bake);
   gl.viewport(0,0,1600,320);
   gl.clear(gl.COLOR_BUFFER_BIT);
   gl.enable(gl.BLEND);
   gl.blendFunc(gl.ONE,gl.ONE);
   gl.drawElements(gl.TRIANGLES,count,type,0);
   gl.disable(gl.BLEND);
   gl.bindFramebuffer(gl.FRAMEBUFFER,null);
   gl.generateMipmap(gl.TEXTURE_2D);
   gl.deleteFramebuffer(target);gl.deleteProgram(bake);
   // Tileable field of fiber densities, mipmapped for stable grain in motion.
   const density=new Uint8Array(256**2);
   let state=7931;
   for(let i=0;i<density.length;i++){
     state=(Math.imul(state,1664525)+1013904223)>>>0;
     density[i]=state>>>24;
   }
   gl.activeTexture(gl.TEXTURE2);
   gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
   gl.texImage2D(gl.TEXTURE_2D,0,gl.R8,256,256,0,gl.RED,gl.UNSIGNED_BYTE,density);
   gl.generateMipmap(gl.TEXTURE_2D);
   gl.activeTexture(gl.TEXTURE0);
   gl.useProgram(program);
   gl.uniform1i(gl.getUniformLocation(program,'prints'),1);
   gl.uniform1i(gl.getUniformLocation(program,'yarn'),2);
 }
 function build(){
   program=link(fragment);
   depthProgram=link(`#version 300 es
   precision mediump float;
   void main(){}`);
   gl.useProgram(program);
   pose=gl.getUniformLocation(program,'pose');light=gl.getUniformLocation(program,'light');
   gl.useProgram(depthProgram);
   gl.uniform1i(gl.getUniformLocation(depthProgram,'depthOnly'),1);
   depthOnly={light:gl.getUniformLocation(depthProgram,'light'),pose:gl.getUniformLocation(depthProgram,'pose')};
   shadowMap=gl.createTexture();
   gl.bindTexture(gl.TEXTURE_2D,shadowMap);
   gl.texStorage2D(gl.TEXTURE_2D,1,gl.DEPTH_COMPONENT24,resolution,resolution);
   for(const [name,value] of [
     [gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL],
     [gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],
     [gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE]
   ])gl.texParameteri(gl.TEXTURE_2D,name,value);
   depthBuffer=gl.createFramebuffer();
   gl.bindFramebuffer(gl.FRAMEBUFFER,depthBuffer);
   gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,shadowMap,0);
   gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
   gl.bindFramebuffer(gl.FRAMEBUFFER,null);
   const [vertices,indices]=new Uint32Array(buffer,0,2);
   type=vertices<65536?gl.UNSIGNED_SHORT:gl.UNSIGNED_INT;count=indices;
   gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
   gl.bufferData(gl.ARRAY_BUFFER,new Uint8Array(buffer,8,vertices*12),gl.STATIC_DRAW);
   for(const [i,t,normal,offset] of [[0,gl.SHORT,false,0],[1,gl.BYTE,true,6],[2,gl.UNSIGNED_BYTE,false,9]]){
     gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,t,normal,12,offset);
   }
   gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
   gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint8Array(buffer,8+vertices*12),gl.STATIC_DRAW);
   fabric();gl.enable(gl.DEPTH_TEST);resize();
 }
 function draw(now){
   frame=0;if(!visible||!count||document.hidden||gl.isContextLost())return;
   const dt=media.matches?0:Math.min(.045,(now-last)*.001);last=now;
   clock=media.matches?0:clock+dt;
   const follow=1-Math.exp(-dt*5);
   x=media.matches?0:x+(gx-x)*follow;y=media.matches?0:y+(gy-y)*follow;
   const keyX=.44*x+.105*Math.sin(clock*.77);
   const yaw=-.62+.14*Math.sin(clock*.91)+.24*x;
   const pitch=.115+.065*Math.cos(clock*1.27)+y*.116, tilt=.079+.031*Math.sin(clock*.95);
   gl.bindFramebuffer(gl.FRAMEBUFFER,depthBuffer);
   gl.viewport(0,0,resolution,resolution);
   gl.clear(gl.DEPTH_BUFFER_BIT);
   gl.useProgram(depthProgram);
   gl.uniform2f(depthOnly.light,keyX,y);
   gl.uniform4f(depthOnly.pose,yaw,pitch,tilt,clock);
   gl.drawElements(gl.TRIANGLES,count,type,0);
   gl.bindFramebuffer(gl.FRAMEBUFFER,null);
   gl.viewport(0,0,canvas.width,canvas.height);
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.useProgram(program);
   gl.uniform2f(light,keyX,y);
   gl.uniform4f(pose,yaw,pitch,tilt,clock);
   gl.drawElements(gl.TRIANGLES,count,type,0);
   canvas.classList.add('ready');
   if(!media.matches)wake();
 }
 function wake(){if(visible&&count&&!frame&&!document.hidden)frame=requestAnimationFrame(draw)}
 function resize(){
   const width=Math.min(1410,Math.round(canvas.clientWidth*Math.max(1.35,Math.min(devicePixelRatio,2))));
   if(!width||!gl)return;
   canvas.width=width;canvas.height=Math.round(width*1.25);
   gl.viewport(0,0,canvas.width,canvas.height);wake();
 }
 async function start(){
   started=true;
   gl=canvas.getContext('webgl2',{alpha:true,antialias:true,powerPreference:'low-power'});
   if(!gl){scene.classList.add('no3D');return}
   const res=await fetch('assets/robot.bin?v=12');
   if(!res.ok)throw Error('Could not load Vela mesh');
   buffer=await res.arrayBuffer();build();
 }
 new IntersectionObserver(([entry])=>{
   visible=entry.isIntersecting;last=performance.now();
   if(visible&&!started)start().catch(e=>{scene.classList.add('no3D');console.warn(e)});
   wake();
 },{rootMargin:'210px'}).observe(canvas);
 new ResizeObserver(resize).observe(canvas);
 scene.addEventListener('pointermove',e=>{
   if(!count||media.matches)return;
   const r=canvas.getBoundingClientRect();
   const limit=n=>Math.min(1,Math.max(-1,n));
   gx=limit((e.clientX-r.left)/r.width*2-1);
   gy=limit((e.clientY-r.top)/r.height*2-.55);
 });
 scene.addEventListener('pointerleave',()=>{gx=gy=0});
 canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();canvas.classList.remove('ready')});
 canvas.addEventListener('webglcontextrestored',()=>{if(buffer)build()});
 document.addEventListener('visibilitychange',wake);media.addEventListener('change',wake);
})();
