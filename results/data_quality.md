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

_En attente de l'import des sorties Kaggle (`scripts/import_kaggle_outputs.py`)._
