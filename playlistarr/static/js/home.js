/* Home (ask + your playlists) and the review screen for a new playlist */
'use strict';
const EXAMPLES = ['Christmas episodes from Bob’s Burgers', 'All things Lord of the Rings, in story order',
  'Every Thanksgiving episode in my library', 'Which shows have great Christmas episodes?'];
const H = { resp: null, draft: null, items: [], prompt: '', timer: null };

Routes.home = async () => {
  const claude = App.status.claude;
  $('#view').innerHTML = `<div class="screen"><div class="wrap">
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Playlistarr</div></div>
    ${App.updateBanner || ''}
    <div class="hero"><h1>What do you want to <span>watch?</span></h1>
      ${askBox('ask', 'Describe a playlist…')}
      <div class="examples">${EXAMPLES.map((e) => `<button class="example">${esc(e)}</button>`).join('')}</div>
      <div class="mode-line">${claude ? `${ic('sparkles', 15)}Smart mode with Claude` : `Basic mode · <a href="#/settings" style="color:var(--accent)">add a Claude key</a> for smarter requests`}</div>
    </div>
    <div class="group-h">${ic('playlist', 18)}Your playlists</div>
    <div class="list" id="plist"><div class="loading"><span class="spin"></span></div></div>
    <div class="home-links"><button class="chip-btn" id="presets">${ic('calendar', 18)}Holiday presets</button>
      <a class="chip-btn" href="#/plex">${ic('playlist', 18)}All Plex playlists</a></div></div></div>`;
  const box = bindAskBox('ask', startAsk);
  $$('.example').forEach((b) => b.onclick = () => { box.set(b.textContent); $('#ask').requestSubmit(); });
  $('#presets').onclick = presetSheet;
  if (window.matchMedia('(min-width: 900px)').matches) box.focus();
  const rules = await api('/api/rules');
  $('#plist').innerHTML = rules.map((r) => {
    const wc = r.wish_counts || {};
    const coming = (wc.queued || 0) + (wc.searching || 0) + (wc.downloading || 0) + (wc.downloaded || 0) + (wc.pack || 0);
    const fresh = (wc.pending || 0) + (wc.wanted || 0);
    const meta = [];
    if (r.last_run?.count != null) meta.push(`<span class="tag">${r.last_run.count} in Plex</span>`);
    if (coming) meta.push(`<span class="tag blue">${ic('download', 12)}${coming} on the way</span>`);
    if (fresh) meta.push(`<span class="tag acc">${ic('sparkles', 12)}${fresh} new</span>`);
    if (wc.not_found) meta.push(`<span class="tag red">${wc.not_found} not found</span>`);
    if (r.season?.enabled && !r.in_season) meta.push('<span class="tag">Off season</span>');
    return `<a class="row-item link" href="#/p/${r.id}"><div class="ico-tile">${ic(r.output === 'collection' ? 'film' : 'playlist')}</div>
      <div class="grow"><div class="l1">${esc(r.playlist_title)}</div><div class="l2">${r.scope === 'shows' && (r.wishlist_shows?.length || r.wish_movies?.length)
        ? esc([...r.wishlist_shows.map((s) => s.title), ...(r.wish_movies || []).map((m) => m.title)].join(', ')) : 'From your library'}</div><div class="l3">${meta.join('')}</div></div>
      <span class="chev">${ic('right', 20)}</span></a>`;
  }).join('') || '<div class="empty" style="padding:24px">Your playlists will show up here.</div>';
};

async function startAsk(prompt) {
  H.prompt = prompt;
  const r = await api('/api/ask', { method: 'POST', body: { prompt } });
  openReview(r);
}
function openReview(r) {
  H.resp = r; H.draft = r.draft;
  H.items = r.items.map((i) => ({ ...i, checked: i.checked !== false && !(i.status === 'missing' && !canGrab(i, r)) }));
  go('#/new');
}
async function presetSheet() {
  const presets = (await api('/api/presets')).filter((p) => p.id !== 'blank');
  Sheet.open(`${sheetHead('Holiday presets')}<div class="bd"><p class="muted" style="margin-top:0">Searches your whole library. You can add shows to grab afterwards.</p>
    <div class="presets">${presets.map((p) => `<button class="preset" data-p="${p.id}"><span class="e">${p.emoji}</span>${esc(p.label)}</button>`).join('')}</div></div>`);
  $$('.preset').forEach((b) => b.onclick = () => busy(b, async () => {
    const r = await api('/api/draft/preset', { method: 'POST', body: { preset: b.dataset.p } });
    H.prompt = ''; Sheet.close(); openReview(r);
  }));
}

/* ── Review ─────────────────────────────────────────────── */
Routes.new = async () => {
  if (!H.resp) return go('#/home');
  const r = H.resp, d = H.draft;
  $('#view').innerHTML = `<div class="screen"><div class="wrap" style="max-width:900px">
    <div class="topbar back"><a class="icon-btn" href="#/home" aria-label="Back">${ic('left', 24)}</a><div class="title">New playlist</div></div>
    <div class="card">
      ${H.prompt ? `<div class="muted" style="font-style:italic;margin-bottom:6px">“${esc(H.prompt)}”</div>` : ''}
      <div class="answer">${esc(r.answer || '')}<span class="tag src ${r.source === 'claude' ? 'acc' : ''}">${r.source === 'claude' ? ic('sparkles', 12) + 'Claude' : r.source === 'preset' ? 'Preset' : 'Basic'}</span></div>
      ${r.claude_error ? `<p class="hint err-t">Claude didn’t answer (${esc(r.claude_error)}), so the basic parser was used.</p>` : ''}
      ${(r.resolved || []).filter((x) => !x.match).map((x) => `<p class="hint err-t">Couldn’t find a ${x.kind === 'movie' ? 'movie' : 'show'} called “${esc(x.query)}”.</p>`).join('')}
    </div>
    <div id="sugs"></div>
    <div class="card"><div class="field"><label>Playlist name</label><input class="input big-input" id="r_name" value="${esc(d.playlist_title)}"></div>
      <div id="r_shows" style="margin-top:16px"></div></div>
    <div id="r_list"></div>
    <details class="step" id="r_cust"><summary><span class="num">${ic('settings', 18)}</span><span class="st"><b>Customize</b><small>Keywords, months, who gets it, schedule, output</small></span><span class="chev">${ic('right', 20)}</span></summary>
      <div id="r_custbody"></div></details>
    <div class="actionbar"><a class="btn ghost" href="#/home">Cancel</a><span class="spacer"></span><button class="btn pri" id="r_create"></button></div>
  </div></div>`;
  $('#r_name').oninput = (e) => { d.playlist_title = e.target.value; d.name = e.target.value; };
  $('#r_create').onclick = (e) => busy(e.currentTarget, createFromReview);
  renderSuggestions(); renderReviewShows(); renderReviewList();
  customize({ d, host: $('#r_custbody'), ruleId: null, onChange: (f) => {
    if (LIST_FIELDS.has(f)) { renderReviewShows(); scheduleRefresh(); } else if (f === 'sort' || f === 'story_order') { renderReviewShows(); renderReviewList(); } } });
};
function renderSuggestions() {
  const s = H.resp.suggestions || [];
  $('#sugs').innerHTML = s.length ? `<div class="group-h">${ic('sparkles', 18)}Suggested shows</div><div class="list">${s.map((x, i) => {
    const added = H.draft.wishlist_shows.some((w) => w.id === x.show.id);
    return `<div class="sug">${thumb(x.show.poster, 'poster')}<div class="grow"><div class="l1"><b>${esc(x.show.title)}</b>${x.show.year ? ` <span class="muted">(${x.show.year})</span>` : ''}</div>
      <div class="l2 muted">${x.matches} matching episode${x.matches === 1 ? '' : 's'}${x.in_library ? ` · ${x.in_library} in your library` : ''}${x.why ? ` · ${esc(x.why)}` : ''}</div>
      <div class="l2 muted" style="font-size:12.5px">${x.examples.map(esc).join(' · ')}</div></div>
      <button class="btn sm ${added ? '' : 'pri'}" data-sug="${i}" ${added ? 'disabled' : ''}>${added ? ic('check', 16) : ic('plus', 16) + 'Add'}</button></div>`;
  }).join('')}</div>` : '';
  $$('[data-sug]').forEach((b) => b.onclick = () => {
    const x = s[+b.dataset.sug];
    H.draft.wishlist_shows.push({ id: x.show.id, title: x.show.title, year: x.show.year, tvdb_id: x.show.tvdb_id, poster: x.show.poster });
    H.draft.scope = 'shows'; renderSuggestions(); renderReviewShows(); refreshDraft();
  });
}
function renderReviewShows() {
  const d = H.draft;
  const kw = d.keywords.length ? `${d.keywords.slice(0, 5).map(esc).join(', ')}${d.keywords.length > 5 ? ` +${d.keywords.length - 5}` : ''}` : 'every episode';
  $('#r_shows').innerHTML = `${d.scope === 'shows' ? showChips(d) : `<div class="showchips"><span class="showchip" style="padding:0 14px">${ic('server', 16)}Your whole library</span>${movieChips(d)}<button class="showchip add" data-addshow>${ic('plus', 16)}Show</button><button class="showchip add" data-addmovie>${ic('plus', 16)}Movie</button></div>`}
    <p class="hint" style="margin-top:10px">Matching ${kw}${d.months.length && d.month_mode !== 'off' ? ` · aired ${d.months.map((m) => MONTHS[m - 1]).join('/')}` : ''}${d.include_movies ? ' · plus movies' : ''}.
      <button class="link" id="r_editmatch" style="color:var(--accent);font-weight:700">Edit</button></p>${orderPicker(d)}`;
  $$('#r_shows [data-rmmovie]').forEach((b) => b.onclick = () => { d.wish_movies.splice(+b.dataset.rmmovie, 1); renderReviewShows(); refreshDraft(); });
  $$('#r_shows [data-addmovie]').forEach((b) => b.onclick = () => openMovieSearch((m) => { d.wish_movies = [...(d.wish_movies || []), m]; renderReviewShows(); scheduleRefresh(300); },
    (d.wish_movies || []).map((m) => m.tmdb_id)));
  bindOrderPicker($('#r_shows'), d, () => { renderReviewShows(); renderReviewList(); });
  $$('#r_shows [data-rmshow]').forEach((b) => b.onclick = () => { d.wishlist_shows.splice(+b.dataset.rmshow, 1); renderReviewShows(); refreshDraft(); });
  $$('#r_shows [data-addshow]').forEach((b) => b.onclick = () => openShowSearch((s) => { d.wishlist_shows.push(s); d.scope = 'shows'; renderReviewShows(); scheduleRefresh(300); }, d.wishlist_shows.map((s) => s.id)));
  $('#r_editmatch').onclick = () => { $('#r_cust').open = true; Cust.open.add('match'); renderCustomize(); $('#r_cust').scrollIntoView({ behavior: 'smooth' }); };
}
function renderReviewList() {
  const s = localSummary(H.items), arr = { sonarr: H.resp.sonarr, radarr: H.resp.radarr };
  const missEp = H.items.filter((i) => i.status === 'missing' && i.type !== 'movie').length;
  const missMv = H.items.filter((i) => i.status === 'missing' && i.type === 'movie').length;
  $('#r_list').innerHTML = `${summaryStats(s, 'draft')}
    ${missEp && !arr.sonarr ? notice('warn', 'alert', `${missEp} episode${missEp === 1 ? ' isn’t' : 's aren’t'} in your library. <a href="#/settings">Connect Sonarr</a> to grab them.`) : ''}
    ${missMv && !arr.radarr ? notice('warn', 'alert', `${missMv} movie${missMv === 1 ? ' isn’t' : 's aren’t'} in your library. <a href="#/settings">Connect Radarr</a> to grab them.`) : ''}
    ${(H.resp.errors || []).map((e) => notice('warn', 'alert', esc(e))).join('')}
    ${H.items.length ? `<div class="toolbar"><span class="hint" style="margin:0">Tap to include or leave out</span><span class="spacer"></span>
      <button class="chip-btn" id="r_all">${ic('check', 16)}All</button><button class="chip-btn" id="r_none">${ic('x', 16)}None</button></div>` : ''}
    ${itemListHtml(H.items, 'draft', arr, H.draft) || `<div class="empty"><div class="big">${ic('search', 32)}</div><h4>Nothing matched yet</h4>Try adding a show or changing the keywords.</div>`}`;
  $$('#r_list .row-item.pick').forEach((row) => row.onclick = (e) => {
    if (e.target.closest('.acts')) return;
    const it = H.items.find((i) => i.key === row.dataset.k && i.kind === row.dataset.kind);
    if (!it || $('.cbox', row).disabled) return;
    it.checked = !it.checked; renderReviewList();
  });
  $('#r_all')?.addEventListener('click', () => { H.items.forEach((i) => { if (i.status !== 'missing' || canGrab(i, arr)) i.checked = true; }); renderReviewList(); });
  $('#r_none')?.addEventListener('click', () => { H.items.forEach((i) => i.checked = false); renderReviewList(); });
  const n = s.episodes + s.movies;
  $('#r_create').innerHTML = `${ic('check', 18)}Create playlist${n ? ` · ${n}` : ''}`;
  $('#r_create').disabled = !n;
}
function scheduleRefresh(ms = 900) { clearTimeout(H.timer); H.timer = setTimeout(refreshDraft, ms); }
async function refreshDraft() {
  $('#r_list').innerHTML = '<div class="loading"><span class="spin"></span><p class="muted">Updating the list…</p></div>';
  try {
    const off = new Set(H.items.filter((i) => !i.checked).map((i) => i.key));
    const r = await api('/api/draft/preview', { method: 'POST', body: { draft: H.draft } });
    H.resp.sonarr = r.sonarr; H.resp.radarr = r.radarr; H.resp.errors = r.errors;
    H.items = r.items.map((i) => ({ ...i, checked: !off.has(i.key) && !(i.status === 'missing' && !canGrab(i, r)) }));
  } catch (e) { toast(e.message, true); }
  if ($('#r_list')) renderReviewList();
}
async function createFromReview() {
  const d = H.draft;
  if (!d.playlist_title.trim()) { toast('Give the playlist a name', true); $('#r_name').focus(); return; }
  d.name = d.playlist_title;
  const unchecked = H.items.filter((i) => !i.checked).map((i) => i.key);
  const r = await api('/api/drafts/create', { method: 'POST', body: { draft: d, unchecked } });
  const w = r.event.wishlist || {};
  toast(`Created${r.event.targets?.[0]?.count != null ? ` with ${r.event.targets[0].count} in Plex` : ''}${w.requested ? ` · grabbing ${w.requested}` : ''}`);
  H.resp = null;
  go(`#/p/${r.rule.id}`);
}
