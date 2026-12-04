/* Customize: every setting of a playlist, shared by the review screen and the playlist page */
'use strict';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const FIELDS = [['title', 'Title'], ['summary', 'Description'], ['genre', 'Genre'], ['collection', 'Collection'], ['label', 'Label']];
const SORTS = [['story', 'Story order'], ['airdate', 'Release order'], ['show_airdate', 'By show, then air date'], ['episodes_first', 'Episodes, then movies'],
  ['movies_first', 'Movies, then episodes'], ['interleave', 'Mix in a movie every few episodes'], ['random', 'Shuffle']];
const CRONS = [['0 4 * * *', 'Daily at 4 am'], ['0 4 * 11,12 *', 'Daily at 4 am, Nov–Dec'], ['0 4 * * 0', 'Sundays at 4 am'], ['0 * * * *', 'Every hour']];
const EDITABLE = ['name', 'playlist_title', 'output', 'description', 'include_episodes', 'include_movies', 'libraries', 'only_shows',
  'keywords', 'exclude_words', 'fields', 'months', 'month_mode', 'unwatched_only', 'sort', 'interleave_every', 'limit_mode', 'limit_value',
  'limit_pick', 'include_owner', 'users', 'write_label', 'schedule_enabled', 'cron', 'season', 'scope',
  'wishlist_shows', 'wish_ask', 'wish_auto', 'wish_after', 'wish_packs', 'wish_movies', 'story_order'];
const LIST_FIELDS = new Set(['scope', 'wishlist_shows', 'wish_movies', 'keywords', 'exclude_words', 'fields', 'months', 'month_mode', 'include_movies',
  'include_episodes', 'libraries', 'only_shows', 'unwatched_only']);

const Cust = { ctx: null, open: new Set(['shows']) };
/* ctx: { d, ruleId, host, onChange(field) } */
function customize(ctx) { Cust.ctx = ctx; renderCustomize(); }
function cset(field, value, rerender) {
  const c = Cust.ctx; c.d[field] = value; c.onChange?.(field);
  if (rerender) renderCustomize();
}

function chipInput(field, placeholder, neg) {
  return `<div class="chips" data-chips="${field}">${Cust.ctx.d[field].map((v, i) =>
    `<span class="chip ${neg ? 'neg' : ''}">${esc(v)}<button data-i="${i}" aria-label="Remove">${ic('x', 14)}</button></span>`).join('')}
    <input type="text" placeholder="${esc(placeholder)}" enterkeyhint="done"></div>`;
}
function bindChips(field) {
  const box = $(`[data-chips="${field}"]`); if (!box) return;
  const d = Cust.ctx.d, input = $('input', box);
  const refocus = () => $(`[data-chips="${field}"] input`)?.focus();
  const commit = (focus) => {
    const vals = input.value.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
    if (!vals.length) return;
    cset(field, [...new Set([...d[field], ...vals])], true); if (focus) refocus();
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); commit(true); }
    else if (e.key === 'Backspace' && !input.value && d[field].length) { const a = [...d[field]]; a.pop(); cset(field, a, true); refocus(); }
  });
  input.addEventListener('blur', () => commit(false));
  $$('.chip button', box).forEach((b) => b.addEventListener('mousedown', (e) => {
    e.preventDefault(); const a = [...d[field]]; a.splice(+b.dataset.i, 1); cset(field, a, true); }));
}
function step(id, icon, title, sub, body) {
  return `<details class="step" data-step="${id}" ${Cust.open.has(id) ? 'open' : ''}><summary><span class="num">${ic(icon, 18)}</span>
    <span class="st"><b>${title}</b><small>${sub}</small></span><span class="chev">${ic('right', 20)}</span></summary><div class="body">${body}</div></details>`;
}
function showChips(d) {
  return `<div class="showchips">${d.wishlist_shows.map((s, i) => `<span class="showchip"><span class="mini">${s.poster ? `<img src="${esc(s.poster)}" alt="">` : ''}</span>
    ${esc(s.title)}<button data-rmshow="${i}" aria-label="Remove ${esc(s.title)}">${ic('x', 15)}</button></span>`).join('')}
    ${movieChips(d)}
    <button class="showchip add" data-addshow>${ic('plus', 16)}Show</button><button class="showchip add" data-addmovie>${ic('plus', 16)}Movie</button></div>`;
}

function renderCustomize() {
  const { d, host, ruleId } = Cust.ctx;
  const isCol = d.output === 'collection', named = d.scope === 'shows';
  const libs = (App.status.libraries || []).filter((l) => (l.type === 'show' && d.include_episodes) || (l.type === 'movie' && d.include_movies));
  const users = App.users || [];
  const whoSub = isCol ? 'Shared library collection' : [d.include_owner ? 'You' : null, ...d.users.map((id) => users.find((u) => u.id === id)?.name || 'user')].filter(Boolean).join(', ') || 'Nobody yet';
  host.innerHTML = `
  ${step('shows', 'tv', 'Shows & movies', named ? ([...d.wishlist_shows.map((s) => s.title), ...(d.wish_movies || []).map((m) => m.title)].join(', ') || 'None yet') : 'Everything in your library', `
    <div><span class="segctl" id="c_scope"><button data-v="shows" class="${named ? 'on' : ''}">Specific titles</button><button data-v="library" class="${!named ? 'on' : ''}">My whole library</button></span></div>
    ${named ? `${showChips(d)}<p class="hint">Owned or not. Episodes you don’t have are grabbed through Sonarr, movies through Radarr.</p>`
      : `<div class="showchips">${movieChips(d)}<button class="showchip add" data-addmovie>${ic('plus', 16)}Movie</button></div><p class="hint">Searches every show you own by keyword.</p>`}
    ${sw('c_movies', 'Also match movies in my library', d.include_movies, 'Uses the same keywords')}
    ${orderPicker(d)}`)}

  ${step('match', 'sparkles', 'Matching', d.keywords.length ? `${d.keywords.slice(0, 4).join(', ')}${d.keywords.length > 4 ? ` +${d.keywords.length - 4}` : ''}` : named ? 'Every episode' : 'No keywords yet', `
    <div class="field"><label>Keywords</label>${chipInput('keywords', 'Add a keyword…')}<p class="hint">${named ? 'Leave empty to include every episode of the shows.' : 'Whole words, any case.'}</p></div>
    <div class="field"><label>Never match</label>${chipInput('exclude_words', 'e.g. doc holiday', true)}</div>
    <div class="field"><label>Look for keywords in</label><div class="pills">${FIELDS.map(([v, l]) =>
      `<button class="pillopt ${d.fields.includes(v) ? 'on' : ''}" data-field="${v}">${d.fields.includes(v) ? ic('check', 16) : ''}${l}</button>`).join('')}</div></div>
    <div class="field"><label>Air month</label><div class="months">${MONTHS.map((m, i) => `<button data-m="${i + 1}" class="${d.months.includes(i + 1) ? 'on' : ''}">${m}</button>`).join('')}</div>
      ${selectHtml('c_mm', [['off', 'Don’t use months'], ['and', 'Keyword AND aired in these months'], ['or', 'Keyword OR aired in these months']], d.month_mode)}</div>
    ${sw('c_unw', 'Unwatched only', d.unwatched_only)}
    ${libs.length > 1 ? `<div class="field"><label>Libraries</label><div class="pills">${libs.map((l) => {
      const on = !d.libraries.length || d.libraries.includes(l.title);
      return `<button class="pillopt ${on ? 'on' : ''}" data-lib="${esc(l.title)}">${on ? ic('check', 16) : ''}${esc(l.title)}</button>`; }).join('')}</div></div>` : ''}`)}

  ${named ? step('new', 'download', 'New episodes', d.wish_ask ? 'Ask me first' : 'Grab automatically', `
    <div class="field"><label>When new matching episodes show up</label><div><span class="segctl" id="c_new">
      <button data-v="ask" class="${d.wish_ask ? 'on' : ''}">Ask me</button><button data-v="auto" class="${!d.wish_ask ? 'on' : ''}">Grab automatically</button></span></div></div>
    ${sw('c_packs', 'Allow season packs', d.wish_packs, 'If an episode isn’t found alone, grab its season, keep it, delete the rest')}
    <div class="field"><label>After the season</label><div><span class="segctl" id="c_after">
      <button data-v="keep" class="${d.wish_after !== 'delete' ? 'on' : ''}">Keep files</button><button data-v="delete" class="${d.wish_after === 'delete' ? 'on' : ''}">Delete files</button></span></div>
      <p class="hint">${d.wish_after === 'delete' ? 'Downloaded episodes are deleted when the season ends and grabbed again next year.' : 'Downloaded episodes stay in your library.'}${d.season.enabled ? '' : ' Needs a season (under When).'}</p></div>`) : ''}

  ${step('who', 'users', 'Who gets it', esc(whoSub), isCol ? notice('info', 'info', 'Collections are shared by everyone with library access.') : `
    <div class="users"><button class="user ${d.include_owner ? 'on' : ''}" data-owner><span class="av">${ic('server', 16)}</span>You</button>
      ${users.map((u) => `<button class="user ${d.users.includes(u.id) ? 'on' : ''}" data-uid="${u.id}"><span class="av">${u.thumb ? `<img src="${esc(u.thumb)}" alt="">` : esc(u.name[0] || '?')}</span>${esc(u.name)}</button>`).join('')}</div>
    <p class="hint">${App.usersErr ? `Couldn’t load Plex users: ${esc(App.usersErr)}` : 'Each person gets their own copy, built from what they can see.'}</p>`)}

  ${step('when', 'calendar', 'When', d.season.enabled ? `${esc(d.season.start)} → ${esc(d.season.end)}` : d.schedule_enabled ? (CRONS.find((c) => c[0] === d.cron)?.[1] || d.cron) : 'Only when you update it', `
    ${sw('c_season', 'Seasonal', d.season.enabled, 'Appears when the season starts, removed after it ends')}
    <div class="grid2"><div class="field"><label>From (MM-DD)</label><input class="input" id="c_ss" value="${esc(d.season.start)}" inputmode="numeric"></div>
      <div class="field"><label>Until (MM-DD)</label><input class="input" id="c_se" value="${esc(d.season.end)}" inputmode="numeric"></div></div>
    ${sw('c_sch', 'Keep it up to date automatically', d.schedule_enabled, 'Re-checks for new matches on a schedule')}
    ${d.schedule_enabled ? `<div class="grid2">${selectHtml('c_cronp', [...CRONS, ['', 'Custom…']], CRONS.some((c) => c[0] === d.cron) ? d.cron : '')}
      <input class="input mono" id="c_cron" value="${esc(d.cron)}"></div>` : ''}`)}

  ${step('look', 'playlist', 'Output', `${isCol ? 'Collection' : 'Playlist'} · ${SORTS.find((s) => s[0] === d.sort)?.[1] || ''}`, `
    ${isCol ? `<div class="field"><label>Create a</label><div><span class="segctl" id="c_out"><button data-v="playlist">Playlist</button><button data-v="collection" class="on">Collection</button></span></div>
      <p class="hint">This older playlist is a Plex collection (movies only). Switch to Playlist to include episodes.</p></div>` : ''}
    <div class="grid2"><div class="field"><label>Order</label>${selectHtml('c_sort', SORTS, d.sort)}</div>
      ${d.sort === 'interleave' ? `<div class="field"><label>Episodes between movies</label><input class="input" type="number" min="1" max="20" id="c_every" value="${d.interleave_every}"></div>` : '<div></div>'}</div>
    <div class="grid2"><div class="field"><label>Size limit</label>${selectHtml('c_lm', [['none', 'No limit'], ['count', 'Max items'], ['minutes', 'Max minutes']], d.limit_mode)}</div>
      ${d.limit_mode !== 'none' ? `<div class="field"><label>${d.limit_mode === 'count' ? 'Items' : 'Minutes'}</label><div style="display:flex;gap:8px"><input class="input" type="number" min="1" id="c_lv" value="${d.limit_value || ''}">
        ${selectHtml('c_lp', [['first', 'First'], ['random', 'Random']], d.limit_pick)}</div></div>` : '<div></div>'}</div>
    <div class="field"><label>Description in Plex</label><textarea class="input" id="c_desc" placeholder="Optional">${esc(d.description)}</textarea></div>
    ${ruleId ? `<div class="field"><label>Poster</label><div class="poster-pick"><div class="thumb poster">${d.poster ? `<img src="/api/rules/${ruleId}/poster?t=${Date.now()}" alt="">` : ''}</div>
      <label class="btn sm">${ic('upload', 16)}Upload<input type="file" id="c_poster" accept="image/png,image/jpeg,image/webp" hidden></label>
      ${d.poster ? `<button class="btn sm ghost danger" id="c_poster_rm">Remove</button>` : ''}</div></div>` : ''}
    <div class="field"><label>Tag matches with a Plex label</label><input class="input" id="c_label" value="${esc(d.write_label)}" placeholder="Optional, e.g. Christmas"></div>`)}`;
  bindCustomize();
}

function bindCustomize() {
  const { d, ruleId } = Cust.ctx, on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
  $$('details.step', Cust.ctx.host).forEach((el) => el.addEventListener('toggle', () => el.open ? Cust.open.add(el.dataset.step) : Cust.open.delete(el.dataset.step)));
  ['keywords', 'exclude_words'].forEach(bindChips);
  $$('#c_scope button').forEach((b) => b.onclick = () => cset('scope', b.dataset.v, true));
  $$('[data-rmshow]').forEach((b) => b.onclick = () => { const a = [...d.wishlist_shows]; a.splice(+b.dataset.rmshow, 1); cset('wishlist_shows', a, true); });
  $$('[data-addshow]').forEach((b) => b.onclick = () => openShowSearch((s) => cset('wishlist_shows', [...d.wishlist_shows, s]), d.wishlist_shows.map((s) => s.id)));
  $$('[data-addmovie]').forEach((b) => b.onclick = () => openMovieSearch((m) => { d.scope = d.scope || 'shows'; cset('wish_movies', [...(d.wish_movies || []), m]); },
    (d.wish_movies || []).map((m) => m.tmdb_id)));
  $$('[data-rmmovie]').forEach((b) => b.onclick = () => { const a = [...(d.wish_movies || [])]; a.splice(+b.dataset.rmmovie, 1); cset('wish_movies', a, true); });
  bindOrderPicker(Cust.ctx.host, d, () => { cset('sort', d.sort, true); Cust.ctx.onChange?.('story_order'); });
  on('#c_movies', 'change', (e) => cset('include_movies', e.target.checked, true));
  $$('[data-field]').forEach((b) => b.onclick = () => { const f = b.dataset.field; cset('fields', d.fields.includes(f) ? d.fields.filter((x) => x !== f) : [...d.fields, f], true); });
  $$('.months button').forEach((b) => b.onclick = () => { const m = +b.dataset.m; cset('months', d.months.includes(m) ? d.months.filter((x) => x !== m) : [...d.months, m].sort((a, b) => a - b), true); });
  on('#c_mm', 'change', (e) => cset('month_mode', e.target.value, true));
  on('#c_unw', 'change', (e) => cset('unwatched_only', e.target.checked));
  $$('[data-lib]').forEach((b) => b.onclick = () => {
    const all = $$('[data-lib]').map((x) => x.dataset.lib);
    let cur = d.libraries.length ? [...d.libraries] : [...all];
    cur = cur.includes(b.dataset.lib) ? cur.filter((x) => x !== b.dataset.lib) : [...cur, b.dataset.lib];
    cset('libraries', cur.length === all.length ? [] : cur, true);
  });
  $$('#c_new button').forEach((b) => b.onclick = () => { d.wish_auto = b.dataset.v === 'auto'; cset('wish_ask', b.dataset.v === 'ask', true); });
  on('#c_packs', 'change', (e) => cset('wish_packs', e.target.checked));
  $$('#c_after button').forEach((b) => b.onclick = () => cset('wish_after', b.dataset.v, true));
  $$('[data-owner]').forEach((b) => b.onclick = () => cset('include_owner', !d.include_owner, true));
  $$('[data-uid]').forEach((b) => b.onclick = () => { const id = b.dataset.uid; cset('users', d.users.includes(id) ? d.users.filter((x) => x !== id) : [...d.users, id], true); });
  on('#c_season', 'change', (e) => { d.season = { ...d.season, enabled: e.target.checked }; cset('season', d.season, true); });
  on('#c_ss', 'input', (e) => { d.season.start = e.target.value.trim(); cset('season', d.season); });
  on('#c_se', 'input', (e) => { d.season.end = e.target.value.trim(); cset('season', d.season); });
  on('#c_sch', 'change', (e) => cset('schedule_enabled', e.target.checked, true));
  on('#c_cronp', 'change', (e) => { if (e.target.value) { $('#c_cron').value = e.target.value; cset('cron', e.target.value); } });
  on('#c_cron', 'input', (e) => cset('cron', e.target.value.trim()));
  $$('#c_out button').forEach((b) => b.onclick = () => cset('output', b.dataset.v, true));
  on('#c_sort', 'change', (e) => cset('sort', e.target.value, true));
  on('#c_every', 'input', (e) => cset('interleave_every', +e.target.value || 3));
  on('#c_lm', 'change', (e) => cset('limit_mode', e.target.value, true));
  on('#c_lv', 'input', (e) => cset('limit_value', +e.target.value || 0));
  on('#c_lp', 'change', (e) => cset('limit_pick', e.target.value));
  on('#c_desc', 'input', (e) => cset('description', e.target.value));
  on('#c_label', 'input', (e) => cset('write_label', e.target.value));
  on('#c_poster', 'change', (e) => busy(null, async () => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    const r = await api(`/api/rules/${ruleId}/poster`, { method: 'POST', body: fd });
    d.poster = r.poster; toast('Poster saved. It’s sent to Plex on the next update'); renderCustomize();
  }));
  on('#c_poster_rm', 'click', (e) => busy(e.currentTarget, async () => { await api(`/api/rules/${ruleId}/poster`, { method: 'DELETE' }); d.poster = null; renderCustomize(); }));
}
