<!-- Généré depuis report/templates/04-performance-fraude.md.tmpl : ne pas éditer. -->

## 4. Performance de la détection de fraude

### 4.1 Ce qui est mesuré

Une « fraude » dans le banc est une contradiction injectée par le générateur (devis daté avant l'incident, montant déclaré gonflé, ou les deux). C'est un label pour le détecteur, pas une preuve de fraude, et il ne dit rien de l'intention de l'assuré. Le détecteur est évalué comme un classifieur binaire « le dossier doit-il partir en revue fraude ? » sur les contradictions **observables** (label de routage `fraud_review`). Une contradiction masquée par une pièce manquante ou illisible ne peut pas être vue : ces dossiers sont comptés à part (5 en dev, 5 en test) et doivent, eux, partir en revue humaine.

### 4.2 Résultats

| Métrique | dev (200) | test (300) |
|---|---|---|
| Vrais positifs | 32 | 41 |
| Faux positifs | 0 | 0 |
| Faux négatifs | 0 | 5 |
| Vrais négatifs | 168 | 254 |
| Précision revue fraude | 1,00 | 1,00 |
| Rappel revue fraude | 1,00 | 0,89 |
| F1 | 1,00 | 0,94 |
| AUC du score de fraude | 1,00 | 0,95 |
| Décisions automatiques | 90 | 133 |
| Précision des décisions automatiques | 100,0 % | 97,7 % |

Matrice de confusion du routage sur test (lignes : routage attendu ; colonnes : routage produit) :

|  | obtenu : automatic | obtenu : human_review | obtenu : fraud_review |
|---|---|---|---|
| attendu : automatic | 130 | 8 | 0 |
| attendu : human_review | 1 | 115 | 0 |
| attendu : fraud_review | 2 | 3 | 41 |

Lecture : la précision et le rappel portent sur la décision d'envoyer en revue fraude (contradiction matérielle ou risque élevé, règle R5) ; l'AUC porte sur le score continu et mesure sa capacité à classer les dossiers. Distribution des scores : `results/plots/fraud_scores_test.png`.

Le gain d'AUC apporté par le plancher du score (D-19) est mécanique : test 0,94 → 0,95 et dev 0,98 → 0,997, mesurés avant et après le commit `40eb843`. Le plancher place toute contradiction matérielle au-dessus du seuil « élevé », et une « fraude » du banc est justement une contradiction injectée : les dossiers frauduleux remontent donc en tête du classement par construction. Ce gain ne montre pas un meilleur détecteur. Aucun routage ni aucune décision n'a changé.

### 4.3 Faux positifs

Faux positifs de revue fraude : 0 en dev, 0 en test. Un nombre aussi faible tient à la construction du banc plus qu'à une qualité intrinsèque : les dossiers honnêtes du générateur ont un ratio montant déclaré / devis borné et des devis datés après l'incident. Le réglage sur dev montre où les faux positifs apparaissent : abaisser le ratio `AMOUNT_MISMATCH_RATIO` sous la valeur retenue fait partir en revue fraude des dossiers honnêtes (`results/tuning.json`, figure `results/plots/tuning_amount_ratio_dev.png`). En production, des écarts honnêtes plus larges (devis complémentaire, erreur de saisie) produiraient des faux positifs ; c'est la raison pour laquelle une revue fraude est une revue par une personne, jamais un refus.

Zéro faux positif observé ne veut pas dire zéro faux positif. Sur le test de développement, la règle de trois borne la précision de la revue fraude à au moins 92,7 % (à 95 %, sur 41 envois en revue fraude) ; le rappel est de 89,1 %, avec un intervalle à 95 % de 79,3 % à 97,7 % (section 5.6).

### 4.4 Faux négatifs

Les faux négatifs du split test actuel (5, liste dans `metrics.json`, clé `test.fraud_false_negatives`, exemples et traces dans `results/error_examples.md`) se répartissent en deux familles :

- **Devis non lu** (perturbation réservée `estimate_english`) : l'agent document n'extrait pas le montant, la contradiction n'est pas observable, le dossier part en **revue humaine**. L'erreur est sûre : un humain voit le dossier.
- **Montant gonflé juste sous le seuil** : le ratio déclaré / devis est inférieur à 1,5, aucun signal ne se déclenche et le dossier passe en **décision automatique**. C'est l'erreur la plus coûteuse : le dev ne contenait aucun cas dans cette zone, et le générateur fait volontairement se chevaucher les plages de ratios honnêtes et gonflés.

Les décisions automatiques fausses du test (`CLM-GEN-TEST-0158`, `CLM-GEN-TEST-0178`, `CLM-GEN-TEST-0261`) sont les montants gonflés juste sous le seuil et le véhicule rouge (chapitre 3). Dans la matrice de routage, elles correspondent aux cellules « fraud_review → automatic » (2) et « human_review → automatic » (1).

### 4.5 Réglage sur dev uniquement

`make tune` (`results/tuning.json`) explore le ratio de montant et les seuils de risque sur le split dev (200 dossiers), sans lire le test. La fonction de coût est fixée avant tout résultat :

| Erreur | Coût |
|---|---|
| Décision automatique fausse | 5 |
| Revue fraude manquée | 3 |
| Autre erreur de routage | 1 |

Une égalité est départagée en faveur de la valeur documentée a priori. Résultat : ratio recommandé 1,5, seuils recommandés 0,30 et 0,60 ; valeurs en service : 1,5, 0,30 et 0,60. Les seuils de risque ne modifient aucun routage dev (le routage vient du statut de cohérence) ; un seuil « élevé » relevé casserait en revanche le cas officiel `CLM-SYN-003`, ce que le balayage enregistre (`official_cases_pass`).

### 4.6 Garde-fous : le score n'est jamais une preuve

- Un score élevé est une raison de revue, jamais une preuve de fraude (clause C-04). La décision reste `undetermined` avec un routage `fraud_review` ; le système n'écrit jamais « fraude ».
- Chaque signal est lisible : poids, raison en clair, preuves citées, contribution au score. Un relecteur peut vérifier chaque élément dans les pièces.
- La lettre au client ne mentionne pas la fraude.
- Humain dans la boucle : toute contradiction matérielle, tout risque moyen, toute pièce manquante ou illisible et toute confiance faible sur une preuve clé (sous 0,6) envoient le dossier à une personne. Taux de dossiers non automatiques : 55,0 % en dev, 55,7 % en test.
