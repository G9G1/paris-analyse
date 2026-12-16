"""Notification sur le téléphone (ntfy) : "aujourd'hui il faut jouer", avec les combinés.

- Matin : une notification s'il y a au moins un combiné à jouer (option : aussi les jours sans).
- Soir / tardif : une notification seulement si les combinés ont changé depuis la dernière.
- Chaque combiné est donné avec son HEURE LIMITE : le coup d'envoi de son premier match
  (les matchs ne commencent pas tous à la même heure : il faut le saisir avant).

Envoi : POST JSON sur https://ntfy.sh/ (doc vérifiée le 16/12/2026 : champs topic, title,
message, tags, priority 1-5, click ; message limité à 4 096 octets). Le topic vient de la
variable d'environnement NTFY_TOPIC (secret GitHub), jamais du code.
"""

from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)

NOMS = [("securite", "🛡️", "Sécurité"), ("systeme", "🔁", "Système"),
        ("audacieux", "🚀", "Audacieux"), ("gros_coup", "🎰", "Gros coup")]
TAILLE_MAX = 4000  # octets, sous la limite de 4 096 de ntfy


def _co(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def _eur(x: float) -> str:
    return f"{x:.2f} €".replace(".", ",").replace(",00 €", " €")


def _pc(x: float) -> str:
    return f"{x * 100:.1f} %".replace(".", ",") if x < 0.1 else f"{round(x * 100)} %"


def heure_limite(c: dict) -> str:
    """Coup d'envoi du premier match du combiné : à saisir avant."""
    return min(s["heure"] for s in c["selections"])


def signature(r: dict) -> str:
    """Empreinte des combinés (pour ne notifier le soir que s'ils ont changé)."""
    parties = []
    for cle, _, _ in NOMS:
        c = (r.get("combines") or {}).get(cle)
        parties.append(cle + ":" + (",".join(f"{s['match_id']}-{s['code']}" for s in c["selections"]) if c else "-"))
    return "|".join(parties)


def grosse_journee(r: dict, cfg: dict) -> bool:
    seuil = (cfg.get("notifications") or {}).get("grosse_journee_matchs", 15)
    types = {a["id"]: a["type"] for a in r["matchs"]}
    speciaux = any(types.get(s["match_id"]) in ("selection", "europe")
                   for c in (r.get("combines") or {}).values() if c for s in c["selections"])
    return r["nb_jouables"] >= seuil or speciaux


def construire(r: dict, cfg: dict, mode: str = "matin") -> dict | None:
    """Notification à envoyer (titre, message, priorité…) ou None s'il n'y a rien à dire."""
    ncfg = cfg.get("notifications") or {}
    combis = [(cle, ic, nom, r["combines"][cle]) for cle, ic, nom in NOMS
              if (r.get("combines") or {}).get(cle)]
    jj = f"{r['date'][8:10]}/{r['date'][5:7]}"
    lien = (ncfg.get("lien") or "").format(date=r["date"]) or None
    if not combis:
        if mode != "matin" or not ncfg.get("si_rien_a_jouer"):
            return None
        return {"title": f"⚽ {jj} : rien de fiable aujourd'hui",
                "message": f"{r['nb_matchs']} matchs analysés, aucun combiné fiable. Garde ta mise pour une autre séance.",
                "tags": ["soccer"], "priority": 2, "click": lien}
    total = sum(c["mise"] for *_, c in combis)
    gros = grosse_journee(r, cfg)
    debut = "🔄 Mise à jour" if mode != "matin" else ("🔥 Grosse journée" if gros else "⚽ À jouer aujourd'hui")
    titre = f"{debut} {jj} : {len(combis)} combiné{'s' if len(combis) > 1 else ''} ({_eur(total)})"
    blocs = []
    for cle, ic, nom, c in sorted(combis, key=lambda x: heure_limite(x[3])):
        if cle == "systeme":
            tete = (f"{ic} {nom} {c['format']} — avant {heure_limite(c)} — {_eur(c['mise'])} "
                    f"({c['nb_combinaisons']} × {_eur(c['mise_unitaire'])}) → jusqu'à {_eur(c['gain_potentiel'])} "
                    f"({_pc(c['proba_au_moins_k'])} d'avoir ≥ {c['k']} bons)")
        else:
            tete = (f"{ic} {nom} — avant {heure_limite(c)} — {_eur(c['mise'])} → {_eur(c['gain_potentiel'])} "
                    f"(cote {_co(c['cote_totale'])}, {_pc(c['proba'])})")
        lignes = [tete] + [f"• {s['heure']} {s['match']} : {s['libelle'].replace(' (t. rég)', '')} ({_co(s['cote'])})"
                           for s in c["selections"]]
        blocs.append("\n".join(lignes))
    pied = "Paris en temps réglementaire (90 min). Vérifie les cotes sur Betclic."
    message = "\n\n".join(blocs + [pied])
    if len(message.encode("utf-8")) > TAILLE_MAX:
        # Trop long (gros coup à 10 matchs…) : seulement les en-têtes des combinés.
        message = "\n".join(b.split("\n")[0] for b in blocs) + "\n\nDétail dans le rapport du jour. " + pied
    return {"title": titre, "message": message, "tags": ["soccer", "moneybag"],
            "priority": 4 if gros else 3, "click": lien}


def envoyer(notif: dict, cfg: dict, topic: str | None = None, session=None) -> bool:
    """POST JSON vers ntfy. Faux (sans planter) si pas de topic ou en cas d'erreur réseau."""
    topic = (topic or os.environ.get("NTFY_TOPIC", "")).strip()
    if not topic:
        log.info("Pas de NTFY_TOPIC : notification non envoyée.")
        return False
    corps = {"topic": topic, **{k: v for k, v in notif.items() if v is not None}}
    try:
        rep = (session or requests).post((cfg.get("notifications") or {}).get("serveur", "https://ntfy.sh/"),
                                         json=corps, timeout=20)
        if rep.status_code >= 400:
            log.warning("Notification refusée par ntfy (HTTP %s)", rep.status_code)
            return False
    except requests.RequestException as exc:
        log.warning("Notification non envoyée : %s", exc)
        return False
    return True


def notifier(r: dict, cfg: dict, donnees: dict, mode: str, session=None) -> str | None:
    """Envoie la notification du passage si elle est utile ; garde la trace dans les données du jour.

    Retourne le titre envoyé (ou None).
    """
    ncfg = cfg.get("notifications") or {}
    if not ncfg.get("actif", True):
        return None
    sig = signature(r)
    deja = donnees.setdefault("notifications", [])
    if mode == "matin":
        if any(n["mode"] == "matin" for n in deja):
            return None  # une seule notification du matin par jour
    else:
        # Soir / tardif : seulement si les combinés ont changé depuis la dernière notification.
        if not ncfg.get("mises_a_jour", True) or (deja and deja[-1]["signature"] == sig):
            return None
    notif = construire(r, cfg, mode)
    if not notif:
        return None
    if envoyer(notif, cfg, session=session):
        deja.append({"mode": mode, "heure": r["genere_le"], "signature": sig, "titre": notif["title"]})
        return notif["title"]
    return None
