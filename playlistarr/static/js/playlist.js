/* A saved playlist: one list (in library + on the way), add more by prompt, customize */
'use strict';
const PL = { rule: null, draft: null, items: [], sonarr: false, tab: 'items', dirty: false };

Routes.p = async (id, tab) => {
  const rules = await api('/api/rules');
  const rule = rules.find((r) => r.id === id);
  if (!rule) return go('#/home');
  if (!(PL.draft && PL.draft.id === id && App.dirty)) { PL.draft = clone(rule); setPLDirty(false); }
  PL.rule = rule; PL.tab = tab || 'items';
  renderPL();
};
function setPLDirty(v) { App.dirty = v; App.dirtyRule = v ? PL.draft?.id : null; $('#p_save')?.classList.toggle('hidden', !v); }

function renderPL() {
  const r = PL.rule, d = PL.draft;
  $('#view').innerHTML = `<div class="screen"><div class="wrap" style="max-width:960px">
    <div class="topbar back sticky"><a class="icon-btn" href="#/home" aria-label="Back">${ic('left', 24)}</a>
      <div class="title">${esc(d.playlist_title)}<small>${esc(contentsLine(r))}${r.users?.length ? ` · +${r.users.length} people` : ''}</small></div>
      <button class="icon-btn" id="p_more" aria-label="More">${ic('more', 24)}</button></div>
    ${r.season?.enabled && !r.in_season ? notice('info', 'calendar', `Off season. It comes back on <b>${esc(r.season.start)}</b>.`) : ''}
    <div class="segs"><button class="seg ${PL.tab === 'items' ? 'on' : ''}" data-tab="items">${ic('playlist', 18)}${(r.wish_movies || []).length || r.include_movies ? 'Items' : 'Episodes'}</button>
      <button class="seg ${PL.tab === 'customize' ? 'on' : ''}" data-tab="customize">${ic('settings', 18)}Customize</button></div>
    <div id="p_body"></div>
    <div class="actionbar syncbar"><div class="syncline" id="p_sync"><span class="spin"></span>Checking Plex…</div><span class="spacer"></span>
      <button class="btn pri ${App.dirty ? '' : 'hidden'}" id="p_save">${ic('save', 18)}Save</button></div></div></div>`;
  $$('.seg').forEach((b) => b.onclick = () => { PL.tab = b.dataset.tab; history.replaceState(null, '', `#/p/${r.id}/${PL.tab}`); renderPL(); });
  $('#p_more').onclick = moreSheetPL;
  $('#p_save').onclick = (e) => busy(e.currentTarget, async () => { await savePL(); toast('Saved. Syncing to Plex'); renderPL(); });
  syncStatus();
  if (PL.tab === 'customize') customize({ d, host: $('#p_body'), ruleId: r.id, onChange: () => setPLDirty(true) });
  else renderItems();
}
async function savePL() {
  const body = {}; EDITABLE.forEach((k) => body[k] = PL.draft[k]);
  body.name = body.playlist_title;
  await api(`/api/rules/${PL.draft.id}`, { method: 'PUT', body });
  setPLDirty(false);
  const rules = await api('/api/rules');
  PL.rule = rules.find((x) => x.id === PL.draft.id); PL.draft = clone(PL.rule); PL.items = null;
}
async function applyPL() {
  if (App.dirty) await savePL();
  toast('Checking for new episodes…');
  const ev = await api(`/api/rules/${PL.rule.id}/apply`, { method: 'POST' });
  const errs = ev.targets.filter((t) => t.error), w = ev.wishlist || {};
  const bits = ev.targets.map((t) => `${t.user === 'You' ? 'Your copy' : t.user}: ${t.action}${t.count ? ` (${t.count})` : ''}`);
  if (w.requested) bits.push(`grabbing ${w.requested}`);
  if (w.pending) bits.push(`${w.pending} new to review`);
  errs.length ? toast(errs.map((t) => `${t.user}: ${t.error}`).join(' · '), true) : toast(bits.join(' · '));
  await Routes.p(PL.rule.id, PL.tab);
}
function moreSheetPL() {
  const r = PL.rule;
  Sheet.open(`${sheetHead(esc(r.playlist_title))}<div class="bd">
    <div class="field"><label>Name</label><div style="display:flex;gap:8px"><input class="input" id="m_name" value="${esc(PL.draft.playlist_title)}"><button class="btn" id="m_ren">Save</button></div></div><div style="height:12px"></div>
    <button class="row-item link" id="m_check"><div class="ico-tile">${ic('refresh')}</div><div class="grow"><div class="l1">Check for new episodes now</div><div class="l2">Looks for new matches, grabs what’s missing, syncs Plex</div></div></button>
    <button class="row-item link" id="m_lib"><div class="ico-tile">${ic('server')}</div><div class="grow"><div class="l1">Refresh from Plex</div><div class="l2">Re-read your libraries now (they're normally re-read every few minutes)</div></div></button>
    <button class="row-item link" id="m_add"><div class="ico-tile">${ic('plus')}</div><div class="grow"><div class="l1">Hand-pick from your library</div><div class="l2">Add any episode or movie you own</div></div></button>
    <button class="row-item link" id="m_dup"><div class="ico-tile">${ic('copy')}</div><div class="grow"><div class="l1">Duplicate</div><div class="l2">e.g. a collection version</div></div></button>
    <button class="row-item link" id="m_del"><div class="ico-tile" style="color:var(--red);background:rgba(240,86,91,.14)">${ic('trash')}</div><div class="grow"><div class="l1">Delete</div><div class="l2">The ${r.output} in Plex and downloaded files are kept</div></div></button></div>`);
  $('#m_check').onclick = (e) => busy(e.currentTarget, async () => { Sheet.close(); await applyPL(); });
  $('#m_lib').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/library/refresh', { method: 'POST' }); Sheet.close(); toast('Re-reading your Plex libraries…');
    setTimeout(() => { PL.items = null; renderPL(); }, 2500); });
  $('#m_ren').onclick = (e) => busy(e.currentTarget, async () => { PL.draft.playlist_title = $('#m_name').value.trim(); await savePL(); Sheet.close(); renderPL(); });
  $('#m_add').onclick = () => { Sheet.close(); setTimeout(() => openLibrarySearch((key) => api(`/api/rules/${r.id}/toggle`, { method: 'POST', body: { ratingKey: key, action: 'add' } }),
    () => { PL.items = null; renderPL(); }), 50); };
  $('#m_dup').onclick = (e) => busy(e.currentTarget, async () => { const x = await api(`/api/rules/${r.id}/duplicate`, { method: 'POST' }); Sheet.close(); go(`#/p/${x.id}`); });
  $('#m_del').onclick = (e) => { if (confirm(`Delete “${r.playlist_title}” from Playlistarr?`)) busy(e.currentTarget, async () => {
    await api(`/api/rules/${r.id}`, { method: 'DELETE' }); Sheet.close(); setPLDirty(false); go('#/home'); }); };
}

async function renderItems() {
  const body = $('#p_body');
  body.innerHTML = `<div class="card" style="padding:12px 12px 12px 14px">${askBox('more', 'Add more, e.g. “also The Office”', true)}</div>
    <div id="p_items"><div class="loading"><span class="spin"></span></div></div>`;
  bindAskBox('more', addMore);
  try {
    const r = await api(`/api/rules/${PL.rule.id}/items`);
    PL.items = r.items; PL.sonarr = r.sonarr; PL.radarr = r.radarr;
  } catch (e) { $('#p_items').innerHTML = notice('warn', 'alert', esc(e.message)); return; }
  drawItems();
}
function drawItems() {
  const items = PL.items, s = localSummary(items);
  const fresh = items.filter((i) => i.status === 'new');
  const rest = items.filter((i) => i.status !== 'new');
  $('#p_items').innerHTML = `${summaryStats({ ...s, to_grab: fresh.length }, 'rule')}
    ${fresh.length ? `<div class="notice acc" style="margin-top:16px">${ic('sparkles', 20)}<div class="grow"><b>${fresh.length} new match${fresh.length === 1 ? '' : 'es'}</b> since you set this up.</div></div>
      <div class="toolbar" style="margin-top:0"><span class="muted">Tick the ones to grab.</span><span class="spacer"></span>
      <button class="chip-btn on" id="p_graball">${ic('download', 16)}Grab all</button></div>${itemListHtml(fresh, 'rule', { sonarr: PL.sonarr, radarr: PL.radarr }, PL.rule)}` : ''}
    ${itemListHtml(rest, 'rule', { sonarr: PL.sonarr, radarr: PL.radarr }, PL.rule) || `<div class="empty"><div class="big">${ic('search', 32)}</div><h4>Nothing yet</h4>Add a show above, or change the keywords under Customize.</div>`}`;
  $$('#p_items .row-item.pick').forEach((row) => row.onclick = (e) => {
    if (e.target.closest('.acts')) return;
    const it = PL.items.find((i) => i.key === row.dataset.k && i.kind === row.dataset.kind);
    if (!it || $('.cbox', row).disabled) return;
    const btn = $('.cbox', row);
    busy(btn, async () => {
      const r = await api(`/api/rules/${PL.rule.id}/items/toggle`, { method: 'POST', body: { kind: it.kind, key: it.key, on: !it.checked } });
      PL.items = r.items; drawItems(); syncStatus();
    });
  });
  $$('#p_items [data-retry]').forEach((b) => b.onclick = () => busy(b, async () => {
    await api(`/api/rules/${PL.rule.id}/wishlist/act`, { method: 'POST', body: { keys: [b.dataset.retry], action: 'retry' } }); renderItems(); }));
  $$('#p_items [data-skip]').forEach((b) => b.onclick = () => busy(b, async () => {
    await api(`/api/rules/${PL.rule.id}/wishlist/act`, { method: 'POST', body: { keys: [b.dataset.skip], action: 'skip' } }); renderItems(); }));
  bindQueueActs($('#p_items'), () => PL.rule.id, renderItems);
  $('#p_graball')?.addEventListener('click', (e) => busy(e.currentTarget, async () => {
    const r = await api(`/api/rules/${PL.rule.id}/wishlist/act`, { method: 'POST', body: { keys: fresh.map((i) => i.key), action: 'approve' } });
    toast(r.started ? `Grabbing ${r.started}` : 'Queued'); renderItems(); }));
}

/* Add more: ask → sheet with only the new items → merge */
async function addMore(prompt) {
  const r = await api('/api/ask', { method: 'POST', body: { prompt, rule_id: PL.rule.id } });
  let items = r.items.map((i) => ({ ...i, checked: !(i.status === 'missing' && !canGrab(i, r)) }));
  const draw = () => {
    const s = localSummary(items);
    $('#am_body').innerHTML = `<div class="answer" style="margin-bottom:10px">${esc(r.answer || '')}</div>
      ${items.length ? summaryStats(s, 'draft') + itemListHtml(items, 'draft', r) : '<div class="empty">No new matches found.</div>'}`;
    $$('#am_body .row-item.pick').forEach((row) => row.onclick = () => {
      const it = items.find((i) => i.key === row.dataset.k); if (!it || $('.cbox', row).disabled) return; it.checked = !it.checked; draw(); });
    $('#am_go').disabled = !(s.episodes + s.movies);
    $('#am_go').innerHTML = `${ic('plus', 18)}Add ${s.episodes + s.movies}`;
  };
  Sheet.open(`${sheetHead('Add to playlist')}<div class="bd" id="am_body"></div><div class="ft"><button class="btn" data-close>Cancel</button><button class="btn pri" id="am_go"></button></div>`);
  draw();
  $('#am_go').onclick = (e) => busy(e.currentTarget, async () => {
    const res = await api(`/api/rules/${PL.rule.id}/merge`, { method: 'POST', body: { draft: r.draft, unchecked: items.filter((i) => !i.checked).map((i) => i.key) } });
    Sheet.close(); const w = res.event.wishlist || {};
    toast(`Added${w.requested ? ` · grabbing ${w.requested}` : ''}`);
    await Routes.p(PL.rule.id, 'items');
  });
}

/* Sync status line (replaces the old Update in Plex button) */
let syncTimer = null;
async function syncStatus() {
  clearTimeout(syncTimer);
  const el = $('#p_sync'); if (!el || !PL.rule) return;
  let st;
  try { st = await api(`/api/rules/${PL.rule.id}/sync`); } catch (e) { el.innerHTML = `${ic('alert', 18)}<span>${esc(e.message)}</span>`; return; }
  if (!$('#p_sync')) return;
  if (st.state === 'syncing') {
    el.innerHTML = '<span class="spin"></span><span>Syncing to Plex…</span>';
    syncTimer = setTimeout(syncStatus, 1500); return;
  }
  if (st.state === 'error') {
    el.className = 'syncline err';
    el.innerHTML = `${ic('alert', 18)}<span>Couldn’t sync: ${esc(st.error || 'unknown error')}</span><button class="btn xs" id="sync_now">${ic('refresh', 14)}Try again</button>`;
  } else if (st.pending) {
    el.className = 'syncline warn';
    el.innerHTML = `${ic('clock', 18)}<span>${st.exists === false ? 'Not in Plex yet' : `${st.pending} change${st.pending === 1 ? '' : 's'} not in Plex yet`}</span><button class="btn xs pri" id="sync_now">Sync now</button>`;
  } else {
    el.className = 'syncline ok';
    el.innerHTML = `${ic('checkc', 18)}<span>Plex is up to date${st.at ? ` · ${ago(st.at)}` : ''}</span>`;
  }
  $('#sync_now')?.addEventListener('click', (e) => busy(e.currentTarget, async () => {
    await api(`/api/rules/${PL.rule.id}/sync`, { method: 'POST' }); setTimeout(syncStatus, 800); }));
}
