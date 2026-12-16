"""Génération du rapport du jour : reports/AAAA-MM-JJ.md (lecture humaine) et .json (lecture par Claude)."""

from __future__ import annotations

import json
from pathlib import Path


def pc(x: float | None) -> str:
    """0.734 -> '73 %'."""
    return "–" if x is None else f"{round(x * 100)} %"


def co(x: float | None) -> str:
    """1.85 -> '1,85'."""
    return "–" if not x else f"{x:.2f}".replace(".", ",")


def _ligne_pari(i: int, p: dict, avec_ecart: bool = False) -> str:
    cote = co(p["cote"]) if p["cote"] else "n.d."
    extra = ""
    if avec_ecart:
        extra = f" | {pc(p['proba_cote'])} | **+{round(p['ecart'] * 100)} pts**"
    return f"| {i} | {p['heure']} | {p['competition']} | {p['match']} | {p['libelle']} | **{pc(p['proba'])}** | {cote}{extra} |"


def _combine(titre: str, c: dict | None, fourchette: str) -> list[str]:
    lignes = [f"### {titre}", ""]
    if not c:
        return lignes + [f"_Aucun combiné possible dans la fourchette {fourchette} avec les paris disponibles "
                         "(cotes manquantes ou trop peu de matchs jouables)._", ""]
    lignes += ["| Heure | Match | Pari | Proba | Cote |", "|---|---|---|---|---|"]
    for s in c["selections"]:
        lignes.append(f"| {s['heure']} | {s['match']} | {s['libelle']} | {pc(s['proba'])} | {co(s['cote'])} |")
    lignes += ["", f"**Cote totale : {co(c['cote_totale'])} — probabilité estimée : {pc(c['proba'])}** "
               f"(espérance {'+' if c['esperance'] >= 0 else ''}{round(c['esperance'] * 100)} %)", ""]
    return lignes


def _meilleurs(a: dict, n: int = 2) -> str:
    paris = [m for m in a["marches"] if m["etiquettes"]]
    paris.sort(key=lambda m: ("VALUE" not in m["etiquettes"], -m["proba"]))
    if not paris:
        return "–"
    return "<br>".join(f"{m['libelle'].replace(' (t. rég)', '')} ({pc(m['proba'])}"
                       f"{', ' + co(m['cote']) if m['cote'] else ''}) {'/'.join(e for e in m['etiquettes'] if e != 'SUSPECT')}"
                       for m in paris[:n])


def _fiche_match(a: dict) -> list[str]:
    L = [f"### {a['heure']} — {a['domicile']} - {a['exterieur']} ({a['competition']}"
         f"{', ' + a['tour'] if a['tour'] else ''})", ""]
    if a["etat"] != "a_venir":
        L.append(f"> **{a['etat_libelle']}** (statut API {a['statut_api']}"
                 f"{', score ' + a['score'] if a['score'] else ''}) — à ne pas jouer en pré-match.")
        L.append("")
    if a["a_eviter"]:
        L += [f"> 🚫 **À ÉVITER** : {', '.join(a['a_eviter'])}.", ""]
    st = a["stats"]
    def bloc(cote: str, nom: str) -> str:
        s = st[cote]
        f5 = a["forme_5"][cote]
        if not s:
            return f"- **{nom}** : pas de stats saison dans cette compétition" + (f" ; forme 5 derniers : {f5}" if f5 else "")
        rang = f"{s['rang']}e ({s['points']} pts), " if s["rang"] else ""
        return (f"- **{nom}** : {rang}{s['bilan']}, buts {s['buts']} en {s['matchs']} matchs ; "
                f"forme : {s['forme']}" + (f" (indice 5 derniers : {f5})" if f5 else ""))
    L += [bloc("dom", a["domicile"]), bloc("ext", a["exterieur"])]
    if a["h2h"]:
        L.append("- **H2H** : " + " · ".join(f"{h['date']} {h['dom']} {h['score']} {h['ext']}" for h in a["h2h"]))
    absd = ", ".join(f"{x['nom']} ({x['raison'] or x['type']})" for x in a["absents"]["dom"]) or "aucun signalé"
    abse = ", ".join(f"{x['nom']} ({x['raison'] or x['type']})" for x in a["absents"]["ext"]) or "aucun signalé"
    L.append(f"- **Absents** : {a['domicile']} : {absd} — {a['exterieur']} : {abse}")
    if a["compos"]:
        for c in a["compos"]:
            L.append(f"- **Compo {c['equipe']}** ({c['formation']}) : {', '.join(c['titulaires'])}")
    else:
        L.append("- **Compos** : pas encore officielles")
    if a["buts_attendus"]:
        ba = a["buts_attendus"]
        L.append(f"- **Buts attendus** : {a['domicile']} {co(ba['dom'])} – {co(ba['ext'])} {a['exterieur']}")
    if a["conseil_api"]:
        L.append(f"- **Conseil API** : {a['conseil_api']}")
    L.append(f"- **Sources** : {', '.join(a['sources']) or 'aucune'}"
             + (f" ; cotes : moyenne de {max(a['cotes_nb_bookmakers'].values())} bookmakers" if a["cotes_nb_bookmakers"] else " ; pas de cotes"))
    for n in a["notes"]:
        L.append(f"- _{n}_")
    L += ["", "| Pari (t. rég) | Notre proba | Cote moy. | Proba cote (sans marge) | Écart | Étiquette |",
          "|---|---|---|---|---|---|"]
    for m in a["marches"]:
        ecart = "–" if m["ecart"] is None else f"{round(m['ecart'] * 100):+d} pts".replace("+0 ", "0 ")
        etiq = " ".join(f"**{e}**" for e in m["etiquettes"]) or ""
        L.append(f"| {m['libelle'].replace(' (t. rég)', '')} | {pc(m['proba'])} | {co(m['cote'])} | "
                 f"{pc(m['proba_cote'])} | {ecart} | {etiq} |")
    L.append("")
    return L


def generer_markdown(r: dict, cfg: dict) -> str:
    s, cc = cfg["seuils"], cfg["combines"]
    passages = ", ".join(f"{p['mode']} à {p['heure'][11:16]} ({p['appels']} requêtes"
                         f"{', reste ' + str(p['restant_jour']) + ' aujourd’hui' if p['restant_jour'] is not None else ''})"
                         for p in r["passages"])
    L = [
        f"# Analyse des matchs du {r['date'][8:10]}/{r['date'][5:7]}/{r['date'][:4]}",
        "",
        f"Généré le {r['genere_le'][:10]} à {r['genere_le'][11:16]} (heure de Paris) — passages : {passages or 'aucun'}.",
        f"{r['nb_matchs']} matchs suivis, {r['nb_jouables']} jouables (à venir et non « à éviter »).",
        "",
        "> **Tous les paris sont en temps réglementaire (t. rég)** : 90 minutes + arrêts de jeu, "
        "sans prolongation ni tirs au but (important pour les coupes).",
        f"> SOLIDE = notre probabilité ≥ {pc(s['solide'])} ; VALUE = notre probabilité dépasse d'au moins "
        f"{round(s['value_ecart'] * 100)} points celle de la cote (marge retirée) ; SUSPECT = écart de plus de "
        f"{round(s['value_ecart_suspect'] * 100)} points avec le marché (données probablement incomplètes) : "
        "exclu des tops et des combinés. Ce sont des estimations, pas des certitudes.",
        "",
    ]
    if r["alertes"]:
        L += ["## ⚠️ Alertes", ""] + [f"- {x}" for x in r["alertes"]] + [""]
    L += ["## Top 10 paris solides du jour", ""]
    if r["top_solides"]:
        L += ["| # | Heure | Compétition | Match | Pari | Proba | Cote moy. |", "|---|---|---|---|---|---|---|"]
        L += [_ligne_pari(i, p) for i, p in enumerate(r["top_solides"], 1)]
    else:
        L.append("_Aucun pari SOLIDE aujourd'hui._")
    L += ["", "## Top value bets", ""]
    if r["top_value"]:
        L += ["| # | Heure | Compétition | Match | Pari | Notre proba | Cote moy. | Proba cote | Écart |",
              "|---|---|---|---|---|---|---|---|---|"]
        L += [_ligne_pari(i, p, True) for i, p in enumerate(r["top_value"], 1)]
    else:
        L.append("_Aucune value bet détectée (ou pas de cotes disponibles)._")
    L += ["", "## Combinés proposés", "",
          "_Un seul pari par match. Probabilité du combiné = produit des probabilités (matchs supposés indépendants)._", ""]
    sc, au = cc["securite"], cc["audacieux"]
    L += _combine(f"Combiné sécurité (cote visée {co(sc['cote_min'])} à {co(sc['cote_max'])})",
                  r["combines"]["securite"], f"{sc['cote_min']}-{sc['cote_max']}")
    L += _combine(f"Combiné audacieux (cote visée {co(au['cote_min'])} à {co(au['cote_max'])})",
                  r["combines"]["audacieux"], f"{au['cote_min']}-{au['cote_max']}")

    L += ["## Récapitulatif par heure", "",
          "| Heure | Compétition | Match | État | Favori | 1 / N / 2 | Cotes 1 / N / 2 | Meilleurs paris |",
          "|---|---|---|---|---|---|---|---|"]
    for a in r["matchs"]:
        p = {m["code"]: m for m in a["marches"]}
        probas = " / ".join(pc(p[k]["proba"]) if k in p else "–" for k in ("1", "N", "2"))
        cotes = " / ".join(co(p[k]["cote"]) if k in p else "–" for k in ("1", "N", "2"))
        fav = f"{a['favori']['equipe']} ({pc(a['favori']['proba'])})" if a["favori"] else "–"
        etat = a["etat_libelle"] if a["etat"] != "a_venir" else ("🚫 À éviter" if a["a_eviter"] else "À venir")
        L.append(f"| {a['heure']} | {a['competition']} | {a['domicile']} - {a['exterieur']} | {etat} | {fav} | "
                 f"{probas} | {cotes} | {_meilleurs(a) if a['jouable'] else '–'} |")
    L += ["", "## Détail par match", ""]
    for a in r["matchs"]:
        L += _fiche_match(a)
    L += ["---", "_Pariez de façon responsable : ne misez que ce que vous pouvez perdre. "
          "Joueurs Info Service : 09 74 75 13 13._", ""]
    return "\n".join(L)


def ecrire(r: dict, cfg: dict, dossier: Path) -> tuple[Path, Path]:
    dossier.mkdir(parents=True, exist_ok=True)
    md = dossier / f"{r['date']}.md"
    js = dossier / f"{r['date']}.json"
    md.write_text(generer_markdown(r, cfg), encoding="utf-8")
    js.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return md, js
