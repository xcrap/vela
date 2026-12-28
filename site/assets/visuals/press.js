import {
  clamp,
  svg,
  reset,
  code,
  program,
  smooth,
  gridBuffer,
  glTools,
  pointerCoords,
  sizeGL,
  plus,
  minus,
} from './shared.js';
export const name = 'press';
export const sample = `fn raisePin(mut row: u8[], x: u64) {
    if x < row.len {
        row[x] = 255
    }
}

fn main() {
    row = bytes(4)
    raisePin(mut row, 2)
    raisePin(mut row, 4)
    for pin in row {
        print(pin)
    }
}`;
export const output = `0
0
255
0`;
export const note =
  'Each pin stores one byte. The check ignores position 4 in a four-byte row. The browser applies this rule to a 65 by 65 grid.';
export function view() {
  return `<div class="vDemo" id="press">
 <article><div class="tag">Bounds checks</div>
 <h3>Leave a <br>mark<em>.</em></h3>
 <p class="demoText">Draw across the pins. Each pin stores one byte. A bounds check keeps every stroke on the board.</p>
 ${code('press', sample.split('\n\n')[0])}
 <div class="demoActions"><button class="btn clean">Clear board ${svg('<path d="M5 19h14M3 13l9-10 8 7-8 9H9zM8 8l8 7"/>')}</button><button class="reset" aria-label="Restore Vela flame">${reset}</button></div>
 </article>
 <figure><canvas tabindex="0" aria-label="Draw or erase a stroke. Use arrow keys to move and space to press."></canvas>
 <figcaption><span>Raised <i></i></span><div class="pinTools"><button aria-pressed="true" class="draw">${plus} Raise</button><button aria-pressed="false" class="erase">${minus} Lower</button></div></figcaption></figure>
 </div>`;
}
// Retain the drawing when switching tabs without keeping another GPU context alive.
let board;
export function init(root, gl) {
  const q = (x) => root.querySelector(x),
    c = q('canvas');
  const N = 65,
    M = (N - 1) / 2,
    total = N * N;
  const logo = new Path2D(
    'M446 169C466 253 392 296 337 365C311 397 299 428 299 461C299 552 389 633 481 633C567 633 659 550 659 447C659 379 631 326 588 281C594 309 575 343 548 361C568 275 509 211 446 169Z M367 388H429.5L481.5 511L533.5 388H596L510 570.5H453Z',
  );
  const ctx = document.createElement('canvas').getContext('2d');
  const target = board ?? new Uint8Array(total),
    values = new Float32Array(total),
    heights = new Float32Array(total);
  let draw = true,
    drag = false,
    prev = null,
    px = 0,
    py = 0,
    hover = false,
    key = false,
    raised = 0;
  function setDraw(mode) {
    draw = mode;
    q('.draw').setAttribute('aria-pressed', mode);
    q('.erase').setAttribute('aria-pressed', !mode);
  }
  function update() {
    raised = 0;
    for (let i = 0; i < total; i++) if (target[i]) raised++;
    q('figcaption i').textContent =
      raised.toLocaleString('en-US') + ' / ' + total.toLocaleString('en-US');
    q('.clean').disabled = raised === 0;
  }
  function init() {
    for (let j = 0; j < N; j++)
      for (let i = 0; i < N; i++)
        target[j * N + i] = ctx.isPointInPath(logo, (i - M) * 9.4 + 479, (j - M) * 9.4 + 398, 'evenodd')
          ? 255
          : 0;
    update();
    setDraw(true);
  }
  if (board) update();
  else init();
  board = target;
  q('.clean').onclick = () => {
    target.fill(0);
    setDraw(true);
    update();
  };
  q('.reset').onclick = init;
  q('.erase').onclick = () => setDraw(false);
  q('.draw').onclick = () => setDraw(true);
  const u = program(
    gl,
    glTools +
      `
 layout(location=0) in vec2 st;
 layout(location=1) in vec4 detail;
 uniform vec2 aspect;
 uniform vec2 rotation;
 out vec3 color;
 out float radius;
 void main(){
   float k=float(gl_InstanceID);
   vec2 xy=vec2(mod(k,65.),floor(k/65.))-32.;
   float a=st.x*2.*PI;
   vec2 side=vec2(cos(a),sin(a));
   float width=.462;float level=st.y*4.;
   float z=detail.x;
   float light=detail.z;
   float tone=detail.y;
   float focus=detail.w;
   vec3 base=mix(vec3(.951,.932,.892),vec3(1.,.303,.042),tone);
   vec3 high=mix(vec3(1.,.996,.98),vec3(1.,.57,.156),tone);
   float illum=dot(side,vec2(-.66,-.75))*.5+.5;
   vec3 shaft=mix(vec3(.32,.27,.25),base,smoothstep(.03,.93,illum));
   shaft=mix(shaft,vec3(.23,.021,.0)+vec3(.85,.21,.03)*illum,tone);
   if(level<.5){z=-4.;color=shaft*.28;}
   else if(level<1.5){z-=.12;color=shaft*.86+pow(illum,7.)*.14;}
   else if(level<2.5){width*=.934;z-=.033;color=mix(shaft,high,.43+.45*illum);}
   else{width*=level>3.5?0.:.765;color=base+vec3(.05,.057,.063)*(.53+illum)*(.945-tone*.4);}
   color*=1.-.60*light;
   if(level>1.5)color=mix(color,high,.34*focus);
   radius=length(xy/32.);
   vec2 p=R(rotation.x)*(xy+side*width);
   float d=p.y*sin(rotation.y)+z*cos(rotation.y);
   vec2 proj=vec2(p.x,-p.y*cos(rotation.y)+z*sin(rotation.y));
   gl_Position=vec4((proj*vec2(.032)+vec2(0.,-.018))*aspect,-d*.022,1.);
 }`,
    glTools +
      `
 in vec3 color;
 in float radius;
 out vec4 result;
 void main(){
   vec3 col=color+.027*(noise(gl_FragCoord.xy)-.5);
   result=vec4(col,1.);
 }`,
  );
  const cells = gridBuffer(gl, 14, 4),
    detail = new Float32Array(total * 4);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, detail.byteLength, gl.DYNAMIC_DRAW);
  gl.enableVertexAttribArray(1);
  gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 0, 0);
  gl.vertexAttribDivisor(1, 1);
  gl.enable(gl.DEPTH_TEST);
  let angle = -0.236,
    tip = 0.677;
  function brush(x, y) {
    let r = 2.1;
    for (let j = Math.ceil(y - r); j <= y + r; j++)
      for (let i = Math.ceil(x - r); i <= x + r; i++) {
        if (i >= 0 && i < N && j >= 0 && j < N && (i - x) ** 2 + (j - y) ** 2 < r * r)
          target[i + j * N] = draw ? 255 : 0;
      }
  }
  function pointer(e) {
    key = false;
    hover = true;
    const [x, y] = pointerCoords(e, c),
      w = c.clientWidth,
      h = c.clientHeight,
      m = Math.min(w, h);
    let X = ((2 * x - 1) * w) / m / 0.032,
      Y = (((2 * y - 1) * h) / m - 0.018) / 0.032;
    const toPanel = (z) => {
      const b = (Y + z * Math.sin(tip)) / Math.cos(tip);
      return [Math.cos(angle) * X + Math.sin(angle) * b, Math.cos(angle) * b - Math.sin(angle) * X];
    };
    [px, py] = toPanel(draw ? 0 : 6.25);
    if (drag) {
      const n = prev ? Math.ceil(Math.hypot(px - prev[0], py - prev[1])) : 0;
      for (let j = 1; j < n; j++)
        brush(M + prev[0] + ((px - prev[0]) * j) / n, M + prev[1] + ((py - prev[1]) * j) / n);
      brush(px + M, py + M);
      update();
      prev = [px, py];
    }
  }
  c.onpointermove = pointer;
  c.onpointerdown = (e) => {
    drag = true;
    c.setPointerCapture(e.pointerId);
    pointer(e);
  };
  c.onlostpointercapture = () => {
    drag = false;
    prev = null;
  };
  c.onpointerleave = () => (hover = false);
  c.onkeydown = (e) => {
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', ' '].includes(e.key)) return;
    e.stopPropagation();
    e.preventDefault();
    key = true;
    hover = true;
    px = clamp(Math.round(px) + (e.key === 'ArrowRight') - (e.key === 'ArrowLeft'), -M, M);
    py = clamp(Math.round(py) + (e.key === 'ArrowDown') - (e.key === 'ArrowUp'), -M, M);
    if (e.key === ' ') {
      brush(M + px, M + py);
      update();
    }
  };
  c.onblur = () => {
    if (key) hover = false;
  };
  let first = true;
  return (t, dt) => {
    sizeGL(c, gl, u);
    if (!hover) {
      angle = -0.236 + 0.061 * Math.sin(t * 0.51);
      tip = 0.667 + 0.043 * Math.sin(t * 0.72);
    }
    for (let j = 0; j < N; j++)
      for (let i = 0; i < N; i++) {
        let k = i + j * N;
        let active = hover ? Math.exp(-((i - M - px) ** 2 + (j - M - py) ** 2) * 0.164) : 0;
        values[k] = first ? target[k] / 255 : smooth(values[k], target[k] / 255, 15, dt);
        let wave = Math.sin(Math.hypot(i - 18, j - 7) * 0.4 - t * 1.9);
        heights[k] = values[k] * 6.25 + wave * (0.31 + 0.46 * values[k]) + active * 1.23;
        detail[k * 4 + 3] = active;
      }
    first = false;
    for (let j = 0; j < N; j++)
      for (let i = 0; i < N; i++) {
        let k = i + j * N;
        let shade = 0;
        for (let d = 1; d <= Math.min(i, j, 7); d++) {
          let m = k - d * (N + 1);
          shade += clamp((heights[m] - heights[k] - d * 0.66) * 0.41) * 0.19;
        }
        detail[k * 4] = heights[k];
        detail[k * 4 + 1] = values[k];
        detail[k * 4 + 2] = clamp(shade);
      }
    gl.uniform2f(u('rotation'), angle, tip);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, detail);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.drawElementsInstanced(gl.TRIANGLES, cells, gl.UNSIGNED_INT, 0, total);
  };
}
