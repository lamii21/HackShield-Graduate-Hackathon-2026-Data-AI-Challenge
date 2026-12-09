<!-- Généré depuis docs/templates/MODEL_CARD.md.tmpl : ne pas éditer. -->

# Fiche modèle : VeriClaim

Cette fiche décrit les deux composants appris ou paramétrés de VeriClaim qui influencent une décision :

- **A. Le détecteur de dommages de l'agent image** : un détecteur de base par couleur (valeur par défaut, utilisé par les tests) et un modèle YOLO11n affiné sur VehiDE ;
- **B. Le score de risque de fraude** : des signaux explicables combinés par un noisy-OR.

Auteurs : lamii21 (agent image et score de fraude), équipe TwinNeurons. Défi Data & AI, HackShield Graduate Hackathon 2026.

Sources des chiffres :

| Fichier | Produit par | Contenu |
|---|---|---|
| `results/metrics.json` | `make eval` | cas officiels, splits dev et test, erreurs par étape |
| `results/tuning.json` | `make tune` (dev seulement) | balayage des seuils, coût de chaque réglage |
| `results/eval/zone-dev.json` | `make eval` | contrôle du signal `zone_mismatch` sur dev |
| `results/vision/vehide_metrics.json` | carnet d'entraînement (exécuté sur Google Colab), importé par `scripts/import_kaggle_outputs.py` | métriques du modèle VehiDE sur le split de test réservé, versions, matériel |
| `results/vision/onnx-backend.json` | `python -m vericlaim.eval.onnx_backend` | modèle VehiDE contre détecteur de base : cas officiels, dev, photos réelles, latence locale |
| `results/vision/vehide_dataset.json` | même carnet | structure, répartition et contrôles du jeu VehiDE |
| `src/vericlaim/config.py` | code | seuils et paramètres |

Aucun chiffre de cette fiche n'est saisi à la main.

---

## A. Détecteur de dommages (agent image)

### A.1 Description

| Élément | Détecteur de base | Modèle VehiDE |
|---|---|---|
| Nom dans les traces (`backend`) | `heuristic-colour-v1` | `yolo-vehide-onnx` (ou `yolo-vehide` avec ultralytics) |
| Principe | repère les zones rouges saturées (marqueurs de dommage des illustrations, peinture à nu, rouille) | détecteur d'objets YOLO11n, une boîte et une classe de dommage par détection |
| Modèle de base | aucun | `yolo11n.pt` (Ultralytics) |
| Entrée | image RVB | image RVB redimensionnée sans déformation (letterbox) en carré de 640 px |
| Exécution | numpy | onnxruntime + numpy sur CPU, sans torch ni ultralytics (`src/vericlaim/vision/onnx_yolo.py`) |
| Seuils de détection | fixés dans `HeuristicDetector` | confiance 0,25, IoU de la NMS 0,70, au plus 300 boîtes (valeurs par défaut d'ultralytics) |
| Activation | par défaut | `VERICLAIM_IMAGE_BACKEND=onnx` et fichier `models/vehide-yolo.onnx` présent |
| Taille du fichier | sans objet | 10,7 Mo |
| Empreinte SHA-256 | sans objet | `592505d787bec83d4c2629b56b2435f5d67dd730fdfaae1dd92cbeb3fa1efe36` |

Fonctionnement commun aux deux détecteurs :

- les éléments `<title>`, `<desc>` et `<text>` des SVG sont supprimés **avant** la rastérisation (D-08) : ni les mots de la légende ni ses pixels n'atteignent le détecteur. Ce texte sert uniquement de vérité terrain pour l'évaluation ;
- une image illisible, trop petite (côté inférieur à 200 px) ou uniforme donne l'état nommé `low_quality`, sans plantage ;
- la gravité (`none`, `minor`, `moderate`, `severe`) est déduite de la surface totale des boîtes détectées, rapportée à la surface de l'image (`image_agent.severity_from`) ;
- si le modèle choisi est absent, l'agent revient au détecteur de base, avec un avertissement dans les journaux ; la trace indique toujours le détecteur réellement utilisé.

Entraînement du modèle VehiDE (D-13) : carnet `notebooks/vehide_train_kaggle.ipynb`, exécuté sur **Google Colab** (GPU Tesla T4, Python 3.13.16, torch 2.14.1+cu130, CUDA 13.0, ultralytics 8.4.231, onnx 1.23.2, onnxruntime 1.32.0), budget de 2,0 h, 46 époques réalisées en 7 246 s, graine fixe. Le meilleur modèle sur la validation est exporté en ONNX (opset fixé dans la cellule de réglages du carnet, entrée statique), puis importé localement avec vérification de son empreinte SHA-256.

### A.2 Usage prévu

- Indiquer, pour chaque photo d'un dossier de sinistre automobile, si un dommage visible est détecté, avec quelle gravité approximative, et produire une preuve `ev-image-<photo>` dans l'EvidenceStore.
- Alimenter la comparaison entre modalités : gravité déclarée contre gravité observée (`severity_mismatch`), collision déclarée sans dommage visible (`declared_damage_not_visible`), dommage visible seulement sur une vue déclarée hors de la zone du choc (`zone_mismatch`).
- Aider un gestionnaire : la preuve image est citée dans la décision et visible dans la trace ; elle ne décide jamais seule.

### A.3 Usages exclus

- Estimer un coût de réparation ou valider un montant de devis.
- Identifier la pièce ou la zone du véhicule touchée : le modèle VehiDE détecte des **types** de dommages, pas des pièces (D-15).
- Conclure à une fraude à partir d'une photo seule.
- Identifier une personne, une plaque d'immatriculation ou un lieu.
- Toute utilisation du détecteur de base sur de vraies photos : il est conçu pour les illustrations synthétiques du défi et sert de référence à battre.

### A.4 Données

**VehiDE** (modèle VehiDE uniquement)

- Source : jeu Kaggle `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection` (version épinglée dans `config.VEHIDE_VERSION`), licence **Apache-2.0**. Attribution : VehiDE Dataset, Automatic Vehicle Damage Detection, publié sur Kaggle par son auteur (`hendrichscullen`).
- Les images ne sont jamais versionnées dans le dépôt (`data/vehide/*` exclu de Git) ; le jeu converti reste dans le répertoire temporaire de la machine d'entraînement (Colab).
- Découpage : le fichier d'annotations `val` officiel est le **split de test réservé**, jamais utilisé pour l'entraînement, l'arrêt anticipé ou le choix du modèle ; 10 % du `train` officiel, tirés avec la graine 42, servent de validation.

| Split | Images | Boîtes |
|---|---|---|
| train | 10 442 | 27 083 |
| validation | 1 160 | (voir `vehide_dataset.json`) |
| test réservé | 2 322 | 6 030 |

- Contrôle de fuite : 5 images du `train` identiques octet pour octet à une image de test ont été retirées.
- Orientation EXIF : 0 images annotées portent une rotation de 90° ; le vote sur l'ajustement des boîtes place les annotations dans le repère `stored`. Toutes les images ont été réécrites sans balise d'orientation.

Répartition des classes :

| Classe | Boîtes train | Boîtes val | Boîtes test |
|---|---|---|---|
| `be_den` (feu cassé) | 2086 | 236 | 458 |
| `mat_bo_phan` (pièce manquante) | 2134 | 236 | 448 |
| `mop_lom` (bosse) | 4232 | 476 | 971 |
| `rach` (déchirure) | 4128 | 412 | 963 |
| `thung` (perforation) | 1799 | 202 | 416 |
| `tray_son` (rayure de peinture) | 11057 | 1197 | 2378 |
| `vo_kinh` (vitre brisée) | 1647 | 166 | 396 |

**Poids de base** : `yolo11n.pt` d'Ultralytics, sous licence **AGPL-3.0**. Le modèle affiné et son export ONNX (`models/vehide-yolo.onnx`) sont des œuvres dérivées de ces poids et sont donc distribués sous **AGPL-3.0**. Seul l'export ONNX final (`models/vehide-yolo.onnx`) est versionné, une seule fois, avec son empreinte SHA-256 ci-dessus ; les poids PyTorch (`.pt`), les images VehiDE et les images de prédiction restent hors du dépôt. Le carnet permet de reproduire le modèle.

**Données synthétiques** (évaluation des deux détecteurs dans le pipeline) : dossiers produits par notre générateur avec graine (`src/vericlaim/eval/generator.py`), photos SVG ou JPEG dessinées par nous, et dossiers synthétiques fournis par les organisateurs (`data/synthetic-dataset/`). Aucune donnée personnelle réelle.

### A.5 Métriques

**Modèle VehiDE, split de test réservé** (`results/vision/vehide_metrics.json`)

| Métrique | Validation | Test réservé |
|---|---|---|
| mAP50 | 0,456 | 0,438 |
| mAP50-95 | 0,283 | 0,274 |
| Précision moyenne | | 0,544 |
| Rappel moyen | | 0,430 |

Par classe, sur le test réservé :

| Classe | Précision | Rappel | mAP50 | mAP50-95 |
|---|---|---|---|---|
| `vo_kinh` (vitre brisée) | 0,730 | 0,732 | 0,763 | 0,556 |
| `mat_bo_phan` (pièce manquante) | 0,665 | 0,587 | 0,621 | 0,438 |
| `be_den` (feu cassé) | 0,620 | 0,487 | 0,499 | 0,270 |
| `thung` (perforation) | 0,503 | 0,450 | 0,424 | 0,263 |
| `tray_son` (rayure de peinture) | 0,444 | 0,252 | 0,268 | 0,140 |
| `rach` (déchirure) | 0,396 | 0,270 | 0,258 | 0,146 |
| `mop_lom` (bosse) | 0,451 | 0,235 | 0,233 | 0,102 |

Latence : 3,0 ms par image pour l'inférence sur le GPU de Colab ; 101,6 ms en moyenne (p95 136,5 ms) pour une passe avant du modèle ONNX sur le CPU de Colab (2 fils, lot de taille un, sans pré- ni post-traitement). Sur notre machine locale (Intel64 Family 6 Model 154 Stepping 3, GenuineIntel, onnxruntime 1.32.0) : 22,8 ms en moyenne (p95 32,0 ms) pour la même passe avant, 52,1 ms (p95 102,9 ms) avec letterbox, décodage et NMS sur les photos de référence.

Classes faibles : les bosses (`mop_lom`, mAP50 0,233), les déchirures (`rach`, 0,258) et les rayures de peinture (`tray_son`, 0,268), avec des rappels de 23 %, 27 % et 25 %. Les vitres brisées (`vo_kinh`, 0,763) et les pièces manquantes (`mat_bo_phan`, 0,621) sont les mieux détectées.

**Détecteur de base, dans le pipeline** (split test synthétique, `results/metrics.json`) : le détecteur de base n'a pas de mAP, faute de boîtes de vérité terrain sur les illustrations ; il est évalué par la justesse de ses champs (dommage détecté, gravité) et par ses effets sur la décision.

- Dossiers test où l'agent image s'écarte de la vérité terrain sur au moins un champ : 5,7 % ; dossiers où l'agent image signale une erreur (photo vide, illisible) : 5,0 %.
- Dossiers mal décidés dont la première étape fautive est l'agent image : 1 sur 300.
- Perturbations d'image réservées au test : photo JPEG bruitée, 100,0 % de dossiers correctement décidés ; véhicule rouge, 94,4 % sur 18 dossiers. Perturbation vue en dev (photos vides) : 100,0 %.

Les chiffres ci-dessus sont obtenus avec le détecteur de base.

**Modèle VehiDE, dans le pipeline** (`results/vision/onnx-backend.json`, `python -m vericlaim.eval.onnx_backend`) :

| Mesure | Détecteur de base | Modèle VehiDE |
|---|---|---|
| Dev synthétique : dossiers correctement décidés | 100,0 % | 67,0 % |
| Dev synthétique : revue humaine ou fraude | 55,0 % | 86,5 % |
| Dev synthétique : précision des décisions automatiques | 100,0 % | 100,0 % |
| Dev synthétique : dossiers où l'agent image s'écarte de la vérité | 0,0 % | 72,5 % |
| Photos réelles VehiDE endommagées où un dommage est vu | 6 sur 20 | 18 sur 20 |
| Cas officiels dont la décision, le routage ou les citations changent | référence | 1 sur 4 |

L'écart de domaine joue dans les deux sens : le modèle VehiDE voit les dommages des photos réelles que le détecteur de base manque, mais ne reconnaît pas les marqueurs rouges des dessins SVG du défi (cas officiel 001 : dommage non vu, revue humaine au lieu d'une décision automatique). Les erreurs ajoutées restent du côté sûr : la précision des décisions automatiques ne baisse pas, les dossiers partent en revue. Pour cette raison le détecteur de base reste celui du banc, des tests et de la démo en ligne ; le modèle VehiDE est réservé aux photos réelles (D-20). Aucune règle n'a été modifiée après ces mesures.

### A.6 Modes d'échec connus

- **Détecteur de base, véhicule rouge** : une carrosserie rouge est prise pour un dommage étendu. Cela masque une absence de dommage visible ; c'est l'une des causes des décisions automatiques fausses du split test (D-10, liste en B.6).
- **Détecteur de base, vraies photos** : reflets, feux arrière, peinture rouge ou objets rouges déclenchent une détection ; un dommage sans rouge (bosse, rayure claire, vitre fendue) n'est pas vu. Sa confiance est fixe et ne mesure rien.
- **Modèle VehiDE, illustrations synthétiques** : le modèle a appris sur des photos ; ses détections sur les illustrations SVG du défi ne sont pas garanties (écart de domaine, voir A.7).
- **Modèle VehiDE, classes faibles** : bosses, déchirures et rayures de peinture (voir A.5) sont souvent manquées ou confondues entre elles (matrice de confusion dans `results/vision/`) ; lire le tableau par classe avant d'interpréter une détection isolée.
- **Modèle VehiDE, gravité** : sur les photos réelles de démonstration, presque toutes les détections donnent la gravité `severe`, car les dommages occupent une grande part de photos cadrées de près (voir le point « Gravité » ci-dessous).
- **Gravité** : les seuils de surface de `severity_from` ont été posés pour les illustrations synthétiques et ne sont pas calibrés sur VehiDE. Des boîtes qui se chevauchent sont additionnées, ce qui peut surestimer la gravité.
- **Orientation EXIF** : l'agent image redresse chaque photo selon sa balise d'orientation avant la détection (`load_rgb`, test `test_exif_orientation_is_applied`), comme pour l'entraînement (repère `stored`). Une photo sans balise mais prise couchée reste couchée : le modèle n'a pas été mesuré sur des images tournées.
- **Image inutilisable** : une photo vide, trop petite ou mal formée donne `low_quality` ; le dossier part alors en revue humaine (D-07), jamais en décision automatique.

### A.7 Équité et biais

- **Attributs utilisés** : uniquement les pixels de la photo, après suppression du texte SVG. Le nom du fichier n'est jamais lu pour déduire une zone ou un dommage. La vue de la photo (`view`) n'est utilisée que si l'assuré la déclare ; elle n'est jamais déduite.
- **Attributs non utilisés** : aucune donnée personnelle (nom, âge, sexe, adresse, situation familiale) n'entre dans l'agent image.
- **Écart de domaine** : VehiDE contient des photos réelles de véhicules, tandis que le banc d'évaluation utilise des illustrations SVG synthétiques. Les métriques VehiDE mesurent la perception réelle ; le banc synthétique mesure la logique de décision. Aucun des deux ne remplace l'autre.
- **Couleur du véhicule** : le détecteur de base pénalise les véhicules rouges (fausses détections). C'est la raison principale pour laquelle il ne doit pas être utilisé sur de vraies photos.
- **Représentativité de VehiDE** : modèles de véhicules, éclairage, cadrage et région de prise de vue reflètent la collecte d'origine du jeu ; les performances sur d'autres parcs automobiles ou conditions de prise de vue ne sont pas mesurées.

### A.8 Limites

- **Vue de la photo (D-15)** : la vue (avant, arrière, côté) n'est connue que si le dossier la déclare dans le champ optionnel `view`. Sur de vraies photos sans vue déclarée, seule la comparaison devis / description fonctionne ; la partie photo demanderait un modèle de segmentation des pièces du véhicule.
- Le modèle VehiDE donne des types de dommages et des boîtes, pas un montant ni une pièce.
- **Entraîné et testé sur VehiDE seulement** : le test réservé vient du même jeu que l'entraînement (même collecte, même région, même style de prise de vue). Aucune mesure sur d'autres photos réelles n'a été faite ; les 20 photos de démonstration viennent aussi du test VehiDE.
- Le détecteur de base est une référence transparente, pas un modèle de production.
- Les images synthétiques partagent nos conventions de rendu (marqueurs rouges, gabarits) : les bons résultats du détecteur de base sur le banc ne disent rien de sa perception réelle.

### A.9 Maintenance

- **Réentraîner** : importer `notebooks/vehide_train_kaggle.ipynb` dans Kaggle, attacher le jeu VehiDE, choisir l'accélérateur GPU indiqué dans le carnet, activer Internet, puis « Save & Run All ». Tous les paramètres sont dans la première cellule (`Settings`). Un essai court sur une fraction des données vérifie d'abord l'entraînement, l'évaluation et l'export.
- **Importer** : `python scripts/import_kaggle_outputs.py <dossier ou .zip>`. Le script compare l'empreinte SHA-256 de `best.onnx` à celle de `metrics.json` et refuse un modèle qui ne correspond pas, ainsi qu'une archive contenant des chemins sortant du dossier cible (`tests/test_import_kaggle.py`).
- **Vérifier** :
  - test de parité `test_parity_with_ultralytics_on_reference_samples` (`tests/test_onnx_yolo.py`) : l'implémentation onnxruntime + numpy doit retrouver, sur les échantillons de test de référence, les boîtes prédites par ultralytics (même classe, IoU et confiance proches). Le test est ignoré tant que les sorties du carnet ne sont pas importées ; il passe avec le modèle versionné ;
  - `tests/test_kaggle_notebook.py` : le convertisseur du carnet donne les mêmes boîtes que `src/vericlaim/vision/vehide.py` ;
  - `tests/test_image_agent.py` et `test_red_caption_is_not_seen_as_damage` : le texte SVG n'atteint jamais le détecteur.
- **Après un nouvel entraînement** : relancer `make eval` avec les deux détecteurs, mettre à jour cette fiche par le rendu automatique, et consigner tout changement de comportement dans `docs/DECISIONS.md`.

---

## B. Score de risque de fraude

### B.1 Description

- Module : `src/vericlaim/fraud.py`, méthode `noisy-or-v2` (plancher matériel, D-19). Il lit uniquement l'EvidenceStore validé, jamais les fichiers bruts.
- Chaque signal a un code, un poids a priori, une raison en langage clair, les `evidence_id` qui l'ont déclenché, un caractère **matériel** ou **mineur**, et sa contribution au score.
- Combinaison : `score = 1 - Π(1 - w_i)`. Le score reste dans [0, 1], croît avec chaque signal ajouté, et la contribution de chaque signal se lit directement (contribution « leave-one-out » : baisse du score sans ce signal).
- Niveaux de risque (`config.py`) : faible sous 0,30, moyen de 0,30 à 0,60, élevé à partir de 0,60.

Signaux et poids :

| Signal | Poids a priori | Nature |
|---|---|---|
| `duplicate_image` | 0,35 | matériel |
| `estimate_before_incident` | 0,35 | matériel |
| `amount_mismatch` | 0,30 | matériel |
| `incident_outside_policy_period` | 0,30 | mineur |
| `zone_mismatch` | 0,30 | mineur |
| `declared_damage_not_visible` | 0,15 | mineur |
| `severity_mismatch` | 0,15 | mineur |
| `late_report` | 0,10 | mineur |
| `recent_policy` | 0,10 | mineur |

Paramètres des signaux (`config.py`) : écart de montant à partir d'un rapport de 1,50 entre montant déclaré et montant du devis ; police récente sous 180 jours ; déclaration tardive au-delà de 30 jours.

**Signaux matériels et mineurs** : un signal matériel est une contradiction matérielle au sens de la clause C-04 (devis antérieur à l'incident, montant déclaré très éloigné du devis, photo déjà fournie avec un dossier antérieur). Un signal mineur est une incohérence qui peut être de bonne foi (gravité, police récente, déclaration tardive, zone du choc). `zone_mismatch` est mineur par défaut (D-15) : une photo du mauvais côté est souvent une erreur.

**Lien avec la décision** (ordre de l'arbitre, D-02) :

- contradiction matérielle ou risque élevé : `undetermined`, route **`fraud_review`**, clauses C-01 + C-04 ;
- risque moyen, ambiguïté ou confiance faible : route **`human_review`** ;
- pièce manquante : `human_review`, risque `unknown` (C-03), avant toute évaluation de fraude ;
- un devis sans rapport avec le sinistre déclaré n'alimente pas les comparaisons de montant et de date (D-06).

### B.2 Usage prévu

- Trier les dossiers : envoyer en revue fraude ou en revue humaine ceux qui présentent des contradictions, avec la liste des signaux, leurs preuves et leurs contributions.
- Donner au gestionnaire une explication vérifiable : chaque signal cite des `evidence_id` contrôlés par le validateur de citations.

### B.3 Usages exclus

- **Le score n'est jamais une preuve de fraude.** Une route `fraud_review` signifie « à examiner par une personne » (C-04), pas « fraude ». Aucune décision ne porte la mention « fraude » ; la lettre au client ne mentionne pas la fraude (D-05).
- Refuser automatiquement un dossier sur la base du score.
- Noter un assuré, fixer une prime ou comparer des personnes entre elles.
- Utiliser le score hors du contrat synthétique et des signaux décrits ici sans nouvelle mesure.

### B.4 Données

- **Réglage** : split dev synthétique (200 dossiers, graine 42), produit par notre générateur avec graine. Les labels viennent du scénario latent et des règles du contrat, recopiées dans le générateur indépendamment de `config.py`, jamais du pipeline (D-10).
- **Mesure de référence** : split test final (300 dossiers, graine 20 261 209), tiré une seule fois au gel du code sur le commit `7e84fc7` (D-16), avec deux perturbations de devis nouvelles.
- **Test vu pendant le développement** : split test synthétique (300 dossiers, graine décalée de 1 000), jamais utilisé pour régler, avec des types de perturbations réservés au test (mise en page de devis différente, devis en anglais, photo JPEG bruitée, véhicule rouge).
- **Cas officiels** : 4 dossiers fournis par les organisateurs, labels visibles, utilisés comme contrôle de non-régression et non comme mesure.
- **Historique** : photos des dossiers connus antérieurs au dossier courant (`config.HISTORY_SOURCES`, sans la copie de démonstration `CLM-DEMO-001`), comparées par empreinte exacte des pixels (D-12).
- **Jeu Kaggle de fraude** (CC0) : composant optionnel, non intégré dans cette version. S'il est ajouté, les colonnes `Sex`, `Age` et `MaritalStatus` seront retirées (voir B.7).

### B.5 Réglage

- `make tune`, sur le split dev uniquement (200 dossiers, split `dev`). Coût fixé avant tout résultat : décision automatique fausse 5, revue fraude manquée 3, autre erreur de routage 1 ; une égalité garde la valeur documentée.
- Valeurs recommandées : rapport de montant 1,50, seuil bas 0,30, seuil haut 0,60. Valeurs en service : 1,50, 0,30, 0,60. Le détail du balayage est dans `results/tuning.json` et `results/plots/tuning_amount_ratio_dev.png`.
- Les poids des signaux sont des a priori documentés, non appris.

### B.6 Métriques

Toutes les mesures portent sur les splits synthétiques (`results/metrics.json`).

| Métrique | Dev | Test vu | Test final (gel) |
|---|---|---|---|
| Dossiers correctement décidés (décision + routage) | 100,0 % | 95,3 % | 93,3 % |
| Revue fraude : précision | 1,00 | 1,00 | 1,00 |
| Revue fraude : rappel | 1,00 | 0,89 | 0,90 |
| Revue fraude : F1 | 1,00 | 0,94 | 0,95 |
| AUC du score (dossiers `fraud_review` contre les autres) | 1,00 | 0,95 | 0,97 |
| Décisions automatiques | 90 | 133 | 132 |
| Précision des décisions automatiques | 100,0 % | 97,7 % | 99,2 % |
| Taux de revue humaine ou fraude | 55,0 % | 55,7 % | 56,0 % |
| Dossiers des perturbations réservées correctement décidés | sans objet | 82,1 % | 72,2 % |
| Citations invalides dans les décisions | 0,0 % | 0,0 % | 0,0 % |

Revue fraude sur test : 41 vrais positifs, 0 faux positifs, 5 faux négatifs. Dossiers où un motif de fraude est masqué par une pièce manquante (route attendue `human_review`, comptés à part) : 5.

**Décisions automatiques fausses sur test** : dossiers attendus en revue fraude mais décidés automatiquement, 2 ; dossiers attendus en revue humaine mais décidés automatiquement, 1. Liste : `CLM-GEN-TEST-0158`, `CLM-GEN-TEST-0178`, `CLM-GEN-TEST-0261`. C'est l'erreur la plus coûteuse : chacune est analysée dans `results/eval/test-cases.json`.

**Faux positifs** : un faux positif envoie un assuré de bonne foi en revue fraude. Leur nombre est rapporté ci-dessus pour chaque split ; les exemples sont listés dans `fraud_false_positives` de `results/metrics.json`. Une revue fraude n'entraîne aucun refus automatique, mais elle retarde le dossier et expose l'assuré à un soupçon : c'est pourquoi le coût de réglage pénalise aussi les erreurs de routage, et pourquoi les signaux de bonne foi probable (zone, délai, police récente) sont mineurs.

Par scénario, split test :

| Scénario | Dossiers | Correctement décidés |
|---|---|---|
| ambiguous_no_visible_damage | 17 | 94,1 % |
| ambiguous_severity_mismatch | 17 | 100,0 % |
| covered_clean | 96 | 95,8 % |
| covered_weak_signals | 22 | 95,5 % |
| excluded_mechanical | 21 | 85,7 % |
| fraud_amount_inflated | 20 | 85,0 % |
| fraud_combined | 12 | 100,0 % |
| fraud_estimate_before_incident | 19 | 89,5 % |
| missing_estimate | 22 | 100,0 % |
| missing_photo | 19 | 100,0 % |
| outside_period | 13 | 100,0 % |
| uncovered_peril | 22 | 100,0 % |

Par perturbation, split test :

| Perturbation | Dossiers | Correctement décidés |
|---|---|---|
| blank_photos | 15 | 100,0 % |
| corrupt_estimate | 13 | 100,0 % |
| estimate_english | 14 | 21,4 % |
| estimate_layout_variant | 20 | 100,0 % |
| malformed_date | 11 | 100,0 % |
| missing_file_listed | 13 | 100,0 % |
| none | 181 | 98,9 % |
| photo_jpeg_noisy | 15 | 100,0 % |
| red_vehicle | 18 | 94,4 % |

Erreurs par étape (première étape fautive d'un dossier mal décidé) :

| Étape | Erreurs dev | Erreurs test |
|---|---|---|
| intake | 0 | 0 |
| form_agent | 0 | 0 |
| document_agent | 0 | 11 |
| image_agent | 0 | 1 |
| fraud_consistency | 0 | 2 |
| contract_reasoner | 0 | 0 |
| arbiter | 0 | 0 |

**Contrôle du signal `zone_mismatch`** (dev, `results/eval/zone-dev.json`) : sur 200 dossiers honnêtes, 0 déclenchements. Variantes construites par nous en connaissant la règle (vérification du mécanisme, pas estimation de performance) : « mauvaise photo », 118 déclenchements sur 152, routage attendu 144 fois, revue fraude sur ce seul signal 0 fois ; « déclaration ailleurs », 146 sur 152, routage attendu 152 fois, revue fraude sur ce seul signal 0 fois.

### B.7 Équité et biais

- **Attributs utilisés** : dates (incident, déclaration, devis, début de police), montants (déclaré, devis), zones citées dans la description et le devis, gravité déclarée et observée, vue déclarée des photos, empreinte des pixels des photos.
- **Attributs non utilisés** : aucun attribut personnel (nom, âge, sexe, situation familiale, adresse, nationalité, profession). Le jeu Kaggle de fraude, s'il est ajouté comme composant optionnel, serait utilisé sans les colonnes `Sex`, `Age` et `MaritalStatus`, qui n'ont pas de lien causal avec la réalité d'un sinistre et créeraient une discrimination.
- **Effets indirects possibles** : `recent_policy` pèse sur les nouveaux assurés, `late_report` sur les personnes qui déclarent tard (hospitalisation, éloignement, méconnaissance de la procédure). Ces signaux sont mineurs et ne peuvent pas, seuls, envoyer un dossier en revue fraude.
- **Dépendance à l'agent image** : `severity_mismatch` et `declared_damage_not_visible` héritent des erreurs du détecteur (véhicule rouge pour le détecteur de base, écart de domaine pour le modèle VehiDE).
- **Revue humaine** : toute route `fraud_review` ou `human_review` aboutit à une personne, qui voit les signaux, leurs preuves et leurs contributions.

### B.8 Modes d'échec connus

- **Montant gonflé sous le seuil** : un écart de montant légèrement inférieur au rapport de 1,50 ne déclenche pas `amount_mismatch` ; le dev ne contenait aucun cas dans cette zone. C'est l'autre cause des décisions automatiques fausses du test (D-10).
- **Devis illisible** : si l'agent document n'extrait pas le montant ou la date (gabarit anglais réservé au test), les signaux de montant et de date ne peuvent pas se déclencher. L'échec est sûr : le dossier part en revue humaine, pas en décision automatique, mais la revue fraude est manquée.
- **Signal image erroné** : un faux dommage (véhicule rouge) masque l'absence de dommage visible.
- **Correspondance exacte seulement** : une photo réutilisée puis recadrée, réencodée ou retouchée n'est pas reconnue par `duplicate_image` ; une correspondance approximative a été écartée car elle produisait des fausses alertes sur nos images issues de gabarits communs (D-12).
- **Signaux corrélés** : le noisy-OR suppose des signaux indépendants ; deux signaux qui décrivent la même anomalie gonflent le score.

### B.9 Limites

- Les poids sont des a priori ; avec des splits synthétiques, une calibration du score en probabilité n'aurait pas de sens.
- Les splits synthétiques partagent nos conventions de rendu et nos gabarits : ils mesurent la logique de décision et la robustesse aux perturbations, pas la fraude réelle.
- **Split test déjà vu** : le split test a été examiné pendant la construction du banc (D-10, D-14) ; ses chiffres sont donc optimistes. Un nouveau split test a été tiré une seule fois au gel du code (graine 20 261 209, commit `7e84fc7`) : ce sont les chiffres de référence de la colonne « Test final ». Ce tirage s'est fait avec de nouveaux types de perturbations.
- Le signal `zone_mismatch` dépend de la vue déclarée des photos (D-15) ; sans vue déclarée, seule la zone du devis est comparée.
- Le dossier étiqueté à la main CLM-HL-L06 a inspiré la règle de zone : il ne compte pas comme preuve indépendante de son efficacité.

### B.10 Maintenance

- **Régler** : `make tune` sur dev uniquement, coût inchangé ; toute nouvelle valeur passe dans `config.py` par un commit dédié, avec une entrée dans `docs/DECISIONS.md`.
- **Mesurer** : `make eval` régénère `results/metrics.json`, `results/eval/` et `results/plots/` ; cette fiche est ensuite rendue à partir de ces fichiers.
- **Vérifier** : `tests/test_official_cases.py` (cas officiels), `tests/test_history.py` (photo déjà fournie), `tests/test_zone_consistency.py` (zone), `tests/test_perturbations.py` (états nommés) ; un nouveau signal doit avoir un test, une entrée dans `docs/DECISIONS.md` et une mesure sur dev avant toute mesure sur test.
