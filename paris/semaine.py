"""Budget de la semaine : 20 € joués le MEILLEUR jour, pas tous les jours.

- Une séance (4 combinés × 5 € = 20 €) par semaine, du lundi au dimanche.
- Une semaine sans séance -> la semaine suivante, 2 séances possibles (programme chargé :
  Ligue des champions, Ligue Europa, gros week-end…). Jamais plus de `max_seances_semaine`.
- Chaque matin : on compare le programme du jour à celui des jours restants de la semaine
  (fixtures?date, 1 requête par jour, gardé en mémoire 2 jours). On joue aujourd'hui seulement
  si la journée propose assez de combinés fiables ET qu'il n'y a pas (assez) de jours meilleurs
  plus tard dans la semaine pour les séances qui restent.

Les séances décidées sont notées dans history/semaine.json.
"""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path

from .api import ErreurAPI, QuotaAtteint

log = logging.getLogger(__name__)

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
FICHIER = "semaine.json"


DOSSIER_PAS_JOUE = "pas-joue"  # history/pas-joue/<lundi>.txt = "je n'ai pas joué cette semaine"


def charger(dossier: Path) -> dict:
    f = Path(dossier) / FICHIER
    etat = (json.loads(f.read_text(encoding="utf-8")) if f.exists()
            else {"debut": None, "seances": [], "programme": {}})
    pj = Path(dossier) / DOSSIER_PAS_JOUE
    etat["pas_joue"] = sorted(p.stem for p in pj.glob("*.txt")) if pj.exists() else []
    return etat


def marquer_pas_joue(dossier: Path, jour: date) -> Path:
    """Note que la semaine de `jour` n'a pas été jouée (crée history/pas-joue/<lundi>.txt)."""
    lundi = _lundi(jour)
    f = Path(dossier) / DOSSIER_PAS_JOUE / f"{lundi.isoformat()}.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"Pas joué la semaine du {lundi:%d/%m/%Y}.\n", encoding="utf-8")
    return f


def sauver(etat: dict, dossier: Path, aujourdhui: date) -> None:
    etat = {k: v for k, v in etat.items() if k != "pas_joue"}  # relu depuis history/pas-joue/
    # On oublie le programme des jours passés.
    etat["programme"] = {d: v for d, v in etat["programme"].items() if d >= aujourdhui.isoformat()}
    Path(dossier).mkdir(parents=True, exist_ok=True)
    (Path(dossier) / FICHIER).write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")


def programme_jour(matchs: list[dict], cfg: dict) -> dict:
    """Score d'une journée : matchs des compétitions suivies, pondérés par leur priorité."""
    comps = {c["id"]: c for c in cfg["competitions"]}
    poids = {int(k): v for k, v in (cfg.get("semaine") or {}).get("poids_priorite", {1: 3, 2: 2, 3: 1}).items()}
    score, nb, compte = 0, 0, {}
    for m in matchs:
        c = comps.get(m["league"]["id"])
        if not c:
            continue
        nb += 1
        score += poids.get(c["priorite"], 1)
        if c["priorite"] == 1:
            compte[c["nom"]] = compte.get(c["nom"], 0) + 1
    return {"nb_matchs": nb, "score": score,
            "competitions": [n for n, _ in sorted(compte.items(), key=lambda x: -x[1])]}


def jours_restants(aujourdhui: date) -> list[date]:
    """Jours suivants de la même semaine (jusqu'au dimanche)."""
    return [aujourdhui + timedelta(days=i) for i in range(1, 7 - aujourdhui.weekday())]


def mettre_a_jour_programme(client, cfg: dict, etat: dict, aujourdhui: date) -> None:
    """Récupère le programme des jours restants de la semaine (cache de 2 jours)."""
    sc = cfg.get("semaine") or {}
    jours = jours_restants(aujourdhui)[: sc.get("regarder_jours", 6)]
    if aujourdhui.weekday() >= 3:
        # À partir du jeudi : programme de la semaine prochaine (7 requêtes, gardé en mémoire)
        # pour savoir si elle est vide (fêtes…) et avancer son budget sur celle-ci.
        lundi_suiv = _lundi(aujourdhui) + timedelta(days=7)
        jours += [lundi_suiv + timedelta(days=i) for i in range(7)]
    for j in jours:
        cle = j.isoformat()
        deja = etat["programme"].get(cle)
        if deja and (aujourdhui - date.fromisoformat(deja["recupere_le"])).days < 2:
            continue
        try:
            data = client.get("fixtures", date=cle, timezone=cfg.get("fuseau", "Europe/Paris"))
        except QuotaAtteint:
            log.warning("Quota : programme de la semaine incomplet")
            return
        except ErreurAPI as exc:
            log.warning("Programme du %s indisponible : %s", cle, exc)
            return
        etat["programme"][cle] = {**programme_jour(data.get("response") or [], cfg),
                                  "recupere_le": aujourdhui.isoformat()}


def _lundi(d: date) -> date:
    return d - timedelta(days=d.weekday())


def semaine_suivante_vide(etat: dict, cfg: dict, lundi: date) -> bool:
    """La semaine d'après (lue dans le vrai programme) n'a quasiment pas de matchs suivis
    (fêtes, trêve internationale…) : son budget est avancé sur cette semaine.
    Faux tant que ses 7 jours ne sont pas tous connus."""
    seuil = (cfg.get("semaine") or {}).get("semaine_vide_matchs", 5)
    jours = [(lundi + timedelta(days=7 + i)).isoformat() for i in range(7)]
    if not all(j in etat["programme"] for j in jours):
        return False
    return sum(etat["programme"][j]["nb_matchs"] for j in jours) < seuil

def decider(etat: dict, cfg: dict, aujourdhui: date, prog_jour: dict, combines: dict) -> dict:
    """Faut-il jouer aujourd'hui ? Retourne la décision, sa raison et le programme de la semaine."""
    sc = cfg.get("semaine") or {}
    budget = sc.get("budget_seance", 20.0)
    lundi = _lundi(aujourdhui)
    # Les semaines marquées « pas joué » (bouton de la page) ne comptent aucune séance.
    annulees = set(etat.get("pas_joue") or [])
    seances = [s for s in etat.get("seances") or [] if _lundi(date.fromisoformat(s["date"])).isoformat() not in annulees]
    jouees = [s for s in seances if lundi.isoformat() <= s["date"] < aujourdhui.isoformat()]
    deja_aujourdhui = any(s["date"] == aujourdhui.isoformat() for s in seances)
    # Report d'une semaine sans jeu (seulement si l'outil tournait déjà la semaine dernière).
    lundi_prec = lundi - timedelta(days=7)
    semaine_prec = [s for s in seances if lundi_prec.isoformat() <= s["date"] < lundi.isoformat()]
    # (pas de report si la semaine dernière était vide : son budget a déjà été avancé)
    vides = etat.setdefault("semaines_vides", [])
    report = bool(etat.get("debut") and etat["debut"] <= lundi_prec.isoformat() and not semaine_prec
                  and lundi_prec.isoformat() not in vides)
    # Semaine prochaine sans matchs (vu dans le programme réel) : on avance son budget ici.
    avance = semaine_suivante_vide(etat, cfg, lundi)
    if avance and (lundi + timedelta(days=7)).isoformat() not in vides:
        vides.append((lundi + timedelta(days=7)).isoformat())
    prevues = min(1 + report + avance, sc.get("max_seances_semaine", 2))
    restantes = prevues - len(jouees)

    futurs = [{"date": j.isoformat(), "jour": JOURS[j.weekday()], **etat["programme"][j.isoformat()]}
              for j in jours_restants(aujourdhui) if j.isoformat() in etat["programme"]]
    programme = [{"date": aujourdhui.isoformat(), "jour": JOURS[aujourdhui.weekday()], **prog_jour}] + futurs
    nb_combines = sum(1 for c in combines.values() if c)
    fiable = nb_combines >= sc.get("min_combines", 3) and bool(combines.get("securite"))
    # Jours plus chargés plus tard dans la semaine (marge de 20 % pour ne pas attendre pour rien).
    meilleurs = sorted((j for j in futurs if j["score"] > prog_jour["score"] * 1.2), key=lambda j: -j["score"])

    def res(jouer: bool, raison: str) -> dict:
        return {"jouer": jouer, "raison": raison, "budget_seance": budget, "seances_prevues": prevues,
                "lundi": lundi.isoformat(), "semaine_pas_jouee": lundi.isoformat() in annulees,
                "seances_jouees": len(jouees), "seance_numero": len(jouees) + 1 if jouer else None,
                "nb_combines": nb_combines, "programme": programme}

    if deja_aujourdhui:
        return res(True, "Séance du jour déjà décidée ce matin.")
    if restantes <= 0:
        return res(False, f"Tes {eur(budget * prevues)} de la semaine sont déjà joués : prochaine séance "
                          "la semaine prochaine.")
    if not fiable:
        return res(False, f"Pas assez de paris fiables aujourd'hui ({nb_combines} combiné(s) sur 4, il en faut "
                          f"{sc.get('min_combines', 3)} dont le sécurité) : on garde les {eur(budget)}.")
    if len(meilleurs) >= restantes:
        j = meilleurs[0]
        return res(False, f"{j['jour'].capitalize()} {j['date'][8:10]}/{j['date'][5:7]} sera plus intéressant "
                          f"({j['nb_matchs']} matchs suivis contre {prog_jour['nb_matchs']} aujourd'hui) : "
                          f"on garde les {eur(budget)} pour ce jour-là.")
    txt = (f"Meilleure journée de la semaine : {prog_jour['nb_matchs']} matchs suivis, {nb_combines} combinés fiables."
           if not futurs or not meilleurs else
           f"Bonne journée ({prog_jour['nb_matchs']} matchs suivis) et il te reste {restantes} séances cette semaine.")
    if prevues > 1:
        txt += (f" Séance {len(jouees) + 1}/{prevues} de la semaine ("
                + ("presque pas de matchs la semaine prochaine, son budget est avancé" if avance
                   else "la semaine dernière, tu n'as pas joué") + ").")
    return res(True, txt)


def noter_seance(etat: dict, aujourdhui: date, mise: float) -> None:
    if not any(s["date"] == aujourdhui.isoformat() for s in etat["seances"]):
        etat["seances"].append({"date": aujourdhui.isoformat(), "mise": round(mise, 2)})


def eur(x: float) -> str:
    return f"{x:.2f} €".replace(".", ",").replace(",00 €", " €")
