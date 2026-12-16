"""Client de l'API-Football (v3.football.api-sports.io) avec gestion stricte du quota.

Règles du plan gratuit : 100 requêtes / jour, 10 / minute.
- Budget par passage : on ne dépasse jamais `budget` appels.
- Header `x-ratelimit-requests-remaining` (quota du JOUR) : on s'arrête proprement
  quand il ne reste plus que `reserve` requêtes.
- Header `x-ratelimit-remaining` (quota de la MINUTE) : à 0, on attend une minute.
- Pause minimale entre deux appels (6,5 s par défaut => < 10 appels / minute).
- L'API répond souvent HTTP 200 avec un champ `errors` rempli : on le lit toujours.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

import requests

log = logging.getLogger(__name__)


class QuotaAtteint(Exception):
    """Le budget du passage ou le quota du jour est épuisé : on arrête la collecte."""


class ErreurAPI(Exception):
    """Erreur renvoyée par l'API (paramètre refusé, plan insuffisant, clé invalide…)."""


def _erreurs(data: dict) -> dict:
    """Normalise le champ `errors` (liste vide si OK, dict sinon) en dict."""
    err = data.get("errors") if isinstance(data, dict) else None
    if not err:
        return {}
    if isinstance(err, dict):
        return err
    if isinstance(err, list):
        return {str(i): v for i, v in enumerate(err)}
    return {"erreur": str(err)}


def _entier(valeur: Any) -> int | None:
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return None


class ClientAPI:
    """Petit client HTTP qui compte chaque requête et respecte le quota."""

    def __init__(
        self,
        cle: str,
        budget: int,
        url_base: str = "https://v3.football.api-sports.io",
        pause: float = 6.5,
        timeout: float = 30,
        reserve: int = 2,
        session: Any = None,
        dormir: Callable[[float], None] = time.sleep,
        horloge: Callable[[], float] = time.monotonic,
    ):
        if not cle:
            raise ValueError("Clé API absente (variable d'environnement API_FOOTBALL_KEY).")
        self.cle = cle
        self.budget = budget
        self.url_base = url_base.rstrip("/")
        self.pause = pause
        self.timeout = timeout
        self.reserve = reserve
        self.session = session or requests.Session()
        self.dormir = dormir
        self.horloge = horloge
        self.appels = 0  # requêtes réellement envoyées pendant ce passage
        self.restant_jour: int | None = None  # dernier x-ratelimit-requests-remaining lu
        self.journal: list[dict] = []  # trace de chaque appel (pour le rapport)
        self._dernier_appel: float | None = None

    # ------------------------------------------------------------------ quota
    def peut_appeler(self, n: int = 1) -> bool:
        """Vrai s'il reste au moins `n` appels possibles (budget ET quota du jour)."""
        if self.appels + n > self.budget:
            return False
        if self.restant_jour is not None and self.restant_jour - n < self.reserve:
            return False
        return True

    def _verifier_quota(self) -> None:
        if self.appels >= self.budget:
            raise QuotaAtteint(f"Budget du passage épuisé ({self.budget} requêtes).")
        if self.restant_jour is not None and self.restant_jour <= self.reserve:
            raise QuotaAtteint(
                f"Quota du jour presque atteint (reste {self.restant_jour} requêtes, réserve {self.reserve})."
            )

    def _attendre_pause(self) -> None:
        if self._dernier_appel is None or self.pause <= 0:
            return
        ecoule = self.horloge() - self._dernier_appel
        if ecoule < self.pause:
            self.dormir(self.pause - ecoule)

    def _lire_headers(self, headers: Any) -> int | None:
        """Met à jour le quota du jour ; renvoie le quota restant de la minute."""
        jour = _entier(headers.get("x-ratelimit-requests-remaining"))
        if jour is not None:
            self.restant_jour = jour
        return _entier(headers.get("x-ratelimit-remaining"))

    # ---------------------------------------------------------------- requête
    def get(self, endpoint: str, _essai: int = 1, **params: Any) -> dict:
        """GET sur un endpoint ; lève QuotaAtteint ou ErreurAPI si besoin."""
        self._verifier_quota()
        self._attendre_pause()
        url = f"{self.url_base}/{endpoint.lstrip('/')}"
        self.appels += 1
        self._dernier_appel = self.horloge()
        try:
            rep = self.session.get(
                url, headers={"x-apisports-key": self.cle}, params=params, timeout=self.timeout
            )
        except requests.RequestException as exc:  # réseau
            self.journal.append({"endpoint": endpoint, "params": params, "erreur": str(exc)})
            raise ErreurAPI(f"Erreur réseau sur {endpoint} : {exc}") from exc

        restant_minute = self._lire_headers(rep.headers)
        entree = {"endpoint": endpoint, "params": params, "statut": rep.status_code,
                  "restant_jour": self.restant_jour}
        self.journal.append(entree)

        if rep.status_code == 429:  # trop de requêtes à la minute
            if _essai == 1:
                log.warning("HTTP 429 : pause de 60 s puis nouvel essai.")
                self.dormir(60)
                return self.get(endpoint, _essai=2, **params)
            raise QuotaAtteint("Limite de requêtes atteinte (HTTP 429).")
        if rep.status_code in (401, 403):
            raise ErreurAPI(f"Clé API refusée (HTTP {rep.status_code}).")
        if rep.status_code >= 400:
            raise ErreurAPI(f"HTTP {rep.status_code} sur {endpoint}.")

        data = rep.json()
        err = _erreurs(data)
        if err:
            entree["erreurs"] = err
            texte = " ".join(str(v) for v in err.values())
            if "requests" in err or "limit for the day" in texte.lower():
                self.restant_jour = 0
                raise QuotaAtteint(f"Quota du jour atteint : {texte}")
            if "rateLimit" in err and _essai == 1:
                self.dormir(60)
                return self.get(endpoint, _essai=2, **params)
            raise ErreurAPI(texte)

        if restant_minute == 0:
            # Prochain appel seulement après la fenêtre d'une minute.
            log.info("Quota de la minute épuisé : pause de 60 s.")
            self.dormir(60)
        return data

    def get_pagine(self, endpoint: str, max_pages: int = 10, **params: Any) -> list:
        """Récupère toutes les pages (`paging.total`) d'un endpoint paginé."""
        resultats: list = []
        page = 1
        while page <= max_pages:
            data = self.get(endpoint, **params, **({"page": page} if page > 1 else {}))
            resultats.extend(data.get("response") or [])
            total = (data.get("paging") or {}).get("total") or 1
            if page >= total:
                break
            page += 1
        return resultats
