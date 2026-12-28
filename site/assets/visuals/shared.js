const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const clamp = (v, l = 0, h = 1) => Math.min(h, Math.max(l, v));
function random(seed) {
  return () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
}
function svg(paths) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
}
const arrow = svg('<path d="M4 12h16m-7-7 7 7-7 7"/>');
const camera = svg('<path d="M3 7h4l2-3h6l2 3h4v13H3z"/><circle cx="12" cy="13" r="4"/>');
const handle = svg('<path d="M8 7l-5 5 5 5m8-10 5 5-5 5"/>');
const reset = svg('<path d="M4 10a8 8 0 1 1 1.7 7M4 4v6h6"/>');
const icon = svg('<path d="M7 6l-6 6 6 6m10-12 6 6-6 6M14 3l-4 18"/>');
const escape = (s) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
function color(s) {
  return escape(s).replace(
    /\b(fn|return|mut|if|in|for|import|u8|u64|struct|move|push|pop|byteVector|string|snapshot|255|2351)\b/g,
    '<b>$1</b>',
  );
}
function code(name, s) {
  return `<div class="code"><button class="file" aria-haspopup="dialog">${icon}${name}.vel<span>View source ${svg('<path d="M4 20 20 4M5 4h15v15"/>')}</span></button><pre>${color(s.replace(/^    /gm, '  '))}</pre></div>`;
}
function program(gl, vertex, fragment) {
  const prog = gl.createProgram();
  for (const [kind, src] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ]) {
    const s = gl.createShader(kind);
    gl.shaderSource(s, '#version 300 es\nprecision highp float;\n' + src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(prog, s);
    gl.deleteShader(s);
  }
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(prog));
  gl.useProgram(prog);
  const locations = new Map();
  return (name) => {
    if (!locations.has(name)) locations.set(name, gl.getUniformLocation(prog, name));
    return locations.get(name);
  };
}
function fit(canvas, max = 1900) {
  const d = Math.min(
    2,
    Math.max(1.25, devicePixelRatio),
    max / Math.max(1, canvas.clientWidth, canvas.clientHeight),
  );
  const w = Math.max(1, Math.round(canvas.clientWidth * d)),
    h = Math.max(1, Math.round(canvas.clientHeight * d));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
    return true;
  }
  return false;
}
function excerpt(sample, start, n) {
  return sample
    .split('\n')
    .slice(start, start + n)
    .map((l) => l.replace(/^    /, ''))
    .join('\n');
}
function smooth(a, b, rate, dt) {
  return reduced.matches ? b : a + (b - a) * -Math.expm1(-rate * dt);
}
function gridBuffer(gl, a, b) {
  const uv = new Float32Array((a + 1) * (b + 1) * 2),
    ix = new Uint32Array(6 * a * b);
  let j = 0,
    k = 0;
  for (let y = 0; y <= b; y++)
    for (let x = 0; x <= a; x++) {
      uv[j++] = x / a;
      uv[j++] = y / b;
      if (x < a && y < b) {
        let i = y * (a + 1) + x;
        ix[k++] = i;
        ix[k++] = i + a + 1;
        ix[k++] = i + 1;
        ix[k++] = i + 1;
        ix[k++] = i + a + 1;
        ix[k++] = i + a + 2;
      }
    }
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, ix, gl.STATIC_DRAW);
  return ix.length;
}
const glTools = `
 const float PI=3.14159265359;
 float h(float x){return fract(sin(x*327.6831+7.)*43758.545);}
 float noise(vec2 p){vec3 a=fract(vec3(p.xyx)*.1031);a+=dot(a,a.yzx+33.33);return fract((a.x+a.y)*a.z);}
 mat2 R(float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c);}
`;
function pointerCoords(e, c) {
  const b = c.getBoundingClientRect();
  return [clamp((e.clientX - b.left) / b.width), clamp((e.clientY - b.top) / b.height)];
}
function sizeGL(canvas, gl, u, n = 2000) {
  fit(canvas, n);
  const w = canvas.width,
    h = canvas.height,
    m = Math.min(w, h);
  gl.viewport(0, 0, w, h);
  gl.uniform2f(u('aspect'), m / w, m / h);
}
function aim(c) {
  let a = { x: 0, y: 0 };
  c.onpointermove = (e) => {
    let [x, y] = pointerCoords(e, c);
    a.x = x * 2 - 1;
    a.y = y * 2 - 1;
  };
  c.onpointerleave = () => {
    a.x = a.y = 0;
  };
  return a;
}
const plus = svg('<path d="M4 12h16M12 4v16"/>'),
  minus = svg('<path d="M4 12h16"/>');

export {
  reduced,
  clamp,
  random,
  svg,
  arrow,
  camera,
  handle,
  reset,
  color,
  code,
  program,
  fit,
  excerpt,
  smooth,
  gridBuffer,
  glTools,
  pointerCoords,
  sizeGL,
  aim,
  plus,
  minus,
};
