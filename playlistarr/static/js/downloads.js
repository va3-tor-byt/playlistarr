/* Downloads: everything being grabbed for your playlists, plus run history */
'use strict';
const WMAP = { available: 'in_library', pending: 'new', wanted: 'new', queued: 'grabbing', searching: 'grabbing', downloading: 'downloading',
  downloaded: 'arriving', pack: 'grabbing', not_found: 'not_found', unmatched: 'not_found', error: 'not_found', skipped: 'skipped', removed: 'skipped' };
const DL = { tab: 'queue', filter: 'active' };

Routes.downloads = async (tab) => {
  DL.tab = tab || DL.tab;
  $('#view').innerHTML = `<div class="screen"><div class="wrap" style="max-width:960px">
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Downloads</div>
      <button class="icon-btn acc" id="dl_ref" title="Check now">${ic('refresh', 22)}</button></div>
    <div class="segs"><button class="seg ${DL.tab === 'queue' ? 'on' : ''}" data-t="queue">${ic('download', 18)}Queue</button>
      <button class="seg ${DL.tab === 'activity' ? 'on' : ''}" data-t="activity">${ic('activity', 18)}Activity</button></div>
    <div id="dl_body"><div class="loading"><span class="spin"></span></div></div></div></div>`;
  $$('[data-t]').forEach((b) => b.onclick = () => { DL.tab = b.dataset.t; history.replaceState(null, '', `#/downloads/${DL.tab}`); Routes.downloads(DL.tab); });
  $('#dl_ref').onclick = (e) => busy(e.currentTarget, async () => {
    const r = await api('/api/wishlist/refresh', { method: 'POST' });
    toast(r.gained.length ? 'New episodes reached Plex. Playlists updated' : 'Up to date'); Routes.downloads(DL.tab);
  });
  DL.tab === 'queue' ? drawQueue() : drawActivity();
};

async function drawQueue() {
  const data = await api('/api/wishlist');
  Nav.setCount('downloads', (data.counts.pending || 0) + (data.counts.wanted || 0));
  const body = $('#dl_body'); if (!body) return;
  const all = data.rules.flatMap((r) => r.items.map((i) => ({ ...i, status: WMAP[i.state] || 'new', rule_id: r.rule_id, playlist: r.playlist })));
  const groups = { active: ['new', 'grabbing', 'downloading', 'arriving'], miss: ['not_found'], done: ['in_library'] };
  const shown = all.filter((i) => groups[DL.filter].includes(i.status));
  const c = (k) => all.filter((i) => groups[k].includes(i.status)).length;
  body.innerHTML = `${!data.sonarr && !App.status.radarr ? notice('warn', 'alert', 'Sonarr and Radarr aren’t connected, so nothing can be grabbed yet. <a href="#/settings">Connect them</a>') : ''}
    <div class="toolbar"><div class="pills">
      <button class="pillopt ${DL.filter === 'active' ? 'on' : ''}" data-f="active">Active · ${c('active')}</button>
      <button class="pillopt ${DL.filter === 'miss' ? 'on' : ''}" data-f="miss">Not found · ${c('miss')}</button>
      <button class="pillopt ${DL.filter === 'done' ? 'on' : ''}" data-f="done">In library · ${c('done')}</button></div></div>
    ${shown.length ? '' : `<div class="empty"><div class="big">${ic('download', 32)}</div><h4>${DL.filter === 'active' ? 'Nothing downloading' : 'Nothing here'}</h4>
      Episodes and movies you ask for that aren’t in your library show up here while Sonarr or Radarr grab them.</div>`}
    <div class="list" style="margin-top:12px">${shown.map((i) => `<div class="row-item" data-rule="${i.rule_id}" data-key="${esc(i.key)}">
      ${thumb(i.image || i.poster, i.image ? '' : 'poster')}
      <div class="grow"><div class="l1">${esc(i.title || 'Untitled')}</div><div class="l2">${itemSub(i, true)}</div>
        <div class="l3">${statusTag(i)}${extraTags(i)}<a class="tag" href="#/p/${i.rule_id}">${ic('playlist', 12)}${esc(i.playlist)}</a></div>
        ${i.status === 'downloading' && !['queued', 'paused', 'import_blocked', 'importing'].includes(i.queue_reason) ? `<div class="bar"><i style="width:${i.progress || 0}%"></i></div>` : ''}
        ${i.release && i.status === 'downloading' ? `<div class="l2" style="font-size:12px">${esc(i.release)}</div>` : ''}
        ${i.note ? `<div class="l2" style="white-space:normal">${esc(i.note)}</div>` : ''}</div>
      <div class="acts">${i.status === 'new' ? `<button class="btn xs pri" data-a="approve">${ic('download', 14)}Grab</button><button class="btn xs" data-a="skip">Skip</button>`
        : i.status === 'not_found' ? `<button class="btn xs" data-a="retry">${ic('refresh', 14)}Retry</button><button class="btn xs" data-a="skip">Skip</button>`
        : queueActs(i)}</div></div>`).join('')}</div>`;
  $$('[data-f]', body).forEach((b) => b.onclick = () => { DL.filter = b.dataset.f; drawQueue(); });
  bindQueueActs(body, (b) => b.closest('.row-item').dataset.rule, drawQueue);
  $$('[data-a]', body).forEach((b) => b.onclick = () => busy(b, async () => {
    const row = b.closest('.row-item');
    const r = await api(`/api/rules/${row.dataset.rule}/wishlist/act`, { method: 'POST', body: { keys: [row.dataset.key], action: b.dataset.a } });
    if (r.started) toast(`Grabbing ${r.started}`);
    drawQueue();
  }));
}

async function drawActivity() {
  const h = await api('/api/history');
  const body = $('#dl_body'); if (!body) return;
  const trig = { manual: ['Updated', 'refresh'], schedule: ['Scheduled', 'clock'], season: ['Season', 'calendar'], wishlist: ['Download arrived', 'download'], test: ['Test', 'bell'] };
  const retryRow = (ev) => {
    const r = ev.retry, res = { retrying: ['Tried another release', 'refresh', ''], gave_up: ['Gave up', 'alert', 'red'],
      season_pack: ['Trying a season pack', 'pack', 'purple'], cancelled: ['Cancelled', 'x', ''] }[r.result] || [r.result, 'refresh', ''];
    return `<div class="row-item" style="align-items:flex-start"><div class="ico-tile" style="${res[2] === 'red' ? 'color:var(--red);background:rgba(240,86,91,.14)' : ''}">${ic(res[1])}</div>
      <div class="grow"><div class="l1" style="white-space:normal">${esc(r.title)}</div><div class="l2">${esc(ev.playlist)} · ${ago(ev.at)}</div>
        <div class="l3"><span class="tag ${res[2]}">${res[0]}${r.attempt && r.result === 'retrying' ? ` (${r.attempt} of ${r.max})` : ''}</span>${r.manual ? '<span class="tag">You asked</span>' : '<span class="tag">Automatic</span>'}</div>
        <div class="l2" style="white-space:normal;margin-top:6px">${esc(r.reason || '')}${r.release ? `<br><span style="font-size:12px">${esc(r.release)}</span>` : ''}</div></div></div>`;
  };
  body.innerHTML = `<div class="list" style="margin-top:14px">${h.map((ev) => {
    if (ev.retry) return retryRow(ev);
    const [tl, ti] = trig[ev.trigger] || [ev.trigger, 'activity'];
    const w = ev.wishlist || {};
    const wl = [w.requested && `grabbing ${w.requested}`, w.pending && `${w.pending} new`, w.removed_files && `${w.removed_files} files deleted`].filter(Boolean);
    return `<div class="row-item" style="align-items:flex-start"><div class="ico-tile" style="${ev.ok ? '' : 'color:var(--red);background:rgba(240,86,91,.14)'}">${ic(ev.ok ? ti : 'alert')}</div>
      <div class="grow"><div class="l1">${esc(ev.playlist)}</div><div class="l2">${tl} · ${ago(ev.at)}</div>
        <div class="l3">${ev.changed ? '<span class="tag green">Changed</span>' : '<span class="tag">No changes</span>'}${wl.map((x) => `<span class="tag acc">${x}</span>`).join('')}</div>
        <div class="l2" style="white-space:normal;margin-top:6px">${ev.targets.map((t) => `${esc(t.user)}: ${t.error ? `<span class="err-t">${esc(t.error)}</span>`
          : `${esc(t.action)}${t.count ? `, ${t.count}` : ''}${t.added ? ` <span class="ok-t">+${t.added}</span>` : ''}${t.removed ? ` <span class="err-t">−${t.removed}</span>` : ''}`}`).join(' · ')}</div></div></div>`;
  }).join('') || `<div class="empty"><div class="big">${ic('activity', 32)}</div><h4>No activity yet</h4></div>`}</div>
  ${h.length ? `<div class="toolbar"><button class="btn sm ghost danger" id="h_clear">${ic('trash', 16)}Clear history</button></div>` : ''}`;
  $('#h_clear')?.addEventListener('click', (e) => { if (confirm('Clear the history?')) busy(e.currentTarget, async () => { await api('/api/history', { method: 'DELETE' }); drawActivity(); }); });
}
