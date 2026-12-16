"""Mémoire durable (dossier history/) : division de chaque équipe et compos passées.

- history/equipes.json : équipe -> division actuelle (championnat, niveau, pays) et
  derniers matchs de championnat terminés. Rempli GRATUITEMENT avec les réponses
  fixtures?date (elles contiennent tous les matchs du monde du jour), et au besoin
  avec /leagues?team=ID (1 requête, résultat gardé 30 jours).
- history/compos.json : titulaires des matchs dont on a récupéré la compo. Sert à
  calculer le "onze habituel" d'une équipe pour repérer une rotation en coupe.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date as Date
from pathlib import Path

STATUTS_FINIS = {"FT", "AET", "PEN"}
NB_MATCHS_GARDES = 6
COMPOS_GARDEES_JOURS = 60


def _lire(chemin: Path, defaut: dict) -> dict:
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return defaut


def niveau_ligue(divisions: dict, ligue_id: int) -> int | None:
    """Niveau (1 = D1) d'un championnat d'après config.yaml (clés int ou str)."""
    return divisions.get(ligue_id) or divisions.get(str(ligue_id))


class Memoire:
    def __init__(self, dossier: Path, divisions: dict):
        self.dossier = Path(dossier)
        self.divisions = divisions or {}
        self.equipes: dict = _lire(self.dossier / "equipes.json", {"equipes": {}})["equipes"]
        self.compos: dict = _lire(self.dossier / "compos.json", {"compos": {}})["compos"]

    # ------------------------------------------------------------- divisions
    def enregistrer_matchs(self, fixtures: list[dict]) -> None:
        """Division + derniers matchs de championnat de chaque équipe (aucune requête)."""
        for m in fixtures:
            lg = m.get("league") or {}
            niveau = niveau_ligue(self.divisions, lg.get("id"))
            if not niveau:
                continue
            jour = m["fixture"]["date"][:10]
            for cote in ("home", "away"):
                t = m["teams"][cote]
                e = self.equipes.setdefault(str(t["id"]), {"nom": t["name"], "matchs": []})
                if e.get("vu", "") <= jour or e.get("source") != "matchs":
                    e.update({"nom": t["name"], "ligue_id": lg["id"], "ligue": lg.get("name"),
                              "pays": lg.get("country"), "niveau": niveau, "vu": jour, "source": "matchs"})
                    e.pop("introuvable", None)
                if m["fixture"]["status"]["short"] in STATUTS_FINIS:
                    fid = m["fixture"]["id"]
                    if fid not in [x[0] for x in e["matchs"]]:
                        e["matchs"].append([fid, jour])
                        e["matchs"] = sorted(e["matchs"], key=lambda x: x[1])[-NB_MATCHS_GARDES:]

    def division(self, equipe_id: int) -> dict | None:
        e = self.equipes.get(str(equipe_id))
        if not e or "niveau" not in e:
            return None
        return {"ligue": e.get("ligue"), "pays": e.get("pays"), "niveau": e.get("niveau"), "vu": e.get("vu")}

    def division_a_chercher(self, equipe_id: int, aujourdhui: str, validite_jours: int) -> bool:
        """Vrai si la division est inconnue ou trop ancienne (une requête /leagues?team vaut le coup)."""
        e = self.equipes.get(str(equipe_id))
        if not e or "vu" not in e:
            return True
        age = (Date.fromisoformat(aujourdhui) - Date.fromisoformat(e["vu"])).days
        return age > validite_jours

    def enregistrer_ligues_equipe(self, equipe_id: int, nom: str, ligues: list[dict], aujourdhui: str) -> None:
        """Réponse de /leagues?team=ID&current=true : on garde le championnat le plus haut connu."""
        connus = []
        for l in ligues:
            lg = l.get("league") or {}
            niveau = niveau_ligue(self.divisions, lg.get("id"))
            if lg.get("type") == "League" and niveau:
                connus.append((niveau, lg["id"], lg.get("name"), (l.get("country") or {}).get("name")))
        e = self.equipes.setdefault(str(equipe_id), {"nom": nom, "matchs": []})
        e["vu"] = aujourdhui
        e["source"] = "leagues"
        if connus:
            niveau, lid, ligue, pays = min(connus)
            e.update({"ligue_id": lid, "ligue": ligue, "pays": pays, "niveau": niveau})
        else:
            # Aucun championnat connu : probablement amateur (ou étranger).
            for k in ("ligue_id", "ligue", "pays", "niveau"):
                e.pop(k, None)
            e["introuvable"] = True

    def introuvable(self, equipe_id: int) -> bool:
        return bool((self.equipes.get(str(equipe_id)) or {}).get("introuvable"))

    # ----------------------------------------------------------------- compos
    def ajouter_compo(self, fid: int | str, jour: str, equipe_id: int, titulaires: list) -> None:
        c = self.compos.setdefault(str(fid), {"date": jour, "equipes": {}})
        c["equipes"][str(equipe_id)] = titulaires

    def matchs_reference(self, equipe_id: int, n: int, avant: str) -> list[int]:
        """Derniers matchs de championnat terminés (avant la date donnée), du plus récent au plus ancien."""
        e = self.equipes.get(str(equipe_id)) or {}
        return [fid for fid, jour in reversed(e.get("matchs", [])) if jour < avant][:n]

    def compo_connue(self, fid: int, equipe_id: int) -> bool:
        return str(equipe_id) in (self.compos.get(str(fid)) or {}).get("equipes", {})

    def onze_habituel(self, equipe_id: int, n: int, avant: str) -> tuple[list, int]:
        """(11 titulaires les plus fréquents sur les n derniers matchs connus, nb de matchs utilisés)."""
        compteur: Counter = Counter()
        nb = 0
        for fid in self.matchs_reference(equipe_id, n + 3, avant):
            tit = (self.compos.get(str(fid)) or {}).get("equipes", {}).get(str(equipe_id))
            if tit:
                compteur.update(tit)
                nb += 1
                if nb >= n:
                    break
        return [j for j, _ in compteur.most_common(11)], nb

    # ----------------------------------------------------------- sauvegarde
    def sauver(self, aujourdhui: str) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        limite = Date.fromisoformat(aujourdhui).toordinal() - COMPOS_GARDEES_JOURS
        self.compos = {k: v for k, v in self.compos.items()
                       if Date.fromisoformat(v["date"]).toordinal() >= limite}
        (self.dossier / "equipes.json").write_text(
            json.dumps({"maj": aujourdhui, "equipes": self.equipes}, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")
        (self.dossier / "compos.json").write_text(
            json.dumps({"maj": aujourdhui, "compos": self.compos}, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")


def rotation(titulaires: list, habituels: list) -> int:
    """Nombre de titulaires du jour qui ne font pas partie du onze habituel."""
    h = set(habituels)
    return sum(1 for j in titulaires if j not in h)
