// Pulizia e Cestino (3.25), comuni a tutte le schede. Dalla 3.65.0 in un file a parte (in cache nel browser): i testi e la
// persona arrivano dalla pagina in <script type="application/json" id="cl-data"> (_cleanup.html).
(function(){
var D = JSON.parse(document.getElementById("cl-data").textContent), T = D.T, KIND = D.kind, PERSONS = D.persons, CUR = D.cur, ST = null;
function $(i){ return document.getElementById(i); }
function esc(s){ return String(s == null ? "" : s).replace(/[&<>"']/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
function fmt(s, a, b){ return String(s).replace("{a0}", a).replace("{a1}", b); }
function fsize(b){ if (b == null) return ""; if (b < 1000) return b + " B"; var u = ["KB","MB","GB","TB"], i = -1; do { b /= 1000; i++; } while (b >= 1000 && i < 3); return b.toFixed(b < 10 ? 1 : 0) + " " + u[i]; }
function api(url, body){ return fetch(url, body === undefined ? {credentials:"same-origin"} : {method:"POST", credentials:"same-origin", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)})
  .then(function(r){ return r.json().catch(function(){ return {}; }).then(function(j){ if (!r.ok) { j.status = r.status; throw j; } return j; }); }); }
function info(t){ return '<button type="button" class="ibtn" aria-label="i" data-info="' + esc(t) + '">i</button>'; }
function who(){ return (ST && ST.who) || CUR || (PERSONS.length === 1 ? PERSONS[0] : ""); }
function picker(){ if (PERSONS.length < 2) return ""; return '<label class="row" style="gap:.4rem"><span class="mut">' + esc(T.who) + '</span><select id="cl-who">' + PERSONS.map(function(p){ return '<option ' + (p === who() ? "selected" : "") + '>' + esc(p) + '</option>'; }).join("") + '</select></label>'; }
function bindPicker(){ var w = $("cl-who"); if (w) w.onchange = function(){ ST.who = w.value; clean(); }; }
function open(mode){ ST = ST || {}; ST.who = who() || PERSONS[0] || ""; $("cl-modal").hidden = false; document.querySelectorAll('input[name=clmode]').forEach(function(r){ r.checked = r.value === mode; }); mode === "trash" ? trash() : clean(); }
window.cleanupOpen = open;
function clean(){
  var rep = ["note", "reminder", "event", "contact"].indexOf(KIND) >= 0, p = who();
  var intro = rep ? T.intro_rep : fmt(T["intro_" + KIND] || T.intro_files, p);
  $("cl-body").innerHTML = '<div class="row" style="justify-content:space-between;align-items:center">' + picker() + '</div><p>' + esc(intro) + '</p><button id="cl-go">' + esc(T.start) + '</button>';
  bindPicker(); $("cl-go").onclick = rep ? report : run; }
function report(){ var p = who();
  api("/cleanup/dups?" + new URLSearchParams({kind: KIND, person: p})).then(function(r){
    var h = '<div class="row" style="justify-content:space-between;align-items:center">' + picker() + '</div><p class="mut row" style="gap:.4rem;align-items:center">' + esc(T.rep_short) + info(T.intro_rep) + '</p><h3 style="font-size:15px">' + esc(T["rep_" + KIND]) + ' <span class="mut">(' + esc(fmt(T.rep_groups, r.groups.length)) + ')</span></h3>';
    if (!r.groups.length) h += '<p class="mut">' + esc(T.none) + '</p>';
    r.groups.forEach(function(g){ h += '<div class="cl-r" style="grid-template-columns:minmax(0,1fr) auto"><span class="p"><b style="font-weight:500">' + esc(g.title || "—") + '</b> <span class="mut">' + esc(g.sub || "") + '</span></span><span class="mut">×' + g.items.length + '</span><span class="c">' + g.items.map(function(it, n){ return '<a href="/item/' + it.id + '">' + esc(fmt(T.copy_n, n + 1)) + '</a>'; }).join(" · ") + '</span></div>'; });
    $("cl-body").innerHTML = h; bindPicker(); }).catch(function(e){ $("cl-body").innerHTML = '<p class="err">' + esc(e.error || e.status) + '</p>'; }); }
function run(){ var p = who();
  $("cl-body").innerHTML = '<p class="mut" id="cl-pr">' + esc(T.scan) + '</p><div class="bar2"><i id="cl-bar"></i></div>';
  api("/fm/api/cleanup", {root: p, kind: KIND}).then(function(r){ (function poll(){ api("/fm/api/job/" + r.job).then(function(j){
      if (j.state === "run") { $("cl-bar").style.width = (j.total ? Math.round(100 * j.done / j.total) : 3) + "%"; $("cl-pr").textContent = T.scan + (j.total ? " " + j.done + "/" + j.total : ""); return setTimeout(poll, 700); }
      if (!j.result && j.code) { $("cl-body").innerHTML = '<div class="row">' + picker() + '</div><p class="mut">' + esc(j.code === "posta" ? T.nomail : T.noel) + '</p>'; bindPicker(); return; }
      if (!j.result) { $("cl-body").innerHTML = '<div class="err">' + esc((j.errors || []).join("\n") || "?") + '</div>'; return; }
      ST.job = r.job; show(j.result); }).catch(function(){ setTimeout(poll, 1500); }); })(); })
  .catch(function(e){ $("cl-body").innerHTML = '<div class="row">' + picker() + '</div><p class="mut">' + esc(e && e.error === "elenco" ? T.noel : e && e.error === "posta" ? T.nomail : (e.error || e.status)) + '</p>'; bindPicker(); }); }
function show(res){ ST.res = res; var k = res.kind, h = '<div class="row" style="justify-content:space-between;align-items:center">' + picker() + '<span class="mut">' + esc(fmt(T.files, res.files)) + '</span></div>';
  ["A", "B", "C"].forEach(function(g){ if (!T[k + "_" + g]) return; var rows = res[g] || [], tot = 0; rows.forEach(function(r){ tot += r.size; });
    var ro = !!T[k + "_" + g + "ro"];
    h += '<details class="cl-g" ' + (rows.length && g === "A" ? "open" : "") + '><summary>' + (ro ? '' : '<input type="checkbox" data-all="' + g + '" ' + (g === "A" ? "checked" : "") + '>') + esc(T[k + "_" + g]) + ' <span class="mut">(' + (res["n" + g] > rows.length ? esc(fmt(T.first, rows.length, res["n" + g])) : rows.length + ' · ' + fsize(tot)) + ')</span>' + info(T[k + "_" + g + "i"]) + '</summary>';
    if (!rows.length) h += '<p class="mut">' + esc(T.none) + '</p>';
    rows.forEach(function(r, i){ var dir = r.path.split("/").slice(0, -1).join("/"), name = k === "mail" ? (r.subject || r.path.split("/").pop()) : r.path.split("/").pop();
      var where = k === "mail" ? r.account + (r.folder && r.folder !== "." ? "/" + r.folder : "") : dir;
      var cl = k === "mail" ? (T["mail_" + g + (g === "A" && r.kept === "nas" ? "cn" : "c")] || T.same) : T.copy;
      h += '<div class="cl-r"' + (ro ? ' style="grid-template-columns:minmax(0,1fr) auto"' : '') + '>' + (ro ? '' : '<input type="checkbox" data-g="' + g + '" data-i="' + i + '" ' + (g === "A" ? "checked" : "") + '>') + '<span class="p" title="' + esc(r.path) + '">' + esc(name) + ' <span class="mut">' + esc(where) + (r.state === "extra" ? " · " + esc(T.extra) : "") + '</span></span><span class="row" style="gap:.4rem"><span class="mut">' + fsize(r.size) + '</span>' +
        (k === "files" && window.fmGo ? '<button class="tint small" data-show="' + esc(dir) + '">' + esc(T.show) + '</button>' : '') + '</span>' +
        (r.copies ? '<span class="c">' + esc(cl) + (k === "mail" ? '' : ' ' + r.copies.map(esc).join(" · ")) + '</span>' : '') + '</div>'; });
    h += '</details>'; });
  h += '<div class="row" style="margin-top:1rem;justify-content:space-between"><button class="tint" id="cl-again">' + esc(T.again) + '</button><button class="red" id="cl-del"></button></div>';
  $("cl-body").innerHTML = h; bindPicker(); count();
  $("cl-body").querySelectorAll("[data-all]").forEach(function(c){ c.addEventListener("click", function(ev){ ev.stopPropagation(); }); c.addEventListener("change", function(){ $("cl-body").querySelectorAll('[data-g="' + c.dataset.all + '"]').forEach(function(x){ x.checked = c.checked; }); count(); }); });
  $("cl-body").querySelectorAll("[data-g]").forEach(function(c){ c.addEventListener("change", count); });
  $("cl-body").querySelectorAll("[data-show]").forEach(function(b){ b.addEventListener("click", function(){ $("cl-modal").hidden = true; window.fmGo(who(), b.dataset.show); }); });
  $("cl-again").onclick = run; $("cl-del").onclick = del; }
function sel(){ var out = []; $("cl-body").querySelectorAll("[data-g]:checked").forEach(function(c){ out.push([c.dataset.g, +c.dataset.i]); }); return out; }
function count(){ var s = sel(), t = 0; s.forEach(function(x){ t += ST.res[x[0]][x[1]].size; }); var b = $("cl-del"); b.textContent = fmt(T.del, s.length, fsize(t)); b.disabled = !s.length; }
function del(){ var s = sel(); if (!s.length) return; $("cl-del").disabled = true;
  api("/fm/api/cleanup/delete", {job: ST.job, items: s}).then(function(r){ if (!r.job) return run();
    (function poll(){ api("/fm/api/job/" + r.job).then(function(j){ if (j.state === "run") return setTimeout(poll, 500);
      $("cl-body").innerHTML = '<p>' + esc(fmt(T.moved, j.done)) + (j.errors && j.errors.length ? '</p><div class="err">' + j.errors.map(esc).join("<br>") + '</div><p>' : '') + '</p><div class="row"><button class="tint" id="cl-undo">↶ ' + esc(T.undo) + '</button><button class="tint" id="cl-again">' + esc(T.again) + '</button><button class="tint" id="cl-tr">' + D.ic_trash + ' ' + esc(T.trash) + '</button></div>';
      $("cl-undo").onclick = function(){ api("/fm/api/history/undo", {}).then(function(){ setTimeout(run, 800); }); }; $("cl-again").onclick = run; $("cl-tr").onclick = function(){ open("trash"); };
      if (window.fmRefresh) window.fmRefresh(); }).catch(function(){ setTimeout(poll, 1000); }); })(); }); }
function trash(){ $("cl-body").innerHTML = '<p class="mut">…</p>';
  api("/fm/api/trash").then(function(r){ var h = '<p class="mut">' + esc(fmt(T.t_info, r.days)) + '</p>';
    if (!r.jobs.length) h += '<p>' + esc(T.t_empty) + '</p>';
    r.jobs.forEach(function(x){ var d = new Date(x.when * 1000), e = new Date(x.expires * 1000);
      h += '<div class="cl-r" style="grid-template-columns:minmax(0,1fr) auto"><span class="p"><b style="font-weight:500">' + esc(d.toLocaleString()) + '</b> <span class="mut">' + esc(fmt(T.t_items, x.n)) + ' · ' + esc(fmt(T.t_files, x.files)) + ' · ' + fsize(x.size) + '</span></span>' +
        '<span class="row" style="gap:.4rem"><button class="tint small" data-rs="' + esc(x.id) + '">' + esc(T.t_restore) + '</button><button class="red small" data-em="' + esc(x.id) + '">' + esc(T.t_empty_one) + '</button></span>' +
        '<span class="c">' + x.names.map(esc).join(" · ") + (x.n > x.names.length ? " …" : "") + (x.known ? (x.orig.length ? ' · ' + esc(T.t_from) + ' ' + x.orig.map(esc).join(", ") : "") : ' · ' + esc(T.t_unknown)) + (x.expires ? ' · ' + esc(fmt(T.t_exp, e.toLocaleDateString())) : '') + '</span></div>'; });
    $("cl-body").innerHTML = h;
    $("cl-body").querySelectorAll("[data-rs]").forEach(function(b){ b.onclick = function(){ b.disabled = true; api("/fm/api/trash/restore", {id: b.dataset.rs}).then(function(x){ if (window.fmRefresh) window.fmRefresh(); trash(); }); }; });
    $("cl-body").querySelectorAll("[data-em]").forEach(function(b){ b.onclick = function(){ if (!confirm(T.t_q)) return; b.disabled = true; api("/fm/api/trash/empty", {id: b.dataset.em}).then(trash); }; }); })
  .catch(function(e){ $("cl-body").innerHTML = '<p class="err">' + esc(e.error || e.status) + '</p>'; }); }
document.querySelectorAll('input[name=clmode]').forEach(function(r){ r.addEventListener("change", function(){ r.value === "trash" ? trash() : clean(); }); });
$("cl-x").addEventListener("click", function(){ $("cl-modal").hidden = true; });
$("cl-modal").addEventListener("click", function(e){ if (e.target === this) this.hidden = true; });
document.addEventListener("keydown", function(e){ if (e.key === "Escape" && !$("cl-modal").hidden) { $("cl-modal").hidden = true; e.stopImmediatePropagation(); } }, true);
document.querySelectorAll("[data-cleanup]").forEach(function(a){ a.addEventListener("click", function(e){ e.preventDefault(); open(a.dataset.cleanup); }); });
})();
