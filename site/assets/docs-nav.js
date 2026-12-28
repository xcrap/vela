(() => {
  const panel = document.querySelector('#docs-guides');
  const menu = document.querySelector('.docs-menu');
  const icon = menu.querySelector('path');
  const bars = icon.getAttribute('d');
  const mobile = matchMedia('(max-width: 760px)');
  const current = panel.querySelector('[aria-current="page"]');

  // Scroll only inside the sidebar, preserving any section anchor in the URL.
  function showCurrent() {
    const link = current.getBoundingClientRect();
    const bounds = panel.getBoundingClientRect();
    if (link.bottom > bounds.bottom - 16 || link.top < bounds.top) {
      panel.scrollTop += link.top - bounds.top - bounds.height / 3;
    }
  }

  function expand(open) {
    panel.dataset.mobile = open ? 'open' : 'closed';
    menu.setAttribute('aria-expanded', String(open));
    icon.setAttribute('d', open ? 'M3 3L15 15M15 3L3 15' : bars);
    if (open) {
      current.closest('details').open = true;
      showCurrent();
      current.focus({preventScroll: true});
    }
  }

  function resize() {
    expand(false);
    if (!mobile.matches) showCurrent();
  }
  menu.hidden = false;
  resize();
  mobile.addEventListener('change', resize);
  menu.addEventListener('click', () => expand(panel.dataset.mobile !== 'open'));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && panel.dataset.mobile === 'open') {
      expand(false);
      menu.focus({preventScroll: true});
    }
  });
  document.addEventListener('focusin', event => {
    if (panel.dataset.mobile === 'open' && event.target !== menu && !panel.contains(event.target)) {
      expand(false);
    }
  });
  panel.addEventListener('click', event => {
    if (event.target.closest('a')) expand(false);
  });
})();
