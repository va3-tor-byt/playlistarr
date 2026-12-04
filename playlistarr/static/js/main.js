/* App shell: navigation, status, users, update banner, boot */
'use strict';
const TABS = [['home', 'Home', 'home'], ['downloads', 'Downloads', 'download'], ['settings', 'Settings', 'settings']];
const TAB_OF = { home: 'home', new: 'home', p: 'home', plex: 'home', downloads: 'downloads', settings: 'settings' };
const Nav = {
  counts: {},
  render() {
    $('#side').innerHTML = `<div class="brand"><img src="/icons/icon-192.png" alt=""><b>Playlist<span>arr</span></b></div>
      ${TABS.map(([k, l, i]) => `<a class="nav-item" data-tab="${k}" href="#/${k}">${ic(i, 22)}${l}<span class="count hidden" data-count="${k}"></span></a>`).join('')}
      <div class="sub"><a class="nav-item" data-tab="plex" href="#/plex">${ic('playlist', 20)}Plex playlists</a></div>
      <div class="foot" id="sideStatus"><span class="dot"></span>Connecting…</div>`;
    $('#bnav').innerHTML = TABS.map(([k, l, i]) => `<button data-tab="${k}"><span class="pill">${ic(i, 22)}<span class="count hidden" data-count="${k}"></span></span>${l}</button>`).join('');
    $$('#bnav button').forEach((b) => b.onclick = () => go(`#/${b.dataset.tab}`));
  },
  mark(name) { const t = name === 'plex' && window.matchMedia('(min-width: 900px)').matches ? 'plex' : (TAB_OF[name] || 'home');
    $$('[data-tab]').forEach((el) => el.classList.toggle('on', el.dataset.tab === t)); },
  setCount(name, n) {
    this.counts[name] = n;
    $$(`[data-count="${name}"]`).forEach((el) => { el.textContent = n; el.classList.toggle('hidden', !n); });
  },
};
async function loadStatus() {
  const s = await api('/api/status').catch((e) => ({ ok: false, error: e.message }));
  App.status = s;
  $('#sideStatus').innerHTML = s.ok ? `<span class="dot ok"></span>${esc(s.server)}` : `<span class="dot err"></span><span title="${esc(s.error)}">Can’t reach Plex</span>`;
  return s;
}
async function loadUsers() {
  if (App.users) return App.users;
  const r = await api('/api/users').catch((e) => ({ users: [], error: e.message }));
  App.users = r.users || []; App.usersErr = r.error || null;
  return App.users;
}
function updateBanner() {
  const u = App.update;
  App.updateBanner = u && u.available && store.get('dismissed') !== u.latest
    ? `<div class="notice acc update-banner">${ic('download', 20)}<div class="grow"><b>Update available</b> (${esc(u.latest)})${u.notes ? `: ${esc(u.notes)}` : ''}<br>
      In Unraid: <b>Docker → Check for Updates</b>, then apply. <a href="${esc(u.url)}" target="_blank" rel="noopener">What’s new</a></div>
      <button class="icon-btn" onclick="store.set('dismissed','${esc(u.latest)}');this.parentElement.remove()" aria-label="Dismiss">${ic('x', 18)}</button></div>` : '';
}
async function boot() {
  Nav.render();
  await loadStatus();
  loadUsers();
  api('/api/update').then((u) => { App.update = u; updateBanner(); if (App.updateBanner && ['home', ''].includes(parseHash()[0])) Routes.home(); }).catch(() => {});
  api('/api/wishlist').then((w) => Nav.setCount('downloads', (w.counts.pending || 0) + (w.counts.wanted || 0))).catch(() => {});
  route();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
}
boot();
