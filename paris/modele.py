"""Modèle de Poisson : forces d'attaque/défense -> buts attendus -> probabilités des marchés.

Principe (modèle de Maher simplifié) :
    force_attaque_dom = (buts marqués à domicile / match) / moyenne de buts à domicile
    force_defense_ext = (buts encaissés à l'extérieur / match) / moyenne de buts à domicile
    buts attendus dom = force_attaque_dom × force_defense_ext × moyenne domicile
(et symétriquement pour l'équipe à l'extérieur avec la moyenne extérieure).

Toutes les probabilités sont en temps réglementaire (90 min + arrêts de jeu).
"""

from __future__ import annotations

import math

# Codes de marchés utilisés partout dans l'outil.
MARCHES = ["1", "N", "2", "1N", "12", "N2", "+1.5", "+2.5", "-3.5", "BTTS_oui", "BTTS_non"]


def poisson(k: int, lam: float) -> float:
    """P(X = k) pour une loi de Poisson de paramètre lam."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * lam**k / math.factorial(k)


def matrice_scores(lam_dom: float, lam_ext: float, max_buts: int = 10) -> list[list[float]]:
    """m[i][j] = P(dom marque i ET ext marque j), buts indépendants.

    La masse au-delà de max_buts est négligeable (< 1e-4 pour lam < 4).
    """
    pd = [poisson(i, lam_dom) for i in range(max_buts + 1)]
    pe = [poisson(j, lam_ext) for j in range(max_buts + 1)]
    return [[pd[i] * pe[j] for j in range(max_buts + 1)] for i in range(max_buts + 1)]


def probas_marches(lam_dom: float, lam_ext: float, max_buts: int = 10) -> dict[str, float]:
    """Probabilités de tous les marchés suivis à partir des buts attendus."""
    m = matrice_scores(lam_dom, lam_ext, max_buts)
    total = sum(sum(ligne) for ligne in m)  # ~1, on renormalise par sécurité
    p1 = pn = p2 = 0.0
    tot_buts = [0.0] * (2 * max_buts + 1)
    btts = 0.0
    for i, ligne in enumerate(m):
        for j, p in enumerate(ligne):
            if i > j:
                p1 += p
            elif i == j:
                pn += p
            else:
                p2 += p
            tot_buts[i + j] += p
            if i > 0 and j > 0:
                btts += p
    p1, pn, p2, btts = p1 / total, pn / total, p2 / total, btts / total
    moins_de = lambda n: sum(tot_buts[: n + 1]) / total  # P(total <= n)
    return {
        "1": p1, "N": pn, "2": p2,
        "1N": p1 + pn, "12": p1 + p2, "N2": pn + p2,
        "+1.5": 1 - moins_de(1),
        "+2.5": 1 - moins_de(2),
        "-3.5": moins_de(3),
        "BTTS_oui": btts,
        "BTTS_non": 1 - btts,
    }


# ---------------------------------------------------------------------------
#  Stats d'équipe et buts attendus
# ---------------------------------------------------------------------------

def stats_depuis_classement(entree: dict) -> dict:
    """Convertit une ligne de /standings en stats normalisées."""
    def bloc(cle: str) -> dict:
        b = entree.get(cle) or {}
        g = b.get("goals") or {}
        return {"j": b.get("played") or 0, "bp": g.get("for") or 0, "bc": g.get("against") or 0,
                "v": b.get("win") or 0, "n": b.get("draw") or 0, "d": b.get("lose") or 0}
    return {
        "source": "classement",
        "rang": entree.get("rank"),
        "points": entree.get("points"),
        "forme": entree.get("form"),
        "dom": bloc("home"), "ext": bloc("away"), "total": bloc("all"),
    }


def stats_depuis_predictions(equipe: dict) -> dict | None:
    """Stats de la saison dans la compétition, lues dans predictions.teams.home/away.league.

    Renvoie None si l'équipe n'a encore joué aucun match dans cette compétition.
    """
    lg = equipe.get("league") or {}
    fx = lg.get("fixtures") or {}
    joues = fx.get("played") or {}
    if not joues.get("total"):
        return None
    gf = ((lg.get("goals") or {}).get("for") or {}).get("total") or {}
    ga = ((lg.get("goals") or {}).get("against") or {}).get("total") or {}
    def bloc(cle: str) -> dict:
        return {"j": joues.get(cle) or 0, "bp": gf.get(cle) or 0, "bc": ga.get(cle) or 0,
                "v": (fx.get("wins") or {}).get(cle) or 0,
                "n": (fx.get("draws") or {}).get(cle) or 0,
                "d": (fx.get("loses") or {}).get(cle) or 0}
    return {"source": "predictions", "rang": None, "points": None, "forme": lg.get("form"),
            "dom": bloc("home"), "ext": bloc("away"), "total": bloc("total")}


def moyennes_ligue(classement: list[dict]) -> dict | None:
    """Moyenne de buts par match à domicile et à l'extérieur sur tout le classement."""
    bp_dom = j_dom = bp_ext = j_ext = 0
    for e in classement:
        s = stats_depuis_classement(e)
        bp_dom += s["dom"]["bp"]; j_dom += s["dom"]["j"]
        bp_ext += s["ext"]["bp"]; j_ext += s["ext"]["j"]
    if j_dom == 0 or j_ext == 0:
        return None
    return {"dom": bp_dom / j_dom, "ext": bp_ext / j_ext}


def _lisse(total_buts: float, matchs: int, moyenne: float, k: float) -> float:
    """Moyenne par match "tirée" vers la moyenne de la ligue (k matchs fictifs)."""
    return (total_buts + k * moyenne) / (matchs + k)


def buts_attendus_saison(stats_dom: dict, stats_ext: dict, moy: dict, lissage: float = 3) -> tuple[float, float]:
    """Buts attendus (dom, ext) à partir des stats domicile de l'un et extérieur de l'autre."""
    md, me = moy["dom"], moy["ext"]
    d, e = stats_dom["dom"], stats_ext["ext"]
    attaque_dom = _lisse(d["bp"], d["j"], md, lissage) / md
    defense_ext = _lisse(e["bc"], e["j"], md, lissage) / md
    attaque_ext = _lisse(e["bp"], e["j"], me, lissage) / me
    defense_dom = _lisse(d["bc"], d["j"], me, lissage) / me
    return attaque_dom * defense_ext * md, attaque_ext * defense_dom * me


def buts_attendus_forme(pred_dom: dict, pred_ext: dict, min_matchs: int = 3) -> tuple[float, float] | None:
    """Buts attendus d'après les 5 derniers matchs (predictions.teams.X.last_5)."""
    def moy(eq: dict, cle: str) -> float | None:
        l5 = eq.get("last_5") or {}
        if (l5.get("played") or 0) < min_matchs:
            return None
        try:
            return float(((l5.get("goals") or {}).get(cle) or {}).get("average"))
        except (TypeError, ValueError):
            return None
    bp_d, bc_d, bp_e, bc_e = moy(pred_dom, "for"), moy(pred_dom, "against"), moy(pred_ext, "for"), moy(pred_ext, "against")
    if None in (bp_d, bc_d, bp_e, bc_e):
        return None
    return max((bp_d + bc_e) / 2, 0.15), max((bp_e + bc_d) / 2, 0.15)


def malus_absences(absents: list[dict], cfg: dict) -> float:
    """Coefficient multiplicatif (<= 1) appliqué aux buts attendus d'une équipe.

    L'API ne dit pas si un joueur est titulaire : on compte les absents
    ("Missing Fixture") et les incertains ("Questionable"), avec un malus plus
    fort pour les joueurs listés dans config.yaml (joueurs_cles).
    """
    cles = {n.lower() for n in cfg.get("joueurs_cles") or []}
    malus = 0.0
    for a in absents:
        nom = (a.get("nom") or "").lower()
        if nom in cles:
            malus += cfg.get("malus_joueur_cle", 0.07)
        elif a.get("type") == "Questionable":
            malus += cfg.get("malus_incertain", 0.015)
        else:
            malus += cfg.get("malus_par_absent", 0.03)
    return 1 - min(malus, cfg.get("malus_max", 0.15))
