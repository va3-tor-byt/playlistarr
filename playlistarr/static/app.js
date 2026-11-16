/* Playlistarr UI */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pad = n => String(n).padStart(2, "0");
const clone = o => JSON.parse(JSON.stringify(o));
const img = (p, cls = "") => p ? `<img loading="lazy" class="${cls}" src="/api/thumb?path=${encodeURIComponent(p)}" alt="" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph ${cls}'}))">` : `<div class="ph ${cls}"></div>`;
const when = iso => iso ? new Date(iso).toLocaleString([], {dateStyle: "medium", timeStyle: "short"}) : "";
const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const FIELDS = [["title","Title"],["summary","Description"],["genre","Genre"],["collection","Collection"],["label","Label"]];
const SORTS = [["show_airdate","By show / movie, then date"],["airdate","By air or release date"],
  ["episodes_first","Episodes first, then movies"],["movies_first","Movies first, then episodes"],
  ["interleave","Mix: a few episodes, then a movie"],["random","Shuffle"]];
const CRONS = [["0 4 * * *","Daily 4 am"],["0 4 * 11,12 *","Daily 4 am, Nov–Dec"],["0 4 * * 0","Sundays 4 am"],["0 * * * *","Hourly"]];

async function api(path, opts = {}) {
  const isForm = opts.body instanceof FormData;
  const r = await fetch(path, {...opts, headers: isForm ? {} : {"Content-Type": "application/json"},
    body: opts.body ? (isForm ? opts.body : JSON.stringify(opts.body)) : undefined});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
function toast(msg, bad) {
  const t = $("#toast"); t.textContent = msg; t.style.color = bad ? "var(--bad)" : "";
  t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 3800);
}
async function guard(btn, fn) {
  const old = btn?.innerHTML; if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spin"></span>`; }
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { if (btn && btn.isConnected) { btn.disabled = false; btn.innerHTML = old; } }
}
function modal(html) { $("#modalBox").innerHTML = html; $("#modal").classList.add("on"); }
function closeModal() { $("#modal").classList.remove("on"); S.onModalClose?.(); S.onModalClose = null; }
$("#modal").addEventListener("mousedown", e => { if (e.target.id === "modal") closeModal(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#modal").classList.contains("on")) closeModal(); });

const S = {libraries: [], users: null, usersErr: null, rules: [], ruleId: null, draft: null, dirty: false,
  preview: null, plUser: "", plKey: null, pl: null, settings: null};

/* ── Status & tabs ─────────────────────────────── */
async function loadStatus() {
  const s = await api("/api/status").catch(e => ({ok: false, error: e.message}));
  $("#status").innerHTML = s.ok
    ? `<span class="dot ok"></span><span>${esc(s.server)}</span>`
    : `<span class="dot err"></span><span title="${esc(s.error)}">Can't reach Plex</span>`;
  S.libraries = s.libraries || [];
}
async function loadUsers() {
  if (S.users) return S.users;
  const r = await api("/api/users").catch(e => ({users: [], error: e.message}));
  S.users = r.users || []; S.usersErr = r.error || null;
  return S.users;
}
function showView(v) {
  $$(".tab").forEach(x => x.classList.toggle("on", x.dataset.view === v));
  ["rules","playlists","history","settings"].forEach(n => $(`#view-${n}`).hidden = n !== v);
  if (v === "playlists") initPlaylists();
  if (v === "history") loadHistory();
  if (v === "settings") loadSettings();
}
$$(".tab").forEach(b => b.onclick = () => {
  if (S.dirty && b.dataset.view !== "rules" && !confirm("You have unsaved rule changes. Leave anyway?")) return;
  showView(b.dataset.view);
});
window.addEventListener("beforeunload", e => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });

/* ── Rules list ────────────────────────────────── */
async function loadRules(selectId, keepDraft) {
  S.rules = await api("/api/rules");
  if (selectId) S.ruleId = selectId;
  if (!S.rules.find(r => r.id === S.ruleId)) S.ruleId = S.rules[0]?.id || null;
  const r = S.rules.find(r => r.id === S.ruleId);
  if (!keepDraft || !S.draft || S.draft.id !== S.ruleId) { S.draft = r ? clone(r) : null; S.dirty = false; }
  else if (r) { S.draft.last_run = r.last_run; S.draft.next_run = r.next_run; S.draft.in_season = r.in_season;
    S.draft.extra = r.extra; S.draft.exclude = r.exclude; S.draft.poster = r.poster; }
  renderRuleList(); renderRule();
}
function renderRuleList() {
  $("#ruleList").innerHTML = S.rules.map(r => {
    const tags = [];
    if (r.season?.enabled) tags.push(r.in_season ? `<span class="pill on">in season</span>` : `<span class="pill off">off season</span>`);
    else if (r.schedule_enabled) tags.push(`<span class="pill">scheduled</span>`);
    if (r.users?.length) tags.push(`<span class="pill acc">+${r.users.length} user${r.users.length > 1 ? "s" : ""}</span>`);
    return `<div class="li ${r.id === S.ruleId ? "on" : ""}" data-id="${r.id}">
      <div class="nm">${esc(r.name)} ${tags.join("")}</div>
      <small>${r.output === "collection" ? "Collection" : "Playlist"}: ${esc(r.playlist_title)}</small></div>`;
  }).join("") || `<div class="meta" style="padding:8px">No rules yet.</div>`;
  $$("#ruleList .li").forEach(el => el.onclick = () => {
    if (el.dataset.id === S.ruleId) return;
    if (S.dirty && !confirm("Discard unsaved changes?")) return;
    S.ruleId = el.dataset.id; S.preview = null; S.draft = null; S.dirty = false; loadRules();
  });
}
$("#newRule").onclick = async () => {
  if (S.dirty && !confirm("Discard unsaved changes?")) return;
  const presets = await api("/api/presets");
  modal(`<div class="hd"><h2>New rule</h2><button class="btn ghost" onclick="closeModal()">✕</button></div>
    <div class="bd"><p class="meta" style="margin-top:0">Start from a holiday preset (keywords, months and season dates filled in), or a blank rule.</p>
    <div class="presets">${presets.map(p => `<div class="preset" data-p="${p.id}"><span class="e">${p.emoji}</span>${esc(p.label)}</div>`).join("")}</div></div>`);
  $$(".preset").forEach(el => el.onclick = () => guard(null, async () => {
    const r = await api("/api/rules", {method: "POST", body: {preset: el.dataset.p}});
    closeModal(); S.preview = null; S.draft = null; await loadRules(r.id);
  }));
};

/* ── Rule editor ───────────────────────────────── */
function dirty() { S.dirty = true; const b = $("#b_save"); if (b) b.textContent = "Save changes •"; }
function set(field, value, rerender) { S.draft[field] = value; dirty(); if (rerender) renderRule(); }

function chipInput(field, placeholder, neg) {
  return `<div class="chips" data-chips="${field}">
    ${S.draft[field].map((v, i) => `<span class="chip ${neg ? "neg" : ""}">${esc(v)}<button data-i="${i}" title="Remove">×</button></span>`).join("")}
    <input type="text" placeholder="${esc(placeholder)}"></div>`;
}
function bindChips(field) {
  const box = document.querySelector(`[data-chips="${field}"]`); if (!box) return;
  const input = box.querySelector("input");
  const refocus = () => document.querySelector(`[data-chips="${field}"] input`)?.focus();
  const commit = (focus) => {
    const vals = input.value.split(",").map(s => s.trim()).filter(Boolean);
    if (!vals.length) return;
    set(field, [...new Set([...S.draft[field], ...vals])], true); if (focus) refocus();
  };
  input.onkeydown = e => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); commit(true); }
    else if (e.key === "Backspace" && !input.value && S.draft[field].length) { S.draft[field].pop(); dirty(); renderRule(); refocus(); }
  };
  input.onblur = () => commit(false);
  box.querySelectorAll(".chip button").forEach(b => b.onmousedown = e => {
    e.preventDefault(); S.draft[field].splice(+b.dataset.i, 1); dirty(); renderRule();
  });
}
const sel = (id, opts, val) => `<select id="${id}">${opts.map(([v, l]) => `<option value="${v}" ${String(v) === String(val) ? "selected" : ""}>${l}</option>`).join("")}</select>`;
const chk = (id, label, on) => `<label class="check"><input type="checkbox" id="${id}" ${on ? "checked" : ""}>${label}</label>`;

function lastRunText(lr) {
  if (!lr) return "never";
  const t = (lr.targets || []).map(x => x.error ? `<span class="err-t">${esc(x.user)}: ${esc(x.error)}</span>`
    : `${esc(x.user)}: ${esc(x.action)}${x.count ? `, ${x.count}` : ""}`).join(" · ");
  return `${lr.ok ? `<span class="ok-t">✓</span>` : `<span class="err-t">✗</span>`} ${when(lr.at)} (${esc(lr.trigger)}) — ${t}`;
}

function renderRule() {
  const host = $("#ruleEditor"), d = S.draft;
  if (!d) { host.innerHTML = `<div class="panel empty">Create a rule to get started.</div>`; return; }
  const isCol = d.output === "collection";
  const libs = S.libraries.filter(l => (l.type === "show" && d.include_episodes) || (l.type === "movie" && d.include_movies));
  const allLibs = !d.libraries.length;
  const seasonSub = d.season.enabled ? `${d.season.start} → ${d.season.end}` : (d.schedule_enabled ? d.cron : "manual only");
  const users = S.users || [];
  const userSub = isCol ? "shared library collection" : [d.include_owner ? "You" : null, ...d.users.map(id => users.find(u => u.id === id)?.name || "user")].filter(Boolean).join(", ") || "nobody";
  const open = S.openCards || (S.openCards = new Set(["basics","match"]));
  const card = (id, title, sub, inner) => `<details class="card" data-card="${id}" ${open.has(id) ? "open" : ""}>
    <summary>${title}<span class="sub">${sub}</span></summary><div class="inner">${inner}</div></details>`;

  host.innerHTML = `
  <div class="title-row"><h2>${esc(d.name)}</h2>
    ${d.season.enabled ? (d.in_season ? `<span class="pill on">in season</span>` : `<span class="pill off">off season</span>`) : ""}
    <span class="meta" style="margin-left:auto">${d.next_run ? `Next run: <b>${when(d.next_run)}</b>` : ""}</span></div>

  ${card("basics", "Basics", `${isCol ? "Collection" : "Playlist"} · ${esc(d.playlist_title)}`, `
    <div class="grid2">
      <label class="f">Rule name<input type="text" id="f_name" value="${esc(d.name)}"></label>
      <label class="f">${isCol ? "Collection" : "Playlist"} title in Plex<input type="text" id="f_title" value="${esc(d.playlist_title)}"></label>
    </div>
    <div class="f">Create a
      <div><span class="seg" id="f_output"><button data-v="playlist" class="${!isCol ? "on" : ""}">Playlist</button><button data-v="collection" class="${isCol ? "on" : ""}">Collection</button></span></div>
      <span class="hint">${isCol ? "Collections live in a movie library and can be pinned to Home. They hold movies only and are shared by everyone." : "Playlists can mix episodes and movies, and can be made for each Plex user."}</span>
    </div>
    <div class="grid2">
      <label class="f">Description shown in Plex<textarea id="f_desc" placeholder="Optional">${esc(d.description)}</textarea></label>
      <div class="f">Poster
        <div class="poster">${d.poster ? `<img src="/api/rules/${d.id}/poster?t=${Date.now()}" alt="">` : `<div class="ph">none</div>`}
          <div class="row" style="flex-direction:column;align-items:flex-start;gap:6px">
            <label class="btn sm">Upload…<input type="file" id="f_poster" accept="image/png,image/jpeg,image/webp" hidden></label>
            ${d.poster ? `<button class="btn sm ghost danger" id="f_poster_rm">Remove</button>` : ""}
            <span class="hint">Applied on the next run.</span></div></div></div>
    </div>`)}

  ${card("source", "What to search", [d.include_episodes && "TV episodes", d.include_movies && "Movies"].filter(Boolean).join(" + ") || "nothing", `
    <div class="row" style="gap:20px">${chk("f_eps", "TV episodes", d.include_episodes)}${chk("f_movies", "Movies", d.include_movies)}</div>
    <div class="f">Libraries
      <div class="row">${libs.map(l => `<label class="check"><input type="checkbox" class="f_lib" value="${esc(l.title)}" ${allLibs || d.libraries.includes(l.title) ? "checked" : ""}>${esc(l.title)} <span class="badge type">${l.type === "show" ? "TV" : "Movies"}</span></label>`).join("") || `<span class="hint">No matching libraries found.</span>`}</div></div>
    ${d.include_episodes ? `<label class="f">Only these shows <span class="hint">Leave empty to search every show. Use the exact Plex title.</span>${chipInput("only_shows", "show title…")}</label>` : ""}`)}

  ${card("match", "Matching", `${d.keywords.length} keywords${d.exclude_words.length ? `, ${d.exclude_words.length} excluded` : ""}${d.month_mode !== "off" && d.months.length ? " + air months" : ""}`, `
    <label class="f">Keywords <span class="hint">Whole words, any case. Press Enter or type a comma to add.</span>${chipInput("keywords", "add keyword…")}</label>
    <label class="f">Never match these words <span class="hint">If one of these appears in the title or matched text, the item is skipped, e.g. "doc holiday".</span>${chipInput("exclude_words", "add word to ignore…", true)}</label>
    <div class="f">Look for keywords in
      <div class="row">${FIELDS.map(([v, l]) => `<label class="check"><input type="checkbox" class="f_field" value="${v}" ${d.fields.includes(v) ? "checked" : ""}>${l}</label>`).join("")}</div>
      <span class="hint">For episodes, genre, collection and label come from the show. If a show matches, all its episodes are included.</span></div>
    <div class="f">Air or release month
      <div class="months" id="f_months">${MONTHS.map((m, i) => `<button data-m="${i + 1}" class="${d.months.includes(i + 1) ? "on" : ""}">${m}</button>`).join("")}</div>
      ${sel("f_month_mode", [["off","Ignore months"],["and","Keyword match AND aired in these months (fewer false hits)"],["or","Keyword match OR aired in these months (catches vague titles)"]], d.month_mode)}
      ${d.month_mode === "or" ? `<span class="hint">⚠ “OR” adds every episode that aired in those months. Pair it with “Only these shows”.</span>` : ""}</div>
    <div class="row" style="gap:22px">${chk("f_unw", "Unwatched only", d.unwatched_only)}</div>
    <label class="f">Add a Plex label to everything matched <span class="hint">e.g. “Christmas”. Lets you build Plex smart filters from it. Removed again when an item stops matching. Leave blank to turn off.</span>
      <input type="text" id="f_label" value="${esc(d.write_label)}" placeholder="Label name (optional)" style="max-width:280px"></label>`)}

  ${card("order", "Order & size", `${SORTS.find(s => s[0] === d.sort)?.[1] || ""}${d.limit_mode !== "none" ? ` · max ${d.limit_value} ${d.limit_mode === "count" ? "items" : "min"}` : ""}`, `
    <div class="grid2">
      <label class="f">Order${sel("f_sort", SORTS, d.sort)}</label>
      ${d.sort === "interleave" ? `<label class="f">Episodes between movies<input type="number" id="f_every" min="1" max="20" value="${d.interleave_every}"></label>` : "<div></div>"}
    </div>
    <div class="grid3">
      <label class="f">Size limit${sel("f_limit_mode", [["none","No limit"],["count","Max number of items"],["minutes","Max total minutes"]], d.limit_mode)}</label>
      ${d.limit_mode !== "none" ? `<label class="f">${d.limit_mode === "count" ? "Items" : "Minutes"}<input type="number" id="f_limit_value" min="1" value="${d.limit_value || ""}"></label>
      <label class="f">Which ones${sel("f_limit_pick", [["first","First in order"],["random","Random pick each run"]], d.limit_pick)}</label>` : ""}
    </div>`)}

  ${card("who", "Who gets it", esc(userSub), isCol ? `<div class="info">Collections belong to the library, so everyone with access sees them.</div>` : `
    <div class="users">
      <div class="user ${d.include_owner ? "on" : ""}" data-owner><div class="av">★</div>You (server owner)</div>
      ${users.map(u => `<div class="user ${d.users.includes(u.id) ? "on" : ""}" data-uid="${u.id}">${u.thumb ? `<img src="${esc(u.thumb)}" alt="">` : `<div class="av">${esc(u.name[0] || "?")}</div>`}${esc(u.name)}${u.home ? ` <span class="badge type">home</span>` : ""}</div>`).join("")}
    </div>
    ${S.usersErr ? `<div class="warn">Couldn't load Plex users: ${esc(S.usersErr)}</div>` : (!users.length && S.users ? `<span class="hint">No other Plex users have access to this server.</span>` : "")}
    <span class="hint">Each person gets their own copy, built from what they can see. “Unwatched only” uses their own watch history.</span>`)}

  ${card("schedule", "Schedule & season", seasonSub, `
    <div class="row">${chk("f_sch", "Run automatically", d.schedule_enabled)}
      <select id="f_cron_preset" style="width:auto">${CRONS.map(([v, l]) => `<option value="${v}" ${v === d.cron ? "selected" : ""}>${l}</option>`).join("")}<option value="" ${CRONS.some(c => c[0] === d.cron) ? "" : "selected"}>Custom cron…</option></select>
      <input type="text" id="f_cron" value="${esc(d.cron)}" style="width:150px;font-family:ui-monospace,monospace"></div>
    <div class="row" style="margin-top:4px">${chk("f_season", "Seasonal", d.season.enabled)}
      <span class="meta">from</span><input type="text" id="f_s_start" value="${esc(d.season.start)}" placeholder="MM-DD" style="width:80px">
      <span class="meta">to</span><input type="text" id="f_s_end" value="${esc(d.season.end)}" placeholder="MM-DD" style="width:80px">
      <span class="meta">then</span>${sel("f_s_off", [["delete","delete it"],["empty","empty it"]], d.season.off_action).replace("<select", '<select style="width:auto"')}</div>
    <span class="hint">Seasonal: a daily check builds the ${isCol ? "collection" : "playlist"} when the season starts and removes it after the end date, whether or not it runs automatically. “Apply to Plex” always works.</span>
    <div class="meta">Last run: ${lastRunText(d.last_run)}</div>`)}

  <div class="actions">
    <button class="btn pri" id="b_save">${S.dirty ? "Save changes •" : "Save"}</button>
    <button class="btn" id="b_prev">Preview</button>
    <button class="btn" id="b_add">+ Add items</button>
    <button class="btn ghost" id="b_dup">Duplicate</button>
    <button class="btn ghost danger" id="b_del">Delete</button>
    <span class="spacer"></span>
    <button class="btn pri" id="b_apply">Apply to Plex →</button>
  </div>
  <div class="panel" id="previewPanel" style="margin-top:12px">${renderPreview()}</div>`;

  bindRule();
}

function bindRule() {
  const d = S.draft;
  $$("details.card").forEach(el => el.addEventListener("toggle", () => {
    el.open ? S.openCards.add(el.dataset.card) : S.openCards.delete(el.dataset.card); }));
  ["keywords","exclude_words","only_shows"].forEach(bindChips);
  const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
  on("#f_name", "input", e => set("name", e.target.value));
  on("#f_title", "input", e => set("playlist_title", e.target.value));
  on("#f_desc", "input", e => set("description", e.target.value));
  $$("#f_output button").forEach(b => b.onclick = () => set("output", b.dataset.v, true));
  on("#f_eps", "change", e => set("include_episodes", e.target.checked, true));
  on("#f_movies", "change", e => set("include_movies", e.target.checked, true));
  $$(".f_lib").forEach(c => c.onchange = () => {
    const all = $$(".f_lib"), checked = all.filter(x => x.checked).map(x => x.value);
    set("libraries", checked.length === all.length ? [] : checked);
  });
  $$(".f_field").forEach(c => c.onchange = () => set("fields", $$(".f_field").filter(x => x.checked).map(x => x.value)));
  $$("#f_months button").forEach(b => b.onclick = () => {
    const m = +b.dataset.m; set("months", d.months.includes(m) ? d.months.filter(x => x !== m) : [...d.months, m].sort((a, b) => a - b), true); });
  on("#f_month_mode", "change", e => set("month_mode", e.target.value, true));
  on("#f_unw", "change", e => set("unwatched_only", e.target.checked));
  on("#f_label", "input", e => set("write_label", e.target.value));
  on("#f_sort", "change", e => set("sort", e.target.value, true));
  on("#f_every", "input", e => set("interleave_every", +e.target.value || 3));
  on("#f_limit_mode", "change", e => set("limit_mode", e.target.value, true));
  on("#f_limit_value", "input", e => set("limit_value", +e.target.value || 0));
  on("#f_limit_pick", "change", e => set("limit_pick", e.target.value));
  $$(".user").forEach(u => u.onclick = () => {
    if (u.hasAttribute("data-owner")) set("include_owner", !d.include_owner, true);
    else { const id = u.dataset.uid; set("users", d.users.includes(id) ? d.users.filter(x => x !== id) : [...d.users, id], true); }
  });
  on("#f_sch", "change", e => set("schedule_enabled", e.target.checked));
  on("#f_cron_preset", "change", e => { if (e.target.value) { $("#f_cron").value = e.target.value; set("cron", e.target.value); } });
  on("#f_cron", "input", e => set("cron", e.target.value.trim()));
  on("#f_season", "change", e => { d.season.enabled = e.target.checked; dirty(); });
  on("#f_s_start", "input", e => { d.season.start = e.target.value.trim(); dirty(); });
  on("#f_s_end", "input", e => { d.season.end = e.target.value.trim(); dirty(); });
  on("#f_s_off", "change", e => { d.season.off_action = e.target.value; dirty(); });
  on("#f_poster", "change", e => guard(null, async () => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    await api(`/api/rules/${d.id}/poster`, {method: "POST", body: fd}); toast("Poster saved — it's sent to Plex on the next run");
    await loadRules(null, true);
  }));
  on("#f_poster_rm", "click", e => guard(e.target, async () => {
    await api(`/api/rules/${d.id}/poster`, {method: "DELETE"}); await loadRules(null, true); }));

  $("#b_save").onclick = e => guard(e.target, async () => { await saveRule(); toast("Saved"); });
  $("#b_prev").onclick = e => guard(e.target, async () => { await saveRule(); await runPreview(); });
  $("#b_add").onclick = () => openAdd({type: "rule", id: d.id});
  $("#b_dup").onclick = e => guard(e.target, async () => {
    if (S.dirty) await saveRule();
    const r = await api(`/api/rules/${d.id}/duplicate`, {method: "POST"}); S.preview = null; await loadRules(r.id); toast("Duplicated"); });
  $("#b_del").onclick = e => { if (confirm(`Delete rule “${d.name}”? The ${d.output} in Plex is kept.`))
    guard(e.target, async () => { await api(`/api/rules/${d.id}`, {method: "DELETE"}); S.preview = null; S.dirty = false; S.draft = null; await loadRules(); }); };
  $("#b_apply").onclick = e => guard(e.target, async () => { await saveRule(); await runPreview(); confirmApply(); });
  bindPreview();
}

const EDITABLE = ["name","playlist_title","output","description","include_episodes","include_movies","libraries","only_shows",
  "keywords","exclude_words","fields","months","month_mode","unwatched_only","sort","interleave_every","limit_mode",
  "limit_value","limit_pick","include_owner","users","write_label","schedule_enabled","cron","season"];
async function saveRule() {
  const d = S.draft, body = {};
  EDITABLE.forEach(k => body[k] = d[k]);
  await api(`/api/rules/${d.id}`, {method: "PUT", body});
  S.dirty = false; await loadRules(d.id);
}

/* ── Preview & apply ───────────────────────────── */
async function runPreview() {
  const p = $("#previewPanel");
  if (p) p.innerHTML = `<div class="empty"><span class="spin"></span> Scanning libraries…</div>`;
  S.preview = await api(`/api/rules/${S.ruleId}/preview`, {method: "POST"});
  if ($("#previewPanel")) { $("#previewPanel").innerHTML = renderPreview(); bindPreview(); }
}
function epRow(e, o = {}) {
  const movie = e.type === "movie";
  const reason = e.reason ? `<span class="badge ${e.reason}">${e.reason === "added" ? "hand-picked" : e.reason === "month" ? "aired " + esc(e.detail) : esc(e.reason) + (e.detail ? ": " + esc(e.detail) : "")}</span>` : "";
  const sub = movie ? `Movie${e.year ? " · " + e.year : ""}` : `${esc(e.show)} S${pad(e.season)}E${pad(e.episode)}${e.aired ? " · " + e.aired : ""}`;
  return `<div class="ep ${movie ? "movie" : ""} ${o.out ? "out" : ""}" data-key="${e.ratingKey}">
    ${o.handle ? `<span class="handle" title="Drag to reorder">⋮⋮</span>` : ""}
    ${img(e.thumb)}
    <div class="t"><b>${esc(e.title)}</b><small>${sub}${e.watched ? " · watched" : ""}</small>${reason}</div>
    <div class="row" style="gap:6px;flex:none">${o.html || ""}</div></div>`;
}
function diffChips(d) {
  if (!d) return "";
  if (!d.exists) return `<div class="diff"><span>New — will be created</span></div>`;
  const parts = [];
  if (d.added.length) parts.push(`<span class="plus">+${d.added.length} new</span>`);
  if (d.removed.length) parts.push(`<span class="minus">−${d.removed.length} removed</span>`);
  if (d.reordered) parts.push(`<span>reordered</span>`);
  if (!parts.length) parts.push(`<span>No changes vs. Plex</span>`);
  return `<div class="diff">${parts.join("")}</div>`;
}
function renderPreview() {
  const p = S.preview;
  if (!p) return `<h3>Preview</h3><div class="empty">Click <b>Preview</b> to see what this rule finds.</div>`;
  const inc = p.included.map(e => epRow(e, {html: e.reason === "added"
      ? `<button class="btn sm" data-act="remove_extra">Remove</button>`
      : `<button class="btn sm" data-act="exclude">Exclude</button>`})).join("");
  const exc = p.excluded.map(e => epRow(e, {out: true, html: `<button class="btn sm" data-act="include">Include</button>`})).join("");
  const counts = {ep: p.included.filter(e => e.type !== "movie").length, mv: p.included.filter(e => e.type === "movie").length};
  return `<div class="row" style="justify-content:space-between"><h3 style="margin:0">Preview · ${p.included.length} items
      <span style="text-transform:none;letter-spacing:0;font-weight:400">(${counts.ep} episodes, ${counts.mv} movies · ${Math.floor(p.total_minutes / 60)}h ${p.total_minutes % 60}m)</span></h3>
    <span class="meta">compared with ${p.preview_for === "You" ? "your" : esc(p.preview_for) + "'s"} copy in Plex</span></div>
    ${diffChips(p.diff)}
    ${!p.in_season ? `<div class="warn">This rule is off season. Scheduled runs will remove the ${S.draft.output}, but “Apply to Plex” still builds it.</div>` : ""}
    ${p.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join("")}
    ${p.trimmed ? `<div class="info" style="margin-top:10px">${p.trimmed} more matched, but the size limit left them out.</div>` : ""}
    ${p.missing.length ? `<div class="warn">Hand-picked but not found in the library: ${p.missing.map(esc).join(", ")}</div>` : ""}
    <div class="eps">${inc || `<div class="empty">No matches.</div>`}</div>
    ${p.excluded.length ? `<details class="plain"><summary>${p.excluded.length} excluded</summary><div class="eps">${exc}</div></details>` : ""}`;
}
function bindPreview() {
  $$("#previewPanel [data-act]").forEach(b => b.onclick = () => guard(b, async () => {
    const key = b.closest(".ep").dataset.key, keepOpen = $("#previewPanel details")?.open;
    await api(`/api/rules/${S.ruleId}/toggle`, {method: "POST", body: {ratingKey: key, action: b.dataset.act}});
    await loadRules(null, true); await runPreview();
    if (keepOpen) $("#previewPanel details")?.setAttribute("open", "");
  }));
}
function confirmApply() {
  const p = S.preview, d = p.diff, kind = S.draft.output;
  const list = (arr, cls, sign) => arr.length ? `<div class="f" style="margin-top:10px"><b class="${cls}">${sign} ${arr.length}</b>
    <div class="meta" style="max-height:150px;overflow:auto">${arr.slice(0, 60).map(esc).join("<br>")}${arr.length > 60 ? `<br>…and ${arr.length - 60} more` : ""}</div></div>` : "";
  modal(`<div class="hd"><h2>Apply “${esc(S.draft.playlist_title)}”?</h2><button class="btn ghost" onclick="closeModal()">✕</button></div>
    <div class="bd">
      <p style="margin-top:0">${d.exists ? `Updates the existing ${kind}` : `Creates a new ${kind}`} with <b>${p.included.length}</b> items for <b>${p.targets.map(esc).join(", ")}</b>.</p>
      ${d.exists && !d.added.length && !d.removed.length && !d.reordered ? `<div class="info">Nothing changes for ${esc(p.preview_for)}. Other users' copies will still be checked.</div>` : ""}
      ${list(d.added, "ok-t", "+")}${list(d.removed, "err-t", "−")}
      ${p.targets.length > 1 ? `<p class="meta">The changes above are for ${p.preview_for === "You" ? "your copy" : esc(p.preview_for)}. Other users can differ slightly because of their library access and watch history.</p>` : ""}
    </div>
    <div class="ft"><button class="btn" onclick="closeModal()">Cancel</button><button class="btn pri" id="doApply">Apply to Plex</button></div>`);
  $("#doApply").onclick = e => guard(e.target, async () => {
    const r = await api(`/api/rules/${S.ruleId}/apply`, {method: "POST"});
    closeModal();
    const errs = r.targets.filter(t => t.error);
    errs.length ? toast(errs.map(t => `${t.user}: ${t.error}`).join(" · "), true)
      : toast(r.targets.map(t => `${t.user}: ${t.action}${t.count ? ` (${t.count})` : ""}`).join(" · "));
    await loadRules(null, true); await runPreview();
  });
}

/* ── Add-items modal ───────────────────────────── */
function openAdd(mode) {
  S.addMode = {...mode, changed: false};
  modal(`<div class="hd"><input type="text" id="searchQ" placeholder="Search shows, episode titles or movies…" autocomplete="off">
    <button class="btn" onclick="closeModal()">Done</button></div>
    <div class="bd" id="searchResults"><div class="empty">Type at least 2 characters.</div></div>`);
  S.onModalClose = async () => {
    if (!S.addMode.changed) return;
    if (S.addMode.type === "rule") { await loadRules(null, true); await runPreview().catch(e => toast(e.message, true)); }
    else openPlaylist(S.plKey);
  };
  let t; $("#searchQ").oninput = () => { clearTimeout(t); t = setTimeout(doSearch, 300); }; $("#searchQ").focus();
}
async function doSearch() {
  const q = $("#searchQ")?.value.trim(); if (!q || q.length < 2) return;
  $("#searchResults").innerHTML = `<div class="empty"><span class="spin"></span></div>`;
  const r = await api(`/api/search?q=${encodeURIComponent(q)}`).catch(e => (toast(e.message, true), {shows: [], items: []}));
  $("#searchResults").innerHTML = `
    ${r.shows.length ? `<h3>Shows — click to browse episodes</h3><div class="shows">${r.shows.map(s => `
      <div class="show" data-show="${s.ratingKey}">${img(s.thumb)}${esc(s.title)}${s.year ? ` (${s.year})` : ""}</div>`).join("")}</div>` : ""}
    <h3 style="margin-top:12px">Episodes & movies</h3>
    <div class="eps">${r.items.map(addRow).join("") || `<div class="empty">No titles match.</div>`}</div>`;
  bindAdd();
}
const addRow = e => epRow(e, {html: `<button class="btn sm" data-add="${e.ratingKey}">+ Add</button>`});
function bindAdd() {
  $$("#searchResults [data-show]").forEach(el => el.onclick = async () => {
    $("#searchResults").innerHTML = `<div class="empty"><span class="spin"></span></div>`;
    const r = await api(`/api/shows/${el.dataset.show}/episodes`);
    let html = `<div class="row"><button class="btn sm" id="backSearch">← Back</button><b>${esc(r.title)}</b></div>`, season = null;
    for (const e of r.episodes) {
      if (e.season !== season) { season = e.season; html += `<div class="season">${season === 0 ? "Specials" : "Season " + season}</div>`; }
      html += addRow(e);
    }
    $("#searchResults").innerHTML = html; $("#backSearch").onclick = doSearch; bindAdd();
  });
  $$("#searchResults [data-add]").forEach(b => b.onclick = () => guard(b, async () => {
    const key = b.dataset.add, m = S.addMode;
    if (m.type === "rule") await api(`/api/rules/${m.id}/toggle`, {method: "POST", body: {ratingKey: key, action: "add"}});
    else await api(`/api/playlists/${m.id}/add?user=${encodeURIComponent(S.plUser)}`, {method: "POST", body: {ratingKeys: [key]}});
    m.changed = true; setTimeout(() => { b.textContent = "✓ Added"; b.disabled = true; });
  }));
}

/* ── Playlists ─────────────────────────────────── */
async function initPlaylists() {
  const users = await loadUsers();
  $("#plUser").innerHTML = `<option value="">You</option>` + users.map(u => `<option value="${u.id}" ${u.id === S.plUser ? "selected" : ""}>${esc(u.name)}</option>`).join("");
  $("#plUser").onchange = e => { S.plUser = e.target.value; S.plKey = null; $("#plEditor").innerHTML = `<div class="panel empty">Pick a playlist.</div>`; loadPlaylists(); };
  loadPlaylists();
}
const uq = () => `?user=${encodeURIComponent(S.plUser)}`;
async function loadPlaylists() {
  $("#plList").innerHTML = `<div class="meta"><span class="spin"></span></div>`;
  const pls = await api("/api/playlists" + uq()).catch(e => (toast(e.message, true), []));
  $("#plList").innerHTML = pls.map(p => `
    <div class="li ${p.ratingKey === S.plKey ? "on" : ""}" data-key="${p.ratingKey}">
      <div class="nm">${esc(p.title)} ${p.rule ? `<span class="pill acc">rule</span>` : ""}${p.smart ? `<span class="pill">smart</span>` : ""}</div>
      <small>${p.count} items${p.duration ? ` · ${Math.round(p.duration / 60000)} min` : ""}</small></div>`).join("")
    || `<div class="meta" style="padding:8px">No video playlists.</div>`;
  S.plMeta = Object.fromEntries(pls.map(p => [p.ratingKey, p]));
  $$("#plList .li").forEach(el => el.onclick = () => openPlaylist(el.dataset.key));
}
async function openPlaylist(key) {
  S.plKey = key;
  $$("#plList .li").forEach(el => el.classList.toggle("on", el.dataset.key === key));
  $("#plEditor").innerHTML = `<div class="panel empty"><span class="spin"></span></div>`;
  S.pl = await api(`/api/playlists/${key}` + uq());
  renderPlaylist();
}
function renderPlaylist() {
  const p = S.pl, ro = p.smart, rule = S.plMeta?.[S.plKey]?.rule;
  $("#plEditor").innerHTML = `<div class="panel">
    <div class="row">
      <input type="text" id="plTitle" value="${esc(p.title)}" style="flex:1;font-size:17px;min-width:180px" ${ro ? "disabled" : ""}>
      ${ro ? "" : `<button class="btn" id="plRename">Rename</button><button class="btn" id="plAdd">+ Add</button>`}
      <button class="btn ghost danger" id="plDel">Delete</button></div>
    ${rule ? `<div class="warn">Rule “${esc(rule)}” manages this playlist. Its next run replaces changes made here, so exclude or add items in the rule instead.</div>` : ""}
    <div class="meta" style="margin-top:8px">${p.items.length} items${ro ? " · Smart playlist (read-only, edit its filters in Plex)" : " · drag ⋮⋮ or use ↑↓ to reorder"}</div>
    <div class="eps" id="plItems">${p.items.map((e, i) => epRow(e, {handle: !ro, html: ro ? "" : `
      <button class="btn sm" data-mv="-1" ${i === 0 ? "disabled" : ""}>↑</button>
      <button class="btn sm" data-mv="1" ${i === p.items.length - 1 ? "disabled" : ""}>↓</button>
      <button class="btn sm danger" data-rm>✕</button>`})).join("") || `<div class="empty">Empty playlist.</div>`}</div></div>`;
  $("#plDel").onclick = e => { if (confirm(`Delete playlist “${p.title}” from Plex?`)) guard(e.target, async () => {
    await api(`/api/playlists/${S.plKey}` + uq(), {method: "DELETE"}); S.plKey = null;
    $("#plEditor").innerHTML = `<div class="panel empty">Deleted.</div>`; loadPlaylists(); }); };
  if (ro) return;
  $("#plRename").onclick = e => guard(e.target, async () => {
    await api(`/api/playlists/${S.plKey}/rename` + uq(), {method: "POST", body: {title: $("#plTitle").value}}); toast("Renamed"); loadPlaylists(); });
  $("#plAdd").onclick = () => openAdd({type: "playlist", id: S.plKey});
  const items = p.items;
  const move = (from, to) => guard(null, async () => {
    if (to < 0 || to >= items.length || from === to) return;
    const order = items.map(x => x.ratingKey); const [k] = order.splice(from, 1); order.splice(to, 0, k);
    S.pl = await api(`/api/playlists/${S.plKey}/move` + uq(), {method: "POST", body: {ratingKey: k, afterRatingKey: to === 0 ? null : order[to - 1]}});
    renderPlaylist();
  });
  $$("#plItems .ep").forEach((row, i) => {
    row.querySelector("[data-rm]").onclick = ev => guard(ev.target, async () => {
      S.pl = await api(`/api/playlists/${S.plKey}/remove` + uq(), {method: "POST", body: {ratingKeys: [row.dataset.key]}});
      renderPlaylist(); loadPlaylists(); });
    row.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => move(i, i + +b.dataset.mv));
    const h = row.querySelector(".handle");
    h.onmousedown = h.ontouchstart = () => row.draggable = true;
    row.ondragstart = ev => { ev.dataTransfer.setData("text/plain", i); row.classList.add("drag"); };
    row.ondragend = () => { row.draggable = false; row.classList.remove("drag"); };
    row.ondragover = ev => ev.preventDefault();
    row.ondrop = ev => { ev.preventDefault(); move(+ev.dataTransfer.getData("text/plain"), i); };
  });
}

/* ── History ───────────────────────────────────── */
async function loadHistory() {
  const box = $("#historyBox"); box.innerHTML = `<div class="panel empty"><span class="spin"></span></div>`;
  const h = await api("/api/history").catch(e => (toast(e.message, true), []));
  const trig = {manual: "manual", schedule: "⏱ scheduled", season: "🗓 season", test: "test"};
  box.innerHTML = `<div class="row" style="justify-content:space-between;margin-bottom:12px"><h3 style="margin:0">Run history</h3>
    ${h.length ? `<button class="btn sm ghost danger" id="clrHist">Clear</button>` : ""}</div>
    <div class="hist">${h.map(ev => `<div class="hrow">
      <div class="top">${ev.ok ? `<span class="ok-t">✓</span>` : `<span class="err-t">✗</span>`}<b>${esc(ev.rule)}</b>
        <span class="meta">→ ${esc(ev.playlist)}</span><span class="pill">${esc(trig[ev.trigger] || ev.trigger)}</span>
        ${ev.changed ? `<span class="pill on">changed</span>` : ""}<span class="meta" style="margin-left:auto">${when(ev.at)}</span></div>
      <ul>${ev.targets.map(t => `<li>${esc(t.user)}: ${t.error ? `<span class="err-t">${esc(t.error)}</span>` : `${esc(t.action)}${t.count ? `, ${t.count} items` : ""}${t.added ? ` <span class="ok-t">+${t.added}</span>` : ""}${t.removed ? ` <span class="err-t">−${t.removed}</span>` : ""}`}</li>`).join("")}</ul>
      ${(ev.added_titles?.length || ev.removed_titles?.length) ? `<details class="plain"><summary>Details</summary><div class="meta" style="margin-top:6px">
        ${ev.added_titles?.length ? `<div><b class="ok-t">Added:</b> ${ev.added_titles.map(esc).join(", ")}</div>` : ""}
        ${ev.removed_titles?.length ? `<div><b class="err-t">Removed:</b> ${ev.removed_titles.map(esc).join(", ")}</div>` : ""}</div></details>` : ""}
    </div>`).join("") || `<div class="panel empty">No runs yet.</div>`}</div>`;
  $("#clrHist")?.addEventListener("click", e => { if (confirm("Clear run history?")) guard(e.target, async () => { await api("/api/history", {method: "DELETE"}); loadHistory(); }); });
}

/* ── Settings ──────────────────────────────────── */
async function loadSettings() {
  const r = await api("/api/settings"); const s = r.settings;
  $("#settingsBox").innerHTML = `
  <div class="panel" style="margin-bottom:14px"><h3>Alerts</h3>
    <p class="meta" style="margin-top:0">Get told when a scheduled run changes a playlist or something fails. Fill in any or all of these.</p>
    <div class="grid2">
      <label class="f">Discord webhook URL<input type="url" id="s_discord" value="${esc(s.discord_url)}" placeholder="https://discord.com/api/webhooks/…">
        <span class="hint">Discord channel → Edit Channel → Integrations → Webhooks → New Webhook → Copy URL.</span></label>
      <label class="f">Home Assistant webhook URL<input type="url" id="s_ha" value="${esc(s.ha_url)}" placeholder="http://homeassistant.local:8123/api/webhook/playlistarr">
        <span class="hint">Create an automation with a Webhook trigger (ID: playlistarr). The run details arrive as <code>trigger.json</code>.</span></label>
      <label class="f">Other webhook (JSON POST)<input type="url" id="s_hook" value="${esc(s.webhook_url)}" placeholder="https://…"></label>
      <label class="f">Playlistarr address for alert links<input type="url" id="s_base" value="${esc(s.base_url)}" placeholder="http://tower.local:8585"></label>
    </div>
    <div class="row" style="margin-top:14px;gap:22px">
      <label class="f" style="flex-direction:row;align-items:center;gap:8px">Send alerts${sel("s_on", [["changes","when something changes or fails"],["always","after every scheduled run"],["errors","only on errors"],["never","never"]], s.notify_on).replace("<select", '<select style="width:auto"')}</label>
      ${chk("s_manual", "Also for manual “Apply to Plex”", s.notify_manual)}
    </div>
    <div class="row" style="margin-top:14px"><button class="btn pri" id="s_save">Save</button><button class="btn" id="s_test">Send test alert</button></div>
  </div>
  <div class="grid2">
    <div class="panel"><h3>Backup</h3><p class="meta" style="margin-top:0">Export all rules to a file, or import rules from one (they're added alongside your existing rules).</p>
      <div class="row"><a class="btn" href="/api/rules/export" download>Export rules</a>
      <label class="btn">Import…<input type="file" id="s_import" accept="application/json,.json" hidden></label></div></div>
    <div class="panel"><h3>About</h3><div class="meta">Playlistarr <b>v${esc(r.version)}</b><br>Plex: <b>${esc(r.plex_url)}</b><br>
      Login password: <b>${r.password ? "on" : "off"}</b><br>
      Plex address, token and password are set in the Unraid container settings.<br>
      <a href="https://github.com/va3-tor-byt/playlistarr" target="_blank" rel="noopener">GitHub ↗</a></div></div>
  </div>`;
  const vals = () => ({discord_url: $("#s_discord").value.trim(), ha_url: $("#s_ha").value.trim(), webhook_url: $("#s_hook").value.trim(),
    base_url: $("#s_base").value.trim(), notify_on: $("#s_on").value, notify_manual: $("#s_manual").checked});
  $("#s_save").onclick = e => guard(e.target, async () => { await api("/api/settings", {method: "PUT", body: vals()}); toast("Settings saved"); });
  $("#s_test").onclick = e => guard(e.target, async () => {
    const res = (await api("/api/settings/test", {method: "POST", body: vals()})).results;
    const bad = res.filter(x => !x.ok);
    bad.length ? toast(bad.map(x => `${x.channel}: ${x.error}`).join(" · "), true) : toast(`Test sent to ${res.map(x => x.channel.replace("_", " ")).join(", ")}`);
  });
  $("#s_import").onchange = e => guard(null, async () => {
    const f = e.target.files[0]; if (!f) return;
    const data = JSON.parse(await f.text());
    const r = await api("/api/rules/import", {method: "POST", body: data});
    toast(`Imported ${r.imported} rule${r.imported === 1 ? "" : "s"}`); await loadRules();
  });
}

/* ── Boot ──────────────────────────────────────── */
(async () => {
  await loadStatus();
  loadUsers().then(() => { if (S.draft) renderRule(); });
  await loadRules().catch(e => toast(e.message, true));
})();
