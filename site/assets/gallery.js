/* A perspective corridor. Code stays selectable in the flat reader. */
(()=>{
 const gallery=one('#gallery'),view=one('.galleryView'),hall=one('.passage');
 const title=one('#readTitle'),src=one('#fileCode'),reader=one('#reader'),copy=one('#copyFile');
 const pairCount=galleryFiles.length/2,rows=[],filenameButtons=[];
 const calm=matchMedia('(prefers-reduced-motion: reduce)');
 const cap=(n,lo,hi)=>Math.max(lo,Math.min(n,hi));
 const pad=n=>String(n).padStart(2,'0');
 let selected=-1,position=0,frame=0,last=0,visible=false,offset=0;
 let copyTimer;
 function openFile(index){
   const file=galleryFiles[index];
   clearTimeout(copyTimer);copy.textContent='Copy code';
   title.textContent=file.name;
   src.innerHTML=colorCode(file.code,'source');
   one('#openFile').href='https://github.com/xcrap/vela/blob/main/examples/'+file.name;
   reader.showModal();src.parentElement.scrollTop=src.parentElement.scrollLeft=0;
 }
 reader.querySelector('.dismiss').onclick=()=>reader.close();
 reader.addEventListener('click',e=>{if(e.target===reader)reader.close()});
 copy.onclick=async()=>{
   try{await navigator.clipboard.writeText(src.textContent);copy.textContent='Copied'}
   catch{
     const range=document.createRange(),selection=getSelection();
     range.selectNodeContents(src);selection.removeAllRanges();selection.addRange(range);
     copy.textContent='Text selected';
   }
   clearTimeout(copyTimer);copyTimer=setTimeout(()=>copy.textContent='Copy code',1500);
 };
 for(let i=0;i<2;i++){
   const btn=document.createElement('button');
   btn.onclick=()=>openFile(selected*2+i);
   one('.filePair').appendChild(btn);
   filenameButtons.push(btn);
 }
 // Each page, including its reflection, is a single perspective-correct quad.
 // Keep the glyphs fixed in texture space. Mipmaps filter distant strokes and
 // anisotropy preserves detail where the wall recedes at a shallow angle.
 const surface=hall,canvas=document.createElement('canvas'),projected=[];
 let width,height,focal,edge,planeHeight,planeWidth,pixelRatio,portrait,dirty=true;
 let gl=canvas.getContext('webgl2',{alpha:true,antialias:true,depth:false,premultipliedAlpha:true,powerPreference:'low-power'});
 let wall,opacity,filter,quality;
 function setup(){
   if(!gl)return;
   const program=gl.createProgram();
   function compile(type,source){
     const shader=gl.createShader(type);
     gl.shaderSource(shader,'#version 300 es\nprecision highp float;\n'+source);
     gl.compileShader(shader);gl.attachShader(program,shader);gl.deleteShader(shader);
   }
   compile(gl.VERTEX_SHADER,`
     uniform vec4 wall;
     out vec2 uv;
     void main(){
       float d=float(gl_VertexID & 1);
       float v=float(gl_VertexID >> 1);
       float w=wall.z+wall.w*d;
       uv=vec2(wall.x<0. ? d : 1.-d, v);
       gl_Position=vec4(wall.x,(1.-2.76*v)*wall.y-.04*w,0.,w);
     }`);
   compile(gl.FRAGMENT_SHADER,`
     uniform sampler2D page;
     uniform float opacity;
     in vec2 uv;
     out vec4 color;
     void main(){color=texture(page,uv)*opacity;}`);
   gl.linkProgram(program);
   if(!gl.getProgramParameter(program,gl.LINK_STATUS)){gl=null;canvas.remove();return}
   gl.useProgram(program);
   wall=gl.getUniformLocation(program,'wall');opacity=gl.getUniformLocation(program,'opacity');
   filter=gl.getExtension('EXT_texture_filter_anisotropic');
   if(filter)quality=Math.min(8,gl.getParameter(filter.MAX_TEXTURE_MAX_ANISOTROPY_EXT));
   gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);
   gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
   surface.append(canvas);
 }
 function pageImage(id){
   const image=texture(galleryFiles[id],id);
   if(!gl){surface.append(image);return image}
   const tex=gl.createTexture();
   gl.bindTexture(gl.TEXTURE_2D,tex);
   gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
   gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
   gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
   gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
   if(filter)gl.texParameterf(gl.TEXTURE_2D,filter.TEXTURE_MAX_ANISOTROPY_EXT,quality);
   gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
   gl.generateMipmap(gl.TEXTURE_2D);
   image.width=image.height=1;
   return tex;
 }
 canvas.addEventListener('webglcontextlost',event=>event.preventDefault());
 canvas.addEventListener('webglcontextrestored',()=>{rows.length=0;setup();measure()});
 setup();

 function texture(file,index){
   const paper=index%2,bitmap=document.createElement('canvas');
   const w=bitmap.width=portrait?864:1600,h=Math.round(w*planeHeight/planeWidth);
   bitmap.height=Math.round(h*1.38);
   const c=bitmap.getContext('2d'),ink=paper?'#151412':'#fff5ec';
   const colors=paper?{keyword:'#b02e00',string:'#a63e0b',number:'#9a350b',call:'#732409'}:
                     {keyword:'#ff743c',string:'#ffdab6',number:'#ffb690',call:'#ffcb9c'};
   const size=Math.min(w*(portrait?.039:.0245),h*.046);
   const header=h*.134,padX=w*.047;
   c.fillStyle=paper?'#fff5e9':'#141312';c.fillRect(0,0,w,h);
   c.fillStyle=ink;c.textBaseline='middle';
   c.font='400 '+(portrait?.047:.027)*w+'px Plex,monospace';
   c.fillText(file.name,padX,header*.51);
   c.textAlign='right';c.font='500 '+(portrait?.066:.044)*w+'px "Waka Sans",Arial,sans-serif';
   c.fillText('↗',w-padX,header*.51);
   c.globalAlpha=.32;c.fillRect(padX,header,w-2*padX,2);c.fillRect(padX,h-header,w-2*padX,2);c.globalAlpha=1;
   c.font='510 '+(portrait?.048:.028)*w+'px "Waka Sans",Arial,sans-serif';
   c.fillText(file.title,w-padX,h-header*.49);
   c.textAlign='left';c.font='530 '+Math.min(header*.68,(portrait?.102:.056)*w)+'px "Waka Sans",Arial,sans-serif';
   c.fillText(pad(index+1),padX,h-header*.5);
   const lines=file.code.replace(/^\/\/.*\n/,'').split('\n').slice(0,11);
   const leading=Math.min(size*1.56,(h-2.42*header)/lines.length);
   const temp=document.createElement('div');
   const mono='400 '+size+'px Plex,monospace';
   const unit=size*.60;
   c.save();c.beginPath();c.rect(0,header,w-padX*.55,h-2*header);c.clip();
   lines.forEach((line,n)=>{
     const y=(h-leading*(lines.length-1))*.5+n*leading;
     c.font='400 '+size*.69+'px Plex,monospace';c.fillStyle=ink;c.globalAlpha=.56;
     c.fillText(pad(n+1),padX,y);c.globalAlpha=1;
     temp.innerHTML=colorCode(line,'source');
     let x=padX+size*2;
     c.font=mono;
     for(const token of temp.firstElementChild.childNodes){
       c.fillStyle=colors[token.className]||ink;
       c.fillText(token.textContent,x,y);x+=unit*token.textContent.length;
     }
   });
   c.restore();
   c.save();c.translate(0,h*2);c.scale(1,-1);c.globalAlpha=.31;
   c.drawImage(bitmap,0,0,w,h,0,0,w,h);c.restore();
   const mask=c.createLinearGradient(0,h,0,bitmap.height);
   mask.addColorStop(0,'#000');mask.addColorStop(1,'#0000');
   c.globalCompositeOperation='destination-in';c.fillStyle=mask;c.fillRect(0,0,w,bitmap.height);
   return bitmap;
 }
 function project(){
   if(!visible||!width||gl?.isContextLost())return;
   if(dirty){
     rows.forEach(image=>gl?gl.deleteTexture(image):image.remove());
     rows.length=0;dirty=false;
   }
   if(gl){
     gl.viewport(0,0,width,height);
     gl.clear(gl.COLOR_BUFFER_BIT);
   }else rows.forEach(image=>image.hidden=true);
   projected.length=0;
   // Include the departing page until its far edge actually leaves the frame.
   for(let i=Math.floor(position)-1;i<=Math.floor(position)+4;i++){
     const depth=i-position;
     if(depth>=4)continue;
     const near=depth*offset,far=near+planeWidth;
     if(focal+far<=0)continue;
     const from=edge*focal/(focal+far);
     const to=near<=-focal?width/2:Math.min(width/2,edge*focal/(focal+near));
     if(to<=from)continue;
     const fade=cap((4-depth)/3,0,1);
     const alpha=fade*fade*(3-2*fade);
     for(const side of [0,1]){
       const id=loop(i)*2+side,direction=side?1:-1;
       if(!gl&&projected.some(p=>p.id===id))continue;
       const image=rows[id]??=pageImage(id);
       projected.push({id,direction,from,to});
       if(gl){
         gl.bindTexture(gl.TEXTURE_2D,image);
         gl.uniform4f(wall,2*direction*edge/width,planeHeight/height,1+near/focal,planeWidth/focal);
         gl.uniform1f(opacity,alpha);
         gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
       }else{
         // The same camera in CSS for browsers without WebGL.
         const px=n=>n/pixelRatio+'px';
         image.hidden=false;
         image.style.cssText=`position:absolute;left:50%;top:52%;width:${px(planeWidth)};height:${px(planeHeight*1.38)};transform-origin:0 0;opacity:${alpha};transform:matrix3d(0.001,0,0.0001,${-direction*pixelRatio/focal},0,1,0,0,0,0,1,0,${direction*edge/pixelRatio},${-planeHeight/2/pixelRatio},0,${1+(side?far:near)/focal})`;
       }
     }
   }
 }

 function hit(e){
   const r=surface.getBoundingClientRect();
   const x=(e.clientX-r.left)*width/r.width-width/2,y=(e.clientY-r.top)*height/r.height-height*.52;
   if(Math.abs(y)>Math.abs(x)*planeHeight/(2*edge))return;
   return projected.find(p=>p.direction*x>=p.from&&p.direction*x<p.to)?.id;
 }
 document.fonts.ready.then(()=>{dirty=true;wake()});

 const prev=one('#backPair'),next=one('#nextPair');
 const loop=n=>((n%pairCount)+pairCount)%pairCount;
 let drag=null,velocity=0,settle=null,resumeAt=0,skipClick=false,pendingFile;
 function draw(){
   const pair=loop(Math.round(position));
   if(selected!==pair){
     selected=pair;
     filenameButtons.forEach((b,j)=>b.textContent=galleryFiles[pair*2+j].name);
   }
   project();
 }
 function render(now){
   frame=0;
   if(!visible||document.hidden||reader.open)return;
   const dt=cap((now-last)/1000,0,.045);last=now;
   const focused=view.querySelector('button:focus-visible');
   if(!drag&&settle!==null){
     position+=(settle-position)*(1-Math.exp(-dt*12));
     if(Math.abs(settle-position)<.001||calm.matches){position=settle;settle=null}
   }else if(!drag&&!calm.matches&&!focused){
     if(Math.abs(velocity)>.03){position+=velocity*dt;velocity*=Math.exp(-dt*5.2)}
     else if(now>resumeAt)position+=dt*.15*Math.min(1,(now-resumeAt)/520);
   }
   draw();
   if(settle!==null||(!drag&&!calm.matches&&!focused))wake();
 }
 function wake(){if(visible&&!frame&&!document.hidden&&!reader.open)frame=requestAnimationFrame(render)}
 function measure(){
   // Without gallery.css the canvas would resize its own parent on every frame.
   if(getComputedStyle(surface).position==='static')return;
   const w=view.clientWidth,h=view.clientHeight;
   if(!w||!h)return;
   portrait=w<h;
   pixelRatio=Math.min(2.5,Math.max(1.35,window.devicePixelRatio||1),3000/w);
   width=canvas.width=2*Math.ceil(w*pixelRatio/2);
   height=canvas.height=Math.round(h*pixelRatio);
   focal=width*(portrait?.66:.43);edge=width*(portrait?.47:.453);
   planeWidth=portrait?width*.93:Math.min(width*.56,height*.94);
   planeHeight=portrait?Math.min(height*.57,width*1.18):planeWidth*.624;
   offset=planeWidth*1.052;
   dirty=true;wake();
 }
 function advance(dir){
   settle=Math.round(settle??position)+dir;
   if(calm.matches){position=settle;settle=null}
   velocity=0;resumeAt=performance.now()+1400;wake();
 }
 prev.onclick=()=>advance(-1);next.onclick=()=>advance(1);
 view.addEventListener('keydown',e=>{
   if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();advance(e.key==='ArrowRight'?1:-1)}
 });
 surface.addEventListener('pointerdown',e=>{
   if(e.button!==0||!e.isPrimary||drag)return;
   pendingFile=undefined;skipClick=false;velocity=0;settle=null;
   drag={id:e.pointerId,x:e.clientX,at:e.timeStamp,last:e.clientX,start:position,index:hit(e)};
   surface.setPointerCapture(e.pointerId);
 });
 surface.addEventListener('pointermove',e=>{
   if(!drag){if(e.pointerType==='mouse')surface.style.cursor=hit(e)===undefined?'grab':'zoom-in';return}
   if(e.pointerId!==drag.id)return;
   const dx=e.clientX-drag.x;
   if(!skipClick&&Math.abs(dx)<5)return;
   skipClick=true;surface.style.cursor='grabbing';
   const factor=1/Math.max(180,view.clientWidth*.38);
   const elapsed=Math.max(8,e.timeStamp-drag.at);
   velocity=cap(.4*velocity+.6*(drag.last-e.clientX)*factor*1000/elapsed,-4,4);
   position=drag.start-dx*factor;
   drag.last=e.clientX;drag.at=e.timeStamp;wake();
 });
 function finish(e){
   if(!drag||drag.id!==e.pointerId)return;
   const read=drag.index;
   if(e.type!=='pointerup'||e.timeStamp-drag.at>100||calm.matches)velocity=0;
   drag=null;surface.style.cursor='grab';
   if(skipClick&&calm.matches)position=Math.round(position);
   if(!skipClick&&e.type==='pointerup'&&read!==undefined&&hit(e)===read)pendingFile=read;
   resumeAt=performance.now()+650;wake();
 }
 for(const evt of ['pointerup','pointercancel','lostpointercapture'])surface.addEventListener(evt,finish);
 // The synthetic click after touchend should land on the wall, not the dialog backdrop.
 surface.addEventListener('click',()=>{
   if(pendingFile!==undefined){openFile(pendingFile);pendingFile=undefined}
 });
 const watch=new IntersectionObserver(([entry])=>{
   visible=entry.isIntersecting;last=performance.now();wake();
 },{rootMargin:'420px'});
 watch.observe(gallery);
 const listen=new ResizeObserver(measure);listen.observe(view);
 view.addEventListener('focusout',wake);
 reader.addEventListener('close',()=>{resumeAt=performance.now()+500;wake()});
 document.addEventListener('visibilitychange',wake);calm.addEventListener('change',wake);
 measure();
})();

