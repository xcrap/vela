import {
  clamp,
  reset,
  code,
  program,
  excerpt,
  smooth,
  gridBuffer,
  glTools,
  sizeGL,
  aim,
  plus,
  minus,
} from './shared.js';
export const name = 'bloom';
export const sample = `fn petals(n: u64) -> u64 {
    a = 0
    b = 1
    for step in 0..n {
        next = a + b
        a = b
        b = next
    }
    return a
}

fn main() {
    for n in 6..12 {
        print(petals(n))
    }
}`;
export const output = `8
13
21
34
55
89`;
export const note =
  'The six choices are the numbers printed by this loop. Each new petal sits a golden angle from its neighbour.';
export function view() {
  let counts = output.split('\n');
  return `<div class="vDemo" id="bloom">
 <article><div class="tag">Fibonacci sequence</div>
 <h3>In bloom<em>.</em></h3>
 <p class="demoText">Grow a flower one Fibonacci number at a time. Each count is the sum of the two before it.</p>
 ${code('bloom', excerpt(sample, 1, 7))}
 <div class="demoActions"><button class="btn grow">Grow ${plus}</button><button class="reset prune" aria-label="Previous petal count">${minus}</button></div>
 </article>
 <figure><canvas aria-label="An orange flower seen from above. Move over it to tilt the petals."></canvas>
 <div class="buds" role="group" aria-label="Number of petals">${counts.map((n, i) => `<button aria-pressed="${i === 3}" data-id="${i}">${n}</button>`).join('')}<span>Petals</span></div>
 </figure></div>`;
}
export function init(root, gl) {
  const q = (x) => root.querySelector(x),
    c = q('canvas'),
    focus = aim(c);
  const opts = [...root.querySelectorAll('.buds button')],
    seq = opts.map((el) => Number(el.textContent));
  let pick = 3,
    count = seq[pick],
    mx = 0,
    my = 0,
    spin = 0;
  function set(n) {
    pick = clamp(n, 0, seq.length - 1);
    opts.forEach((b, i) => b.setAttribute('aria-pressed', i === pick));
    q('.prune').disabled = pick === 0;
    q('.grow').innerHTML = pick === 5 ? 'Start over ' + reset : 'Grow ' + plus;
  }
  opts.forEach((b, i) => (b.onclick = () => set(i)));
  q('.grow').onclick = () => set((pick + 1) % 6);
  q('.prune').onclick = () => set(pick - 1);
  const trans =
    glTools +
    `
 uniform vec2 aspect,tilt;
 uniform float t,count,spin;
 vec4 clip(vec3 p){
   p.z-=.18;p.xy=R(.08*sin(t*.4)+spin)*p.xy;
   p.yz=R(-.26+tilt.y*.57+.08*cos(t*.62))*p.yz;p.xz=R(-.12-tilt.x*.57)*p.xz;
   return vec4(p.xy*aspect*.795*(1.+p.z*.13)+vec2(0.,.094),-p.z*.67,1.);
 }`;
  const petal = program(
    gl,
    trans +
      `
 layout(location=0) in vec2 st;
 out vec2 uv;
 out vec3 pos;
 out vec3 info;
 out vec3 nor;
 vec3 leaf(vec2 uv0,float fi,float seed,float phi,float rank,float size){
  float s=uv0.x,a=uv0.y*2.-1.,xx=a*a;
  float edge=sqrt(max(.0,1.001-xx));
  float q=s*(.91+.09*edge-.055*xx+.023*sin(a*7.+seed*21.)+.009*cos(a*22.+fi)+.004*cos(a*63.+fi));
  float curve=1.-cos(q*1.52);
  float d=rank;
  float width=(.164+rank*.108+.046*seed+.14*(1.-smoothstep(8.,23.,count)));
  float r=.048+size*q*(.435+.59*d+.057*cos(fi*142.78));
  float u=a*width*size*pow(max(0.,sin(q*2.39)),.83);
  float fold=sin(a*9.+q*4.+fi*3.)*.017+sin(a*17.-q*3.+seed*28.)*.008+sin(a*31.+q*6.+fi*17.)*.0038;
  float z=.047+size*(q*(1.008-.81*d)+curve*(-.63+.34*d)+.18*pow(q,7.)*(.7+sin(fi*1.26)*.65));
  z+=size*(.07*xx+fold+.085*a+.029*sin(q*9.+fi*2.2)+.052*sin(t*1.4+fi*2.39996+q*2.1))*q;
  vec2 xy=R(phi+.17*q+.048*sin(5.*q+fi))*vec2(r,u);
  return vec3(xy,z);
 }
 void main(){
   float fi=float(gl_InstanceID),seed=h(fi+3.);
   float shown=clamp((count-fi),0.,1.);
   shown=sin(shown*PI*.5);
   float phi=2.39996323*fi+.072*seed;
   float rank=pow(clamp((fi+.4)/count,0.,1.),.61);
   uv=st;info=vec3(seed,rank,fi);
   pos=leaf(st,fi,seed,phi,rank,shown);
   vec3 tangent=leaf(st+vec2(.002,0),fi,seed,phi,rank,shown)-pos;
   vec3 bitan=leaf(st+vec2(0,.002),fi,seed,phi,rank,shown)-pos;
   nor=normalize(cross(tangent,bitan));
   gl_Position=clip(pos);
 }`,
    glTools +
      `
 in vec2 uv;
 in vec3 pos,nor,info;
 out vec4 result;
 void main(){
  float s=uv.x,a=uv.y*2.-1.;
  float r=length(pos.xy),seed=info.x,rank=info.y;
  vec3 n=normalize(nor);if(n.z<0.)n=-n;
  float veins=sin(a*99.+sin(s*7.+seed*5.)*2.+28.*s*seed+a*18.*s);
  float texture1=sin(a*323.+veins*1.7+s*11.);
  float grain=noise(gl_FragCoord.xy)-.5;
  float key=dot(n,normalize(vec3(-.6,.68,.67)));
  float back=.65*max(dot(-n,normalize(vec3(.8,-.4,-.48))),0.);
  float curl=abs(a);
  float bright=.19+.40*key+.15*back+.11*seed+.32*s+.15*pos.y-.12*rank;
  bright+=.072*veins*.46+.019*texture1+.045*sin(a*31.+s*2.+info.z);
  bright*=mix(.45,1.,smoothstep(.08,.57,s));
  bright+=.14*pow(s,9.)+.14*pow(curl,10.);
  bright-=.41*pow(1.-s,2.)+.07*sin(rank*12.);
  vec3 color=mix(vec3(.18,.018,.006),vec3(.76,.085,.008),smoothstep(.05,.46,bright));
  color=mix(color,vec3(1.,.294,.037),smoothstep(.40,.70,bright));
  color=mix(color,vec3(1.,.60,.175),smoothstep(.65,.97,bright));
  color=mix(color,vec3(1.,.89,.63),smoothstep(.96,1.27,bright));
  color+=vec3(.09,.172,.12)*(pow(s,115.)+pow(curl,108.));
  color+=grain*.065;
  result=vec4(color,1.);
 }`,
  );
  const cells = gridBuffer(gl, 49, 39),
    petalProgram = gl.getParameter(gl.CURRENT_PROGRAM);
  const seeds = program(
      gl,
      trans +
        `
 uniform float pixels;
 out float amount,dist;
 void main(){
  float i=float(gl_VertexID),r=sqrt(i/1170.);
  vec2 xy=R(i*2.39996)*vec2(r*.151,0.);
  float z=.268-.098*r*r+h(i)*.035+max(0.,r-.79)*.25;
  gl_Position=clip(vec3(xy,z));
  gl_PointSize=pixels*(.0075+.0042*h(i+12.));
  amount=h(i)*.65+.35*r;dist=r;
 }`,
      `
 in float amount,dist;
 out vec4 result;
 void main(){
   vec2 p=gl_PointCoord*2.-1.;
   if(dot(p,p)>1.)discard;
   float lit=clamp(.65-dot(p,vec2(.4))-.3*dot(p,p),0.,1.);
   vec3 dark=vec3(.082,.025,.014),gold=vec3(1.,.69,.2);
   vec3 col=mix(dark,gold,smoothstep(.15,.83,amount)*lit);
   if(dist<.68)col=mix(col,dark,.78-.19*lit);
   result=vec4(col+pow(lit,7.)*.2,1.);
 }`,
    ),
    seedProgram = gl.getParameter(gl.CURRENT_PROGRAM);
  gl.enable(gl.DEPTH_TEST);
  return (t, dt) => {
    count = smooth(count, seq[pick], 5.4, dt);
    spin = smooth(spin, (pick - 3) * 0.52, 4.2, dt);
    mx = smooth(mx, focus.x, 6, dt);
    my = smooth(my, focus.y, 6, dt);
    gl.useProgram(petalProgram);
    sizeGL(c, gl, petal);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    function args(u) {
      gl.uniform1f(u('t'), t);
      gl.uniform2f(u('tilt'), mx, my);
      gl.uniform1f(u('spin'), spin);
    }
    args(petal);
    gl.uniform1f(petal('count'), count);
    gl.drawElementsInstanced(gl.TRIANGLES, cells, gl.UNSIGNED_INT, 0, Math.ceil(count - 0.00001));
    gl.useProgram(seedProgram);
    sizeGL(c, gl, seeds);
    args(seeds);
    gl.uniform1f(seeds('pixels'), Math.min(c.width, c.height));
    gl.drawArrays(gl.POINTS, 0, 1170);
  };
}
