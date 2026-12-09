<!-- Généré depuis report/templates/06-temps-et-cout.md.tmpl : ne pas éditer. -->

## 6. Temps de traitement et coût

### 6.1 Latence par dossier

Latence de bout en bout mesurée par le pipeline (durée totale `total_ms` enregistrée dans la trace de chaque dossier, de l'intake au routage), backend image `heuristic-colour-v1` :

| Jeu | Dossiers | Moyenne (ms) | p95 (ms) |
|---|---|---|---|
| Cas officiels | 4 | 103,7 | 289,1 |
| dev | 200 | 250,0 | 479,4 |
| test | 300 | 532,3 | 966,2 |

Ces mesures sont prises sur la machine de développement de l'équipe, sur CPU, pendant l'exécution du banc. L'écart entre dev et test n'a pas été analysé (composition des pièces, charge de la machine) ; il ne doit pas être lu comme une propriété du système. Les chiffres de latence donnent un ordre de grandeur, pas une mesure de performance sous charge.

Les trois agents de perception s'exécutent en parallèle (threads) ; l'arbitre et le validateur de citations sont déterministes et ne font aucun appel réseau.

### 6.2 Détecteur VehiDE (backend ONNX)

| Mesure | Valeur |
|---|---|
| Taille du fichier ONNX | _(à compléter après l'import Kaggle)_ Mo |
| Latence d'inférence CPU, onnxruntime, par image | _(à compléter après l'import Kaggle)_ ms |
| Inférence GPU (ultralytics, split de test), par image | _(à compléter après l'import Kaggle)_ ms (_(à compléter après l'import Kaggle)_) |
| Durée d'entraînement | _(à compléter après l'import Kaggle)_ s pour un budget de _(à compléter après l'import Kaggle)_ h |

La latence CPU est mesurée dans le carnet Kaggle ; elle reste à confirmer sur la machine de démonstration, en relançant le banc avec `VERICLAIM_IMAGE_BACKEND=onnx`.

### 6.3 Coût

| Poste | Coût |
|---|---|
| Coût estimé par dossier (pipeline) | 0,00 EUR |
| Appels à une API payante | aucun |
| Entraînement du détecteur | GPU gratuit de Kaggle, dans la limite de son quota |

Le coût par dossier est nul parce que tout s'exécute localement, hors ligne : règles pour le formulaire, le devis et la décision, BM25 pour la recherche de clauses, détecteur colorimétrique ou ONNX sur CPU pour les images. Ni torch, ni GPU, ni modèle de langage ne sont nécessaires à l'exécution. Ce chiffre n'inclut pas l'infrastructure (machine, stockage), ni le temps de la revue humaine, qui est le vrai coût d'exploitation : le taux de dossiers non automatiques est de 55,7 % sur test.

Une extraction de devis par modèle de langage local, envisagée pour les mises en page inconnues, ajouterait de la latence, à mesurer, mais pas de coût d'API ; elle n'est pas intégrée à ce stade.
