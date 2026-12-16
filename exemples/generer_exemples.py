"""Génère les réponses API d'exemple (format identique à l'API-Football v3, vérifié le 16/12/2026).

Les chiffres sont inventés mais réalistes. Lancer : python exemples/generer_exemples.py
Les JSON produits servent au mode --dry-run et aux tests.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
DATE = "2026-12-19"
rnd = random.Random(42)

LIGUES = {
    61: ("Ligue 1", "France"), 62: ("Ligue 2", "France"), 39: ("Premier League", "England"),
    140: ("La Liga", "Spain"), 135: ("Serie A", "Italy"), 78: ("Bundesliga", "Germany"),
    66: ("Coupe de France", "France"), 136: ("Serie B", "Italy"), 307: ("Pro League", "Saudi-Arabia"),
    143: ("Copa del Rey", "Spain"), 435: ("Primera División RFEF - Group 1", "Spain"),
    253: ("Major League Soccer", "USA"),  # hors config : doit être filtrée
}
COUPES = {66, 143}

# Équipe : (id, nom, (j_dom, bp_dom, bc_dom), (j_ext, bp_ext, bc_ext), forme saison, last_5 (bp, bc))
EQ = {
    "ARS": (42, "Arsenal", (8, 19, 5), (8, 13, 6), "WWDWWLWWDW", (11, 3)),
    "EVE": (45, "Everton", (8, 9, 10), (8, 6, 14), "LDLWLDLLDW", (4, 9)),
    "BAY": (157, "Bayern München", (7, 25, 6), (7, 18, 8), "WWWWDWWWLW", (15, 4)),
    "MAI": (164, "FSV Mainz 05", (7, 8, 11), (7, 6, 13), "LLDWLDLDLW", (5, 10)),
    "LEN": (116, "Lens", (8, 14, 7), (8, 10, 9), "WDWLWWDLWD", (8, 5)),
    "NAN": (83, "Nantes", (8, 9, 10), (8, 6, 12), "DLLDWLDLDL", (5, 8)),
    "RMA": (541, "Real Madrid", (8, 21, 6), (8, 16, 7), "WWDWWWLWWW", (12, 4)),
    "GET": (546, "Getafe", (8, 7, 7), (8, 5, 10), "DLDWDLLDDL", (3, 6)),
    "INT": (505, "Inter", (8, 18, 6), (8, 14, 8), "WWWDWLWWDW", (10, 4)),
    "LAZ": (487, "Lazio", (8, 12, 9), (8, 10, 11), "WLDWLWDWLD", (7, 7)),
    "PSG": (85, "Paris Saint Germain", (8, 22, 6), (8, 17, 9), "WWWDWWWLWW", (13, 5)),
    "LYO": (80, "Lyon", (8, 15, 9), (8, 11, 11), "WDLWWDLWDW", (9, 8)),
    "ASSE": (1063, "Saint Etienne", (8, 15, 7), (8, 9, 10), "WWDLWDWWLD", (8, 6)),
    "RED": (1301, "Red Star FC 93", (8, 9, 10), (8, 8, 12), "LDWLDDLWLD", (6, 8)),
    "REN": (94, "Rennes", (0, 0, 0), (0, 0, 0), None, None),
    "BRE": (106, "Stade Brestois 29", (0, 0, 0), (0, 0, 0), None, None),
    "SAM": (498, "Sampdoria", (8, 9, 9), (8, 8, 10), "DLWDLDWLDD", (5, 6)),
    "BAR": (497, "Bari", (8, 8, 8), (8, 7, 9), "LDDWLDLWDD", (4, 5)),
    "NAS": (2939, "Al-Nassr", (7, 19, 6), (8, 14, 9), "WWWWLWDWWW", (10, 7)),
    "FAY": (2944, "Al-Fayha", (8, 15, 13), (7, 5, 11), "LLDWDLDDLL", (10, 7)),
    "LAG": (1605, "Los Angeles Galaxy", (8, 12, 10), (8, 9, 12), "WDLWD", (6, 7)),
    "SEA": (1595, "Seattle Sounders", (8, 13, 8), (8, 10, 11), "DWLWD", (7, 6)),
    # Coupe du Roi : Ourense (3e division) reçoit l'Atlético (favori, D1)
    "OUR": (5301, "Ourense CF", (1, 2, 0), (1, 1, 1), "WW", (8, 4)),
    "ATM": (530, "Atletico Madrid", (0, 0, 0), (1, 3, 0), "W", (10, 4)),
    "SEV": (536, "Sevilla", (8, 10, 9), (8, 8, 11), "DLWDL", (6, 7)),
    "PON": (5302, "Pontevedra", (8, 9, 9), (8, 7, 10), "DWLDL", (5, 6)),
}

# (id, ligue, heure, dom, ext, tour, statut matin, statut soir, score soir, % predictions)
MATCHS = [
    (1500001, 39, "13:30", "ARS", "EVE", "Regular Season - 17", "NS", "FT", (2, 0), ("70%", "20%", "10%")),
    (1500002, 62, "15:00", "ASSE", "RED", "Regular Season - 17", "NS", "2H", (1, 1), ("50%", "30%", "20%")),
    (1500003, 78, "15:30", "BAY", "MAI", "Regular Season - 15", "NS", "FT", (4, 1), ("80%", "10%", "10%")),
    (1500004, 307, "16:00", "NAS", "FAY", "Regular Season - 12", "NS", "FT", (3, 1), ("60%", "25%", "15%")),
    (1500005, 61, "17:00", "LEN", "NAN", "Regular Season - 16", "NS", "1H", (0, 0), ("50%", "30%", "20%")),
    (1500006, 140, "18:30", "RMA", "GET", "Regular Season - 17", "NS", "NS", None, ("75%", "15%", "10%")),
    (1500007, 135, "20:45", "INT", "LAZ", "Regular Season - 16", "NS", "NS", None, ("55%", "25%", "20%")),
    (1500008, 61, "21:00", "PSG", "LYO", "Regular Season - 16", "NS", "NS", None, ("60%", "20%", "20%")),
    (1500009, 66, "21:00", "REN", "BRE", "Round of 64", "NS", "NS", None, ("50%", "50%", "0%")),
    (1500010, 136, "14:00", "SAM", "BAR", "Regular Season - 17", "PST", "PST", None, ("40%", "35%", "25%")),
    (1500011, 253, "20:00", "LAG", "SEA", "Regular Season - 30", "NS", "NS", None, ("45%", "25%", "30%")),
    (1500012, 143, "19:00", "OUR", "ATM", "Round of 32", "NS", "NS", None, ("15%", "25%", "60%")),
]

# Scores finaux (suivi des résultats) : (statut, score à 90 min, score final).
# Rennes - Brest : 1-1 à la 90e puis 2-1 en prolongation -> pour un pari "t. rég", c'est un NUL.
FINAL = {1500001: ("FT", (2, 0), (2, 0)), 1500002: ("FT", (1, 1), (1, 1)), 1500003: ("FT", (4, 1), (4, 1)),
         1500004: ("FT", (3, 1), (3, 1)), 1500005: ("FT", (0, 1), (0, 1)), 1500006: ("FT", (3, 0), (3, 0)),
         1500007: ("FT", (1, 1), (1, 1)), 1500008: ("FT", (2, 1), (2, 1)), 1500009: ("AET", (1, 1), (2, 1)),
         1500010: ("PST", None, None), 1500011: ("FT", (2, 2), (2, 2)), 1500012: ("FT", (1, 0), (1, 0))}

# Matchs de championnat de la veille (18/12) : nourrissent la mémoire des équipes
# (division, onze habituel) pour repérer la rotation de l'Atlético en coupe.
VEILLE = [(1499901, 140, "ATM", "SEV", (2, 0)), (1499902, 435, "PON", "OUR", (0, 1))]

STATUT_LONG = {"NS": "Not Started", "FT": "Match Finished", "1H": "First Half", "2H": "Second Half",
               "PST": "Match Postponed", "AET": "Match Finished After Extra Time"}


def enveloppe(get: str, parametres: dict, reponse: list) -> dict:
    return {"get": get, "parameters": parametres, "errors": [], "results": len(reponse),
            "paging": {"current": 1, "total": 1}, "response": reponse}


def fixture(m: tuple, soir: bool, final: bool = False, jour: str = DATE) -> dict:
    fid, lid, heure, d, e, tour, st_m, st_s, score, _ = m
    st = st_s if soir else st_m
    h, mi = map(int, heure.split(":"))
    ts = 1797638400 + (h - 1) * 3600 + mi * 60  # 19/12/2026 00:00 UTC + heure Paris (UTC+1)
    buts = score if (soir and score) else (None, None)
    ft = (None, None)
    if final:
        st, ft, fin = FINAL[fid]
        ft, buts = ft or (None, None), fin or (None, None)
    return {
        "fixture": {"id": fid, "referee": None, "timezone": "Europe/Paris",
                    "date": f"{jour}T{heure}:00+01:00", "timestamp": ts,
                    "periods": {"first": None, "second": None},
                    "venue": {"id": None, "name": None, "city": None},
                    "status": {"long": STATUT_LONG[st], "short": st,
                               "elapsed": 90 if st == "FT" else (60 if st == "2H" else (20 if st == "1H" else None)),
                               "extra": None}},
        "league": {"id": lid, "name": LIGUES[lid][0], "country": LIGUES[lid][1], "logo": "", "flag": "",
                   "season": 2026, "round": tour, "standings": lid not in COUPES},
        "teams": {"home": {"id": EQ[d][0], "name": EQ[d][1], "logo": "", "winner": None},
                  "away": {"id": EQ[e][0], "name": EQ[e][1], "logo": "", "winner": None}},
        "goals": {"home": buts[0], "away": buts[1]},
        "score": {"halftime": {"home": None, "away": None}, "fulltime": {"home": ft[0], "away": ft[1]},
                  "extratime": {"home": None, "away": None}, "penalty": {"home": None, "away": None}},
    }


def stats_equipe(code: str) -> dict:
    tid, nom, dom, ext, forme, l5 = EQ[code]
    jd, bpd, bcd = dom
    je, bpe, bce = ext
    tot = lambda a, b: a + b
    moy = lambda b, j: f"{b / j:.1f}" if j else "0.0"
    v = forme.count("W") if forme else 0
    n = forme.count("D") if forme else 0
    dd = forme.count("L") if forme else 0
    return {
        "id": tid, "name": nom, "logo": "",
        "last_5": {"played": 5 if l5 else 0, "form": f"{rnd.randint(30, 90)}%" if l5 else "0%",
                   "att": "60%", "def": "50%",
                   "goals": {"for": {"total": l5[0] if l5 else 0, "average": moy(l5[0], 5) if l5 else "0.0"},
                             "against": {"total": l5[1] if l5 else 0, "average": moy(l5[1], 5) if l5 else "0.0"}}},
        "league": {
            "form": forme,
            "fixtures": {"played": {"home": jd, "away": je, "total": tot(jd, je)},
                         "wins": {"home": v // 2, "away": v - v // 2, "total": v},
                         "draws": {"home": n // 2, "away": n - n // 2, "total": n},
                         "loses": {"home": dd // 2, "away": dd - dd // 2, "total": dd}},
            "goals": {"for": {"total": {"home": bpd, "away": bpe, "total": bpd + bpe},
                              "average": {"home": moy(bpd, jd), "away": moy(bpe, je), "total": moy(bpd + bpe, jd + je)}},
                      "against": {"total": {"home": bcd, "away": bce, "total": bcd + bce},
                                  "average": {"home": moy(bcd, jd), "away": moy(bce, je), "total": moy(bcd + bce, jd + je)}}},
        },
    }


def prediction(m: tuple) -> dict:
    fid, lid, heure, d, e, tour, *_, pct = m
    h2h = []
    for k in range(5):
        a, b = (d, e) if k % 2 == 0 else (e, d)
        h2h.append({
            "fixture": {"id": 1400000 + fid % 1000 * 10 + k, "date": f"{2026 - k // 2}-0{3 + k}-1{k}T19:00:00+00:00",
                        "status": {"short": "FT"}},
            "league": {"id": lid, "name": LIGUES[lid][0], "season": 2026 - k // 2},
            "teams": {"home": {"id": EQ[a][0], "name": EQ[a][1]}, "away": {"id": EQ[b][0], "name": EQ[b][1]}},
            "goals": {"home": rnd.randint(0, 3), "away": rnd.randint(0, 2)},
        })
    return {
        "predictions": {"winner": {"id": EQ[d][0], "name": EQ[d][1], "comment": "Win or draw"},
                        "win_or_draw": True, "under_over": "-3.5", "goals": {"home": "-2.5", "away": "-1.5"},
                        "advice": f"Double chance : {EQ[d][1]} or draw",
                        "percent": {"home": pct[0], "draw": pct[1], "away": pct[2]}},
        "league": {"id": lid, "name": LIGUES[lid][0], "country": LIGUES[lid][1], "season": 2026},
        "teams": {"home": stats_equipe(d), "away": stats_equipe(e)},
        "comparison": {"form": {"home": "60%", "away": "40%"}, "att": {"home": "60%", "away": "40%"},
                       "def": {"home": "55%", "away": "45%"}, "poisson_distribution": {"home": "60%", "away": "40%"},
                       "h2h": {"home": "55%", "away": "45%"}, "goals": {"home": "58%", "away": "42%"},
                       "total": {"home": "58.0%", "away": "42.0%"}},
        "h2h": h2h,
    }


def poisson(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def odds(m: tuple, lam_d: float, lam_e: float) -> dict:
    """Cotes de 3 bookmakers construites depuis un Poisson "marché" + marge ~6 % + bruit."""
    p = {"1": 0, "N": 0, "2": 0, "btts": 0}
    tot = [0.0] * 21
    for i in range(11):
        for j in range(11):
            q = poisson(i, lam_d) * poisson(j, lam_e)
            p["1" if i > j else ("N" if i == j else "2")] += q
            tot[i + j] += q
            if i and j:
                p["btts"] += q
    o15, o25, o35 = 1 - sum(tot[:2]), 1 - sum(tot[:3]), 1 - sum(tot[:4])
    bookmakers = []
    for bid, nom in ((8, "Bet365"), (4, "Pinnacle"), (11, "1xBet")):
        marge = rnd.uniform(1.04, 1.08)
        c = lambda q: f"{max(1.01, 1 / (q * marge) * rnd.uniform(0.97, 1.03)):.2f}"
        bookmakers.append({"id": bid, "name": nom, "bets": [
            {"id": 1, "name": "Match Winner", "values": [
                {"value": "Home", "odd": c(p["1"])}, {"value": "Draw", "odd": c(p["N"])}, {"value": "Away", "odd": c(p["2"])}]},
            {"id": 5, "name": "Goals Over/Under", "values": [
                {"value": "Over 1.5", "odd": c(o15)}, {"value": "Under 1.5", "odd": c(1 - o15)},
                {"value": "Over 2.5", "odd": c(o25)}, {"value": "Under 2.5", "odd": c(1 - o25)},
                {"value": "Over 3.5", "odd": c(o35)}, {"value": "Under 3.5", "odd": c(1 - o35)}]},
            {"id": 8, "name": "Both Teams Score", "values": [
                {"value": "Yes", "odd": c(p["btts"])}, {"value": "No", "odd": c(1 - p["btts"])}]},
            {"id": 12, "name": "Double Chance", "values": [
                {"value": "Home/Draw", "odd": c(p["1"] + p["N"])}, {"value": "Home/Away", "odd": c(p["1"] + p["2"])},
                {"value": "Draw/Away", "odd": c(p["N"] + p["2"])}]},
            {"id": 6, "name": "Goals Over/Under First Half", "values": [{"value": "Over 0.5", "odd": "1.40"}]},
        ]})
    return {"league": {"id": m[1], "season": 2026}, "fixture": {"id": m[0], "timezone": "UTC", "date": f"{DATE}T{m[2]}:00+01:00"},
            "update": f"{DATE}T06:00:00+00:00", "bookmakers": bookmakers}


# Buts attendus "du marché" pour chaque match (volontairement un peu différents du modèle).
MARCHE = {1500001: (2.0, 0.8), 1500002: (1.5, 1.0), 1500003: (3.0, 0.9), 1500004: (2.2, 1.0),
          1500005: (1.5, 1.0), 1500006: (2.4, 0.7), 1500007: (1.7, 1.1), 1500008: (2.3, 1.2),
          1500009: (1.4, 1.1), 1500011: (1.5, 1.3), 1500012: (0.8, 1.9)}


def ecrire(nom: str, data: dict) -> None:
    (DOSSIER / nom).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    params = {"date": DATE, "timezone": "Europe/Paris"}
    ecrire("fixtures.json", enveloppe("fixtures", params, [fixture(m, False) for m in MATCHS]))
    ecrire("fixtures_soir.json", enveloppe("fixtures", params, [fixture(m, True) for m in MATCHS]))
    for m in MATCHS:
        ecrire(f"predictions_{m[0]}.json", enveloppe("predictions", {"fixture": str(m[0])}, [prediction(m)]))
        if m[0] in MARCHE:
            ecrire(f"odds_{m[0]}.json", enveloppe("odds", {"fixture": str(m[0])}, [odds(m, *MARCHE[m[0]])]))
    blesses = [
        (1500008, "PSG", "Ousmane Dembélé", "Missing Fixture", "Hamstring Injury"),
        (1500008, "PSG", "Marquinhos", "Questionable", "Knock"),
        (1500008, "LYO", "Corentin Tolisso", "Missing Fixture", "Suspended"),
        (1500007, "LAZ", "Mattia Zaccagni", "Missing Fixture", "Muscle Injury"),
        (1500007, "LAZ", "Nicolò Rovella", "Missing Fixture", "Knee Injury"),
        (1500006, "GET", "Mauro Arambarri", "Missing Fixture", "Red Card"),
    ]
    rep = [{"player": {"id": 1000 + i, "name": n, "photo": "", "type": t, "reason": r},
            "team": {"id": EQ[eq][0], "name": EQ[eq][1], "logo": ""},
            "fixture": {"id": fid, "timezone": "Europe/Paris", "date": f"{DATE}T21:00:00+01:00", "timestamp": 0},
            "league": {"id": 61, "season": 2026, "name": "", "country": "", "logo": "", "flag": ""}}
           for i, (fid, eq, n, t, r) in enumerate(blesses)]
    ecrire("injuries.json", enveloppe("injuries", params, rep))
    compo = lambda code, form, joueurs: {
        "team": {"id": EQ[code][0], "name": EQ[code][1], "logo": "", "colors": None},
        "coach": {"id": 1, "name": "Entraîneur " + EQ[code][1], "photo": ""}, "formation": form,
        "startXI": [{"player": {"id": i, "name": j, "number": i, "pos": "M", "grid": None}} for i, j in enumerate(joueurs, 1)],
        "substitutes": []}
    ecrire("lineups_1500006.json", enveloppe("fixtures/lineups", {"fixture": "1500006"}, [
        compo("RMA", "4-3-3", ["Courtois", "Carvajal", "Militão", "Rüdiger", "Mendy", "Valverde", "Tchouaméni",
                               "Bellingham", "Rodrygo", "Mbappé", "Vinícius Júnior"]),
        compo("GET", "5-3-2", ["Soria", "Iglesias", "Djené", "Duarte", "Alderete", "Diego Rico", "Milla",
                               "Uche", "Maksimović", "Mayoral", "Sola"])]))

    # --- Coupe du Roi : onze habituel de l'Atlético (veille) puis grosse rotation en coupe.
    # Les ids de joueurs servent à la comparaison (100+ = Atlético, 200+ = Ourense).
    def compo_ids(code: str, form: str, joueurs: list[tuple[int, str]]) -> dict:
        c = compo(code, form, [])
        c["startXI"] = [{"player": {"id": i, "name": n, "number": None, "pos": "M", "grid": None}} for i, n in joueurs]
        return c
    atm_habituel = [(101, "Oblak"), (102, "Llorente"), (103, "Le Normand"), (104, "Giménez"), (105, "Hancko"),
                    (106, "Koke"), (107, "Barrios"), (108, "Simeone"), (109, "Baena"), (110, "Griezmann"),
                    (111, "Julián Álvarez")]
    # 5 habituels + 6 remplaçants
    atm_coupe = [(103, "Le Normand"), (104, "Giménez"), (106, "Koke"), (110, "Griezmann"), (111, "Julián Álvarez"),
                 (121, "Musso"), (122, "Molina"), (123, "Lenglet"), (124, "Gallagher"), (125, "Raspadori"),
                 (126, "Sørloth")]
    our = [(200 + i, f"Joueur Ourense {i}") for i in range(1, 12)]
    sev = [(300 + i, f"Joueur Sevilla {i}") for i in range(1, 12)]
    pon = [(400 + i, f"Joueur Pontevedra {i}") for i in range(1, 12)]
    ecrire("lineups_1500012.json", enveloppe("fixtures/lineups", {"fixture": "1500012"}, [
        compo_ids("OUR", "4-4-2", our[:9] + [(212, "Joueur Ourense 12"), (213, "Joueur Ourense 13")]),
        compo_ids("ATM", "4-4-2", atm_coupe)]))
    ecrire("lineups_1499901.json", enveloppe("fixtures/lineups", {"fixture": "1499901"}, [
        compo_ids("ATM", "4-4-2", atm_habituel), compo_ids("SEV", "4-3-3", sev)]))
    ecrire("lineups_1499902.json", enveloppe("fixtures/lineups", {"fixture": "1499902"}, [
        compo_ids("PON", "4-4-2", pon), compo_ids("OUR", "4-4-2", our)]))

    # --- Résultats de la veille (championnat) et scores finaux du jour (suivi).
    veille = "2026-12-18"
    rep = []
    for fid, lid, d, e, score in VEILLE:
        f = fixture((fid, lid, "20:00", d, e, "Regular Season - 16", "FT", "FT", score, None), soir=True, jour=veille)
        f["score"]["fulltime"] = {"home": score[0], "away": score[1]}
        rep.append(f)
    ecrire(f"fixtures_{veille}.json", enveloppe("fixtures", {"date": veille, "timezone": "Europe/Paris"}, rep))
    ecrire("fixtures_final.json", enveloppe("fixtures", params, [fixture(m, True, final=True) for m in MATCHS]))

    # --- Division des équipes de coupe absentes des matchs de la veille (/leagues?team=ID).
    for code, lid in (("REN", 61), ("BRE", 61)):
        ecrire(f"leagues_team_{EQ[code][0]}.json", enveloppe("leagues", {"team": str(EQ[code][0]), "current": "true"}, [
            {"league": {"id": lid, "name": "Ligue 1", "type": "League", "logo": ""}, "country": {"name": "France"}},
            {"league": {"id": 66, "name": "Coupe de France", "type": "Cup", "logo": ""}, "country": {"name": "France"}}]))

    ligues = []
    for lid, (nom, pays) in LIGUES.items():
        ligues.append({"league": {"id": lid, "name": nom, "type": "Cup" if lid in COUPES else "League", "logo": ""},
                       "country": {"name": pays, "code": None, "flag": ""},
                       "seasons": [{"year": 2026, "current": True, "coverage": {
                           "standings": lid not in COUPES, "odds": True, "predictions": True, "injuries": True}}]})
    ecrire("leagues.json", enveloppe("leagues", {"current": "true"}, ligues))
    print(f"Exemples générés dans {DOSSIER}")


if __name__ == "__main__":
    main()
