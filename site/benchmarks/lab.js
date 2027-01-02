'use strict';
const reports = 'https://github.com/xcrap/vela/blob/main/bench/results/v0.9-linux-streaming/public/';
const categories = document.getElementById('groups');
const results = document.getElementById('results');
const format = new Intl.NumberFormat('en-US', {maximumFractionDigits: 3});
const integer = new Intl.NumberFormat('en-US');
const code = n => String(n).padStart(2,'0');
const widths = (el,property,n,max) => el.style.setProperty(property,(n * 100 / max) + '%');

function item(parent,tag,className,value) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (value !== undefined) el.textContent = value;
  parent.append(el);
  return el;
}

function rowChart(parent,row,n,alternate,size) {
  const box = item(parent,'article','case');
  const label = item(box,'div');
  item(label,'span','label','/ ' + code(n + 1));
  item(label,'h3','',row.name);
  item(label,'p','',row.detail);
  const bytes = size && alternate;
  const samples = !size && alternate;
  const show = v => size ? integer.format(v) + ' B' : format.format(v) + ' ms';
  const values = row.series.map(s => bytes ? s.raw : s.value);
  const max = samples ? Math.max(...row.series.flatMap(s=>s.samples)) : Math.max(...values);
  const best = Math.min(...values);
  const leader = row.series.filter((s,i)=>values[i] === best).map(s=>s.label).join(' + ');
  item(label,'span','rank', (size ? 'Smallest' : 'Lowest median') + ' · ' + leader);
  const diff = item(label,'details','compare');
  item(diff,'summary','',row.series[0].label + ' vs others');
  row.series.slice(1).forEach((other,i)=>{
    const pct = (values[0] / values[i+1] - 1) * 100;
    const sign = pct > 0 ? '+' : pct < 0 ? '−' : '';
    const delta = Math.abs(pct);
    const magnitude = delta && delta < 0.1 ? '<0.1' : delta.toFixed(1);
    const pair = item(diff,'div','pair');
    item(pair,'span','',other.label);
    item(pair,'span','',sign + magnitude + '%');
  });
  const chart = item(box,'div','chart');
  for (const [i,s] of row.series.entries()) {
    const line = item(chart,'div','metric');
    item(line,'span','',s.label);
    const track = item(line,'div','track');
    track.setAttribute('aria-hidden','true');
    const value = values[i];
    if (samples) {
      for (const sample of s.samples) {
        const point = item(track,'i','dot');
        point.title = show(sample);
        widths(point,'--pos',sample,max);
      }
      widths(item(track,'i','tick'),'--pos',value,max);
    } else {
      widths(item(track,'i','fill'),'--width',value,max);
    }
    item(line,'span','value',show(value));
    if (samples) {
      item(line,'span','extent',s.samples.length + ' runs · ' +
        show(Math.min(...s.samples)) + ' – ' + show(Math.max(...s.samples)));
    }
  }
}

function arrowKeys(container) {
  [...container.children].forEach((button,i) => {
    button.onkeydown = event => {
      const index = {ArrowRight:i+1,ArrowLeft:i-1,Home:0,End:container.children.length-1}[event.key];
      if (index === undefined) return;
      event.preventDefault();
      const neighbor = container.children[(index + container.children.length) % container.children.length];
      neighbor.focus();
      neighbor.click();
    };
  });
}

function render(groups) {
  let selected, alternate = false;
  function show(next) {
    selected = next;
    alternate = false;
    const suite = groups[next];
    const size = suite.id === 'size';
    for (const [i,el] of [...categories.children].entries()) {
      el.setAttribute('aria-pressed',String(i===next));
    }
    results.replaceChildren();
    const header = item(results,'div','panel-head');
    const title = item(header,'div');
    const heading = item(title,'h2','',suite.title);
    heading.setAttribute('aria-live','polite');
    item(title,'p','',suite.description);
    const chooser = item(header,'div','switch');
    chooser.setAttribute('role','group');
    chooser.setAttribute('aria-label',size ? 'File size' : 'Timing view');
    const rows = item(results,'div');
    const caption = item(results,'div','caption');
    const note = item(caption,'span');
    const link = item(caption,'a','','Source data ↗');
    link.href = reports + suite.report;
    function draw() {
      [...chooser.children].forEach((el,i)=>el.setAttribute('aria-pressed', String(Boolean(i)===alternate)));
      rows.replaceChildren();
      suite.rows.forEach((row,i)=>rowChart(rows,row,i,alternate,size));
      note.textContent = size ? (alternate ? 'Uncompressed bytes' : 'gzip −9 −n · bytes') :
        (alternate ? 'Yellow tick = median · dots = runs' : 'Median elapsed time · milliseconds');
    }
    (size ? ['Gzip','Raw'] : ['Median','Samples']).forEach((label,i)=>{
      item(chooser,'button','',label).onclick = () => { alternate = Boolean(i); draw(); };
    });
    draw();
  }
  groups.forEach((group,i)=>{
    const button = categories.children[i];
    if (button.id !== group.id) throw Error('Unexpected category');
    button.onclick = () => {
      if (i !== selected) show(i);
      history.replaceState(null,'','#'+group.id);
    };
  });
  arrowKeys(categories);
  const fromHash = () => groups.findIndex(g=>'#'+g.id === location.hash);
  window.addEventListener('hashchange',()=> { if (fromHash()>=0) show(fromHash()); });
  show(fromHash()>=0 ? fromHash() : groups.findIndex(g=>g.id === 'json'));
}

// Keep the full table readable without JavaScript and on direct links.
function prepareRivals() {
  const picker = document.getElementById('rival-picker');
  const rows = [...document.querySelectorAll('#speed [data-result]')];
  picker.className = 'switch';
  const filters = [['all','All'],['behind','Trailing'],['ahead','Leading'],
                   ['blood','Behind Blood'],['rust','Behind Rust'],['twice','Led twice'],['last','Trailed twice']];
  if (rows.some(row => row.dataset.result === 'tied')) filters.push(['tied','Tied']);
  function matches(row,key) {
    if (key === 'blood' || key === 'rust') return row.hasAttribute('data-behind-' + key);
    if (key === 'last') return row.hasAttribute('data-trailed-twice');
    if (key === 'twice') return row.hasAttribute('data-led-twice');
    return key === 'all' || row.dataset.result === key;
  }
  const body = document.querySelector('#speed tbody');
  const column = document.querySelector('#speed thead th:last-child');
  const original = new Map(rows.map(row => [row,row.lastElementChild.textContent]));
  const labels = {blood:'Blood',rust:'Rust'};
  function select(key) {
    const rival = labels[key];
    column.textContent = rival ? 'vs ' + rival : 'Vela gap';
    // Always sort on the original medians, even when the displayed times round to a tie.
    const gap = row => Number(row.getAttribute('data-behind-' + key));
    const ordered = rival ? [...rows].sort((a,b) => gap(b) - gap(a)) : rows;
    for (const row of ordered) {
      row.hidden = !matches(row,key);
      const pct = rival ? gap(row) * 100 : 0;
      row.lastElementChild.textContent = pct ? '+' + (pct < 0.05 ? '<0.1' : pct.toFixed(1)) + '%' : original.get(row);
      body.append(row);
    }
    for (const button of picker.children) button.setAttribute('aria-pressed',String(button.value === key));
  }
  for (const [key,label] of filters) {
    const count = rows.filter(row => matches(row,key)).length;
    const button = item(picker,'button','',label + ' ' + count);
    button.value = key;
    button.setAttribute('aria-controls','speed');
    button.onclick = () => {
      select(key);
      if (document.getElementById(location.hash.slice(1))?.hidden) {
        history.replaceState(null,'','#builds');
      }
    };
  }
  arrowKeys(picker);
  select('all');
  function reveal() {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.matches('#speed [data-result], #speed, #builds, #repeat, #writing, #streams, #stream-repeat, #batch-repeat')) {
      if (target.hidden) select('all');
      if (target.matches('details')) target.open = true;
      target.scrollIntoView();
    }
  }
  window.addEventListener('hashchange',reveal);
  return reveal;
}

function prepareJSON(key, measure, absolute, relative) {
  const picker = document.getElementById(key + '-picker');
  const tables = [...document.querySelectorAll('#' + key + ' table[aria-describedby]')];
  const units = tables.map(table => document.getElementById(table.getAttribute('aria-describedby')));
  const rows = tables.flatMap(table => [...table.querySelectorAll('tbody tr')]);
  picker.className = 'switch';
  const labels = [measure,'vs Blood','vs Rust'];
  function show(index) {
    for (const row of rows) {
      const cells = row.querySelectorAll('[data-cost]');
      const base = Number(cells[index].dataset.cost);
      for (const cell of cells) {
        const value = Number(cell.dataset.cost);
        cell.textContent = index ? (value / base).toFixed(3) + '×' : value.toFixed(4);
      }
    }
    [...picker.children].forEach((button,i) => button.setAttribute('aria-pressed',String(i === index)));
    const caption = index ? relative + ' ' + labels[index] + ' at 1× · lower is better'
      : absolute + ' · lower is better';
    for (const unit of units) unit.textContent = caption;
  }
  labels.forEach((label,i) => {
    const button = item(picker,'button','',label);
    button.setAttribute('aria-controls',tables.map(table => table.id).join(' '));
    button.onclick = () => show(i);
  });
  arrowKeys(picker);
  show(0);
}

prepareJSON('streams', 'ms/pass', 'Elapsed ms per pass', 'Elapsed time');
prepareJSON('writing', 'CPU ns/B', 'CPU ns per input byte', 'CPU cost');
const revealRival = prepareRivals();

fetch('lab.json').then(response=>{
  if (!response.ok) throw Error(response.statusText);
  return response.json();
}).then(groups=>{
  render(groups);
  revealRival();
}).catch(()=>{
  results.textContent = 'The charts could not load. ';
  item(results,'a','','Open the measured results ↗').href =
    'https://github.com/xcrap/vela/tree/main/bench/results/v0.9-linux-streaming';
  revealRival();
});
