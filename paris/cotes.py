"""Cotes : moyenne des bookmakers et probabilités implicites sans la marge.

La somme des probabilités implicites (1/cote) d'un marché dépasse 100 % : l'excédent
est la marge du bookmaker. On la retire par normalisation proportionnelle :
    p_juste(issue) = (1/cote) / somme(1/cote des issues du marché)
"""

from __future__ import annotations

from statistics import mean

# (code de marché interne) <- (marché API, valeur API)
CORRESPONDANCE = {
    ("resultat", "Home"): "1",
    ("resultat", "Draw"): "N",
    ("resultat", "Away"): "2",
    ("double_chance", "Home/Draw"): "1N",
    ("double_chance", "Home/Away"): "12",
    ("double_chance", "Draw/Away"): "N2",
    ("plus_moins", "Over 1.5"): "+1.5",
    ("plus_moins", "Under 1.5"): "-1.5",
    ("plus_moins", "Over 2.5"): "+2.5",
    ("plus_moins", "Under 2.5"): "-2.5",
    ("plus_moins", "Over 3.5"): "+3.5",
    ("plus_moins", "Under 3.5"): "-3.5",
    ("deux_marquent", "Yes"): "BTTS_oui",
    ("deux_marquent", "No"): "BTTS_non",
}

# Groupes d'issues complémentaires sur lesquels on retire la marge.
GROUPES = [("1", "N", "2"), ("+1.5", "-1.5"), ("+2.5", "-2.5"), ("+3.5", "-3.5"), ("BTTS_oui", "BTTS_non")]


def _marche_de(bet: dict, marches_cfg: dict) -> str | None:
    """Identifie le marché par son nom exact, sinon par son id."""
    for cle, m in marches_cfg.items():
        if bet.get("name") == m.get("nom"):
            return cle
    for cle, m in marches_cfg.items():
        if bet.get("id") == m.get("id"):
            return cle
    return None


GROUPES_COTES = GROUPES + [("1N", "12", "N2")]


def cotes_moyennes(reponse_odds: list[dict], marches_cfg: dict, prefere: str | None = None) -> dict:
    """Cote de chaque issue à partir de la réponse /odds (API-Football, jamais le site du bookmaker).

    Par défaut : moyenne de tous les bookmakers. Si `prefere` (ex. "Betclic") fait partie des
    bookmakers fournis par l'API, on prend SA cote, groupe d'issues par groupe d'issues (1/N/2,
    chaque ligne de buts…) pour que la marge retirée reste celle d'un seul bookmaker.

    Renvoie {"cotes": {code: cote}, "source": {code: "Betclic"|"moyenne"},
             "nb_bookmakers": {code: n}, "bookmakers": [noms], "maj": date}.
    """
    valeurs: dict[str, list[float]] = {}
    du_prefere: dict[str, float] = {}
    noms: set[str] = set()
    maj = None
    for item in reponse_odds or []:
        maj = item.get("update") or maj
        for bk in item.get("bookmakers") or []:
            nom = str(bk.get("name") or "")
            noms.add(nom)
            est_prefere = bool(prefere) and prefere.lower() in nom.lower()
            for bet in bk.get("bets") or []:
                marche = _marche_de(bet, marches_cfg)
                if not marche:
                    continue
                for v in bet.get("values") or []:
                    code = CORRESPONDANCE.get((marche, str(v.get("value"))))
                    try:
                        cote = float(v.get("odd"))
                    except (TypeError, ValueError):
                        continue
                    if code and cote > 1.0:
                        valeurs.setdefault(code, []).append(cote)
                        if est_prefere:
                            du_prefere[code] = cote
    cotes = {c: round(mean(l), 3) for c, l in valeurs.items()}
    source = {c: "moyenne" for c in cotes}
    for groupe in GROUPES_COTES:
        if all(c in du_prefere for c in groupe):
            for c in groupe:
                cotes[c], source[c] = du_prefere[c], prefere
    return {
        "cotes": cotes,
        "source": source,
        "nb_bookmakers": {c: len(l) for c, l in valeurs.items()},
        "bookmakers": sorted(noms),
        "maj": maj,
    }


def retirer_marge(cotes: dict[str, float]) -> tuple[dict[str, float], dict[str, float]]:
    """Probabilités "justes" de chaque issue + marge de chaque groupe.

    - 1N2, plus/moins (par ligne) et "les 2 marquent" : normalisation du groupe.
    - Double chance : déduite du 1N2 sans marge si dispo (1N = p1 + pN…), sinon
      normalisation des trois cotes à une somme de 2 (chaque issue est comptée 2 fois).
    Une issue dont le complément manque n'a pas de probabilité juste.
    """
    probas: dict[str, float] = {}
    marges: dict[str, float] = {}
    for groupe in GROUPES:
        if all(c in cotes for c in groupe):
            impl = {c: 1 / cotes[c] for c in groupe}
            s = sum(impl.values())
            marges["/".join(groupe)] = s - 1
            for c in groupe:
                probas[c] = impl[c] / s
    if all(c in probas for c in ("1", "N", "2")):
        probas["1N"] = probas["1"] + probas["N"]
        probas["12"] = probas["1"] + probas["2"]
        probas["N2"] = probas["N"] + probas["2"]
    elif all(c in cotes for c in ("1N", "12", "N2")):
        impl = {c: 1 / cotes[c] for c in ("1N", "12", "N2")}
        s = sum(impl.values())
        marges["double_chance"] = s / 2 - 1
        for c in impl:
            probas[c] = 2 * impl[c] / s
    return probas, marges
