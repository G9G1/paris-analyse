"""Collecte des données du jour auprès de l'API, dans la limite du budget.

Passage du MATIN (budget ~75) :
  1. fixtures?date=…&timezone=Europe/Paris (1 appel) -> matchs de mes compétitions
  2. injuries?date=… (1 appel)
  3. [plan payant] standings (1 / championnat) et odds?league&season&date (paginé)
  4. par ordre de priorité puis d'heure : predictions?fixture=ID puis
     [plan gratuit] odds?fixture=ID, tant que le budget le permet.

  En coupe : /leagues?team=ID pour les équipes dont la division est inconnue (history/).

Passages du SOIR (18 h) et TARDIF (20 h 15), budget ~15 chacun :
  1. fixtures?date=… (1 appel) -> statuts à jour (matchs commencés / reportés)
  2. injuries?date=… (1 appel) -> derniers blessés
  3. fixtures/lineups?fixture=ID pour les matchs qui commencent bientôt
     (fixtures?ids=… est refusé en plan gratuit)
  4. coupes : compos de référence manquantes -> rotation vs onze habituel
  5. compléments (predictions / cotes manquantes) puis rafraîchissement des cotes.

Toutes les données utiles sont gardées dans un dict "données" sauvegardé en JSON
(data/AAAA-MM-JJ.json) pour que le passage du soir réutilise celles du matin.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from .api import ClientAPI, ErreurAPI, QuotaAtteint
from .cotes import cotes_moyennes
from .memoire import Memoire, rotation

log = logging.getLogger(__name__)

STATUTS_A_VENIR = {"TBD", "NS"}
STATUTS_EN_COURS = {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}
STATUTS_TERMINES = {"FT", "AET", "PEN"}
STATUTS_ANNULES = {"PST", "CANC", "ABD", "AWD", "WO"}

# Clés volumineuses inutiles à l'analyse (retirées avant sauvegarde).
CLES_INUTILES = {"logo", "flag", "photo", "minute", "cards", "biggest", "penalty", "lineups"}


def _alleger(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _alleger(v) for k, v in obj.items() if k not in CLES_INUTILES}
    if isinstance(obj, list):
        return [_alleger(v) for v in obj]
    return obj


def nouvelles_donnees(date: str) -> dict:
    return {
        "date": date,
        "passages": [],
        "alertes": [],
        "matchs": {},        # id -> fixture (allégé)
        "predictions": {},   # id -> prediction (allégée)
        "cotes": {},         # id -> cotes moyennes
        "classements": {},   # id compétition -> lignes de classement
        "blesses": [],       # injuries filtrées sur mes matchs
        "compos": {},        # id -> compos
        "divisions": {},     # id équipe -> division actuelle (copie de history/equipes.json)
        "rotation": {},      # id match -> id équipe -> remplaçants alignés vs onze habituel
        "refus": [],         # endpoints refusés par le plan (pour ne pas réessayer)
    }


def heure_coup_envoi(match: dict) -> datetime:
    return datetime.fromisoformat(match["fixture"]["date"])


def etat_match(match: dict, maintenant: datetime) -> str:
    """a_venir / en_cours / termine / annule / commence? (NS mais heure passée)."""
    statut = match["fixture"]["status"]["short"]
    if statut in STATUTS_EN_COURS:
        return "en_cours"
    if statut in STATUTS_TERMINES:
        return "termine"
    if statut in STATUTS_ANNULES:
        return "annule"
    if heure_coup_envoi(match) <= maintenant:
        return "commence?"
    return "a_venir"


def ordre_matchs(donnees: dict, cfg: dict) -> list[dict]:
    """Matchs triés par priorité de compétition, puis ordre dans la config, puis heure."""
    rang = {c["id"]: (c["priorite"], i) for i, c in enumerate(cfg["competitions"])}
    return sorted(
        donnees["matchs"].values(),
        key=lambda m: (*rang.get(m["league"]["id"], (9, 99)), m["fixture"]["timestamp"]),
    )


class Collecteur:
    """Enchaîne les appels et note les problèmes (alertes) sans jamais planter."""

    def __init__(self, client: ClientAPI, cfg: dict, donnees: dict, maintenant: datetime,
                 memoire: Memoire | None = None):
        self.client = client
        self.cfg = cfg
        self.d = donnees
        self.d.setdefault("divisions", {})
        self.d.setdefault("rotation", {})
        self.maintenant = maintenant
        self.memoire = memoire
        self.coupes_cfg = cfg.get("coupes") or {}
        self.tz = cfg["api"]["fuseau"]
        self.gratuit = cfg["api"].get("plan_gratuit", True)
        self.comps = {c["id"]: c for c in cfg["competitions"]}
        self.cotes_fraiches: set[str] = set()  # cotes déjà demandées pendant ce passage

    def alerte(self, texte: str) -> None:
        log.warning(texte)
        if texte not in self.d["alertes"]:
            self.d["alertes"].append(texte)

    def appel(self, endpoint: str, **params: Any) -> dict | None:
        """Appel protégé : None si l'API refuse (l'erreur QuotaAtteint remonte)."""
        if endpoint in self.d["refus"]:
            return None
        try:
            return self.client.get(endpoint, **params)
        except ErreurAPI as exc:
            texte = str(exc)
            if "Clé API refusée" in texte:
                raise QuotaAtteint(texte) from exc  # inutile de continuer
            if "plan" in texte.lower() or "free plans" in texte.lower():
                self.d["refus"].append(endpoint)
                self.alerte(f"{endpoint} refusé par le plan API : {texte}")
            else:
                self.alerte(f"Erreur API sur {endpoint} {params} : {texte}")
            return None

    # ----------------------------------------------------------- appels unitaires
    def matchs_du_jour(self) -> None:
        data = self.appel("fixtures", date=self.d["date"], timezone=self.tz)
        if data is None:
            return
        if self.memoire:
            # Tous les matchs du monde du jour : divisions des équipes, gratuitement.
            self.memoire.enregistrer_matchs(data.get("response") or [])
        for m in data.get("response") or []:
            if m["league"]["id"] in self.comps:
                fid = str(m["fixture"]["id"])
                self.d["matchs"][fid] = _alleger(m)

    def blesses(self) -> None:
        data = self.appel("injuries", date=self.d["date"], timezone=self.tz)
        if data is None:
            return
        ids = {int(i) for i in self.d["matchs"]}
        self.d["blesses"] = [
            {
                "fixture": b["fixture"]["id"],
                "equipe_id": b["team"]["id"],
                "equipe": b["team"]["name"],
                "nom": b["player"]["name"],
                "type": b["player"].get("type"),
                "raison": b["player"].get("reason"),
            }
            for b in data.get("response") or []
            if (b.get("fixture") or {}).get("id") in ids
        ]

    def classement(self, ligue: int, saison: int) -> None:
        if str(ligue) in self.d["classements"]:
            return
        data = self.appel("standings", league=ligue, season=saison)
        if data is None:
            return
        lignes: list = []
        for r in data.get("response") or []:
            for groupe in (r.get("league") or {}).get("standings") or []:
                lignes.extend(groupe)
        self.d["classements"][str(ligue)] = _alleger(lignes)

    def prediction(self, fid: str) -> None:
        data = self.appel("predictions", fixture=int(fid))
        if data and data.get("response"):
            p = _alleger(data["response"][0])
            # On ne garde que les 5 dernières confrontations, en version courte.
            p["h2h"] = [
                {"date": h["fixture"]["date"][:10], "competition": h["league"]["name"],
                 "dom": h["teams"]["home"]["name"], "ext": h["teams"]["away"]["name"],
                 "score": f'{h["goals"]["home"]}-{h["goals"]["away"]}'}
                for h in sorted(p.get("h2h") or [], key=lambda h: h["fixture"]["date"], reverse=True)[:5]
            ]
            self.d["predictions"][fid] = p

    def cotes_match(self, fid: str) -> None:
        data = self.appel("odds", fixture=int(fid))
        self.cotes_fraiches.add(fid)
        if data is not None:
            c = cotes_moyennes(data.get("response") or [], self.cfg["marches_cotes"],
                               self.cfg.get("bookmaker_prefere"))
            if c["cotes"]:
                self.d["cotes"][fid] = c

    def cotes_ligue(self, ligue: int, saison: int) -> None:
        """Plan payant : toutes les cotes d'une compétition pour la date (paginé)."""
        if "odds" in self.d["refus"]:
            return
        try:
            items = self.client.get_pagine("odds", league=ligue, season=saison,
                                           date=self.d["date"], timezone=self.tz)
        except ErreurAPI as exc:
            self.alerte(f"odds league={ligue} : {exc}")
            return
        par_match: dict[str, list] = {}
        for it in items:
            par_match.setdefault(str(it["fixture"]["id"]), []).append(it)
        for fid, lst in par_match.items():
            if fid in self.d["matchs"]:
                c = cotes_moyennes(lst, self.cfg["marches_cotes"], self.cfg.get("bookmaker_prefere"))
                if c["cotes"]:
                    self.d["cotes"][fid] = c

    def _lire_compos(self, fid: str, jour: str) -> list[dict] | None:
        """fixtures/lineups?fixture=ID ; chaque compo est aussi gardée dans la mémoire (onze habituel)."""
        data = self.appel("fixtures/lineups", fixture=int(fid))
        if not (data and data.get("response")):
            return None
        compos = []
        for e in data["response"]:
            xi = [j["player"] for j in e.get("startXI") or []]
            ids = [j.get("id") or j.get("name") for j in xi]
            compos.append({"equipe": e["team"]["name"], "equipe_id": e["team"]["id"],
                           "formation": e.get("formation"), "titulaires": [j["name"] for j in xi],
                           "titulaires_ids": ids, "entraineur": (e.get("coach") or {}).get("name")})
            if self.memoire and ids:
                self.memoire.ajouter_compo(fid, jour, e["team"]["id"], ids)
        return compos

    def compos(self, fid: str) -> None:
        c = self._lire_compos(fid, self.d["date"])
        if c:
            self.d["compos"][fid] = c

    def division_equipe(self, equipe: dict) -> None:
        """/leagues?team=ID&current=true si la division de l'équipe n'est pas connue (1 requête)."""
        if not self.memoire:
            return
        validite = self.coupes_cfg.get("division_valide_jours", 30)
        if not self.memoire.division_a_chercher(equipe["id"], self.d["date"], validite):
            return
        data = self.appel("leagues", team=equipe["id"], current="true")
        if data is not None:
            self.memoire.enregistrer_ligues_equipe(equipe["id"], equipe["name"], data.get("response") or [],
                                                  self.d["date"])

    def instantane_divisions(self) -> None:
        """Copie dans les données du jour la division de chaque équipe de mes matchs."""
        if not self.memoire:
            return
        for m in self.d["matchs"].values():
            for cote in ("home", "away"):
                t = m["teams"][cote]
                div = self.memoire.division(t["id"])
                if div:
                    self.d["divisions"][str(t["id"])] = div
                elif self.memoire.introuvable(t["id"]):
                    self.d["divisions"][str(t["id"])] = {"introuvable": True}

    def rotation_coupe(self, fid: str) -> None:
        """Compare la compo d'un match de coupe au onze habituel de chaque équipe.

        Les compos de référence (derniers matchs de championnat connus) qui manquent sont
        demandées tant que le budget le permet (1 requête par match).
        """
        if not self.memoire or fid not in self.d["compos"]:
            return
        n = self.coupes_cfg.get("matchs_reference", 3)
        jour = self.d["date"]
        for c in self.d["compos"][fid]:
            for ref in self.memoire.matchs_reference(c["equipe_id"], n, avant=jour):
                if self.memoire.compo_connue(ref, c["equipe_id"]) or not self.client.peut_appeler():
                    continue
                ref_jour = next((j for f, j in self.memoire.equipes[str(c["equipe_id"])]["matchs"] if f == ref), jour)
                self._lire_compos(str(ref), ref_jour)
            habituels, nb = self.memoire.onze_habituel(c["equipe_id"], n, avant=jour)
            if nb:
                self.d["rotation"].setdefault(fid, {})[str(c["equipe_id"])] = {
                    "remplacants": rotation(c["titulaires_ids"], habituels),
                    "matchs_reference": nb,
                }

    # ------------------------------------------------------------- passages
    def a_cotes(self, m: dict) -> bool:
        return self.comps.get(m["league"]["id"], {}).get("cotes", True)

    def analyse_detaillee(self, matchs: list[dict]) -> None:
        """predictions + cotes, match par match, dans l'ordre de priorité."""
        if not self.gratuit:
            # Plan payant : classements et cotes groupées par compétition.
            vus: set[int] = set()
            for m in matchs:
                lid, saison = m["league"]["id"], m["league"]["season"]
                if lid in vus:
                    continue
                vus.add(lid)
                if self.comps[lid]["type"] != "coupe":
                    self.classement(lid, saison)  # la saison vient de la réponse fixtures
                if self.a_cotes(m):
                    self.cotes_ligue(lid, saison)
        for m in matchs:
            fid = str(m["fixture"]["id"])
            if fid not in self.d["predictions"]:
                self.prediction(fid)
            if self.comps[m["league"]["id"]]["type"] == "coupe":
                # En coupe, la division des deux équipes sert à repérer le "petit".
                for cote in ("home", "away"):
                    self.division_equipe(m["teams"][cote])
            if self.gratuit and self.a_cotes(m) and fid not in self.d["cotes"]:
                self.cotes_match(fid)

    def a_venir(self) -> list[dict]:
        return [m for m in ordre_matchs(self.d, self.cfg) if etat_match(m, self.maintenant) == "a_venir"]

    def passage_matin(self) -> None:
        self.matchs_du_jour()
        if not self.d["matchs"]:
            return
        self.blesses()
        self.analyse_detaillee(self.a_venir())

    def passage_soir(self) -> None:
        if not self.d["matchs"]:  # pas de passage du matin : on fait un passage complet
            self.alerte("Pas de données du matin : passage complet avec le budget du soir.")
            self.passage_matin()
            return
        self.matchs_du_jour()  # statuts / scores à jour
        self.blesses()
        fenetre = self.cfg.get("passage_soir", {}).get("fenetre_compos_minutes", 90) * 60
        a_venir = self.a_venir()
        for m in a_venir:
            delai = (heure_coup_envoi(m) - self.maintenant).total_seconds()
            fid = str(m["fixture"]["id"])
            if 0 < delai <= fenetre and fid not in self.d["compos"]:
                self.compos(fid)
        # Coupes : compo du jour comparée au onze habituel (rotation ?)
        for m in a_venir:
            fid = str(m["fixture"]["id"])
            if self.comps[m["league"]["id"]]["type"] == "coupe" and fid in self.d["compos"]:
                self.rotation_coupe(fid)
        self.analyse_detaillee(a_venir)  # compléments éventuels
        if self.gratuit and self.cfg.get("passage_soir", {}).get("rafraichir_cotes", True):
            for m in a_venir:
                if not self.client.peut_appeler():
                    break
                fid = str(m["fixture"]["id"])
                if self.a_cotes(m) and fid not in self.cotes_fraiches:
                    self.cotes_match(fid)


def collecter(client: ClientAPI, cfg: dict, donnees: dict, mode: str, maintenant: datetime,
              memoire: Memoire | None = None) -> dict:
    """Lance un passage (matin, soir ou tardif) ; un quota atteint arrête proprement la collecte."""
    col = Collecteur(client, cfg, donnees, maintenant, memoire)
    try:
        if mode in ("soir", "tardif"):
            col.passage_soir()
        else:
            col.passage_matin()
    except QuotaAtteint as exc:
        col.alerte(f"Collecte arrêtée : {exc} Données partielles.")
    col.instantane_divisions()
    donnees["passages"].append({
        "mode": mode,
        "heure": maintenant.isoformat(timespec="minutes"),
        "appels": client.appels,
        "restant_jour": client.restant_jour,
    })
    return donnees
