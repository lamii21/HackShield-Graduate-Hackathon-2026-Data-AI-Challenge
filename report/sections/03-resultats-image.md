<!-- Généré depuis report/templates/03-resultats-image.md.tmpl : ne pas éditer. -->

## 3. Résultats de l'agent image

L'agent image est mesuré sur deux domaines distincts, qui ne se remplacent pas : des photos réelles (VehiDE, split de test réservé) pour le détecteur entraîné, et nos dossiers synthétiques (banc dev / test) pour le comportement de l'agent dans le pipeline complet.

### 3.1 Détecteur VehiDE (photos réelles)

Configuration d'entraînement (carnet `notebooks/vehide_train_kaggle.ipynb`, exécuté sur Google Colab) :

| Paramètre | Valeur |
|---|---|
| Modèle de base | `yolo11n.pt` |
| Taille d'entrée | 640 px |
| Budget d'entraînement | 2,0 h au plus (le temps l'emporte sur le nombre d'époques) |
| Époques effectuées | 46 |
| Durée réelle | 7 246 s |
| Matériel | GPU Tesla T4 (Google Colab) |
| Versions | Python 3.13.16, torch 2.14.1+cu130, ultralytics 8.4.231, onnxruntime 1.32.0 |
| Modèle exporté | `models/vehide-yolo.onnx`, 10,7 Mo, SHA-256 `592505d787bec83d4c2629b56b2435f5d67dd730fdfaae1dd92cbeb3fa1efe36` |

Résultats sur le split de test réservé (fichier `val` officiel de VehiDE, jamais utilisé pour l'entraînement, l'arrêt anticipé ni le choix du modèle) :

| Métrique | Validation | Test réservé |
|---|---|---|
| mAP50 | 0,456 | 0,438 |
| mAP50-95 | — | 0,274 |
| Précision | — | 0,544 |
| Rappel | — | 0,430 |

Résultats par classe sur le test réservé :

| Classe | Précision | Rappel | mAP50 | mAP50-95 |
|---|---|---|---|---|
| `vo_kinh` (vitre brisée) | 0,730 | 0,732 | 0,763 | 0,556 |
| `mat_bo_phan` (pièce manquante) | 0,665 | 0,587 | 0,621 | 0,438 |
| `be_den` (feu cassé) | 0,620 | 0,487 | 0,499 | 0,270 |
| `thung` (perforation) | 0,503 | 0,450 | 0,424 | 0,263 |
| `tray_son` (rayure de peinture) | 0,444 | 0,252 | 0,268 | 0,140 |
| `rach` (déchirure) | 0,396 | 0,270 | 0,258 | 0,146 |
| `mop_lom` (bosse) | 0,451 | 0,235 | 0,233 | 0,102 |

Les vitres brisées et les pièces manquantes sont les mieux détectées ; les bosses (`mop_lom`), les déchirures (`rach`) et les rayures de peinture (`tray_son`) restent faibles (rappels 23 %, 27 % et 25 %) : ce sont des dommages petits, peu contrastés et souvent confondus entre eux.

Les figures (matrice de confusion, courbes) sont dans `results/vision/`. Tous ces chiffres sont produits par le carnet et importés tels quels par `scripts/import_kaggle_outputs.py` (empreinte SHA-256 du modèle vérifiée).

Fidélité de l'inférence locale : `src/vericlaim/vision/onnx_yolo.py` réimplémente en numpy le letterbox et la NMS d'ultralytics. Le carnet enregistre les prédictions d'ultralytics sur des images de test de référence ; le test de parité compare l'implémentation numpy à ces références : il passe avec le modèle versionné.

Latence sur CPU : 101,6 ms par passe avant sur le CPU de Colab (2 fils) ; sur notre machine locale, 22,8 ms (p95 32,0 ms), et 52,1 ms avec le pré- et le post-traitement.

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

Sur le test final, aucune erreur de décision n'a pour première étape fautive l'agent image (0) et la perturbation `red_vehicle` est correctement décidée dans 100,0 % des 12 dossiers. Sur le test vu pendant le développement, l'erreur attribuée à l'agent image est un véhicule rouge que le détecteur colorimétrique prend pour un dommage grave, ce qui masque l'absence de dommage visible et produit une décision automatique fausse (exemple et trace dans `results/error_examples.md`, chapitre 7).

### 3.3 Écart de domaine

Les deux mesures ne disent pas la même chose :

- **Banc synthétique** : le dommage y est un marqueur rouge sur une illustration. Le détecteur colorimétrique est adapté à cette convention ; ses bons résultats mesurent la logique de décision et la robustesse aux perturbations, pas la perception réelle. Le cas `red_vehicle` montre ce qu'il advient dès que la convention est violée.
- **VehiDE** : photos réelles et classes de dommages réelles. Le mAP mesure la localisation et la classification des dommages, pas la décision d'assurance.
- **Conversion boîtes → gravité** : la gravité est déduite de la part de l'image couverte par les détections, avec des seuils conçus sur nos illustrations. Sur une photo réelle, cette part dépend du cadrage et de la distance autant que du dommage : la gravité produite par le modèle VehiDE n'est pas calibrée, et le signal `severity_mismatch` qui en dépend doit être lu avec prudence.
- **Pas de zone** : le modèle VehiDE détecte des types de dommages, pas des pièces du véhicule ; il ne peut pas renseigner la cohérence de zone (D-15).

Mesure de l'écart dans les deux sens (`results/vision/onnx-backend.json`, produit par `python -m vericlaim.eval.onnx_backend`) :

| Mesure | Détecteur de base | Modèle VehiDE |
|---|---|---|
| Photos réelles VehiDE endommagées où un dommage est vu | 6 sur 20 | 18 sur 20 |
| Dev synthétique (dessins SVG) : dossiers correctement décidés | 100,0 % | 67,0 % |
| Dev synthétique : revue humaine ou fraude | 55,0 % | 86,5 % |
| Dev synthétique : précision des décisions automatiques | 100,0 % | 100,0 % |
| Cas officiels dont la décision, le routage ou les citations changent | référence | 1 sur 4 |

Chaque détecteur ne fonctionne que sur son domaine. Le modèle VehiDE ne reconnaît pas les marqueurs rouges des dessins : le cas officiel 001 n'a plus de dommage visible et part en revue humaine. Les erreurs ajoutées restent du côté sûr (pas de décision automatique fausse supplémentaire, davantage de revues). Le détecteur de base reste donc celui du banc, des tests et de la démo en ligne ; le modèle VehiDE sert aux photos réelles (D-20). Aucune règle n'a été modifiée après ces mesures.

### 3.4 Démonstration sur photos réelles

`python -m vericlaim.eval.real_photos` fait passer 20 photos du test VehiDE dans tout le pipeline, chacune à la place de la photo du cas officiel 001 (même formulaire, police et devis), avec le modèle VehiDE. Un dommage est vu sur 18 des 20 photos endommagées ; routage : 11 décisions automatiques, 9 revues humaines, 0 revue fraude. C'est une démonstration, pas une mesure : le devis du cas 001 n'a pas été écrit pour ces véhicules, et les photos (locales, jamais versionnées) viennent du test VehiDE. Les mêmes dossiers sont proposés dans la démo locale.

Limite : le détecteur a été entraîné et testé sur VehiDE seulement. Ses scores sur d'autres parcs automobiles ou d'autres conditions de prise de vue ne sont pas mesurés.
