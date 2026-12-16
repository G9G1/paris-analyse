"""Suivi des résultats : le lendemain, chaque pari conseillé est réglé sur le score à 90 min.

- 1 requête fixtures?date=<veille> donne les scores de tous les matchs (et sert aussi à la
  mémoire des équipes : divisions, derniers matchs).
- history/AAAA-MM-JJ.json : paris conseillés du rapport de ce jour, avec leur résultat.
- history/bilan.md / bilan.json : taux de réussite par type de pari, par compétition,
  coupe / championnat, combinés ; catégories sous-performantes (>= 30 paris) dont la
  confiance est baissée dans les rapports suivants.

Règlement Betclic "t. rég" : seul compte le score à la fin du temps réglementaire
(score.fulltime de l'API). Un match de coupe nul à la 90e est un NUL, même si une équipe
se qualifie ensuite en prolongation ou aux tirs au but.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import date as Date, timedelta
from itertools import combinations
from pathlib import Path

from .api import ClientAPI, ErreurAPI, QuotaAtteint

log = logging.getLogger(__name__)

STATUTS_FINIS = {"FT", "AET", "PEN"}
STATUTS_ANNULES = {"PST", "CANC", "ABD", "AWD", "WO"}
SOURCES = {"top_solides": "Top solides", "top_value": "Top value"}
NOMS_COMBINES = {"securite": "Combiné sécurité", "equilibre": "Combiné équilibré", "systeme": "Système", "audacieux": "Combiné audacieux",
                 "gros_coup": "Gros coup (8-10 matchs)"}


# ---------------------------------------------------------------------------
#  Règlement
# ---------------------------------------------------------------------------

def regler(code: str, h: int, a: int) -> bool:
    """Le pari `code` est-il gagnant avec le score h-a à 90 minutes ?"""
    t = h + a
    return {
        "1": h > a, "N": h == a, "2": h < a,
        "1N": h >= a, "12": h != a, "N2": h <= a,
        "+1.5": t >= 2, "+2.5": t >= 3, "-3.5": t <= 3,
        "BTTS_oui": h > 0 and a > 0, "BTTS_non": h == 0 or a == 0,
    }[code]


def resultats(fixtures: list[dict]) -> dict[int, dict]:
    """id match -> {"statut", "score_90": (h, a) ou None, "score_final"}."""
    out = {}
    for m in fixtures:
        st = m["fixture"]["status"]["short"]
        ft = ((m.get("score") or {}).get("fulltime") or {})
        g = m.get("goals") or {}
        score_90 = (ft["home"], ft["away"]) if ft.get("home") is not None else None
        if score_90 is None and st == "FT" and g.get("home") is not None:
            score_90 = (g["home"], g["away"])
        out[m["fixture"]["id"]] = {"statut": st, "score_90": score_90,
                                   "score_final": f'{g.get("home")}-{g.get("away")}' if g.get("home") is not None else None}
    return out


def resultat_pari(code: str, res: dict | None) -> tuple[str, str | None]:
    """('gagne' | 'perdu' | 'annule' | 'en_attente', score à 90 min)."""
    if not res:
        return "en_attente", None
    if res["statut"] in STATUTS_ANNULES:
        return "annule", None
    if res["statut"] in STATUTS_FINIS and res["score_90"]:
        h, a = res["score_90"]
        return ("gagne" if regler(code, h, a) else "perdu"), f"{h}-{a}"
    return "en_attente", None


# ---------------------------------------------------------------------------
#  Paris conseillés d'un rapport
# ---------------------------------------------------------------------------

def paris_conseilles(rapport: dict) -> list[dict]:
    """Paris des tops et des combinés, sans doublon (match, marché)."""
    matchs = {a["id"]: a for a in rapport.get("matchs", [])}
    paris: dict[tuple, dict] = {}

    def ajouter(p: dict, source: str) -> None:
        cle = (p["match_id"], p["code"])
        if cle not in paris:
            a = matchs.get(p["match_id"], {})
            paris[cle] = {
                "match_id": p["match_id"], "match": p["match"], "heure": p["heure"],
                "competition": p["competition"], "type": a.get("type", p.get("type")),
                "code": p["code"], "libelle": p["libelle"], "famille": p.get("famille"),
                "proba": p["proba"], "cote": p["cote"],
                "etiquettes": [e for e in p["etiquettes"] if e != "SUSPECT"], "sources": [],
            }
        if source not in paris[cle]["sources"]:
            paris[cle]["sources"].append(source)

    for src in ("top_solides", "top_value"):
        for p in rapport.get(src) or []:
            ajouter(p, SOURCES[src])
    for nom, c in (rapport.get("combines") or {}).items():
        for p in (c or {}).get("selections", []):
            ajouter(p, NOMS_COMBINES.get(nom, nom))
    return list(paris.values())


def suivre_rapport(rapport: dict, res: dict[int, dict]) -> dict:
    """Entrée d'historique d'un rapport : chaque pari conseillé et chaque combiné réglés."""
    from .analyse import famille  # import local : évite une dépendance circulaire

    paris = paris_conseilles(rapport)
    for p in paris:
        p["famille"] = p.get("famille") or famille(p["code"])
        p["resultat"], p["score_90"] = resultat_pari(p["code"], res.get(p["match_id"]))
    combis = []
    for nom, c in (rapport.get("combines") or {}).items():
        if not c:
            continue
        etats = [resultat_pari(s["code"], res.get(s["match_id"]))[0] for s in c["selections"]]
        bons = etats.count("gagne")
        valides = [e for e in etats if e != "annule"]  # sélection annulée = cote 1 chez le bookmaker
        # Cote effective de chaque sélection : sa cote si gagnée, 1 si annulée, 0 si perdue.
        effectives = [s["cote"] if e == "gagne" else (1.0 if e == "annule" else 0.0)
                      for s, e in zip(c["selections"], etats)]
        retour = None
        if "en_attente" in etats:
            r = "en_attente"
        elif nom == "systeme":
            r = "gagne" if bons + etats.count("annule") >= c["k"] else "perdu"
            retour = sum(c["mise_unitaire"] * math.prod(effectives[i] for i in combi)
                         for combi in combinations(range(len(etats)), c["k"]))
        else:
            r = "gagne" if valides and all(e == "gagne" for e in valides) else ("annule" if not valides else "perdu")
            retour = (c.get("mise") or 0) * math.prod(effectives)
        combis.append({"type": nom, "nom": NOMS_COMBINES.get(nom, nom), "resultat": r, "bons": bons,
                       "nb": len(etats), "proba": c.get("proba", c.get("proba_au_moins_k")),
                       "cote": c.get("cote_totale"), "mise": c.get("mise"),
                       "retour": round(retour, 2) if retour is not None else None})
    return {"date": rapport["date"], "paris": paris, "combines": combis,
            "complet": all(p["resultat"] != "en_attente" for p in paris)
                       and all(c["resultat"] != "en_attente" for c in combis)}


# ---------------------------------------------------------------------------
#  Bilan
# ---------------------------------------------------------------------------

def _stat(paris: list[dict]) -> dict:
    regles = [p for p in paris if p["resultat"] in ("gagne", "perdu")]
    n = len(regles)
    g = sum(p["resultat"] == "gagne" for p in regles)
    attendu = sum(p["proba"] for p in regles) / n if n else None
    gains = sum((p["cote"] or 0) - 1 if p["resultat"] == "gagne" else -1 for p in regles if p["cote"])
    nb_cotes = sum(1 for p in regles if p["cote"])
    return {"n": n, "gagnes": g, "taux": g / n if n else None, "attendu": attendu,
            "roi": gains / nb_cotes if nb_cotes else None}


def calculer_bilan(historique: list[dict], cfg: dict) -> dict:
    sc = cfg.get("suivi") or {}
    min_n, ecart, fmin = sc.get("min_paris", 30), sc.get("ecart_alerte", 0.05), sc.get("facteur_min", 0.8)
    paris = [p for h in historique for p in h["paris"]]
    dims = {
        "etiquette": lambda p: [e for e in p["etiquettes"] if e in ("SOLIDE", "VALUE")] or ["Sans étiquette"],
        "marche": lambda p: [p["famille"]],
        "type": lambda p: [p["type"] or "?"],
        "competition": lambda p: [p["competition"]],
    }
    categories: dict[str, dict] = {}
    for dim, cles in dims.items():
        groupes: dict[str, list] = {}
        for p in paris:
            for c in cles(p):
                groupes.setdefault(c, []).append(p)
        categories[dim] = {c: _stat(lst) for c, lst in sorted(groupes.items())}
    corrections = []
    for dim, cats in categories.items():
        for valeur, s in cats.items():
            if s["n"] >= min_n and s["taux"] < s["attendu"] - ecart:
                corrections.append({"dimension": dim, "valeur": valeur, "n": s["n"],
                                    "taux": round(s["taux"], 4), "attendu": round(s["attendu"], 4),
                                    "facteur": round(max(fmin, s["taux"] / s["attendu"]), 3)})
    combis: dict[str, dict] = {}
    for h in historique:
        for c in h["combines"]:
            s = combis.setdefault(c["nom"], {"n": 0, "gagnes": 0, "attendu": 0.0, "mise": 0.0, "retour": 0.0})
            if c["resultat"] in ("gagne", "perdu"):
                s["n"] += 1
                s["gagnes"] += c["resultat"] == "gagne"
                s["attendu"] += c["proba"] or 0
            if c.get("mise") and c.get("retour") is not None:
                s["mise"] += c["mise"]
                s["retour"] += c["retour"]
    for s in combis.values():
        s["taux"] = s["gagnes"] / s["n"] if s["n"] else None
        s["attendu"] = s["attendu"] / s["n"] if s["n"] else None
        s["net"] = round(s["retour"] - s["mise"], 2)
    euros = {"mise": round(sum(s["mise"] for s in combis.values()), 2),
             "retour": round(sum(s["retour"] for s in combis.values()), 2)}
    euros["net"] = round(euros["retour"] - euros["mise"], 2)
    euros["seances"] = sum(1 for h in historique if any(c.get("mise") for c in h["combines"]))
    # Courbe de la cagnotte : bilan cumulé séance après séance (pour la page web).
    cumul, evolution = 0.0, []
    for h in sorted(historique, key=lambda h: h.get("date", "")):
        m = sum(c["mise"] for c in h["combines"] if c.get("mise") and c.get("retour") is not None)
        if m:
            r = sum(c["retour"] for c in h["combines"] if c.get("mise") and c.get("retour") is not None)
            cumul += r - m
            evolution.append({"date": h.get("date"), "mise": round(m, 2), "retour": round(r, 2), "cumul": round(cumul, 2)})
    euros["evolution"] = evolution
    total = _stat(paris)
    resume = None
    if total["n"]:
        resume = (f"{total['gagnes']}/{total['n']} paris gagnés ({round(total['taux'] * 100)} %, "
                  f"prévu {round(total['attendu'] * 100)} %)")
        if euros["mise"]:
            resume += (f" ; combinés : {euros['mise']:.2f} € misés, {euros['retour']:.2f} € récupérés "
                       f"({euros['net']:+.2f} €)").replace(".", ",")
    return {
        "jours": sorted(h["date"] for h in historique),
        "total": total,
        "categories": categories,
        "combines": combis,
        "euros": euros,
        "corrections": corrections,
        "resume": resume,
    }


def _pc(x: float | None) -> str:
    return "–" if x is None else f"{round(x * 100)} %"


def bilan_markdown(b: dict, cfg: dict) -> str:
    sc = cfg.get("suivi") or {}
    t = b["total"]
    L = ["# Bilan des paris conseillés", "",
         f"{len(b['jours'])} rapport(s) suivi(s)" + (f", du {b['jours'][0]} au {b['jours'][-1]}" if b["jours"] else "") + ".",
         "Réglés sur le score à 90 min (t. rég) : un match de coupe nul à la 90e est un NUL.",
         "« Prévu » = moyenne de nos probabilités pour ces paris ; ROI = gain moyen pour 1 € misé à la cote moyenne.", ""]
    if t["n"]:
        L += [f"**Total : {t['gagnes']}/{t['n']} gagnés ({_pc(t['taux'])}, prévu {_pc(t['attendu'])})"
              + (f", ROI {t['roi'] * 100:+.0f} %" if t["roi"] is not None else "") + "**", ""]
    else:
        L += ["_Aucun pari réglé pour l'instant._", ""]
    if b["corrections"]:
        L += ["## ⚠️ Catégories sous-performantes (confiance baissée)", ""]
        for c in b["corrections"]:
            L.append(f"- **{c['valeur']}** ({c['dimension']}) : {_pc(c['taux'])} réussis sur {c['n']} paris, "
                     f"prévu {_pc(c['attendu'])} → probabilités multipliées par {c['facteur']:.2f}")
        L.append("")
    titres = {"etiquette": "Par étiquette", "marche": "Par type de pari", "type": "Coupe / championnat / Europe",
              "competition": "Par compétition"}
    for dim, titre in titres.items():
        L += [f"## {titre}", "", "| Catégorie | Paris | Gagnés | Réussite | Prévu | ROI |", "|---|---|---|---|---|---|"]
        for c, s in b["categories"].get(dim, {}).items():
            alerte = " ⚠️" if any(x["dimension"] == dim and x["valeur"] == c for x in b["corrections"]) else ""
            roi = f"{s['roi'] * 100:+.0f} %" if s["roi"] is not None else "–"
            L.append(f"| {c}{alerte} | {s['n']} | {s['gagnes']} | {_pc(s['taux'])} | {_pc(s['attendu'])} | {roi} |")
        L.append("")
    eu = lambda x: f"{x:.2f} €".replace(".", ",")
    e = b.get("euros") or {}
    L += ["## 💶 Mon argent (combinés)", ""]
    if e.get("mise"):
        L += [f"**{e['seances']} séance(s) : {eu(e['mise'])} misés, {eu(e['retour'])} récupérés, "
              f"bilan {'+' if e['net'] >= 0 else ''}{eu(e['net'])}.**", ""]
    else:
        L += ["_Aucun combiné réglé pour l'instant._", ""]
    L += ["| Combiné | Joués | Gagnés | Réussite | Prévu | Misé | Récupéré | Bilan |",
          "|---|---|---|---|---|---|---|---|"]
    for nom, s in b["combines"].items():
        L.append(f"| {nom} | {s['n']} | {s['gagnes']} | {_pc(s['taux'])} | {_pc(s['attendu'])} | "
                 f"{eu(s['mise'])} | {eu(s['retour'])} | {'+' if s['net'] >= 0 else ''}{eu(s['net'])} |")
    L += ["", "_Montants calculés avec les cotes moyennes du rapport : sur Betclic, le gain réel peut être un peu "
          "plus bas. Le bilan suppose que tous les combinés proposés ont été joués à la mise habituelle._"]
    L += ["", f"_Une catégorie est signalée quand, sur au moins {sc.get('min_paris', 30)} paris, sa réussite est "
          f"inférieure de plus de {round(sc.get('ecart_alerte', 0.05) * 100)} points à la prévision._", ""]
    return "\n".join(L)


# ---------------------------------------------------------------------------
#  Orchestration
# ---------------------------------------------------------------------------

def charger_historique(dossier: Path) -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(dossier.glob("????-??-??.json"))]


def charger_bilan(dossier: Path) -> dict | None:
    f = dossier / "bilan.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def ecrire_bilan(dossier: Path, cfg: dict) -> dict:
    b = calculer_bilan(charger_historique(dossier), cfg)
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "bilan.json").write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    (dossier / "bilan.md").write_text(bilan_markdown(b, cfg), encoding="utf-8")
    return b


def suivre(client: ClientAPI, cfg: dict, aujourdhui: str, dossier_rapports: Path, dossier_history: Path,
           memoire=None) -> list[str]:
    """Règle les rapports des jours précédents (la veille toujours, puis les jours encore en attente).

    Retourne les alertes. Une requête par date ; la veille est toujours demandée car elle
    nourrit aussi la mémoire des équipes (divisions, derniers matchs pour le onze habituel).
    """
    alertes = []
    tz = cfg["api"]["fuseau"]
    j = Date.fromisoformat(aujourdhui)
    jours = [(j - timedelta(days=i)).isoformat() for i in range(1, (cfg.get("suivi") or {}).get("jours_max", 3) + 1)]
    for jour in jours:
        rapport_f = dossier_rapports / f"{jour}.json"
        hist_f = dossier_history / f"{jour}.json"
        deja = json.loads(hist_f.read_text(encoding="utf-8")) if hist_f.exists() else None
        a_regler = rapport_f.exists() and not (deja and deja.get("complet"))
        if not a_regler and jour != jours[0]:
            continue
        try:
            data = client.get("fixtures", date=jour, timezone=tz)
        except QuotaAtteint as exc:
            alertes.append(f"Suivi des résultats interrompu : {exc}")
            break
        except ErreurAPI as exc:
            alertes.append(f"Suivi des résultats du {jour} impossible : {exc}")
            continue
        reponse = data.get("response") or []
        if memoire:
            memoire.enregistrer_matchs(reponse)
        if a_regler:
            entree = suivre_rapport(json.loads(rapport_f.read_text(encoding="utf-8")), resultats(reponse))
            dossier_history.mkdir(parents=True, exist_ok=True)
            hist_f.write_text(json.dumps(entree, ensure_ascii=False, indent=1), encoding="utf-8")
            log.info("Résultats du %s : %d paris suivis", jour, len(entree["paris"]))
    ecrire_bilan(dossier_history, cfg)
    return alertes
