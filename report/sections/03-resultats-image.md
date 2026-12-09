<!-- Généré depuis report/templates/03-resultats-image.md.tmpl : ne pas éditer. -->

## 3. Résultats de l'agent image

L'agent image est mesuré sur deux domaines distincts, qui ne se remplacent pas : des photos réelles (VehiDE, split de test réservé) pour le détecteur entraîné, et nos dossiers synthétiques (banc dev / test) pour le comportement de l'agent dans le pipeline complet.

### 3.1 Détecteur VehiDE (photos réelles)

Configuration d'entraînement (carnet `notebooks/vehide_train_kaggle.ipynb`, exécuté sur Kaggle) :

| Paramètre | Valeur |
|---|---|
| Modèle de base | `_(à compléter après l'import Kaggle)_` |
| Taille d'entrée | _(à compléter après l'import Kaggle)_ px |
| Budget d'entraînement | _(à compléter après l'import Kaggle)_ h au plus (le temps l'emporte sur le nombre d'époques) |
| Époques effectuées | _(à compléter après l'import Kaggle)_ |
| Durée réelle | _(à compléter après l'import Kaggle)_ s |
| Matériel | _(à compléter après l'import Kaggle)_ |

Résultats sur le split de test réservé (fichier `val` officiel de VehiDE, jamais utilisé pour l'entraînement, l'arrêt anticipé ni le choix du modèle) :

| Métrique | Validation | Test réservé |
|---|---|---|
| mAP50 | _(à compléter après l'import Kaggle)_ | _(à compléter après l'import Kaggle)_ |
| mAP50-95 | — | _(à compléter après l'import Kaggle)_ |
| Précision | — | _(à compléter après l'import Kaggle)_ |
| Rappel | — | _(à compléter après l'import Kaggle)_ |

Résultats par classe sur le test réservé :

_(à compléter après l'import Kaggle)_

Les figures (matrice de confusion, courbes) sont dans `results/vision/`. Tous ces chiffres sont produits par le carnet et importés tels quels par `scripts/import_kaggle_outputs.py` (empreinte SHA-256 du modèle vérifiée).

Fidélité de l'inférence locale : `src/vericlaim/vision/onnx_yolo.py` réimplémente en numpy le letterbox et la NMS d'ultralytics. Le carnet enregistre les prédictions d'ultralytics sur des images de test de référence ; un test compare l'implémentation numpy à ces références une fois les sorties importées.

### 3.2 Agent image dans le pipeline (banc synthétique)

Les métriques du banc ont été obtenues avec le backend `heuristic-colour-v1`, qui reste le backend par défaut et celui des tests.

| Indicateur (split test) | Valeur |
|---|---|
| Dossiers mal décidés dont la première étape fautive est l'agent image | 1 sur 300 |
| Dossiers où la sortie de l'agent image diffère de la vérité terrain (même sans effet sur la décision) | 5,7 % |
| Dossiers où l'agent image signale un état d'erreur (photos vides, fichier absent...) | 5,0 % |

Sur dev, les mêmes indicateurs valent respectivement 0, 0,0 % et 8,0 %.

Perturbations qui touchent les photos (exactitude décision + routage) :

| Perturbation | Split | Dossiers | Dossiers correctement décidés |
|---|---|---|---|
| `blank_photos` (vue en dev) | test | 15 | 100,0 % |
| `photo_jpeg_noisy` (réservée au test) | test | 15 | 100,0 % |
| `red_vehicle` (réservée au test) | test | 18 | 94,4 % |

Sur le split test actuel, l'erreur attribuée à l'agent image est un véhicule rouge que le détecteur colorimétrique prend pour un dommage grave, ce qui masque l'absence de dommage visible et produit une décision automatique fausse (exemple et trace dans `results/error_examples.md`, chapitre 7).

### 3.3 Écart de domaine

Les deux mesures ne disent pas la même chose :

- **Banc synthétique** : le dommage y est un marqueur rouge sur une illustration. Le détecteur colorimétrique est adapté à cette convention ; ses bons résultats mesurent la logique de décision et la robustesse aux perturbations, pas la perception réelle. Le cas `red_vehicle` montre ce qu'il advient dès que la convention est violée.
- **VehiDE** : photos réelles et classes de dommages réelles. Le mAP mesure la localisation et la classification des dommages, pas la décision d'assurance.
- **Conversion boîtes → gravité** : la gravité est déduite de la part de l'image couverte par les détections, avec des seuils conçus sur nos illustrations. Sur une photo réelle, cette part dépend du cadrage et de la distance autant que du dommage : la gravité produite par le modèle VehiDE n'est pas calibrée, et le signal `severity_mismatch` qui en dépend doit être lu avec prudence.
- **Pas de zone** : le modèle VehiDE détecte des types de dommages, pas des pièces du véhicule ; il ne peut pas renseigner la cohérence de zone (D-15).

Mesure manquante à ce stade : le banc synthétique exécuté avec le backend ONNX, pour vérifier que le modèle VehiDE ne dégrade pas les décisions sur nos dossiers (illustrations SVG très éloignées des photos d'entraînement).
