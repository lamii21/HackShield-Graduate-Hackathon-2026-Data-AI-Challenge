# Qualité des données

Généré par `python -m vericlaim.eval.data_quality` (ne pas éditer à la main). Les cas étiquetés à la main et leurs labels ne sont pas lus ici.

## Jeu synthétique officiel (`data/synthetic-dataset/`)

- Dossiers : 4 ; identifiants en double : aucun.
- Champs obligatoires manquants : aucun ; champs optionnels absents : {'declared_at': 4}.
- Dates d'incident mal formées : aucun ; dossiers sans police connue : aucun.
- Pièces jointes : 6, absentes du disque : aucun.
- Fichiers identiques partagés par plusieurs dossiers : 2 (`damage-left-side.svg` : CLM-SYN-001, CLM-SYN-003; `repair-estimate.txt` : CLM-SYN-001, CLM-SYN-003, CLM-SYN-004). Construction du jeu officiel : CLM-SYN-003 reprend la photo de CLM-SYN-001 (signal « photo déjà fournie », D-12). Le dossier de démonstration `data/sample-claim/` reprend 3 fichier(s) des dossiers officiels : il est exclu de l'historique des photos.

## Split généré `dev` (200 dossiers)

- Champs obligatoires manquants : {'attachments': 3} (dossiers sans pièce jointe, par scénario : {'uncovered_peril': 3}) ; dates d'incident mal formées (perturbation voulue) : 9 ; pièces listées absentes du disque (perturbation voulue) : 12.
- Dossiers avec un motif de fraude : 37 ; dossiers avec une perturbation réservée au test : 0.
- Fichiers identiques entre dossiers du même split : 17, dont 17 ne contiennent que des pièces sans information propre au dossier (photo sans dommage ou inutilisable, devis illisible), rendues à l'identique.

| Routage attendu | Dossiers |
|---|---|
| automatic | 90 |
| human_review | 78 |
| fraud_review | 32 |

| Décision attendue | Dossiers |
|---|---|
| undetermined | 102 |
| covered | 66 |
| not_covered | 32 |

| Scénario | Dossiers |
|---|---|
| covered_clean | 62 |
| covered_weak_signals | 18 |
| missing_estimate | 18 |
| fraud_estimate_before_incident | 17 |
| fraud_amount_inflated | 15 |
| outside_period | 13 |
| ambiguous_no_visible_damage | 12 |
| ambiguous_severity_mismatch | 12 |
| uncovered_peril | 10 |
| excluded_mechanical | 9 |
| missing_photo | 9 |
| fraud_combined | 5 |

| Perturbation | Dossiers |
|---|---|
| none | 157 |
| blank_photos | 16 |
| missing_file_listed | 12 |
| malformed_date | 9 |
| corrupt_estimate | 6 |

## Split généré `test` (300 dossiers)

- Champs obligatoires manquants : {'attachments': 7} (dossiers sans pièce jointe, par scénario : {'uncovered_peril': 7}) ; dates d'incident mal formées (perturbation voulue) : 11 ; pièces listées absentes du disque (perturbation voulue) : 13.
- Dossiers avec un motif de fraude : 51 ; dossiers avec une perturbation réservée au test : 67.
- Fichiers identiques entre dossiers du même split : 20, dont 20 ne contiennent que des pièces sans information propre au dossier (photo sans dommage ou inutilisable, devis illisible), rendues à l'identique.

| Routage attendu | Dossiers |
|---|---|
| automatic | 138 |
| human_review | 116 |
| fraud_review | 46 |

| Décision attendue | Dossiers |
|---|---|
| undetermined | 147 |
| covered | 100 |
| not_covered | 53 |

| Scénario | Dossiers |
|---|---|
| covered_clean | 96 |
| covered_weak_signals | 22 |
| missing_estimate | 22 |
| uncovered_peril | 22 |
| excluded_mechanical | 21 |
| fraud_amount_inflated | 20 |
| fraud_estimate_before_incident | 19 |
| missing_photo | 19 |
| ambiguous_no_visible_damage | 17 |
| ambiguous_severity_mismatch | 17 |
| outside_period | 13 |
| fraud_combined | 12 |

| Perturbation | Dossiers |
|---|---|
| none | 181 |
| estimate_layout_variant | 20 |
| red_vehicle | 18 |
| blank_photos | 15 |
| photo_jpeg_noisy | 15 |
| estimate_english | 14 |
| corrupt_estimate | 13 |
| missing_file_listed | 13 |
| malformed_date | 11 |

## Fuites entre dev et test

- Identifiants de dossier communs : 0 ; polices communes : 0.
- Pièces jointes identiques octet pour octet : 17, dont 17 sans information propre au dossier (photo sans dommage ou inutilisable, devis illisible).
- Cas identiques (scénario, montant, dates) : 0.
- Fichiers du jeu officiel présents dans les splits générés : 0.
- Dossiers test dont la description existe mot pour mot en dev : 278 (descriptions distinctes : 76 en dev, 83 en test). Attendu : les descriptions viennent de gabarits communs ; c'est une limite de réalisme, pas une fuite de labels (les labels dépendent du scénario latent, pas du texte).

## VehiDE

- Fichiers d'annotations : {'train': '0Train_via_annos.json', 'test': '0Val_via_annos.json'} ; découpage : official val = test (held out); val = 10% of official train, seed 42; train/val images byte-identical to a test image removed.
- Classes : be_den, mat_bo_phan, mop_lom, rach, thung, tray_son, vo_kinh.
- Régions ignorées (forme ou classe illisible) : {'official_train': 0, 'official_val': 0} ; noms de fichier présents dans les deux fichiers officiels : 0.
- Orientation EXIF : 0 images annotées tournées de 90° ; repère des annotations : stored (votes {}).
- Images illisibles ignorées (fichier tronqué ou corrompu, jamais chargées à moitié) : 16.
  - `train` : `image/image/28042020_081842image605326.jpg` (OSError: image file is truncated (0 bytes not processed))
  - `train` : `image/image/04052020_152107image748519.jpg` (OSError: image file is truncated (0 bytes not processed))
  - `train` : `image/image/04052020_152101image628633.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/02012020_082351image833616.jpg` (OSError: image file is truncated (21 bytes not processed))
  - `train` : `image/image/13032020_144737image20659.jpg` (OSError: image file is truncated (0 bytes not processed))
  - `train` : `image/image/13032020_144756image760735.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/13032020_144753image617184.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/24032020_140444image375775.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/13032020_144759image376956.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/24032020_091653image573732.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/04052020_152057image59498.jpg` (OSError: broken data stream when reading image file)
  - `train` : `image/image/13032020_144742image419520.jpg` (OSError: broken data stream when reading image file)
  - `val` : `image/image/25032020_091214image992948.jpg` (OSError: broken data stream when reading image file)
  - `val` : `image/image/25032020_091232image529852.jpg` (OSError: broken data stream when reading image file)
  - `test` : `validation/validation/24032020_094730image64439.jpg` (OSError: image file is truncated (0 bytes not processed))
  - `test` : `validation/validation/24032020_140438image435324.jpg` (OSError: image file is truncated (83 bytes not processed))

| Split | Images | Boîtes | Sans boîte | Manquantes | Retirées (doublon du test) | Boîtes rognées |
|---|---|---|---|---|---|---|
| train | 10442 | 27083 | 0 | 0 | 5 | 1171 |
| val | 1160 | 2925 | 0 | 0 | 0 | 120 |
| test | 2322 | 6030 | 0 | 0 | 0 | 296 |

| Classe | train | val | test |
|---|---|---|---|
| be_den | 2086 | 236 | 458 |
| mat_bo_phan | 2134 | 236 | 448 |
| mop_lom | 4232 | 476 | 971 |
| rach | 4128 | 412 | 963 |
| thung | 1799 | 202 | 416 |
| tray_son | 11057 | 1197 | 2378 |
| vo_kinh | 1647 | 166 | 396 |
