"""Point d'entrée : python -m paris --mode matin|soir|tardif|suivi|auto|verifier [--dry-run] [--date AAAA-MM-JJ]

Exemples :
    python -m paris --dry-run                 # rapport d'exemple, sans clé API
    python -m paris --mode matin              # résultats de la veille + passage complet (clé dans API_FOOTBALL_KEY)
    python -m paris --mode soir               # mise à jour de 18 h
    python -m paris --mode tardif             # mise à jour de 20 h 15 (compos des matchs de 21 h)
    python -m paris --mode suivi              # seulement le suivi des résultats (history/)
    python -m paris --mode auto               # choisit selon l'heure de Paris (GitHub Actions)
    python -m paris --mode verifier           # vérifie les IDs des compétitions (1 requête)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date as Date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from .analyse import analyser
from .api import ClientAPI, ErreurAPI, QuotaAtteint
from .collecte import collecter, nouvelles_donnees
from .exemples import SessionExemple
from . import semaine
from .memoire import Memoire
from .notif import construire as construire_notif, notifier
from .rapport import ecrire
from .site import ecrire_site
from .suivi import charger_bilan, suivre

RACINE = Path(__file__).resolve().parent.parent
PARIS = ZoneInfo("Europe/Paris")
log = logging.getLogger("paris")


def charger_config(chemin: Path = RACINE / "config.yaml") -> dict:
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def charger_donnees(chemin: Path, date: str) -> dict:
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return nouvelles_donnees(date)


def choisir_mode_auto(maintenant: datetime, donnees: dict) -> str | None:
    """Mode à lancer par la planification GitHub (cron en UTC, doublé pour l'heure d'été).

    - entre 8 h et 13 h (Paris), si le passage du matin n'a pas encore eu lieu -> matin
    - entre 18 h et 20 h (Paris), si le passage du soir n'a pas encore eu lieu -> soir
    - entre 20 h et 23 h (Paris), si le passage tardif n'a pas encore eu lieu -> tardif
    - sinon rien (évite de consommer deux fois le quota).
    """
    faits = {p["mode"] for p in donnees.get("passages", [])}
    h = maintenant.hour
    if 8 <= h < 23 and "matin" not in faits:
        # Passage du matin manqué (panne, premier jour…) : on fait d'abord l'analyse complète,
        # le passage du soir seul n'aurait ni assez de requêtes ni les cotes du jour.
        return "matin"
    if 18 <= h < 20 and "soir" not in faits:
        return "soir"
    if 20 <= h < 23 and "tardif" not in faits:
        return "tardif"
    return None


def verifier_competitions(client: ClientAPI, cfg: dict) -> int:
    """Compare les IDs de config.yaml avec /leagues?current=true (1 requête)."""
    data = client.get("leagues", current="true")
    connues = {l["league"]["id"]: l for l in data.get("response") or []}
    erreurs = 0
    print(f"{'ID':>4}  {'config':<22} {'API':<34} saison  class. cotes pred. blessés")
    for c in cfg["competitions"]:
        l = connues.get(c["id"])
        if not l:
            erreurs += 1
            print(f"{c['id']:>4}  {c['nom']:<22} INTROUVABLE (pas de saison en cours ?)")
            continue
        saison = next((s for s in l["seasons"] if s.get("current")), {})
        cov = saison.get("coverage") or {}
        oui = lambda b: "oui" if b else "non"
        nom = f"{l['league']['name']} ({l['country']['name']})"
        print(f"{c['id']:>4}  {c['nom']:<22} {nom:<34} {saison.get('year')}    {oui(cov.get('standings')):<6} "
              f"{oui(cov.get('odds')):<5} {oui(cov.get('predictions')):<5} {oui(cov.get('injuries'))}")
    print(f"\nRequêtes restantes aujourd'hui : {client.restant_jour}")
    return 1 if erreurs else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Analyse des matchs du jour pour les paris sportifs.")
    ap.add_argument("--mode", choices=["matin", "soir", "tardif", "suivi", "auto", "verifier"], default="matin")
    ap.add_argument("--date", help="Date AAAA-MM-JJ (défaut : aujourd'hui, heure de Paris)")
    ap.add_argument("--dry-run", action="store_true", help="Utilise les JSON d'exemple, sans clé API")
    ap.add_argument("--maintenant", help="Heure simulée ISO (tests), ex. 2026-12-19T08:30")
    ap.add_argument("--sans-collecte", action="store_true",
                    help="Régénère le rapport depuis data/AAAA-MM-JJ.json sans aucune requête (après un changement de config)")
    ap.add_argument("--pas-joue", action="store_true",
                    help="Note que tu n'as pas joué cette semaine (history/pas-joue/<lundi>.txt), puis git push")
    ap.add_argument("--config", default=str(RACINE / "config.yaml"))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.pas_joue:
        jour = Date.fromisoformat(args.date) if args.date else datetime.now(PARIS).date()
        f = semaine.marquer_pas_joue(RACINE / "history" / ("exemple" if args.dry_run else ""), jour)
        print(f"Noté : {f.relative_to(RACINE)}. Pense à faire git add, commit et push pour que GitHub le voie.")
        return 0

    cfg = charger_config(Path(args.config))
    api = cfg["api"]

    if args.dry_run:
        session = SessionExemple(RACINE / "exemples", soir=args.mode in ("soir", "tardif"),
                                 final=args.mode == "suivi")
        # En dry-run, le suivi règle le rapport d'exemple : on se place le lendemain.
        date = args.date or (session.date if args.mode != "suivi"
                             else (Date.fromisoformat(session.date) + timedelta(days=1)).isoformat())
        heure = {"soir": "18:00", "tardif": "20:15"}.get(args.mode, "08:30")
        maintenant = datetime.fromisoformat(args.maintenant or f"{date}T{heure}").replace(tzinfo=PARIS)
        cle, pause = "dry-run", 0
        dossier_rapports = RACINE / "reports" / "exemple"
        dossier_donnees = RACINE / "data" / "exemple"
        dossier_history = RACINE / "history" / "exemple"
        dossier_site = RACINE / "site" / "exemple"
    else:
        session = None
        maintenant = (datetime.fromisoformat(args.maintenant).replace(tzinfo=PARIS)
                      if args.maintenant else datetime.now(PARIS))
        date = args.date or maintenant.date().isoformat()
        cle, pause = os.environ.get("API_FOOTBALL_KEY", "").strip(), api["pause_entre_appels"]
        dossier_rapports = RACINE / "reports"
        dossier_donnees = RACINE / "data"
        dossier_history = RACINE / "history"
        dossier_site = RACINE / "site"
        if args.sans_collecte:
            chemin = dossier_donnees / f"{date}.json"
            if not chemin.exists():
                print(f"ERREUR : {chemin} introuvable.")
                return 1
            donnees = json.loads(chemin.read_text(encoding="utf-8"))
            bilan = charger_bilan(dossier_history)
            rapport = analyser(donnees, cfg, maintenant, bilan)
            rapport["semaine"] = donnees.get("semaine")
            md, _ = ecrire(rapport, cfg, dossier_rapports)
            page = ecrire_site(rapport, cfg, bilan, dossier_site)
            print(f"Rapport régénéré sans requête : {md.relative_to(RACINE)} et {page.relative_to(RACINE)}")
            return 0
        if not cle:
            print("ERREUR : la variable d'environnement API_FOOTBALL_KEY est vide. "
                  "Ajoutez le secret GitHub API_FOOTBALL_KEY (voir README) ou utilisez --dry-run.")
            return 2

    chemin_donnees = dossier_donnees / f"{date}.json"
    if args.dry_run and args.mode == "matin":
        donnees = nouvelles_donnees(date)  # le dry-run du matin repart toujours de zéro
    else:
        donnees = charger_donnees(chemin_donnees, date)

    mode = args.mode
    if mode == "auto":
        mode = choisir_mode_auto(maintenant, donnees)
        if mode is None:
            print(f"Rien à faire à {maintenant:%H:%M} (passages déjà faits : "
                  f"{[p['mode'] for p in donnees['passages']]}).")
            return 0

    budget = {"verifier": 1}.get(mode) or cfg["budget"].get(mode) or cfg["budget"]["matin"]
    client = ClientAPI(cle, budget=budget, url_base=api["url_base"],
                       pause=pause, timeout=api["timeout"], reserve=api["reserve_quota"], session=session)

    if mode == "verifier":
        try:
            return verifier_competitions(client, cfg)
        except (ErreurAPI, QuotaAtteint) as exc:
            print(f"ERREUR : {exc}")
            return 1

    memoire = Memoire(dossier_history, cfg.get("divisions") or {})
    if args.dry_run and mode == "matin":
        memoire.equipes, memoire.compos = {}, {}  # mémoire d'exemple repartie de zéro

    if mode in ("matin", "suivi"):
        # Résultats des jours précédents -> history/ + bilan (1 requête par jour à régler).
        for a in suivre(client, cfg, date, dossier_rapports, dossier_history, memoire):
            print(f"ALERTE : {a}")
            donnees["alertes"].append(a)
        if mode == "suivi":
            memoire.sauver(date)
            print(f"Suivi terminé : {(dossier_history / 'bilan.md').relative_to(RACINE)} "
                  f"({client.appels} requêtes, reste aujourd'hui : {client.restant_jour})")
            return 0

    jour = Date.fromisoformat(date)
    etat_semaine = semaine.charger(dossier_history)
    if args.dry_run and mode == "matin":
        etat_semaine = {"debut": None, "seances": [], "programme": {}}  # exemple reparti de zéro
    etat_semaine["debut"] = etat_semaine.get("debut") or date
    if mode == "matin" or "semaine" not in donnees:
        # Programme des jours restants de la semaine (avant la collecte : quelques requêtes au plus).
        # Aussi le soir si le passage du matin n'a pas eu lieu : sinon le choix du jour de jeu
        # se ferait sans connaître les jours suivants.
        semaine.mettre_a_jour_programme(client, cfg, etat_semaine, jour)

    log.info("Passage %s du %s (budget %d requêtes)", mode, date, budget)
    collecter(client, cfg, donnees, mode, maintenant, memoire)
    memoire.sauver(date)

    bilan = charger_bilan(dossier_history)
    rapport = analyser(donnees, cfg, maintenant, bilan)
    if mode == "matin" or "semaine" not in donnees:
        # Jouer aujourd'hui ? (décidé le matin ; le soir garde la décision du matin)
        prog = semaine.programme_jour(list(donnees["matchs"].values()), cfg)
        donnees["semaine"] = semaine.decider(etat_semaine, cfg, jour, prog, rapport["combines"])
        if donnees["semaine"]["jouer"]:
            semaine.noter_seance(etat_semaine, jour, sum(c["mise"] for c in rapport["combines"].values() if c))
    semaine.sauver(etat_semaine, dossier_history, jour)
    rapport["semaine"] = donnees["semaine"]
    dossier_donnees.mkdir(parents=True, exist_ok=True)
    chemin_donnees.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
    print(("✅ On joue aujourd'hui : " if rapport["semaine"]["jouer"] else "⏸️ Pas aujourd'hui : ")
          + rapport["semaine"]["raison"])
    md, js = ecrire(rapport, cfg, dossier_rapports)
    ecrire_site(rapport, cfg, bilan, dossier_site)
    print(f"Rapport : {md.relative_to(RACINE)} et {js.relative_to(RACINE)} ; "
          f"page web : {(dossier_site / 'index.html').relative_to(RACINE)}")
    if args.dry_run:
        # Jamais d'envoi en dry-run : on montre seulement la notification qui partirait.
        n = construire_notif(rapport, cfg, mode)
        print("Notification (dry-run, non envoyée) :" if n else "Pas de notification pour ce passage.")
        if n:
            print(f"  {n['title']}\n" + "\n".join("  " + l for l in n["message"].split("\n")))
    else:
        titre = notifier(rapport, cfg, donnees, mode)
        if titre:
            print(f"Notification envoyée : {titre}")
            chemin_donnees.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
    print(f"{client.appels} requêtes utilisées, reste aujourd'hui : {client.restant_jour}")
    for a in donnees["alertes"]:
        print(f"ALERTE : {a}")
    # Un passage sans aucun match récupéré à cause d'une erreur = échec visible dans Actions.
    if not donnees["matchs"] and donnees["alertes"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
