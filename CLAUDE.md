# Instructions pour Claude

Ce dépôt produit chaque jour un rapport d'analyse des matchs de football :
`reports/AAAA-MM-JJ.json` (données complètes) et `reports/AAAA-MM-JJ.md` (lecture humaine).
Les fichiers de `reports/exemple/` sont des données FICTIVES de démonstration : ne jamais s'en servir pour un vrai pari.

## Quand on me demande « fais-moi un combiné pour ce soir » (ou un pari, un top…)

1. `git pull` pour avoir le dernier rapport, puis lire `reports/<date du jour>.json`
   (date de Paris). S'il n'existe pas, le dire et proposer de lancer le workflow.
2. Regarder `passages` : si le passage du soir a eu lieu, les statuts, absents et compos sont à jour.
   Lire `alertes` (quota atteint, données partielles…) et les signaler.
3. Ne retenir que les matchs avec `"jouable": true` dont l'heure (`heure`, heure de Paris) est
   après l'heure actuelle. Jamais de match `en_cours`, `termine`, `annule` ou `commence?`, ni
   de match avec `a_eviter` non vide.
4. S'appuyer sur `top_solides`, `top_value` et `combines` (`securite`, `equilibre`, `audacieux`,
   `gros_coup`, déjà calculés), ou composer à partir de `matchs[].marches` : un seul pari par match,
   uniquement des marchés étiquetés `SOLIDE` ou `VALUE`. Ignorer les paris étiquetés `SUSPECT` et les
   marchés avec un champ `bloque` (règle de coupe), sauf à le signaler.
   Règles tirées des paris perdus de l'utilisateur, à respecter aussi quand je compose moi-même :
   - **4 à 5 matchs maximum** par combiné ; donner la proba réelle ET ce que 10 matchs donneraient.
     Seule exception : le « gros coup » (8 à 10 matchs) quand l'utilisateur veut viser gros ; toujours
     afficher sa probabilité réelle (souvent 1 à 5 %) et conseiller une petite mise.
   - Plusieurs combinés le même jour : un même match dans **2 combinés au plus** (hors gros coup).
   - Pas de match avec `risque_surprise` dans un combiné sécurité ; jamais de victoire sèche d'un
     favori à l'extérieur chez une petite équipe en coupe (proposer « favori ou nul » ou des buts).
   - Coupe serrée : doubles chances seulement.
   - Le favori est l'équipe à la cote la plus basse (`favori`), jamais la « grosse » équipe sur le papier ;
     citer la division (`divisions`) et la rotation (`rotation`) quand elles sont connues.
   - Uniquement des combinés simples (pas de « système »). Écrire chaque pari comme sur Betclic :
     `marche_betclic` puis `choix_betclic` (ex. « Double chance : Lens ou Nul »).
   - Lire `semaine` : budget de **20 € par semaine**, joué le meilleur jour (2 séances possibles après
     une semaine sans jeu). Si `semaine.jouer` est faux, le dire et donner la raison (meilleur jour à venir).
   - Lire `corrections` (catégories qui réussissent moins que prévu) et `history/bilan.md`, et le dire.
   - L'utilisateur joue en général **4 combinés à 5 € = 20 € par séance**, une séance par semaine
     (week-end ou soir de coupe). Donner pour chaque combiné le gain en euros pour 5 € ; s'il n'y a
     pas de combiné fiable, le dire franchement plutôt que de forcer.
   - Toujours donner l'**heure limite** de chaque combiné (heure du premier match : à saisir avant).
5. Pour chaque sélection, donner : heure, match, pari (préciser **t. rég** = 90 min, sans prolongation
   ni tirs au but : un match de coupe nul à la 90e est un NUL), notre probabilité, la cote moyenne. Donner la cote totale et la probabilité du
   combiné (produit des probabilités).
6. Rappeler que les cotes du rapport sont des **moyennes de bookmakers** : vérifier la cote réelle sur
   Betclic avant de valider (elle peut être plus basse). Si la cote Betclic est nettement plus basse,
   la value peut disparaître.
7. Rester honnête : ce sont des estimations ; aucun pari n'est sûr. Pas d'incitation à miser plus.
