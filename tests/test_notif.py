"""Tests des notifications (ntfy simulé : aucun envoi réel)."""

import copy
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from paris.analyse import analyser
from paris.api import ClientAPI
from paris.collecte import collecter, nouvelles_donnees
from paris.exemples import SessionExemple
from paris.notif import construire, envoyer, heure_limite, notifier

MATIN = datetime(2026, 12, 19, 8, 30, tzinfo=ZoneInfo("Europe/Paris"))


class FauxNtfy:
    def __init__(self, statut=200):
        self.envois = []
        self.statut = statut

    def post(self, url, json=None, timeout=None):
        self.envois.append((url, json))
        return type("R", (), {"status_code": self.statut})()


@pytest.fixture
def rapport(cfg, dossier_exemples):
    client = ClientAPI("x", budget=65, pause=0, reserve=2, session=SessionExemple(dossier_exemples))
    d = collecter(client, cfg, nouvelles_donnees("2026-12-19"), "matin", MATIN)
    return analyser(d, cfg, MATIN), d


def test_contenu_notification(rapport, cfg):
    r, _ = rapport
    n = construire(r, cfg)
    assert n["title"].startswith("⚽ On joue aujourd'hui 19/12 : 4 combinés (20 €)")
    sec = r["combines"]["securite"]
    assert f"Sécurité — avant {heure_limite(sec)}" in n["message"]
    assert heure_limite(sec) == min(s["heure"] for s in sec["selections"])
    assert "Double chance : Lens ou Nul" in n["message"] and "temps réglementaire" in n["message"]
    assert len(n["message"].encode("utf-8")) <= 4000
    assert n["click"].endswith("/paris-analyse/2026-12-19.html")


def test_pas_de_notification_si_on_ne_joue_pas(rapport, cfg):
    r, _ = rapport
    assert construire({**r, "combines": {k: None for k in r["combines"]}}, cfg) is None
    pas_jour = {**r, "semaine": {"jouer": False, "raison": "samedi sera mieux"}}
    assert construire(pas_jour, cfg) is None
    oui = construire({**r, "semaine": {"jouer": True, "raison": "Meilleure journée"}}, cfg)
    assert oui and "Meilleure journée" in oui["message"]

def test_envoi_ntfy_json(rapport, cfg):
    r, _ = rapport
    faux = FauxNtfy()
    assert envoyer(construire(r, cfg), cfg, topic="mon-topic-secret", session=faux)
    url, corps = faux.envois[0]
    assert url == "https://ntfy.sh/" and corps["topic"] == "mon-topic-secret"
    assert set(corps) >= {"title", "message", "tags", "priority", "click"} and 1 <= corps["priority"] <= 5


def test_pas_de_topic_pas_d_envoi(rapport, cfg, monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    r, _ = rapport
    faux = FauxNtfy()
    assert not envoyer(construire(r, cfg), cfg, session=faux) and faux.envois == []


def test_matin_une_fois_soir_si_changement(rapport, cfg, monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "t")
    r, d = rapport
    faux = FauxNtfy()
    assert notifier(r, cfg, d, "matin", session=faux)
    assert notifier(r, cfg, d, "matin", session=faux) is None  # pas deux fois le matin
    assert notifier(r, cfg, d, "soir", session=faux) is None  # combinés identiques : silence
    r2 = copy.deepcopy(r)
    r2["combines"]["securite"]["selections"] = r2["combines"]["securite"]["selections"][1:]
    titre = notifier(r2, cfg, d, "soir", session=faux)
    assert titre and titre.startswith("🔄 Mise à jour")
    assert len(faux.envois) == 2 and [n["mode"] for n in d["notifications"]] == ["matin", "soir"]


def test_erreur_ntfy_sans_plantage(rapport, cfg, monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "t")
    r, d = rapport
    assert notifier(r, cfg, d, "matin", session=FauxNtfy(statut=500)) is None
    assert d["notifications"] == []  # pas marqué comme envoyé : réessayé au passage suivant
