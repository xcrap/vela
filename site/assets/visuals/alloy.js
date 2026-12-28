import { reduced, arrow, reset, color, code, program, smooth, glTools, sizeGL, aim } from './shared.js';
export const name = 'alloy';
export const sample = `fn main() {
    source = [37, 46, 108, 255]
    target = move source

    // Uncomment to trigger a use-after-move diagnostic.
    // print(source[0])
    print(target.len)
    print(target[0])
}`;
export const output = `4
37`;
export const note =
  'The names represent owners of one buffer. Uncomment print(source[0]) to see the compiler reject a read after the move.';
export function view() {
  return `<div class="vDemo" id="alloy">
 <article><div class="tag">Ownership transfer</div>
 <h3>Move it<em>.</em></h3>
 <p class="demoText">Pass the same four bytes to a new owner. Once they move, the old name is off limits.</p>
 ${code('alloy', 'source = [37, 46, 108, 255]\ntarget = move source\nprint(target.len)')}
 <div class="demoActions"><button class="btn pour"><span>Move to target</span>${arrow}</button><button class="reset" aria-label="Restart transfer">${reset}</button></div>
 </article>
 <figure><canvas aria-label="A pool of chrome that follows your pointer. Click to move it."></canvas>
 <div class="owners"><span class="owns">source <b>04 B</b></span><i></i><span>target <b>—</b></span></div>
 </figure></div>`;
}
export function init(root, gl) {
  const q = (x) => root.querySelector(x),
    c = q('canvas'),
    focus = aim(c);
  const u = program(
    gl,
    `
 out vec2 v;
 void main(){vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);gl_Position=vec4(p,0.,1.);v=p;}`,
    glTools +
      `
 in vec2 v;
 uniform vec2 aspect,pointer;
 uniform float t,state;
 out vec4 result;
 vec3 mouse;
 float flow;
 float smin(float a,float b,float k){float h=max(k-abs(a-b),0.);return min(a,b)-h*h*.25/k;}
 float field(vec3 p){
   vec3 q=p;
   q.x-=mix(-.355,.355,state);
   q.y-=.03*sin(t*1.6)+.08;
   q.x/=1.+.39*flow;
   q.xy=R(.35*sin(t*.61)-.44)*q.xy;
   q.yz=R(t*.34)*q.yz;
   float r=length(q);
   vec3 a=q*4.3;
   float n=sin(a.x+t*.72)*sin(a.y-t*.55)*sin(a.z+t*.29);
   float f=r-.52-.047*n-.020*sin(a.x*2.7+a.z*.9)*sin(a.y*1.85+t*.62);
   float g=length(q-vec3(.39,.17*cos(t*.92),.30*sin(t*.76)))-.285;
   float k=length(q+vec3(.25,.34,sin(t*.59)*.35))-.257;
   f=smin(smin(f,g,.36),k,.29);
   vec3 d=p-mouse;
   f=smin(f,length(d)-.15,.28);
   return f;
 }
 vec3 grad(vec3 p){
  vec2 e=vec2(.0012,-.0012);
  return normalize(e.xyy*field(p+e.xyy)+e.yyx*field(p+e.yyx)+e.yxy*field(p+e.yxy)+e.xxx*field(p+e.xxx));
 }
 float expo(float x){return exp(-abs(x));}
 vec3 env(vec3 d){
  d.xy=R(-.26+.2*sin(t*.32))*d.xy;
  float y=d.y+.21*sin(4.*d.x-.45*t)*d.z;
  float side=d.x-.16*d.y+.26*d.z;
  float white=.012+.024*max(y,0.);
  white+=.054*expo(8.*(y-.55));
  white+=.91*(.28+.72*smoothstep(-.4,.74,-d.z))*(smoothstep(.15,.43,y)-smoothstep(.44,.456,y));
  white+=1.3*expo(14.*(y-.80));
  white+=1.36*expo(92.*(y-.85));
  white+=.88*expo(65.*(y+.08))*smoothstep(-.46,.0,d.x);
  white+=.52*expo(6.*(y+.84))*smoothstep(-.28,.25,d.z);
  white+=.6*expo(34.*(side+.63))*smoothstep(-.3,.4,d.z);
  white+=1.2*expo(174.*(side+.73))*smoothstep(-.4,.1,d.z);
  float heat=(.24*expo(3.2*(y+.42))+.96*expo(13.*(y+.43))+.79*expo(32.*(y+.28)))*(1.-smoothstep(-.21,.56,y));
  heat+=.89*expo(33.*(side-.54))*smoothstep(-.27,.1,-d.z);
  return vec3(.91,.935,.96)*white+heat*vec3(1.,.254,.038)+vec3(.91,.7,.42)*expo(120.*(y+.42));
 }
 void main(){
   vec2 xy=1.14*v/aspect;
   flow=sin(state*PI);
   mouse=vec3(pointer*vec2(.67,-.66)+vec2((state-.5)*.51,.1),.29);
   vec3 ro=vec3(xy,2.4),rd=vec3(0,0,-1);
   float dist=1.36;vec3 p=ro;bool hit=false;
   for(int i=0;i<62;i++){p=ro+rd*dist;float d=field(p);if(d<.0009){hit=true;break;}dist+=d*.71;if(dist>3.32)break;}
   vec3 bg=vec3(8./255.);
   vec2 center=vec2((state-.5)*.71,0.);
   float glow=exp(-2.2*length((xy-center)*vec2(.96,1.18)));
   vec3 col=bg+vec3(.32,.132,.066)*glow;
   if(hit){
     vec3 n=grad(p),r=reflect(rd,n);
     float fres=pow(max(0.,1.-n.z),3.);
     col=env(r)+.012+fres*vec3(.83,.78,.72);
     col+=vec3(.9,.22,.038)*pow(max(0.,dot(n,normalize(vec3(.32,-.8,.14)))),12.);
     col=pow(max(vec3(.0),col),vec3(.95));
   }else{
     float x=xy.x-center.x;
     float a=xy.y+.694;
     col+=vec3(.82,.19,.04)*exp(-x*x*7.-a*a*460.)*(.46+.25*sin(8.*x+t*1.7));
     col+=vec3(.3,.073,.018)*exp(-x*x*3.-a*a*42.);
   }
   col+=.016*(noise(gl_FragCoord.xy)-.5);
   result=vec4(mix(bg,col,1.-smoothstep(.90,1.,max(abs(v.x),abs(v.y)))),1.);
 }`,
  );
  let phase = 0,
    start = 0,
    clock = 1,
    goal = 0,
    mx = 0,
    my = 0;
  const set = (n) => {
    if (goal === n) return;
    goal = n;
    clock = 0;
    start = phase;
    q('.pour span').textContent = goal ? 'Move back' : 'Move to target';
    root.classList.toggle('moved', !!goal);
    root.querySelectorAll('.owners span').forEach((el, i) => {
      el.classList.toggle('owns', i === goal);
      el.querySelector('b').textContent = i === goal ? '04 B' : '—';
    });
    q('.code pre').innerHTML = color(
      goal
        ? 'source = [37, 46, 108, 255]\ntarget = move source\nprint(target.len)'
        : 'target = [37, 46, 108, 255]\nsource = move target\nprint(source.len)',
    );
  };
  q('.pour').onclick = c.onclick = () => set(1 - goal);
  q('.reset').onclick = () => {
    set(0);
    q('.code pre').innerHTML = color(
      'source = [37, 46, 108, 255]\ntarget = move source\nprint(target.len)',
    );
  };
  return (t, dt) => {
    clock = Math.min(1, clock + dt * 1.025);
    phase = start + (goal - start) * (reduced.matches ? 1 : clock * clock * (3 - 2 * clock));
    mx = smooth(mx, focus.x, 9, dt);
    my = smooth(my, focus.y, 9, dt);
    sizeGL(c, gl, u, 1500);
    gl.uniform1f(u('t'), t);
    gl.uniform2f(u('pointer'), mx, my);
    gl.uniform1f(u('state'), phase);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
