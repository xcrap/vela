(() => {
  const active = document.querySelector('.rail [aria-current]')
  if (active && active.offsetTop + active.offsetHeight > active.parentElement.clientHeight) {
    active.parentElement.scrollTop = active.offsetTop - active.parentElement.clientHeight / 2
  }

  const dialog = document.querySelector('dialog')
  if (!dialog.showModal) return
  const trigger = document.querySelector('.find')
  const query = document.getElementById('query')
  const summary = document.getElementById('summary')
  const results = document.getElementById('results')
  let index
  let loading = false
  const normalize = text => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
  function render() {
    if (!index) return
    const terms = normalize(query.value.trim()).split(/\s+/)
    const matches = []
    for (const {href, guide, title, heading, body} of index) {
      if (!terms[0] && href.includes('#')) continue
      let score = 0
      for (const term of terms) {
        if (heading.includes(term)) score += 10
        else if (body.includes(term)) score++
        else { score = 0; break }
      }
      if (score) matches.push({href, guide, title, score})
    }
    matches.sort((a,b) => b.score - a.score)
    summary.textContent = !terms[0] ? 'All guides' : matches.length === 0 ?
      'No matches. Try a topic such as SQLite or middleware.' :
      matches.length + (matches.length === 1 ? ' result' : ' results')
    results.replaceChildren()
    for (const {href, guide, title} of matches) {
      const row = document.createElement('li')
      const link = document.createElement('a')
      link.href = href
      if (title !== guide) {
        const label = document.createElement('small')
        label.textContent = guide
        link.append(label)
      }
      link.append(title)
      row.append(link)
      results.append(row)
    }
    results.scrollTop = 0
  }

  async function open() {
    dialog.showModal()
    query.select()
    if (index || loading) return
    loading = true
    summary.textContent = 'Loading guides…'
    try {
      const response = await fetch('index.json')
      if (!response.ok) throw new Error()
      const rows = await response.json()
      index = rows.map(([href, guide, title, text]) => ({
        href, guide, title, heading: normalize(title), body: normalize(guide+' '+text)
      }))
      render()
    } catch {
      summary.textContent = 'Could not load the guides. Reopen search to try again.'
    } finally { loading = false }
  }

  trigger.hidden = false
  trigger.addEventListener('click', open)
  query.addEventListener('input', render)
  results.addEventListener('click', event => {
    if (event.target.closest('a')) dialog.close()
  })
  document.addEventListener('keydown', event => {
    if (!dialog.open) {
      if (event.target.matches('input, textarea, select, [contenteditable]') || event.altKey) return
      if (event.key === '/' || ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k')) {
        event.preventDefault()
        open()
      }
      return
    }
    if (event.target === query && event.key === 'Enter') {
      event.preventDefault()
      results.querySelector('a')?.click()
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const links = [query, ...results.querySelectorAll('a')]
    const current = links.indexOf(event.target)
    if (current < 0 || links.length === 1) return
    event.preventDefault()
    links[(current + (event.key === 'ArrowDown' ? 1 : -1) + links.length) % links.length].focus()
  })
})()
