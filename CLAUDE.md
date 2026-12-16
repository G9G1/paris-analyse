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
4. S'appuyer sur `top_solides`, `top_value` et `combines` (déjà calculés), ou composer à partir de
   `matchs[].marches` : un seul pari par match, uniquement des marchés étiquetés `SOLIDE` ou `VALUE`.
   Ignorer les paris étiquetés `SUSPECT` (sauf à le signaler).
5. Pour chaque sélection, donner : heure, match, pari (préciser **t. rég** = 90 min, sans prolongation
   ni tirs au but), notre probabilité, la cote moyenne. Donner la cote totale et la probabilité du
   combiné (produit des probabilités).
6. Rappeler que les cotes du rapport sont des **moyennes de bookmakers** : vérifier la cote réelle sur
   Betclic avant de valider (elle peut être plus basse). Si la cote Betclic est nettement plus basse,
   la value peut disparaître.
7. Rester honnête : ce sont des estimations ; aucun pari n'est sûr. Pas d'incitation à miser plus.
