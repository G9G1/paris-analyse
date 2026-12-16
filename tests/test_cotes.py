"""Tests des cotes moyennes et du retrait de la marge."""

import pytest

from paris.cotes import cotes_moyennes, retirer_marge


def test_retrait_marge_1n2():
    probas, marges = retirer_marge({"1": 2.0, "N": 3.5, "2": 4.0})
    s = 1 / 2.0 + 1 / 3.5 + 1 / 4.0
    assert marges["1/N/2"] == pytest.approx(s - 1)  # ~3,6 % de marge
    assert probas["1"] + probas["N"] + probas["2"] == pytest.approx(1.0)
    assert probas["1"] == pytest.approx((1 / 2.0) / s)
    # La double chance est déduite du 1N2 sans marge
    assert probas["1N"] == pytest.approx(probas["1"] + probas["N"])
    assert probas["N2"] == pytest.approx(probas["N"] + probas["2"])


def test_cotes_justes_sans_marge():
    probas, marges = retirer_marge({"BTTS_oui": 2.0, "BTTS_non": 2.0})
    assert probas["BTTS_oui"] == pytest.approx(0.5)
    assert marges["BTTS_oui/BTTS_non"] == pytest.approx(0.0)


def test_plus_moins_par_ligne_et_complement_manquant():
    probas, _ = retirer_marge({"+2.5": 1.80, "-2.5": 2.00, "-3.5": 1.30})
    assert probas["+2.5"] + probas["-2.5"] == pytest.approx(1.0)
    assert "-3.5" not in probas  # pas de cote "+3,5" : marge impossible à retirer


def test_double_chance_seule():
    probas, marges = retirer_marge({"1N": 1.25, "12": 1.30, "N2": 1.90})
    assert probas["1N"] + probas["12"] + probas["N2"] == pytest.approx(2.0)
    assert marges["double_chance"] > 0


MARCHES = {"resultat": {"nom": "Match Winner", "id": 1}, "plus_moins": {"nom": "Goals Over/Under", "id": 5},
           "deux_marquent": {"nom": "Both Teams Score", "id": 8}, "double_chance": {"nom": "Double Chance", "id": 12}}


def test_cotes_moyennes_sur_les_bookmakers():
    reponse = [{"update": "2026-12-16T06:00:00+00:00", "bookmakers": [
        {"id": 8, "name": "Bet365", "bets": [
            {"id": 1, "name": "Match Winner", "values": [{"value": "Home", "odd": "1.60"}, {"value": "Draw", "odd": "4.00"},
                                                         {"value": "Away", "odd": "5.00"}]},
            {"id": 6, "name": "Goals Over/Under First Half", "values": [{"value": "Over 1.5", "odd": "3.00"}]},
            {"id": 5, "name": "Goals Over/Under", "values": [{"value": "Over 1.5", "odd": "1.20"}]}]},
        {"id": 4, "name": "Pinnacle", "bets": [
            {"id": 1, "name": "Match Winner", "values": [{"value": "Home", "odd": "1.70"}, {"value": "Draw", "odd": "3.80"},
                                                         {"value": "Away", "odd": "5.40"}]},
            {"id": 8, "name": "Both Teams Score", "values": [{"value": "Yes", "odd": "1.90"}, {"value": "No", "odd": "x"}]}]},
    ]}]
    c = cotes_moyennes(reponse, MARCHES)
    assert c["cotes"]["1"] == pytest.approx(1.65)
    assert c["nb_bookmakers"]["1"] == 2
    assert c["cotes"]["+1.5"] == pytest.approx(1.20)  # la 1re mi-temps est ignorée
    assert c["cotes"]["BTTS_oui"] == pytest.approx(1.90)
    assert "BTTS_non" not in c["cotes"]  # cote invalide ignorée
    assert c["maj"] == "2026-12-16T06:00:00+00:00"


def test_cotes_reponse_vide():
    assert cotes_moyennes([], MARCHES)["cotes"] == {}
