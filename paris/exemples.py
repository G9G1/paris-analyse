"""Fausse session HTTP pour le mode --dry-run et les tests : lit les JSON d'exemple.

Elle imite `requests.Session.get` et les headers de quota de l'API, ce qui permet
de faire tourner toute la chaîne (y compris la gestion du quota) sans clé API.

Fichiers lus dans exemples/ :
    fixtures.json (1er appel) puis fixtures_soir.json (appels suivants, si présent)
    fixtures_<date>.json (autre jour), fixtures_final.json (mode final)
    predictions_<id>.json, odds_<id>.json, lineups_<id>.json, injuries.json,
    standings_<ligue>.json, odds_ligue_<ligue>.json, leagues.json, leagues_team_<équipe>.json
Un fichier absent = réponse vide (comme l'API quand elle n'a pas de données).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from urllib.parse import urlparse

VIDE = {"errors": [], "results": 0, "paging": {"current": 1, "total": 1}, "response": []}


class ReponseExemple:
    def __init__(self, data: dict, headers: dict, status_code: int = 200):
        self._data = data
        self.headers = headers
        self.status_code = status_code

    def json(self) -> dict:
        return copy.deepcopy(self._data)


class SessionExemple:
    """soir=True : les matchs du jour viennent de fixtures_soir.json (statuts à jour) ;
    final=True : de fixtures_final.json (tous terminés, pour le suivi des résultats)."""

    def __init__(self, dossier: Path, quota_jour: int = 100, soir: bool = False, final: bool = False):
        self.dossier = Path(dossier)
        self.restant = quota_jour
        # Le passage du soir relit les matchs : statuts à jour dans fixtures_soir.json.
        self.nb_fixtures = 1 if soir else 0
        self.final = final
        self.appels: list[tuple[str, dict]] = []
        self.date = json.loads((self.dossier / "fixtures.json").read_text(encoding="utf-8"))["parameters"]["date"]

    def _lire(self, nom: str) -> dict:
        chemin = self.dossier / nom
        if not chemin.exists():
            return VIDE
        return json.loads(chemin.read_text(encoding="utf-8"))

    def _fichier(self, endpoint: str, p: dict) -> str:
        if endpoint == "fixtures":
            if p.get("date") and p["date"] != self.date:
                return f"fixtures_{p['date']}.json"  # autre jour (résultats de la veille)
            if self.final:
                return "fixtures_final.json"
            self.nb_fixtures += 1
            if self.nb_fixtures > 1 and (self.dossier / "fixtures_soir.json").exists():
                return "fixtures_soir.json"
            return "fixtures.json"
        if endpoint == "fixtures/lineups":
            return f"lineups_{p['fixture']}.json"
        if endpoint == "odds":
            return f"odds_{p['fixture']}.json" if "fixture" in p else f"odds_ligue_{p.get('league')}.json"
        if endpoint in ("predictions",):
            return f"predictions_{p['fixture']}.json"
        if endpoint == "standings":
            return f"standings_{p['league']}.json"
        if endpoint == "leagues" and "team" in p:
            return f"leagues_team_{p['team']}.json"
        return f"{endpoint}.json"  # injuries, leagues, status

    def get(self, url: str, headers: dict | None = None, params: dict | None = None, timeout: float | None = None):
        endpoint = urlparse(url).path.lstrip("/")
        p = dict(params or {})
        self.appels.append((endpoint, p))
        self.restant -= 1
        data = self._lire(self._fichier(endpoint, p))
        return ReponseExemple(data, {
            "x-ratelimit-requests-limit": "100",
            "x-ratelimit-requests-remaining": str(self.restant),
            "x-ratelimit-limit": "10",
            "x-ratelimit-remaining": "9",
        })
