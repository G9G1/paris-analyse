# paris-analyse

Outil d'analyse des matchs de football du jour pour affiner ses paris sportifs.
Chaque jour, GitHub Actions collecte les données de l'[API-Football](https://www.api-football.com/)
(championnats + coupes), les analyse (modèle de Poisson + predictions + cotes) et commit un rapport
dans `reports/AAAA-MM-JJ.md` (+ `.json`).

Ensuite, il suffit de demander à Claude « fais-moi un combiné pour ce soir » : il lit le rapport du
jour (voir `CLAUDE.md`) et propose des paris déjà vérifiés.

> ⚠️ Ce sont des estimations statistiques, pas des certitudes. Ne misez que ce que vous pouvez perdre.
> Aide : Joueurs Info Service, 09 74 75 13 13.

---

## 1. Installation (en local)

Prérequis : Python 3.12.

```powershell
git clone https://github.com/G9G1/paris-analyse.git
cd paris-analyse
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

(Sous macOS/Linux : `source .venv/bin/activate` puis `pip install -r requirements.txt`.)

Dépendances : `requests`, `pyyaml`, `tzdata` (fuseaux horaires sous Windows) et `pytest`.

## 2. Ajouter la clé API dans GitHub (secret `API_FOOTBALL_KEY`)

La clé n'est **jamais** écrite dans le code : le workflow la lit dans un secret GitHub.

**Par le site GitHub :**
1. Ouvrir le dépôt → **Settings** → **Secrets and variables** → **Actions**.
2. **New repository secret**.
3. Name : `API_FOOTBALL_KEY` ; Secret : votre clé (tableau de bord sur dashboard.api-football.com).
4. **Add secret**.

**Ou en ligne de commande** (la commande demande la valeur, qui n'apparaît pas à l'écran) :

```powershell
gh secret set API_FOOTBALL_KEY --repo G9G1/paris-analyse
```

## 3. Lancer l'analyse

### Automatiquement
Le workflow `.github/workflows/analyse.yml` tourne tout seul :
- **vers 8 h 30 (Paris)** : passage complet (budget 75 requêtes) ;
- **vers 18 h (Paris)** : mise à jour (budget 20 requêtes) : statuts des matchs, derniers blessés,
  compos officielles des matchs qui commencent dans les 90 minutes, cotes rafraîchies.

Les cron GitHub sont en UTC : chaque passage est programmé deux fois (heure d'été / d'hiver) et le
script ne s'exécute qu'à la bonne heure de Paris, une seule fois par jour. GitHub peut retarder
les tâches planifiées de quelques minutes à une demi-heure.

### À la main sur GitHub
Onglet **Actions** → **Analyse des matchs** → **Run workflow**, puis choisir le mode :
`matin`, `soir`, `verifier` (contrôle des IDs de compétitions, 1 requête) ou `dry-run` (exemple sans clé).

Ou en ligne de commande :

```powershell
gh workflow run analyse.yml --repo G9G1/paris-analyse -f mode=matin
```

### En local
```powershell
$env:API_FOOTBALL_KEY = "votre-clé"      # seulement pour cette fenêtre de terminal
.\.venv\Scripts\python.exe -m paris --mode matin
.\.venv\Scripts\python.exe -m paris --mode soir
.\.venv\Scripts\python.exe -m paris --mode verifier
```

### Régénérer le rapport sans requête
Après un changement de `config.yaml`, recalculer le rapport du jour à partir des données déjà
collectées (`data/AAAA-MM-JJ.json`), sans consommer de quota :
```powershell
.\.venv\Scripts\python.exe -m paris --sans-collecte
```

### Sans clé : mode `--dry-run`
```powershell
.\.venv\Scripts\python.exe -m paris --dry-run --mode matin
.\.venv\Scripts\python.exe -m paris --dry-run --mode soir
```
Il tourne sur les réponses d'API d'exemple de `exemples/` (données fictives) et écrit
`reports/exemple/2026-12-19.md`.

### Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## 4. Lire le rapport

`reports/AAAA-MM-JJ.md` contient, dans l'ordre :

1. **Alertes** : quota atteint, endpoint refusé, données partielles.
2. **Top 10 paris solides du jour** : nos probabilités ≥ 70 % (un pari par match).
3. **Top value bets** : notre probabilité dépasse d'au moins 5 points celle de la cote moyenne
   (marge du bookmaker retirée). Les paris **SUSPECT** (plus de 20 points d'écart avec le marché,
   dans un sens ou dans l'autre : presque toujours un manque de données) sont exclus des tops et
   des combinés, mais restent visibles dans la fiche du match.
4. **Combinés** : un combiné **sécurité** (cote 3 à 5, le plus probable) et un combiné **audacieux**
   (cote 15 à 30, meilleure espérance), jamais deux paris sur le même match, avec leur probabilité
   estimée (produit des probabilités).
5. **Récapitulatif par heure** : compétition, favori, probabilités 1/N/2, cotes moyennes, meilleurs paris.
6. **Détail par match** : forme, bilan de la saison, H2H, absents, compos (si publiées), buts attendus
   et tableau de tous les marchés (notre proba, cote moyenne, proba de la cote, écart, étiquette).

Repères :
- **t. rég** = temps réglementaire : 90 min + arrêts de jeu, **sans prolongation ni tirs au but**
  (attention en coupe : « victoire » ne veut pas dire « qualification »).
- **⚠️ EN COURS / ⛔ TERMINÉ / ⛔ REPORTÉ / DÉJÀ COMMENCÉ** : à ne pas jouer en pré-match.
- **🚫 À ÉVITER** : match trop serré ou données manquantes.
- Les cotes sont des **moyennes de bookmakers** (Betclic n'est pas interrogé) : vérifiez la cote
  réelle sur Betclic avant de jouer.

Le `.json` contient les mêmes informations, structurées (c'est lui que Claude lit).

## 5. Réglages (`config.yaml`)

Tout est modifiable sans toucher au code :
- `competitions` : ajouter / retirer une compétition (id API, priorité 1 à 3, type) ;
- `budget` : requêtes par passage ;
- `modele` : poids du Poisson vs predictions, lissage, malus d'absence, joueurs clés ;
- `seuils` : SOLIDE, VALUE, match serré, cote minimale ;
- `combines` : fourchettes de cotes et nombre de sélections.

## 6. Méthode

1. **Buts attendus (Poisson)** : forces d'attaque et de défense à domicile / à l'extérieur
   (buts marqués et encaissés par match ÷ moyenne de la ligue, lissées sur 3 matchs fictifs),
   mélangées à 85/15 avec la forme des 5 derniers matchs. Il faut au moins 5 matchs joués par
   équipe dans la compétition, sinon (coupes) pas de Poisson.
2. **Probabilités** : matrice des scores 0-10 → 1N2, double chance, +1,5 / +2,5 / -3,5 buts, les 2 marquent.
3. **Mélange avec predictions de l'API** sur le 1N2 : 70/30 en championnat, 60/40 en coupe d'Europe,
   50/50 en coupe nationale (Poisson/predictions). Sans statistiques (coupe), les predictions sont
   mélangées avec le marché (30/70), aucune VALUE n'est signalée et un SOLIDE doit être confirmé
   par la cote. Pourquoi pas 50/50 partout ? Testé sur données réelles, les pourcentages de
   predictions sont grossiers (souvent 10/45/45, nuls surestimés) et créaient de fausses value bets.
4. **Absents** : -3 % de buts attendus par absent, -1,5 % par incertain, plafonné à -15 %.
5. **Cotes** : moyenne de tous les bookmakers renvoyés par l'API, marge retirée par normalisation.

### Limites du plan gratuit (vérifiées le 16/12/2026)
- 100 requêtes / jour et 10 / minute : le script respecte un budget, lit le header
  `x-ratelimit-requests-remaining`, fait une pause de 6,5 s entre deux appels et s'arrête proprement.
- La **saison en cours est refusée** pour `standings` et pour `odds?league=…&season=…` :
  le script lit donc les stats de saison dans `predictions` et demande les cotes match par match
  (`odds?fixture=ID`). Coût : environ 2 requêtes par match, soit ~35 matchs analysés par matin
  (priorité 1 d'abord).
- `fixtures?ids=…` est refusé : les compos du soir viennent de `fixtures/lineups?fixture=ID`.
- Sans classement complet, le rang et les points ne s'affichent pas, et la moyenne de buts de la
  ligue est une valeur par défaut (réglable par compétition dans `config.yaml`).
- Avec un plan payant, mettre `plan_gratuit: false` : le script utilise alors `standings` et les cotes
  groupées par compétition.

## Structure

```
paris/            code (api, collecte, modele, cotes, analyse, rapport)
exemples/         réponses d'API d'exemple + générateur (dry-run, tests)
tests/            tests pytest
reports/          rapports quotidiens (.md + .json)
data/             données brutes du jour (réutilisées par le passage du soir)
config.yaml       réglages
```
