"""Tests du modèle de Poisson."""

import math

import pytest

from paris import modele


def test_poisson_somme_a_un():
    assert sum(modele.poisson(k, 1.7) for k in range(30)) == pytest.approx(1.0)
    assert modele.poisson(0, 0) == 1.0


def test_valeurs_connues():
    # Total de buts ~ Poisson(1,5 + 1,2 = 2,7)
    p = modele.probas_marches(1.5, 1.2)
    e = math.exp(-2.7)
    assert p["+2.5"] == pytest.approx(1 - e * (1 + 2.7 + 2.7**2 / 2), abs=1e-4)
    assert p["+1.5"] == pytest.approx(1 - e * (1 + 2.7), abs=1e-4)
    assert p["-3.5"] == pytest.approx(e * (1 + 2.7 + 2.7**2 / 2 + 2.7**3 / 6), abs=1e-4)
    # Les deux marquent = (1 - P(dom 0)) × (1 - P(ext 0))
    assert p["BTTS_oui"] == pytest.approx((1 - math.exp(-1.5)) * (1 - math.exp(-1.2)), abs=1e-4)


def test_coherence_des_marches():
    p = modele.probas_marches(1.8, 0.9)
    assert p["1"] + p["N"] + p["2"] == pytest.approx(1.0)
    assert p["1N"] == pytest.approx(p["1"] + p["N"])
    assert p["12"] == pytest.approx(p["1"] + p["2"])
    assert p["N2"] == pytest.approx(p["N"] + p["2"])
    assert p["BTTS_oui"] + p["BTTS_non"] == pytest.approx(1.0)
    assert p["1"] > p["2"]  # le favori marque plus


def test_symetrie():
    p = modele.probas_marches(1.3, 1.3)
    assert p["1"] == pytest.approx(p["2"])


def _stats(jd, bpd, bcd, je, bpe, bce):
    return {"dom": {"j": jd, "bp": bpd, "bc": bcd}, "ext": {"j": je, "bp": bpe, "bc": bce}}


def test_equipes_moyennes_donnent_les_moyennes_de_la_ligue():
    moy = {"dom": 1.5, "ext": 1.2}
    # 10 matchs à domicile : 15 marqués, 12 encaissés = exactement la moyenne
    dom = _stats(10, 15, 12, 10, 12, 15)
    ext = _stats(10, 15, 12, 10, 12, 15)
    ld, le = modele.buts_attendus_saison(dom, ext, moy, lissage=3)
    assert ld == pytest.approx(1.5)
    assert le == pytest.approx(1.2)


def test_attaque_forte_et_lissage():
    moy = {"dom": 1.5, "ext": 1.2}
    fort = _stats(10, 30, 5, 10, 20, 8)      # 3 buts / match à domicile
    faible = _stats(10, 8, 20, 10, 6, 30)    # encaisse 3 / match à l'extérieur
    ld, le = modele.buts_attendus_saison(fort, faible, moy, lissage=0)
    assert ld == pytest.approx(3.0 * 3.0 / 1.5)  # att 2,0 × déf 2,0 × 1,5
    ld_lisse, _ = modele.buts_attendus_saison(fort, faible, moy, lissage=3)
    assert 1.5 < ld_lisse < ld  # le lissage rapproche de la moyenne
    # Aucun match joué : on retombe sur la moyenne
    vide = _stats(0, 0, 0, 0, 0, 0)
    assert modele.buts_attendus_saison(vide, vide, moy, 3) == pytest.approx((1.5, 1.2))


def test_stats_depuis_classement_et_moyennes():
    ligne = lambda r, hp, hf, ha, ap, af, aa: {
        "rank": r, "points": 30, "form": "WWDLW", "team": {"id": r},
        "all": {"played": hp + ap, "win": 5, "draw": 3, "lose": 2, "goals": {"for": hf + af, "against": ha + aa}},
        "home": {"played": hp, "win": 3, "draw": 1, "lose": 1, "goals": {"for": hf, "against": ha}},
        "away": {"played": ap, "win": 2, "draw": 2, "lose": 1, "goals": {"for": af, "against": aa}},
    }
    classement = [ligne(1, 5, 10, 4, 5, 6, 5), ligne(2, 5, 6, 7, 5, 5, 9)]
    s = modele.stats_depuis_classement(classement[0])
    assert s["rang"] == 1 and s["dom"] == {"j": 5, "bp": 10, "bc": 4, "v": 3, "n": 1, "d": 1}
    moy = modele.moyennes_ligue(classement)
    assert moy["dom"] == pytest.approx(16 / 10)
    assert moy["ext"] == pytest.approx(11 / 10)


def test_stats_depuis_predictions_format_reel():
    # Extrait au format réel de predictions.teams.home (réponse API du 16/12/2026)
    equipe = {"league": {"form": "LLDWD", "fixtures": {
        "played": {"home": 7, "away": 8, "total": 15}, "wins": {"home": 2, "away": 1, "total": 3},
        "draws": {"home": 3, "away": 2, "total": 5}, "loses": {"home": 2, "away": 5, "total": 7}},
        "goals": {"for": {"total": {"home": 15, "away": 5, "total": 20}},
                  "against": {"total": {"home": 13, "away": 11, "total": 24}}}}}
    s = modele.stats_depuis_predictions(equipe)
    assert s["dom"]["j"] == 7 and s["dom"]["bp"] == 15 and s["ext"]["bc"] == 11
    vide = {"league": {"fixtures": {"played": {"home": 0, "away": 0, "total": 0}}}}
    assert modele.stats_depuis_predictions(vide) is None


def test_buts_attendus_forme():
    d = {"last_5": {"played": 5, "goals": {"for": {"average": "2.0"}, "against": {"average": "1.0"}}}}
    e = {"last_5": {"played": 5, "goals": {"for": {"average": "1.0"}, "against": {"average": "2.0"}}}}
    assert modele.buts_attendus_forme(d, e) == pytest.approx((2.0, 1.0))
    assert modele.buts_attendus_forme(d, {"last_5": {"played": 0}}) is None


def test_malus_absences():
    cfg = {"malus_par_absent": 0.03, "malus_incertain": 0.015, "joueurs_cles": ["Star"],
           "malus_joueur_cle": 0.07, "malus_max": 0.15}
    assert modele.malus_absences([], cfg) == 1.0
    assert modele.malus_absences([{"nom": "A", "type": "Missing Fixture"}], cfg) == pytest.approx(0.97)
    assert modele.malus_absences([{"nom": "A", "type": "Questionable"}], cfg) == pytest.approx(0.985)
    assert modele.malus_absences([{"nom": "Star", "type": "Missing Fixture"}], cfg) == pytest.approx(0.93)
    beaucoup = [{"nom": str(i), "type": "Missing Fixture"} for i in range(20)]
    assert modele.malus_absences(beaucoup, cfg) == pytest.approx(0.85)  # plafonné
