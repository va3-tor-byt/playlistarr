/* Activity tab: run history */
'use strict';
Routes.activity = async () => {
  $('#view').innerHTML = `<div class="screen"><div class="wrap">
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Activity</div>
      <button class="icon-btn" id="h_clear" title="Clear history">${ic('trash', 20)}</button></div>
    <div id="hbody"><div class="loading"><span class="spin"></span></div></div></div></div>`;
  const h = await api('/api/history');
  const trig = { manual: ['Manual', 'play'], schedule: ['Scheduled', 'clock'], season: ['Season', 'calendar'], wishlist: ['Download arrived', 'gift'], test: ['Test', 'bell'] };
  $('#hbody').innerHTML = `<div class="list" style="margin-top:14px">${h.map((ev) => {
    const [tl, ti] = trig[ev.trigger] || [ev.trigger, 'activity'];
    const w = ev.wishlist || {};
    const wl = [w.requested && `${w.requested} sent to Sonarr`, w.pending && `${w.pending} to approve`, w.removed_files && `${w.removed_files} files deleted`].filter(Boolean);
    return `<div class="row-item" style="align-items:flex-start">
      <div class="ico-tile" style="${ev.ok ? '' : 'color:var(--red);background:rgba(240,86,91,.14)'}">${ic(ev.ok ? ti : 'alert')}</div>
      <div class="grow"><div class="l1">${esc(ev.rule)}</div><div class="l2">${esc(ev.playlist)} · ${ago(ev.at)}</div>
        <div class="l3"><span class="tag">${tl}</span>${ev.changed ? '<span class="tag green">Changed</span>' : ''}${wl.map((x) => `<span class="tag acc">${ic('gift', 12)}${x}</span>`).join('')}</div>
        <div class="l2" style="white-space:normal;margin-top:6px">${ev.targets.map((t) => `${esc(t.user)}: ${t.error ? `<span class="err-t">${esc(t.error)}</span>`
          : `${esc(t.action)}${t.count ? `, ${t.count}` : ''}${t.added ? ` <span class="ok-t">+${t.added}</span>` : ''}${t.removed ? ` <span class="err-t">−${t.removed}</span>` : ''}`}`).join(' · ')}</div>
        ${(ev.added_titles?.length || ev.removed_titles?.length) ? `<details class="more"><summary>Details</summary><div class="l2" style="white-space:normal;margin-top:6px">
          ${ev.added_titles?.length ? `<b class="ok-t">Added:</b> ${ev.added_titles.map(esc).join(', ')}<br>` : ''}
          ${ev.removed_titles?.length ? `<b class="err-t">Removed:</b> ${ev.removed_titles.map(esc).join(', ')}` : ''}</div></details>` : ''}
      </div></div>`;
  }).join('') || `<div class="empty"><div class="big">${ic('activity', 32)}</div><h4>No runs yet</h4>Runs show up here after you apply a rule or a schedule fires.</div>`}</div>`;
  $('#h_clear').onclick = (e) => { if (confirm('Clear the run history?')) busy(e.currentTarget, async () => { await api('/api/history', { method: 'DELETE' }); Routes.activity(); }); };
};
