"""Tests de la page web locale (site/)."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from paris.analyse import analyser
from paris.api import ClientAPI
from paris.collecte import collecter, nouvelles_donnees
from paris.exemples import SessionExemple
from paris.site import donnees_site, ecrire_site, generer_html

MATIN = datetime(2026, 12, 19, 8, 30, tzinfo=ZoneInfo("Europe/Paris"))


def rapport(cfg, dossier):
    client = ClientAPI("x", budget=65, pause=0, reserve=2, session=SessionExemple(dossier))
    return analyser(collecter(client, cfg, nouvelles_donnees("2026-12-19"), "matin", MATIN), cfg, MATIN)


def test_page_autonome(cfg, dossier_exemples):
    r = rapport(cfg, dossier_exemples)
    html = generer_html(r, cfg)
    assert html.startswith("<!DOCTYPE html>") and 'data-date="2026-12-19"' in html
    assert "__DONNEES__" not in html and "__DATE__" not in html
    assert "src=\"http" not in html and "<link" not in html  # aucune ressource externe (seul lien : GitHub)
    # Les données intégrées sont du JSON valide et ne peuvent pas fermer la balise <script>
    debut = html.index("const D = ") + len("const D = ")
    brut = html[debut:html.index(";\nconst pc")]
    assert "</" not in brut
    d = json.loads(brut.replace("<\\/", "</"))
    assert set(d["combines"]) == {"securite", "equilibre", "audacieux", "gros_coup"}
    assert d["mise_par_combine"] == 5.0


def test_donnees_site_combines_exacts(cfg, dossier_exemples):
    r = rapport(cfg, dossier_exemples)
    d = donnees_site(r, cfg, None)
    sec = d["combines"]["securite"]["combine"]
    assert sec["mise"] == 5.0 and sec["gain_potentiel"] == r["combines"]["securite"]["gain_potentiel"]
    assert [s["libelle"] for s in sec["selections"]] == [s["libelle"] for s in r["combines"]["securite"]["selections"]]
    assert len(d["matchs"]) == r["nb_matchs"]


def test_index_garde_le_rapport_le_plus_recent(cfg, dossier_exemples, tmp_path):
    r = rapport(cfg, dossier_exemples)
    ecrire_site(r, cfg, None, tmp_path)
    ancien = {**r, "date": "2026-12-18"}
    ecrire_site(ancien, cfg, None, tmp_path)  # régénérer un vieux jour ne remplace pas l'index
    assert 'data-date="2026-12-19"' in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert (tmp_path / "2026-12-18.html").exists() and (tmp_path / "2026-12-19.html").exists()
