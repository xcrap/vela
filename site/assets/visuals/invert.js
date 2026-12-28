import { reduced, clamp, random, arrow, handle, reset, code, program, fit } from './shared.js';
export const name = 'pixels';
export const sample = `// The caller owns the bytes. Only this call can modify them.
fn invert(mut pixels: u8[]) {
    for mut pixel in pixels {
        pixel = 255 - pixel
    }
}

fn main() {
    pixels = [0, 64, 128, 255]
    invert(mut pixels)

    for pixel in pixels {
        print(pixel)
    }
}`;
export const output = `255
191
127
0`;
export const note =
  'The shader looks up the inverted value for each byte using the 256 outputs of this function.';
// All byte values after running invert in Vela.
// prettier-ignore
const negative=new Uint8Array([255,254,253,252,251,250,249,248,247,246,245,244,243,242,241,240,239,238,237,236,235,234,233,232,231,230,229,228,227,226,225,224,223,222,221,220,219,218,217,216,215,214,213,212,211,210,209,208,207,206,205,204,203,202,201,200,199,198,197,196,195,194,193,192,191,190,189,188,187,186,185,184,183,182,181,180,179,178,177,176,175,174,173,172,171,170,169,168,167,166,165,164,163,162,161,160,159,158,157,156,155,154,153,152,151,150,149,148,147,146,145,144,143,142,141,140,139,138,137,136,135,134,133,132,131,130,129,128,127,126,125,124,123,122,121,120,119,118,117,116,115,114,113,112,111,110,109,108,107,106,105,104,103,102,101,100,99,98,97,96,95,94,93,92,91,90,89,88,87,86,85,84,83,82,81,80,79,78,77,76,75,74,73,72,71,70,69,68,67,66,65,64,63,62,61,60,59,58,57,56,55,54,53,52,51,50,49,48,47,46,45,44,43,42,41,40,39,38,37,36,35,34,33,32,31,30,29,28,27,26,25,24,23,22,21,20,19,18,17,16,15,14,13,12,11,10,9,8,7,6,5,4,3,2,1,0]);
export function view() {
  return `<div class="vDemo" id="invert">
 <article><div class="tag">Mutable bytes</div>
 <h3>Light, <br>inverted<em>.</em></h3>
 <p class="demoText">Drag the line across the light. Vela subtracts each byte from 255 and writes it back in place.</p>
 ${code('pixels', sample.split('\n\n')[0].split('\n').slice(1).join('\n'))}
 <div class="demoActions"><button class="btn invert">Invert all ${arrow}</button><button class="reset" aria-label="Reset divider">${reset}</button></div>
 </article>
 <figure><canvas aria-label="An animated black hole and its photographic negative"></canvas>
 <div class="cut"><span>${handle}</span></div>
 <input type="range" min="0" max="1000" value="572" aria-label="Position of negative divider">
 <figcaption><span>Original</span><span>Negative</span></figcaption>
 </figure></div>`;
}
export function init(root, gl) {
  const q = (s) => root.querySelector(s),
    c = q('canvas');
  const bar = q('input'),
    cut = q('.cut'),
    box = q('figure'),
    btn = q('.invert');
  const loc = program(
    gl,
    `void main(){
   vec2 v=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
   gl_Position=vec4(v,0.,1.);}`,
    `
 uniform vec2 size;
 uniform float divider,time;
 uniform sampler2D randomField,table;
 out vec4 outColor;
 float hash(vec2 p){
   vec3 p3=fract(p.xyx*vec3(.1031,.103,.0973));
   p3+=dot(p3,p3.yzx+33.33);
   return fract((p3.x+p3.y)*p3.z);
 }
 float n(vec2 p){return texture(randomField,p/256.).r;}
 float stars(vec2 p,float scale){
   vec2 a=p*scale,id=floor(a);
   float star=hash(id);
   vec2 dist=fract(a)-.14-.72*vec2(hash(id*3.),hash(id*5.));
   float r=length(dist);
   float mag=pow(star,21.);
   return mag*(.72*exp(-r*r*680.)+.11*exp(-r*9.));
 }
 float drift(vec2 p){
   float z=0.,a=.49;
   for(int i=0;i<5;i++){
     z+=a*n(p);p=mat2(1.7,-1.23,1.23,1.7)*p+vec2(4.,38.);a*=.54;
   }return z;
 }
 float plasma(float x,float y,float scale){
   float r=length(vec2(x,y));
   float u=atan(y,x)+time*.46/(.47+r);
   float f=r-.046*sin(3.*u+r*2.)-.022*sin(4.*u-3.*r);
   float turbulence=drift(vec2(f*17.,u*4.))*2.-1.;
   f+=turbulence*.036;
   float filaments=n(vec2(f*310.,u*3.))*.39+n(vec2(f*95.,u*4.))*.45+n(vec2(f*141.,u*10.))*.24;
   float halo=drift(vec2(f*49.,u*6.+turbulence*.5));
   float flow=(.13+filaments*filaments*1.76+1.62*halo*halo)*(.7+.9*turbulence);
   float cutoff=smoothstep(.87,1.26,r)*exp(-1.32*max(0.,r-1.22));
   return flow*cutoff*scale;
 }
 void main(){
   vec2 uv=gl_FragCoord.xy/size;
   vec2 p=(uv-vec2(.51,.516))*size/(min(size.x,size.y)*.223);
   p=mat2(.944,-.33,.33,.944)*p;
   float r=max(length(p),.001),a=atan(p.y,p.x);
   float aa=4.5/min(size.x,size.y);
   vec2 lens=p*(1.-.52/(r*r+.041));
   float field=stars(lens,13.)*.85+stars(lens,38.)*.5+stars(lens,68.)*.44;
   float haze=drift(lens*2.+time*.007);
   float luminance=.027+field+.24*pow(haze,3.8);
   float rad=abs(r-.913);
   float left=1.-.33*p.x/r;
   float bands=n(vec2(r*131.,a*5.+time*.37));
   float mist=drift(p*5.+lens*3.+vec2(0.,time*.04));
   float ring=(.35+.44*mist)*exp(-abs(r-.94)*3.2);
   ring+=.95*exp(-rad*35.)+2.6*exp(-rad*225.);
   ring+=smoothstep(.91,1.,r)*exp(-abs(r-1.)*7.)*(bands*bands+.15)*.64;
   ring*=left*(.41+.55*abs(sin(a)));
   // The distant arc appears above the central shadow, the near arc crosses it.
   float bend=1.09*exp(-.54*p.x*p.x);
   float rear=length(vec2(p.x,p.y*1.05));
   float echo=plasma(p.x,(p.y-.81*bend)*4.9,.61)*smoothstep(.66,1.,rear)*smoothstep(.0,.32,p.y);
   float lower=plasma(p.x,(p.y+.71*bend)*6.9,.23)*smoothstep(.68,.95,r)*(1.-smoothstep(-.4,.1,p.y));
   float shade=smoothstep(.872-aa,.921+aa,r);
   luminance=(luminance+echo*left+lower)*shade+ring*smoothstep(.841,.906,r);
   float y=p.y+.075+.015*sin(p.x*3.);
   float thick=.115+.013*abs(p.x);
   float disk=plasma(p.x,y/thick,1.);
   float grit=drift(vec2(p.x*8.-time*.6,y*44.));
   float widthGlow=exp(-abs(y)*5.3)*exp(-abs(p.x)*.58);
   float line=exp(-abs(y)*66.)*exp(-abs(p.x)*.68);
   float gleam=exp(-abs(r-.911)*5.-abs(y)*12.);
   float front=smoothstep(-.02,.16,-y)+.18*smoothstep(0.,.11,y);
   luminance+=left*(disk*(front+.17)+widthGlow*grit*grit*.83+line*.82+gleam*1.42);
   luminance+=.3*exp(-abs(y)*14.)*exp(-abs(abs(p.x)-1.25)*1.3);
   luminance+=exp(-abs(r-.913)*505.)*1.8;
   float value=1.-exp(-1.26*luminance);
   value=(value-.022)*1.055+(hash(gl_FragCoord.xy)-.5)*.035;
   value=mix(.036,value,smoothstep(0.,.18,uv.x));
   int sampleByte=int(round(255.*clamp(value,.012,.985)));
   float mirrored=texelFetch(table,ivec2(sampleByte,0),0).r;
   float brightness=uv.x>=divider?mirrored:float(sampleByte)/255.;
   outColor=vec4(vec3(brightness),1.);
 }`,
  );
  const seed = random(92);
  for (const [i, s, w, h, bytes] of [
    [0, 'randomField', 256, 256, Uint8Array.from({ length: 65536 }, () => seed() * 256)],
    [1, 'table', 256, 1, negative],
  ]) {
    gl.activeTexture(gl.TEXTURE0 + i);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, w, h, 0, gl.RED, gl.UNSIGNED_BYTE, bytes);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.uniform1i(loc(s), i);
  }
  const u = loc('size'),
    v = loc('divider'),
    w = loc('time');
  let x = 0.572,
    target = x,
    dirty = true;
  function move(value, immediate = false) {
    target = clamp(value);
    if (immediate || reduced.matches) x = target;
    bar.value = target * 1000;
    btn.innerHTML = (target < 0.01 ? 'Show original' : 'Invert all') + ' ' + arrow;
    dirty = true;
  }
  bar.oninput = () => move(Number(bar.value) / 1000, true);
  btn.onclick = () => move(target < 0.01 ? 1 : 0);
  q('.reset').onclick = () => move(0.572);
  return (t, dt) => {
    const resized = fit(c, 1640);
    if (!dirty && !resized && reduced.matches) return;
    dirty = false;
    x += (target - x) * (1 - Math.exp(-11 * dt));
    if (Math.abs(x - target) < 0.0006) x = target;
    box.style.setProperty('--pos', (x * 100).toFixed(3) + '%');
    cut.style.opacity = Math.min(x, 1 - x) < 0.012 ? 0 : 1;
    q('figcaption span').style.opacity = x < 0.22 ? 0 : 1;
    q('figcaption span+span').style.opacity = x > 0.78 ? 0 : 1;
    gl.viewport(0, 0, c.width, c.height);
    gl.uniform2f(u, c.width, c.height);
    gl.uniform1f(v, x);
    gl.uniform1f(w, t);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
