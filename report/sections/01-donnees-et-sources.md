<!-- Généré depuis report/templates/01-donnees-et-sources.md.tmpl : ne pas éditer. -->

## 1. Données et sources

VeriClaim s'appuie sur quatre sources de données et sur un modèle de base pré-entraîné. Aucune donnée réelle de client n'est utilisée : tous les dossiers de sinistre sont fictifs. Les images VehiDE, les splits générés, le jeton Kaggle et les poids `.pt` restent hors du dépôt Git.

### 1.1 Vue d'ensemble

| Source | Rôle dans le projet | Volume | Licence / statut |
|---|---|---|---|
| Pack synthétique officiel (`data/synthetic-dataset/`) | Cas de développement, démonstration, tests de non-régression | 4 dossiers | Fourni par les organisateurs pour le hackathon ; données fictives ; aucune licence de redistribution explicite, utilisé dans ce seul cadre |
| Générateur avec graine (`src/vericlaim/eval/generator.py`) | Splits dev (réglage) et test (mesure finale) | dev : 200 ; test : 300 dossiers | Code de l'équipe ; splits non versionnés, recréés à l'identique par `make eval` |
| Cas étiquetés à la main (`data/hand-labelled/`) | Situations hors gabarits, labels posés par des personnes | voir 1.4 | Écrits par l'équipe ; données fictives |
| VehiDE (Kaggle, `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`, version 1) | Entraînement et évaluation du détecteur de dommages sur photos réelles | voir 1.5 | Apache-2.0 ; source citée, images jamais versionnées |
| Poids de base Ultralytics (`yolo11n.pt`) | Initialisation du détecteur fine-tuné | un fichier de poids | AGPL-3.0 ; le fichier ONNX exporté en dérive et relève donc de l'AGPL-3.0 |

### 1.2 Pack synthétique officiel

Les 4 cas `CLM-SYN-001` à `004` ont des labels visibles (`expected-results.json`). Ils servent au développement et à la démonstration, jamais à la mesure finale. La démonstration utilise donc des cas de développement, distincts du split test.

### 1.3 Générateur et splits dev / test

Le générateur (version `gen-v1`) tire un scénario latent, rend les pièces qu'enverrait un assuré (formulaire, police, photos SVG ou JPEG, devis TXT ou PDF), puis en déduit le label à partir des règles du contrat (détail au chapitre 5).

| Split | Dossiers | Graine | Perturbations vues | Perturbations réservées |
|---|---|---|---|---|
| dev | 200 | 42 + 0 | 25 % des dossiers | 0 % |
| test | 300 | 42 + 1 000 | 15 % des dossiers | 25 % des dossiers |

Les types de perturbations réservés au test (`estimate_layout_variant`, `estimate_english`, `photo_jpeg_noisy`, `red_vehicle`) n'apparaissent jamais en dev.

### 1.4 Cas étiquetés à la main

Chaque membre de l'équipe écrit des dossiers au même format que le pack officiel et les étiquette ; l'autre membre les étiquette à l'aveugle à partir des seules pièces. L'empreinte SHA-256 des labels d'auteur est versionnée avant les labels eux-mêmes (pré-enregistrement). Protocole complet au chapitre 5 et dans `data/hand-labelled/README.md`. Le pipeline ne lit jamais le dossier `labels/`.

### 1.5 VehiDE

VehiDE est le jeu recommandé par le sujet : photos de véhicules endommagés annotées par régions (format VIA), sous licence Apache-2.0 selon la page Kaggle. Attribution : *VehiDE Dataset: Automatic Vehicle Damage Detection*, publié sur Kaggle par hendrichscullen. Les images ne sont ni copiées ni redistribuées ; l'entraînement se fait dans un carnet Kaggle où le jeu est monté (D-13).

| Split | Origine | Images | Boîtes |
|---|---|---|---|
| train | `train` officiel, moins la part de validation et les doublons du test | 10 442 | 27 083 |
| val | 10 % du `train` officiel, graine 42 | 1 160 | — |
| test (réservé) | fichier d'annotations `val` officiel | 2 322 | 6 030 |

| Classe | Boîtes train | Boîtes val | Boîtes test |
|---|---|---|---|
| `be_den` (feu cassé) | 2086 | 236 | 458 |
| `mat_bo_phan` (pièce manquante) | 2134 | 236 | 448 |
| `mop_lom` (bosse) | 4232 | 476 | 971 |
| `rach` (déchirure) | 4128 | 412 | 963 |
| `thung` (perforation) | 1799 | 202 | 416 |
| `tray_son` (rayure de peinture) | 11057 | 1197 | 2378 |
| `vo_kinh` (vitre brisée) | 1647 | 166 | 396 |

Le split de test réservé n'est utilisé ni pour l'entraînement, ni pour l'arrêt anticipé, ni pour le choix du modèle. L'orientation EXIF des photos tournées est tranchée à partir des annotations elles-mêmes (repère retenu : `stored`), puis les images sont réécrites sans balise d'orientation, afin que pixels et boîtes concordent quel que soit l'outil de lecture.

### 1.6 Licences des composants de modèle

- **VehiDE** : Apache-2.0 ; attribution ci-dessus, aucune redistribution des images.
- **Ultralytics YOLO11** : le paquet `ultralytics` et les poids de base `yolo11n.pt` sont sous AGPL-3.0. Le modèle fine-tuné et son export ONNX (`models/vehide-yolo.onnx`) sont des œuvres dérivées : s'ils sont distribués, c'est sous AGPL-3.0, avec le carnet d'entraînement versionné comme source. L'inférence locale (`src/vericlaim/vision/onnx_yolo.py`, onnxruntime + numpy) n'importe pas `ultralytics`, mais cela ne change rien au statut des poids.
- **PyMuPDF**, utilisé pour rastériser les SVG et lire ou produire des PDF, est lui aussi distribué sous AGPL-3.0 (ou sous licence commerciale de son éditeur). Un usage commercial fermé demanderait de revoir ces deux composants.

### 1.7 Contrôles de fuite

| Risque | Contrôle |
|---|---|
| Image VehiDE présente à la fois en train et en test | Les images du `train` identiques octet pour octet à une image de test sont retirées du train et de la validation : 5 images retirées |
| Recouvrement dev / test | Graines distinctes (décalages 0 et 1 000), types de perturbations réservés au test |
| Labels dérivés du pipeline | Le générateur n'importe ni le pipeline, ni l'arbitre, ni le module de fraude (`test_generator_does_not_import_the_pipeline`) ; les règles du contrat y sont recopiées indépendamment de `config.py` |
| Pipeline qui lirait la vérité terrain | Le pipeline ne lit jamais `labels.json` (`test_pipeline_runs_without_labels`) |
| Légende SVG lue par le détecteur | `<title>`, `<desc>` et `<text>` sont supprimés avant rastérisation (D-08) |
| Photo comparée à elle-même dans l'historique | Un dossier n'est comparé qu'aux dossiers strictement antérieurs (D-12) |
| Démonstration sur les données de test | La démonstration utilise les cas officiels, qui sont des cas de développement |
| Identifiants ou cas communs entre dev et test | `results/data_quality.md` : 0 identifiant de dossier et 0 identifiant de police communs, 0 cas identique ; 17 pièces identiques octet pour octet, toutes sans information propre au dossier (photo sans dommage ou inutilisable, devis illisible) ; 278 descriptions du test existent mot pour mot en dev (gabarits communs : limite de réalisme, pas fuite de labels) |
