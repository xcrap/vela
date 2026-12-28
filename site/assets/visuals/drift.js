import {
  clamp,
  random,
  reset,
  color,
  code,
  program,
  excerpt,
  smooth,
  glTools,
  sizeGL,
  aim,
  plus,
  minus,
} from './shared.js';
export const name = 'drift';
export const sample = `fn main() {
    swarm = byteVector()
    push(mut swarm, 1)
    push(mut swarm, 2)
    push(mut swarm, 3)
    print(swarm.len)

    last = pop(mut swarm)
    print(last)
    print(swarm.len)
}`;
export const output = `3
3
2`;
export const note =
  'Each jellyfish has a byte ID. The sample prints the original size, the ID removed and the remaining size.';
export function view() {
  return `<div class="vDemo" id="drift">
 <article><div class="tag">Byte vectors</div>
 <h3>After <br>dark<em>.</em></h3>
 <p class="demoText">Release a jellyfish into the dark. Pop the last one off the vector to bring it back.</p>
 ${code('drift', excerpt(sample, 1, 4))}
 <div class="demoActions"><button class="btn more">Release ${plus}</button><button class="less">Pop ${minus}</button><button class="reset" aria-label="Restore the original three">${reset}</button></div>
 </article>
 <figure><canvas aria-label="Bioluminescent jellyfish swimming in a dark current"></canvas>
 <figcaption><span>Swarm.len <i>03</i></span><span class="last"></span></figcaption></figure>
 </div>`;
}
export function init(root, gl) {
  const q = (x) => root.querySelector(x),
    c = q('canvas'),
    focus = aim(c);
  // Bell membrane, radial canals, scalloped lip, four folded arms and a curtain of filaments.
  const u = program(
    gl,
    glTools +
      `
 layout(location=0) in vec4 data;
 uniform vec4 group;
 uniform vec2 aspect,pointer;
 uniform float t,mag,alpha,idx;
 out vec4 luminous;
 vec3 curl(float z,float id,float offset,float phase){
   float a=6.2831853*id+t*.17;
   float x=sin(a)*(.79-.59*z)+.17*sin(phase+z*8.)+.10*cos(z*12.-phase+a*6.);
   float y=-z*(2.5+.7*offset+.88*cos(id*15.))-.09;
   return vec3(x,y,cos(a));
 }
 void main(){
  float a=data.x*2.*PI,s=data.y,k=data.z,part=data.w;
  float w=t*1.93+idx*4.8;
  float pulse=.5+.5*cos(w);
  float r=.88+.16*pulse;
  float rim=.039*sin(a*16.+.84*sin(a*5.)+.46*w)+.017*cos(a*32.);
  float y0=.08*cos(w)+.078*sin(w*.43);
  vec3 p=vec3(0.);
  float power=0.,size=.0045,gold=.0;
  if(part<3.){
    float angle=s*1.63;
    float xz=sin(angle)*(r+.04*sin(a*12.)*s+.014*cos(16.*a+s*3.));
    float b=xz*(1.-.104*pow(s,7.));
    float z=cos(a)*b;
    float exposed=sin(s*1.63)*cos(a)*.38+cos(s*1.63);
    float y=(.63+.23*(1.-pulse))*cos(angle)+rim*pow(s,3.);
    p=vec3(b*sin(a),y,z);
    if(part<.5){
      power=(.06+.16*abs(cos(6.*a+sin(angle*5.)))+.49*pow(1.-min(abs(exposed),1.),5.))*(.8+.25*k);
      power*=.66+.56*sin(angle*1.4);
      size=.0055+.0075*k;
      gold=.35+pow(s,6.)*.53;
    }else if(part<1.5){
      power=.39+.46*k;size=.005+.005*k;gold=.71;
    }else{
      power=.45+1.5*k;size=.009+k*.007;gold=.68+k*.28;
    }
  }else if(part<3.5){
    float id=floor(data.x*51.)/51.;
    float wave=id*24.+w*.66;
    p=curl(s,id,h(id+9.),wave);
    p.x*=r+.045*sin(24.*s+a);
    p.y+=rim;
    p.z*=.75;
    power=(.37+.65*max(0.,cos(id*15.35)))*pow(1.-s,.64);
    size=.0047+.004*k;
    gold=.14+.46*sin(id*77.);
  }else if(part<4.5){
    float b=floor(data.x*5.),id=b/5.,v=fract(data.x*5.)-.5;
    float phase=id*47.+1.8*w*.224;
    float depth=pow(s,.87);
    float puff=.18*(1.-s)*(.58+.42*sin(depth*22.+phase));
    float f=sin(s*69.+v*4.+phase)+.42*cos(s*129.+v*3.-w);
    p=vec3(.36*cos(2.*PI*id+depth*7.+phase*.1)+.21*sin(depth*13.-phase)+v*(.17+.24*abs(sin(depth*21.+phase)))*(1.-s)+puff*f*.56,
      -.09-depth*(1.9+.38*sin(id*48.))+.09*cos(s*33.+v*5.+phase)+.047*f,.31*sin(phase+depth*6.));
    p.x*=1.-s*.45;
    size=.008+k*.006;
    power=(.143+.25*abs(f))*pow(1.-s,.82);
    gold=.13+.33*k;
  }else if(part<5.5){
    float b=.53*sqrt(k);
    p=vec3(b*cos(a),.17+.17*sin(a*4.)+.24*(1.-s)-.26*k,b*sin(a));
    power=.16+.18*k;size=.015;gold=.38;
  }else{
    float l=data.x;
    vec2 sea=fract(vec2(data.x+t*.003+sin(7.*s+t*.56)*.007,s+t*(.006+.012*k)));
    gl_Position=vec4((sea-.5)*2.,0.,1.);gl_PointSize=mag*(.002+.014*pow(k,9.));
    luminous=vec4(.54,.42,.29,.26+.36*k);return;
  }
  p.y+=y0;float depth=max(0.,-p.y);
  p.y+=p.z*.274;
  p.x+=.12*depth*sin(depth*2.9-w*.63)+.3*depth*pointer.x;
  p.xy=R(group.w+.084*sin(w*.47)-.18*pointer.x)*p.xy;
  vec2 offs=group.xy+vec2(.041*sin(w*.34),.043*cos(w*.76));
  offs.y-=(1.-alpha)*.32;
  gl_Position=vec4((offs+p.xy*group.z)*aspect,0.,1.);
  gl_PointSize=max(idx>0.?1.55:1.,mag*size*group.z*(idx>0.?1.52:1.));
  float shine=mix(.53,1.34,.5+.5*sin(p.y*5.-w));
  vec3 col=mix(vec3(1.,.112,.014),vec3(1.,.57,.25),clamp(gold,0.,1.));
  luminous=vec4(col,alpha*power*shine*(idx>0.?1.64:1.)*(.82+.38*p.z));
 }`,
    `
 in vec4 luminous;
 out vec4 result;
 void main(){
  vec2 d=gl_PointCoord*2.-1.;
  float energy=exp(-dot(d,d)*3.65);
  result=luminous.a*energy*vec4(luminous.rgb,1.);
 }`,
  );
  const rng = random(129),
    points = [];
  function emit(x, y, k, part) {
    points.push(x, y, k, part);
  }
  for (let j = 0; j < 1250; j++) emit(rng(), rng(), rng(), 6);
  for (let j = 0; j < 88000; j++) emit(rng(), rng(), rng(), 0);
  for (let j = 0; j < 32; j++)
    for (let m = 0; m < 387; m++) {
      let v = m / 387;
      emit(j / 32 + 0.008 * Math.sin(v * 4.3 + j) + 0.00085 * rng(), v, rng(), 1);
    }
  for (let j = 0; j < 11000; j++) emit(rng(), 0.975 + rng() * 0.025, rng(), 2);
  for (let j = 0; j < 51; j++) for (let m = 0; m < 545; m++) emit((j + 0.5) / 51, m / 545, rng(), 3);
  for (let j = 0; j < 63000; j++) emit(rng(), rng(), rng(), 4);
  for (let j = 0; j < 10500; j++) emit(rng(), rng(), rng(), 5);
  // The distant jellyfish need fewer vertices. Keep a sample of each layer.
  const detailCount = points.length / 4 - 1250;
  const smallOffset = points.length / 4;
  for (let k = 1250; k < smallOffset; k += 4)
    points.push(points[k * 4], points[k * 4 + 1], points[k * 4 + 2], points[k * 4 + 3]);
  const smallCount = points.length / 4 - smallOffset;
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);
  const poses = [
    [0.01, 0.26, 0.56, -0.39],
    [-0.68, -0.19, 0.205, 0.28],
    [0.77, -0.32, 0.184, -0.28],
    [-0.66, 0.47, 0.14, 0.53],
    [0.76, 0.49, 0.108, -0.49],
    [0.35, -0.65, 0.165, 0.48],
    [-0.39, -0.56, 0.082, 0.24],
    [0.74, 0.06, 0.1, -0.58],
  ];
  let n = 3,
    mx = 0,
    my = 0,
    visible = poses.map((p, i) => +(i < 3));
  const label = () => {
    q('figcaption i').textContent = String(n).padStart(2, '0');
    q('.last').textContent = n ? 'Last in  /  ' + String(n).padStart(2, '0') : 'Empty';
    q('.more').disabled = n === poses.length;
    q('.less').disabled = !n;
  };
  function count(k, op) {
    n = clamp(k, 0, poses.length);
    label();
    let codeLines = ['swarm = byteVector()'];
    for (let j = 1; j <= n; j++) codeLines.push('push(mut swarm, ' + j + ')');
    if (n > 3)
      codeLines = [
        '// ' + (n - 2) + ' already in the vector',
        ...codeLines.slice(-2),
        'print(swarm.len)',
      ];
    if (op === 'pop')
      codeLines = [
        '// ' + (n + 1) + ' in the vector',
        'last = pop(mut swarm)',
        'print(last)',
        'print(swarm.len)',
      ];
    q('.code pre').innerHTML = color(codeLines.join('\n'));
  }
  q('.more').onclick = () => count(n + 1);
  q('.less').onclick = () => count(n - 1, 'pop');
  q('.reset').onclick = () => count(3);
  label();
  return (t, dt) => {
    sizeGL(c, gl, u, 1700);
    gl.clear(gl.COLOR_BUFFER_BIT);
    mx = smooth(mx, focus.x, 3.8, dt);
    my = smooth(my, focus.y, 3.8, dt);
    gl.uniform1f(u('t'), t);
    gl.uniform1f(u('mag'), Math.min(c.width, c.height) * 0.5);
    gl.uniform2f(u('pointer'), mx, my);
    gl.drawArrays(gl.POINTS, 0, 1250);
    for (let i = 0; i < poses.length; i++) {
      visible[i] = smooth(visible[i], +(i < n), 6, dt);
      if (visible[i] < 0.002) continue;
      gl.uniform1f(
        u('alpha'),
        visible[i] *
          (i === 0 ? 1 : clamp((Math.min(c.width, c.height) * poses[i][2]) / 220, 0.26, 0.92)),
      );
      gl.uniform1f(u('idx'), i);
      gl.uniform4fv(u('group'), poses[i]);
      gl.drawArrays(gl.POINTS, i ? smallOffset : 1250, i ? smallCount : detailCount);
    }
  };
}
