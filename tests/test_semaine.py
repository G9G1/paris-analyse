"""Budget de la semaine : 20 € le meilleur jour, 2 séances après une semaine sans jeu."""

from datetime import date

from paris.semaine import decider, jours_restants, mettre_a_jour_programme, noter_seance, programme_jour

COMBIS = {"securite": {"mise": 5}, "equilibre": {"mise": 5}, "audacieux": {"mise": 5}, "gros_coup": {"mise": 5}}
MERCREDI, SAMEDI, DIMANCHE = date(2026, 12, 16), date(2026, 12, 19), date(2026, 12, 20)


def etat(programme=None, seances=None, debut="2026-11-01"):
    return {"debut": debut, "seances": seances or [], "programme": programme or {}}


def prog(nb, score=None):
    return {"nb_matchs": nb, "score": score if score is not None else nb, "competitions": [], "recupere_le": "2026-12-16"}


def test_jours_restants():
    assert [d.day for d in jours_restants(MERCREDI)] == [17, 18, 19, 20]
    assert jours_restants(DIMANCHE) == []


def test_attendre_un_meilleur_jour():
    e = etat({"2026-12-19": prog(30)}, seances=[{"date": "2026-12-09", "mise": 20}])
    d = decider(e, {}, MERCREDI, prog(8), COMBIS)
    assert not d["jouer"] and "Samedi 19/12" in d["raison"]


def test_jouer_le_meilleur_jour():
    e = etat({"2026-12-20": prog(10)}, seances=[{"date": "2026-12-09", "mise": 20}])
    d = decider(e, {}, SAMEDI, prog(30), COMBIS)
    assert d["jouer"] and d["seances_prevues"] == 1


def test_pas_assez_de_combines():
    d = decider(etat(), {}, DIMANCHE, prog(30), {**COMBIS, "securite": None})
    assert not d["jouer"] and "Pas assez de paris fiables" in d["raison"]


def test_deja_joue_cette_semaine():
    e = etat(seances=[{"date": "2026-12-09", "mise": 20}, {"date": "2026-12-16", "mise": 20}])
    d = decider(e, {}, SAMEDI, prog(30), COMBIS)
    assert not d["jouer"] and "déjà joués" in d["raison"]


def test_deux_seances_apres_une_semaine_sans_jeu():
    # Rien la semaine du 07/12 -> deux séances la semaine du 14/12 (mercredi Europe + samedi).
    e = etat({"2026-12-19": prog(30)})
    d = decider(e, {}, MERCREDI, prog(20), COMBIS)
    assert d["seances_prevues"] == 2 and d["jouer"]
    noter_seance(e, MERCREDI, 20)
    d2 = decider(e, {}, SAMEDI, prog(30), COMBIS)
    assert d2["jouer"] and d2["seances_jouees"] == 1
    noter_seance(e, SAMEDI, 20)
    assert not decider(e, {}, DIMANCHE, prog(40), COMBIS)["jouer"]


def test_pas_de_report_la_premiere_semaine():
    d = decider(etat(debut="2026-12-16"), {}, MERCREDI, prog(20), COMBIS)
    assert d["seances_prevues"] == 1


def test_programme_du_jour(cfg):
    ids = [c["id"] for c in cfg["competitions"]]
    matchs = [{"league": {"id": ids[0]}}, {"league": {"id": ids[0]}}, {"league": {"id": 999999}}]
    p = programme_jour(matchs, cfg)
    assert p["nb_matchs"] == 2 and p["score"] > 0


def test_programme_cache_et_quota(cfg):
    class Client:
        appels = 0

        def get(self, endpoint, **p):
            Client.appels += 1
            return {"response": []}

    e = etat()
    mettre_a_jour_programme(Client(), cfg, e, MERCREDI)
    assert Client.appels == 4 and set(e["programme"]) == {"2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"}
    mettre_a_jour_programme(Client(), cfg, e, date(2026, 12, 17))  # cache de 2 jours : aucune requête
    assert Client.appels == 4 + 7  # le jeudi 17, on lit aussi la semaine suivante (7 jours)


def test_semaine_marquee_pas_jouee(tmp_path):
    from paris.semaine import charger, marquer_pas_joue, sauver
    e = charger(tmp_path)
    e["debut"] = "2026-11-01"
    noter_seance(e, date(2026, 12, 9), 20)  # séance le mercredi 09/12…
    marquer_pas_joue(tmp_path, date(2026, 12, 11))  # … mais finalement pas jouée
    sauver(e, tmp_path, MERCREDI)
    e = charger(tmp_path)
    assert e["pas_joue"] == ["2026-12-07"]
    d = decider(e, {}, MERCREDI, prog(20), COMBIS)
    assert d["seances_prevues"] == 2  # la semaine du 07/12 compte comme sans jeu
    marquer_pas_joue(tmp_path, MERCREDI)
    d = decider(charger(tmp_path), {}, MERCREDI, prog(20), COMBIS)
    assert d["semaine_pas_jouee"] and d["lundi"] == "2026-12-14"


def test_semaine_suivante_vide_avance_le_budget():
    # Fêtes : la semaine du 21/12 n'a presque pas de matchs dans le programme réel.
    vide = {f"2026-12-{j}": prog(0) for j in range(21, 28)}
    vide["2026-12-26"] = prog(2)
    e = etat({"2026-12-19": prog(30), "2026-12-20": prog(30), **vide}, seances=[{"date": "2026-12-09", "mise": 20}])
    jeudi = date(2026, 12, 17)
    d = decider(e, {}, jeudi, prog(28), COMBIS)
    assert d["seances_prevues"] == 2 and d["jouer"] and "avancé" in d["raison"]
    # La semaine d'après la trêve ne reçoit pas en plus un report pour « semaine sans jeu ».
    d = decider(e, {}, date(2027, 1, 2), prog(30), COMBIS)
    assert d["seances_prevues"] == 1


def test_semaine_suivante_inconnue_ou_chargee():
    e = etat({"2026-12-19": prog(30)}, seances=[{"date": "2026-12-09", "mise": 20}])
    assert decider(e, {}, date(2026, 12, 17), prog(18), COMBIS)["seances_prevues"] == 1
    e["programme"].update({f"2026-12-{j}": prog(4) for j in range(21, 28)})
    assert decider(e, {}, date(2026, 12, 17), prog(18), COMBIS)["seances_prevues"] == 1


def test_programme_semaine_suivante_des_jeudi(cfg):
    class Client:
        appels = 0

        def get(self, endpoint, **p):
            Client.appels += 1
            return {"response": []}

    e = etat()
    mettre_a_jour_programme(Client(), cfg, e, date(2026, 12, 17))
    assert Client.appels == 3 + 7 and "2026-12-27" in e["programme"]