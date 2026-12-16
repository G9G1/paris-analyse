"""Analyse de chaque match + tops + combinés.

Pour chaque match :
 1. Buts attendus (Poisson) : stats domicile/extérieur de la saison (classement si
    disponible, sinon stats de la compétition lues dans predictions) mélangées avec
    la forme des 5 derniers matchs.
 2. Probabilités 1N2 = mélange Poisson / pourcentages de predictions (poids par type
    de compétition ; les coupes s'appuient surtout sur predictions).
 3. Ajustement léger pour les absents (le delta du Poisson avant/après absences).
 4. Probabilités implicites des cotes moyennes, marge retirée.
 5. Règles tirées des paris perdus :
    - le favori est TOUJOURS l'équipe à la cote la plus basse ;
    - coupe + favori face à une équipe de division inférieure = "risque surprise" :
      -10 points (à l'extérieur) sur sa victoire, jamais SOLIDE en victoire sèche
      à l'extérieur, exclu du combiné sécurité ;
    - coupe serrée : seulement les doubles chances ;
    - rotation signalée quand les compos sont sorties ;
    - catégories qui réussissent moins que prévu (history/bilan.json) : confiance baissée.
 6. Étiquettes : SOLIDE (proba >= seuil), VALUE (proba - proba cote >= écart),
    À ÉVITER (match trop serré, données manquantes).
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime
from itertools import combinations

from . import modele
from .collecte import etat_match, heure_coup_envoi, ordre_matchs
from .cotes import retirer_marge
from .memoire import niveau_ligue

ETATS_LIBELLES = {
    "a_venir": "À venir",
    "en_cours": "⚠️ EN COURS",
    "termine": "⛔ TERMINÉ",
    "annule": "⛔ REPORTÉ / ANNULÉ",
    "commence?": "⚠️ DÉJÀ COMMENCÉ (heure passée)",
}

FAMILLES = {
    "1": "Victoire sèche", "2": "Victoire sèche", "N": "Match nul",
    "1N": "Double chance", "12": "Double chance", "N2": "Double chance",
    "+1.5": "Buts (plus/moins)", "+2.5": "Buts (plus/moins)", "-3.5": "Buts (plus/moins)",
    "BTTS_oui": "Les 2 équipes marquent", "BTTS_non": "Les 2 équipes marquent",
}


def famille(code: str) -> str:
    return FAMILLES[code]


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


def retirer_points(p1n2: dict, code: str, malus: float, plancher: float = 0.05) -> dict:
    """Retire `malus` à l'issue `code` (1 ou 2) et le redistribue aux deux autres au prorata."""
    retrait = max(0.0, min(malus, p1n2[code] - plancher))
    autres = [k for k in ("1", "N", "2") if k != code]
    total = sum(p1n2[k] for k in autres) or 1.0
    out = dict(p1n2)
    out[code] -= retrait
    for k in autres:
        out[k] += retrait * p1n2[k] / total
    return out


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


def _division(equipe_id: int, m: dict, comp_cfg: dict, donnees: dict, cfg: dict) -> dict | None:
    """Division actuelle : championnat du match, sinon mémoire (history/equipes.json)."""
    if comp_cfg["type"] == "championnat":
        n = niveau_ligue(cfg.get("divisions") or {}, comp_cfg["id"])
        return {"ligue": comp_cfg["nom"], "pays": comp_cfg.get("pays"), "niveau": n}
    return (donnees.get("divisions") or {}).get(str(equipe_id))


def facteur_confiance(cats: list[tuple[str, str]], corrections: list[dict] | None) -> tuple[float, list[dict]]:
    """Plus petit facteur parmi les catégories sous-performantes qui concernent ce pari."""
    touchees = [c for c in corrections or [] if (c["dimension"], c["valeur"]) in cats]
    if not touchees:
        return 1.0, []
    return min(c["facteur"] for c in touchees), touchees


def analyser_match(m: dict, donnees: dict, cfg: dict, maintenant: datetime,
                   corrections: list[dict] | None = None) -> dict:
    fid = str(m["fixture"]["id"])
    comp_cfg = next(c for c in cfg["competitions"] if c["id"] == m["league"]["id"])
    type_comp = comp_cfg["type"]
    mod, seuils = cfg["modele"], cfg["seuils"]
    regles = cfg.get("coupes") or {}
    dom, ext = m["teams"]["home"], m["teams"]["away"]
    pred = donnees["predictions"].get(fid)
    classement = donnees["classements"].get(str(m["league"]["id"]))
    infos_cotes = donnees["cotes"].get(fid) or {}
    cotes = infos_cotes.get("cotes") or {}
    probas_cote, marges = retirer_marge(cotes)
    sources: list[str] = []
    notes: list[str] = []
    avertissements: list[str] = []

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

    # --- Favori = cote la plus basse (jamais le "gros" club sur le papier) --
    favori = favori_modele = None
    if p1n2:
        k = max(("1", "2"), key=lambda c: p1n2[c])
        favori_modele = {"code": k, "equipe": dom["name"] if k == "1" else ext["name"], "proba": round(p1n2[k], 4)}
    if cotes.get("1") and cotes.get("2"):
        k = "1" if cotes["1"] <= cotes["2"] else "2"
        favori = {"code": k, "equipe": dom["name"] if k == "1" else ext["name"], "cote": cotes[k], "source": "cote"}
        if favori_modele and favori_modele["code"] != k:
            avertissements.append(f"Notre modèle préfère {favori_modele['equipe']}, mais le favori des bookmakers "
                                  f"(cote la plus basse) est {favori['equipe']} : prudence.")
    elif favori_modele:
        favori = {**favori_modele, "cote": cotes.get(favori_modele["code"]), "source": "modèle (pas de cote)"}

    # --- Divisions, risque surprise en coupe, rotation ---------------------
    div = {"dom": _division(dom["id"], m, comp_cfg, donnees, cfg),
           "ext": _division(ext["id"], m, comp_cfg, donnees, cfg)}
    risque = None
    p1n2_avant = dict(p1n2) if p1n2 else None  # avant le malus "risque surprise"
    if type_comp == "coupe" and favori and favori["code"] in ("1", "2"):
        cf, ca = ("dom", "ext") if favori["code"] == "1" else ("ext", "dom")
        nf = (div[cf] or {}).get("niveau")
        na = (div[ca] or {}).get("niveau")
        inferieur = (nf and na and na > nf) or (
            nf and not na and nf <= 2 and regles.get("division_inconnue_inferieure", True))
        if inferieur:
            exterieur = favori["code"] == "2"
            malus = regles.get("malus_favori_exterieur" if exterieur else "malus_favori_domicile", 0.10 if exterieur else 0.05)
            risque = {"favori": favori["equipe"], "code": favori["code"], "exterieur": exterieur,
                      "malus": malus, "niveau_favori": nf, "niveau_adversaire": na}
            avertissements.insert(0, "⚠️ Match de Coupe : rotation probable. "
                                  f"{favori['equipe']} (D{nf}) {'joue chez' if exterieur else 'reçoit'} une équipe de "
                                  f"{'D' + str(na) if na else 'division inférieure (introuvable, amateur ?)'} : "
                                  f"risque surprise, -{round(malus * 100)} pts sur sa victoire.")
            if p1n2 and malus:
                p1n2 = retirer_points(p1n2, favori["code"], malus)
    rot = {}
    for cote, equipe in (("dom", dom), ("ext", ext)):
        r = (donnees.get("rotation") or {}).get(fid, {}).get(str(equipe["id"]))
        if r:
            rot[cote] = r
            if r["remplacants"] >= regles.get("seuil_rotation", 4):
                avertissements.append(f"Rotation {equipe['name']} : {r['remplacants']} remplaçants alignés "
                                      f"(par rapport au onze habituel sur {r['matchs_reference']} match(s) connus).")
    if risque and rot.get("dom" if risque["code"] == "1" else "ext", {}).get("remplacants", 0) >= regles.get("seuil_rotation", 4):
        risque["rotation_confirmee"] = True

    if p1n2:
        probas.update(p1n2)
        probas["1N"] = p1n2["1"] + p1n2["N"]
        probas["12"] = p1n2["1"] + p1n2["2"]
        probas["N2"] = p1n2["N"] + p1n2["2"]
    if p_adj:
        for k in ("+1.5", "+2.5", "-3.5", "BTTS_oui", "BTTS_non"):
            probas[k] = p_adj[k]
    # Le malus "risque surprise" est une prudence, pas une information : il ne doit pas
    # créer de VALUE sur l'outsider ou le nul. VALUE se juge sur la proba la plus basse.
    probas_avant = dict(probas)
    if risque and p1n2_avant:
        probas_avant.update(p1n2_avant)
        probas_avant["1N"] = p1n2_avant["1"] + p1n2_avant["N"]
        probas_avant["12"] = p1n2_avant["1"] + p1n2_avant["2"]
        probas_avant["N2"] = p1n2_avant["N"] + p1n2_avant["2"]

    # --- 5. Étiquettes ----------------------------------------------------
    raisons_eviter: list[str] = []
    bloques: dict[str, str] = {}
    if not pred and not lam:
        raisons_eviter.append("données manquantes (ni predictions ni stats)")
    elif not lam and not cotes:
        raisons_eviter.append("données partielles (ni stats ni cotes)")
    if p1n2:
        if max(p1n2.values()) < seuils["serre_proba_max"] and abs(p1n2["1"] - p1n2["2"]) < seuils["serre_ecart_1_2"]:
            if type_comp == "coupe":
                for k in ("1", "N", "2"):
                    bloques[k] = "Coupe serrée : privilégier une double chance"
                avertissements.append("Coupe serrée : seulement les doubles chances (un nul à la 90e = NUL pour le pari).")
            else:
                raisons_eviter.append("match trop serré")
    if risque and risque["exterieur"]:
        dc = "1N" if risque["code"] == "1" else "N2"
        bloques[risque["code"]] = (f"Coupe : jamais de victoire sèche du favori chez une petite équipe — "
                                   f"préférer « {libelle(dc, dom['name'], ext['name'])} » ou un marché de buts")
    etat = etat_match(m, maintenant)
    jouable = etat == "a_venir" and not raisons_eviter

    marches = []
    for code in modele.MARCHES:
        if code not in probas:
            continue
        p_brute = probas[code]
        cote = cotes.get(code)
        pc = probas_cote.get(code)
        # Confiance baissée pour les catégories qui réussissent moins que prévu (history/bilan.json).
        cats = [("marche", famille(code)), ("type", type_comp), ("competition", comp_cfg["nom"])]
        if p_brute >= seuils["solide"]:
            cats.append(("etiquette", "SOLIDE"))
        if pc is not None and p_brute - pc >= seuils["value_ecart"]:
            cats.append(("etiquette", "VALUE"))
        facteur, touchees = facteur_confiance(cats, corrections)
        p = p_brute * facteur
        e = {
            "code": code,
            "famille": famille(code),
            "libelle": libelle(code, dom["name"], ext["name"]),
            "proba": round(p, 4),
            "cote": cote,
            "proba_cote": round(pc, 4) if pc is not None else None,
            "ecart": round(p - pc, 4) if pc is not None else None,
            "esperance": round(p * cote - 1, 4) if cote else None,
            "etiquettes": [],
        }
        p_prudente = min(p, probas_avant[code] * facteur)
        if p_prudente < p - 1e-9:
            # Marché "gonflé" par le malus du favori (nul, outsider) : on ne le joue
            # qu'avec la proba d'avant malus (tops, combinés, écart avec la cote).
            e["proba_prudente"] = round(p_prudente, 4)
            if pc is not None:
                e["ecart"] = round(p_prudente - pc, 4)
            if cote:
                e["esperance"] = round(p_prudente * cote - 1, 4)
        if facteur < 1:
            e["proba_brute"] = round(p_brute, 4)
            e["confiance"] = round(facteur, 3)
            e["confiance_raison"] = ", ".join(f"{c['valeur']}" for c in touchees)
        if code in bloques:
            e["bloque"] = bloques[code]
        cote_ok = cote is None or cote >= seuils["cote_min"]
        # Sans modèle de Poisson, notre proba vient en partie du marché : pas de
        # VALUE possible, et un SOLIDE doit aussi être confirmé par la cote.
        confirme = lam is not None or (pc is not None and pc >= seuils["solide"])
        if p_prudente >= seuils["solide"] and cote_ok and confirme and code not in bloques:
            e["etiquettes"].append("SOLIDE")
        p_value = p_prudente
        if lam and pc is not None and cote and cote >= seuils["cote_min"] and p_value - pc >= seuils["value_ecart"]:
            e["etiquettes"].append("VALUE")
        if pc is not None and min(abs(p - pc), abs(probas_avant[code] * facteur - pc)) >= seuils["value_ecart_suspect"]:
            e["etiquettes"].append("SUSPECT")
        marches.append(e)

    if favori and favori["code"] in probas:
        favori["proba"] = round(next(x["proba"] for x in marches if x["code"] == favori["code"]), 4)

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
        "domicile_id": dom["id"],
        "exterieur_id": ext["id"],
        "divisions": div,
        "etat": etat,
        "etat_libelle": ETATS_LIBELLES[etat],
        "statut_api": m["fixture"]["status"]["short"],
        "score": (f'{m["goals"]["home"]}-{m["goals"]["away"]}' if m["goals"]["home"] is not None else None),
        "jouable": jouable,
        "a_eviter": raisons_eviter,
        "avertissements": avertissements,
        "risque_surprise": risque,
        "rotation": rot,
        "notes": notes,
        "sources": sources,
        "buts_attendus": {"dom": round(lam[0] * coef_dom, 2), "ext": round(lam[1] * coef_ext, 2)} if lam else None,
        "coef_absences": {"dom": round(coef_dom, 3), "ext": round(coef_ext, 3)},
        "favori": favori,
        "favori_modele": favori_modele,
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

    Les paris SUSPECT (trop loin du marché) et les marchés bloqués par une règle
    (coupe) ne vont jamais dans les tops ni les combinés.
    """
    out = []
    for a in analyses:
        if not a["jouable"]:
            continue
        for mk in a["marches"]:
            if "SUSPECT" in mk["etiquettes"] or mk.get("bloque"):
                continue
            if etiquette is None or etiquette in mk["etiquettes"]:
                out.append({**mk, "proba": mk.get("proba_prudente", mk["proba"]),
                            "match_id": a["id"], "match": f'{a["domicile"]} - {a["exterieur"]}',
                            "heure": a["heure"], "competition": a["competition"],
                            "type": a.get("type"), "risque_surprise": bool(a.get("risque_surprise"))})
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


def comparaison(proba: float, cote: float, nb_sel: int, nb: int) -> dict:
    """Même niveau moyen de risque par match, mais sur `nb` matchs (ex. 10)."""
    p_moy, c_moy = proba ** (1 / nb_sel), cote ** (1 / nb_sel)
    return {"nb_matchs": nb, "proba": round(p_moy ** nb, 4), "cote": round(c_moy ** nb, 1)}


def chercher_combine(candidats: list[dict], cote_min: float, cote_max: float, max_sel: int,
                     objectif: str, largeur: int = 300, min_sel: int = 1) -> dict | None:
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
                if nc >= cote_min and len(etat[0]) >= min_sel:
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


def evaluer_systeme(selections: list[dict], k: int, mise: float) -> dict:
    """Système k/n : toutes les combinaisons de k sélections parmi n, `mise` par combinaison.

    Calcul exact sur les 2^n issues possibles (n <= 5) : probabilité d'avoir au moins k bons,
    gain si tout passe, gain le plus faible avec un seul match raté, espérance.
    """
    n = len(selections)
    combis = list(combinations(range(n), k))
    mise_totale = mise * len(combis)

    def retour(gagnes: set[int]) -> float:
        return sum(mise * math.prod(selections[i]["cote"] for i in c) for c in combis if set(c) <= gagnes)

    p_au_moins_k = esperance = 0.0
    for issue in range(2 ** n):
        gagnes = {i for i in range(n) if issue >> i & 1}
        p = math.prod(selections[i]["proba"] if i in gagnes else 1 - selections[i]["proba"] for i in range(n))
        if len(gagnes) >= k:
            p_au_moins_k += p
        esperance += p * retour(gagnes)
    tous = set(range(n))
    un_rate = min(retour(tous - {i}) for i in range(n)) if k < n else 0.0
    return {
        "format": f"{k}/{n}",
        "k": k,
        "selections": sorted(selections, key=lambda p: p["heure"]),
        "nb_combinaisons": len(combis),
        "mise_unitaire": mise,
        "mise_totale": round(mise_totale, 2),
        "gain_tout_passe": round(retour(tous), 2),
        "gain_un_rate_min": round(un_rate, 2),
        "proba_au_moins_k": round(p_au_moins_k, 4),
        "proba_tout": round(math.prod(s["proba"] for s in selections), 4),
        "esperance": round(esperance / mise_totale - 1, 4),
    }


def chercher_systeme(candidats: list[dict], sc: dict, mise_totale: float = 5.0) -> dict | None:
    """Meilleur système (ex. 3/4 ou 4/5) qui reste rentable avec un match raté.

    Parmi les meilleurs paris (1 par match), on garde la combinaison qui maximise la
    probabilité d'avoir au moins k bons, sous la contrainte : gain avec un match raté
    (dans le pire cas) >= mise totale.
    """
    meilleur_par_match: dict[int, dict] = {}
    for c in candidats:
        if not (sc["cote_selection_min"] <= c["cote"] <= sc["cote_selection_max"]
                and c["proba"] >= sc["proba_selection_min"]):
            continue
        if c["match_id"] not in meilleur_par_match or c["proba"] > meilleur_par_match[c["match_id"]]["proba"]:
            meilleur_par_match[c["match_id"]] = c
    pool = sorted(meilleur_par_match.values(), key=lambda c: -c["proba"])[: sc.get("nb_candidats", 12)]
    meilleur = None
    for k, n in sc["formats"]:
        if len(pool) < n:
            continue
        mise_unitaire = mise_totale / math.comb(n, k)  # la mise du combiné répartie sur les combinaisons
        for sel in combinations(pool, n):
            r = evaluer_systeme(list(sel), k, mise_unitaire)
            if r["gain_un_rate_min"] < r["mise_totale"]:
                continue
            cle = (r["proba_au_moins_k"], r["esperance"])
            if meilleur is None or cle > (meilleur["proba_au_moins_k"], meilleur["esperance"]):
                meilleur = r
    return meilleur


def combines(analyses: list[dict], cfg: dict) -> dict:
    """Combinés sécurité, système et audacieux.

    - au plus 5 matchs par combiné ;
    - un match ne figure jamais dans plus de `max_combines_par_match` combinés (2) ;
    - pas de match à "risque surprise" dans le combiné sécurité.
    """
    cc = cfg["combines"]
    tous = [p for p in _paris(analyses) if p["cote"]]
    usage: Counter = Counter()
    max_cm = cc.get("max_combines_par_match", 2)
    nb_comp = cc.get("comparaison_nb_matchs", 10)
    mise = cc.get("mise_par_combine", 5.0)

    def libres(paris: list[dict]) -> list[dict]:
        return [p for p in paris if usage[p["match_id"]] < max_cm]

    def en_euros(c: dict | None) -> dict | None:
        """Mise, gain potentiel et espérance en euros pour la mise habituelle."""
        if c and "cote_totale" in c:
            c["mise"] = mise
            c["gain_potentiel"] = round(mise * c["cote_totale"], 2)
            c["esperance_euros"] = round(mise * c["esperance"], 2)
        elif c:  # système : mise déjà répartie sur les combinaisons
            c["mise"] = c["mise_totale"]
            c["gain_potentiel"] = c["gain_tout_passe"]
            c["esperance_euros"] = round(c["mise_totale"] * c["esperance"], 2)
        return c

    def retenir(c: dict | None) -> dict | None:
        if c:
            for s in c["selections"]:
                usage[s["match_id"]] += 1
            if "cote_totale" in c:
                c["comparaison"] = comparaison(c["proba"], c["cote_totale"], len(c["selections"]), nb_comp)
        return en_euros(c)

    s = cc["securite"]
    cand_s = [p for p in tous if "SOLIDE" in p["etiquettes"] and not p["risque_surprise"]
              and s["cote_selection_min"] <= p["cote"] <= s["cote_selection_max"]]
    securite = retenir(chercher_combine(cand_s, s["cote_min"], s["cote_max"], s["max_selections"], "proba",
                                        cc["largeur_recherche"]))
    systeme = None
    if cc.get("systeme"):
        cand_y = [p for p in tous if "SOLIDE" in p["etiquettes"] or "VALUE" in p["etiquettes"]
                  or (p["ecart"] or 0) >= 0]
        systeme = retenir(chercher_systeme(libres(cand_y), cc["systeme"], mise))
    a = cc["audacieux"]
    cand_a = [p for p in tous
              if a["cote_selection_min"] <= p["cote"] <= a["cote_selection_max"]
              and ("VALUE" in p["etiquettes"] or "SOLIDE" in p["etiquettes"]
                   or (p["proba"] >= 0.5 and (p["ecart"] or 0) >= 0))]
    audacieux = retenir(chercher_combine(libres(cand_a), a["cote_min"], a["cote_max"], a["max_selections"],
                                         "esperance", cc["largeur_recherche"]))
    out = {"securite": securite, "systeme": systeme, "audacieux": audacieux}
    g = cc.get("gros_coup") or {}
    if g.get("actif"):
        # Combiné long assumé (8-10 matchs) : hors limite "2 combinés par match", le plus
        # probable possible dans la fourchette de cote, avec des paris qui tiennent la route.
        cand_g = [p for p in tous if g["cote_selection_min"] <= p["cote"] <= g["cote_selection_max"]
                  and p["proba"] >= g["proba_selection_min"] and (p["ecart"] or 0) >= -0.03]
        c = chercher_combine(cand_g, g["cote_min"], g["cote_max"], g["max_selections"], "proba",
                             cc["largeur_recherche"], min_sel=g["min_selections"])
        out["gros_coup"] = en_euros(c)
    return out


def analyser(donnees: dict, cfg: dict, maintenant: datetime, bilan: dict | None = None) -> dict:
    """Analyse complète du jour. `bilan` = history/bilan.json (catégories sous-performantes)."""
    corrections = (bilan or {}).get("corrections") or []
    analyses = [analyser_match(m, donnees, cfg, maintenant, corrections) for m in ordre_matchs(donnees, cfg)]
    analyses.sort(key=lambda a: (a["timestamp"], a["priorite"]))
    return {
        "date": donnees["date"],
        "genere_le": maintenant.isoformat(timespec="minutes"),
        "passages": donnees["passages"],
        "alertes": donnees["alertes"],
        "corrections": corrections,
        "bilan_resume": (bilan or {}).get("resume"),
        "nb_matchs": len(analyses),
        "nb_jouables": sum(a["jouable"] for a in analyses),
        "top_solides": top_solides(analyses, cfg),
        "top_value": top_value(analyses, cfg),
        "combines": combines(analyses, cfg),
        "matchs": analyses,
    }
