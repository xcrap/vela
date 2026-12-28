const filters = document.querySelector('.filters');
const buttons = [...filters.querySelectorAll('button')];
const builds = [...document.querySelectorAll('.build')];
const updates = [...document.querySelectorAll('article')];

function display(area) {
  buttons.forEach(button => button.setAttribute('aria-pressed', button.dataset.filter === area));
  updates.forEach(update => {
    update.hidden = area !== 'all' && update.dataset.area !== area;
  });
  builds.forEach(build => {
    build.hidden = !build.querySelector('article:not([hidden])');
  });
  const count = updates.filter(update => !update.hidden).length;
  filters.querySelector('output').textContent = count + (count === 1 ? ' update' : ' updates');
}

function restore() {
  const url = new URL(location.href);
  const target = document.getElementById(url.hash.slice(1));
  let area = url.searchParams.get('area');
  if (!buttons.some(button => button.dataset.filter === area)) area = 'all';
  if (target?.matches('article') && target.dataset.area !== area) area = 'all';
  if (target?.matches('.build') && !target.querySelector('[data-area="' + area + '"]')) area = 'all';
  display(area);
}

buttons.forEach(button => button.addEventListener('click', () => {
  const area = button.dataset.filter;
  if (button.getAttribute('aria-pressed') === 'true') return;
  const url = new URL(location.href);
  if (area === 'all') url.searchParams.delete('area');
  else url.searchParams.set('area', area);
  url.hash = '';
  const pinned = document.getElementById('updates').getBoundingClientRect().top < 0;
  history.pushState(null, '', url);
  display(area);
  if (pinned) window.scrollTo({top: filters.parentElement.offsetTop});
}));

filters.hidden = false;
restore();
window.addEventListener('popstate', restore);
window.addEventListener('hashchange', restore);
