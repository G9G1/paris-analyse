"""Petit site local : site/index.html (dernier rapport) et site/AAAA-MM-JJ.html.

Une seule page HTML autonome (données intégrées, aucun fichier externe, aucune connexion
nécessaire) : on l'ouvre d'un double-clic. Onglets :
  🎯 Ce soir      : mise totale, gain possible, les 4 combinés en résumé
  🛡️ 🔁 🚀 🎰      : un onglet par combiné avec les paris exacts à saisir sur Betclic
  📋 Matchs       : tous les matchs du jour (division, favori, avertissements, meilleurs paris)
  📈 Bilan        : argent misé / récupéré, réussite par type de pari
"""

from __future__ import annotations

import json
from pathlib import Path

NOMS = [("securite", "🛡️", "Sécurité"), ("equilibre", "⚖️", "Équilibré"),
        ("audacieux", "🚀", "Audacieux"), ("gros_coup", "🎰", "Gros coup")]


def _selection(s: dict) -> dict:
    return {k: s.get(k) for k in ("match_id", "heure", "match", "competition", "libelle", "code", "marche_betclic", "choix_betclic",
                                   "proba", "cote", "etiquettes", "risque_surprise")}


def donnees_site(r: dict, cfg: dict, bilan: dict | None) -> dict:
    """Version allégée du rapport pour la page."""
    combis = {}
    for cle, icone, nom in NOMS:
        if cle not in r["combines"]:
            continue
        c = r["combines"][cle]
        if c:
            c = {**{k: v for k, v in c.items() if k != "selections"},
                 "selections": [_selection(s) for s in c["selections"]]}
        combis[cle] = {"icone": icone, "nom": nom, "combine": c}
    matchs = []
    for a in r["matchs"]:
        meilleurs = [m for m in a["marches"] if m["etiquettes"] and not m.get("bloque")
                     and set(m["etiquettes"]) != {"SUSPECT"}]
        meilleurs.sort(key=lambda m: ("VALUE" not in m["etiquettes"], -m["proba"]))
        matchs.append({
            "heure": a["heure"], "competition": a["competition"], "type": a["type"],
            "domicile": a["domicile"], "exterieur": a["exterieur"], "divisions": a.get("divisions") or {},
            "etat": a["etat"], "etat_libelle": a["etat_libelle"], "score": a["score"],
            "jouable": a["jouable"], "a_eviter": a["a_eviter"], "favori": a["favori"],
            "avertissements": a.get("avertissements") or [], "rotation": a.get("rotation") or {},
            "meilleurs": [{"libelle": m["libelle"], "proba": m["proba"], "cote": m["cote"],
                           "etiquettes": [e for e in m["etiquettes"] if e != "SUSPECT"]} for m in meilleurs[:3]],
        })
    b = None
    if bilan:
        b = {k: bilan.get(k) for k in ("jours", "total", "euros", "combines", "corrections")}
        b["marches"] = (bilan.get("categories") or {}).get("marche")
        b["types"] = (bilan.get("categories") or {}).get("type")
    return {
        "date": r["date"], "genere_le": r["genere_le"], "passages": r["passages"], "alertes": r["alertes"],
        "corrections": r.get("corrections") or [], "nb_matchs": r["nb_matchs"], "nb_jouables": r["nb_jouables"],
        "mise_par_combine": cfg["combines"].get("mise_par_combine", 5.0),
        "combines": combis, "top_solides": [_selection(s) for s in r["top_solides"]],
        "matchs": matchs, "bilan": b, "semaine": r.get("semaine"),
        "depot": (cfg.get("semaine") or {}).get("depot_github"),
        "branche": (cfg.get("semaine") or {}).get("branche", "main"),
    }


def generer_html(r: dict, cfg: dict, bilan: dict | None = None) -> str:
    js = json.dumps(donnees_site(r, cfg, bilan), ensure_ascii=False).replace("</", "<\\/")
    return (GABARIT.replace("__TITRE__", f"Paris du {r['date'][8:10]}/{r['date'][5:7]}")
            .replace("__DATE__", r["date"]).replace("__DONNEES__", js))


def ecrire_site(r: dict, cfg: dict, bilan: dict | None, dossier: Path, dernier: bool = True) -> Path:
    """site/AAAA-MM-JJ.html, et site/index.html si c'est le rapport le plus récent."""
    dossier.mkdir(parents=True, exist_ok=True)
    html = generer_html(r, cfg, bilan)
    page = dossier / f"{r['date']}.html"
    page.write_text(html, encoding="utf-8")
    index = dossier / "index.html"
    existant = None
    if index.exists():
        debut = index.read_text(encoding="utf-8")[:400]
        existant = debut.split('data-date="')[1][:10] if 'data-date="' in debut else None
    if dernier and (existant is None or existant <= r["date"]):
        index.write_text(html, encoding="utf-8")
    return page


GABARIT = r"""<!DOCTYPE html>
<html lang="fr" data-date="__DATE__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>__TITRE__</title>
<style>
:root{--fond:#f5f6f8;--carte:#fff;--texte:#1d2330;--doux:#667085;--bord:#e3e6ec;--vert:#12805c;--vert-f:#e6f4ee;
--rouge:#c0392b;--rouge-f:#fdecea;--orange:#b25e09;--orange-f:#fff4e5;--bleu:#2457c5;--bleu-f:#eaf0fd}
@media (prefers-color-scheme:dark){:root{--fond:#12151b;--carte:#1b1f27;--texte:#e8eaee;--doux:#9aa3b2;--bord:#2b313c;
--vert:#3ecf96;--vert-f:#16322a;--rouge:#ff7b6e;--rouge-f:#3a1f1d;--orange:#ffb35c;--orange-f:#3a2a16;--bleu:#7fa6ff;--bleu-f:#1d2a47}}
*{box-sizing:border-box}
body{margin:0;font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fond);color:var(--texte)}
header{padding:16px 16px 0;max-width:900px;margin:auto}
h1{font-size:20px;margin:0 0 2px}
.sous{color:var(--doux);font-size:13px}
nav{position:sticky;top:0;z-index:5;background:var(--fond);border-bottom:1px solid var(--bord);
display:flex;gap:4px;overflow-x:auto;padding:10px 16px 0;max-width:900px;margin:auto}
nav button{flex:none;border:0;background:none;color:var(--doux);font:inherit;font-weight:600;padding:8px 12px;
border-bottom:3px solid transparent;cursor:pointer;white-space:nowrap}
nav button.actif{color:var(--texte);border-bottom-color:var(--bleu)}
nav button.vide{opacity:.45}
main{max-width:900px;margin:auto;padding:16px}
section{display:none}section.actif{display:block}
.carte{background:var(--carte);border:1px solid var(--bord);border-radius:12px;padding:14px 16px;margin-bottom:12px}
.grand{font-size:30px;font-weight:700;line-height:1.1}
.chiffres{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.chiffres .carte{margin:0}
.etiq{color:var(--doux);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.combis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}
.combi{cursor:pointer;margin:0}.combi:hover{border-color:var(--bleu)}
.combi h3{margin:0 0 6px;font-size:16px}
.gain{color:var(--vert);font-weight:700}
.bouton{display:inline-block;margin-top:10px;padding:9px 14px;border-radius:10px;background:var(--orange-f);color:var(--orange);font-weight:700;text-decoration:none;border:1px solid var(--orange)}
.carte.oui{border-left:5px solid var(--vert)}.carte.non{border-left:5px solid var(--orange)}
.badge{display:inline-block;font-size:11px;font-weight:700;padding:2px 7px;border-radius:99px;margin:0 4px 2px 0}
.b-solide{background:var(--vert-f);color:var(--vert)}.b-value{background:var(--bleu-f);color:var(--bleu)}
.b-risque{background:var(--orange-f);color:var(--orange)}.b-off{background:var(--rouge-f);color:var(--rouge)}
.alerte{background:var(--orange-f);color:var(--orange);border-radius:10px;padding:10px 12px;margin-bottom:10px;font-size:14px}
.rouge{background:var(--rouge-f);color:var(--rouge)}
.sel{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--bord)}
.sel:first-of-type{border-top:0}
.sel input{width:22px;height:22px;margin-top:2px;flex:none;accent-color:var(--vert)}
.sel .pari{font-weight:700}
.sel .info{flex:1}
.sel .cote{font-weight:700;font-size:18px;text-align:right;white-space:nowrap}
.sel.fait{opacity:.5}.sel.passe .pari{text-decoration:line-through}
.doux{color:var(--doux);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:7px 6px;border-top:1px solid var(--bord);vertical-align:top}
th{color:var(--doux);font-weight:600;font-size:12px;border-top:0}
.match{padding:12px 0;border-top:1px solid var(--bord)}.match:first-child{border-top:0}
.match .t{font-weight:700}
.filtre{display:flex;gap:8px;align-items:center;margin-bottom:10px;font-size:14px}
.pied{color:var(--doux);font-size:12px;text-align:center;padding:20px}
</style>
</head>
<body>
<header>
  <h1 id="titre"></h1>
  <div class="sous" id="sous"></div>
</header>
<nav id="onglets"></nav>
<main id="contenu"></main>
<div class="pied">Estimations statistiques, pas des certitudes. Vérifie toujours la cote sur Betclic avant de valider.<br>
Joue de façon responsable : Joueurs Info Service 09 74 75 13 13.</div>
<script>
const D = __DONNEES__;
const pc = x => x == null ? "–" : (x < 0.1 ? (x * 100).toFixed(1).replace(".", ",") : Math.round(x * 100)) + " %";
const co = x => x ? x.toFixed(2).replace(".", ",") : "–";
const eur = x => (x == null ? 0 : x).toFixed(2).replace(".", ",") + " €";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const sansReg = s => esc(s).replace(" (t. rég)", ' <span class="doux">(t. rég)</span>');
const niv = d => !d ? "" : d.introuvable ? " (amateur ?)" : d.niveau ? ` (D${d.niveau})` : "";
const jj = D.date.slice(8, 10) + "/" + D.date.slice(5, 7) + "/" + D.date.slice(0, 4);

// Heure de Paris actuelle -> sélections déjà commencées
function minutesParis() {
  const p = new Intl.DateTimeFormat("fr-FR", {timeZone: "Europe/Paris", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit"}).formatToParts(new Date());
  const v = t => p.find(x => x.type === t).value;
  const jour = `${v("year")}-${v("month")}-${v("day")}`;
  if (jour > D.date) return 99999;
  if (jour < D.date) return -1;
  return +v("hour") * 60 + +v("minute");
}
const commence = h => minutesParis() >= +h.slice(0, 2) * 60 + +h.slice(3, 5);

// Cases "saisi sur Betclic" : mémorisées dans le navigateur si possible (certains navigateurs
// refusent localStorage pour un fichier ouvert en local : on garde alors l'état en mémoire).
const memoire = {};
const lire = k => { try { return localStorage.getItem(k); } catch (e) { return memoire[k]; } };
const ecrire = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { memoire[k] = v; } };
const coche = (cle) => lire("paris-" + D.date + "-" + cle) === "1";
function basculer(cle, el) {
  ecrire("paris-" + D.date + "-" + cle, coche(cle) ? "0" : "1");
  el.closest(".sel").classList.toggle("fait", coche(cle));
}

document.getElementById("titre").textContent = "⚽ Mes paris du " + jj;
document.getElementById("sous").textContent = `${D.nb_matchs} matchs suivis, ${D.nb_jouables} jouables — mis à jour le `
  + D.genere_le.slice(8, 10) + "/" + D.genere_le.slice(5, 7) + " à " + D.genere_le.slice(11, 16)
  + (D.passages.length ? " (passage " + D.passages.map(p => p.mode).join(", ") + ")" : "");

const onglets = [["ce-soir", "🎯 Ce soir"]];
for (const [cle, c] of Object.entries(D.combines)) onglets.push([cle, c.icone + " " + c.nom, !c.combine]);
onglets.push(["matchs", "📋 Matchs"], ["bilan", "📈 Bilan"]);

const nav = document.getElementById("onglets"), main = document.getElementById("contenu");
for (const [id, nom, vide] of onglets) {
  const b = document.createElement("button");
  b.textContent = nom; b.dataset.id = id; if (vide) b.classList.add("vide");
  b.onclick = () => montrer(id);
  nav.appendChild(b);
  const s = document.createElement("section"); s.id = "o-" + id; main.appendChild(s);
}
function montrer(id) {
  for (const b of nav.children) b.classList.toggle("actif", b.dataset.id === id);
  for (const s of main.children) s.classList.toggle("actif", s.id === "o-" + id);
  try { history.replaceState(null, "", "#" + id); } catch (e) { /* aperçu sans historique */ }
  window.scrollTo(0, 0);
}

// Bouton « Je n'ai pas joué cette semaine » : ouvre GitHub avec la note déjà remplie
// (history/pas-joue/<lundi>.txt) ; il reste à cliquer « Commit changes ».
function boutonPasJoue(S) {
  if (!S || !S.lundi) return "";
  const lu = S.lundi.slice(8, 10) + "/" + S.lundi.slice(5, 7);
  if (S.semaine_pas_jouee)
    return `<p class="doux">📝 Semaine du ${lu} notée « pas jouée » : elle ne compte pas dans ton budget.</p>`;
  if (!D.depot) return "";
  const f = encodeURIComponent(`history/pas-joue/${S.lundi}.txt`);
  const v = encodeURIComponent(`Pas joué la semaine du ${lu}.\n`);
  const m = encodeURIComponent(`Pas joué la semaine du ${lu}`);
  const url = `https://github.com/${D.depot}/new/${D.branche}?filename=${f}&value=${v}&message=${m}`;
  return `<p><a class="bouton" href="${url}" target="_blank" rel="noopener">🙅 Je n'ai pas joué cette semaine</a></p>
    <p class="doux">Ouvre GitHub avec la note déjà remplie : clique « Commit changes ». Au prochain passage, cette semaine
    ne compte plus (tu pourras rejouer cette semaine, et la semaine prochaine passera à 2 séances).</p>`;
}

// ---------- 🎯 Ce soir
(function () {
  let total = 0, gainMax = 0, nb = 0;
  for (const c of Object.values(D.combines)) if (c.combine) { nb++; total += c.combine.mise; gainMax += c.combine.gain_potentiel; }
  let h = "";
  for (const a of D.alertes) h += `<div class="alerte">⚠️ ${esc(a)}</div>`;
  const S = D.semaine;
  if (S) h += `<div class="carte ${S.jouer ? "oui" : "non"}"><div class="grand">${S.jouer ? "✅ Aujourd'hui, on joue" : "⏸️ Aujourd'hui, on ne joue pas"}</div>
    <p>${esc(S.raison)}</p><div class="doux">Budget de la semaine : ${S.seances_prevues} séance${S.seances_prevues > 1 ? "s" : ""} de ${eur(S.budget_seance)}, ${S.seances_jouees} déjà jouée${S.seances_jouees > 1 ? "s" : ""}.
    ${S.programme.length > 1 ? "Programme : " + S.programme.map(j => `${j.jour} ${j.nb_matchs} matchs`).join(" · ") : ""}</div>
    ${boutonPasJoue(S)}</div>`;
  for (const c of D.corrections) h += `<div class="alerte">📉 ${esc(c.valeur)} : ${pc(c.taux)} de réussite sur ${c.n} paris (prévu ${pc(c.attendu)}) — confiance baissée.</div>`;
  if (S && !S.jouer) { /* pas un jour de jeu : combinés donnés pour info seulement */ h += `<p class="doux">Les combinés ci-dessous sont donnés pour info : on garde l'argent pour un meilleur jour.</p>`; }
  if (!nb) {
    h += `<div class="carte"><div class="grand">0 € ce soir</div><p>Aucun combiné fiable aujourd'hui (matchs trop risqués ou trop peu de paris solides).
      <b>Le mieux est de garder tes ${eur(D.mise_par_combine * Object.keys(D.combines).length)} pour une autre séance.</b></p></div>`;
  } else {
    h += `<div class="chiffres">
      <div class="carte"><div class="etiq">À jouer</div><div class="grand">${eur(total)}</div><div class="doux">${nb} combiné${nb > 1 ? "s" : ""} × ${eur(D.mise_par_combine)}</div></div>
      <div class="carte"><div class="etiq">Gain maximum</div><div class="grand gain">${eur(gainMax)}</div><div class="doux">si les ${nb} combinés passent (très rare)</div></div>
    </div>`;
  }
  h += `<div class="combis">`;
  for (const [cle, x] of Object.entries(D.combines)) {
    const c = x.combine;
    if (!c) { h += `<div class="carte combi" onclick="montrer('${cle}')"><h3>${x.icone} ${x.nom}</h3><div class="doux">Pas de combiné fiable : mise gardée</div></div>`; continue; }
    const chance = `${pc(c.proba)} de chances`;
    h += `<div class="carte combi" onclick="montrer('${cle}')"><h3>${x.icone} ${x.nom}</h3>
      <div>${c.selections.length} matchs · cote ${co(c.cote_totale)}</div>
      <div>Mise <b>${eur(c.mise)}</b> → <span class="gain">${eur(c.gain_potentiel)}</span></div>
      <div class="doux">${chance}</div></div>`;
  }
  h += `</div>`;
  h += `<p class="doux">Clique sur un combiné pour voir les paris exacts. Tous les paris sont en <b>temps réglementaire</b> (90 min) :
    en coupe, un nul à la 90e est un NUL même si une équipe se qualifie ensuite.</p>`;
  document.getElementById("o-ce-soir").innerHTML = h;
})();

// ---------- Un onglet par combiné
for (const [cle, x] of Object.entries(D.combines)) {
  const c = x.combine, s = document.getElementById("o-" + cle);
  if (!c) { s.innerHTML = `<div class="carte"><h2>${x.icone} ${x.nom}</h2><p>Pas de combiné fiable aujourd'hui : garde ta mise de ${eur(D.mise_par_combine)}.</p></div>`; continue; }
  let h = `<div class="chiffres">
    <div class="carte"><div class="etiq">Mise</div><div class="grand">${eur(c.mise)}</div></div>
    <div class="carte"><div class="etiq">Gain si ça passe</div><div class="grand gain">${eur(c.gain_potentiel)}</div>
      <div class="doux">cote ${co(c.cote_totale)}</div></div>
    <div class="carte"><div class="etiq">Chance</div><div class="grand">${pc(c.proba)}</div>
      <div class="doux">estimation</div></div>
  </div>`;
  if (cle === "gros_coup")
    h += `<div class="alerte">🎰 Environ 1 chance sur ${Math.max(1, Math.round(1 / c.proba))} : un seul match raté et tout tombe. La plupart du temps, ces ${eur(c.mise)} sont perdus.</div>`;
  if (c.comparaison)
    h += `<div class="doux" style="margin-bottom:10px">À titre de comparaison, le même risque sur ${c.comparaison.nb_matchs} matchs : cote ~${co(c.comparaison.cote)}, seulement ${pc(c.comparaison.proba)} de chances.</div>`;
  h += `<div class="carte">`;
  for (const p of c.selections) {
    const k = cle + "-" + p.match_id + "-" + p.code, passe = commence(p.heure);
    h += `<label class="sel ${coche(k) ? "fait" : ""} ${passe ? "passe" : ""}">
      <input type="checkbox" ${coche(k) ? "checked" : ""} onchange="basculer('${k}', this)">
      <div class="info"><div class="doux">${p.heure} · ${esc(p.competition)}${passe ? ' · <span class="badge b-off">commencé</span>' : ""}</div>
        <div>${esc(p.match)}</div><div class="doux">${esc(p.marche_betclic || "")}</div><div class="pari">${esc(p.choix_betclic || sansReg(p.libelle))}</div>
        <div>${p.risque_surprise ? '<span class="badge b-risque">⚠️ risque surprise</span>' : ""}${(p.etiquettes || []).filter(e => e !== "SUSPECT").map(e => `<span class="badge b-${e.toLowerCase()}">${e}</span>`).join("")}<span class="doux">${pc(p.proba)}</span></div></div>
      <div class="cote">${co(p.cote)}</div></label>`;
  }
  h += `</div><p class="doux">Coche chaque pari une fois saisi sur Betclic (mémorisé dans ce navigateur). Les cotes sont des moyennes de
    bookmakers : si la cote Betclic est nettement plus basse, le pari perd de son intérêt.</p>`;
  s.innerHTML = h;
}

// ---------- 📋 Matchs
(function () {
  const s = document.getElementById("o-matchs");
  function rendu(tous) {
    let h = `<label class="filtre"><input type="checkbox" id="tous" ${tous ? "checked" : ""}> Afficher aussi les matchs commencés ou à éviter</label><div class="carte">`;
    for (const m of D.matchs) {
      if (!tous && (!m.jouable || commence(m.heure))) continue;
      const f = m.favori;
      h += `<div class="match"><div class="doux">${m.heure} · ${esc(m.competition)}
          ${m.etat !== "a_venir" ? `<span class="badge b-off">${esc(m.etat_libelle)}${m.score ? " " + m.score : ""}</span>` : ""}
          ${m.a_eviter.length ? `<span class="badge b-off">à éviter : ${esc(m.a_eviter.join(", "))}</span>` : ""}</div>
        <div class="t">${esc(m.domicile)}${niv(m.divisions.dom)} – ${esc(m.exterieur)}${niv(m.divisions.ext)}</div>
        ${f ? `<div class="doux">Favori : <b>${esc(f.equipe)}</b>${f.cote ? " à " + co(f.cote) : " (modèle)"}</div>` : ""}
        ${m.avertissements.map(a => `<div class="alerte" style="margin:6px 0">${esc(a)}</div>`).join("")}
        ${m.meilleurs.map(b => `<div>${sansReg(b.libelle)} — ${pc(b.proba)}${b.cote ? " · " + co(b.cote) : ""} ${b.etiquettes.map(e => `<span class="badge b-${e.toLowerCase()}">${e}</span>`).join("")}</div>`).join("")}
      </div>`;
    }
    s.innerHTML = h + "</div>";
    document.getElementById("tous").onchange = e => rendu(e.target.checked);
  }
  rendu(false);
})();

// ---------- 📈 Bilan
(function () {
  const s = document.getElementById("o-bilan"), b = D.bilan;
  if (!b || !b.total || !b.total.n) { s.innerHTML = `<div class="carte">Pas encore de résultats : le bilan se remplit chaque matin avec les matchs de la veille.</div>`; return; }
  const e = b.euros || {};
  let h = `<div class="chiffres">
    <div class="carte"><div class="etiq">Misé</div><div class="grand">${eur(e.mise)}</div><div class="doux">${e.seances || 0} séance(s)</div></div>
    <div class="carte"><div class="etiq">Récupéré</div><div class="grand">${eur(e.retour)}</div></div>
    <div class="carte"><div class="etiq">Bilan</div><div class="grand ${e.net >= 0 ? "gain" : ""}" ${e.net < 0 ? 'style="color:var(--rouge)"' : ""}>${e.net >= 0 ? "+" : ""}${eur(e.net)}</div></div>
  </div>`;
  const tableau = (titre, obj) => {
    if (!obj) return "";
    let t = `<div class="carte"><b>${titre}</b><table><tr><th></th><th>Joués</th><th>Réussite</th><th>Prévu</th></tr>`;
    for (const [k, v] of Object.entries(obj)) t += `<tr><td>${esc(k)}</td><td>${v.n}</td><td>${pc(v.taux)}</td><td>${pc(v.attendu)}</td></tr>`;
    return t + "</table></div>";
  };
  h += tableau("Combinés", b.combines) + tableau("Par type de pari", b.marches) + tableau("Coupe / championnat", b.types);
  h += `<p class="doux">Calculé avec les cotes moyennes du rapport et 5 € par combiné proposé. Détail complet : history/bilan.md.</p>`;
  s.innerHTML = h;
})();

montrer(location.hash.slice(1) && document.getElementById("o-" + location.hash.slice(1)) ? location.hash.slice(1) : "ce-soir");
</script>
</body>
</html>
"""
