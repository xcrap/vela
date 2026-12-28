'use strict';

const $ = selector => document.querySelector(selector);
const tabs = new Map([
  ['apps', 'Applications'], ['blood', 'Blood 41'], ['web', 'Web'],
  ['kernels', 'Kernels'], ['bvr', 'BVR CPU'], ['compiler', 'Compiler'],
  ['versions', 'Previous build'],
]);
const precision = new Intl.NumberFormat('en-US', {maximumSignificantDigits: 6});
const percent = new Intl.NumberFormat('en-US', {
  style: 'percent', signDisplay: 'exceptZero', minimumFractionDigits: 2, maximumFractionDigits: 2,
});
const comparison = (value, baseline) => percent.format(value / baseline - 1);
const incomplete = row => row.leads
  ? row.leads.includes(false)
  : row.v.some(pair => pair.some(verdict => verdict !== 'win'));

function link(parent, key, label) {
  const a = document.createElement('a');
  a.href = '#' + key;
  a.textContent = label;
  parent.append(a);
  return a;
}

function overview(suites) {
  const items = [
    ['blood', 'led all four runs'], ['apps', 'app wins twice'],
    ['web', 'web wins twice'], ['kernels', 'kernel wins twice'],
  ];
  for (const [key, description] of items) {
    const rows = suites[tabs.get(key)];
    const total = key === 'blood' ? rows.length : rows.length * 2;
    const wins = key === 'blood' ? rows.filter(row => !incomplete(row)).length :
      rows.reduce((count, row) => count + [0,1].filter(i => row.v.every(v => v[i] === 'win')).length, 0);
    const a = link($('#scores'), key, '');
    const score = document.createElement('b');
    const denominator = document.createElement('small');
    denominator.textContent = ' / ' + total;
    score.append(String(wins), denominator);
    const name = document.createElement('span');
    name.textContent = description + ' ↘';
    a.append(score, name);
  }
}

function timeCells(tr, values, emphasis) {
  const max = Math.max(...values);
  values.forEach((value, i) => {
    const td = tr.insertCell();
    td.className = 'time' + (i === emphasis ? ' vela' : '');
    td.style.setProperty('--fill', (max ? 95 * value / max : 0) + '%');
    td.textContent = precision.format(value);
  });
}

function resultCells(tr, row, pass) {
  const times = row.times[pass];
  timeCells(tr, times, 0);
  for (const [i, baseline] of times.slice(1).entries()) {
    const cell = tr.insertCell();
    if (row.leads) {
      cell.className = times[0] < baseline ? 'win' : times[0] > baseline ? 'loss' : 'open';
      cell.textContent = comparison(times[0], baseline);
    } else {
      const verdict = row.v[pass][i];
      cell.className = verdict === 'inconclusive' ? 'open' : verdict;
      cell.textContent = {win:'Win', loss:'Loss', inconclusive:'Inconclusive'}[verdict];
    }
  }
}

function buildCells(tr, row, phase) {
  const compiler = row[phase];
  const baseline = compiler ? compiler.baselineMs : row.previousMs;
  const current = compiler ? compiler.stage1Ms : row.currentMs;
  const {faster, pairs} = compiler || row;
  timeCells(tr, [baseline, current], 1);
  tr.insertCell().textContent = comparison(current, baseline);
  tr.insertCell().textContent = faster + ' / ' + pairs;
  if (!compiler) tr.insertCell().textContent = row.identical ? 'Identical' : 'Changed';
}

function render(data, key) {
  const title = tabs.get(key);
  const suite = data.suites[title];
  const rows = suite || data[key];
  const phase = $('#pass').value;
  const query = $('#filter').value.trim().toLowerCase();
  const pass = Number(phase);
  const elapsed = key === 'blood';
  const keep = row => row.name.toLowerCase().includes(query) &&
    (!suite || !$('#gaps').checked || incomplete(row));
  const results = rows.filter(keep);
  const columns = suite
    ? ['Workload', 'Vela', 'Blood', 'Rust', 'vs Blood', 'vs Rust']
    : ['Workload', phase === 'seed' ? 'Rust seed' : 'Previous', 'Stage 1', 'Change', 'Faster pairs'];
  if (key === 'versions') columns.push('Executable');
  const head = $('thead');
  head.replaceChildren();
  const tr = head.insertRow();
  for (const text of columns) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.textContent = text;
    tr.append(th);
  }
  $('tbody').replaceChildren();
  for (const row of results) {
    const tr = $('tbody').insertRow();
    const name = document.createElement('th');
    name.scope = 'row';
    name.textContent = row.name;
    tr.append(name);
    if (suite) resultCells(tr, row, pass);
    else buildCells(tr, row, phase);
    for (let i = 1; i < columns.length; ++i) tr.cells[i].dataset.column = columns[i];
  }
  $('table').hidden = !results.length;
  $('#empty').hidden = !!results.length;
  const metric = suite ? data.metrics[title] + ' · ' + data.timeUnit : 'CPU time · ms';
  $('caption').textContent = metric + ' · Shorter bars are faster within a row.';
  let note;
  if (elapsed) {
    const count = rows.filter(row => row.leads[pass]).length;
    note = count + ' of ' + rows.length + ' led both rivals in run ' + (pass + 1);
  } else if (suite) {
    const scores = rows.flatMap(row => row.v[pass]);
    const n = v => scores.filter(x => x === v).length;
    note = n('win') + ' wins · ' + n('inconclusive') + ' inconclusive · ' + n('loss') + ' losses';
  } else {
    note = key === 'compiler' ? 'Prebuilt compiler drivers · 40 pairs per comparison' : 'Applications and web workers · 40 or 160 pairs';
  }
  $('#status').textContent = note + (results.length !== rows.length ? ' · Showing ' + results.length + ' of ' + rows.length + ' rows' : '');
  $('#reading').textContent = elapsed
    ? 'Negative means Vela finished sooner. These elapsed-time rankings are descriptive. All 41 answers matched on every run.'
    : suite
    ? 'Each verdict compares Vela with one rival. A lower median alone does not establish a win. The totals cover the full run.'
    : key === 'compiler'
    ? 'Negative means stage 1 used less CPU. The first two runs compare it with the previous build. The seed comparison is a separate set of measurements.'
    : 'Negative means the measured build used less CPU. Identical executables show run-to-run variation. The four-worker recheck split 80 pairs each way.';
}

function dashboard(data) {
  overview(data.suites);
  for (const run of data.followup.runs) {
    const item = document.createElement('li');
    item.textContent = run.wins + '/' + run.pairs + ' strict CPU wins and ' +
      run.leads + '/' + run.total + ' elapsed leads.' +
      (run.other.length ? ' Remaining workloads included ' + run.other.join(', ') + '.' : '');
    $('#followup').append(item);
  }
  const nav = $('#suites');
  let active;
  function refresh() { render(data, active); }
  function select(key) {
    active = key;
    for (const a of nav.children) {
      if (a.hash === '#' + key) a.setAttribute('aria-current','page');
      else a.removeAttribute('aria-current');
    }
    const rows = data.suites[tabs.get(key)];
    const options = rows ? rows[0].times.map((_, i) => new Option(String(i+1), String(i))) :
      [new Option('Previous · 1','previous'), new Option('Previous · 2','repeat'), new Option('Rust seed','seed')];
    $('#choose').hidden = key === 'versions';
    $('#choose-label').textContent = rows ? 'Run' : 'Compare';
    $('#pass').replaceChildren(...options);
    $('#limit').hidden = !rows;
    $('#filter').value = '';
    $('#gaps').checked = false;
    $('.scroll').scrollLeft = 0;
    refresh();
  }
  function route() {
    const key = location.hash.slice(1);
    if (tabs.has(key)) {
      select(key);
      $('#explore').scrollIntoView();
    } else if (!active || !key) select('apps');
  }
  for (const [key, name] of tabs) link(nav, key, name);
  for (const a of document.querySelectorAll('#scores a,#suites a')) {
    a.addEventListener('click', () => { if (location.hash === a.hash) route(); });
  }
  for (const id of ['#filter','#pass','#gaps']) $(id).addEventListener('input',refresh);
  $('#reset').onclick = () => {
    $('#filter').value = '';
    $('#gaps').checked = false;
    refresh();
    $('#filter').focus();
  };
  window.addEventListener('hashchange', route);
  route();
}

fetch('data.json').then(response => {
  if (!response.ok) throw new Error('Could not read the benchmark snapshot');
  return response.json();
}).then(dashboard).catch(error => {
  console.error(error);
  $('#status').textContent = 'The benchmark data could not load. Reload the page or download the JSON file.';
  $('.tools').hidden = true;
});
