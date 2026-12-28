import { color, svg, reduced } from './shared.js';

import * as bloom from './bloom.js';
import * as invert from './invert.js';
import * as relief from './relief.js';
import * as echo from './echo.js';
import * as alloy from './alloy.js';
import * as drift from './drift.js';
import * as press from './press.js';

// Resolve all tab modules with the page. Only the visible scene needs a GPU context.
const scenes = { bloom, invert, relief, echo, alloy, drift, press };
const section = document.querySelector('#visuals');
const stage = section.querySelector('#visualStage');
const tabs = section.querySelector('.visualTabs');
const buttons = [...tabs.querySelectorAll('[role=tab]')];
const line = tabs.querySelector('i');
const dialog = document.createElement('dialog');
dialog.id = 'visualSource';
dialog.setAttribute('aria-labelledby', 'sourceName');
document.body.append(dialog);

function source({ name, note, sample, output }) {
  dialog.innerHTML = `
    <div class="sourceHead">
      <h2 id="sourceName">${name}.vel</h2>
      <button class="copySample">Copy</button>
      <a href="data:text/plain;charset=utf-8,${encodeURIComponent(sample + '\n')}" download="${name}.vel">Download ${svg('<path d="M12 3v13m-6-6 6 6 6-6M3 19v2h18v-2"/>')}</a>
      <button aria-label="Close source" autofocus>${svg('<path d="m5 5 14 14m0-14L5 19"/>')}</button>
    </div>
    <div class="sourceBody">
      <p>${note}</p>
      <pre tabindex="0">${color(sample)}</pre>
      <h3>Sample output · Vela 0.6.0-dev</h3>
      <pre tabindex="0">${output}</pre>
      <p>Recorded on Apple Silicon. The interactive illustration runs in the browser with WebGL 2.</p>
    </div>`;
  dialog.querySelector('[aria-label]').onclick = () => dialog.close();
  const copy = dialog.querySelector('.copySample');
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(sample + '\n');
      copy.textContent = 'Copied';
    } catch {
      const selection = getSelection();
      selection.selectAllChildren(dialog.querySelector('pre'));
      copy.textContent = 'Selected';
    }
  };
  dialog.showModal();
  schedule();
}
dialog.onclick = (e) => {
  if (e.target === dialog) dialog.close();
};
dialog.onclose = () => schedule();

let active, outgoing, transition, requested;
let pending = 0;
let visible = false,
  frame = 0,
  last = 0;

function schedule() {
  cancelAnimationFrame(frame);
  last = 0;
  if (visible && !document.hidden && !dialog.open && active?.paint)
    frame = requestAnimationFrame(render);
}
function render(now) {
  const dt = last ? Math.min((now - last) / 1000, 0.07) : 0;
  last = now;
  if (!reduced.matches) active.time += dt;
  active.paint(active.time, dt);
  if (!reduced.matches) frame = requestAnimationFrame(render);
}
function underline() {
  const button = requested || buttons[0];
  line.style.width = button.offsetWidth + 'px';
  line.style.transform = 'translateX(' + button.offsetLeft + 'px)';
}
function finish() {
  transition?.cancel();
  transition = null;
  if (outgoing) {
    outgoing.root.remove();
    outgoing.gl?.getExtension('WEBGL_lose_context')?.loseContext();
    outgoing = null;
  }
}
function select(button) {
  requested = button;
  for (const other of buttons) {
    other.setAttribute('aria-selected', String(other === button));
    other.tabIndex = other === button ? 0 : -1;
  }
  stage.setAttribute('aria-labelledby', button.id);
  underline();
  // Coalesce rapid keyboard or pointer selections before allocating the next canvas.
  cancelAnimationFrame(pending);
  pending = requestAnimationFrame(() => show(button));
}
function fallback(root, example) {
  root.querySelector('.demoActions, .read')?.remove();
  root.querySelector('figure').innerHTML = `<div class="visualOutput">
    <strong>Sample output</strong>
    <pre>${example.output}</pre>
    <p>Enable WebGL 2 to interact with this example.</p></div>`;
}
function show(button) {
  if (active?.button === button) return;
  const { scene, tone } = button.dataset;
  const example = scenes[scene];

  finish();
  outgoing = active;
  if (outgoing) outgoing.root.inert = true;
  else stage.replaceChildren();
  section.dataset.tone = tone;
  stage.insertAdjacentHTML('beforeend', example.view());
  const root = stage.lastElementChild;
  root.dataset.tone = tone;
  root.querySelector('.file').onclick = () => source(example);
  const canvas = root.querySelector('canvas');
  const gl = canvas.getContext('webgl2', {
    alpha: !['alloy', 'invert'].includes(scene),
    antialias: ['press', 'bloom', 'relief'].includes(scene),
    premultipliedAlpha: scene !== 'relief',
    powerPreference: 'low-power',
  });
  active = { root, button, gl, time: 0 };
  if (gl) {
    try {
      active.paint = example.init(root, gl);
      active.paint(0, 0);
    } catch (e) {
      console.error(e);
      active.paint = null;
    }
    canvas.addEventListener(
      'webglcontextlost',
      () => {
        if (active.root !== root) return;
        active.paint = null;
        schedule();
        fallback(root, example);
      },
      { once: true },
    );
  }
  if (!active.paint) fallback(root, example);
  // Keep the old frame stationary under the new scene's diagonal wipe.
  if (outgoing && !reduced.matches && visible) {
    const right = buttons.indexOf(button) > buttons.indexOf(outgoing.button);
    const start = right
      ? 'polygon(100% 0,108% 0,108% 100%,108% 100%)'
      : 'polygon(-8% 0,0 0,-8% 100%,-8% 100%)';
    transition = root.animate(
      [{ clipPath: start }, { clipPath: 'polygon(-8% 0,108% 0,108% 100%,-8% 100%)' }],
      { duration: 480, easing: 'cubic-bezier(.45,.02,.14,1)' },
    );
    const wipe = transition;
    wipe.onfinish = () => {
      if (wipe === transition) finish();
    };
  } else finish();
  schedule();
}

for (const button of buttons) button.onclick = () => select(button);
tabs.onkeydown = (e) => {
  const i = buttons.indexOf(e.target);
  const n = buttons.length;
  const index = { ArrowRight: (i + 1) % n, ArrowLeft: (i + n - 1) % n, Home: 0, End: n - 1 }[e.key];
  if (index == null) return;
  e.preventDefault();
  buttons[index].focus({ preventScroll: true });
  select(buttons[index]);
};
const resize = new ResizeObserver(() => {
  underline();
  schedule();
});
resize.observe(stage);
resize.observe(tabs);
new IntersectionObserver(
  ([entry], observer) => {
    if (!entry.isIntersecting) return;
    observer.disconnect();
    if (!requested) select(buttons[0]);
  },
  { rootMargin: '540px 0px' },
).observe(section);
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  schedule();
}).observe(stage);
document.addEventListener('visibilitychange', schedule);
reduced.addEventListener('change', () => {
  finish();
  schedule();
});
for (const event of ['pointermove', 'pointerout', 'click', 'input', 'keydown', 'focusout']) {
  stage.addEventListener(
    event,
    () => {
      if (reduced.matches) schedule();
    },
    { capture: true },
  );
}
