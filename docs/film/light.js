'use strict'

const el = id => document.getElementById(id)
const qs = new URLSearchParams(location.search)
const video = el('film'), cover = el('cover'), quality = el('quality'), play = el('play')
const poster = el('poster'), fallback = el('fallback'), problem = el('problem'), sound = el('sound')
const chapters = [...document.querySelectorAll('.chapters button')]
const connection = navigator.connection
const lightMode = matchMedia('(max-width: 760px)').matches || connection?.saveData ||
  ['slow-2g','2g','3g'].includes(connection?.effectiveType)
quality.value = ['720','1080'].includes(qs.get('q')) ? qs.get('q') : (lightMode ? '720' : '1080')
let english = qs.get('lang') === 'en'
let auto = qs.get('play') === '1' && !location.hash
let target = Math.min(85.9, Math.max(0, Number(qs.get('t')) || 0))
let ended = false, loadId = 0
const copy = (zh, en) => english ? en : zh
const original = new Map()
const stem = () => english ? 'light-en' : 'light-zh'

function translate() {
  document.documentElement.lang = english ? 'en' : 'zh-CN'
  document.title = copy('光的另一端 · 伴学空间','The Other End of Light · Companion Space')
  document.querySelectorAll('[data-en],[data-aria],[data-alt]').forEach(node => {
    const attr = node.hasAttribute('data-aria') ? 'aria-label' : node.hasAttribute('data-alt') ? 'alt' : null
    if (!original.has(node)) original.set(node, attr ? node.getAttribute(attr) : node.textContent)
    const text = english ? (node.dataset.en || node.dataset.aria || node.dataset.alt) : original.get(node)
    if (attr) node.setAttribute(attr, text)
    else node.textContent = text
  })
  const lang = el('lang')
  lang.textContent = copy('English','中文')
  lang.lang = copy('en','zh-CN')
  lang.setAttribute('aria-label', copy('Switch to English','切换为中文'))
  poster.hidden = true
  fallback.hidden = false
  poster.src = stem() + '.webp'
  el('repo').href = 'https://github.com/Johnson-Durui/Companion-Space' + (english ? '/blob/main/README.en.md' : '')
  el('previous').href = 'one-cup.html' + (english ? '?lang=en' : '')
  el('captions').href = stem() + '.vtt'
  el('playtext').textContent = ended ? copy('再看一次','Replay') : copy('播放短片','Play film')
  window.labLocale?.(english)
  window.skyLocale?.(english)
}

function showCover(state) {
  cover.hidden = !state
  cover.classList.toggle('finished', ended && state)
  el('farewell').hidden = !(ended && state)
  sound.hidden = state || !video.muted
  video.tabIndex = state ? -1 : 0
  video.setAttribute('aria-hidden', String(state))
  video.controls = !state
}

function highlight() {
  const pos = ended ? video.duration : video.currentTime
  const current = chapters.filter(button => Number(button.dataset.time) <= pos + .018).pop()
  for (const b of chapters) {
    if (b === current) b.setAttribute('aria-current','true')
    else b.removeAttribute('aria-current')
  }
}

function failed() {
  auto = false
  ended = false
  problem.hidden = false
  el('playtext').textContent = copy('播放短片','Play film')
  showCover(true)
}

async function attempt(automatic = false) {
  const id = loadId
  problem.hidden = true
  showCover(false)
  try {
    await video.play()
  } catch (error) {
    if (id !== loadId || error.name === 'AbortError') return
    if (error.name !== 'NotAllowedError') return failed()
    if (automatic && !video.muted) {
      video.muted = true
      return attempt()
    }
    video.muted = false
    showCover(true)
  }
}

// Wait for two seconds around the requested chapter, with a five-second limit.
// A play or chapter click always takes priority over a pending automatic start.
function prepareStart(id) {
  const deadline = performance.now() + 5000
  function ready() {
    if (!auto || id !== loadId) return
    let buffered = false
    for (let i = 0; i < video.buffered.length; i++) {
      if (video.buffered.start(i) <= target + .05 &&
          video.buffered.end(i) >= Math.min(video.duration - .05, target + 2)) buffered = true
    }
    if (!buffered && performance.now() < deadline) return setTimeout(ready, 125)
    auto = false
    attempt(true)
  }
  ready()
}

function loadFilm() {
  const src = stem() + '-' + quality.value + 'p.mp4'
  if (video.getAttribute('src') === src && !video.error) return
  const id = ++loadId
  const wasPlaying = !video.paused && !ended
  if (cover.hidden && video.readyState > 0) target = video.currentTime
  video.pause()
  problem.hidden = true
  el('download').href = src
  video.preload = auto || wasPlaying ? 'auto' : 'metadata'
  video.addEventListener('loadedmetadata', () => {
    if (id !== loadId) return
    const position = ended ? Math.max(0, video.duration - .04) : target
    if (position > 0) video.currentTime = position
    highlight()
  }, {once:true})
  video.src = src
  video.load()
  if (wasPlaying) attempt()
  else if (auto) prepareStart(id)
}

function startAt(time, moveFocus = false) {
  auto = false
  ended = false
  el('playtext').textContent = copy('播放短片','Play film')
  if (video.error) loadFilm()
  target = time
  if (video.readyState >= 1) video.currentTime = target
  attempt()
  if (moveFocus) video.focus({preventScroll:true})
}

function rememberVersion() {
  const link = new URL(location.href)
  link.searchParams.set('lang', english ? 'en' : 'zh')
  link.searchParams.set('q', quality.value)
  history.replaceState(null, '', link)
}

poster.addEventListener('error', () => { poster.hidden = true; fallback.hidden = false })
poster.addEventListener('load', () => { poster.hidden = false; fallback.hidden = true })
video.addEventListener('error', failed)
video.addEventListener('timeupdate', highlight)
video.addEventListener('volumechange', () => { sound.hidden = !video.muted || !cover.hidden })
video.addEventListener('ended', () => {
  const hadFocus = document.activeElement === video
  ended = true
  showCover(true)
  el('playtext').textContent = copy('再看一次','Replay')
  highlight()
  if (hadFocus) play.focus({preventScroll:true})
})
sound.addEventListener('click', () => { video.muted = false; video.focus({preventScroll:true}) })
play.addEventListener('click', () => startAt(ended ? 0 : target, true))
quality.addEventListener('change', () => { loadFilm(); rememberVersion() })
el('retry').addEventListener('click', () => startAt(target, true))
el('lang').addEventListener('click', () => {
  english = !english
  translate()
  loadFilm()
  rememberVersion()
})
document.querySelectorAll('button[data-time]').forEach(button => {
  button.addEventListener('click', () => {
    const area = el('theater').getBoundingClientRect()
    startAt(Number(button.dataset.time))
    if (area.top < 0 || area.bottom > innerHeight) el('theater').scrollIntoView({block:'center'})
  })
})
function openSection() {
  if (location.hash) auto = false
  if (location.hash === '#credits') {
    el('credits').open = true
    el('credits').scrollIntoView()
  }
}
window.addEventListener('hashchange', openSection)
showCover(true)
translate()
loadFilm()
highlight()
openSection()
