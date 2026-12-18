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
// 3.65.0: su iPhone il menu scorre di lato: la scheda aperta resta in vista
(function(){ var a = document.querySelector("nav.tabs a.on");
  if (a && window.matchMedia("(max-width:700px)").matches) { var n = a.parentElement; n.scrollLeft = a.offsetLeft - (n.clientWidth - a.offsetWidth) / 2; } })();
