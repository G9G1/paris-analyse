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

## 2 bis. 20 € par semaine, le meilleur jour

Le budget est de **20 € par semaine** (4 combinés × 5 €), du lundi au dimanche, joués **un seul jour :
le meilleur**. Chaque matin, le script compare le programme du jour (matchs des compétitions suivies,
pondérés par leur priorité) à celui des jours restants de la semaine (1 requête par jour, gardée 2 jours) :
- on joue aujourd'hui si la journée propose au moins 3 combinés fiables dont le sécurité, et qu'aucun
  jour restant de la semaine n'est nettement plus chargé (+20 %) ;
- sinon on attend (« Samedi sera plus intéressant… ») ; une semaine sans rien de fiable = 0 € joué ;
- **une semaine sans jouer → la semaine suivante, 2 séances possibles** (2 × 20 €), par exemple un
  soir de Ligue des champions / Ligue Europa puis le week-end.
- **semaine suivante vide** (fêtes, trêve) : à partir du jeudi, l'outil lit le programme réel de la
  semaine d'après (7 requêtes). S'il y a moins de 5 matchs suivis (`semaine.semaine_vide_matchs`), son
  budget est avancé : 2 séances possibles cette semaine, et pas de report en plus après la trêve.

Les séances décidées sont notées dans `history/semaine.json`. **Tu n'as finalement pas joué ?** Sur la
page, clique « 🙅 Je n'ai pas joué cette semaine » : GitHub s'ouvre avec la note déjà remplie
(`history/pas-joue/<lundi>.txt`), clique « Commit changes ». Au passage suivant, cette semaine ne compte
plus (et la suivante passe à 2 séances). Depuis le PC : `python -m paris --pas-joue`, puis commit et push. Le rapport et la page commencent par
« ✅ Aujourd'hui, on joue » ou « ⏸️ Aujourd'hui, on ne joue pas », avec la raison.

## 2 ter. Notifications sur le téléphone (ntfy)

Le script envoie une notification **seulement le jour choisi pour jouer** (aucune les autres jours) :
« ⚽ On joue aujourd'hui 19/12 : 4 combinés (20 €) », puis chaque combiné avec son **heure limite**
(le coup d'envoi de son premier match), la mise, le gain et les paris écrits comme sur Betclic
(« Double chance : Lens ou Nul », « Nombre de buts : Moins de 3,5 buts »…).
Titre « 🔥 Grosse journée » (notification prioritaire) quand il y a beaucoup de matchs ou un match de
sélections / de coupe d'Europe dans les combinés. Le soir (18 h, 20 h 15), une notification
« 🔄 Mise à jour » seulement si les combinés ont changé (compos, rotation, match reporté).

Mise en place (2 minutes) :
1. Installer l'appli **ntfy** (Android / iPhone, gratuite, sans compte).
2. Choisir un nom de « topic » difficile à deviner (il sert de mot de passe : quiconque le connaît
   peut lire tes notifications), par exemple `paris-` suivi de 20 caractères au hasard, et s'y abonner dans l'appli.
3. Le mettre dans le secret GitHub `NTFY_TOPIC` :
   ```powershell
   gh secret set NTFY_TOPIC --repo G9G1/paris-analyse
   ```
Sans ce secret, aucune notification n'est envoyée. Réglages dans `config.yaml` → `notifications`.
Le contenu des notifications (les combinés) transite par le serveur public ntfy.sh.

## 3. Lancer l'analyse

### Automatiquement
Le workflow `.github/workflows/analyse.yml` tourne tout seul :
- **vers 8 h 30 (Paris)** : résultats de la veille (suivi, `history/`) puis passage complet (budget 65 requêtes) ;
- **vers 18 h (Paris)** : mise à jour (budget 15 requêtes) : statuts des matchs, derniers blessés,
  compos officielles des matchs qui commencent dans les 90 minutes, cotes rafraîchies ;
- **vers 20 h 15 (Paris)** : mise à jour « tardive » (budget 15) : compos des matchs de 20 h 45 / 21 h,
  indispensables pour repérer une rotation en coupe.

Les cron GitHub sont en UTC : chaque passage est programmé deux fois (heure d'été / d'hiver) et le
script ne s'exécute qu'à la bonne heure de Paris, une seule fois par jour. GitHub peut retarder
les tâches planifiées de quelques minutes à une demi-heure.

### À la main sur GitHub
Onglet **Actions** → **Analyse des matchs** → **Run workflow**, puis choisir le mode :
`matin`, `soir`, `tardif`, `suivi` (seulement les résultats des jours précédents), `verifier`
(contrôle des IDs de compétitions, 1 requête) ou `dry-run` (exemple sans clé).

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
.\.venv\Scripts\python.exe -m paris --dry-run --mode suivi
```
Il tourne sur les réponses d'API d'exemple de `exemples/` (données fictives) et écrit
`reports/exemple/2026-12-19.md`, puis règle ses paris avec des scores fictifs (`history/exemple/bilan.md`).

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
4. **💶 Tes mises** : les 4 combinés à 5 € (réglable : `combines.mise_par_combine`), soit 20 € par
   séance, avec le gain si ça passe, la chance de passer et l'espérance en euros. Pas de combiné
   fiable = mise gardée.
5. **Combinés** (jamais deux paris sur le même match, probabilité réelle = produit des probabilités) :
   - **sécurité** : cote 3 à 5, le plus probable, **5 matchs maximum**, sans match à risque surprise ;
   - **équilibré** (cote 6 à 10) : combiné simple entre le sécurité et l'audacieux ;
   - **audacieux** : cote 15 à 30, meilleure espérance, 5 matchs maximum ;
   - **🎰 gros coup** : 8 à 10 matchs pour viser un gros gain, avec sa (faible) probabilité réelle et
     une petite mise conseillée.
   Un même match ne figure jamais dans plus de 2 combinés (sauf le gros coup). Chaque combiné court
   affiche aussi ce que donnerait le même niveau de risque sur 10 matchs.
6. **Récapitulatif par heure** : compétition, division de chaque équipe (D1, D2…), favori (cote la
   plus basse), probabilités 1/N/2, cotes moyennes, meilleurs paris.
7. **Détail par match** : division, forme, bilan de la saison, H2H, absents, compos (si publiées) et
   rotation, buts attendus, avertissements, tableau de tous les marchés.

### Règles tirées des paris perdus
- **Coupes** : quand le favori affronte une équipe de division inférieure, « risque surprise » :
  -10 points sur sa victoire s'il joue chez le petit (-5 s'il reçoit), avertissement
  « ⚠️ Match de Coupe : rotation probable », jamais de victoire sèche du favori à l'extérieur
  (🔒 : on propose « favori ou nul » ou un marché de buts), et pas de place dans le combiné sécurité.
  Ce malus ne crée jamais de VALUE sur l'outsider. Coupe serrée : seulement les doubles chances.
- **Rotation** : quand les compos sont sorties, chaque titulaire est comparé au onze habituel
  (titulaires les plus fréquents des derniers matchs de championnat connus).
- **t. rég** : un match de coupe nul à la 90e est un **NUL**, même si une équipe se qualifie ensuite.
- **Favori** : toujours l'équipe à la cote la plus basse, jamais la « grosse » équipe sur le papier.

### Suivi des résultats (`history/`)
Chaque matin, les paris conseillés de la veille (tops + combinés) sont réglés sur le **score à 90 min** :
`history/AAAA-MM-JJ.json`. `history/bilan.md` donne le taux de réussite par étiquette (SOLIDE, VALUE),
par type de pari (victoire sèche, double chance, buts…), par compétition, en coupe / championnat,
et pour chaque combiné, avec l'argent misé, récupéré et le bilan en euros. Si une catégorie réussit moins que prévu (≥ 30 paris, plus de 5 points sous la
prévision), c'est signalé en haut du rapport et ses probabilités sont baissées (facteur réel / prévu,
au moins 0,80). `history/equipes.json` et `history/compos.json` mémorisent la division de chaque équipe
et les compos passées.

Repères :
- **t. rég** = temps réglementaire : 90 min + arrêts de jeu, **sans prolongation ni tirs au but**
  (attention en coupe : « victoire » ne veut pas dire « qualification »).
- **⚠️ EN COURS / ⛔ TERMINÉ / ⛔ REPORTÉ / DÉJÀ COMMENCÉ** : à ne pas jouer en pré-match.
- **🚫 À ÉVITER** : match trop serré ou données manquantes.
- Les cotes sont des **moyennes de bookmakers** (Betclic n'est pas interrogé) : vérifiez la cote
  réelle sur Betclic avant de jouer.

Le `.json` contient les mêmes informations, structurées (c'est lui que Claude lit).

### La page web (`site/index.html`)
À chaque passage, le script génère une petite page web autonome (un seul fichier, aucune connexion
nécessaire) : `site/index.html` (dernier jour) et `site/AAAA-MM-JJ.html` (chaque jour).
On l'ouvre d'un double-clic après `git pull`. Onglets :
- **🎯 Ce soir** : ce qu'il faut jouer au total (4 × 5 €) et le gain maximum ;
- **🛡️ Sécurité, ⚖️ Équilibré, 🚀 Audacieux, 🎰 Gros coup** : les paris exacts à saisir sur Betclic
  (marché puis choix à cliquer, ex. « Double chance » → « Lens ou Nul »), avec
  une case à cocher pour chaque pari saisi, la mise, le gain si ça passe et la chance de passer ;
- **📋 Matchs** : les matchs jouables (division, favori, avertissements, meilleurs paris) ;
- **📈 Bilan** : argent misé, récupéré, bilan, réussite par type de pari.

```powershell
git pull
start site\index.html
```

Le dépôt étant privé, GitHub Pages n'est pas disponible avec un compte gratuit (il faut GitHub Pro,
ou rendre le dépôt public, ce qui exposerait les rapports à tout le monde).

## 5. Réglages (`config.yaml`)

Tout est modifiable sans toucher au code :
- `competitions` : ajouter / retirer une compétition (id API, priorité 1 à 3, type) ;
- `budget` : requêtes par passage ;
- `modele` : poids du Poisson vs predictions, lissage, malus d'absence, joueurs clés ;
- `seuils` : SOLIDE, VALUE, match serré, cote minimale ;
- `combines` : fourchettes de cotes, nombre de sélections, équilibré, gros coup ;
- `semaine` : budget par séance, 2 séances max après une semaine sans jeu, combinés minimum ;
- `coupes` : malus du risque surprise, seuil de rotation ; `divisions` : niveau de chaque championnat ;
- `suivi` : nombre de paris et écart à partir desquels une catégorie est jugée sous-performante.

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
  (`odds?fixture=ID`). Coût : environ 2 requêtes par match, soit ~30 matchs analysés par matin
  (priorité 1 d'abord), plus 1 requête par équipe de coupe dont la division est inconnue.
- `fixtures?ids=…` et `fixtures?team=…&last=5` sont refusés : les compos viennent de
  `fixtures/lineups?fixture=ID`, et les derniers matchs de chaque équipe sont mémorisés à partir des
  matchs de chaque jour (le onze habituel devient fiable après une à deux semaines de fonctionnement).
- Sans classement complet, le rang et les points ne s'affichent pas, et la moyenne de buts de la
  ligue est une valeur par défaut (réglable par compétition dans `config.yaml`).
- Avec un plan payant, mettre `plan_gratuit: false` : le script utilise alors `standings` et les cotes
  groupées par compétition.

## Structure

```
paris/            code (api, collecte, modele, cotes, analyse, rapport, memoire, suivi)
exemples/         réponses d'API d'exemple + générateur (dry-run, tests)
tests/            tests pytest
reports/          rapports quotidiens (.md + .json)
data/             données brutes du jour (réutilisées par les passages du soir)
history/          résultats des paris conseillés, bilan, mémoire des équipes et des compos
site/             page web locale (index.html = dernier jour)
config.yaml       réglages
```
