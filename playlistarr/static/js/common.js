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

const QREASON = { stalled: ['yellow', 'alert'], failed: ['red', 'alert'], import_blocked: ['red', 'alert'], importing: ['teal', 'clock'],
  queued: ['', 'clock'], paused: ['', 'clock'], delayed: ['', 'clock'], client_down: ['red', 'alert'] };
function statusTag(it) {
  if (it.status === 'downloading' && it.queue_reason && QREASON[it.queue_reason]) {
    const [cls, icon] = QREASON[it.queue_reason];
    const hrs = it.stalled_hours ? ` · ${it.stalled_hours} h` : '';
    return `<span class="tag ${cls}">${ic(icon, 12)}${esc(it.queue_text)}${hrs}</span>`;
  }
  const [cls, icon, label] = STATUS[it.status] || ['', 'info', it.status];
  const pct = it.status === 'downloading' && it.progress != null ? ` ${it.progress}%` : '';
  return `<span class="tag ${cls}">${ic(icon, 12)}${label}${pct}</span>`;
}
function extraTags(it) {
  let t = '';
  if (it.reason === 'part' && it.detail) t += `<span class="tag teal">${ic('link', 12)}${esc(it.detail)}</span>`;
  if (it.retries) t += `<span class="tag">${ic('refresh', 12)}Retried ${it.retries}×</span>`;
  return t;
}
function queueActs(it) {
  if (it.status !== 'downloading' && it.status !== 'grabbing') return '';
  return `${it.status === 'downloading' ? `<button class="btn xs" data-another="${esc(it.key)}" title="Blocklist this release and search for another">${ic('refresh', 14)}Another release</button>` : ''}
    <button class="btn xs ghost" data-cancel="${esc(it.key)}" title="Stop downloading this">${ic('x', 14)}Cancel</button>`;
}
function itemSub(it, withShow) {
  if (it.type === 'movie') return `Movie${it.year ? ' · ' + it.year : ''}`;
  if (withShow) return `${esc(it.show || '')} · ${itemSub(it)}`;
  const ep = it.special ? 'Special' : sxe(it.season || 0, it.episode || 0);
  return `${ep}${it.airdate ? ' · ' + it.airdate : ''}`;
}
function storyIdx(d) {
  const n = (x) => String(x || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const entries = (d && d.story_order) || [];
  return (it) => {
    const i = entries.findIndex((e) => it.type === 'movie' ? e.type === 'movie' && n(e.title) === n(it.title)
      : e.type === 'show' && (n(e.title) === n(it.show) || (n(it.show).length > 5 && n(e.title).includes(n(it.show)))));
    return i < 0 ? entries.length : i;
  };
}
function groupItems(items, d) {
  if (d && d.sort === 'story' && (d.story_order || []).length) {
    const idx = storyIdx(d);
    const flat = [...items].sort((a, b) => idx(a) - idx(b) || String(a.airdate || '').localeCompare(String(b.airdate || ''))
      || ((a.season || 99) - (b.season || 99)) || ((a.episode || 0) - (b.episode || 0)));
    return new Map([['In story order', flat]]);
  }
  if (d && d.sort === 'airdate') {
    return new Map([['In release order', [...items].sort((a, b) => String(a.airdate || '9999').localeCompare(String(b.airdate || '9999'))
      || ((a.episode || 0) - (b.episode || 0)))]]);
  }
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
function canGrab(it, arr) { return it.type === 'movie' ? !!arr.radarr : !!arr.sonarr; }
function itemListHtml(items, mode, arr, d) {
  if (!items.length) return '';
  arr = typeof arr === 'object' ? arr : { sonarr: arr, radarr: arr };
  let html = '';
  for (const [name, list] of groupItems(items, d)) {
    const n = list.filter((i) => i.checked).length;
    const gicon = name === 'Movies' ? 'film' : name.startsWith('In ') ? 'playlist' : 'tv';
    html += `<div class="group-h">${ic(gicon, 18)}${esc(name)}<span class="n">${n} of ${list.length}</span></div><div class="list">`;
    for (const it of list) {
      const grabOff = !canGrab(it, arr) && (it.status === 'missing' || it.status === 'new');
      const locked = mode === 'rule' && INFLIGHT.includes(it.status);
      const acts = [];
      if (mode === 'rule' && it.status === 'not_found') acts.push(`<button class="btn xs" data-retry="${esc(it.key)}">${ic('refresh', 14)}Retry</button>`);
      if (mode === 'rule' && it.status === 'new') acts.push(`<button class="btn xs" data-skip="${esc(it.key)}">Skip</button>`);
      if (mode === 'rule' && it.kind === 'wish') acts.push(queueActs(it));
      html += `<div class="row-item pick ${it.checked ? '' : 'off'}" data-k="${esc(it.key)}" data-kind="${it.kind}">
        <button class="cbox ${it.checked ? 'on' : ''}" ${locked || grabOff ? 'disabled' : ''} aria-label="Include">${ic('check', 16)}</button>
        ${thumb(it.thumb, it.type === 'movie' ? 'poster' : '')}
        <div class="grow"><div class="l1">${esc(it.title || 'Untitled')}</div><div class="l2">${itemSub(it, name.startsWith('In '))}</div>
          <div class="l3">${statusTag(it)}${extraTags(it)}${grabOff ? `<span class="tag">Needs ${it.type === 'movie' ? 'Radarr' : 'Sonarr'}</span>` : ''}</div>
          ${it.status === 'downloading' && !['queued', 'paused', 'import_blocked', 'importing'].includes(it.queue_reason) ? `<div class="bar"><i style="width:${it.progress || 0}%"></i></div>` : ''}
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

/* ── Movie search (TMDB / Radarr) ─────────────────────── */
function openMovieSearch(onPick, haveIds = []) {
  const have = new Set(haveIds.map(String));
  Sheet.open(`${sheetHead('Add a movie')}<div class="bd"><div class="searchbox">${ic('search', 20)}<input id="mvq" placeholder="Any movie, owned or not…" autocomplete="off" enterkeyhint="search"></div>
    <div id="mvres" style="margin-top:14px"><p class="muted">${App.status.tmdb || App.status.radarr ? 'Movies you don’t have can be grabbed through Radarr.' : 'Connect Radarr or add a TMDB key in Settings to search movies.'}</p></div></div>`);
  const q = $('#mvq'); let t; q.focus();
  q.oninput = () => { clearTimeout(t); t = setTimeout(run, 350); };
  async function run() {
    if (q.value.trim().length < 2) return;
    $('#mvres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
    try {
      const res = await api('/api/movies/search?q=' + encodeURIComponent(q.value.trim()));
      $('#mvres').innerHTML = res.map((m, i) => `<div class="row-item nowrap" style="background:var(--card)">${thumb(m.poster, 'poster')}
        <div class="grow"><div class="l1">${esc(m.title)}</div><div class="l2">${m.year || ''}</div></div>
        <div class="acts"><button class="btn sm ${have.has(String(m.tmdb_id)) ? '' : 'pri'}" data-i="${i}" ${have.has(String(m.tmdb_id)) ? 'disabled' : ''}>${have.has(String(m.tmdb_id)) ? ic('check', 16) : ic('plus', 16)}</button></div></div>`).join('')
        || '<p class="muted">No movies found.</p>';
      $$('#mvres [data-i]').forEach((b) => b.onclick = () => {
        const m = res[+b.dataset.i]; have.add(String(m.tmdb_id)); onPick(m);
        b.disabled = true; b.classList.remove('pri'); b.innerHTML = ic('check', 16);
      });
    } catch (e) { $('#mvres').innerHTML = `<p class="err-t">${esc(e.message)}</p>`; }
  }
}

/* ── Story order editor ───────────────────────────────── */
function storyEntries(d) {
  const n = (x) => String(x || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const out = [...(d.story_order || [])];
  const has = (type, title) => out.some((e) => e.type === type && n(e.title) === n(title));
  d.wishlist_shows.forEach((s) => { if (!has('show', s.title)) out.push({ type: 'show', title: s.title }); });
  (d.wish_movies || []).forEach((m) => { if (!has('movie', m.title)) out.push({ type: 'movie', title: m.title, year: m.year }); });
  return out;
}
function openStoryOrder(d, onDone) {
  let list = storyEntries(d);
  const draw = () => {
    $('#so_list').innerHTML = list.map((e, i) => `<div class="row-item nowrap" style="background:var(--card)"><div class="ico-tile" style="width:38px;height:38px">${ic(e.type === 'movie' ? 'film' : 'tv', 18)}</div>
      <div class="grow"><div class="l1" style="white-space:normal">${esc(e.title)}</div><div class="l2">${e.type === 'movie' ? `Movie${e.year ? ' · ' + e.year : ''}` : 'Show'}</div></div>
      <div class="acts"><button class="icon-btn" data-mv="${i}:-1" ${i === 0 ? 'disabled' : ''}>${ic('up', 18)}</button>
      <button class="icon-btn" data-mv="${i}:1" ${i === list.length - 1 ? 'disabled' : ''}>${ic('dn', 18)}</button></div></div>`).join('');
    $$('#so_list [data-mv]').forEach((b) => b.onclick = () => {
      const [i, dir] = b.dataset.mv.split(':').map(Number); const j = i + dir;
      [list[i], list[j]] = [list[j], list[i]]; draw();
    });
  };
  Sheet.open(`${sheetHead('Story order')}<div class="bd"><p class="muted" style="margin-top:0">Set the order things happen in the story. Episodes keep their own order within each show.</p>
    <div id="so_list"></div></div><div class="ft"><button class="btn" data-close>Cancel</button><button class="btn pri" id="so_ok">${ic('check', 18)}Use this order</button></div>`);
  draw();
  $('#so_ok').onclick = () => { d.story_order = list; d.sort = 'story'; Sheet.close(); onDone(); };
}
function orderPicker(d) {
  const multi = d.wishlist_shows.length + (d.wish_movies || []).length > 1 || d.include_movies;
  if (!multi) return '';
  return `<div class="field" style="margin-top:14px"><label>Order</label><div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
    <span class="segctl" data-order><button data-v="story" class="${d.sort === 'story' ? 'on' : ''}">Story order</button>
    <button data-v="airdate" class="${d.sort === 'airdate' ? 'on' : ''}">Release order</button></span>
    ${d.sort === 'story' ? `<button class="btn xs" data-editstory>${ic('edit', 14)}Edit story order</button>` : ''}</div></div>`;
}
function bindOrderPicker(root, d, onChange) {
  $$('[data-order] button', root).forEach((b) => b.onclick = () => {
    if (b.dataset.v === 'story') { if (!(d.story_order || []).length) return openStoryOrder(d, onChange); d.sort = 'story'; }
    else d.sort = 'airdate';
    onChange();
  });
  $$('[data-editstory]', root).forEach((b) => b.onclick = () => openStoryOrder(d, onChange));
}
function movieChips(d) {
  return (d.wish_movies || []).map((m, i) => `<span class="showchip"><span class="mini">${m.poster ? `<img src="${esc(m.poster)}" alt="">` : ''}</span>
    ${esc(m.title)}${m.year ? ` <span class="muted" style="font-weight:500">${m.year}</span>` : ''}<button data-rmmovie="${i}" aria-label="Remove ${esc(m.title)}">${ic('x', 15)}</button></span>`).join('');
}

/* Wire "Another release" / "Cancel" buttons inside a container. */
function bindQueueActs(root, ruleIdOf, after) {
  $$('[data-another]', root).forEach((b) => b.onclick = (e) => { e.stopPropagation(); busy(b, async () => {
    await api(`/api/rules/${ruleIdOf(b)}/wishlist/act`, { method: 'POST', body: { keys: [b.dataset.another], action: 'another' } });
    toast('Blocklisted that release and searching for another'); await after(); }); });
  $$('[data-cancel]', root).forEach((b) => b.onclick = (e) => { e.stopPropagation();
    if (!confirm('Stop downloading this? It will be left out of the playlist.')) return;
    busy(b, async () => {
      await api(`/api/rules/${ruleIdOf(b)}/wishlist/act`, { method: 'POST', body: { keys: [b.dataset.cancel], action: 'cancel' } });
      toast('Cancelled'); await after(); }); });
}
function contentsLine(r) {
  const names = [...(r.wishlist_shows || []).map((s) => s.title), ...(r.wish_movies || []).map((m) => m.title)];
  const wc = r.wish_counts || {};
  const coming = (wc.queued || 0) + (wc.searching || 0) + (wc.downloading || 0) + (wc.downloaded || 0) + (wc.pack || 0);
  const base = names.length ? names.join(', ') : (r.scope === 'library' ? 'From your library' : 'No shows yet');
  return base + (coming ? ` · ${coming} on the way` : '');
}
