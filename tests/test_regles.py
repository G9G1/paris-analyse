"""Tests des règles tirées des paris perdus : coupes, favori, divisions, rotation, suivi, bilan."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from paris.analyse import analyser
from paris.api import ClientAPI
from paris.collecte import collecter, nouvelles_donnees
from paris.exemples import SessionExemple
from paris.memoire import Memoire, rotation
from paris.rapport import generer_markdown
from paris.suivi import (calculer_bilan, paris_conseilles, regler, resultat_pari, resultats, suivre,
                         suivre_rapport)

PARIS = ZoneInfo("Europe/Paris")
MATIN = datetime(2026, 12, 19, 8, 30, tzinfo=PARIS)
SOIR = datetime(2026, 12, 19, 18, 0, tzinfo=PARIS)


def journee(cfg, dossier, tmp_path, soir=False):
    """Matin (avec résultats de la veille -> mémoire) puis, si demandé, passage du soir."""
    mem = Memoire(tmp_path / "history", cfg["divisions"])
    session = SessionExemple(dossier)
    client = ClientAPI("x", budget=65, pause=0, reserve=2, session=session)
    suivre(client, cfg, "2026-12-19", tmp_path / "reports", tmp_path / "history", mem)
    d = collecter(client, cfg, nouvelles_donnees("2026-12-19"), "matin", MATIN, mem)
    appels_matin = list(session.appels)
    if soir:
        s2 = SessionExemple(dossier, soir=True)
        d = collecter(ClientAPI("x", budget=15, pause=0, reserve=2, session=s2), cfg, d, "soir", SOIR, mem)
    return d, mem, appels_matin


def match(r, fid):
    return next(a for a in r["matchs"] if a["id"] == fid)


# ------------------------------------------------------------------ divisions
def test_divisions_memoire_et_recherche(cfg, dossier_exemples, tmp_path):
    d, mem, appels = journee(cfg, dossier_exemples, tmp_path)
    # Veille (gratuit) : Atlético en D1, Ourense en D3 -> pas de requête pour eux
    assert mem.division(530)["niveau"] == 1 and mem.division(5301)["niveau"] == 3
    equipes_cherchees = [p["team"] for e, p in appels if e == "leagues"]
    assert sorted(equipes_cherchees) == [94, 106]  # Rennes et Brest, inconnus
    assert appels[0] == ("fixtures", {"date": "2026-12-18", "timezone": "Europe/Paris"})
    r = analyser(d, cfg, MATIN)
    a = match(r, 1500012)
    assert a["divisions"]["dom"]["niveau"] == 3 and a["divisions"]["ext"]["niveau"] == 1
    assert match(r, 1500001)["divisions"]["dom"]["ligue"] == "Premier League"
    # Une 2e journée ne redemande pas les divisions déjà connues
    mem.sauver("2026-12-19")
    mem2 = Memoire(tmp_path / "history", cfg["divisions"])
    assert not mem2.division_a_chercher(94, "2026-12-20", 30)
    assert mem2.division_a_chercher(94, "2027-02-01", 30)


def test_equipe_introuvable_supposee_inferieure(cfg, tmp_path):
    mem = Memoire(tmp_path, cfg["divisions"])
    mem.enregistrer_ligues_equipe(9999, "US Amateurs", [
        {"league": {"id": 66, "name": "Coupe de France", "type": "Cup"}, "country": {"name": "France"}}], "2026-12-19")
    assert mem.division(9999) is None and mem.introuvable(9999)


# ------------------------------------------------------------- risque surprise
@pytest.fixture
def rapport_regles(cfg, dossier_exemples, tmp_path):
    d, _, _ = journee(cfg, dossier_exemples, tmp_path, soir=True)
    return analyser(d, cfg, SOIR), d


def test_risque_surprise_en_coupe(cfg, dossier_exemples, rapport_regles):
    r, d = rapport_regles
    a = match(r, 1500012)
    assert a["favori"]["equipe"] == "Atletico Madrid" and a["favori"]["source"] == "cote"
    assert a["risque_surprise"]["exterieur"] and a["risque_surprise"]["malus"] == 0.10
    assert "rotation probable" in a["avertissements"][0]
    m = {x["code"]: x for x in a["marches"]}
    # Jamais SOLIDE ni proposé en victoire sèche du favori à l'extérieur chez le petit
    assert "SOLIDE" not in m["2"]["etiquettes"] and "bloque" in m["2"]
    assert "Nul ou Atletico Madrid" in m["2"]["bloque"]
    # -10 points sur la victoire du favori par rapport à la même analyse sans mémoire
    sans = d.copy()
    sans["divisions"] = {}
    sans["rotation"] = {}
    p_sans = {x["code"]: x["proba"] for x in match(analyser(sans, cfg, SOIR), 1500012)["marches"]}
    assert m["2"]["proba"] == pytest.approx(p_sans["2"] - 0.10, abs=0.002)
    assert m["1"]["proba"] + m["N"]["proba"] + m["2"]["proba"] == pytest.approx(1.0, abs=1e-3)
    # Le malus ne crée pas de VALUE sur l'outsider ou le nul : ces marchés sont jugés
    # (et joués dans les combinés) avec la proba d'avant malus
    assert "VALUE" not in m["N"]["etiquettes"]
    assert m["1N"]["proba_prudente"] == pytest.approx(p_sans["1N"], abs=0.002)
    assert m["1N"]["proba_prudente"] < m["1N"]["proba"]
    assert m["1N"]["ecart"] == pytest.approx(m["1N"]["proba_prudente"] - m["1N"]["proba_cote"], abs=1e-3)
    for nom, c in r["combines"].items():
        for s in (c or {}).get("selections", []):
            if s["match_id"] == 1500012 and s["code"] == "1N":
                assert s["proba"] == m["1N"]["proba_prudente"], nom
    # Exclu du combiné sécurité
    sec = r["combines"]["securite"] or {"selections": []}
    assert 1500012 not in [s["match_id"] for s in sec["selections"]]
    md = generer_markdown(r, cfg)
    assert "Ourense CF (D3) - Atletico Madrid (D1)" in md and "Atletico Madrid (1,51) ⚠️" in md


def test_rotation_compos_vs_onze_habituel(rapport_regles):
    r, d = rapport_regles
    a = match(r, 1500012)
    assert a["rotation"]["ext"] == {"remplacants": 6, "matchs_reference": 1}
    assert a["rotation"]["dom"]["remplacants"] == 2
    assert a["risque_surprise"]["rotation_confirmee"]
    assert any("6 remplaçants alignés" in x for x in a["avertissements"])


def test_rotation_calcul():
    assert rotation([1, 2, 3, 4], [1, 2, 9, 10]) == 2


def test_favori_toujours_la_cote_la_plus_basse(cfg, dossier_exemples, tmp_path):
    d, _, _ = journee(cfg, dossier_exemples, tmp_path)
    # Lens - Nantes : on inverse les cotes 1 et 2 -> Nantes devient le favori des bookmakers
    c = d["cotes"]["1500005"]["cotes"]
    c["1"], c["2"] = c["2"], c["1"]
    a = match(analyser(d, cfg, MATIN), 1500005)
    assert a["favori"]["equipe"] == "Nantes" and a["favori_modele"]["equipe"] == "Lens"
    assert any("favori des bookmakers" in x for x in a["avertissements"])


def test_coupe_serree_seulement_double_chance(cfg, dossier_exemples, tmp_path):
    d, _, _ = journee(cfg, dossier_exemples, tmp_path)
    d["predictions"]["1500009"]["predictions"]["percent"] = {"home": "35%", "draw": "30%", "away": "35%"}
    d["cotes"]["1500009"]["cotes"].update({"1": 2.75, "N": 3.10, "2": 2.75})
    a = match(analyser(d, cfg, MATIN), 1500009)
    assert a["jouable"] and "match trop serré" not in a["a_eviter"]
    m = {x["code"]: x for x in a["marches"]}
    assert all("bloque" in m[k] for k in ("1", "N", "2"))
    assert not any("bloque" in m[k] for k in ("1N", "N2", "12"))


# ---------------------------------------------------------------------- suivi
def test_regler_temps_reglementaire():
    assert regler("N", 1, 1) and regler("1N", 1, 1) and not regler("1", 1, 1)
    assert regler("+2.5", 2, 1) and not regler("-3.5", 3, 1) and regler("BTTS_non", 3, 0)
    # Coupe : 1-1 à la 90e, 2-1 après prolongation -> on règle sur 1-1
    res = resultats([{"fixture": {"id": 7, "status": {"short": "AET"}}, "goals": {"home": 2, "away": 1},
                      "score": {"fulltime": {"home": 1, "away": 1}}}])
    assert resultat_pari("1", res[7]) == ("perdu", "1-1")
    assert resultat_pari("N", res[7]) == ("gagne", "1-1")
    assert resultat_pari("1", {"statut": "PST", "score_90": None}) == ("annule", None)
    assert resultat_pari("1", None)[0] == "en_attente"


def test_suivi_du_rapport_de_la_veille(cfg, dossier_exemples, tmp_path):
    d, _, _ = journee(cfg, dossier_exemples, tmp_path, soir=True)
    r = analyser(d, cfg, SOIR)
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "reports" / "2026-12-19.json").write_text(json.dumps(r), encoding="utf-8")
    session = SessionExemple(dossier_exemples, final=True)
    client = ClientAPI("x", budget=5, pause=0, reserve=2, session=session)
    assert suivre(client, cfg, "2026-12-20", tmp_path / "reports", tmp_path / "history") == []
    h = json.loads((tmp_path / "history" / "2026-12-19.json").read_text(encoding="utf-8"))
    assert h["complet"] and h["paris"]
    cles = [(p["match_id"], p["code"]) for p in h["paris"]]
    assert len(cles) == len(set(cles))  # pas de doublon entre tops et combinés
    assert all(p["resultat"] in ("gagne", "perdu", "annule") for p in h["paris"])
    rennes = [p for p in h["paris"] if p["match_id"] == 1500009]
    assert all(p["score_90"] == "1-1" for p in rennes)
    md = (tmp_path / "history" / "bilan.md").read_text(encoding="utf-8")
    assert "Par type de pari" in md and "Coupe / championnat" in md


def _historique(n, gagnes, famille="Double chance", type_comp="coupe", proba=0.8):
    paris = [{"match_id": i, "code": "1N", "famille": famille, "type": type_comp, "competition": "Coupe de France",
              "proba": proba, "cote": 1.3, "etiquettes": ["SOLIDE"],
              "resultat": "gagne" if i < gagnes else "perdu"} for i in range(n)]
    return [{"date": "2026-12-01", "paris": paris, "combines": [], "complet": True}]


def test_bilan_signale_et_baisse_la_confiance(cfg, dossier_exemples, tmp_path):
    b = calculer_bilan(_historique(40, 24), cfg)  # 60 % réussis, 80 % prévus
    dims = {(c["dimension"], c["valeur"]): c for c in b["corrections"]}
    assert ("marche", "Double chance") in dims and ("type", "coupe") in dims
    assert dims[("marche", "Double chance")]["facteur"] == 0.8  # 0,60 / 0,80 = 0,75 -> plancher 0,80
    # Moins de 30 paris : rien n'est signalé
    assert calculer_bilan(_historique(20, 10), cfg)["corrections"] == []

    d, _, _ = journee(cfg, dossier_exemples, tmp_path)
    normal = match(analyser(d, cfg, MATIN), 1500009)
    corrige = analyser(d, cfg, MATIN, b)
    a = match(corrige, 1500009)
    p0 = {m["code"]: m["proba"] for m in normal["marches"]}
    m1n = next(m for m in a["marches"] if m["code"] == "1N")
    assert m1n["proba"] == pytest.approx(p0["1N"] * 0.8, abs=1e-3) and m1n["confiance"] == 0.8
    assert "SOLIDE" not in m1n["etiquettes"]  # 78 % x 0,8 < 70 %
    md = generer_markdown(corrige, cfg)
    assert "Catégories qui réussissent moins que prévu" in md


def test_paris_conseilles_sources():
    p = {"match_id": 1, "match": "A - B", "heure": "20:00", "competition": "L1", "code": "1N", "libelle": "x",
         "famille": "Double chance", "proba": 0.8, "cote": 1.3, "etiquettes": ["SOLIDE", "SUSPECT"]}
    r = {"date": "2026-12-19", "matchs": [{"id": 1, "type": "championnat"}], "top_solides": [p], "top_value": [],
         "combines": {"securite": {"selections": [p], "cote_totale": 1.3, "proba": 0.8, "mise": 5.0}}}
    lst = paris_conseilles(r)
    assert len(lst) == 1 and lst[0]["sources"] == ["Top solides", "Combiné sécurité"]
    assert lst[0]["etiquettes"] == ["SOLIDE"]
    e = suivre_rapport(r, {1: {"statut": "FT", "score_90": (0, 0)}})
    assert e["paris"][0]["resultat"] == "gagne" and e["combines"][0]["resultat"] == "gagne"
    assert e["combines"][0]["retour"] == pytest.approx(6.5)


def test_bilan_en_euros():
    sel = lambda i, cote: {"match_id": i, "match": f"M{i}", "heure": "21:00", "competition": "L1", "code": "1N",
                           "libelle": "x", "famille": "Double chance", "proba": 0.7, "cote": cote, "etiquettes": []}
    s = [sel(i, 2.0) for i in range(4)]
    r = {"date": "2026-12-19", "matchs": [], "top_solides": [], "top_value": [], "combines": {
        "securite": {"selections": s[:2], "cote_totale": 4.0, "proba": 0.49, "mise": 5.0},
        "systeme": {"selections": s, "k": 3, "mise_unitaire": 1.25, "mise": 5.0, "proba_au_moins_k": 0.65}}}
    # Match 0 perdu (2-0 pour l'extérieur), les autres gagnés
    res = {0: {"statut": "FT", "score_90": (0, 2)}, **{i: {"statut": "FT", "score_90": (1, 0)} for i in (1, 2, 3)}}
    e = suivre_rapport(r, res)
    c = {x["type"]: x for x in e["combines"]}
    assert c["securite"]["resultat"] == "perdu" and c["securite"]["retour"] == 0
    # Système 3/4 avec un raté : une seule combinaison gagnante, 1,25 € × 2 × 2 × 2 = 10 €
    assert c["systeme"]["resultat"] == "gagne" and c["systeme"]["retour"] == pytest.approx(10.0)
    from paris.__main__ import charger_config
    b = calculer_bilan([e], charger_config())
    evolution = b["euros"].pop("evolution")
    assert b["euros"] == {"mise": 10.0, "retour": 10.0, "net": 0.0, "seances": 1}
    assert len(evolution) == 1 and evolution[0]["cumul"] == 0.0  # courbe de la cagnotte (page web)
