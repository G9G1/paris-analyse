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
                                   "proba", "cote", "cote_source", "etiquettes", "risque_surprise")}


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
            "p1n2": [next((m["proba"] for m in a["marches"] if m["code"] == k), None) for k in ("1", "N", "2")],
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
        "cotes_betclic": r.get("cotes_betclic"),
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
<meta name="theme-color" content="#0b0f1a">
<title>__TITRE__</title>
<style>
/* Thème sombre « stade de nuit ». Couleurs des graphiques validées (daltonisme, contraste)
   sur la surface #141a29 : série = bleu #4f8af5 ; 2e série = vert #23a878 ;
   1/N/2 = bleu / gris neutre / orange #d9822a. Statuts : ok #3ecf96, alerte #ffb35c, perte #ff7b6e. */
:root{--fond:#0b0f1a;--surface:#141a29;--carte:rgba(20,26,41,.78);--bord:rgba(255,255,255,.08);--bord2:rgba(255,255,255,.16);
--texte:#eef1f7;--doux:#98a2b3;--s1:#4f8af5;--s2:#23a878;--s3:#d9822a;--neutre:#6b7385;
--ok:#3ecf96;--ok-f:rgba(62,207,150,.12);--warn:#ffb35c;--warn-f:rgba(255,179,92,.12);--ko:#ff7b6e;--ko-f:rgba(255,123,110,.12);
--bleu-f:rgba(79,138,245,.14);--grille:rgba(255,255,255,.07)}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--fond);color:var(--texte);min-height:100vh;overflow-x:hidden}
/* Fond animé : aurores qui dérivent + trame de terrain */
.aurore{position:fixed;inset:-20%;z-index:-2;pointer-events:none;filter:blur(60px);opacity:.55}
.aurore i{position:absolute;width:46vmax;height:46vmax;border-radius:50%;mix-blend-mode:screen;animation:derive 26s ease-in-out infinite alternate}
.aurore i:nth-child(1){background:radial-gradient(circle,#1d4ed8 0,transparent 65%);left:5%;top:0}
.aurore i:nth-child(2){background:radial-gradient(circle,#0f766e 0,transparent 65%);right:0;top:20%;animation-duration:32s;animation-delay:-8s}
.aurore i:nth-child(3){background:radial-gradient(circle,#7c3aed 0,transparent 65%);left:30%;bottom:-10%;animation-duration:38s;animation-delay:-16s;opacity:.7}
@keyframes derive{0%{transform:translate(0,0) scale(1)}50%{transform:translate(8vw,6vh) scale(1.15)}100%{transform:translate(-6vw,-4vh) scale(.95)}}
.trame{position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.35;
background-image:linear-gradient(var(--grille) 1px,transparent 1px),linear-gradient(90deg,var(--grille) 1px,transparent 1px);
background-size:48px 48px;mask-image:radial-gradient(ellipse at 50% 0,#000 0,transparent 75%)}
header{padding:22px 16px 6px;max-width:960px;margin:auto}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.02em;
background:linear-gradient(90deg,#fff,#a9c3ff 40%,#7ef0c2 70%,#fff);background-size:200% auto;-webkit-background-clip:text;background-clip:text;color:transparent;animation:brille 8s linear infinite}
@keyframes brille{to{background-position:200% center}}
.sous{color:var(--doux);font-size:13px}
.chrono{display:inline-flex;align-items:center;gap:8px;margin-top:10px;padding:6px 12px;border-radius:99px;background:var(--bleu-f);border:1px solid rgba(79,138,245,.35);font-size:13px;font-weight:600}
.chrono .pt{width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 0 rgba(62,207,150,.6);animation:pouls 1.8s infinite}
@keyframes pouls{70%{box-shadow:0 0 0 10px rgba(62,207,150,0)}100%{box-shadow:0 0 0 0 rgba(62,207,150,0)}}
nav{position:sticky;top:0;z-index:20;display:flex;gap:4px;overflow-x:auto;padding:10px 16px;max-width:960px;margin:auto;
background:linear-gradient(var(--fond) 70%,transparent);scrollbar-width:none}
nav::-webkit-scrollbar{display:none}
nav button{position:relative;flex:none;border:1px solid transparent;background:none;color:var(--doux);font:inherit;font-weight:600;padding:8px 14px;border-radius:99px;cursor:pointer;white-space:nowrap;transition:color .25s,background .25s,border-color .25s}
nav button:hover{color:var(--texte);background:rgba(255,255,255,.05)}
nav button.actif{color:#fff;background:linear-gradient(135deg,rgba(79,138,245,.35),rgba(35,168,120,.25));border-color:var(--bord2);box-shadow:0 4px 18px rgba(79,138,245,.25)}
nav button.vide{opacity:.45}
main{max-width:960px;margin:auto;padding:8px 16px 16px}
section{display:none}section.actif{display:block;animation:fondu .45s ease both}
@keyframes fondu{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.carte{position:relative;background:var(--carte);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid var(--bord);border-radius:18px;padding:16px 18px;margin-bottom:14px;transition:transform .25s,border-color .25s,box-shadow .25s}
.anim{opacity:0;transform:translateY(16px)}
.anim.vu{animation:entree .6s cubic-bezier(.2,.8,.2,1) forwards;animation-delay:var(--d,0s)}
@keyframes entree{to{opacity:1;transform:none}}
h2{font-size:17px;margin:0 0 10px}
.grand{font-size:34px;font-weight:800;line-height:1.05;letter-spacing:-.02em}
.chiffres{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:14px}
.chiffres .carte{margin:0}
.etiq{color:var(--doux);font-size:11px;text-transform:uppercase;letter-spacing:.08em;font-weight:700;margin-bottom:4px}
.gain{color:var(--ok)}
.doux{color:var(--doux);font-size:13px}
/* Héros « on joue » */
.heros{overflow:hidden;padding:22px}
.heros::before{content:"";position:absolute;inset:-2px;border-radius:20px;padding:2px;background:conic-gradient(from var(--angle,0deg),#4f8af5,#23a878,#7c3aed,#4f8af5);
-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;animation:tourne 6s linear infinite;opacity:.9}
.heros.non::before{background:conic-gradient(from var(--angle,0deg),#d9822a,#6b7385,#d9822a);opacity:.6}
@property --angle{syntax:"<angle>";initial-value:0deg;inherits:false}
@keyframes tourne{to{--angle:360deg}}
.heros .titre{font-size:28px;font-weight:800;letter-spacing:-.02em}
.heros p{margin:8px 0}
/* Cartes de combinés */
.combis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-bottom:14px}
.combi{cursor:pointer;margin:0;overflow:hidden}
.combi:hover{transform:translateY(-4px);border-color:var(--bord2);box-shadow:0 14px 40px rgba(0,0,0,.45),0 0 0 1px rgba(79,138,245,.25)}
.combi h3{margin:0 0 2px;font-size:16px}
.combi .ligne{display:flex;align-items:center;gap:12px}
.combi .gros{font-size:22px;font-weight:800}
.jauge{flex:none}
.jauge circle{fill:none;stroke-width:7}
.jauge .fond{stroke:rgba(255,255,255,.08)}
.jauge .val{stroke:var(--s1);stroke-linecap:round;transform:rotate(-90deg);transform-origin:50% 50%;transition:stroke-dashoffset 1.4s cubic-bezier(.2,.8,.2,1)}
.jauge text{fill:var(--texte);font-weight:800;font-size:15px;text-anchor:middle;dominant-baseline:central}
.bouton{display:inline-block;margin-top:10px;padding:9px 14px;border-radius:12px;background:var(--warn-f);color:var(--warn);font-weight:700;text-decoration:none;border:1px solid rgba(255,179,92,.4);transition:transform .2s}
.bouton:hover{transform:translateY(-2px)}
.badge{display:inline-block;font-size:11px;font-weight:700;padding:2px 8px;border-radius:99px;margin:0 4px 2px 0}
.b-solide{background:var(--ok-f);color:var(--ok)}.b-value{background:var(--bleu-f);color:#9dbcff}
.b-risque{background:var(--warn-f);color:var(--warn)}.b-off{background:var(--ko-f);color:var(--ko)}
.alerte{background:var(--warn-f);color:var(--warn);border:1px solid rgba(255,179,92,.25);border-radius:12px;padding:10px 12px;margin-bottom:12px;font-size:14px}
/* Sélections */
.sel{display:flex;gap:12px;align-items:flex-start;padding:14px 0;border-top:1px solid var(--bord);cursor:pointer}
.sel:first-of-type{border-top:0}
.sel input{width:22px;height:22px;margin-top:2px;flex:none;accent-color:var(--s2)}
.sel .pari{font-weight:800;font-size:16px}
.sel .info{flex:1;min-width:0}
.sel .cote{font-weight:800;font-size:20px;text-align:right;white-space:nowrap}
.sel.fait{opacity:.45}.sel.passe .pari{text-decoration:line-through}
.barre{height:6px;border-radius:99px;background:rgba(255,255,255,.07);margin-top:8px;overflow:hidden}
.barre i{display:block;height:100%;width:0;border-radius:99px;background:var(--s1);transition:width 1.2s cubic-bezier(.2,.8,.2,1)}
/* Graphiques */
.graph{width:100%;height:auto;display:block;overflow:visible}
.graph .axe{stroke:var(--grille);stroke-width:1}
.graph .lbl{fill:var(--doux);font-size:11px}
.graph .lblf{fill:var(--texte);font-size:12px;font-weight:700}
.graph .ligne{fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.trace{stroke-dasharray:var(--l);stroke-dashoffset:var(--l);animation:trace 1.6s cubic-bezier(.4,0,.2,1) forwards .2s}
@keyframes trace{to{stroke-dashoffset:0}}
.pop{transform-box:fill-box;transform-origin:center;transform:scale(0);animation:pop .45s cubic-bezier(.3,1.6,.5,1) forwards;animation-delay:var(--d,0s)}
@keyframes pop{to{transform:scale(1)}}
.monte{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:monte .9s cubic-bezier(.2,.8,.2,1) forwards;animation-delay:var(--d,0s)}
@keyframes monte{to{transform:scaleY(1)}}
.cible{cursor:default}
.deux{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-bottom:14px}
.deux .carte{margin:0}
.legende{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--doux);margin-bottom:10px}
.legende span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px;background:var(--c)}
.legende .trait::before{width:3px;height:12px;border-radius:1px}
/* 1 / N / 2 */
.p1n2{display:flex;gap:2px;height:22px;margin:8px 0 4px;border-radius:6px;overflow:hidden}
.p1n2 i{display:flex;align-items:center;justify-content:center;font-style:normal;font-size:11px;font-weight:700;color:#0b0f1a;width:0;transition:width 1.1s cubic-bezier(.2,.8,.2,1)}
.match{padding:14px 0;border-top:1px solid var(--bord)}.match:first-child{border-top:0}
.match .t{font-weight:800}
.filtre{display:flex;gap:8px;align-items:center;margin-bottom:10px;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 6px;border-top:1px solid var(--bord);vertical-align:top}
th{color:var(--doux);font-weight:600;font-size:12px;border-top:0}
details summary{cursor:pointer;color:var(--doux);font-size:13px;margin-top:8px}
#info{position:fixed;z-index:50;pointer-events:none;background:rgba(10,14,24,.95);border:1px solid var(--bord2);border-radius:10px;padding:8px 10px;font-size:13px;max-width:260px;opacity:0;transform:translateY(4px);transition:opacity .15s,transform .15s;box-shadow:0 10px 30px rgba(0,0,0,.5)}
#info.on{opacity:1;transform:none}
.confetti{position:fixed;width:8px;height:14px;border-radius:2px;z-index:60;pointer-events:none;animation:tombe 1.3s cubic-bezier(.2,.6,.4,1) forwards}
@keyframes tombe{to{transform:translate(var(--x),var(--y)) rotate(var(--r));opacity:0}}
.pied{color:var(--doux);font-size:12px;text-align:center;padding:24px}
@media (prefers-reduced-motion:reduce){*,*::before{animation:none!important;transition:none!important}.anim{opacity:1;transform:none}.trace{stroke-dashoffset:0}.pop,.monte{transform:none}}
</style>
</head>
<body>
<div class="aurore"><i></i><i></i><i></i></div><div class="trame"></div>
<header>
  <h1 id="titre"></h1>
  <div class="sous" id="sous"></div>
  <div id="chrono"></div>
</header>
<nav id="onglets"></nav>
<main id="contenu"></main>
<div id="info" role="tooltip"></div>
<script>
const D = __DONNEES__;
const pc = x => x == null ? "–" : (x < 0.1 ? (x * 100).toFixed(1).replace(".", ",") : Math.round(x * 100)) + " %";
const co = x => x ? x.toFixed(2).replace(".", ",") : "–";
const eur = x => (x == null ? 0 : x).toFixed(2).replace(".", ",") + " €";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const sansReg = s => esc(s).replace(" (t. rég)", ' <span class="doux">(t. rég)</span>');
const niv = d => !d ? "" : d.introuvable ? " (amateur ?)" : d.niveau ? ` (D${d.niveau})` : "";
const jj = D.date.slice(8, 10) + "/" + D.date.slice(5, 7) + "/" + D.date.slice(0, 4);
const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;
const minutes = h => +h.slice(0, 2) * 60 + +h.slice(3, 5);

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
const commence = h => minutesParis() >= minutes(h);

// Cases "saisi sur Betclic" : mémorisées dans le navigateur si possible.
const memoire = {};
const lire = k => { try { return localStorage.getItem(k); } catch (e) { return memoire[k]; } };
const ecrire = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { memoire[k] = v; } };
const coche = (cle) => lire("paris-" + D.date + "-" + cle) === "1";
function basculer(cle, el) {
  ecrire("paris-" + D.date + "-" + cle, coche(cle) ? "0" : "1");
  const sel = el.closest(".sel");
  sel.classList.toggle("fait", coche(cle));
  const bloc = sel.parentElement, cases = [...bloc.querySelectorAll("input")];
  if (coche(cle) && cases.every(c => c.checked)) feuDArtifice(el);
}
function feuDArtifice(el) {
  if (calme) return;
  const r = el.getBoundingClientRect(), couleurs = ["#4f8af5", "#23a878", "#3ecf96", "#ffb35c", "#a9c3ff"];
  for (let i = 0; i < 36; i++) {
    const c = document.createElement("i");
    c.className = "confetti";
    c.style.left = r.left + "px"; c.style.top = r.top + "px";
    c.style.background = couleurs[i % couleurs.length];
    c.style.setProperty("--x", (Math.random() * 360 - 180) + "px");
    c.style.setProperty("--y", (Math.random() * 260 - 200) + "px");
    c.style.setProperty("--r", (Math.random() * 720 - 360) + "deg");
    document.body.appendChild(c);
    setTimeout(() => c.remove(), 1400);
  }
}

// Compteurs animés (0 -> valeur)
function compteurs(racine) {
  racine.querySelectorAll("[data-compte]").forEach(el => {
    const fin = +el.dataset.compte, fmt = el.dataset.fmt || "eur";
    const f = v => fmt === "pc" ? pc(v) : fmt === "n" ? Math.round(v) : (fmt === "signe" && v >= 0 ? "+" : "") + eur(v);
    if (calme) { el.textContent = f(fin); return; }
    const t0 = performance.now(), duree = 1300;
    const pas = t => { const k = Math.min(1, (t - t0) / duree), e = 1 - Math.pow(1 - k, 3);
      el.textContent = f(fin * e); if (k < 1) requestAnimationFrame(pas); };
    requestAnimationFrame(pas);
  });
}
// Apparitions en cascade, jauges et barres qui se remplissent
function animer(racine) {
  const cartes = [...racine.querySelectorAll(".anim")];
  cartes.forEach((el, i) => {
    el.style.setProperty("--d", (i * 0.07) + "s"); el.classList.add("vu");
    // Une fois apparue, la carte reste visible pour de bon : sur téléphone, revenir sur un onglet
    // relançait l'animation sans la finir et laissait les cartes invisibles.
    el.addEventListener("animationend", () => el.classList.remove("anim", "vu"), {once: true});
  });
  setTimeout(() => cartes.forEach(el => el.classList.remove("anim", "vu")), 600 + cartes.length * 70);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    racine.querySelectorAll(".jauge .val").forEach(c => c.style.strokeDashoffset = c.dataset.fin);
    racine.querySelectorAll("[data-largeur]").forEach(b => b.style.width = b.dataset.largeur);
  }));
  compteurs(racine);
}
function jauge(p, taille = 78) {
  const r = 32, L = 2 * Math.PI * r;
  return `<svg class="jauge" width="${taille}" height="${taille}" viewBox="0 0 80 80" role="img" aria-label="${pc(p)} de chances">
    <circle class="fond" cx="40" cy="40" r="${r}"/>
    <circle class="val" cx="40" cy="40" r="${r}" stroke-dasharray="${L}" stroke-dashoffset="${L}" data-fin="${L * (1 - Math.max(0.02, p))}"/>
    <text x="40" y="40">${pc(p)}</text></svg>`;
}

// Infobulle commune (survol, et focus clavier)
const info = document.getElementById("info");
function placer(e) { const x = Math.min(innerWidth - 270, e.clientX + 14), y = e.clientY + 16; info.style.left = x + "px"; info.style.top = y + "px"; }
document.addEventListener("mouseover", e => { const t = e.target.closest("[data-tip]"); if (!t) return; info.innerHTML = t.dataset.tip; info.classList.add("on"); placer(e); });
document.addEventListener("mousemove", e => { if (info.classList.contains("on")) placer(e); });
document.addEventListener("mouseout", e => { if (e.target.closest("[data-tip]")) info.classList.remove("on"); });
document.addEventListener("focusin", e => { const t = e.target.closest("[data-tip]"); if (!t) return; const r = t.getBoundingClientRect();
  info.innerHTML = t.dataset.tip; info.classList.add("on"); placer({clientX: r.left, clientY: r.bottom}); });
document.addEventListener("focusout", () => info.classList.remove("on"));
const tip = s => esc(esc(s));  // dataset décode une fois : on échappe deux fois

document.getElementById("titre").innerHTML = `<span style="-webkit-text-fill-color:initial;color:initial">⚽</span> Mes paris du ${jj}`;
document.getElementById("sous").textContent = `${D.nb_matchs} matchs suivis, ${D.nb_jouables} jouables — mis à jour le `
  + D.genere_le.slice(8, 10) + "/" + D.genere_le.slice(5, 7) + " à " + D.genere_le.slice(11, 16)
  + (D.passages.length ? " (passage " + D.passages.map(p => p.mode).join(", ") + ")" : "")
  + (D.cotes_betclic ? ` · cotes Betclic pour ${D.cotes_betclic.avec} match${D.cotes_betclic.avec > 1 ? "s" : ""} sur ${D.cotes_betclic.total}` : "");

// Compte à rebours jusqu'à la prochaine heure limite (premier match d'un combiné)
function chrono() {
  const el = document.getElementById("chrono"), now = minutesParis();
  const limites = Object.values(D.combines).filter(x => x.combine)
    .map(x => ({nom: x.icone + " " + x.nom, h: x.combine.selections.map(s => s.heure).sort()[0]}))
    .filter(l => minutes(l.h) > now).sort((a, b) => minutes(a.h) - minutes(b.h));
  if (now < 0 || !limites.length || (D.semaine && !D.semaine.jouer)) { el.innerHTML = ""; return; }
  const l = limites[0], reste = minutes(l.h) - now;
  el.innerHTML = `<span class="chrono"><span class="pt"></span>${esc(l.nom)} à saisir avant ${l.h} — encore ${reste >= 60 ? Math.floor(reste / 60) + " h " : ""}${String(reste % 60).padStart(2, "0")} min</span>`;
}
chrono(); setInterval(chrono, 30000);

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
const vus = new Set();
function montrer(id) {
  for (const b of nav.children) b.classList.toggle("actif", b.dataset.id === id);
  for (const s of main.children) s.classList.toggle("actif", s.id === "o-" + id);
  try { history.replaceState(null, "", "#" + id); } catch (e) { /* aperçu sans historique */ }
  window.scrollTo(0, 0);
  if (!vus.has(id)) { vus.add(id); animer(document.getElementById("o-" + id)); }
}

// ---------- Graphiques SVG (un seul axe, traits fins, survol)
function timelineJour() {
  const lignes = Object.entries(D.combines).filter(([, x]) => x.combine);
  if (!lignes.length) return "";
  const toutes = lignes.flatMap(([, x]) => x.combine.selections.map(s => minutes(s.heure)));
  const debut = Math.floor(Math.min(...toutes) / 60) * 60 - 30, fin = Math.ceil(Math.max(...toutes) / 60) * 60 + 30;
  const W = 860, G = 130, H = 34 + lignes.length * 40, X = m => G + (m - debut) / (fin - debut) * (W - G - 20);
  let s = `<svg class="graph" viewBox="0 0 ${W} ${H}" role="img" aria-label="Heures des matchs de chaque combiné">`;
  for (let h = Math.ceil(debut / 60) * 60; h <= fin; h += 60)
    s += `<line class="axe" x1="${X(h)}" x2="${X(h)}" y1="14" y2="${H - 6}"/><text class="lbl" x="${X(h)}" y="10" text-anchor="middle">${h / 60} h</text>`;
  const now = minutesParis();
  if (now > debut && now < fin) s += `<line x1="${X(now)}" x2="${X(now)}" y1="14" y2="${H - 6}" stroke="var(--ok)" stroke-width="2"/><text class="lbl" x="${X(now) + 4}" y="${H - 8}" fill="var(--ok)">maintenant</text>`;
  lignes.forEach(([cle, x], i) => {
    const y = 36 + i * 40, sel = x.combine.selections, ms = sel.map(p => minutes(p.heure));
    s += `<text class="lblf" x="0" y="${y + 4}">${esc(x.icone + " " + x.nom)}</text>`;
    s += `<line x1="${X(Math.min(...ms))}" x2="${X(Math.max(...ms))}" y1="${y}" y2="${y}" stroke="var(--s1)" stroke-opacity=".35" stroke-width="2"/>`;
    sel.forEach((p, j) => {
      const prem = j === 0;
      s += `<g class="cible" tabindex="0" data-tip="<b>${tip(p.heure + " · " + p.match)}</b><br>${tip((p.marche_betclic || "") + " : " + (p.choix_betclic || p.libelle))} (${co(p.cote)})">
        <circle cx="${X(ms[j])}" cy="${y}" r="12" fill="transparent"/>
        <circle class="pop" style="--d:${0.3 + i * 0.12 + j * 0.06}s" cx="${X(ms[j])}" cy="${y}" r="${prem ? 7 : 5}" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/></g>`;
    });
    s += `<text class="lbl" x="${X(ms[0])}" y="${y - 11}" text-anchor="middle">avant ${sel[0].heure}</text>`;
  });
  return s + "</svg>";
}
function barresSemaine(S) {
  if (!S || !S.programme || S.programme.length < 2) return "";
  const P = S.programme, W = 860, H = 170, max = Math.max(1, ...P.map(j => j.nb_matchs)), bw = Math.min(70, (W - 20) / P.length - 24);
  let s = `<svg class="graph" viewBox="0 0 ${W} ${H}" role="img" aria-label="Matchs suivis par jour cette semaine"><line class="axe" x1="0" x2="${W}" y1="${H - 22}" y2="${H - 22}"/>`;
  P.forEach((j, i) => {
    const h = (H - 50) * j.nb_matchs / max, x = 10 + i * ((W - 20) / P.length), y = H - 22 - h;
    s += `<g class="cible" tabindex="0" data-tip="<b>${tip(j.jour)} ${j.date.slice(8, 10)}/${j.date.slice(5, 7)}</b><br>${j.nb_matchs} matchs suivis${j.competitions.length ? "<br>" + tip(j.competitions.slice(0, 4).join(", ")) : ""}">
      <rect x="${x}" y="${H - 22 - (H - 50)}" width="${bw}" height="${H - 50}" fill="transparent"/>
      <rect class="monte" style="--d:${i * 0.08}s" x="${x}" y="${y}" width="${bw}" height="${Math.max(2, h)}" rx="4" fill="var(--s1)" fill-opacity="${i === 0 ? 1 : 0.4}"/></g>
      <text class="lblf" x="${x + bw / 2}" y="${y - 6}" text-anchor="middle">${j.nb_matchs}</text>
      <text class="lbl" x="${x + bw / 2}" y="${H - 6}" text-anchor="middle">${i === 0 ? "auj." : esc(j.jour.slice(0, 3))}</text>`;
  });
  return s + "</svg>";
}
// Courbe simple (un axe) : valeurs y en fonction d'étapes x, avec aire, points et étiquette de fin
function courbe(points, {fmt, couleur = "var(--s1)", etiquettes, zero = false, aria}) {
  const W = 420, H = 190, g = 36, d = 14, h = 22, b = 26;
  const ys = points.map(p => p.y), lo = zero ? Math.min(0, ...ys) : 0, hi = Math.max(...ys, zero ? 0 : 0) || 1;
  const X = i => g + (points.length < 2 ? 0 : i / (points.length - 1)) * (W - g - d - 40), Y = v => h + (1 - (v - lo) / (hi - lo || 1)) * (H - h - b);
  const chemin = points.map((p, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(p.y).toFixed(1)).join(" ");
  const base = Y(zero ? 0 : lo);
  let s = `<svg class="graph" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">
    <defs><linearGradient id="g${courbe.n = (courbe.n || 0) + 1}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${couleur}" stop-opacity=".35"/><stop offset="1" stop-color="${couleur}" stop-opacity="0"/></linearGradient></defs>`;
  for (const v of [lo, (lo + hi) / 2, hi]) s += `<line class="axe" x1="${g}" x2="${W - d}" y1="${Y(v)}" y2="${Y(v)}"/><text class="lbl" x="${g - 6}" y="${Y(v) + 4}" text-anchor="end">${fmt(v, true)}</text>`;
  if (zero && lo < 0) s += `<line x1="${g}" x2="${W - d}" y1="${base}" y2="${base}" stroke="var(--doux)" stroke-width="1"/>`;
  s += `<path d="${chemin} L${X(points.length - 1)} ${base} L${X(0)} ${base} Z" fill="url(#g${courbe.n})" opacity="0"><animate attributeName="opacity" from="0" to="1" begin="0.6s" dur="0.8s" fill="freeze"/></path>`;
  s += `<path class="ligne trace" d="${chemin}" stroke="${couleur}" pathLength="1" style="--l:1"/>`;
  points.forEach((p, i) => {
    s += `<g class="cible" tabindex="0" data-tip="${p.tip}"><circle cx="${X(i)}" cy="${Y(p.y)}" r="13" fill="transparent"/>
      <circle class="pop" style="--d:${0.3 + i * 0.12}s" cx="${X(i)}" cy="${Y(p.y)}" r="4.5" fill="${couleur}" stroke="var(--surface)" stroke-width="2"/></g>`;
    if (etiquettes) s += `<text class="lbl" x="${X(i)}" y="${H - 8}" text-anchor="middle">${esc(etiquettes[i])}</text>`;
  });
  const n = points.length - 1;
  s += `<text class="lblf" x="${X(n) + 8}" y="${Y(points[n].y) + 4}">${fmt(points[n].y)}</text>`;
  return s + "</svg>";
}

// Bouton « Je n'ai pas joué cette semaine » : ouvre GitHub avec la note déjà remplie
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
  return `<a class="bouton" href="${url}" target="_blank" rel="noopener">🙅 Je n'ai pas joué cette semaine</a>
    <p class="doux">Ouvre GitHub avec la note déjà remplie : clique « Commit changes ». Cette semaine ne comptera plus
    (tu pourras rejouer, et la semaine prochaine passera à 2 séances).</p>`;
}

// ---------- 🎯 Ce soir
(function () {
  let total = 0, gainMax = 0, nb = 0;
  for (const c of Object.values(D.combines)) if (c.combine) { nb++; total += c.combine.mise; gainMax += c.combine.gain_potentiel; }
  let h = "";
  for (const a of D.alertes) h += `<div class="alerte anim">⚠️ ${esc(a)}</div>`;
  const S = D.semaine;
  if (S) h += `<div class="carte heros anim ${S.jouer ? "" : "non"}"><div class="titre">${S.jouer ? "✅ Aujourd'hui, on joue" : "⏸️ Aujourd'hui, on ne joue pas"}</div>
    <p>${esc(S.raison)}</p><div class="doux">Budget de la semaine : ${S.seances_prevues} séance${S.seances_prevues > 1 ? "s" : ""} de ${eur(S.budget_seance)}, ${S.seances_jouees} déjà jouée${S.seances_jouees > 1 ? "s" : ""}.</div>
    ${boutonPasJoue(S)}</div>`;
  for (const c of D.corrections) h += `<div class="alerte anim">📉 ${esc(c.valeur)} : ${pc(c.taux)} de réussite sur ${c.n} paris (prévu ${pc(c.attendu)}) — confiance baissée.</div>`;
  if (S && !S.jouer && nb) h += `<p class="doux anim">Les combinés ci-dessous sont donnés pour info : on garde l'argent pour un meilleur jour.</p>`;
  if (!nb) {
    h += `<div class="carte anim"><div class="grand">0 € ce soir</div><p>Aucun combiné fiable aujourd'hui (matchs trop risqués ou trop peu de paris solides).
      <b>Le mieux est de garder ta mise pour une autre séance.</b></p></div>`;
  } else {
    h += `<div class="chiffres">
      <div class="carte anim"><div class="etiq">À jouer</div><div class="grand" data-compte="${total}">${eur(total)}</div><div class="doux">${nb} combiné${nb > 1 ? "s" : ""} × ${eur(D.mise_par_combine)}</div></div>
      <div class="carte anim"><div class="etiq">Gain maximum</div><div class="grand gain" data-compte="${gainMax}">${eur(gainMax)}</div><div class="doux">si les ${nb} combinés passent (très rare)</div></div>
      <div class="carte anim"><div class="etiq">Matchs jouables</div><div class="grand" data-compte="${D.nb_jouables}" data-fmt="n">${D.nb_jouables}</div><div class="doux">sur ${D.nb_matchs} suivis</div></div>
    </div>`;
  }
  h += `<div class="combis">`;
  for (const [cle, x] of Object.entries(D.combines)) {
    const c = x.combine;
    if (!c) { h += `<div class="carte combi anim" onclick="montrer('${cle}')"><h3>${x.icone} ${x.nom}</h3><div class="doux">Pas de combiné fiable : mise gardée</div></div>`; continue; }
    h += `<div class="carte combi anim" onclick="montrer('${cle}')"><h3>${x.icone} ${x.nom}</h3>
      <div class="doux">${c.selections.length} matchs · cote ${co(c.cote_totale)} · avant ${c.selections.map(s => s.heure).sort()[0]}</div>
      <div class="ligne" style="margin-top:8px">${jauge(c.proba)}<div><div class="doux">${eur(c.mise)} →</div><div class="gros gain">${eur(c.gain_potentiel)}</div><div class="doux">si ça passe</div></div></div></div>`;
  }
  h += `</div>`;
  if (nb) h += `<div class="carte anim"><h2>🕒 Ta journée</h2><div class="doux" style="margin-bottom:6px">Chaque point = un match du combiné (survole pour le pari). Le gros point : l'heure limite pour saisir le combiné.</div>${timelineJour()}</div>`;
  const sem = barresSemaine(S);
  if (sem) h += `<div class="carte anim"><h2>📅 Programme de la semaine</h2><div class="doux" style="margin-bottom:6px">Matchs suivis par jour (aujourd'hui en plein).</div>${sem}
    <details><summary>Voir en tableau</summary><table><tr><th>Jour</th><th>Matchs</th><th>Grosses affiches</th></tr>${S.programme.map(j => `<tr><td>${esc(j.jour)} ${j.date.slice(8, 10)}/${j.date.slice(5, 7)}</td><td>${j.nb_matchs}</td><td>${esc(j.competitions.slice(0, 4).join(", ")) || "–"}</td></tr>`).join("")}</table></details></div>`;
  h += `<p class="doux">Clique sur un combiné pour voir les paris exacts. Tous les paris sont en <b>temps réglementaire</b> (90 min) :
    en coupe, un nul à la 90e est un NUL même si une équipe se qualifie ensuite.</p>`;
  document.getElementById("o-ce-soir").innerHTML = h;
})();

// ---------- Un onglet par combiné
for (const [cle, x] of Object.entries(D.combines)) {
  const c = x.combine, s = document.getElementById("o-" + cle);
  if (!c) { s.innerHTML = `<div class="carte anim"><h2>${x.icone} ${x.nom}</h2><p>Pas de combiné fiable aujourd'hui : garde ta mise de ${eur(D.mise_par_combine)}.</p></div>`; continue; }
  let h = `<div class="chiffres">
    <div class="carte anim"><div class="etiq">Mise</div><div class="grand" data-compte="${c.mise}">${eur(c.mise)}</div><div class="doux">avant ${c.selections.map(p => p.heure).sort()[0]}</div></div>
    <div class="carte anim"><div class="etiq">Gain si ça passe</div><div class="grand gain" data-compte="${c.gain_potentiel}">${eur(c.gain_potentiel)}</div><div class="doux">cote ${co(c.cote_totale)}</div></div>
    <div class="carte anim" style="display:flex;align-items:center;gap:14px">${jauge(c.proba, 86)}<div><div class="etiq">Chance</div><div class="doux">estimation : environ 1 fois sur ${Math.max(1, Math.round(1 / c.proba))}</div></div></div>
  </div>`;
  if (cle === "gros_coup")
    h += `<div class="alerte anim">🎰 Environ 1 chance sur ${Math.max(1, Math.round(1 / c.proba))} : un seul match raté et tout tombe. La plupart du temps, ces ${eur(c.mise)} sont perdus.</div>`;
  h += `<div class="carte anim"><h2>📝 À saisir sur Betclic</h2>`;
  for (const p of c.selections) {
    const k = cle + "-" + p.match_id + "-" + p.code, passe = commence(p.heure);
    h += `<label class="sel ${coche(k) ? "fait" : ""} ${passe ? "passe" : ""}">
      <input type="checkbox" ${coche(k) ? "checked" : ""} onchange="basculer('${k}', this)">
      <div class="info"><div class="doux">${p.heure} · ${esc(p.competition)}${passe ? ' · <span class="badge b-off">commencé</span>' : ""}</div>
        <div>${esc(p.match)}</div><div class="doux">${esc(p.marche_betclic || "")}</div><div class="pari">${p.choix_betclic ? esc(p.choix_betclic) : sansReg(p.libelle)}</div>
        <div>${p.risque_surprise ? '<span class="badge b-risque">⚠️ risque surprise</span>' : ""}${(p.etiquettes || []).filter(e => e !== "SUSPECT").map(e => `<span class="badge b-${e.toLowerCase()}">${e}</span>`).join("")}<span class="doux">${pc(p.proba)} de chances</span></div>
        <div class="barre"><i data-largeur="${Math.round(p.proba * 100)}%"></i></div></div>
      <div class="cote">${co(p.cote)}<div class="doux" style="font-size:11px;font-weight:600">${p.cote_source === "moyenne" ? "moyenne" : esc(p.cote_source || "")}</div></div></label>`;
  }
  h += `</div>`;
  // Deux courbes séparées (pas de double axe) : la chance baisse, le gain monte, match après match
  let pr = 1, ct = 1;
  const ptsP = [{y: 1, tip: "Avant le premier match : 100 %"}], ptsG = [{y: c.mise, tip: "Mise : " + eur(c.mise)}], et = ["départ"];
  c.selections.forEach((p, i) => {
    pr *= p.proba; ct *= p.cote; et.push(String(i + 1));
    ptsP.push({y: pr, tip: `<b>Après ${i + 1} match${i ? "s" : ""}</b><br>${tip(p.match)}<br>chance restante : ${pc(pr)}`});
    ptsG.push({y: c.mise * ct, tip: `<b>Après ${i + 1} match${i ? "s" : ""}</b><br>${tip(p.match)}<br>gain : ${eur(c.mise * ct)}`});
  });
  h += `<div class="deux">
    <div class="carte anim"><h2>📉 La chance, match après match</h2>${courbe(ptsP, {fmt: (v, a) => a ? Math.round(v * 100) + " %" : pc(v), etiquettes: et, aria: "Probabilité cumulée du combiné"})}</div>
    <div class="carte anim"><h2>📈 Le gain, match après match</h2>${courbe(ptsG, {fmt: (v, a) => a ? Math.round(v) + " €" : eur(v), couleur: "var(--s2)", etiquettes: et, aria: "Gain potentiel cumulé du combiné"})}</div>
  </div>`;
  if (c.comparaison)
    h += `<div class="doux anim" style="margin-bottom:10px">À titre de comparaison, le même risque sur ${c.comparaison.nb_matchs} matchs : cote ~${co(c.comparaison.cote)}, seulement ${pc(c.comparaison.proba)} de chances.</div>`;
  h += `<p class="doux">Coche chaque pari une fois saisi sur Betclic (mémorisé dans ce navigateur). Les cotes sont des moyennes de
    bookmakers : si la cote Betclic est nettement plus basse, le pari perd de son intérêt.</p>`;
  s.innerHTML = h;
}

// ---------- 📋 Matchs
(function () {
  const s = document.getElementById("o-matchs");
  function rendu(tous) {
    let h = `<label class="filtre"><input type="checkbox" id="tous" ${tous ? "checked" : ""}> Afficher aussi les matchs commencés ou à éviter</label>
      <div class="legende"><span style="--c:var(--s1)">Victoire domicile</span><span style="--c:var(--neutre)">Nul</span><span style="--c:var(--s3)">Victoire extérieur</span></div><div class="carte">`;
    for (const m of D.matchs) {
      if (!tous && (!m.jouable || commence(m.heure))) continue;
      const f = m.favori, p = m.p1n2 || [];
      let barre = "";
      if (p.every(v => v != null)) {
        const t = p[0] + p[1] + p[2], seg = [[p[0], "var(--s1)", m.domicile], [p[1], "var(--neutre)", "Nul"], [p[2], "var(--s3)", m.exterieur]];
        barre = `<div class="p1n2" role="img" aria-label="1 ${pc(p[0])}, N ${pc(p[1])}, 2 ${pc(p[2])}">${seg.map(([v, c, n]) =>
          `<i tabindex="0" style="background:${c}" data-largeur="${(v / t * 100).toFixed(1)}%" data-tip="${tip(n)} : ${pc(v)}">${v / t >= 0.14 ? pc(v) : ""}</i>`).join("")}</div>`;
      }
      h += `<div class="match"><div class="doux">${m.heure} · ${esc(m.competition)}
          ${m.etat !== "a_venir" ? `<span class="badge b-off">${esc(m.etat_libelle)}${m.score ? " " + m.score : ""}</span>` : ""}
          ${m.a_eviter.length ? `<span class="badge b-off">à éviter : ${esc(m.a_eviter.join(", "))}</span>` : ""}</div>
        <div class="t">${esc(m.domicile)}${niv(m.divisions.dom)} – ${esc(m.exterieur)}${niv(m.divisions.ext)}</div>
        ${barre}
        ${f ? `<div class="doux">Favori : <b>${esc(f.equipe)}</b>${f.cote ? " à " + co(f.cote) : " (modèle)"}</div>` : ""}
        ${m.avertissements.map(a => `<div class="alerte" style="margin:6px 0">${esc(a)}</div>`).join("")}
        ${m.meilleurs.map(b => `<div>${sansReg(b.libelle)} — ${pc(b.proba)}${b.cote ? " · " + co(b.cote) : ""} ${b.etiquettes.map(e => `<span class="badge b-${e.toLowerCase()}">${e}</span>`).join("")}</div>`).join("")}
      </div>`;
    }
    s.innerHTML = h + "</div>";
    document.getElementById("tous").onchange = e => { rendu(e.target.checked); animer(s); };
  }
  rendu(false);
})();

// ---------- 📈 Bilan
(function () {
  const s = document.getElementById("o-bilan"), b = D.bilan;
  if (!b || !b.total || !b.total.n) { s.innerHTML = `<div class="carte anim">Pas encore de résultats : le bilan se remplit chaque matin avec les matchs de la veille.</div>`; return; }
  const e = b.euros || {};
  let h = `<div class="chiffres">
    <div class="carte anim"><div class="etiq">Misé</div><div class="grand" data-compte="${e.mise || 0}">${eur(e.mise)}</div><div class="doux">${e.seances || 0} séance(s)</div></div>
    <div class="carte anim"><div class="etiq">Récupéré</div><div class="grand" data-compte="${e.retour || 0}">${eur(e.retour)}</div></div>
    <div class="carte anim"><div class="etiq">Bilan</div><div class="grand" style="color:${e.net >= 0 ? "var(--ok)" : "var(--ko)"}" data-compte="${e.net || 0}" data-fmt="signe">${e.net >= 0 ? "▲ +" : "▼ "}${eur(e.net)}</div><div class="doux">${e.net >= 0 ? "en gain" : "en perte"}</div></div>
  </div>`;
  const ev = e.evolution || [];
  if (ev.length >= 2) {
    const pts = [{y: 0, tip: "Départ : 0 €"}].concat(ev.map(x => ({y: x.cumul,
      tip: `<b>${x.date.slice(8, 10)}/${x.date.slice(5, 7)}</b><br>misé ${eur(x.mise)}, récupéré ${eur(x.retour)}<br>cumul : ${x.cumul >= 0 ? "+" : ""}${eur(x.cumul)}`})));
    h += `<div class="carte anim"><h2>💶 Ma cagnotte, séance après séance</h2>${courbe(pts, {fmt: (v, a) => (v >= 0 ? "+" : "") + (a ? Math.round(v) + " €" : eur(v)), zero: true,
      etiquettes: ["0"].concat(ev.map(x => x.date.slice(8, 10) + "/" + x.date.slice(5, 7))), aria: "Bilan cumulé en euros par séance"})}
      <details><summary>Voir en tableau</summary><table><tr><th>Séance</th><th>Misé</th><th>Récupéré</th><th>Cumul</th></tr>${ev.map(x => `<tr><td>${x.date}</td><td>${eur(x.mise)}</td><td>${eur(x.retour)}</td><td>${eur(x.cumul)}</td></tr>`).join("")}</table></details></div>`;
  }
  // Réussite (barre) contre prévu (trait), par type de pari
  const barres = (titre, obj) => {
    if (!obj) return "";
    const L = Object.entries(obj).filter(([, v]) => v.n);
    if (!L.length) return "";
    let t = `<div class="carte anim"><h2>${titre}</h2><div class="legende"><span style="--c:var(--s1)">Réussite réelle</span><span class="trait" style="--c:var(--texte)">Prévu</span></div>`;
    for (const [k, v] of L) t += `<div style="margin:10px 0" tabindex="0" data-tip="<b>${tip(k)}</b><br>${v.n} paris · réussite ${pc(v.taux)} · prévu ${pc(v.attendu)}">
      <div style="display:flex;justify-content:space-between;font-size:13px"><span>${esc(k)}</span><span class="doux">${pc(v.taux)} · ${v.n} paris</span></div>
      <div class="barre" style="position:relative;height:10px;overflow:visible"><i data-largeur="${Math.round((v.taux || 0) * 100)}%"></i>
      <b style="position:absolute;top:-3px;left:calc(${Math.round((v.attendu || 0) * 100)}% - 1px);width:2px;height:16px;background:var(--texte);border-radius:1px"></b></div></div>`;
    return t + `<details><summary>Voir en tableau</summary><table><tr><th></th><th>Joués</th><th>Réussite</th><th>Prévu</th></tr>${L.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.n}</td><td>${pc(v.taux)}</td><td>${pc(v.attendu)}</td></tr>`).join("")}</table></details></div>`;
  };
  h += barres("🎯 Combinés", b.combines) + barres("🧩 Par type de pari", b.marches) + barres("🏆 Coupe / championnat", b.types);
  h += `<p class="doux">Calculé avec les cotes moyennes du rapport et 5 € par combiné proposé. Détail complet : history/bilan.md.</p>`;
  s.innerHTML = h;
})();

const depuisAdresse = () => montrer(location.hash.slice(1) && document.getElementById("o-" + location.hash.slice(1)) ? location.hash.slice(1) : "ce-soir");
addEventListener("hashchange", depuisAdresse);
depuisAdresse();
</script>
</body>
</html>
"""
