/* All Plex playlists: browse and edit any user's video playlists */
'use strict';
const P = { user: '', key: null, pl: null, meta: {} };
const uq = () => `?user=${encodeURIComponent(P.user)}`;
Routes.plex = async (key) => {
  P.key = key || null;
  await loadUsers();
  $('#view').innerHTML = `<div class="screen"><div class="wrap split ${key ? 'has-detail' : ''}">
    <div class="col-list"><div class="topbar back"><a class="icon-btn" href="#/home" aria-label="Back">${ic('left', 24)}</a><div class="title">Plex playlists</div></div>
      <div class="card" style="padding:14px"><div class="field"><label>Showing playlists for</label>
        ${selectHtml('plUser', [['', 'You'], ...(App.users || []).map((u) => [u.id, u.name])], P.user)}</div></div>
      <div class="list" id="plList"><div class="loading"><span class="spin"></span></div></div></div>
    <div class="col-detail" id="plDetail"></div></div></div>`;
  $('#plUser').onchange = (e) => { P.user = e.target.value; go('#/plex'); };
  await listPlaylists();
  if (key) await openPlaylist(key);
};
async function listPlaylists() {
  const pls = await api('/api/playlists' + uq()).catch((e) => (toast(e.message, true), []));
  P.meta = Object.fromEntries(pls.map((p) => [p.ratingKey, p]));
  $('#plList').innerHTML = pls.map((p) => `<a class="row-item link ${p.ratingKey === P.key ? 'on' : ''}" href="#/plex/${p.ratingKey}">
    <div class="ico-tile">${ic(p.smart ? 'sparkles' : 'playlist')}</div><div class="grow"><div class="l1">${esc(p.title)}</div>
    <div class="l2">${p.count} items${p.duration ? ` · ${Math.round(p.duration / 60000)} min` : ''}</div>
    <div class="l3">${p.rule ? `<span class="tag acc">Playlistarr</span>` : ''}${p.smart ? '<span class="tag">Smart</span>' : ''}</div></div>
    <span class="chev">${ic('right', 20)}</span></a>`).join('') || `<div class="empty"><div class="big">${ic('playlist', 32)}</div>No video playlists yet.</div>`;
}
async function openPlaylist(key) {
  $('#plDetail').innerHTML = '<div class="loading"><span class="spin"></span></div>';
  P.pl = await api(`/api/playlists/${key}` + uq());
  renderPlaylist();
}
function renderPlaylist() {
  const p = P.pl, ro = p.smart, rule = P.meta[P.key]?.rule;
  $('#plDetail').innerHTML = `
    <div class="topbar back sticky"><a class="icon-btn back-btn" href="#/plex">${ic('left', 24)}</a>
      <div class="title">${esc(p.title)}<small>${p.items.length} items${ro ? ' · smart playlist' : ''}</small></div>
      ${ro ? '' : `<button class="icon-btn acc" id="plAdd" title="Add">${ic('plus', 24)}</button>`}
      <button class="icon-btn" id="plMore">${ic('more', 24)}</button></div>
    ${rule ? notice('acc', 'rules', `Playlistarr manages this playlist (<b>${esc(rule)}</b>). Its next update replaces changes made here, so change it in Playlistarr instead.`) : ''}
    ${ro ? notice('info', 'info', 'Smart playlists are read-only here. Edit their filters in Plex.') : ''}
    <div class="list" id="plItems" style="margin-top:12px">${p.items.map((e, i) => plexRow(e, ro ? '' : `
      <button class="icon-btn" data-mv="-1" ${i === 0 ? 'disabled' : ''} aria-label="Move up">${ic('up', 18)}</button>
      <button class="icon-btn" data-mv="1" ${i === p.items.length - 1 ? 'disabled' : ''} aria-label="Move down">${ic('dn', 18)}</button>
      <button class="icon-btn" data-rm aria-label="Remove" style="color:var(--red)">${ic('x', 18)}</button>`, !ro)).join('')
      || '<div class="empty">Empty playlist.</div>'}</div>`;
  $('#plMore').onclick = () => {
    Sheet.open(`${sheetHead(esc(p.title))}<div class="bd">
      ${ro ? '' : `<div class="field"><label>Rename</label><div style="display:flex;gap:8px"><input class="input" id="plTitle" value="${esc(p.title)}"><button class="btn" id="plRen">Save</button></div></div><div style="height:14px"></div>`}
      <button class="row-item link" id="plDel"><div class="ico-tile" style="color:var(--red);background:rgba(240,86,91,.14)">${ic('trash')}</div><div class="grow"><div class="l1">Delete playlist from Plex</div></div></button></div>`);
    $('#plRen')?.addEventListener('click', (e) => busy(e.currentTarget, async () => {
      await api(`/api/playlists/${P.key}/rename` + uq(), { method: 'POST', body: { title: $('#plTitle').value } }); Sheet.close(); toast('Renamed'); Routes.plex(P.key); }));
    $('#plDel').onclick = (e) => { if (confirm(`Delete “${p.title}” from Plex?`)) busy(e.currentTarget, async () => {
      await api(`/api/playlists/${P.key}` + uq(), { method: 'DELETE' }); Sheet.close(); toast('Deleted'); go('#/plex'); }); };
  };
  if (ro) return;
  $('#plAdd').onclick = () => openLibrarySearch((key) => api(`/api/playlists/${P.key}/add` + uq(), { method: 'POST', body: { ratingKeys: [key] } }), () => openPlaylist(P.key));
  const items = p.items;
  const move = (from, to) => busy(null, async () => {
    if (to < 0 || to >= items.length || from === to) return;
    const order = items.map((x) => x.ratingKey); const [k] = order.splice(from, 1); order.splice(to, 0, k);
    P.pl = await api(`/api/playlists/${P.key}/move` + uq(), { method: 'POST', body: { ratingKey: k, afterRatingKey: to === 0 ? null : order[to - 1] } });
    renderPlaylist();
  });
  $$('#plItems .row-item').forEach((row, i) => {
    $('[data-rm]', row).onclick = (e) => busy(e.currentTarget, async () => {
      P.pl = await api(`/api/playlists/${P.key}/remove` + uq(), { method: 'POST', body: { ratingKeys: [row.dataset.key] } }); renderPlaylist(); listPlaylists(); });
    $$('[data-mv]', row).forEach((b) => b.onclick = () => move(i, i + +b.dataset.mv));
    const g = $('.grip', row);
    g.onmousedown = () => row.draggable = true;
    row.ondragstart = (ev) => { ev.dataTransfer.setData('text/plain', i); row.classList.add('drag'); };
    row.ondragend = () => { row.draggable = false; row.classList.remove('drag'); };
    row.ondragover = (ev) => ev.preventDefault();
    row.ondrop = (ev) => { ev.preventDefault(); move(+ev.dataTransfer.getData('text/plain'), i); };
  });
}

function plexRow(e, acts, grip) {
  const movie = e.type === 'movie';
  return `<div class="row-item" data-key="${e.ratingKey}">${grip ? `<span class="grip">${ic('grip', 18)}</span>` : ''}${thumb(e.thumb, movie ? 'poster' : '')}
    <div class="grow"><div class="l1">${esc(e.title)}</div><div class="l2">${movie ? `Movie${e.year ? ' · ' + e.year : ''}` : `${esc(e.show)} · ${sxe(e.season, e.episode)}`}</div></div>
    <div class="acts">${acts}</div></div>`;
}
