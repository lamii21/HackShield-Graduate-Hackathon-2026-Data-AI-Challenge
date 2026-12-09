<!-- Généré depuis report/templates/06-temps-et-cout.md.tmpl : ne pas éditer. -->

## 6. Temps de traitement et coût

### 6.1 Latence par dossier

Latence de bout en bout mesurée par le pipeline (durée totale `total_ms` enregistrée dans la trace de chaque dossier, de l'intake au routage), backend image `heuristic-colour-v1` :

| Jeu | Dossiers | Moyenne (ms) | p95 (ms) |
|---|---|---|---|
| Cas officiels | 4 | 60,9 | 169,1 |
| dev | 200 | 410,0 | 582,8 |
| test | 300 | 376,5 | 727,1 |

Ces mesures sont prises sur la machine de développement de l'équipe, sur CPU, pendant l'exécution du banc. L'écart entre dev et test n'a pas été analysé (composition des pièces, charge de la machine) ; il ne doit pas être lu comme une propriété du système. Les chiffres de latence donnent un ordre de grandeur, pas une mesure de performance sous charge.

Les trois agents de perception s'exécutent en parallèle (threads) ; l'arbitre et le validateur de citations sont déterministes et ne font aucun appel réseau.

### 6.2 Détecteur VehiDE (backend ONNX)

| Mesure | Valeur |
|---|---|
| Taille du fichier ONNX | 10,7 Mo |
| Passe avant CPU, onnxruntime, CPU de Colab (2 fils) | 101,6 ms (p95 136,5 ms) |
| Passe avant CPU, onnxruntime, machine locale | 22,8 ms (p95 32,0 ms) |
| Détection complète sur photo réelle (letterbox, passe avant, NMS), machine locale | 52,1 ms (p95 102,9 ms) |
| Inférence GPU (ultralytics, split de test), par image | 3,0 ms (Tesla T4) |
| Durée d'entraînement | 7 246 s pour un budget de 2,0 h |

La latence CPU sur Colab est mesurée dans le carnet ; la latence locale par `python -m vericlaim.eval.onnx_backend` (machine : Intel64 Family 6 Model 154 Stepping 3, GenuineIntel, Windows 11). Le modèle reste désactivé par défaut (D-20), il ne pèse donc pas sur les latences du banc.

### 6.3 Coût

| Poste | Coût |
|---|---|
| Coût estimé par dossier (pipeline) | 0,00 EUR |
| Appels à une API payante | aucun |
| Entraînement du détecteur | GPU T4 gratuit de Google Colab (le carnet fonctionne aussi sur Kaggle), dans la limite du quota |

Le coût par dossier est nul parce que tout s'exécute localement, hors ligne : règles pour le formulaire, le devis et la décision, BM25 pour la recherche de clauses, détecteur colorimétrique ou ONNX sur CPU pour les images. Ni torch, ni GPU, ni modèle de langage ne sont nécessaires à l'exécution. Ce chiffre n'inclut pas l'infrastructure (machine, stockage), ni le temps de la revue humaine, qui est le vrai coût d'exploitation : le taux de dossiers non automatiques est de 56,0 % sur le test final (section 7.2).

Une extraction de devis par modèle de langage local, envisagée pour les mises en page inconnues, ajouterait de la latence, à mesurer, mais pas de coût d'API ; elle n'est pas intégrée à ce stade.
