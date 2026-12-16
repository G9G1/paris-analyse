"""Cote Betclic (fournie par API-Football) préférée à la moyenne des bookmakers."""

from paris.cotes import cotes_moyennes

MARCHES = {"resultat": {"nom": "Match Winner", "id": 1}, "plus_moins": {"nom": "Goals Over/Under", "id": 5}}


def bk(nom, h, d, a, over=None, under=None):
    bets = [{"id": 1, "name": "Match Winner", "values": [{"value": "Home", "odd": str(h)},
                                                          {"value": "Draw", "odd": str(d)},
                                                          {"value": "Away", "odd": str(a)}]}]
    if over:
        bets.append({"id": 5, "name": "Goals Over/Under", "values": [{"value": "Over 2.5", "odd": str(over)},
                                                                      {"value": "Under 2.5", "odd": str(under)}]})
    return {"name": nom, "bets": bets}


def test_betclic_prefere_par_groupe():
    rep = [{"update": "x", "bookmakers": [bk("Bet365", 2.0, 3.4, 4.0, 1.9, 1.9), bk("Betclic", 1.9, 3.2, 3.8)]}]
    c = cotes_moyennes(rep, MARCHES, "Betclic")
    assert c["cotes"]["1"] == 1.9 and c["source"]["1"] == "Betclic"
    # Betclic ne donne pas les buts ici : moyenne pour ce groupe
    assert c["cotes"]["+2.5"] == 1.9 and c["source"]["+2.5"] == "moyenne"
    assert c["bookmakers"] == ["Bet365", "Betclic"]


def test_sans_betclic_moyenne():
    rep = [{"bookmakers": [bk("Bet365", 2.0, 3.4, 4.0), bk("Pinnacle", 2.2, 3.6, 3.6)]}]
    c = cotes_moyennes(rep, MARCHES, "Betclic")
    assert c["cotes"]["1"] == 2.1 and set(c["source"].values()) == {"moyenne"}
