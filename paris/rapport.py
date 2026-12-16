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


def pc1(x: float | None) -> str:
    """Pourcentage avec une décimale pour les petites probabilités (0.0123 -> '1,2 %')."""
    if x is None:
        return "–"
    return f"{x * 100:.1f} %".replace(".", ",") if x < 0.1 else pc(x)


def _esp(x: float) -> str:
    return f"{'+' if x >= 0 else ''}{round(x * 100)} %"


def _lignes_selections(c: dict) -> list[str]:
    """Les paris exactement comme on les clique sur Betclic : marché puis choix."""
    L = ["| Heure | Match | Marché sur Betclic | Choix à cliquer | Cote | Chance |", "|---|---|---|---|---|---|"]
    for s in c["selections"]:
        alerte = " ⚠️ risque surprise" if s.get("risque_surprise") else ""
        marche = s.get("marche_betclic") or s["libelle"]
        choix = s.get("choix_betclic") or ""
        L.append(f"| {s['heure']} | {s['match']} | {marche} | **{choix}**{alerte} | {co(s['cote'])} | {pc(s['proba'])} |")
    return L


def _combine(titre: str, c: dict | None, fourchette: str) -> list[str]:
    lignes = [f"### {titre}", ""]
    if not c:
        return lignes + [f"_Aucun combiné possible dans la fourchette {fourchette} avec les paris disponibles "
                         "(cotes manquantes ou trop peu de matchs jouables)._", ""]
    lignes += _lignes_selections(c)
    lignes += ["", f"**{len(c['selections'])} matchs — cote totale : {co(c['cote_totale'])} — probabilité réelle "
               f"estimée : {pc1(c['proba'])}** (espérance {_esp(c['esperance'])})"]
    if c.get("mise"):
        lignes.append(f"Mise {eur(c['mise'])} → **{eur(c['gain_potentiel'])}** si ça passe.")
    comp = c.get("comparaison")
    if comp:
        lignes.append(f"> Comparaison : le même niveau de risque par match sur **{comp['nb_matchs']} matchs** donnerait "
                      f"une cote d'environ {co(comp['cote'])} mais seulement **{pc1(comp['proba'])}** de chances de passer.")
    return lignes + [""]


NOMS = {"securite": "Sécurité", "equilibre": "Équilibré", "audacieux": "Audacieux", "gros_coup": "🎰 Gros coup"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _semaine(s: dict | None) -> list[str]:
    """Faut-il jouer aujourd'hui ? (budget de la semaine et programme des jours suivants)."""
    if not s:
        return []
    if s["jouer"]:
        L = [f"## ✅ Aujourd'hui, on joue ({eur(s['budget_seance'])})", "", s["raison"], ""]
    else:
        L = ["## ⏸️ Aujourd'hui, on ne joue pas", "", s["raison"], ""]
    L.append(f"Budget de la semaine : {s['seances_prevues']} séance(s) de {eur(s['budget_seance'])}, "
             f"{s['seances_jouees']} déjà jouée(s).")
    if s.get("programme"):
        L += ["", "| Jour | Matchs suivis | Grosses affiches |", "|---|---|---|"]
        for j in s["programme"]:
            L.append(f"| {j['jour'].capitalize()} {j['date'][8:10]}/{j['date'][5:7]} | {j['nb_matchs']} | "
                     f"{', '.join(j['competitions'][:4]) or '–'} |")
    return L + [""]


def eur(x: float) -> str:
    """12.5 -> '12,50 €'."""
    return f"{x:.2f} €".replace(".", ",")


def _tes_mises(r: dict, cc: dict) -> list[str]:
    """Résumé de la séance : 4 combinés × mise habituelle."""
    mise = cc.get("mise_par_combine", 5.0)
    L = [f"## 💶 Tes mises ({eur(mise)} par combiné)", "",
         "| Combiné | Matchs | Mise | Cote | Gain si ça passe | Chance de passer | Espérance |",
         "|---|---|---|---|---|---|---|"]
    total = esp = 0.0
    nb = 0
    for cle, nom in NOMS.items():
        if cle not in r["combines"]:
            continue
        c = r["combines"][cle]
        if not c:
            L.append(f"| {nom} | – | 0 € | – | – | – | _pas de combiné fiable : mise gardée_ |")
            continue
        nb += 1
        total += c["mise"]
        esp += c["esperance_euros"]
        cote, chance = co(c["cote_totale"]), pc1(c["proba"])
        L.append(f"| {nom} | {len(c['selections'])} | {eur(c['mise'])} | {cote} | {eur(c['gain_potentiel'])} | "
                 f"{chance} | {'+' if c['esperance_euros'] >= 0 else ''}{eur(c['esperance_euros'])} |")
    if nb:
        L += ["", f"**Total joué : {eur(total)}** ({nb} combiné{'s' if nb > 1 else ''}). Espérance estimée : "
              f"{'+' if esp >= 0 else ''}{eur(esp)} (moyenne sur beaucoup de séances, pas une promesse ; "
              "les cotes Betclic sont souvent un peu plus basses que la moyenne)."]
    else:
        prevu = mise * sum(1 for k in NOMS if k in r["combines"])
        L += ["", f"**Aucun combiné fiable aujourd'hui : le mieux est de garder tes {eur(prevu)} pour une autre séance.**"]
    return L + [""]


def _division_txt(d: dict | None) -> str:
    if not d:
        return "division n.d."
    if d.get("introuvable"):
        return "division introuvable (amateur ?)"
    return f"{d.get('ligue')}, D{d['niveau']}" if d.get("niveau") else str(d.get("ligue"))


def _niv(d: dict | None) -> str:
    if not d:
        return ""
    if d.get("introuvable"):
        return " (amateur ?)"
    return f" (D{d['niveau']})" if d.get("niveau") else ""


def _meilleurs(a: dict, n: int = 2) -> str:
    paris = [m for m in a["marches"] if m["etiquettes"] and not m.get("bloque")
             and set(m["etiquettes"]) != {"SUSPECT"}]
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
    for av in a.get("avertissements") or []:
        L += [f"> {av if av.startswith('⚠️') else '⚠️ ' + av}", ""]
    if a["type"] == "coupe":
        L += ["> 🏆 Coupe, pari **t. rég** : un nul à la 90e est un **NUL**, même si une équipe se qualifie "
              "ensuite en prolongation ou aux tirs au but.", ""]
    st = a["stats"]
    divs = a.get("divisions") or {}
    def bloc(cote: str, nom: str) -> str:
        s = st[cote]
        f5 = a["forme_5"][cote]
        tete = f"- **{nom}** [{_division_txt(divs.get(cote))}]"
        if not s:
            return f"{tete} : pas de stats saison dans cette compétition" + (f" ; forme 5 derniers : {f5}" if f5 else "")
        rang = f"{s['rang']}e ({s['points']} pts), " if s["rang"] else ""
        return (f"{tete} : {rang}{s['bilan']}, buts {s['buts']} en {s['matchs']} matchs ; "
                f"forme : {s['forme']}" + (f" (indice 5 derniers : {f5})" if f5 else ""))
    L += [bloc("dom", a["domicile"]), bloc("ext", a["exterieur"])]
    fav = a.get("favori")
    if fav:
        txt = f"- **Favori** (cote la plus basse) : {fav['equipe']}"
        if fav.get("cote"):
            txt += f" à {co(fav['cote'])}"
        if fav.get("source") != "cote":
            txt += " — pas de cote, favori selon notre modèle"
        L.append(txt)
    if a["h2h"]:
        L.append("- **H2H** : " + " · ".join(f"{h['date']} {h['dom']} {h['score']} {h['ext']}" for h in a["h2h"]))
    absd = ", ".join(f"{x['nom']} ({x['raison'] or x['type']})" for x in a["absents"]["dom"]) or "aucun signalé"
    abse = ", ".join(f"{x['nom']} ({x['raison'] or x['type']})" for x in a["absents"]["ext"]) or "aucun signalé"
    L.append(f"- **Absents** : {a['domicile']} : {absd} — {a['exterieur']} : {abse}")
    if a["compos"]:
        rot = {a["domicile"]: (a.get("rotation") or {}).get("dom"), a["exterieur"]: (a.get("rotation") or {}).get("ext")}
        for c in a["compos"]:
            r = rot.get(c["equipe"])
            r_txt = (f" — **rotation : {r['remplacants']} remplaçant(s) aligné(s)** par rapport au onze habituel "
                     f"({r['matchs_reference']} match(s) de référence)") if r else ""
            L.append(f"- **Compo {c['equipe']}** ({c['formation']}) : {', '.join(c['titulaires'])}{r_txt}")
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
    raisons: list[str] = []
    for m in a["marches"]:
        ecart = "–" if m["ecart"] is None else f"{round(m['ecart'] * 100):+d} pts".replace("+0 ", "0 ")
        etiq = " ".join(f"**{e}**" for e in m["etiquettes"]) or ""
        if m.get("bloque"):
            etiq = (etiq + " 🔒").strip()
            if m["bloque"] not in raisons:
                raisons.append(m["bloque"])
        if m.get("confiance"):
            etiq += f" (confiance ×{co(m['confiance'])})"
        proba = pc(m["proba"]) + (f" (prudente : {pc(m['proba_prudente'])})" if "proba_prudente" in m else "")
        L.append(f"| {m['libelle'].replace(' (t. rég)', '')} | {proba} | {co(m['cote'])} | "
                 f"{pc(m['proba_cote'])} | {ecart} | {etiq} |")
    L.append("")
    if any("proba_prudente" in m for m in a["marches"]):
        L += ["_Proba « prudente » : celle d'avant le malus du favori. Le malus est une prudence, pas une "
              "information : le nul et l'outsider ne sont jugés (écart, tops, combinés) qu'avec cette proba._", ""]
    L += [f"🔒 _{r}._" for r in raisons]
    if raisons:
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
        (f"Cotes Betclic (via API-Football) pour {r['cotes_betclic']['avec']} match(s) sur {r['cotes_betclic']['total']} avec cotes ; "
         "les autres sont des moyennes de bookmakers." if r.get("cotes_betclic") else ""),
        "",
        "> **Tous les paris sont en temps réglementaire (t. rég)** : 90 minutes + arrêts de jeu, "
        "sans prolongation ni tirs au but (important pour les coupes).",
        f"> SOLIDE = notre probabilité ≥ {pc(s['solide'])} ; VALUE = notre probabilité dépasse d'au moins "
        f"{round(s['value_ecart'] * 100)} points celle de la cote (marge retirée) ; SUSPECT = écart de plus de "
        f"{round(s['value_ecart_suspect'] * 100)} points avec le marché (données probablement incomplètes) : "
        "exclu des tops et des combinés. Ce sont des estimations, pas des certitudes.",
        "> **Coupes** : un match nul à la 90e est un **NUL** pour Betclic, même si une équipe se qualifie ensuite "
        "en prolongation ou aux tirs au but. Le favori est toujours l'équipe à la **cote la plus basse**.",
        "",
    ]
    L += _semaine(r.get("semaine"))
    if r.get("corrections"):
        L += ["## ⚠️ Catégories qui réussissent moins que prévu (confiance baissée)", ""]
        for c in r["corrections"]:
            L.append(f"- **{c['valeur']}** : {pc(c['taux'])} de réussite sur {c['n']} paris, prévu {pc(c['attendu'])} "
                     f"→ probabilités multipliées par {co(c['facteur'])}")
        L += ["", "_Détail dans history/bilan.md._", ""]
    if r.get("bilan_resume"):
        L += [f"Bilan des paris conseillés depuis le début : {r['bilan_resume']} — voir history/bilan.md.", ""]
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
    L += [""] + _tes_mises(r, cc)
    L += ["## Combinés proposés", "",
          f"_Au plus {cc['securite']['max_selections']} matchs par combiné, un seul pari par match, et un même match "
          f"dans {cc.get('max_combines_par_match', 2)} combinés au maximum (une seule surprise ne fait pas tout tomber). "
          "Pas de match à risque surprise dans le combiné sécurité. Probabilité d'un combiné = produit des "
          "probabilités (matchs supposés indépendants)._", ""]
    sc, eq, au = cc["securite"], cc["equilibre"], cc["audacieux"]
    L += _combine(f"Combiné sécurité (cote visée {co(sc['cote_min'])} à {co(sc['cote_max'])})",
                  r["combines"]["securite"], f"{sc['cote_min']}-{sc['cote_max']}")
    L += _combine(f"Combiné équilibré (cote visée {co(eq['cote_min'])} à {co(eq['cote_max'])})",
                  r["combines"].get("equilibre"), f"{eq['cote_min']}-{eq['cote_max']}")
    L += _combine(f"Combiné audacieux (cote visée {co(au['cote_min'])} à {co(au['cote_max'])})",
                  r["combines"]["audacieux"], f"{au['cote_min']}-{au['cote_max']}")
    g = cc.get("gros_coup") or {}
    if "gros_coup" in r["combines"]:
        c = r["combines"]["gros_coup"]
        L += [f"### 🎰 Gros coup ({g['min_selections']} à {g['max_selections']} matchs, cote visée "
              f"{co(g['cote_min'])} à {co(g['cote_max'])})", "",
              "_Pour viser un gros gain en acceptant un gros risque : un seul match raté et tout tombe. "
              "Seule exception à la règle des 5 matchs, et hors limite des 2 combinés par match._", ""]
        if not c:
            L += [f"_Pas assez de paris fiables aujourd'hui pour un combiné de {g['min_selections']} matchs ou plus "
                  "(il faut des paris à 50 % ou plus, non surestimés par rapport au marché)._", ""]
        else:
            L += _lignes_selections(c)
            L += ["", f"**{len(c['selections'])} matchs — cote totale : {co(c['cote_totale'])} — probabilité réelle "
                  f"estimée : {pc1(c['proba'])}** (environ 1 chance sur {max(1, round(1 / c['proba']))}).",
                  f"Mise {eur(c['mise'])} → **{eur(c['gain_potentiel'])}** si les {len(c['selections'])} matchs passent. "
                  "La plupart du temps, ces 5 € sont perdus : c'est le prix du ticket pour viser gros.", ""]

    L += ["## Récapitulatif par heure", "",
          "| Heure | Compétition | Match (division) | État | Favori (cote) | 1 / N / 2 | Cotes 1 / N / 2 | Meilleurs paris |",
          "|---|---|---|---|---|---|---|---|"]
    for a in r["matchs"]:
        p = {m["code"]: m for m in a["marches"]}
        probas = " / ".join(pc(p[k]["proba"]) if k in p else "–" for k in ("1", "N", "2"))
        cotes = " / ".join(co(p[k]["cote"]) if k in p else "–" for k in ("1", "N", "2"))
        f = a["favori"]
        fav = (f"{f['equipe']} ({co(f['cote']) if f.get('cote') else 'modèle'})" if f else "–")
        if a.get("risque_surprise"):
            fav += " ⚠️"
        etat = a["etat_libelle"] if a["etat"] != "a_venir" else ("🚫 À éviter" if a["a_eviter"] else "À venir")
        dv = a.get("divisions") or {}
        L.append(f"| {a['heure']} | {a['competition']} | {a['domicile']}{_niv(dv.get('dom'))} - "
                 f"{a['exterieur']}{_niv(dv.get('ext'))} | {etat} | {fav} | "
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
