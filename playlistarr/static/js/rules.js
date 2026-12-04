/* Rules: list, editor (setup steps), matches preview, per-rule wishlist */
'use strict';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const FIELDS = [['title', 'Title'], ['summary', 'Description'], ['genre', 'Genre'], ['collection', 'Collection'], ['label', 'Label']];
const SORTS = [['show_airdate', 'By show / movie, then date'], ['airdate', 'By air or release date'], ['episodes_first', 'Episodes first, then movies'],
  ['movies_first', 'Movies first, then episodes'], ['interleave', 'Mix: a few episodes, then a movie'], ['random', 'Shuffle']];
const CRONS = [['0 4 * * *', 'Daily at 4 am'], ['0 4 * 11,12 *', 'Daily at 4 am, Nov–Dec'], ['0 4 * * 0', 'Sundays at 4 am'], ['0 * * * *', 'Every hour']];
const EDITABLE = ['name', 'playlist_title', 'output', 'description', 'include_episodes', 'include_movies', 'libraries', 'only_shows',
  'keywords', 'exclude_words', 'fields', 'months', 'month_mode', 'unwatched_only', 'sort', 'interleave_every', 'limit_mode', 'limit_value',
  'limit_pick', 'include_owner', 'users', 'write_label', 'schedule_enabled', 'cron', 'season',
  'wishlist_shows', 'wish_ask', 'wish_auto', 'wish_after', 'wish_packs'];
const WSTATE = {
  available: ['green', 'checkc'], pending: ['acc', 'clock'], wanted: ['', 'gift'], queued: ['blue', 'send'], searching: ['blue', 'search'],
  downloading: ['blue', 'download'], downloaded: ['teal', 'check'], pack: ['purple', 'pack'], not_found: ['red', 'alert'],
  unmatched: ['yellow', 'alert'], error: ['red', 'alert'], skipped: ['', 'skip'], removed: ['', 'trash'],
};

const R = { rules: [], draft: null, preview: null, wish: null, tab: 'setup', open: new Set(['what']), presets: null };

/* ── Route ──────────────────────────────────────────────── */
Routes.rules = async (id, tab) => {
  R.rules = await api('/api/rules');
  const rule = id ? R.rules.find((r) => r.id === id) : null;
  if (id && !rule) return go('#/rules');
  if (rule) {
    if (!(R.draft && R.draft.id === id && App.dirty)) { R.draft = clone(rule); setDirty(false); }
    else Object.assign(R.draft, { last_run: rule.last_run, next_run: rule.next_run, in_season: rule.in_season, extra: rule.extra,
      exclude: rule.exclude, poster: rule.poster, wish_counts: rule.wish_counts });
    if (R.previewFor !== id) { R.preview = null; R.wish = null; R.previewFor = id; }
    R.tab = tab || 'setup';
  } else { R.draft = null; }
  $('#view').innerHTML = `<div class="screen"><div class="wrap split ${rule ? 'has-detail' : ''}">
    <div class="col-list" id="ruleList"></div><div class="col-detail" id="ruleDetail"></div></div></div>`;
  renderList();
  if (rule) renderDetail();
  else if (window.matchMedia('(min-width: 1150px)').matches && R.rules[0]) return go(`#/rules/${R.rules[0].id}`);
};

function setDirty(v) { App.dirty = v; App.dirtyRule = v ? R.draft?.id : null; const b = $('#b_save'); if (b) b.classList.toggle('pri', v); }

/* ── List ───────────────────────────────────────────────── */
function ruleTags(r) {
  const t = [];
  if (r.season?.enabled) t.push(r.in_season ? '<span class="tag green">In season</span>' : '<span class="tag">Off season</span>');
  else if (r.schedule_enabled) t.push(`<span class="tag">${ic('clock', 12)}Scheduled</span>`);
  const wc = r.wish_counts || {};
  if (wc.pending) t.push(`<span class="tag acc">${ic('gift', 12)}${wc.pending} to approve</span>`);
  const inflight = (wc.searching || 0) + (wc.downloading || 0) + (wc.queued || 0) + (wc.pack || 0);
  if (inflight) t.push(`<span class="tag blue">${ic('download', 12)}${inflight}</span>`);
  if (r.users?.length) t.push(`<span class="tag purple">${ic('users', 12)}+${r.users.length}</span>`);
  return t.join('');
}
function renderList() {
  const cur = R.draft?.id;
  $('#ruleList').innerHTML = `
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Rules</div>
      <button class="icon-btn acc" id="newRule" title="New rule">${ic('plus', 24)}</button></div>
    ${App.updateBanner || ''}
    <div class="list" style="margin-top:14px">${R.rules.map((r) => `
      <a class="row-item link ${r.id === cur ? 'on' : ''}" href="#/rules/${r.id}">
        <div class="ico-tile">${ic(r.output === 'collection' ? 'film' : 'playlist', 22)}</div>
        <div class="grow"><div class="l1">${esc(r.name)}</div><div class="l2">${esc(r.playlist_title)}</div><div class="l3">${ruleTags(r)}</div></div>
        <span class="chev">${ic('right', 20)}</span></a>`).join('') ||
      `<div class="empty"><div class="big">${ic('rules', 34)}</div><h4>No rules yet</h4>Start from a holiday preset or a blank rule.
        <br><button class="btn pri" id="newRule2">${ic('plus', 18)}New rule</button></div>`}</div>`;
  $('#newRule').onclick = newRuleSheet; $('#newRule2')?.addEventListener('click', newRuleSheet);
}
async function newRuleSheet() {
  R.presets = R.presets || await api('/api/presets');
  Sheet.open(`${sheetHead('New rule')}<div class="bd"><p class="muted" style="margin-top:0">Presets fill in keywords, months and season dates. You can change everything later.</p>
    <div class="presets">${R.presets.map((p) => `<button class="preset" data-p="${p.id}"><span class="e">${p.emoji}</span>${esc(p.label)}</button>`).join('')}</div></div>`);
  $$('.preset').forEach((b) => b.onclick = () => busy(b, async () => {
    const r = await api('/api/rules', { method: 'POST', body: { preset: b.dataset.p } });
    Sheet.close(); setDirty(false); R.draft = null; go(`#/rules/${r.id}`);
  }));
}

/* ── Detail ─────────────────────────────────────────────── */
function renderDetail() {
  const d = R.draft, wc = d.wish_counts || {};
  const host = $('#ruleDetail');
  const nMatch = R.preview ? R.preview.included.length : null;
  host.innerHTML = `
    <div class="topbar back sticky">
      <a class="icon-btn back-btn" href="#/rules" aria-label="Back">${ic('left', 24)}</a>
      <div class="title">${esc(d.name)}<small>${d.output === 'collection' ? 'Collection' : 'Playlist'} · ${esc(d.playlist_title)}</small></div>
      <button class="icon-btn" id="b_more" aria-label="More">${ic('more', 24)}</button>
    </div>
    <div class="segs">
      <button class="seg ${R.tab === 'setup' ? 'on' : ''}" data-tab="setup">${ic('settings', 18)}Setup</button>
      <button class="seg ${R.tab === 'matches' ? 'on' : ''}" data-tab="matches">${ic('eye', 18)}Matches${nMatch != null ? `<span class="n">${nMatch}</span>` : ''}</button>
      <button class="seg ${R.tab === 'wishlist' ? 'on' : ''}" data-tab="wishlist">${ic('gift', 18)}Wishlist${wc.pending ? `<span class="n">${wc.pending}</span>` : ''}</button>
    </div>
    <div id="tabBody"></div>
    <div class="actionbar">
      <button class="btn ${App.dirty ? 'pri' : ''}" id="b_save">${ic('save', 18)}Save</button>
      <span class="spacer"></span>
      <button class="btn pri" id="b_apply">${ic('play', 18)}Apply to Plex</button>
    </div>`;
  $$('.seg', host).forEach((b) => b.onclick = () => { R.tab = b.dataset.tab; history.replaceState(null, '', `#/rules/${d.id}/${R.tab}`); renderDetail(); });
  $('#b_more').onclick = moreSheet;
  $('#b_save').onclick = (e) => busy(e.currentTarget, async () => { await saveRule(); toast('Saved'); });
  $('#b_apply').onclick = (e) => busy(e.currentTarget, applyFlow);
  if (R.tab === 'setup') renderSetup();
  else if (R.tab === 'matches') renderMatches();
  else renderRuleWishlist();
}
function moreSheet() {
  const d = R.draft;
  Sheet.open(`${sheetHead(esc(d.name))}<div class="bd">
    <button class="row-item link" id="m_dup"><div class="ico-tile">${ic('copy')}</div><div class="grow"><div class="l1">Duplicate rule</div><div class="l2">e.g. a collection version of this playlist</div></div></button>
    <button class="row-item link" id="m_add"><div class="ico-tile">${ic('plus')}</div><div class="grow"><div class="l1">Hand-pick items from your library</div><div class="l2">Add episodes or movies the keywords miss</div></div></button>
    <button class="row-item link" id="m_del"><div class="ico-tile" style="color:var(--red);background:rgba(240,86,91,.14)">${ic('trash')}</div><div class="grow"><div class="l1">Delete rule</div><div class="l2">The ${d.output} in Plex is kept</div></div></button></div>`);
  $('#m_dup').onclick = (e) => busy(e.currentTarget, async () => {
    if (App.dirty) await saveRule();
    const r = await api(`/api/rules/${d.id}/duplicate`, { method: 'POST' }); Sheet.close(); toast('Duplicated'); go(`#/rules/${r.id}`);
  });
  $('#m_add').onclick = () => { Sheet.close(); openLibrarySearch({ type: 'rule', id: d.id }); };
  $('#m_del').onclick = (e) => { if (confirm(`Delete rule “${d.name}”?`)) busy(e.currentTarget, async () => {
    await api(`/api/rules/${d.id}`, { method: 'DELETE' }); Sheet.close(); setDirty(false); R.draft = null; go('#/rules'); }); };
}
async function saveRule() {
  const body = {}; EDITABLE.forEach((k) => body[k] = R.draft[k]);
  await api(`/api/rules/${R.draft.id}`, { method: 'PUT', body });
  setDirty(false);
  R.rules = await api('/api/rules');
  const fresh = R.rules.find((r) => r.id === R.draft.id); if (fresh) R.draft = clone(fresh);
  renderList(); $('#b_save')?.classList.remove('pri');
}
function set(field, value, rerender) { R.draft[field] = value; setDirty(true); if (rerender) renderSetup(); }

/* ── Setup tab ──────────────────────────────────────────── */
function chipInput(field, placeholder, neg) {
  return `<div class="chips" data-chips="${field}">${R.draft[field].map((v, i) =>
    `<span class="chip ${neg ? 'neg' : ''}">${esc(v)}<button data-i="${i}" aria-label="Remove">${ic('x', 14)}</button></span>`).join('')}
    <input type="text" placeholder="${esc(placeholder)}" enterkeyhint="done"></div>`;
}
function bindChips(field) {
  const box = $(`[data-chips="${field}"]`); if (!box) return;
  const input = $('input', box);
  const refocus = () => $(`[data-chips="${field}"] input`)?.focus();
  const commit = (focus) => {
    const vals = input.value.split(',').map((s) => s.trim()).filter(Boolean);
    if (!vals.length) return;
    set(field, [...new Set([...R.draft[field], ...vals])], true); if (focus) refocus();
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); commit(true); }
    else if (e.key === 'Backspace' && !input.value && R.draft[field].length) { R.draft[field].pop(); setDirty(true); renderSetup(); refocus(); }
  });
  input.addEventListener('blur', () => commit(false));
  $$('.chip button', box).forEach((b) => b.addEventListener('mousedown', (e) => { e.preventDefault(); R.draft[field].splice(+b.dataset.i, 1); setDirty(true); renderSetup(); }));
}
function step(id, icon, title, sub, body) {
  return `<details class="step" data-step="${id}" ${R.open.has(id) ? 'open' : ''}><summary><span class="num">${ic(icon, 18)}</span>
    <span class="st"><b>${title}</b><small>${sub}</small></span><span class="chev">${ic('right', 20)}</span></summary><div class="body">${body}</div></details>`;
}
function renderSetup() {
  const d = R.draft, isCol = d.output === 'collection';
  const libs = (App.status.libraries || []).filter((l) => (l.type === 'show' && d.include_episodes) || (l.type === 'movie' && d.include_movies));
  const users = App.users || [];
  const whoSub = isCol ? 'Shared library collection' : [d.include_owner ? 'You' : null, ...d.users.map((id) => users.find((u) => u.id === id)?.name || 'user')].filter(Boolean).join(', ') || 'Nobody yet';
  const sonarrOk = App.status.sonarr;
  const body = $('#tabBody');
  body.innerHTML = `
  ${d.season.enabled && !d.in_season ? notice('info', 'calendar', `Off season. Scheduled runs keep the ${d.output} removed until <b>${esc(d.season.start)}</b>. <b>Apply to Plex</b> still works now.`) : ''}
  ${step('what', 'sparkles', 'What to match', `${d.keywords.length} keyword${d.keywords.length === 1 ? '' : 's'}${d.exclude_words.length ? ` · ${d.exclude_words.length} never-match` : ''}${d.month_mode !== 'off' && d.months.length ? ' · air months' : ''}`, `
    <div class="field"><label>Keywords</label>${chipInput('keywords', 'Add a keyword…')}<p class="hint">Whole words, any case. Press Enter or type a comma to add.</p></div>
    <div class="field"><label>Never match</label>${chipInput('exclude_words', 'e.g. doc holiday', true)}<p class="hint">If one of these is in the title or the matched text, the item is left out.</p></div>
    <div class="field"><label>Look for keywords in</label><div class="pills">${FIELDS.map(([v, l]) =>
      `<button class="pillopt ${d.fields.includes(v) ? 'on' : ''}" data-field="${v}">${d.fields.includes(v) ? ic('check', 16) : ''}${l}</button>`).join('')}</div>
      <p class="hint">Genre, collection and label come from the show for episodes, so a matching show brings in all its episodes.</p></div>
    <div class="field"><label>Air or release month</label><div class="months">${MONTHS.map((m, i) => `<button data-m="${i + 1}" class="${d.months.includes(i + 1) ? 'on' : ''}">${m}</button>`).join('')}</div>
      ${selectHtml('f_mm', [['off', 'Ignore months'], ['and', 'Keyword AND aired in these months (fewer false hits)'], ['or', 'Keyword OR aired in these months (catches vague titles)']], d.month_mode)}
      ${d.month_mode === 'or' ? '<p class="hint" style="color:var(--yellow)">“OR” adds every episode that aired in those months. Pair it with “Only these shows”.</p>' : ''}</div>
    ${sw('f_unw', 'Unwatched only', d.unwatched_only, 'Uses each person’s own watch history')}`)}

  ${step('where', 'tv', 'Where to look', [d.include_episodes && 'TV episodes', d.include_movies && 'Movies'].filter(Boolean).join(' + ') || 'Nothing selected', `
    <div class="pills"><button class="pillopt ${d.include_episodes ? 'on' : ''}" id="f_eps">${ic('tv', 16)}TV episodes</button>
      <button class="pillopt ${d.include_movies ? 'on' : ''}" id="f_mov">${ic('film', 16)}Movies</button></div>
    <div class="field"><label>Libraries</label><div class="pills">${libs.map((l) => {
      const on = !d.libraries.length || d.libraries.includes(l.title);
      return `<button class="pillopt ${on ? 'on' : ''}" data-lib="${esc(l.title)}">${on ? ic('check', 16) : ''}${esc(l.title)}</button>`; }).join('') || '<span class="muted">No matching libraries</span>'}</div></div>
    ${d.include_episodes ? `<div class="field"><label>Only these shows</label>${chipInput('only_shows', 'Exact Plex show title…')}<p class="hint">Leave empty to search every show you have.</p></div>` : ''}`)}

  ${step('wish', 'gift', 'Wishlist', d.wishlist_shows.length ? `${d.wishlist_shows.length} show${d.wishlist_shows.length === 1 ? '' : 's'} · ${d.wish_ask ? 'ask first' : d.wish_auto ? 'automatic' : 'manual'}` : 'Find matching episodes you don’t own yet', `
    <p class="hint" style="margin-top:-6px">Add shows, including ones not in your library. Matching episodes are looked up online, and Sonarr downloads <b>only those episodes</b>.</p>
    ${!sonarrOk ? notice('warn', 'alert', 'Sonarr isn’t connected yet. <a href="#/settings">Set it up in Settings</a> to download episodes.') : ''}
    <div>${d.wishlist_shows.map((s, i) => `<div class="row-item nowrap" style="background:var(--bg-2)">${thumb(s.poster, 'poster')}
      <div class="grow"><div class="l1">${esc(s.title)}</div><div class="l2">${[s.year, s.network].filter(Boolean).map(esc).join(' · ')}${s.tvdb_id ? '' : ' · <span class="err-t">no TVDB id</span>'}</div></div>
      <div class="acts"><button class="icon-btn" data-rmshow="${i}" aria-label="Remove">${ic('x', 20)}</button></div></div>`).join('')}
      <button class="btn sm" id="f_addshow">${ic('plus', 16)}Add show</button></div>
    ${sw('f_ask', 'Ask me first', d.wish_ask, 'New matches wait in the Wishlist for your OK')}
    ${sw('f_auto', 'Download automatically', d.wish_auto, d.wish_ask ? 'Approved episodes go to Sonarr right away' : 'New matches go straight to Sonarr')}
    ${sw('f_packs', 'Allow season packs', d.wish_packs, 'If an episode isn’t found alone, grab its season, keep the episodes you want, delete the rest')}
    <div class="field"><label>After the season</label><div><span class="segctl" id="f_after">
      <button data-v="keep" class="${d.wish_after !== 'delete' ? 'on' : ''}">Keep files</button><button data-v="delete" class="${d.wish_after === 'delete' ? 'on' : ''}">Delete files</button></span></div>
      <p class="hint">${d.wish_after === 'delete' ? 'Episodes Playlistarr downloaded are deleted when the season ends and downloaded again next season.' : 'Downloaded episodes stay in your library.'}${d.season.enabled ? '' : ' Turn on <b>Seasonal</b> under When for this to apply.'}</p></div>`)}

  ${step('who', 'users', 'Who gets it', esc(whoSub), isCol ? notice('info', 'info', 'Collections belong to the library, so everyone with access sees the same one.') : `
    <div class="users"><button class="user ${d.include_owner ? 'on' : ''}" data-owner><span class="av">${ic('server', 16)}</span>You</button>
      ${users.map((u) => `<button class="user ${d.users.includes(u.id) ? 'on' : ''}" data-uid="${u.id}"><span class="av">${u.thumb ? `<img src="${esc(u.thumb)}" alt="">` : esc(u.name[0] || '?')}</span>${esc(u.name)}</button>`).join('')}</div>
    ${App.usersErr ? `<p class="hint err-t">Couldn’t load Plex users: ${esc(App.usersErr)}</p>` : '<p class="hint">Each person gets their own copy, built from what they can see.</p>'}`)}

  ${step('when', 'calendar', 'When', d.season.enabled ? `Seasonal ${esc(d.season.start)} → ${esc(d.season.end)}` : d.schedule_enabled ? (CRONS.find((c) => c[0] === d.cron)?.[1] || d.cron) : 'Only when you press Apply', `
    ${sw('f_sch', 'Run automatically', d.schedule_enabled, 'Rebuilds the playlist and checks the wishlist')}
    <div class="grid2">${selectHtml('f_cronp', [...CRONS, ['', 'Custom…']], CRONS.some((c) => c[0] === d.cron) ? d.cron : '')}
      <input class="input mono" id="f_cron" value="${esc(d.cron)}" placeholder="cron, e.g. 0 4 * * *"></div>
    ${sw('f_season', 'Seasonal', d.season.enabled, 'Builds it when the season starts and removes it after it ends')}
    <div class="grid2"><div class="field"><label>Season starts (MM-DD)</label><input class="input" id="f_ss" value="${esc(d.season.start)}" inputmode="numeric"></div>
      <div class="field"><label>Season ends (MM-DD)</label><input class="input" id="f_se" value="${esc(d.season.end)}" inputmode="numeric"></div></div>
    <div class="field"><label>When the season ends</label>${selectHtml('f_soff', [['delete', `Delete the ${d.output}`], ['empty', `Empty the ${d.output}`]], d.season.off_action)}</div>
    <p class="hint">Last run: ${d.last_run ? `${d.last_run.ok ? '<span class="ok-t">OK</span>' : '<span class="err-t">failed</span>'} · ${when(d.last_run.at)} (${esc(d.last_run.trigger)})` : 'never'}${d.next_run ? ` · Next: <b>${when(d.next_run)}</b>` : ''}</p>`)}

  ${step('out', 'playlist', 'Name & output', `${isCol ? 'Collection' : 'Playlist'} · ${SORTS.find((s) => s[0] === d.sort)?.[1] || ''}`, `
    <div class="grid2"><div class="field"><label>Rule name</label><input class="input" id="f_name" value="${esc(d.name)}"></div>
      <div class="field"><label>${isCol ? 'Collection' : 'Playlist'} title in Plex</label><input class="input" id="f_title" value="${esc(d.playlist_title)}"></div></div>
    <div class="field"><label>Create a</label><div><span class="segctl" id="f_out"><button data-v="playlist" class="${!isCol ? 'on' : ''}">Playlist</button><button data-v="collection" class="${isCol ? 'on' : ''}">Collection</button></span></div>
      <p class="hint">${isCol ? 'Collections sit in a movie library and can be pinned to Home. Movies only.' : 'Playlists play straight through and can mix episodes and movies.'}</p></div>
    <div class="grid2"><div class="field"><label>Order</label>${selectHtml('f_sort', SORTS, d.sort)}</div>
      ${d.sort === 'interleave' ? `<div class="field"><label>Episodes between movies</label><input class="input" type="number" min="1" max="20" id="f_every" value="${d.interleave_every}"></div>` : '<div></div>'}</div>
    <div class="grid2"><div class="field"><label>Size limit</label>${selectHtml('f_lm', [['none', 'No limit'], ['count', 'Max number of items'], ['minutes', 'Max total minutes']], d.limit_mode)}</div>
      ${d.limit_mode !== 'none' ? `<div class="field"><label>${d.limit_mode === 'count' ? 'Items' : 'Minutes'}</label><div style="display:flex;gap:8px"><input class="input" type="number" min="1" id="f_lv" value="${d.limit_value || ''}">
        ${selectHtml('f_lp', [['first', 'First'], ['random', 'Random']], d.limit_pick)}</div></div>` : '<div></div>'}</div>
    <div class="field"><label>Description in Plex</label><textarea class="input" id="f_desc" placeholder="Optional">${esc(d.description)}</textarea></div>
    <div class="field"><label>Poster</label><div class="poster-pick">${d.poster ? `<div class="thumb poster"><img src="/api/rules/${d.id}/poster?t=${Date.now()}" alt=""></div>` : `<div class="thumb poster"></div>`}
      <label class="btn sm">${ic('upload', 16)}Upload<input type="file" id="f_poster" accept="image/png,image/jpeg,image/webp" hidden></label>
      ${d.poster ? `<button class="btn sm ghost danger" id="f_poster_rm">Remove</button>` : ''}</div></div>
    <div class="field"><label>Add a Plex label to matches</label><input class="input" id="f_label" value="${esc(d.write_label)}" placeholder="e.g. Christmas (optional)">
      <p class="hint">Lets you filter by it in Plex. Removed again when an item stops matching.</p></div>`)}
  <div style="height:8px"></div>`;
  bindSetup();
}
function bindSetup() {
  const d = R.draft, on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
  $$('details.step').forEach((el) => el.addEventListener('toggle', () => el.open ? R.open.add(el.dataset.step) : R.open.delete(el.dataset.step)));
  ['keywords', 'exclude_words', 'only_shows'].forEach(bindChips);
  $$('[data-field]').forEach((b) => b.onclick = () => { const f = b.dataset.field; set('fields', d.fields.includes(f) ? d.fields.filter((x) => x !== f) : [...d.fields, f], true); });
  $$('.months button').forEach((b) => b.onclick = () => { const m = +b.dataset.m; set('months', d.months.includes(m) ? d.months.filter((x) => x !== m) : [...d.months, m].sort((a, b) => a - b), true); });
  on('#f_mm', 'change', (e) => set('month_mode', e.target.value, true));
  on('#f_unw', 'change', (e) => set('unwatched_only', e.target.checked));
  on('#f_eps', 'click', () => set('include_episodes', !d.include_episodes, true));
  on('#f_mov', 'click', () => set('include_movies', !d.include_movies, true));
  $$('[data-lib]').forEach((b) => b.onclick = () => {
    const all = $$('[data-lib]').map((x) => x.dataset.lib);
    let cur = d.libraries.length ? [...d.libraries] : [...all];
    cur = cur.includes(b.dataset.lib) ? cur.filter((x) => x !== b.dataset.lib) : [...cur, b.dataset.lib];
    set('libraries', cur.length === all.length ? [] : cur, true);
  });
  $$('[data-rmshow]').forEach((b) => b.onclick = () => { d.wishlist_shows.splice(+b.dataset.rmshow, 1); setDirty(true); renderSetup(); });
  on('#f_addshow', 'click', () => openShowSearch());
  on('#f_ask', 'change', (e) => set('wish_ask', e.target.checked, true));
  on('#f_auto', 'change', (e) => set('wish_auto', e.target.checked, true));
  on('#f_packs', 'change', (e) => set('wish_packs', e.target.checked));
  $$('#f_after button').forEach((b) => b.onclick = () => set('wish_after', b.dataset.v, true));
  $$('[data-owner]').forEach((b) => b.onclick = () => set('include_owner', !d.include_owner, true));
  $$('[data-uid]').forEach((b) => b.onclick = () => { const id = b.dataset.uid; set('users', d.users.includes(id) ? d.users.filter((x) => x !== id) : [...d.users, id], true); });
  on('#f_sch', 'change', (e) => set('schedule_enabled', e.target.checked));
  on('#f_cronp', 'change', (e) => { if (e.target.value) { $('#f_cron').value = e.target.value; set('cron', e.target.value); } });
  on('#f_cron', 'input', (e) => set('cron', e.target.value.trim()));
  on('#f_season', 'change', (e) => { d.season.enabled = e.target.checked; setDirty(true); });
  on('#f_ss', 'input', (e) => { d.season.start = e.target.value.trim(); setDirty(true); });
  on('#f_se', 'input', (e) => { d.season.end = e.target.value.trim(); setDirty(true); });
  on('#f_soff', 'change', (e) => { d.season.off_action = e.target.value; setDirty(true); });
  on('#f_name', 'input', (e) => set('name', e.target.value));
  on('#f_title', 'input', (e) => set('playlist_title', e.target.value));
  $$('#f_out button').forEach((b) => b.onclick = () => set('output', b.dataset.v, true));
  on('#f_sort', 'change', (e) => set('sort', e.target.value, true));
  on('#f_every', 'input', (e) => set('interleave_every', +e.target.value || 3));
  on('#f_lm', 'change', (e) => set('limit_mode', e.target.value, true));
  on('#f_lv', 'input', (e) => set('limit_value', +e.target.value || 0));
  on('#f_lp', 'change', (e) => set('limit_pick', e.target.value));
  on('#f_desc', 'input', (e) => set('description', e.target.value));
  on('#f_label', 'input', (e) => set('write_label', e.target.value));
  on('#f_poster', 'change', (e) => busy(null, async () => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    const r = await api(`/api/rules/${d.id}/poster`, { method: 'POST', body: fd });
    d.poster = r.poster; toast('Poster saved. It’s sent to Plex on the next run'); renderSetup();
  }));
  on('#f_poster_rm', 'click', (e) => busy(e.currentTarget, async () => { await api(`/api/rules/${d.id}/poster`, { method: 'DELETE' }); d.poster = null; renderSetup(); }));
}

/* ── TVmaze show search (wishlist) ──────────────────────── */
function openShowSearch() {
  Sheet.open(`${sheetHead('Add a show')}<div class="bd"><div class="searchbox">${ic('search', 20)}<input id="tvq" placeholder="Search any TV show…" autocomplete="off" enterkeyhint="search"></div>
    <div id="tvres" style="margin-top:14px"><p class="muted">Shows don’t need to be in your library. Episode lists come from TVmaze.</p></div></div>`);
  const q = $('#tvq'); let t; q.focus();
  q.oninput = () => { clearTimeout(t); t = setTimeout(run, 350); };
  async function run() {
    if (q.value.trim().length < 2) return;
    $('#tvres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
    try {
      const res = await api('/api/tvmaze/search?q=' + encodeURIComponent(q.value.trim()));
      const have = new Set(R.draft.wishlist_shows.map((s) => s.id));
      $('#tvres').innerHTML = res.map((s, i) => `<div class="row-item" style="background:var(--card)">${thumb(s.poster, 'poster')}
        <div class="grow"><div class="l1">${esc(s.title)}${s.year ? ` (${s.year})` : ''}</div><div class="l2">${[s.network, s.status].filter(Boolean).map(esc).join(' · ')}</div>
          ${s.tvdb_id ? '' : '<div class="l3"><span class="tag red">No TVDB id: Sonarr can’t add this one</span></div>'}</div>
        <div class="acts"><button class="btn sm ${have.has(s.id) ? '' : 'pri'}" data-i="${i}" ${have.has(s.id) ? 'disabled' : ''}>${have.has(s.id) ? ic('check', 16) + 'Added' : ic('plus', 16) + 'Add'}</button></div></div>`).join('')
        || '<p class="muted">No shows found.</p>';
      $$('#tvres [data-i]').forEach((b) => b.onclick = () => {
        const s = res[+b.dataset.i];
        R.draft.wishlist_shows.push({ id: s.id, title: s.title, year: s.year, tvdb_id: s.tvdb_id, poster: s.poster, network: s.network });
        setDirty(true); b.disabled = true; b.classList.remove('pri'); b.innerHTML = ic('check', 16) + 'Added';
      });
    } catch (e) { $('#tvres').innerHTML = `<p class="err-t">${esc(e.message)}</p>`; }
  }
  Sheet.onClose = () => { if (R.tab === 'setup') renderSetup(); };
}

/* ── Matches tab (library preview) ──────────────────────── */
async function runPreview() {
  R.preview = await api(`/api/rules/${R.draft.id}/preview`, { method: 'POST' });
  R.previewFor = R.draft.id;
}
function reasonTag(e) {
  if (!e.reason) return '';
  const map = { title: 'acc', summary: 'blue', genre: 'purple', collection: 'purple', label: 'purple', month: 'teal', added: 'green', wishlist: 'green' };
  const label = e.reason === 'added' ? 'Hand-picked' : e.reason === 'wishlist' ? 'From wishlist' : e.reason === 'month' ? `Aired ${esc(e.detail)}` : `${esc(e.reason)}: ${esc(e.detail || '')}`;
  return `<span class="tag ${map[e.reason] || ''}">${label}</span>`;
}
function itemRow(e, acts = '', o = {}) {
  const movie = e.type === 'movie';
  const sub = movie ? `Movie${e.year ? ' · ' + e.year : ''}` : `${esc(e.show)} · ${sxe(e.season, e.episode)}${e.aired ? ' · ' + e.aired : ''}`;
  return `<div class="row-item ${o.out ? 'out' : ''}" data-key="${e.ratingKey}">${o.grip ? `<span class="grip">${ic('grip', 18)}</span>` : ''}
    ${thumb(e.thumb, movie ? 'poster' : '')}<div class="grow"><div class="l1">${esc(e.title)}</div><div class="l2">${sub}${e.watched ? ' · watched' : ''}</div>
    ${o.notag ? '' : `<div class="l3">${reasonTag(e)}</div>`}</div><div class="acts">${acts}</div></div>`;
}
async function renderMatches() {
  const body = $('#tabBody');
  if (!R.preview) {
    body.innerHTML = '<div class="loading"><span class="spin"></span><p class="muted">Scanning your libraries…</p></div>';
    try { if (App.dirty) await saveRule(); await runPreview(); } catch (e) { body.innerHTML = notice('warn', 'alert', esc(e.message)); return; }
    renderDetail(); return;
  }
  const p = R.preview, d = p.diff;
  const eps = p.included.filter((e) => e.type !== 'movie').length;
  const diffTags = !d.exists ? '<span class="tag acc">New: will be created</span>'
    : [d.added.length && `<span class="tag green">+${d.added.length} new</span>`, d.removed.length && `<span class="tag red">−${d.removed.length} removed</span>`,
      d.reordered && '<span class="tag">Reordered</span>'].filter(Boolean).join('') || '<span class="tag">No changes vs Plex</span>';
  body.innerHTML = `
    <div class="stats"><div class="stat acc"><b>${p.included.length}</b><span>Items</span></div><div class="stat"><b>${eps}</b><span>Episodes</span></div>
      <div class="stat"><b>${p.included.length - eps}</b><span>Movies</span></div><div class="stat"><b>${Math.floor(p.total_minutes / 60)}h${pad(p.total_minutes % 60)}</b><span>Runtime</span></div></div>
    <div class="toolbar"><div class="diff">${diffTags}<span class="tag">vs ${p.preview_for === 'You' ? 'your' : esc(p.preview_for) + '’s'} copy</span></div><span class="spacer"></span>
      <button class="chip-btn" id="pv_add">${ic('plus', 18)}Add</button><button class="chip-btn" id="pv_ref">${ic('refresh', 18)}Refresh</button></div>
    ${p.warnings.map((w) => notice('warn', 'alert', esc(w))).join('')}
    ${p.trimmed ? notice('info', 'info', `${p.trimmed} more matched but the size limit left them out.`) : ''}
    ${p.missing.length ? notice('warn', 'alert', `Hand-picked but not in your library: ${p.missing.map(esc).join(', ')}`) : ''}
    <div class="group-h">${ic('eye', 18)}In the ${R.draft.output}</div>
    <div class="list">${p.included.map((e) => itemRow(e, e.reason === 'added' ? `<button class="btn xs" data-act="remove_extra">Remove</button>`
      : e.reason === 'wishlist' ? '' : `<button class="btn xs" data-act="exclude">Exclude</button>`)).join('') ||
      `<div class="empty"><div class="big">${ic('search', 32)}</div><h4>No matches in your library</h4>Try more keywords, or add shows to the Wishlist.</div>`}</div>
    ${p.excluded.length ? `<div class="group-h">${ic('x', 18)}Excluded<span class="n">${p.excluded.length}</span></div>
      <div class="list">${p.excluded.map((e) => itemRow(e, `<button class="btn xs" data-act="include">Include</button>`, { out: true })).join('')}</div>` : ''}`;
  $('#pv_ref').onclick = (e) => busy(e.currentTarget, async () => { await runPreview(); renderDetail(); });
  $('#pv_add').onclick = () => openLibrarySearch({ type: 'rule', id: R.draft.id });
  $$('#tabBody [data-act]').forEach((b) => b.onclick = () => busy(b, async () => {
    await api(`/api/rules/${R.draft.id}/toggle`, { method: 'POST', body: { ratingKey: b.closest('.row-item').dataset.key, action: b.dataset.act } });
    await runPreview(); renderDetail();
  }));
}

async function applyFlow() {
  if (App.dirty) await saveRule();
  await runPreview();
  const p = R.preview, d = p.diff, kind = R.draft.output;
  const list = (arr, cls, sign) => arr.length ? `<div class="group-h" style="margin-left:0;margin-right:0"><span class="${cls}">${sign}${arr.length}</span></div>
    <div class="muted" style="max-height:170px;overflow:auto;font-size:14px">${arr.slice(0, 80).map(esc).join('<br>')}${arr.length > 80 ? `<br>…and ${arr.length - 80} more` : ''}</div>` : '';
  const wishNote = R.draft.wishlist_shows.length ? notice('acc', 'gift', `The wishlist is checked too. ${R.draft.wish_ask ? 'New episodes will wait for your approval.' : R.draft.wish_auto ? 'New episodes go straight to Sonarr.' : 'New episodes are listed for you to request.'}`) : '';
  Sheet.open(`${sheetHead(`Apply “${esc(R.draft.playlist_title)}”?`)}<div class="bd">
    <p style="margin-top:0">${d.exists ? `Updates the ${kind}` : `Creates a new ${kind}`} with <b>${p.included.length}</b> items for <b>${p.targets.map(esc).join(', ')}</b>.</p>
    ${d.exists && !d.added.length && !d.removed.length && !d.reordered ? notice('info', 'info', 'Nothing changes in your copy. Other people’s copies are still checked.') : ''}
    ${list(d.added, 'ok-t', '+')}${list(d.removed, 'err-t', '−')}${wishNote}</div>
    <div class="ft"><button class="btn" data-close>Cancel</button><button class="btn pri" id="doApply">${ic('play', 18)}Apply</button></div>`);
  $('#doApply').onclick = (e) => busy(e.currentTarget, async () => {
    const r = await api(`/api/rules/${R.draft.id}/apply`, { method: 'POST' });
    Sheet.close();
    const errs = r.targets.filter((t) => t.error);
    const w = r.wishlist || {};
    const extra = [w.requested && `${w.requested} sent to Sonarr`, w.pending && `${w.pending} to approve`].filter(Boolean).join(' · ');
    errs.length ? toast(errs.map((t) => `${t.user}: ${t.error}`).join(' · '), true)
      : toast(r.targets.map((t) => `${t.user}: ${t.action}${t.count ? ` (${t.count})` : ''}`).join(' · ') + (extra ? ' · ' + extra : ''));
    R.wish = null; await runPreview(); await Routes.rules(R.draft.id, R.tab);
  });
}

/* ── Library search sheet (hand-pick for rules / add to playlists) ── */
function openLibrarySearch(mode) {
  mode.changed = false;
  Sheet.open(`${sheetHead('Add from your library')}<div class="bd"><div class="searchbox">${ic('search', 20)}<input id="libq" placeholder="Show, episode or movie title…" autocomplete="off" enterkeyhint="search"></div>
    <div id="libres" style="margin-top:14px"></div></div>`, async () => {
    if (!mode.changed) return;
    if (mode.type === 'rule') { await runPreview().catch(() => {}); if ($('#ruleDetail')) renderDetail(); }
    else if (mode.after) mode.after();
  });
  const q = $('#libq'); let t; q.focus();
  q.oninput = () => { clearTimeout(t); t = setTimeout(run, 300); };
  const addBtn = (e) => `<button class="btn xs pri" data-add="${e.ratingKey}">${ic('plus', 14)}Add</button>`;
  async function run() {
    if (q.value.trim().length < 2) return;
    $('#libres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
    const r = await api('/api/search?q=' + encodeURIComponent(q.value.trim())).catch((e) => (toast(e.message, true), { shows: [], items: [] }));
    $('#libres').innerHTML = `${r.shows.length ? `<div class="lbl" style="margin-bottom:8px">Shows: tap to browse episodes</div><div class="shows-strip">${r.shows.map((s) =>
      `<button class="show-card" data-show="${s.ratingKey}">${thumb(s.thumb, 'poster')}${esc(s.title)}</button>`).join('')}</div>` : ''}
      <div class="lbl" style="margin:12px 0 8px">Episodes & movies</div>${r.items.map((e) => itemRow(e, addBtn(e), { notag: true })).join('') || '<p class="muted">No titles match.</p>'}`;
    bind();
  }
  function bind() {
    $$('#libres [data-show]').forEach((el) => el.onclick = async () => {
      $('#libres').innerHTML = '<div class="loading"><span class="spin"></span></div>';
      const r = await api(`/api/shows/${el.dataset.show}/episodes`);
      let html = `<button class="btn sm" id="libback">${ic('left', 16)}Back</button><h3>${esc(r.title)}</h3>`, season = null;
      for (const e of r.episodes) {
        if (e.season !== season) { season = e.season; html += `<div class="lbl" style="margin:14px 0 8px">${season === 0 ? 'Specials' : 'Season ' + season}</div>`; }
        html += itemRow(e, addBtn(e), { notag: true });
      }
      $('#libres').innerHTML = html; $('#libback').onclick = run; bind();
    });
    $$('#libres [data-add]').forEach((b) => b.onclick = () => busy(b, async () => {
      if (mode.type === 'rule') await api(`/api/rules/${mode.id}/toggle`, { method: 'POST', body: { ratingKey: b.dataset.add, action: 'add' } });
      else await api(`/api/playlists/${mode.id}/add${mode.uq || ''}`, { method: 'POST', body: { ratingKeys: [b.dataset.add] } });
      mode.changed = true; setTimeout(() => { b.innerHTML = ic('check', 14) + 'Added'; b.disabled = true; b.classList.remove('pri'); });
    }));
  }
}

/* ── Per-rule wishlist tab ──────────────────────────────── */
function wishRow(i, ruleId) {
  const [cls, icon] = WSTATE[i.state] || ['', 'info'];
  const acts = [];
  if (i.state === 'pending') acts.push(`<button class="btn xs pri" data-w="approve">${ic('check', 14)}Approve</button>`, `<button class="btn xs" data-w="skip">Skip</button>`);
  else if (i.state === 'wanted') acts.push(`<button class="btn xs pri" data-w="get">${ic('download', 14)}Get</button>`, `<button class="btn xs" data-w="skip">Skip</button>`);
  else if (['not_found', 'unmatched', 'error', 'removed'].includes(i.state)) acts.push(`<button class="btn xs" data-w="retry">${ic('refresh', 14)}${i.state === 'removed' ? 'Get again' : 'Retry'}</button>`, i.state !== 'removed' ? `<button class="btn xs" data-w="skip">Skip</button>` : '');
  else if (i.state === 'skipped') acts.push(`<button class="btn xs" data-w="unskip">Undo</button>`);
  else if ((i.state === 'available' || i.state === 'downloaded') && i.fetched) acts.push(`<button class="btn xs ghost danger" data-w="delete_file" title="Delete the downloaded file">${ic('trash', 14)}</button>`);
  const ep = i.special ? 'Special' : sxe(i.season, i.episode);
  return `<div class="row-item ${i.state === 'skipped' ? 'out' : ''}" data-wkey="${esc(i.key)}" data-rule="${ruleId}">${thumb(i.image || i.poster, i.image ? '' : 'poster')}
    <div class="grow"><div class="l1">${esc(i.title || 'Untitled')}</div><div class="l2">${esc(i.show)} · ${ep}${i.airdate ? ' · ' + i.airdate : ''}</div>
      <div class="l3"><span class="tag ${cls}">${ic(icon, 12)}${esc(i.label)}${i.state === 'downloading' && i.progress != null ? ` ${i.progress}%` : ''}</span>${i.detail && i.reason !== 'month' ? `<span class="tag">${esc(i.reason)}: ${esc(i.detail)}</span>` : ''}</div>
      ${i.state === 'downloading' ? `<div class="bar"><i style="width:${i.progress || 0}%"></i></div>` : ''}
      ${i.note ? `<div class="l2" style="white-space:normal">${esc(i.note)}</div>` : ''}</div>
    <div class="acts">${acts.join('')}</div></div>`;
}
function bindWishRows(root, after) {
  $$('[data-w]', root).forEach((b) => b.onclick = () => {
    const row = b.closest('[data-wkey]');
    if (b.dataset.w === 'delete_file' && !confirm('Delete this downloaded episode file through Sonarr?')) return;
    busy(b, async () => {
      const r = await api(`/api/rules/${row.dataset.rule}/wishlist/act`, { method: 'POST', body: { keys: [row.dataset.wkey], action: b.dataset.w } });
      if (r.started) toast(`Sent ${r.started} episode${r.started === 1 ? '' : 's'} to Sonarr`);
      await after(r);
    });
  });
}
function wishStats(c) {
  const inflight = (c.queued || 0) + (c.searching || 0) + (c.downloading || 0) + (c.downloaded || 0) + (c.pack || 0);
  return `<div class="stats"><div class="stat acc"><b>${(c.pending || 0) + (c.wanted || 0)}</b><span>To approve</span></div>
    <div class="stat blue"><b>${inflight}</b><span>In progress</span></div><div class="stat red"><b>${(c.not_found || 0) + (c.unmatched || 0) + (c.error || 0)}</b><span>Not found</span></div>
    <div class="stat green"><b>${c.available || 0}</b><span>In library</span></div></div>`;
}
async function renderRuleWishlist() {
  const d = R.draft, body = $('#tabBody');
  if (!d.wishlist_shows.length) {
    body.innerHTML = `<div class="empty"><div class="big">${ic('gift', 34)}</div><h4>No wishlist shows yet</h4>Add shows under <b>Setup → Wishlist</b>, including ones you don’t own.
      Playlistarr finds the matching episodes and has Sonarr download just those.<br><button class="btn pri" id="w_go">${ic('plus', 18)}Add shows</button></div>`;
    $('#w_go').onclick = () => { R.tab = 'setup'; R.open.add('wish'); renderDetail(); setTimeout(() => $('[data-step="wish"]')?.scrollIntoView({ behavior: 'smooth' }), 50); };
    return;
  }
  if (!R.wish) {
    body.innerHTML = '<div class="loading"><span class="spin"></span><p class="muted">Looking up episodes…</p></div>';
    try {
      if (App.dirty) await saveRule();
      R.wish = await api(`/api/rules/${d.id}/wishlist`);
      if (!R.wish.items.length) R.wish = await api(`/api/rules/${d.id}/wishlist/scan`, { method: 'POST' });
    } catch (e) { body.innerHTML = notice('warn', 'alert', esc(e.message)); return; }
  }
  const w = R.wish, pend = w.items.filter((i) => i.state === 'pending' || i.state === 'wanted');
  const filt = R.wfilter || 'all';
  const groups = { all: () => true, todo: (i) => ['pending', 'wanted'].includes(i.state), prog: (i) => ['queued', 'searching', 'downloading', 'downloaded', 'pack'].includes(i.state),
    miss: (i) => ['not_found', 'unmatched', 'error'].includes(i.state), have: (i) => i.state === 'available' };
  const shown = w.items.filter(groups[filt]);
  body.innerHTML = `${!w.sonarr ? notice('warn', 'alert', 'Sonarr isn’t connected. Episodes can be listed but not downloaded. <a href="#/settings">Connect Sonarr</a>') : ''}
    ${wishStats(w.counts || {})}
    <div class="toolbar">
      <button class="chip-btn" id="w_scan">${ic('refresh', 18)}Check for episodes</button>
      ${pend.length ? `<button class="chip-btn on" id="w_all">${ic('check', 18)}${d.wish_ask ? 'Approve' : 'Get'} all ${pend.length}</button>` : ''}
    </div>
    <div class="segs">${[['all', 'All'], ['todo', 'To approve'], ['prog', 'In progress'], ['miss', 'Not found'], ['have', 'In library']].map(([k, l]) =>
      `<button class="seg ${filt === k ? 'on' : ''}" data-f="${k}">${l}</button>`).join('')}</div>
    <div class="list" style="margin-top:12px" id="wlist">${shown.map((i) => wishRow(i, d.id)).join('') || '<div class="empty">Nothing here.</div>'}</div>`;
  $$('[data-f]', body).forEach((b) => b.onclick = () => { R.wfilter = b.dataset.f; renderRuleWishlist(); });
  $('#w_scan').onclick = (e) => busy(e.currentTarget, async () => {
    R.wish = await api(`/api/rules/${d.id}/wishlist/scan`, { method: 'POST' });
    const s = R.wish.summary; toast(`${s.new} new · ${s.pending} to approve${s.requested ? ` · ${s.requested} sent to Sonarr` : ''}`);
    renderRuleWishlist();
  });
  $('#w_all')?.addEventListener('click', (e) => busy(e.currentTarget, async () => {
    const r = await api(`/api/rules/${d.id}/wishlist/act`, { method: 'POST', body: { keys: pend.map((i) => i.key), action: 'approve' } });
    toast(r.started ? `Sent ${r.started} episodes to Sonarr` : 'Approved'); R.wish = { ...R.wish, ...r }; renderRuleWishlist();
  }));
  bindWishRows($('#wlist'), async (r) => { R.wish = { ...R.wish, ...r }; renderRuleWishlist(); });
}
