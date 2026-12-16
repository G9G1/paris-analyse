"""Analyse de chaque match + tops + combinés.

Pour chaque match :
 1. Buts attendus (Poisson) : stats domicile/extérieur de la saison (classement si
    disponible, sinon stats de la compétition lues dans predictions) mélangées avec
    la forme des 5 derniers matchs.
 2. Probabilités 1N2 = mélange Poisson / pourcentages de predictions (poids par type
    de compétition ; les coupes s'appuient surtout sur predictions).
 3. Ajustement léger pour les absents (le delta du Poisson avant/après absences).
 4. Probabilités implicites des cotes moyennes, marge retirée.
 5. Étiquettes : SOLIDE (proba >= seuil), VALUE (proba - proba cote >= écart),
    À ÉVITER (match trop serré, données manquantes).
"""

from __future__ import annotations

import math
from datetime import datetime

from . import modele
from .collecte import etat_match, heure_coup_envoi, ordre_matchs
from .cotes import retirer_marge

ETATS_LIBELLES = {
    "a_venir": "À venir",
    "en_cours": "⚠️ EN COURS",
    "termine": "⛔ TERMINÉ",
    "annule": "⛔ REPORTÉ / ANNULÉ",
    "commence?": "⚠️ DÉJÀ COMMENCÉ (heure passée)",
}


def libelle(code: str, dom: str, ext: str) -> str:
    """Libellé français d'un marché ; tous en temps réglementaire (t. rég)."""
    return {
        "1": f"Victoire {dom}", "N": "Match nul", "2": f"Victoire {ext}",
        "1N": f"{dom} ou nul", "12": f"{dom} ou {ext}", "N2": f"Nul ou {ext}",
        "+1.5": "Plus de 1,5 but", "+2.5": "Plus de 2,5 buts", "-3.5": "Moins de 3,5 buts",
        "BTTS_oui": "Les 2 équipes marquent : oui", "BTTS_non": "Les 2 équipes marquent : non",
    }[code] + " (t. rég)"


def pourcentage(texte) -> float | None:
    try:
        return float(str(texte).replace("%", "").strip()) / 100
    except (TypeError, ValueError):
        return None


def probas_predictions(pred: dict | None, plancher: float) -> dict | None:
    """Pourcentages 1N2 de predictions, avec un plancher (jamais 0 %) puis renormalisés."""
    if not pred:
        return None
    pc = (pred.get("predictions") or {}).get("percent") or {}
    v = [pourcentage(pc.get(k)) for k in ("home", "draw", "away")]
    if None in v or sum(v) <= 0:
        return None
    v = [max(x, plancher) for x in v]
    s = sum(v)
    return {"1": v[0] / s, "N": v[1] / s, "2": v[2] / s}


def _normaliser_1n2(p: dict) -> dict:
    v = {k: max(p[k], 0.01) for k in ("1", "N", "2")}
    s = sum(v.values())
    return {k: x / s for k, x in v.items()}


def _forme_fr(forme: str | None, n: int = 5) -> str:
    """'WWDLW' -> 'V V N D V' (5 derniers, du plus ancien au plus récent)."""
    if not forme:
        return "n.d."
    return " ".join({"W": "V", "D": "N", "L": "D"}.get(c, c) for c in forme[-n:])


def _indice_forme(equipe: dict | None) -> str | None:
    """Indice de forme de l'API sur les 5 derniers matchs ('60%'), si des matchs ont été joués."""
    l5 = (equipe or {}).get("last_5") or {}
    return l5.get("form") if l5.get("played") else None


def _stats_equipe(equipe_id: int, classement: list | None, pred_equipe: dict | None) -> dict | None:
    if classement:
        for ligne in classement:
            if (ligne.get("team") or {}).get("id") == equipe_id:
                return modele.stats_depuis_classement(ligne)
    if pred_equipe:
        return modele.stats_depuis_predictions(pred_equipe)
    return None


def analyser_match(m: dict, donnees: dict, cfg: dict, maintenant: datetime) -> dict:
    fid = str(m["fixture"]["id"])
    comp_cfg = next(c for c in cfg["competitions"] if c["id"] == m["league"]["id"])
    type_comp = comp_cfg["type"]
    mod, seuils = cfg["modele"], cfg["seuils"]
    dom, ext = m["teams"]["home"], m["teams"]["away"]
    pred = donnees["predictions"].get(fid)
    classement = donnees["classements"].get(str(m["league"]["id"]))
    infos_cotes = donnees["cotes"].get(fid) or {}
    cotes = infos_cotes.get("cotes") or {}
    probas_cote, marges = retirer_marge(cotes)
    sources: list[str] = []
    notes: list[str] = []

    # --- 1. Buts attendus -------------------------------------------------
    pt = (pred or {}).get("teams") or {}
    s_dom = _stats_equipe(dom["id"], classement, pt.get("home"))
    s_ext = _stats_equipe(ext["id"], classement, pt.get("away"))
    moy = modele.moyennes_ligue(classement) if classement else None
    if moy is None:
        surcharge = (mod.get("moyennes_par_competition") or {})
        moy = surcharge.get(m["league"]["id"]) or surcharge.get(str(m["league"]["id"])) or mod["moyennes_defaut"]
    lam_saison = None
    min_j = mod.get("min_matchs_stats", 5)
    if s_dom and s_ext and min(s_dom["total"]["j"], s_ext["total"]["j"]) >= min_j:
        lam_saison = modele.buts_attendus_saison(s_dom, s_ext, moy, mod["lissage_matchs"])
        sources.append(f"stats saison ({s_dom['source']})")
    elif s_dom or s_ext:
        notes.append(f"Moins de {min_j} matchs joués dans la compétition : stats de saison non utilisées.")
    lam_forme = modele.buts_attendus_forme(pt.get("home") or {}, pt.get("away") or {}) if pred else None
    if lam_forme:
        sources.append("forme 5 derniers")
    if lam_saison and lam_forme:
        w = mod["poids_classement_buts"]
        lam = tuple(w * a + (1 - w) * b for a, b in zip(lam_saison, lam_forme))
    else:
        lam = lam_saison or lam_forme

    # --- 3. Absents -------------------------------------------------------
    absents = [b for b in donnees["blesses"] if str(b["fixture"]) == fid]
    abs_dom = [a for a in absents if a["equipe_id"] == dom["id"]]
    abs_ext = [a for a in absents if a["equipe_id"] == ext["id"]]
    coef_dom = modele.malus_absences(abs_dom, mod["absences"])
    coef_ext = modele.malus_absences(abs_ext, mod["absences"])

    probas: dict[str, float] = {}
    p_brut = p_adj = None
    if lam:
        p_brut = modele.probas_marches(lam[0], lam[1], mod["max_buts"])
        lam_adj = (lam[0] * coef_dom, lam[1] * coef_ext)
        p_adj = modele.probas_marches(lam_adj[0], lam_adj[1], mod["max_buts"])

    # --- 2. Mélange 1N2 ---------------------------------------------------
    pp = probas_predictions(pred, mod.get("plancher_proba", 0.04))
    if pp:
        sources.append("predictions API")
    if p_brut and pp:
        w = mod["poids_poisson"][type_comp]
        p1n2 = {k: w * p_brut[k] + (1 - w) * pp[k] + (p_adj[k] - p_brut[k]) for k in ("1", "N", "2")}
    elif p_adj:
        p1n2 = {k: p_adj[k] for k in ("1", "N", "2")}
    elif pp:
        p1n2 = dict(pp)
        if all(k in probas_cote for k in ("1", "N", "2")):
            wm = mod.get("poids_marche_sans_modele", 0.5)
            p1n2 = {k: (1 - wm) * pp[k] + wm * probas_cote[k] for k in pp}
            notes.append("Pas de stats pour le Poisson : predictions mélangées avec le marché.")
    else:
        p1n2 = None
    if p1n2:
        p1n2 = _normaliser_1n2(p1n2)
        probas.update(p1n2)
        probas["1N"] = p1n2["1"] + p1n2["N"]
        probas["12"] = p1n2["1"] + p1n2["2"]
        probas["N2"] = p1n2["N"] + p1n2["2"]
    if p_adj:
        for k in ("+1.5", "+2.5", "-3.5", "BTTS_oui", "BTTS_non"):
            probas[k] = p_adj[k]

    # --- 5. Étiquettes ----------------------------------------------------
    raisons_eviter: list[str] = []
    if not pred and not lam:
        raisons_eviter.append("données manquantes (ni predictions ni stats)")
    elif not lam and not cotes:
        raisons_eviter.append("données partielles (ni stats ni cotes)")
    if p1n2:
        if max(p1n2.values()) < seuils["serre_proba_max"] and abs(p1n2["1"] - p1n2["2"]) < seuils["serre_ecart_1_2"]:
            raisons_eviter.append("match trop serré")
    etat = etat_match(m, maintenant)
    jouable = etat == "a_venir" and not raisons_eviter

    marches = []
    for code in modele.MARCHES:
        if code not in probas:
            continue
        p = probas[code]
        cote = cotes.get(code)
        pc = probas_cote.get(code)
        e = {
            "code": code,
            "libelle": libelle(code, dom["name"], ext["name"]),
            "proba": round(p, 4),
            "cote": cote,
            "proba_cote": round(pc, 4) if pc is not None else None,
            "ecart": round(p - pc, 4) if pc is not None else None,
            "esperance": round(p * cote - 1, 4) if cote else None,
            "etiquettes": [],
        }
        cote_ok = cote is None or cote >= seuils["cote_min"]
        # Sans modèle de Poisson, notre proba vient en partie du marché : pas de
        # VALUE possible, et un SOLIDE doit aussi être confirmé par la cote.
        confirme = lam is not None or (pc is not None and pc >= seuils["solide"])
        if p >= seuils["solide"] and cote_ok and confirme:
            e["etiquettes"].append("SOLIDE")
        if lam and pc is not None and cote and cote >= seuils["cote_min"] and p - pc >= seuils["value_ecart"]:
            e["etiquettes"].append("VALUE")
        if pc is not None and abs(p - pc) >= seuils["value_ecart_suspect"]:
            e["etiquettes"].append("SUSPECT")
        marches.append(e)

    favori = None
    if p1n2:
        k = max(("1", "2"), key=lambda c: p1n2[c])
        favori = {"code": k, "equipe": dom["name"] if k == "1" else ext["name"], "proba": round(p1n2[k], 4)}
        if p1n2["N"] > p1n2[k]:
            favori = {"code": "N", "equipe": "Nul", "proba": round(p1n2["N"], 4)}

    def resume_stats(s: dict | None) -> dict | None:
        if not s:
            return None
        t = s["total"]
        return {"rang": s["rang"], "points": s["points"], "forme": _forme_fr(s["forme"]),
                "bilan": f'{t["v"]}V {t["n"]}N {t["d"]}D', "buts": f'{t["bp"]}-{t["bc"]}',
                "matchs": t["j"]}

    return {
        "id": int(fid),
        "heure": heure_coup_envoi(m).strftime("%H:%M"),
        "timestamp": m["fixture"]["timestamp"],
        "competition": comp_cfg["nom"],
        "competition_id": comp_cfg["id"],
        "type": type_comp,
        "priorite": comp_cfg["priorite"],
        "tour": m["league"].get("round"),
        "domicile": dom["name"],
        "exterieur": ext["name"],
        "etat": etat,
        "etat_libelle": ETATS_LIBELLES[etat],
        "statut_api": m["fixture"]["status"]["short"],
        "score": (f'{m["goals"]["home"]}-{m["goals"]["away"]}' if m["goals"]["home"] is not None else None),
        "jouable": jouable,
        "a_eviter": raisons_eviter,
        "notes": notes,
        "sources": sources,
        "buts_attendus": {"dom": round(lam[0] * coef_dom, 2), "ext": round(lam[1] * coef_ext, 2)} if lam else None,
        "coef_absences": {"dom": round(coef_dom, 3), "ext": round(coef_ext, 3)},
        "favori": favori,
        "conseil_api": ((pred or {}).get("predictions") or {}).get("advice"),
        "stats": {"dom": resume_stats(s_dom), "ext": resume_stats(s_ext)},
        "forme_5": {"dom": _indice_forme(pt.get("home")), "ext": _indice_forme(pt.get("away"))},
        "h2h": (pred or {}).get("h2h") or [],
        "absents": {"dom": abs_dom, "ext": abs_ext},
        "compos": donnees["compos"].get(fid),
        "cotes_nb_bookmakers": infos_cotes.get("nb_bookmakers"),
        "cotes_maj": infos_cotes.get("maj"),
        "marges": {k: round(v, 4) for k, v in marges.items()},
        "marches": marches,
    }


# ---------------------------------------------------------------------------
#  Tops et combinés
# ---------------------------------------------------------------------------

def _paris(analyses: list[dict], etiquette: str | None = None) -> list[dict]:
    """Paris des matchs jouables, aplatis (avec le contexte du match).

    Les paris SUSPECT (trop loin du marché) ne vont jamais dans les tops ni les combinés.
    """
    out = []
    for a in analyses:
        if not a["jouable"]:
            continue
        for mk in a["marches"]:
            if "SUSPECT" in mk["etiquettes"]:
                continue
            if etiquette is None or etiquette in mk["etiquettes"]:
                out.append({**mk, "match_id": a["id"], "match": f'{a["domicile"]} - {a["exterieur"]}',
                            "heure": a["heure"], "competition": a["competition"]})
    return out


def _limiter_par_match(paris: list[dict], n: int, max_par_match: int) -> list[dict]:
    compte: dict[int, int] = {}
    out = []
    for p in paris:
        if compte.get(p["match_id"], 0) >= max_par_match:
            continue
        compte[p["match_id"]] = compte.get(p["match_id"], 0) + 1
        out.append(p)
        if len(out) >= n:
            break
    return out


def top_solides(analyses: list[dict], cfg: dict) -> list[dict]:
    paris = sorted(_paris(analyses, "SOLIDE"), key=lambda p: (-p["proba"], -(p["cote"] or 0)))
    r = cfg["rapport"]
    return _limiter_par_match(paris, r["top_solides"], r["max_par_match_top"])


def top_value(analyses: list[dict], cfg: dict) -> list[dict]:
    paris = sorted(_paris(analyses, "VALUE"), key=lambda p: (-p["ecart"], -p["proba"]))
    r = cfg["rapport"]
    return _limiter_par_match(paris, r["top_value"], r["max_par_match_top"])


def chercher_combine(candidats: list[dict], cote_min: float, cote_max: float, max_sel: int,
                     objectif: str, largeur: int = 300) -> dict | None:
    """Recherche en faisceau d'un combiné (au plus un pari par match).

    objectif "proba" : combiné le plus probable dans la fourchette de cote ;
    objectif "esperance" : meilleure espérance (proba × cote) dans la fourchette.
    La probabilité d'un combiné = produit des probabilités (matchs supposés indépendants).
    """
    par_match: dict[int, list[dict]] = {}
    for c in candidats:
        par_match.setdefault(c["match_id"], []).append(c)
    if not par_match:
        return None

    def efficacite(etat) -> float:
        # log(proba) / log(cote) : proche de 0 = beaucoup de cote pour peu de risque.
        _, cote, proba = etat
        return 0.0 if cote <= 1 else math.log(proba) / math.log(cote)

    etats = [((), 1.0, 1.0)]
    meilleur, score_meilleur = None, -1.0
    for groupe in sorted(par_match.values(), key=lambda g: -max(x["proba"] for x in g)):
        nouveaux = list(etats)
        for sel, cote, proba in etats:
            if len(sel) >= max_sel:
                continue
            for pari in groupe:
                nc, np_ = cote * pari["cote"], proba * pari["proba"]
                if nc > cote_max:
                    continue
                etat = (sel + (pari,), nc, np_)
                nouveaux.append(etat)
                if nc >= cote_min:
                    score = np_ if objectif == "proba" else np_ * nc
                    if score > score_meilleur:
                        meilleur, score_meilleur = etat, score
        nouveaux.sort(key=efficacite, reverse=True)
        etats = nouveaux[:largeur]
    if not meilleur:
        return None
    sel, cote, proba = meilleur
    return {
        "selections": sorted(sel, key=lambda p: p["heure"]),
        "cote_totale": round(cote, 2),
        "proba": round(proba, 4),
        "esperance": round(proba * cote - 1, 4),
    }


def combines(analyses: list[dict], cfg: dict) -> dict:
    cc = cfg["combines"]
    tous = [p for p in _paris(analyses) if p["cote"]]

    s = cc["securite"]
    cand_s = [p for p in tous if "SOLIDE" in p["etiquettes"]
              and s["cote_selection_min"] <= p["cote"] <= s["cote_selection_max"]]
    a = cc["audacieux"]
    cand_a = [p for p in tous
              if a["cote_selection_min"] <= p["cote"] <= a["cote_selection_max"]
              and ("VALUE" in p["etiquettes"] or "SOLIDE" in p["etiquettes"]
                   or (p["proba"] >= 0.5 and (p["ecart"] or 0) >= 0))]
    return {
        "securite": chercher_combine(cand_s, s["cote_min"], s["cote_max"], s["max_selections"], "proba", cc["largeur_recherche"]),
        "audacieux": chercher_combine(cand_a, a["cote_min"], a["cote_max"], a["max_selections"], "esperance", cc["largeur_recherche"]),
    }


def analyser(donnees: dict, cfg: dict, maintenant: datetime) -> dict:
    analyses = [analyser_match(m, donnees, cfg, maintenant) for m in ordre_matchs(donnees, cfg)]
    analyses.sort(key=lambda a: (a["timestamp"], a["priorite"]))
    return {
        "date": donnees["date"],
        "genere_le": maintenant.isoformat(timespec="minutes"),
        "passages": donnees["passages"],
        "alertes": donnees["alertes"],
        "nb_matchs": len(analyses),
        "nb_jouables": sum(a["jouable"] for a in analyses),
        "top_solides": top_solides(analyses, cfg),
        "top_value": top_value(analyses, cfg),
        "combines": combines(analyses, cfg),
        "matchs": analyses,
    }
