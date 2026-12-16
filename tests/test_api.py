"""Tests de la gestion du quota du client API (réponses simulées, aucun appel réseau)."""

import pytest

from paris.api import ClientAPI, ErreurAPI, QuotaAtteint

OK = {"errors": [], "results": 1, "paging": {"current": 1, "total": 1}, "response": [{"x": 1}]}


class Rep:
    def __init__(self, data=None, headers=None, status=200):
        self._data = data if data is not None else OK
        self.headers = headers or {}
        self.status_code = status

    def json(self):
        return self._data


class SessionFactice:
    """Renvoie les réponses données dans l'ordre ; la dernière est répétée."""

    def __init__(self, *reponses):
        self.reponses = list(reponses) or [Rep()]
        self.appels = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.appels.append((url, dict(params or {}), headers))
        return self.reponses.pop(0) if len(self.reponses) > 1 else self.reponses[0]


class Horloge:
    def __init__(self):
        self.t = 0.0
        self.sommeils = []

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.sommeils.append(s)
        self.t += s


def client(session, budget=10, pause=0, reserve=2, horloge=None):
    h = horloge or Horloge()
    return ClientAPI("cle-test", budget=budget, pause=pause, reserve=reserve,
                     session=session, dormir=h.dormir, horloge=h)


def test_cle_obligatoire():
    with pytest.raises(ValueError):
        ClientAPI("", budget=5)


def test_header_de_la_cle_et_parametres():
    s = SessionFactice()
    client(s).get("fixtures", date="2026-12-16", timezone="Europe/Paris")
    url, params, headers = s.appels[0]
    assert url.endswith("/fixtures")
    assert params == {"date": "2026-12-16", "timezone": "Europe/Paris"}
    assert headers == {"x-apisports-key": "cle-test"}


def test_budget_du_passage_respecte():
    s = SessionFactice()
    c = client(s, budget=3)
    for _ in range(3):
        c.get("status")
    assert not c.peut_appeler()
    with pytest.raises(QuotaAtteint):
        c.get("status")
    assert len(s.appels) == 3  # le 4e appel n'est jamais envoyé


def test_arret_quand_le_quota_du_jour_est_bas():
    s = SessionFactice(Rep(headers={"x-ratelimit-requests-remaining": "3"}),
                       Rep(headers={"x-ratelimit-requests-remaining": "2"}))
    c = client(s, budget=50, reserve=2)
    c.get("status")
    assert c.restant_jour == 3 and c.peut_appeler(1) and not c.peut_appeler(2)
    c.get("status")
    assert c.restant_jour == 2
    with pytest.raises(QuotaAtteint):
        c.get("status")
    assert len(s.appels) == 2


def test_erreur_quota_jour_dans_le_corps():
    s = SessionFactice(Rep({"errors": {"requests": "You have reached the request limit for the day"}, "response": []}))
    c = client(s)
    with pytest.raises(QuotaAtteint):
        c.get("fixtures")
    assert c.restant_jour == 0


def test_erreur_de_plan_remonte_en_erreur_api():
    s = SessionFactice(Rep({"errors": {"plan": "Free plans do not have access to this season, try from 2022 to 2024."},
                            "response": []}))
    with pytest.raises(ErreurAPI, match="Free plans"):
        client(s).get("standings", league=39, season=2026)


def test_cle_refusee():
    with pytest.raises(ErreurAPI, match="refusée"):
        client(SessionFactice(Rep(status=403))).get("status")


def test_pause_entre_les_appels():
    h = Horloge()
    c = client(SessionFactice(), pause=6.5, horloge=h)
    c.get("a")
    c.get("b")
    c.get("c")
    assert h.sommeils == [pytest.approx(6.5), pytest.approx(6.5)]  # pas de pause avant le 1er


def test_pause_d_une_minute_si_quota_minute_epuise():
    h = Horloge()
    c = client(SessionFactice(Rep(headers={"x-ratelimit-remaining": "0"})), horloge=h)
    c.get("a")
    assert h.sommeils == [60]


def test_http_429_reessaie_une_fois():
    h = Horloge()
    s = SessionFactice(Rep(status=429), Rep())
    c = client(s, horloge=h)
    assert c.get("a") == OK
    assert h.sommeils == [60] and c.appels == 2


def test_pagination():
    p1 = {"errors": [], "paging": {"current": 1, "total": 2}, "response": [1, 2]}
    p2 = {"errors": [], "paging": {"current": 2, "total": 2}, "response": [3]}
    s = SessionFactice(Rep(p1), Rep(p2))
    assert client(s).get_pagine("odds", league=61) == [1, 2, 3]
    assert "page" not in s.appels[0][1] and s.appels[1][1]["page"] == 2


def test_pagination_arretee_par_le_budget():
    p = {"errors": [], "paging": {"current": 1, "total": 5}, "response": [1]}
    with pytest.raises(QuotaAtteint):
        client(SessionFactice(Rep(p)), budget=2).get_pagine("odds", league=61)
