/* Shared pieces: item list (one list for library + on-the-way), show search, library search */
'use strict';
const STATUS = {
  in_library: ['green', 'checkc', 'In library'],
  missing: ['acc', 'download', 'Will grab'],
  new: ['acc', 'sparkles', 'New match'],
  grabbing: ['blue', 'search', 'Searching'],
  downloading: ['blue', 'download', 'Downloading'],
  arriving: ['teal', 'clock', 'Arriving in Plex'],
  not_found: ['red', 'alert', 'Not found yet'],
  skipped: ['', 'skip', 'Skipped'],
};
const INFLIGHT = ['grabbing', 'downloading', 'arriving'];

function statusTag(it) {
  const [cls, icon, label] = STATUS[it.status] || ['', 'info', it.status];
  const pct = it.status === 'downloading' && it.progress != null ? ` ${it.progress}%` : '';
  return `<span class="tag ${cls}">${ic(icon, 12)}${label}${pct}</span>`;
}
function itemSub(it) {
  if (it.type === 'movie') return `Movie${it.year ? ' · ' + it.year : ''}`;
  const ep = it.special ? 'Special' : sxe(it.season || 0, it.episode || 0);
  return `${ep}${it.airdate ? ' · ' + it.airdate : ''}`;
}
function groupItems(items) {
  const groups = new Map();
  const sorted = [...items].sort((a, b) => (a.type === 'movie') - (b.type === 'movie') || String(a.show || '').localeCompare(String(b.show || ''))
    || ((a.season || 99) - (b.season || 99)) || ((a.episode || 0) - (b.episode || 0)) || String(a.airdate || '').localeCompare(String(b.airdate || '')));
  for (const it of sorted) {
    const g = it.type === 'movie' ? 'Movies' : (it.show || 'Episodes');
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(it);
  }
  return groups;
}
/* mode: 'draft' (local checkboxes) or 'rule' (live actions) */
function itemListHtml(items, mode, sonarrOk) {
  if (!items.length) return '';
  let html = '';
  for (const [name, list] of groupItems(items)) {
    const n = list.filter((i) => i.checked).length;
    html += `<div class="group-h">${ic(name === 'Movies' ? 'film' : 'tv', 18)}${esc(name)}<span class="n">${n} of ${list.length}</span></div><div class="list">`;
    for (const it of list) {
      const grabOff = !sonarrOk && (it.status === 'missing' || it.status === 'new');
      const locked = mode === 'rule' && INFLIGHT.includes(it.status);
      const acts = [];
      if (mode === 'rule' && it.status === 'not_found') acts.push(`<button class="btn xs" data-retry="${esc(it.key)}">${ic('refresh', 14)}Retry</button>`);
      if (mode === 'rule' && it.status === 'new') acts.push(`<button class="btn xs" data-skip="${esc(it.key)}">Skip</button>`);
      html += `<div class="row-item pick ${it.checked ? '' : 'off'}" data-k="${esc(it.key)}" data-kind="${it.kind}">
        <button class="cbox ${it.checked ? 'on' : ''}" ${locked || grabOff ? 'disabled' : ''} aria-label="Include">${ic('check', 16)}</button>
        ${thumb(it.thumb, it.type === 'movie' ? 'poster' : '')}
        <div class="grow"><div class="l1">${esc(it.title || 'Untitled')}</div><div class="l2">${itemSub(it)}</div>
          <div class="l3">${statusTag(it)}${grabOff ? '<span class="tag">Needs Sonarr</span>' : ''}</div>
          ${it.status === 'downloading' ? `<div class="bar"><i style="width:${it.progress || 0}%"></i></div>` : ''}
          ${it.note && mode === 'rule' ? `<div class="l2" style="white-space:normal">${esc(it.note)}</div>` : ''}</div>
        <div class="acts">${acts.join('')}</div></div>`;
    }
    html += '</div>';
  }
  return html;
}
function summaryStats(s, mode) {
  return `<div class="stats">
    <div class="stat acc"><b>${s.episodes + s.movies}</b><span>${mode === 'draft' ? 'Selected' : 'In playlist'}</span></div>
    <div class="stat green"><b>${s.in_library}</b><span>In library</span></div>
    <div class="stat blue"><b>${mode === 'draft' ? s.to_grab : s.in_progress}</b><span>${mode === 'draft' ? 'To grab' : 'On the way'}</span></div>
    <div class="stat ${s.not_found ? 'red' : ''}"><b>${mode === 'draft' ? s.movies : s.not_found + s.to_grab}</b><span>${mode === 'draft' ? 'Movies' : 'Waiting'}</span></div></div>`;
}
function localSummary(items) {
  const inc = items.filter((i) => i.checked);
  return { total: items.length, in_library: inc.filter((i) => i.status === 'in_library').length,
    to_grab: inc.filter((i) => ['missing', 'new'].includes(i.status)).length,
    in_progress: inc.filter((i) => INFLIGHT.includes(i.status)).length, not_found: inc.filter((i) => i.status === 'not_found').length,
    episodes: inc.filter((i) => i.type === 'episode').length, movies: inc.filter((i) => i.type === 'movie').length };
}

/* ── Show search (TVmaze) ─────────────────────────────── */
function openShowSearch(onPick, haveIds = []) {
  const have = new Set(haveIds);
  Sheet.open(`${sheetHead('Add a show')}<div class="bd"><div class="searchbox">${ic('search', 20)}<input id="tvq" placeholder="Any TV show, owned or not…" autocomplete="off" enterkeyhint="search"></div>
    <div id="tvres" style="margin-top:14px"><p class="muted">Episodes you don’t have can be grabbed through Sonarr.</p></div></div>`);
  const q = $('#tvq'); let t; q.focus();
  q.oninput = () => { clearTimeout(t); t = setTimeout(run, 350); };
  async function run() {
    if (q.value.trim().length < 2) return;
    $('#tvres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
    try {
      const res = await api('/api/tvmaze/search?q=' + encodeURIComponent(q.value.trim()));
      $('#tvres').innerHTML = res.map((s, i) => `<div class="row-item nowrap" style="background:var(--card)">${thumb(s.poster, 'poster')}
        <div class="grow"><div class="l1">${esc(s.title)}${s.year ? ` (${s.year})` : ''}</div><div class="l2">${[s.network, s.status].filter(Boolean).map(esc).join(' · ')}</div></div>
        <div class="acts"><button class="btn sm ${have.has(s.id) ? '' : 'pri'}" data-i="${i}" ${have.has(s.id) ? 'disabled' : ''}>${have.has(s.id) ? ic('check', 16) : ic('plus', 16)}</button></div></div>`).join('')
        || '<p class="muted">No shows found.</p>';
      $$('#tvres [data-i]').forEach((b) => b.onclick = () => {
        const s = res[+b.dataset.i]; have.add(s.id);
        onPick({ id: s.id, title: s.title, year: s.year, tvdb_id: s.tvdb_id, poster: s.poster, network: s.network });
        b.disabled = true; b.classList.remove('pri'); b.innerHTML = ic('check', 16);
      });
    } catch (e) { $('#tvres').innerHTML = `<p class="err-t">${esc(e.message)}</p>`; }
  }
}

/* ── Library search (hand-pick / add to Plex playlist) ── */
function libRow(e, acts) {
  const movie = e.type === 'movie';
  return `<div class="row-item nowrap">${thumb(e.thumb, movie ? 'poster' : '')}<div class="grow"><div class="l1">${esc(e.title)}</div>
    <div class="l2">${movie ? `Movie${e.year ? ' · ' + e.year : ''}` : `${esc(e.show)} · ${sxe(e.season, e.episode)}`}</div></div><div class="acts">${acts}</div></div>`;
}
function openLibrarySearch(onAdd, onClose) {
  let changed = false;
  Sheet.open(`${sheetHead('Add from your library')}<div class="bd"><div class="searchbox">${ic('search', 20)}<input id="libq" placeholder="Show, episode or movie title…" autocomplete="off" enterkeyhint="search"></div>
    <div id="libres" style="margin-top:14px"></div></div>`, () => { if (changed) onClose?.(); });
  const q = $('#libq'); let t; q.focus();
  q.oninput = () => { clearTimeout(t); t = setTimeout(run, 300); };
  const btn = (e) => `<button class="btn xs pri" data-add="${e.ratingKey}">${ic('plus', 14)}Add</button>`;
  async function run() {
    if (q.value.trim().length < 2) return;
    $('#libres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
    const r = await api('/api/search?q=' + encodeURIComponent(q.value.trim())).catch((e) => (toast(e.message, true), { shows: [], items: [] }));
    $('#libres').innerHTML = `${r.shows.length ? `<div class="lbl" style="margin-bottom:8px">Shows: tap to browse episodes</div><div class="shows-strip">${r.shows.map((s) =>
      `<button class="show-card" data-show="${s.ratingKey}">${thumb(s.thumb, 'poster')}${esc(s.title)}</button>`).join('')}</div>` : ''}
      <div class="lbl" style="margin:12px 0 8px">Episodes & movies</div>${r.items.map((e) => libRow(e, btn(e))).join('') || '<p class="muted">No titles match.</p>'}`;
    bind();
  }
  function bind() {
    $$('#libres [data-show]').forEach((el) => el.onclick = async () => {
      $('#libres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
      const r = await api(`/api/shows/${el.dataset.show}/episodes`);
      let html = `<button class="btn sm" id="libback">${ic('left', 16)}Back</button><h3>${esc(r.title)}</h3>`, season = null;
      for (const e of r.episodes) {
        if (e.season !== season) { season = e.season; html += `<div class="lbl" style="margin:14px 0 8px">${season === 0 ? 'Specials' : 'Season ' + season}</div>`; }
        html += libRow(e, btn(e));
      }
      $('#libres').innerHTML = html; $('#libback').onclick = run; bind();
    });
    $$('#libres [data-add]').forEach((b) => b.onclick = () => busy(b, async () => {
      await onAdd(b.dataset.add); changed = true;
      setTimeout(() => { b.innerHTML = ic('check', 14); b.disabled = true; b.classList.remove('pri'); });
    }));
  }
}

/* Auto-growing prompt box */
function askBox(id, placeholder, compact) {
  return `<form class="askbox ${compact ? 'compact' : ''}" id="${id}"><textarea rows="1" placeholder="${esc(placeholder)}" enterkeyhint="send"></textarea>
    <button class="go" type="submit" aria-label="Go">${ic('arrowup', 22)}</button></form>`;
}
function bindAskBox(id, onSubmit) {
  const f = $('#' + id), ta = $('textarea', f);
  const grow = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 180) + 'px'; };
  ta.addEventListener('input', grow);
  ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); f.requestSubmit(); } });
  f.addEventListener('submit', (e) => {
    e.preventDefault();
    const v = ta.value.trim(); if (!v) { ta.focus(); return; }
    busy($('.go', f), () => onSubmit(v));
  });
  return { set(v) { ta.value = v; grow(); }, focus() { ta.focus(); } };
}
