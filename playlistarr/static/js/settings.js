/* Settings tab: Sonarr, alerts, backup, about & updates */
'use strict';
Routes.settings = async () => {
  $('#view').innerHTML = `<div class="screen"><div class="wrap">
    <div class="topbar"><div class="title brand-m"><img src="/icons/icon-192.png" alt="">Settings</div></div>
    <div id="sbody"><div class="loading"><span class="spin"></span></div></div></div></div>`;
  const r = await api('/api/settings'); const s = r.settings;
  const up = App.update || {};
  $('#sbody').innerHTML = `
  <div class="card"><h3>${ic('sparkles', 20)}Claude<span class="r">${s.anthropic_has_key ? '<span class="tag green">On</span>' : '<span class="tag">Basic mode</span>'}</span></h3>
    <p class="hint" style="margin:-4px 0 14px">Understands requests like “Christmas episodes from Bob’s Burgers” and answers “which shows have…?” questions.
      Without a key, a simpler built-in parser is used. Get a key at <a href="https://console.anthropic.com" target="_blank" rel="noopener" style="color:var(--accent)">console.anthropic.com</a>.</p>
    <div class="grid2"><div class="field"><label>Anthropic API key</label><input class="input mono" id="s_akey" type="password" autocomplete="off"
        placeholder="${s.anthropic_env ? 'Set in the container' : s.anthropic_has_key ? '•••••••• saved (leave blank to keep)' : 'sk-ant-…'}" ${s.anthropic_env ? 'disabled' : ''}></div>
      <div class="field"><label>Model</label><input class="input mono" id="s_amodel" value="${esc(s.anthropic_model)}" placeholder="${esc(s.anthropic_default_model)} (fast, low cost)"></div></div>
    <div class="toolbar" style="margin:14px 0 0"><button class="btn pri" id="s_asv">${ic('save', 18)}Save</button>
      ${s.anthropic_has_key && !s.anthropic_env ? `<button class="btn ghost danger" id="s_aclr">Remove key</button>` : ''}</div></div>

  <div class="card"><h3>${ic('download', 20)}Sonarr<span class="r">${App.status.sonarr ? '<span class="tag green">Connected</span>' : '<span class="tag">Not set up</span>'}</span></h3>
    <p class="hint" style="margin:-4px 0 14px">Grabs the episodes you ask for that aren’t in your library, one episode at a time. Find the API key in Sonarr under <b>Settings → General</b>.</p>
    <div class="grid2"><div class="field"><label>Sonarr address</label><input class="input" id="s_surl" value="${esc(s.sonarr_url)}" placeholder="http://192.168.1.10:8989" ${s.sonarr_env ? 'disabled' : ''}></div>
      <div class="field"><label>API key</label><input class="input mono" id="s_skey" type="password" placeholder="${s.sonarr_has_key ? '•••••••• saved (leave blank to keep)' : 'Paste the API key'}" autocomplete="off"></div></div>
    ${s.sonarr_env ? '<p class="hint">The address comes from the container’s SONARR_URL setting.</p>' : ''}
    <div class="toolbar" style="margin:14px 0 0"><button class="btn sm" id="s_stest">${ic('link', 16)}Test connection</button><span class="hint" id="s_sres"></span></div>
    <div class="grid2" style="margin-top:14px"><div class="field"><label>Quality profile for new shows</label><select class="select" id="s_prof"><option value="">${s.sonarr_profile_id ? 'Profile #' + s.sonarr_profile_id : 'Sonarr’s first profile'}</option></select></div>
      <div class="field"><label>Root folder for new shows</label><select class="select" id="s_root"><option value="${esc(s.sonarr_root)}">${esc(s.sonarr_root || 'Sonarr’s first root folder')}</option></select></div></div>
    <div class="field" style="margin-top:14px"><label>Tag for shows Playlistarr adds</label><input class="input" id="s_tag" value="${esc(s.sonarr_tag)}" style="max-width:260px"></div>
    <div class="toolbar" style="margin:16px 0 0"><button class="btn pri" id="s_ssave">${ic('save', 18)}Save Sonarr settings</button></div></div>

  <div class="card"><h3>${ic('film', 20)}Radarr<span class="r">${App.status.radarr ? '<span class="tag green">Connected</span>' : '<span class="tag">Not set up</span>'}</span></h3>
    <p class="hint" style="margin:-4px 0 14px">Grabs the movies you ask for that aren’t in your library. Find the API key in Radarr under <b>Settings → General</b>.</p>
    <div class="grid2"><div class="field"><label>Radarr address</label><input class="input" id="r_url" value="${esc(s.radarr_url)}" placeholder="http://192.168.1.10:7878" ${s.radarr_env ? 'disabled' : ''}></div>
      <div class="field"><label>API key</label><input class="input mono" id="r_key" type="password" placeholder="${s.radarr_has_key ? '•••••••• saved (leave blank to keep)' : 'Paste the API key'}" autocomplete="off"></div></div>
    <div class="toolbar" style="margin:14px 0 0"><button class="btn sm" id="r_test">${ic('link', 16)}Test connection</button><span class="hint" id="r_res"></span></div>
    <div class="grid2" style="margin-top:14px"><div class="field"><label>Quality profile for new movies</label><select class="select" id="r_prof"><option value="">${s.radarr_profile_id ? 'Profile #' + s.radarr_profile_id : 'Radarr’s first profile'}</option></select></div>
      <div class="field"><label>Root folder for new movies</label><select class="select" id="r_root"><option value="${esc(s.radarr_root)}">${esc(s.radarr_root || 'Radarr’s first root folder')}</option></select></div></div>
    <p class="hint">Movies are much bigger than episodes, so a 1080p profile is a good choice here.</p>
    <div class="toolbar" style="margin:16px 0 0"><button class="btn pri" id="r_save">${ic('save', 18)}Save Radarr settings</button></div></div>

  <div class="card"><h3>${ic('info', 20)}TMDB<span class="r">${s.tmdb_has_key ? '<span class="tag green">On</span>' : '<span class="tag">Optional</span>'}</span></h3>
    <p class="hint" style="margin:-4px 0 14px">Finds complete film series (e.g. every Middle-earth film) and checks movie names. Free key at
      <a href="https://www.themoviedb.org/settings/api" target="_blank" rel="noopener" style="color:var(--accent)">themoviedb.org</a>. The same key works in Pocketarr.</p>
    <div class="field"><label>API key (v3 key or v4 read token)</label><input class="input mono" id="t_key" type="password" autocomplete="off"
      placeholder="${s.tmdb_env ? 'Set in the container' : s.tmdb_has_key ? '•••••••• saved (leave blank to keep)' : 'Paste the key'}" ${s.tmdb_env ? 'disabled' : ''}></div>
    <div class="toolbar" style="margin:14px 0 0"><button class="btn pri" id="t_save">${ic('save', 18)}Save</button></div></div>

  <div class="card"><h3>${ic('download', 20)}Stuck downloads</h3>
    <p class="hint" style="margin:-4px 0 14px">If a download makes no progress for this long, Playlistarr blocklists that release and searches for another one.
      Queued or paused downloads don’t count. Every retry is listed under Downloads → Activity.</p>
    <div class="grid2"><div class="field"><label>Counts as stuck after (hours)</label><input class="input" type="number" min="1" max="72" id="d_hours" value="${s.stall_hours || 4}"></div>
      <div class="field"><label>Tries before giving up</label><input class="input" type="number" min="0" max="10" id="d_tries" value="${s.max_retries ?? 3}"></div></div>
    <div class="toolbar" style="margin:14px 0 0"><button class="btn pri" id="d_save">${ic('save', 18)}Save</button></div></div>

  <div class="card"><h3>${ic('bell', 20)}Alerts</h3>
    <p class="hint" style="margin:-4px 0 14px">Get a message when a scheduled run changes something, episodes need approval, or something fails.</p>
    <div class="grid2">
      <div class="field"><label>Discord webhook URL</label><input class="input" id="s_discord" value="${esc(s.discord_url)}" placeholder="https://discord.com/api/webhooks/…"></div>
      <div class="field"><label>Home Assistant webhook URL</label><input class="input" id="s_ha" value="${esc(s.ha_url)}" placeholder="http://homeassistant.local:8123/api/webhook/playlistarr"></div>
      <div class="field"><label>Other webhook (JSON POST)</label><input class="input" id="s_hook" value="${esc(s.webhook_url)}" placeholder="https://…"></div>
      <div class="field"><label>Playlistarr address (for links)</label><input class="input" id="s_base" value="${esc(s.base_url)}" placeholder="http://tower.local:8585"></div>
      <div class="field"><label>Send alerts</label>${selectHtml('s_on', [['changes', 'When something changes or fails'], ['always', 'After every scheduled run'], ['errors', 'Only on errors'], ['never', 'Never']], s.notify_on)}</div>
    </div>
    <div style="margin-top:14px">${sw('s_manual', 'Also for manual “Apply to Plex”', s.notify_manual)}</div>
    <div class="toolbar" style="margin:16px 0 0"><button class="btn pri" id="s_asave">${ic('save', 18)}Save alerts</button><button class="btn" id="s_test">${ic('send', 18)}Send test</button></div></div>

  <div class="card"><h3>${ic('copy', 20)}Backup</h3><p class="hint" style="margin:-4px 0 14px">Export every rule to a file, or import rules from one. Imports are added next to your existing rules.</p>
    <div class="toolbar" style="margin:0"><a class="btn" href="/api/rules/export" download>${ic('download', 18)}Export rules</a>
      <label class="btn">${ic('upload', 18)}Import…<input type="file" id="s_import" accept="application/json,.json" hidden></label></div></div>

  <div class="card"><h3>${ic('info', 20)}About</h3>
    <div class="kv"><span class="k">Version</span><span class="v">${esc(r.version)} <span class="muted">(${esc(r.build)})</span></span></div>
    <div class="kv"><span class="k">Updates</span><span class="v">${up.available ? `<span class="tag acc">Update available</span>` : up.error ? '<span class="muted">Couldn’t check</span>' : '<span class="tag green">Up to date</span>'}
      <button class="btn xs" id="s_upd" style="margin-left:6px">${ic('refresh', 14)}Check</button></span></div>
    <div class="kv"><span class="k">Plex</span><span class="v mono">${esc(r.plex_url)}</span></div>
    <div class="kv"><span class="k">Login password</span><span class="v">${r.password ? 'On' : 'Off'}</span></div>
    <div class="kv"><span class="k">Source</span><span class="v"><a href="https://github.com/va3-tor-byt/playlistarr" target="_blank" rel="noopener" style="color:var(--accent)">GitHub ${ic('ext', 14)}</a></span></div>
    <p class="hint">Plex address, token and password are set in the Unraid container. To update, use <b>Docker → Check for Updates</b> in Unraid.</p></div>`;

  $('#s_asv').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: { anthropic_api_key: $('#s_akey').value.trim(), anthropic_model: $('#s_amodel').value.trim() } });
    await loadStatus(); toast('Saved'); Routes.settings(); });
  $('#s_aclr')?.addEventListener('click', (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: { anthropic_api_key: '__clear__' } }); await loadStatus(); Routes.settings(); }));
  const sv = () => ({ sonarr_url: $('#s_surl').value.trim(), sonarr_api_key: $('#s_skey').value.trim(), sonarr_tag: $('#s_tag').value.trim() || 'playlistarr',
    sonarr_profile_id: $('#s_prof').value ? +$('#s_prof').value : s.sonarr_profile_id, sonarr_root: $('#s_root').value });
  const fillOptions = (res) => {
    $('#s_prof').innerHTML = res.profiles.map((p) => `<option value="${p.id}" ${p.id === s.sonarr_profile_id ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
    $('#s_root').innerHTML = res.roots.map((f) => `<option value="${esc(f.path)}" ${f.path === s.sonarr_root ? 'selected' : ''}>${esc(f.path)}${f.free ? ` (${Math.round(f.free / 1e9)} GB free)` : ''}</option>`).join('');
  };
  $('#s_stest').onclick = (e) => busy(e.currentTarget, async () => {
    const res = await api('/api/sonarr/test', { method: 'POST', body: { url: $('#s_surl').value.trim(), key: $('#s_skey').value.trim() } });
    $('#s_sres').innerHTML = res.ok ? `<span class="ok-t">Connected to Sonarr ${esc(res.version)}</span>` : `<span class="err-t">${esc(res.error)}</span>`;
    if (res.ok) fillOptions(res);
  });
  if (App.status.sonarr) api('/api/sonarr/test', { method: 'POST', body: {} }).then((res) => res.ok && fillOptions(res)).catch(() => {});
  $('#s_ssave').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: sv() }); await loadStatus(); toast('Sonarr settings saved'); Routes.settings(); });
  const rfill = (res) => {
    $('#r_prof').innerHTML = res.profiles.map((p) => `<option value="${p.id}" ${p.id === s.radarr_profile_id ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
    $('#r_root').innerHTML = res.roots.map((f) => `<option value="${esc(f.path)}" ${f.path === s.radarr_root ? 'selected' : ''}>${esc(f.path)}${f.free ? ` (${Math.round(f.free / 1e9)} GB free)` : ''}</option>`).join('');
  };
  $('#r_test').onclick = (e) => busy(e.currentTarget, async () => {
    const res = await api('/api/radarr/test', { method: 'POST', body: { url: $('#r_url').value.trim(), key: $('#r_key').value.trim() } });
    $('#r_res').innerHTML = res.ok ? `<span class="ok-t">Connected to Radarr ${esc(res.version)}</span>` : `<span class="err-t">${esc(res.error)}</span>`;
    if (res.ok) rfill(res);
  });
  if (App.status.radarr) api('/api/radarr/test', { method: 'POST', body: {} }).then((res) => res.ok && rfill(res)).catch(() => {});
  $('#r_save').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: { radarr_url: $('#r_url').value.trim(), radarr_api_key: $('#r_key').value.trim(),
      radarr_profile_id: $('#r_prof').value ? +$('#r_prof').value : s.radarr_profile_id, radarr_root: $('#r_root').value } });
    await loadStatus(); toast('Radarr settings saved'); Routes.settings(); });
  $('#t_save').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: { tmdb_api_key: $('#t_key').value.trim() } }); await loadStatus(); toast('Saved'); Routes.settings(); });
  $('#d_save').onclick = (e) => busy(e.currentTarget, async () => {
    await api('/api/settings', { method: 'PUT', body: { stall_hours: Math.max(1, +$('#d_hours').value || 4), max_retries: Math.max(0, +$('#d_tries').value || 0) } });
    toast('Saved'); });
  const av = () => ({ discord_url: $('#s_discord').value.trim(), ha_url: $('#s_ha').value.trim(), webhook_url: $('#s_hook').value.trim(),
    base_url: $('#s_base').value.trim(), notify_on: $('#s_on').value, notify_manual: $('#s_manual').checked });
  $('#s_asave').onclick = (e) => busy(e.currentTarget, async () => { await api('/api/settings', { method: 'PUT', body: av() }); toast('Alerts saved'); });
  $('#s_test').onclick = (e) => busy(e.currentTarget, async () => {
    const res = (await api('/api/settings/test', { method: 'POST', body: av() })).results;
    const bad = res.filter((x) => !x.ok);
    bad.length ? toast(bad.map((x) => `${x.channel}: ${x.error}`).join(' · '), true) : toast(`Test sent to ${res.map((x) => x.channel.replace('_', ' ')).join(', ')}`);
  });
  $('#s_import').onchange = (e) => busy(null, async () => {
    const f = e.target.files[0]; if (!f) return;
    const res = await api('/api/rules/import', { method: 'POST', body: JSON.parse(await f.text()) });
    toast(`Imported ${res.imported} rule${res.imported === 1 ? '' : 's'}`);
  });
  $('#s_upd').onclick = (e) => busy(e.currentTarget, async () => { App.update = await api('/api/update?force=1'); updateBanner(); Routes.settings(); });
};
