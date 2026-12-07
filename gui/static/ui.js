// 3.53.0: comportamenti delle pagine senza JavaScript dentro gli attributi (onclick, onsubmit, onerror…), che la Content
// Security Policy con nonce non lascia più eseguire. Un solo ascoltatore per evento sul documento, quindi vale anche per gli
// elementi aggiunti dopo (file manager, ricerca). Attributi:
//   data-confirm="testo"      modulo o pulsante: chiede conferma (vuoto = usa data-q)
//   data-autosubmit           select o input: invia il modulo appena cambia
//   data-show-checked="id"    casella: mostra l'elemento id solo se spuntata
//   data-show-if="id=valore"  select: mostra l'elemento id solo con quel valore
//   data-mark-own             campo: segna che l'ha scritto l'utente (non lo sovrascrivono i valori predefiniti)
//   data-type-switch          select del tipo di account: mostra suggerimenti e valori predefiniti del tipo scelto
//   data-fb="hide|invisible"  immagine che non si carica: nascosta (o invisibile, occupa lo spazio)
//   data-fb-html="<…>"        immagine che non si carica: sostituita da questo HTML (icona)
//   data-fb-src="url"         immagine che non si carica: riprova una volta con questo indirizzo
//   data-back                 collegamento: torna alla pagina di prima
(function () {
  "use strict";
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (f && f.hasAttribute && f.hasAttribute("data-confirm") && !confirm(f.dataset.confirm || f.dataset.q || "")) e.preventDefault();
  });
  document.addEventListener("click", function (e) {
    var t = e.target.closest ? e.target.closest("[data-confirm]:not(form), [data-back]") : null;
    if (!t) return;
    if (t.hasAttribute("data-back")) { e.preventDefault(); history.back(); return; }
    if (!confirm(t.dataset.confirm || t.dataset.q || "")) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
  document.addEventListener("change", function (e) {
    var el = e.target, d = el.dataset || {}, x;
    if (el.hasAttribute("data-autosubmit") && el.form) el.form.submit();
    if (d.showChecked && (x = document.getElementById(d.showChecked))) x.hidden = !el.checked;
    if (d.showIf) { var p = d.showIf.split("="); if ((x = document.getElementById(p[0]))) x.hidden = el.value !== p.slice(1).join("="); }
    if (el.hasAttribute("data-type-switch") && el.form) {
      var v = el.value, f = el.form;
      f.querySelectorAll("[data-hint]").forEach(function (h) { h.hidden = (h.dataset.hint !== v); });
      f.querySelectorAll("[data-types]").forEach(function (h) { h.hidden = h.dataset.types.split(" ").indexOf(v) < 0; });
      f.querySelectorAll("[data-preset]").forEach(function (h) { var p = JSON.parse(h.dataset.preset); if (!h.dataset.own) h.value = p[v] || ""; });
    }
  });
  document.addEventListener("input", function (e) {
    if (e.target.hasAttribute && e.target.hasAttribute("data-mark-own")) e.target.dataset.own = "1";
  });
  // gli errori di caricamento non risalgono il documento: si ascoltano nella fase di cattura
  document.addEventListener("error", function (e) {
    var el = e.target;
    if (!el || el.tagName !== "IMG" || !el.dataset) return;
    var d = el.dataset;
    if (d.fbSrc !== undefined && !d.fbTried) { d.fbTried = "1"; if (d.fbSrc) { el.src = d.fbSrc; return; } }
    if (d.fbHtml !== undefined) { el.outerHTML = d.fbHtml; return; }
    if (d.fb === "hide") el.style.display = "none";
    else if (d.fb === "invisible") el.style.visibility = "hidden";
  }, true);
})();
