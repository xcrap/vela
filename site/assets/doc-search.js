// One lazy local index for Vela, HTTP, Web and UI, including on project Pages URLs.
(() => {
  const trigger = document.querySelector('.docs-search')
  const dialog = document.createElement('dialog')
  if (!trigger || !dialog.showModal) return
  const root = new URL('../docs/', document.currentScript.src)
  const icon = `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
    <circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></svg>`
  const mac = /Mac|iPhone|iPad/.test(navigator.platform)
  const shortcut = mac ? '⌘ K' : 'Ctrl K'
  trigger.innerHTML = icon + '<span>Search</span><kbd>' + shortcut + '</kbd>'
  trigger.setAttribute('aria-label', 'Search ' + shortcut + ' — Documentation')
  trigger.setAttribute('aria-haspopup', 'dialog')
  trigger.setAttribute('aria-keyshortcuts', 'Control+k Meta+k /')
  trigger.hidden = false

  dialog.id = 'docs-search-dialog'
  dialog.setAttribute('aria-label', 'Search documentation')
  dialog.innerHTML = `
    <div class="search-field">
      ${icon}
      <input id="docs-query" type="search" role="combobox" enterkeyhint="go" aria-label="Search documentation"
        aria-controls="docs-results" aria-expanded="false" aria-autocomplete="list"
        autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="160"
        placeholder="Search guides, commands and code" autofocus>
      <button type="button" class="search-close" aria-label="Close search">
        <svg aria-hidden="true" width="17" height="17" viewBox="0 0 16 16" stroke="currentColor"
          stroke-width="1.6" stroke-linecap="round"><path d="M3 3l10 10M13 3 3 13"/></svg>
      </button>
    </div>
    <div class="search-groups" role="group" aria-label="Filter results">
      <button type="button" aria-pressed="true">All</button>
      <button type="button" aria-pressed="false">Vela</button>
      <button type="button" aria-pressed="false">HTTP</button>
      <button type="button" aria-pressed="false">Web</button>
      <button type="button" aria-pressed="false">UI</button>
    </div>
    <p class="search-summary" role="status"></p>
    <div id="docs-results" role="listbox" aria-label="Results"></div>
    <div class="search-help" aria-hidden="true">
      <span><kbd>↑</kbd> <kbd>↓</kbd> Navigate</span><span><kbd>↵</kbd> Open</span><span><kbd>Esc</kbd> Close</span>
    </div>`
  document.body.append(dialog)

  const query = dialog.querySelector('#docs-query')
  const summary = dialog.querySelector('.search-summary')
  const results = dialog.querySelector('#docs-results')
  const groups = dialog.querySelectorAll('.search-groups button')
  const normalize = value => value.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
  let index
  let loading = false
  let scope = 'All'
  let active = -1

  function select(position) {
    results.children[active]?.setAttribute('aria-selected', 'false')
    active = position
    const option = results.children[active]
    if (option) {
      option.setAttribute('aria-selected', 'true')
      query.setAttribute('aria-activedescendant', option.id)
      option.scrollIntoView({block: 'nearest', behavior: 'instant'})
    } else {
      query.removeAttribute('aria-activedescendant')
    }
  }

  function match(row, phrase, terms) {
    const {heading, guideName, bodyText, group, href} = row
    if (scope !== 'All' && scope !== group) return
    const section = href.includes('#')
    if (!phrase) return section ? null : {row, score: 0}
    let score = heading === phrase ? 100 : heading.includes(phrase) ? 35 : 0
    let context = bodyText.indexOf(phrase)
    // Prefer a definition near the top over an incidental mention. A full
    // method name should rank above longer methods with the same prefix.
    if (context !== -1) {
      score += 12 + 5 / (1 + context / 100)
      if (!/[a-z0-9_]/.test(bodyText.charAt(context + phrase.length))) score += 6
    }
    if (phrase === group.toLowerCase() && !section) score += href.endsWith('/') ? 60 : 8
    let direct = false
    for (const term of terms) {
      if (heading.includes(term)) {
        score += 15
        direct = true
      } else if (bodyText.includes(term)) {
        score += 2
        if (context < 0) context = bodyText.indexOf(term)
        direct = true
      } else if (guideName.includes(term) || group.toLowerCase() === term || term === 'vela') {
        score++
      } else return
    }
    // A guide title on its own should not return every section of that guide.
    if (section && !direct) return
    return {row, score, context}
  }

  function render() {
    if (!index) return
    const phrase = normalize(query.value.trim()).replace(/\s+/g, ' ')
    const terms = [...new Set(phrase.split(' '))]
    const matches = index.map(row => match(row, phrase, terms)).filter(Boolean)
    matches.sort((a, b) => b.score - a.score)
    const fragment = document.createDocumentFragment()
    matches.forEach(({row, context}, i) => {
      const link = document.createElement('a')
      link.id = 'docs-hit-' + i
      link.href = new URL(row.href, root)
      link.tabIndex = -1
      link.setAttribute('role', 'option')
      link.setAttribute('aria-selected', 'false')
      const crumb = document.createElement('small')
      crumb.textContent = row.group + (row.href.includes('#') ? ' / ' + row.guide : '')
      link.append(crumb, row.title)
      if (context >= 0) {
        const excerpt = document.createElement('span')
        let start = Math.max(0, context - 36)
        const boundary = row.body.indexOf(' ', start)
        if (start && boundary !== -1 && boundary < context) start = boundary + 1
        let end = start + 130
        if (end < row.body.length) end = Math.max(start + 105, row.body.lastIndexOf(' ', end))
        if (start) excerpt.append('…')
        const found = document.createElement('mark')
        const stop = context + (row.bodyText.startsWith(phrase, context) ? phrase.length :
          terms.find(term => row.bodyText.startsWith(term, context)).length)
        found.textContent = row.body.slice(context, stop)
        excerpt.append(row.body.slice(start, context), found, row.body.slice(stop, end))
        if (end < row.body.length) excerpt.append('…')
        link.append(excerpt)
      }
      fragment.append(link)
    })
    results.replaceChildren(fragment)
    results.scrollTop = 0
    const count = matches.length
    const noun = phrase ? 'result' : 'guide'
    summary.textContent = count ? count + ' ' + noun + (count === 1 ? '' : 's')
      : 'No results. Try a different term' + (scope === 'All' ? '.' : ' or search all guides.')
    query.setAttribute('aria-expanded', String(count > 0))
    select(count ? 0 : -1)
  }

  async function open() {
    if (!dialog.open) dialog.showModal()
    query.focus()
    query.select()
    if (index || loading) return
    loading = true
    summary.textContent = 'Loading guides…'
    try {
      const response = await fetch(new URL('search.json', root))
      if (!response.ok) throw new Error()
      const rows = await response.json()
      index = rows.map(row => ({
        ...row, heading: normalize(row.title), guideName: normalize(row.guide), bodyText: normalize(row.body)
      }))
      render()
    } catch {
      summary.textContent = 'Could not load the guides. Reopen search to try again.'
    } finally { loading = false }
  }

  trigger.addEventListener('click', open)
  dialog.querySelector('.search-close').addEventListener('click', () => dialog.close())
  dialog.addEventListener('click', event => {
    if (event.target === dialog) {
      const bounds = dialog.getBoundingClientRect()
      if (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close()
    }
  })
  for (const button of groups) {
    button.addEventListener('click', () => {
      scope = button.textContent
      for (const group of groups) group.setAttribute('aria-pressed', String(group === button))
      render()
      query.focus()
    })
  }
  query.addEventListener('input', render)
  results.addEventListener('click', event => {
    if (event.target.closest('a')) dialog.close()
  })
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.defaultPrevented || event.altKey) return
    const shortcut = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k'
    if (shortcut || (!dialog.open && event.key === '/' && !event.target.isContentEditable &&
        !event.target.matches('input, textarea, select'))) {
      event.preventDefault()
      open()
    } else if (dialog.open && event.key === 'Escape') {
      event.preventDefault()
      dialog.close()
    } else if (event.target === query && active >= 0) {
      if (event.key === 'Enter') {
        event.preventDefault()
        results.children[active].click()
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault()
        const count = results.childElementCount
        select((active + (event.key === 'ArrowDown' ? 1 : -1) + count) % count)
      }
    }
  })
})()
