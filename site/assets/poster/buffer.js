// The walkthrough models the fixed buffer.vel example. Keep the source
// selectable and copyable, including the original indentation and newlines.
(() => {
  const panel = document.querySelector('#language .split')
  const program = panel?.querySelector('pre#program')
  const model = panel?.querySelector('.steps')
  if (!program || !model) return
  const lines = program.innerHTML.split('\n')
  const values = [...program.textContent.matchAll(/data\[\d\] = (\d+)/g)].map(match => Number(match[1]))
  if (lines.length !== 13 || values.length !== 4) return

  const stages = ['Allocate', 'Write', 'Move', 'Read']
  const notes = [
    '<code>heap(4)</code> gives <code>data</code> four bytes. Each starts at zero.',
    'Each write stores one character. Select a byte to see the line that wrote it.',
    '<code>return move data</code> transfers ownership to <code>bytes</code> in <code>main</code>. The four bytes stay in place.',
    '<code>bytes.len</code> reads the length of the buffer. The program prints <code>4</code>.'
  ]
  const events = [
    {stage: 0, lines: [2]},
    ...values.map((_, i) => ({stage: 1, lines: [i + 3]})),
    {stage: 2, lines: [7, 11]},
    {stage: 3, lines: [12]}
  ]
  const last = events.length - 1
  const stageFrames = [0, 4, 5, 6]
  const number = n => String(n).padStart(2, '0')
  const icon = path => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`
  const arrow = icon('M2 12h19M13 4l8 8-8 8')
  const playIcons = [
    icon('M5 3v18l15-9z'), icon('M5 4h5v16H5zM14 4h5v16h-5z'),
    icon('M3 10a9 9 0 1 1 1 7M3 3v7h7')
  ]
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
  let frame = motion.matches || !('IntersectionObserver' in window) ? 4 : 0
  let playing = false, hex = false, timer, observer

  panel.classList.add('trace')
  program.innerHTML = lines.map((line, i) => {
    const index = events.findIndex(event => event.lines.includes(i + 1))
    const row = `class="trace-row" data-line="${number(i + 1)}"`
    return index < 0 ? `<span ${row}>${line}</span>`
      : `<button ${row} data-frame="${index}">${line}</button>`
  }).join('\n')
  panel.querySelector('.terminal').insertAdjacentHTML('afterbegin',
    '<span class="trace-file mono">buffer.vel</span>')

  model.className = 'trace-view'
  model.innerHTML = `
    <div class="trace-meta mono">
      <span>Heap &nbsp; / &nbsp; 4 bytes</span>
      <div role="group" aria-label="Byte display format">
        <button aria-pressed="true" aria-label="Decimal">Dec</button>
        <button aria-pressed="false" aria-label="Hexadecimal">Hex</button>
      </div>
    </div>
    <div class="trace-memory" role="group" aria-label="Choose a byte to step to its write">
      ${values.map((_, i) => `<button class="trace-cell" data-frame="${i+1}">
        <span class="mono">[${i}]</span><strong></strong><code></code>
      </button>`).join('')}
    </div>
    <div class="trace-owner">
      <span class="mono">Owner</span>
      <div><code>data</code><span class="trace-transfer">${arrow}</span><code>bytes</code></div>
    </div>
    <div class="trace-caption">
      <div class="trace-index" aria-hidden="true"></div>
      <div class="trace-steps">${notes.map((text, i) =>
        `<div><h3>${stages[i]}</h3><p>${text}</p></div>`).join('')}</div>
    </div>
    <span class="trace-live" role="status"></span>`
  panel.insertAdjacentHTML('beforeend', `
    <div class="trace-controls" role="group" aria-label="Buffer walkthrough">
      <button class="trace-play"></button>
      <div class="trace-nav">${stages.map((label, i) =>
        `<button data-frame="${stageFrames[i]}"><span class="mono">${number(i+1)}</span>${label}</button>`).join('')}</div>
      <button class="trace-back" aria-label="Previous instruction">${arrow}</button>
      <button class="trace-next" aria-label="Next instruction">${arrow}</button>
    </div>`)

  const one = selector => panel.querySelector(selector)
  const all = selector => [...panel.querySelectorAll(selector)]
  const play = one('.trace-play')
  const prev = one('.trace-back'), next = one('.trace-next')
  const format = all('.trace-meta button')
  const cells = all('.trace-cell')
  const tabs = all('.trace-nav button')
  const rows = all('button.trace-row')
  const owner = all('.trace-owner code')
  const captions = all('.trace-steps > div')
  const live = one('.trace-live')
  const renderCells = () => {
    cells.forEach((cell, i) => {
      const value = frame > i ? values[i] : 0
      const letter = value ? String.fromCharCode(value) : '·'
      const digits = hex ? '0x' + value.toString(16).padStart(2, '0').toUpperCase() : String(value)
      const glyph = cell.querySelector('strong')
      if (glyph.textContent !== letter) {
        glyph.textContent = letter
        if (!motion.matches && glyph.animate) glyph.animate([
          {transform: 'translateY(38%)', clipPath: 'inset(0 0 100%)'},
          {transform: 'translateY(0)', clipPath: 'inset(-5%)'}
        ], {duration: 380, easing: 'cubic-bezier(.16,.76,.22,1)'})
      }
      cell.querySelector('code').textContent = digits
      cell.setAttribute('aria-label', `Index ${i}, value ${digits}. Show write on line ${i+3}`)
      cell.setAttribute('aria-pressed', frame === i + 1)
    })
  }
  function paint() {
    const {stage, lines} = events[frame]
    renderCells()
    owner.forEach((el, i) => el.classList.toggle('holds', i === Number(stage >= 2)))
    model.classList.toggle('transferred', stage >= 2)
    rows.forEach(row => row.setAttribute('aria-pressed', Number(row.dataset.frame) === frame))
    tabs.forEach((tab, i) => tab.setAttribute('aria-pressed', i === stage))
    captions.forEach((caption, i) => caption.classList.toggle('show', i === stage))
    one('.trace-index').textContent = number(stage+1)
    prev.setAttribute('aria-disabled', frame === 0)
    next.setAttribute('aria-disabled', frame === last)
    const action = playing ? 'Pause' : frame === last ? 'Replay' : 'Play'
    play.innerHTML = playIcons[playing ? 1 : frame === last ? 2 : 0] + action
    play.classList.toggle('replay', action === 'Replay')
    if (!playing && panel.contains(document.activeElement)) live.textContent = stage === 1
      ? `Line ${lines[0]}. Write ${values[frame-1]} at index ${frame-1}.`
      : captions[stage].innerText
  }
  function stop() {
    clearTimeout(timer)
    playing = false
    observer?.disconnect()
    paint()
  }
  function choose(n) {
    frame = Math.min(last, Math.max(0, n))
    stop()
  }
  function advance() {
    if (frame === last) return stop()
    playing = true
    paint()
    timer = setTimeout(() => {
      frame++
      advance()
    }, [1850, 650, 650, 650, 1450, 2600][frame])
  }
  play.onclick = () => {
    observer?.disconnect()
    if (playing) return stop()
    if (frame === last) frame = 0
    advance()
  }
  prev.onclick = () => { if (frame > 0) choose(frame - 1) }
  next.onclick = () => { if (frame < last) choose(frame + 1) }
  for (const button of [...cells, ...tabs, ...rows]) {
    button.onclick = () => choose(Number(button.dataset.frame))
  }
  format.forEach((button, i) => {
    button.onclick = () => {
      hex = i === 1
      format.forEach(el => el.setAttribute('aria-pressed', el === button))
      renderCells()
    }
  })
  panel.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return
    const delta = {ArrowRight: 1, ArrowLeft: -1}[e.key]
    if (!delta) return
    e.preventDefault()
    if (tabs.includes(e.target)) {
      const index = (events[frame].stage + delta + stages.length) % stages.length
      choose(stageFrames[index])
      tabs[index].focus()
    } else if (format.includes(e.target)) {
      const other = format.find(el => el !== e.target)
      other.click()
      other.focus()
    } else {
      choose(frame + delta)
      if (cells.includes(e.target) && frame > 0 && frame <= cells.length) cells[frame-1].focus()
      if (rows.includes(e.target)) rows.find(el => Number(el.dataset.frame) === frame).focus()
    }
  })

  paint()
  // Play once on approach. Actions take control immediately, including
  // when the user jumps straight to the example from an external link.
  if (!motion.matches && 'IntersectionObserver' in window) {
    observer = new IntersectionObserver(([entry]) => {
      if (entry.intersectionRatio >= .4 && !playing) {
        model.classList.add('arrive')
        advance()
      } else if (!entry.isIntersecting && playing) stop()
    }, {threshold: [0, .4]})
    observer.observe(model)
    motion.addEventListener('change', () => { if (motion.matches) stop() })
    document.addEventListener('visibilitychange', () => { if (document.hidden && playing) stop() })
  }
})()
