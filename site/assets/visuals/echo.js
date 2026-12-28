import { reduced, clamp, random, camera, reset, code, program, fit } from './shared.js';
export const name = 'echo';
export const sample = `import hex

fn main() {
    pose = [18, 240, 64, 128]
    frame = snapshot(pose, 0, pose.len)?
    pose[0] = 90

    print(pose[0])
    print(hex.encode(frame))
}`;
export const output = `90
12f04080`;
export const note =
  'The browser copies four bytes describing the wings, tilt and position. The Vela program changes the first byte after the snapshot, then prints the saved bytes in hex.';
export function view() {
  return `<div class="vDemo" id="echo">
 <article><div class="tag">Immutable snapshots</div>
 <h3>Catch a <br>frame<em>.</em></h3>
 <p class="demoText">Capture a wingbeat. The butterfly keeps moving, but the four bytes you saved stay the same.</p>
 ${code('echo', 'frame = snapshot(pose, 0, pose.len)?\npose[0] = 90\nprint(hex.encode(frame))')}
 <div class="demoActions"><button class="btn freeze">${camera}<span>Capture</span></button><button class="reset" aria-label="Clear snapshot" disabled>${reset}</button></div>
 </article>
 <figure><i class="aim"></i><i class="aim edge"></i><canvas aria-label="Moving butterfly. Capture a pose to keep a white copy."></canvas>
 <figcaption><span>Live <b class="value"></b></span><span class="saved">Saved <b>—</b></span></figcaption></figure>
 </div>`;
}
// Draw the structure of one wing from its leading edge, branches, cells and scales.
// The coverage field determines where each individual point grows in 3D.
function scales() {
  const seed = random(1930);
  const map = document.createElement('canvas');
  map.width = 525;
  map.height = 801;
  const g = map.getContext('2d', { willReadFrequently: true });
  g.translate(22, 400);
  const far =
    'M 6 25 C 90 19 245 -34 306 -26 Q 345 -4 334 43 Q 306 61 320 79 Q 282 91 291 115 Q 255 118 253 151 Q 219 147 208 178 Q 191 196 186 227 C184 246 175 303 152 318 Q155 282 148 250 Q143 213 122 210 Q 91 221 82 192 Q43 200 39 166 Q25 155 32 121 Q10 91 6 25Z';
  const near =
    'M 5 8 C28 -88 104 -200 235 -261 C297 -290 380 -309 451 -335 C469 -342 461 -311 451 -276 Q417 -244 430 -219 Q391 -198 401 -167 Q367 -146 370 -119 Q338 -107 337 -81 Q298 -75 301 -50 Q268 -19 217 -18 C138 -17 118 59 11 42Z';
  function path(d, tone, width = 0) {
    const p = new Path2D(d);
    if (width) {
      g.strokeStyle = tone;
      g.lineWidth = width;
      g.stroke(p);
    } else {
      g.fillStyle = tone;
      g.fill(p);
    }
  }
  function ellipse(x, y, a, b, r, tone) {
    g.beginPath();
    g.ellipse(x, y, a, b, r, 0, Math.PI * 2);
    g.fillStyle = tone;
    g.fill();
  }
  const black = '#fff',
    hole = '#000';
  function pattern(d, upper, tips) {
    g.save();
    g.clip(new Path2D(d));
    path(d, black);
    const x0 = 7,
      y0 = upper ? 7 : 39;
    const rays = tips.map(([x, y]) => Math.atan2(y - y0, x - x0));
    for (let i = 0; i < 3550; i++) {
      let f = seed() * (tips.length - 1.0001),
        j = Math.floor(f),
        d = f - j;
      let a = rays[j] * (1 - d) + rays[j + 1] * d;
      let r1 = seed() ** 1.25 * (upper ? 367 : 206),
        r2 = r1 + seed() ** 1.5 * 100;
      const shift = upper ? -0.00072 : 0.00083;
      const pt = (r) => [
        x0 + r * Math.cos(a + shift * (r - 220)),
        y0 + r * Math.sin(a + shift * (r - 220)),
      ];
      g.beginPath();
      g.moveTo(...pt(r1));
      g.quadraticCurveTo(...pt((r1 + r2) * 0.5), ...pt(r2));
      g.strokeStyle = 'rgba(0,0,0,' + (0.06 + 0.62 * seed()) + ')';
      g.lineWidth = seed() * 1.23;
      g.stroke();
    }
    for (let i = 0; i < tips.length - 1; i++) {
      const [x, y] = tips[i],
        [X, Y] = tips[i + 1];
      const tx = 0.5 * (x + X),
        ty = 0.5 * (y + Y),
        ang = Math.atan2(ty - y0, tx - x0),
        dist = Math.hypot(tx - x0, ty - y0);
      const cx = x0 + (tx - x0) * 0.62,
        cy = y0 + (ty - y0) * 0.62;
      g.save();
      g.translate(cx, cy);
      g.rotate(ang);
      g.scale(dist / 320, 1);
      const a = upper ? 13 : 18,
        b = upper ? 60 : 54;
      let v = g.createLinearGradient(-b * 1.52, 0, b * 0.98, 0);
      v.addColorStop(0, 'rgba(0,0,0,.03)');
      v.addColorStop(0.8, 'rgba(0,0,0,.86)');
      v.addColorStop(1, '#000');
      path(
        'M ' +
          -b * 2.15 +
          ' 0 Q ' +
          b * 0.4 +
          ' ' +
          -a * 1.5 +
          ' ' +
          b +
          ' ' +
          -a * 0.73 +
          ' Q ' +
          b * 1.34 +
          ' 0 ' +
          b * 0.76 +
          ' ' +
          a * 0.78 +
          ' Q 0 ' +
          a +
          ' ' +
          -b * 2.15 +
          ' 0',
        v,
      );
      for (let j = 0; j < 52; j++)
        ellipse(
          -b + seed() * b * 2.15,
          (seed() - 0.5) * a * 1.44,
          0.55 + seed() * 7,
          seed() * 0.97,
          0,
          '#0005',
        );
      g.restore();
      for (let k = 0; k < 2; k++) {
        let u = k ? 0.886 : 0.939;
        const m = x0 + (tx - x0) * u,
          n = y0 + (ty - y0) * u;
        ellipse(m, n, k ? 9 : 4, k ? 5.8 : 3.3, ang, '#000');
        for (let j = 0; j < 14; j++)
          ellipse(m + seed() * 19 - 9, n + seed() * 17 - 8, seed() * 1.8, seed() * 1.35, ang, '#000b');
      }
    }
    for (let [x, y] of tips) {
      const mx = 0.58 * x + (upper ? -35 : 28),
        my = 0.62 * y + (upper ? -22 : 22);
      const spine = 'M' + x0 + ' ' + y0 + ' Q ' + mx + ' ' + my + ' ' + x + ' ' + y;
      path(spine, black, 4);
      path(spine, '#000b', 0.77);
    }
    if (upper) {
      path('M7 6 Q105 -161 283 -232 Q224 -136 149 -98 Q79 -63 7 6Z', '#000b');
      for (let j = 0; j < 20; j++) {
        const t = j / 20;
        path(
          'M6 4 Q131 ' + (-129 - 66 * t) + ' ' + (275 + 100 * t) + ' ' + (-225 - 46 * t),
          '#fffa',
          0.48 + seed() * 0.47,
        );
      }
      for (let j = 0; j < 6; j++) ellipse(394 - 16 * j, -269 + j * 15, 11 - j, 2.1, -0.54, hole);
    } else {
      ellipse(131, 157, 31, 22, 0.95, hole);
      ellipse(134, 157, 23, 17, 1.05, black);
      ellipse(136, 156, 15, 12, 1, hole);
      path('M115 154 Q135 130 153 153', '#000', 3);
    }
    path(d, black, 8);
    path(d, hole, 2.5);
    g.restore();
  }
  pattern(far, false, [
    [332, 9],
    [331, 52],
    [309, 93],
    [282, 130],
    [231, 167],
    [186, 193],
    [148, 213],
    [85, 203],
    [42, 174],
    [26, 123],
  ]);
  pattern(near, true, [
    [447, -328],
    [451, -266],
    [428, -214],
    [398, -168],
    [369, -116],
    [342, -80],
    [297, -41],
    [240, -23],
    [181, -4],
    [135, 30],
  ]);
  const pixels = g.getImageData(0, 0, map.width, map.height).data;
  let array = [];
  function point(x, y, w, b, s, tail = 0) {
    array.push(x, y, w, b, s, tail);
  }
  for (let i = 0; i < 333000; i++) {
    let x = seed() * 510,
      y = seed() * 750 - 390;
    let brightness = pixels[4 * ((Math.floor(y) + 400) * 525 + Math.floor(x) + 22)] / 255;
    if (brightness < seed()) continue;
    const a = seed(),
      wing = seed() > 0.5 ? 1 : -1;
    let f = seed();
    if (f < 0.088 && x > 76) {
      const drift = seed() ** 3 * 74;
      point(
        x + drift * 0.29,
        y + drift * (wing > 0.0 ? 1.29 : 0.84),
        1 + seed() * 1.48,
        seed(),
        wing,
        drift,
      );
    } else point(x, y, 1.03 + a * 2.15, seed(), wing);
  }
  for (let wing of [-1, 1]) {
    for (let j = 0; j < 5400; j++) {
      let y = seed() * 224 - 68;
      let r = 11.8 + 6.6 * Math.cos((y + 10) / 36);
      let w = y < -48 ? 10 : y > 42 ? Math.max(1, 11 - (y - 42) * 0.076) + Math.sin(y * 0.57) : r;
      point(seed() * w, y, 1 + 1.43 * seed(), seed(), wing * 0.1);
    }
    for (let j = 0; j < 470; j++) {
      let f = j / 470;
      point(
        4 + 33 * f + 63 * f * f,
        -56 - 237 * f + 119 * f * f * f,
        1.24 + f * 0.42 + (f > 0.95 ? 2 : 0),
        seed(),
        wing * 0.1,
      );
    }
  }
  return new Float32Array(array);
}
export function init(root, gl) {
  const q = (x) => root.querySelector(x),
    c = q('canvas');
  const u = program(
    gl,
    `
 layout(location=0) in vec3 p;
 layout(location=1) in vec3 attrs;
 uniform vec4 pose;
 uniform vec2 size;
 uniform float saved;
 out float opacity;
 mat2 rotate(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
 void main(){
   float signX=sign(attrs.y), flap=signX<0.?pose.x:pose.y;
   float t=p.x*.0022, k=attrs.x;
   float angle=flap*1.12+t*.27+sin(p.y*.008+t)*.104;
   float drift=attrs.z;
   vec3 pos=vec3(p.x*signX,p.y,0.);
   if(abs(attrs.y)>.5){
     pos.xz=rotate(signX*angle)*pos.xz;
     pos.z+=t*t*(24.-p.y*.11);
     pos.y+=drift*sin(t+pose.x*7.+k)*.33;
     pos.x+=drift*cos(1.+pose.z*7.+k)*.61;
   }else pos.z=12.;
   pos.yz=rotate(.135)*pos.yz;
   pos.xz=rotate(-.145)*pos.xz;
   pos.xy=rotate(-.245+.43*(pose.z-.5))*pos.xy;
   pos.xy*=1./(1.-pos.z*.00028);
   pos.xy+=vec2(-7.+(pose.w-.5)*224.,72.+(pose.z-.5)*82.);
   float scale=min(size.x/1210.,size.y/1035.);
   gl_Position=vec4((pos.xy/size)*vec2(2.,-2.)*scale,0.,1.);
   gl_PointSize=max(.76,p.z*scale*1.14);
   opacity=(.62+.38*k)*(1.-.005*drift);
   opacity*=1.-smoothstep(.94,1.,max(abs(gl_Position.x),abs(gl_Position.y)));
 }`,
    `
 in float opacity;
 uniform float saved;
 out vec4 result;
 void main(){
   float s=length(gl_PointCoord-.5);
   float cov=1.-smoothstep(.24,.5,s);
   result=vec4(mix(vec3(.037,.025,.018),vec3(1.,.959,.86),saved),cov*opacity);
 }`,
  );
  const mesh = scales();
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, mesh, gl.STATIC_DRAW);
  for (let i = 0; i < 2; i++) {
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 24, 12 * i);
  }
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  const pose = new Uint8Array(4),
    a = u('pose'),
    b = u('size'),
    d = u('saved');
  const hex = (bytes) => Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('');
  let saved = null,
    snapTime = -10,
    clock = 0,
    offset = 0,
    roll = 0,
    gx = 0,
    gy = 0,
    dirty = true;
  function capture() {
    saved = pose.slice();
    snapTime = clock;
    dirty = true;
    q('.saved b').textContent = hex(saved);
    q('.freeze span').textContent = 'Capture again';
    q('.reset').disabled = false;
  }
  q('.freeze').onclick = capture;
  c.onclick = capture;
  q('.reset').onclick = () => {
    saved = null;
    snapTime = -10;
    dirty = true;
    q('.saved b').textContent = '—';
    q('.freeze span').textContent = 'Capture';
    q('.reset').disabled = true;
  };
  c.onpointermove = (e) => {
    let r = c.getBoundingClientRect();
    gx = clamp((e.clientX - r.left) / r.width) * 2 - 1;
    gy = clamp((e.clientY - r.top) / r.height) * 2 - 1;
    dirty = true;
  };
  c.onpointerleave = () => {
    gx = gy = 0;
    dirty = true;
  };
  function draw(values, frozen) {
    gl.uniform4f(a, ...Array.from(values, (v) => v / 255));
    gl.uniform1f(d, frozen);
    gl.drawArrays(gl.POINTS, 0, mesh.length / 6);
  }
  return (t, dt) => {
    let resized = fit(c, 1820);
    if (!dirty && !resized && reduced.matches) return;
    clock = t;
    dirty = false;
    const sweep = reduced.matches ? 1 : 1 - Math.exp(-dt * 5);
    offset += (gx - offset) * sweep;
    roll += (gy - roll) * sweep;
    let flight = t - snapTime,
      pulse = Math.exp(-flight * 1.5);
    let move = saved ? (reduced.matches ? 1 : 1 - Math.exp(-flight * 5)) : 0;
    let beat = 0.5 - 0.5 * Math.cos(t * 2.15 + 0.32 * Math.sin(5.1 * t));
    let fold = 0.045 + 0.535 * beat * beat * beat + 0.39 * pulse * Math.sin(flight * 10) ** 2;
    let side = saved && saved[3] >= 128 ? -1 : 1;
    let vals = [
      fold + 0.095 + 0.125 * offset + 0.1 * Math.sin(t * 2.1 + 0.4),
      fold + 0.118 - 0.12 * offset + 0.085 * Math.sin(t * 2.1 - 0.4),
      0.56 + 0.105 * Math.cos(t * 1.37) + roll * 0.21 + 0.21 * side * move,
      0.49 + 0.058 * Math.sin(t * 1.21) + 0.16 * offset + side * move * 0.246,
    ];
    pose.set(vals.map((v) => Math.round(clamp(v) * 255)));
    q('.value').textContent = hex(pose);
    gl.viewport(0, 0, c.width, c.height);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(b, c.width, c.height);
    if (saved) draw(saved, 1);
    draw(pose, 0);
  };
}
