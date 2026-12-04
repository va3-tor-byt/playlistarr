/* Wishlist tab: every rule's wanted episodes in one place */
'use strict';
const W = { filter: 'todo' };
Routes.wishlist = async () => {
  const v = $('#view');
  v.innerHTML = `<div class="screen"><div class="wrap">
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Wishlist</div>
      <button class="icon-btn acc" id="w_refresh" title="Check download status">${ic('refresh', 22)}</button></div>
    <div id="wbody"><div class="loading"><span class="spin"></span></div></div></div></div>`;
  $('#w_refresh').onclick = (e) => busy(e.currentTarget, async () => {
    const r = await api('/api/wishlist/refresh', { method: 'POST' });
    toast(r.gained.length ? 'New episodes reached Plex. Playlists updated' : 'Statuses updated'); await loadWishlist();
  });
  await loadWishlist();
};
async function loadWishlist() {
  const data = await api('/api/wishlist');
  const body = $('#wbody'); if (!body) return;
  Nav.setCount('wishlist', (data.counts.pending || 0));
  if (!data.rules.length) {
    body.innerHTML = `<div class="empty"><div class="big">${ic('gift', 34)}</div><h4>Nothing on the wishlist yet</h4>
      Open a rule, go to <b>Setup → Wishlist</b> and add shows, including ones you don’t own.<br>Playlistarr finds the matching episodes and has Sonarr download only those.
      <br><a class="btn pri" href="#/rules">${ic('rules', 18)}Go to rules</a></div>`;
    return;
  }
  const groups = { todo: ['pending', 'wanted'], prog: ['queued', 'searching', 'downloading', 'downloaded', 'pack'],
    miss: ['not_found', 'unmatched', 'error'], have: ['available'], all: null };
  const keep = (i) => !groups[W.filter] || groups[W.filter].includes(i.state);
  body.innerHTML = `${!data.sonarr ? notice('warn', 'alert', 'Sonarr isn’t connected, so nothing can be downloaded yet. <a href="#/settings">Connect Sonarr</a>') : ''}
    ${wishStats(data.counts)}
    <div class="segs">${[['todo', 'To approve'], ['prog', 'In progress'], ['miss', 'Not found'], ['have', 'In library'], ['all', 'All']].map(([k, l]) =>
      `<button class="seg ${W.filter === k ? 'on' : ''}" data-f="${k}">${l}</button>`).join('')}</div>
    ${data.rules.map((r) => {
      const items = r.items.filter(keep);
      if (!items.length) return '';
      const todo = items.filter((i) => i.state === 'pending' || i.state === 'wanted');
      return `<div class="group-h">${ic('playlist', 18)}<a href="#/rules/${r.rule_id}/wishlist">${esc(r.rule)}</a><span class="n">${items.length}</span></div>
        ${todo.length > 1 ? `<div class="toolbar" style="margin-top:0;margin-bottom:10px"><button class="chip-btn on" data-all="${r.rule_id}" data-keys='${esc(JSON.stringify(todo.map((i) => i.key)))}'>${ic('check', 18)}Approve all ${todo.length}</button></div>` : ''}
        <div class="list">${items.map((i) => wishRow(i, r.rule_id)).join('')}</div>`;
    }).join('') || '<div class="empty">Nothing in this view.</div>'}`;
  $$('[data-f]', body).forEach((b) => b.onclick = () => { W.filter = b.dataset.f; loadWishlist(); });
  $$('[data-all]', body).forEach((b) => b.onclick = () => busy(b, async () => {
    const r = await api(`/api/rules/${b.dataset.all}/wishlist/act`, { method: 'POST', body: { keys: JSON.parse(b.dataset.keys), action: 'approve' } });
    toast(r.started ? `Sent ${r.started} episodes to Sonarr` : 'Approved'); await loadWishlist();
  }));
  bindWishRows(body, loadWishlist);
}
