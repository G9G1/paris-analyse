"""Tests de bout en bout sur les JSON d'exemple : collecte, analyse, combinés, rapport."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from paris.__main__ import choisir_mode_auto, main
from paris.analyse import analyser, chercher_combine
from paris.api import ClientAPI
from paris.collecte import collecter, nouvelles_donnees
from paris.exemples import SessionExemple
from paris.rapport import generer_markdown

PARIS = ZoneInfo("Europe/Paris")
MATIN = datetime(2026, 12, 19, 8, 30, tzinfo=PARIS)
SOIR = datetime(2026, 12, 19, 18, 0, tzinfo=PARIS)


def passage(cfg, dossier, mode, maintenant, donnees=None, budget=75):
    session = SessionExemple(dossier, soir=mode == "soir")
    client = ClientAPI("x", budget=budget, pause=0, reserve=2, session=session)
    d = collecter(client, cfg, donnees or nouvelles_donnees("2026-12-19"), mode, maintenant)
    return d, session, client


def test_passage_matin(cfg, dossier_exemples):
    d, session, client = passage(cfg, dossier_exemples, "matin", MATIN)
    endpoints = [e for e, _ in session.appels]
    assert endpoints[0] == "fixtures" and session.appels[0][1] == {"date": "2026-12-19", "timezone": "Europe/Paris"}
    assert endpoints.count("injuries") == 1
    assert "standings" not in endpoints  # plan gratuit
    assert "1500011" not in d["matchs"]  # MLS hors config : filtrée
    assert "1500010" in d["matchs"] and "1500010" not in d["predictions"]  # match reporté : pas d'appel
    assert endpoints.count("predictions") == 10 and endpoints.count("odds") == 10
    assert client.appels == 22  # sans mémoire : pas de recherche de division
    assert d["passages"][0]["mode"] == "matin"
    # Ordre de priorité : la Saudi Pro League (priorité 2) passe après la priorité 1
    preds = [p["fixture"] for e, p in session.appels if e == "predictions"]
    assert preds.index(1500004) > preds.index(1500008)


def test_quota_atteint_arret_propre(cfg, dossier_exemples):
    d, session, client = passage(cfg, dossier_exemples, "matin", MATIN, budget=6)
    assert client.appels == 6
    assert len(d["predictions"]) == 2  # fixtures + blessés + 2 × (predictions + cotes)
    assert any("Budget du passage épuisé" in a for a in d["alertes"])
    r = analyser(d, cfg, MATIN)  # le rapport se génère quand même
    assert r["nb_matchs"] == 11


def test_passage_soir(cfg, dossier_exemples):
    d, _, _ = passage(cfg, dossier_exemples, "matin", MATIN)
    d, session, client = passage(cfg, dossier_exemples, "soir", SOIR, donnees=d, budget=20)
    endpoints = [e for e, _ in session.appels]
    assert endpoints[:2] == ["fixtures", "injuries"]
    # compos seulement pour les matchs de 18 h 30 et 19 h (fenêtre de 90 min)
    assert [p["fixture"] for e, p in session.appels if e == "fixtures/lineups"] == [1500006, 1500012]
    assert d["compos"]["1500006"][0]["formation"] == "4-3-3"
    assert d["matchs"]["1500001"]["fixture"]["status"]["short"] == "FT"
    assert [p["mode"] for p in d["passages"]] == ["matin", "soir"]
    assert client.appels <= 20


def test_refus_du_plan_pas_de_nouvel_essai(cfg, dossier_exemples, tmp_path):
    import json, shutil
    for f in dossier_exemples.glob("*.json"):
        shutil.copy(f, tmp_path)
    refus = {"errors": {"plan": "Free plans do not have access to this season, try from 2022 to 2024."}, "response": []}
    for f in tmp_path.glob("odds_*.json"):
        f.write_text(json.dumps(refus))
    d, session, _ = passage(cfg, tmp_path, "matin", MATIN)
    assert [e for e, _ in session.appels].count("odds") == 1  # refusé une fois, plus jamais redemandé
    assert "odds" in d["refus"] and any("plan API" in a for a in d["alertes"])


@pytest.fixture
def rapport(cfg, dossier_exemples):
    d, _, _ = passage(cfg, dossier_exemples, "matin", MATIN)
    return analyser(d, cfg, MATIN)


def test_etats_et_jouables(rapport):
    par_id = {a["id"]: a for a in rapport["matchs"]}
    assert par_id[1500010]["etat"] == "annule" and not par_id[1500010]["jouable"]
    assert par_id[1500001]["etat"] == "a_venir"
    # Rapport à 18 h : le match de 13 h 30 encore "NS" est signalé comme commencé
    assert rapport["matchs"] == sorted(rapport["matchs"], key=lambda a: a["timestamp"])


def test_coupe_sans_stats(rapport):
    coupe = next(a for a in rapport["matchs"] if a["id"] == 1500009)
    assert coupe["buts_attendus"] is None
    assert {m["code"] for m in coupe["marches"]} == {"1", "N", "2", "1N", "12", "N2"}
    assert not any("VALUE" in m["etiquettes"] for m in coupe["marches"])


def test_probas_coherentes(rapport):
    for a in rapport["matchs"]:
        p = {m["code"]: m["proba"] for m in a["marches"]}
        if "1" in p:
            assert p["1"] + p["N"] + p["2"] == pytest.approx(1.0, abs=1e-3)


def test_absences_baissent_les_buts_attendus(rapport):
    psg = next(a for a in rapport["matchs"] if a["id"] == 1500008)
    assert psg["coef_absences"]["dom"] == pytest.approx(1 - 0.03 - 0.015)
    assert len(psg["absents"]["dom"]) == 2


def test_tops(rapport, cfg):
    jouables = {a["id"] for a in rapport["matchs"] if a["jouable"]}
    assert rapport["top_solides"] and len(rapport["top_solides"]) <= 10
    for p in rapport["top_solides"]:
        assert p["match_id"] in jouables and p["proba"] >= cfg["seuils"]["solide"]
    ids = [p["match_id"] for p in rapport["top_solides"]]
    assert len(ids) == len(set(ids))  # un pari par match
    for p in rapport["top_value"]:
        assert p["ecart"] >= cfg["seuils"]["value_ecart"]


def test_combines(rapport, cfg):
    for nom in ("securite", "audacieux", "gros_coup"):
        c = rapport["combines"][nom]
        assert c is not None, nom
        bornes = cfg["combines"][nom]
        assert bornes["cote_min"] <= c["cote_totale"] <= bornes["cote_max"]
        assert len(c["selections"]) <= bornes["max_selections"]
        ids = [s["match_id"] for s in c["selections"]]
        assert len(ids) == len(set(ids))
        produit = 1.0
        for s in c["selections"]:
            produit *= s["proba"]
        assert c["proba"] == pytest.approx(produit, abs=1e-3)
    assert len(rapport["combines"]["securite"]["selections"]) <= 5
    assert len(rapport["combines"]["gros_coup"]["selections"]) >= 8
    # Comparaison "et sur 10 matchs ?" affichée pour les combinés courts
    comp = rapport["combines"]["securite"]["comparaison"]
    assert comp["nb_matchs"] == 10 and comp["proba"] < rapport["combines"]["securite"]["proba"]


def test_un_match_dans_deux_combines_au_plus(rapport):
    from collections import Counter
    usage = Counter(s["match_id"] for nom in ("securite", "systeme", "audacieux")
                    for s in (rapport["combines"][nom] or {}).get("selections", []))
    assert usage and max(usage.values()) <= 2


def test_systeme_gagnant_avec_un_rate(rapport):
    s = rapport["combines"]["systeme"]
    assert s is not None and s["format"] in ("3/4", "4/5")
    assert s["gain_un_rate_min"] >= s["mise_totale"]
    assert s["nb_combinaisons"] == len(s["selections"])  # k = n - 1
    assert s["mise_totale"] == pytest.approx(5.0)  # les 5 € répartis sur les combinaisons


def test_mises_en_euros(rapport, cfg):
    for nom, c in rapport["combines"].items():
        assert c["mise"] == pytest.approx(5.0), nom
        if nom != "systeme":
            assert c["gain_potentiel"] == pytest.approx(5 * c["cote_totale"], abs=0.01)
            assert c["esperance_euros"] == pytest.approx(5 * c["esperance"], abs=0.01)
    md = generer_markdown(rapport, cfg)
    assert "Tes mises (5,00 € par combiné)" in md and "Total joué : 20,00 €" in md


def test_evaluer_systeme_calcul_exact():
    from paris.analyse import evaluer_systeme
    sel = [{"cote": 2.0, "proba": 0.5, "heure": "20:00"} for _ in range(4)]
    s = evaluer_systeme(sel, 3, 1.0)
    assert s["mise_totale"] == 4 and s["gain_tout_passe"] == 32 and s["gain_un_rate_min"] == 8
    assert s["proba_au_moins_k"] == pytest.approx(5 / 16)  # 4 issues à 3 bons + 1 à 4 bons
    assert s["esperance"] == pytest.approx((4 / 16 * 8 + 1 / 16 * 32) / 4 - 1)


def test_suspect_exclu_des_tops_et_combines(cfg):
    from paris.analyse import combines, top_solides
    marche = lambda code, p, cote, pc, etiq: {"code": code, "libelle": code, "proba": p, "cote": cote,
                                             "proba_cote": pc, "ecart": p - pc, "etiquettes": etiq}
    analyses = [{"id": i, "jouable": True, "domicile": f"D{i}", "exterieur": f"E{i}", "heure": "21:00",
                 "competition": "Test", "marches": [marche("1N", 0.95, 1.40, 0.70, ["SOLIDE", "VALUE", "SUSPECT"])]}
                for i in range(6)]
    assert top_solides(analyses, cfg) == []
    assert all(c is None for c in combines(analyses, cfg).values())


def test_stats_de_coupe_trop_courtes_pas_de_poisson(cfg, dossier_exemples):
    d, _, _ = passage(cfg, dossier_exemples, "matin", MATIN)
    # Arsenal - Everton : on ramène les stats à 2 matchs joués (comme en coupe)
    for cote in ("home", "away"):
        lg = d["predictions"]["1500001"]["teams"][cote]["league"]
        lg["fixtures"]["played"] = {"home": 1, "away": 1, "total": 2}
        d["predictions"]["1500001"]["teams"][cote]["last_5"]["played"] = 2
    a = next(x for x in analyser(d, cfg, MATIN)["matchs"] if x["id"] == 1500001)
    assert a["buts_attendus"] is None
    assert any("Moins de 5 matchs" in n for n in a["notes"])
    assert not any("VALUE" in m["etiquettes"] for m in a["marches"])


def test_chercher_combine_impossible():
    paris = [{"match_id": 1, "cote": 1.2, "proba": 0.8, "heure": "20:00"}]
    assert chercher_combine(paris, 3, 5, 6, "proba") is None


def test_rapport_markdown(rapport, cfg):
    md = generer_markdown(rapport, cfg)
    for titre in ("Top 10 paris solides du jour", "Top value bets", "Combiné sécurité", "Combiné audacieux",
                  "Récapitulatif par heure", "Détail par match", "t. rég", "REPORTÉ"):
        assert titre in md


def test_mode_auto():
    rien = {"passages": []}
    assert choisir_mode_auto(datetime(2026, 12, 19, 7, 30, tzinfo=PARIS), rien) is None
    assert choisir_mode_auto(datetime(2026, 12, 19, 8, 40, tzinfo=PARIS), rien) == "matin"
    fait = {"passages": [{"mode": "matin"}]}
    assert choisir_mode_auto(datetime(2026, 12, 19, 9, 35, tzinfo=PARIS), fait) is None  # 2e cron (heure d'été)
    assert choisir_mode_auto(datetime(2026, 12, 19, 17, 5, tzinfo=PARIS), fait) is None
    assert choisir_mode_auto(datetime(2026, 12, 19, 18, 10, tzinfo=PARIS), fait) == "soir"
    soir = {"passages": [{"mode": "matin"}, {"mode": "soir"}]}
    assert choisir_mode_auto(datetime(2026, 12, 19, 19, 20, tzinfo=PARIS), soir) is None  # cron tardif en hiver
    assert choisir_mode_auto(datetime(2026, 12, 19, 20, 20, tzinfo=PARIS), soir) == "tardif"
    tout = {"passages": [{"mode": "matin"}, {"mode": "soir"}, {"mode": "tardif"}]}
    assert choisir_mode_auto(datetime(2026, 12, 19, 21, 20, tzinfo=PARIS), tout) is None


def test_sans_cle_api(monkeypatch, capsys):
    monkeypatch.delenv("API_FOOTBALL_KEY", raising=False)
    assert main(["--mode", "matin"]) == 2
    assert "API_FOOTBALL_KEY" in capsys.readouterr().out
