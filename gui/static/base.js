// Comportamenti comuni a tutte le pagine (dalla 3.65.0 in un file a parte, caricato in fondo alla pagina; prima in base.html).
// «i»: un solo popup per la pagina, vicino al pulsante; si chiude con un altro clic, fuori o con Esc (3.17)
(function(){ var pop = document.getElementById("ipop"), cur = null;
  function close(){ pop.hidden = true; if (cur) cur.setAttribute("aria-expanded", "false"); cur = null; }
  document.addEventListener("click", function(e){ var b = e.target.closest(".ibtn");
    if (!b) { if (!pop.contains(e.target)) close(); return; }
    e.preventDefault(); e.stopPropagation(); if (cur === b) { close(); return; } close();
    pop.textContent = b.dataset.info; pop.hidden = false; cur = b; b.setAttribute("aria-expanded", "true");
    var r = b.getBoundingClientRect(), w = pop.offsetWidth, x = Math.min(Math.max(16, r.left + window.scrollX - w / 2 + r.width / 2), window.scrollX + document.documentElement.clientWidth - w - 16);
    pop.style.left = x + "px"; pop.style.top = (r.bottom + window.scrollY + 8) + "px"; }, true);
  document.addEventListener("keydown", function(e){ if (e.key === "Escape") close(); });
  window.addEventListener("resize", close); })();

// Ricorda quali sezioni ripiegabili sono aperte (per questo browser). Senza localStorage la pagina funziona lo stesso.
document.querySelectorAll("details.grp[data-k]").forEach(function(d){
  try{var v=localStorage.getItem("grp:"+d.dataset.k); if(v!==null) d.open=(v==="1");}catch(e){}
  d.addEventListener("toggle",function(){try{localStorage.setItem("grp:"+d.dataset.k,d.open?"1":"0");}catch(e){}});
});
// 3.61.1: un collegamento interno (#id) apre le sezioni ripiegate che contengono il bersaglio, anche quando la pagina si
// apre già con l'ancora (dopo un salvataggio) o si clicca di nuovo lo stesso collegamento. Un campo di testo prende il fuoco.
(function(){
  function apri(h){ if(!h||h.length<2) return; var t=null; try{t=document.getElementById(decodeURIComponent(h.slice(1)));}catch(e){}
    if(!t) return; for(var d=t.parentElement; d; d=d.parentElement){ if(d.tagName==="DETAILS" && !d.open) d.open=true; }
    if(t.tagName==="DETAILS" && !t.open) t.open=true;
    t.scrollIntoView({block:"center"}); if(t.matches("input,textarea,select")){ try{t.focus({preventScroll:true});}catch(e){} } }
  apri(location.hash);
  window.addEventListener("hashchange",function(){apri(location.hash);});
  document.addEventListener("click",function(e){ var a=e.target.closest&&e.target.closest('a[href^="#"]');
    if(a && a.getAttribute("href")===location.hash){ e.preventDefault(); apri(location.hash); } });
})();
// I selettori di tema e lingua salvano appena cambiano.
document.querySelectorAll("form.autosave").forEach(function(f){f.addEventListener("change",function(){f.submit();});});
// 3.65.0: su iPhone il menu scorre di lato: la scheda aperta resta in vista. 3.65.2: la scheda aperta parte dal bordo sinistro
// (prima finiva al centro e a sinistra restava una scheda tagliata a metà); sfumature sui bordi dove c'è altro da scorrere.
(function(){ var n = document.querySelector("nav.tabs"); if (!n || !window.matchMedia("(max-width:700px)").matches) return;
  var a = n.querySelector("a.on"), pad = parseFloat(getComputedStyle(n).paddingLeft) || 16;
  if (a && a.offsetLeft + a.offsetWidth > n.clientWidth - pad) {   // la prima scheda da cui partire che lascia in vista quella aperta
    var its = n.children, x = a.offsetLeft;
    for (var i = 0; i < its.length; i++) { if (its[i].offsetLeft + n.clientWidth - 2 * pad >= a.offsetLeft + a.offsetWidth) { x = its[i].offsetLeft; break; } }
    n.scrollLeft = x - pad; }
  function fade(){ var max = n.scrollWidth - n.clientWidth;
    n.classList.toggle("fade-l", n.scrollLeft > 4); n.classList.toggle("fade-r", n.scrollLeft < max - 4); }
  fade(); n.addEventListener("scroll", fade, { passive: true }); window.addEventListener("resize", fade); })();

// 3.65.1 · gesti di iPhone e iPad (Simone: «segui le gesture di Apple in modo tale che se faccio swipe […] mi torna indietro
// esattamente nella pagina che volevo, nel percorso briciole di pane»). Come in iOS: dal bordo sinistro verso destra = indietro di
// un livello del percorso (l'elemento con data-up; senza percorso la pagina di prima), dal bordo destro verso sinistra = avanti,
// cioè di nuovo nel livello da cui si era tornati indietro. La pagina segue il dito con l'ombra e sotto si vede il livello di
// arrivo; oltre il 35% della larghezza, o con un colpo veloce, si va; altrimenti torna al suo posto. Solo nell'app aggiunta alla
// schermata Home (display-mode standalone): in Safari il gesto dal bordo è già del browser e i due si scontrerebbero. Sempre in
// standalone: giù dalla cima della pagina = aggiorna. Ovunque: una finestra (Pulizia, Confronto) trascinata giù si chiude.
// Le linguette e le tabelle che scorrono di lato tengono il loro scorrimento. Ascoltatori passivi; prefers-reduced-motion
// toglie le animazioni.
(function(){
  "use strict";
  if (!("ontouchstart" in window) || window.top !== window.self) return;
  var EDGE = 28, RIF = 0.35, PTR = 90, KEY = "sw:avanti", NAVK = "sw:gesto";
  var V = ((document.currentScript && document.currentScript.src.match(/[?&]v=([^&]+)/)) || [])[1] || "0";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  function app(){ return window.navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches; }
  function ic(n, s){ return '<svg class="ic" width="' + s + '" height="' + s + '" aria-hidden="true"><use href="/icons.svg?v=' + V + '#' + n + '"/></svg>'; }
  function stack(){ try { return JSON.parse(sessionStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
  function setStack(a){ try { sessionStorage.setItem(KEY, JSON.stringify(a.slice(-20))); } catch (e) {} }
  // «Avanti» vale solo subito dopo un «Indietro» fatto col gesto: un clic normale su un collegamento lo azzera, come in Safari
  try { if (sessionStorage.getItem(NAVK) !== "1") setStack([]); sessionStorage.removeItem(NAVK); } catch (e) {}
  function upLink(){ var a = document.querySelectorAll("[data-up]"); return a.length ? a[a.length - 1] : null; }
  function backTarget(){
    var u = upLink(); if (u) return { url: u.href, label: u.textContent.trim() };
    return history.length > 1 ? { url: null, label: "" } : null;
  }
  function fwdTarget(){ var s = stack(); return s.length ? { url: s[s.length - 1].url, label: s[s.length - 1].label } : null; }
  function go(dir, t){
    try { sessionStorage.setItem(NAVK, "1"); } catch (e) {}
    if (dir > 0) {   // indietro: ci si ricorda di questa pagina per «Avanti»
      var s = stack(); s.push({ url: location.href, label: (document.querySelector("nav.trail [aria-current]") || document.querySelector("h1") || {}).textContent || document.title }); setStack(s);
      if (t.url) location.assign(t.url); else history.back();
    } else { var s2 = stack(); s2.pop(); setStack(s2); location.assign(t.url); }
  }
  function scrollsX(el){
    for (; el && el !== document.body; el = el.parentElement) {
      if (el.scrollWidth > el.clientWidth + 2) { var o = getComputedStyle(el).overflowX; if (o === "auto" || o === "scroll") return true; }
    }
    return false;
  }
  var root = document.documentElement, under = null, ptr = null, s = null;
  function setX(x){ document.body.style.transform = x ? "translate3d(" + x + "px,0,0)" : ""; }
  function showUnder(dir, t, k){
    if (!under || !under.isConnected) { under = document.createElement("div"); under.setAttribute("aria-hidden", "true"); root.appendChild(under); }
    under.className = "sw-under" + (dir < 0 ? " fwd" : "");
    under.innerHTML = dir > 0 ? ic("chev-l", 20) + " " : "";
    under.appendChild(document.createTextNode(t.label || ""));
    if (dir < 0) under.insertAdjacentHTML("beforeend", ' <span class="flipx">' + ic("chev-l", 20) + "</span>");
    under.style.opacity = Math.min(1, 0.35 + k).toFixed(2);
  }
  function endDrag(ok, dir, t){
    var w = root.clientWidth;
    function fine(){ root.classList.remove("sw-drag", "sw-anim", "sw-fwd"); setX(0); if (under) under.style.opacity = 0; }
    if (reduce.matches) { fine(); if (ok) go(dir, t); return; }
    root.classList.add("sw-anim"); setX(ok ? dir * w : 0);
    setTimeout(function(){ if (ok) go(dir, t); else fine(); }, 270);
    if (ok) window.addEventListener("pageshow", function(e){ if (e.persisted) fine(); }, { once: true });   // ritorno dalla cache
  }
  function showPtr(k, on){
    if (!ptr || !ptr.isConnected) { ptr = document.createElement("div"); ptr.className = "ptr"; ptr.setAttribute("aria-hidden", "true"); ptr.innerHTML = ic("refresh", 18); root.appendChild(ptr); }
    ptr.classList.toggle("on", !!on);
    ptr.style.opacity = Math.min(1, k).toFixed(2);
    ptr.style.transform = "translateY(" + Math.round(Math.min(k, 1.2) * 34 - 34) + "px) rotate(" + Math.round(k * 270) + "deg)";
  }
  function hidePtr(){ if (ptr) { ptr.style.opacity = 0; ptr.classList.remove("on", "go"); } }
  document.addEventListener("touchstart", function(e){
    s = null; if (e.touches.length !== 1) return;
    var t = e.touches[0], w = root.clientWidth, el = e.target;
    var sheet = el.closest && el.closest(".fm-modal:not([hidden]) .fm-mbox");
    if (document.querySelector(".fm-modal:not([hidden])") && !sheet) return;
    s = { x: t.clientX, y: t.clientY, t: Date.now(), mode: null, sheet: sheet, ownX: scrollsX(el),
          left: t.clientX <= EDGE, right: t.clientX >= w - EDGE, top: window.scrollY <= 0 };
  }, { passive: true });
  document.addEventListener("touchmove", function(e){
    if (!s || e.touches.length !== 1) return;
    var t = e.touches[0], dx = t.clientX - s.x, dy = t.clientY - s.y, w = root.clientWidth;
    if (!s.mode) {
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
      var horiz = Math.abs(dx) > Math.abs(dy) * 1.2;
      if (s.sheet) { s.mode = (!horiz && dy > 0 && s.sheet.scrollTop <= 0) ? "sheet" : "none"; }
      else if (app() && horiz && s.left && dx > 0) { s.tgt = backTarget(); s.mode = s.tgt ? "back" : "none"; }
      else if (app() && horiz && s.right && dx < 0) { s.tgt = fwdTarget(); s.mode = s.tgt ? "fwd" : "none"; }
      else if (app() && !horiz && dy > 0 && s.top && !s.ownX) { s.mode = "ptr"; }
      else { s.mode = "none"; }
      if (s.mode === "back" || s.mode === "fwd") { root.classList.add("sw-drag"); root.classList.toggle("sw-fwd", s.mode === "fwd"); }
    }
    if (s.mode === "back" || s.mode === "fwd") {
      var dir = s.mode === "back" ? 1 : -1, x = dir > 0 ? Math.max(0, dx) : Math.min(0, dx);
      if (!reduce.matches) setX(x);
      showUnder(dir, s.tgt, Math.abs(x) / w);
    } else if (s.mode === "sheet") {
      s.sheet.classList.add("sw-sheet"); s.sheet.style.transform = "translateY(" + Math.max(0, dy) + "px)";
    } else if (s.mode === "ptr") {
      showPtr(dy / PTR, dy >= PTR);
    }
  }, { passive: true });
  function finish(e, cancel){
    var st = s; s = null; if (!st || !st.mode || st.mode === "none") return;
    var t = (e.changedTouches && e.changedTouches[0]) || { clientX: st.x, clientY: st.y };
    var dx = t.clientX - st.x, dy = t.clientY - st.y, dt = Math.max(1, Date.now() - st.t), w = root.clientWidth;
    if (st.mode === "back" || st.mode === "fwd") {
      var dir = st.mode === "back" ? 1 : -1, d = dx * dir;
      endDrag(!cancel && (d > w * RIF || (d > 40 && d / dt > 0.5)), dir, st.tgt);
    } else if (st.mode === "sheet") {
      var box = st.sheet, m = box.closest(".fm-modal"), chiudi = !cancel && (dy > 120 || (dy > 40 && dy / dt > 0.5));
      box.classList.remove("sw-sheet"); root.classList.add("sw-anim"); box.style.transform = "";
      setTimeout(function(){ root.classList.remove("sw-anim"); if (chiudi && m) m.hidden = true; }, chiudi ? 0 : 230);
    } else if (st.mode === "ptr") {
      if (!cancel && dy >= PTR) { showPtr(1, true); ptr.classList.add("go"); location.reload(); } else hidePtr();
    }
  }
  document.addEventListener("touchend", function(e){ finish(e, false); }, { passive: true });
  document.addEventListener("touchcancel", function(e){ finish(e, true); }, { passive: true });
})();
// 3.66.0: immagine del profilo, il modulo parte appena si sceglie la foto
document.querySelectorAll("form.avup input[type=file]").forEach(function(i){i.addEventListener("change",function(){if(i.files&&i.files.length)i.form.submit();});});
