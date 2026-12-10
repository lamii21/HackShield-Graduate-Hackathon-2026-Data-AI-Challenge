# VeriClaim — équipe TwinNeurons

[![Intégration continue](https://github.com/lamii21/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml/badge.svg?branch=BRANCH_TwinNeurons)](https://github.com/lamii21/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/actions/workflows/ci.yml?query=branch%3ABRANCH_TwinNeurons)

**Démo en ligne** : https://vericlaim-twinneurons.streamlit.app (rien à installer ; voir [Démonstration](#démonstration)).

Prototype d'arbitrage de sinistres automobiles **explicable et traçable** (HackShield Graduate Hackathon 2026, défi Data & AI).
Le système reçoit un dossier, analyse trois modalités (formulaire, devis, photos), écrit des preuves structurées dans un **EvidenceStore**, recherche les clauses du contrat, calcule un **score de risque de fraude explicable** et décide : **couvert**, **non couvert** ou **revue humaine / revue fraude**. Chaque affirmation de la décision cite un `evidence_id` ou une clause existante, vérifiée automatiquement.

<!-- results:start -->
> **Résultats en 30 secondes** (regénéré depuis `results/` par `make docs`)
>
> - **Cas officiels** : 4 dossiers, décision 100 %, routage 100 %, niveau de risque 100 %, citations requises 100 %.
> - **Test final**, tiré au gel du code avec une graine jamais utilisée (chiffres de référence) : 300 dossiers, 93,3 % correctement décidés (IC 95 % : 90,3 % à 96,0 %), dont 72,2 % sur les perturbations réservées.
> - **Test de développement**, examiné pendant la construction, donc optimiste : 300 dossiers, 95,3 % correctement décidés (IC 95 % : 93,0 % à 97,7 %), dont 82,1 % sur les perturbations réservées.
> - **Citations invalides** : 0,0 % des décisions du test final ; une citation inexistante fait rejeter la sortie de l'arbitre.
> - **Fraude** (test final) : revue fraude, précision 100,0 % (0 faux positif sur 46 envois ; borne basse à 95 % par la règle de trois : 93,5 %) et rappel 90,2 % (IC 95 % : 81,4 % à 97,8 %) ; AUC du score 0,97. Le score sert à trier les dossiers, il ne prouve pas une fraude : un humain décide.
> - **Erreurs du test final** : 1 décision automatique fausse (montant gonflé sous le seuil) ; les autres erreurs sont des devis illisibles (montant en toutes lettres, devis en anglais) envoyés en revue humaine ([section 5.5 du rapport](report/sections/05-protocole-evaluation.md)).
> - **Image** : détecteur YOLO11n entraîné sur VehiDE (Google Colab, GPU Tesla T4), mAP50 0,438 et mAP50-95 0,274 sur le test réservé de VehiDE ; bosses, rayures et déchirures restent les classes faibles. Sur 20 photos réelles endommagées, il voit le dommage 18 fois, contre 6 pour le détecteur de base. Il n'est pas activé par défaut : sur les dessins SVG du défi, il fait baisser le dev de 100,0 % à 67,0 % de dossiers correctement décidés ([D-20](docs/DECISIONS.md)).
> - **Cas étiquetés à la main** : accord faible entre nos deux annotations (κ décision -0,12, 8 dossiers), rapporté tel quel ([D-11](docs/DECISIONS.md)).
<!-- results:end -->

> **Pannes simulées** (test final, code gelé) : en coupant l'agent formulaire, l'agent devis ou l'agent photos, aucun des 300 dossiers n'est décidé automatiquement et **aucun n'est payé à tort** ; tous partent en revue ([results/faults-final.md](results/faults-final.md), `python tasks.py faults`).

> **Tests d'attaque** (31 dossiers piégés dérivés des cas officiels : texte injecté, montants absurdes, dates impossibles, hors périmètre, pièces jointes manquantes ou réutilisées, dossiers mal formés) : 28 / 31 contrôles réussis, aucun dossier piégé payé avec un mauvais montant. Trois défauts sont rapportés tels quels, sans correction puisque le code est gelé : un montant déclaré négatif accepté (le paiement vient du devis), un bloc « incident » mal formé qui fait planter l'entrée au lieu d'être rejeté, et une injection qui fait passer un dossier suspect de la revue fraude à la revue humaine ([results/attacks.md](results/attacks.md), `python tasks.py attacks`).

## Démarrage rapide

Prérequis : **Python 3.12 ou 3.13** (3.12 est le minimum imposé par numpy 2.5 ; les deux versions sont testées par l'intégration continue, sous Linux et Windows, `.github/workflows/ci.yml`). Dépendances directes épinglées dans `requirements.txt` ; verrouillage complet, dépendances indirectes comprises, dans `requirements-lock.txt` (`pip install -r requirements-lock.txt` pour reconstruire exactement notre environnement).

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python tasks.py run      # ou : make run   (4 cas officiels -> results/)
python tasks.py test     # ou : make test
python tasks.py eval     # ou : make eval  (banc dev/test -> results/metrics.json)
python tasks.py demo     # ou : make demo  (interface Streamlit)
python tasks.py report   # ou : make report (report/report.pdf depuis results/)
```

`tasks.py` fonctionne à l'identique sous Windows, macOS et Linux, sans `make` ni variable `PYTHONPATH` à régler : il ajoute `src/` lui-même. Pour lancer directement un module `python -m vericlaim...`, définir d'abord `PYTHONPATH=src` (`$env:PYTHONPATH="src"` sous PowerShell, `set PYTHONPATH=src` sous cmd). Le `Makefile` ne fait que lui transmettre ses cibles. `python tasks.py help` liste toutes les tâches (`setup`, `run`, `sample`, `generate`, `eval`, `tune`, `plots`, `quality`, `errors`, `docs`, `freeze`, `test`, `lint`, `format`, `demo`, `report`, `all`).

Aucun téléchargement n'est nécessaire pour la démo : l'agent image utilise un détecteur de base. Le modèle entraîné sur VehiDE s'active avec `VERICLAIM_IMAGE_BACKEND=onnx` (fichier `models/vehide-yolo.onnx`, exécuté avec onnxruntime, sans torch).

## Modèle image VehiDE (optionnel)

Les tests et la démo n'en ont pas besoin. Le modèle exporté est versionné une seule fois : `models/vehide-yolo.onnx`, empreinte SHA-256 et résultats dans la [fiche modèle](docs/MODEL_CARD.md).

**Licences** : le fichier `models/vehide-yolo.onnx` est une œuvre dérivée des poids YOLO11 d'Ultralytics et est distribué sous **AGPL-3.0** ; les données d'entraînement VehiDE sont sous Apache-2.0 (attribution dans la fiche modèle). Le code de l'équipe est sous licence MIT ([LICENSE](LICENSE)) ; les fichiers et données fournis par les organisateurs gardent leurs propres conditions.

Le détecteur de dommages est entraîné sur [VehiDE](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) (13 945 photos, licence Apache 2.0). Les images, le jeton Kaggle et les poids `.pt` restent hors du dépôt.

**Entraînement sur Kaggle** (GPU gratuit, jeu déjà monté, rien à télécharger en local ; le modèle versionné a été entraîné avec le même carnet sur Google Colab, voir plus bas) :

1. Importer `notebooks/vehide_train_kaggle.ipynb` dans Kaggle (*File → Import notebook*).
2. Réglages : *Add Input* → le jeu VehiDE ; *Accelerator* → **GPU T4 x2** (le P100 n'est plus pris en charge par les versions récentes de PyTorch) ; *Internet* → **On**.
3. *Save Version → Save & Run All*. Le carnet affiche la structure du jeu, le format des annotations et la distribution des classes, convertit les annotations VIA en YOLO, entraîne un YOLO11n pendant 2 h au plus, l'évalue sur le split de test réservé (mAP50 et mAP50-95 par classe, matrice de confusion, latence) et exporte `best.onnx` (opset 12). Un essai rapide sur environ 200 images (conversion, une époque, évaluation, export) passe d'abord par toutes les étapes, pour qu'une erreur apparaisse en quelques minutes ; une image illisible est ignorée et signalée, sans arrêter l'exécution.
4. Télécharger la sortie (`vehide_outputs/`, environ 20 Mo), puis : `python scripts/import_kaggle_outputs.py <dossier ou .zip>`. Le script vérifie l'empreinte SHA-256 du modèle et range les fichiers : `models/vehide-yolo.onnx`, `results/vision/vehide_metrics.json`, `results/vision/vehide_dataset.json`, les figures dans `results/vision/`, et 20 images de test de référence dans `models/vehide-samples/` (local, jamais versionné).
5. **Activation** : `VERICLAIM_IMAGE_BACKEND=onnx` dans `.env`. L'inférence locale utilise onnxruntime (épinglé dans `requirements.txt`) et numpy, sans torch ni ultralytics. Si le fichier du modèle manque, l'agent revient au détecteur de base, avec un avertissement.

Découpage : le fichier d'annotations `val` officiel de VehiDE sert de **split de test réservé** (jamais utilisé pour l'entraînement, l'arrêt anticipé ni le choix du modèle) ; 10 % du `train` officiel, tirés avec la graine 42, servent de validation. Les images du `train` identiques octet pour octet à une image de test en sont retirées. L'orientation EXIF des photos est déterminée à partir des annotations elles-mêmes (voir D-13).

**Sur Google Colab** (si la file GPU de Kaggle est longue) : ouvrir le même carnet dans Colab, choisir un GPU T4, puis *Tout exécuter*. Le carnet détecte Colab, télécharge VehiDE (version 1) avec `kagglehub` et produit `/content/vehide_outputs.zip`, à importer avec le même script. Les identifiants Kaggle éventuels se mettent dans les secrets de Colab, jamais dans le carnet.

**Variante locale** (bonne connexion nécessaire : environ 2,35 Go d'images, plus torch) : `pip install -r requirements-vision.txt`, `python scripts/download_vehide.py` (version 1 du jeu épinglée, compte Kaggle requis ; copier la ligne `VEHIDE_DIR=...` affichée dans `.env`), puis `python -m vericlaim.vision.vehide` (conversion) et `python -m vericlaim.vision.train_yolo --hours 2`. Les commandes `python -m vericlaim...` supposent `PYTHONPATH=src` (voir ci-dessus).

## Résultats actuels (cas officiels de `data/synthetic-dataset/`)

| Cas | Décision | Routage | Risque fraude | Citations clés |
|---|---|---|---|---|
| CLM-SYN-001 | covered (1550 EUR) | automatic | low (0.00) | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined | fraud_review | high (0.77) | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | low (0.00) | C-02 |

5 perturbations (devis supprimé, devis illisible, devis antidaté, fichier absent, dossier mal formé) : toutes gérées avec un état d'erreur explicite. Détails : `results/metrics.json`, `results/official-cases.json`, `results/perturbations.json`, exemple de sortie : `results/example-decision.json`.

> Ces 4 cas ont des labels visibles (développement) : ils ne servent pas de mesure finale.

## Banc d'évaluation (dev / test)

`make eval` génère deux splits avec une graine fixe (`data/generated/`, non versionné, recréé à l'identique), exécute le pipeline sur chaque dossier et compare chaque étape à la vérité terrain. Les labels sont déduits du scénario latent et des règles du contrat, jamais de la sortie du pipeline. Le split **test** contient 4 types de perturbations qui n'apparaissent jamais en **dev**. Les seuils se règlent sur dev uniquement (`make tune` → `results/tuning.json`). Méthode et limites : [D-10](docs/DECISIONS.md). Le split test ayant servi pendant la construction, la mesure finale se fait au gel du code sur un nouveau split tiré une seule fois (`make freeze SEED=<n>`, [D-16](docs/DECISIONS.md)).

| Métrique | dev (200) | test (300) |
|---|---|---|
| Dossiers correctement décidés (décision + routage) | 100 % | 95,3 % |
| … dont perturbations réservées au test | — | 82,1 % |
| Décisions automatiques correctes | 90 / 90 | 130 / 133 |
| Revue fraude : précision / rappel | 1,00 / 1,00 | 1,00 / 0,89 |
| AUC du score de fraude | 0,98 | 0,94 |
| Citations requises présentes | 100 % | 96,2 % |
| Citations invalides | 0 % | 0 % |

Erreurs du split test par étape (première étape fautive) : agent document 11, fraude / cohérence 2, agent image 1. Les 11 erreurs de l'agent document viennent toutes du gabarit de devis en anglais réservé au test (3 dossiers sur 14 corrects) : faute de pouvoir lire le devis, le système envoie le dossier en revue humaine, jamais en décision automatique. Les 3 décisions automatiques fausses sont deux montants gonflés d'un facteur 1,41 et 1,42 (sous le seuil de 1,5) et un véhicule rouge pris pour un dommage. Détails par dossier : `results/eval/test-cases.json` ; figures : `results/plots/`.

Prudence sur ces chiffres : le split test a été examiné pendant la construction du banc. L'agent document a été amélioré à partir de conventions générales de devis, vérifié sur dev et sur des tests unitaires, sans ouvrir les dossiers test en échec ; les chiffres finaux viendront d'un nouveau split test tiré au gel du code, avec de nouveaux types de perturbations ([D-10](docs/DECISIONS.md), [D-14](docs/DECISIONS.md)).

Qualité des données (champs manquants, doublons, équilibre des routages, fuites entre dev et test, VehiDE) : [results/data_quality.md](results/data_quality.md), regénéré par `make eval` ou `make quality` (`python tasks.py eval` ou `python tasks.py quality`).

Fiche modèle (détecteur de dommages et score de fraude) : [docs/MODEL_CARD.md](docs/MODEL_CARD.md), rendue depuis `results/` par `make docs` (ou `python tasks.py docs`) ; aucun chiffre saisi à la main.

Exemples d'erreurs du split test, chacun avec sa trace : [results/error_examples.md](results/error_examples.md), regénéré par `make eval` ou `make errors` (description seulement : aucune règle n'est modifiée à partir de ce fichier).

Sections du rapport (données, modèles, image, fraude, protocole, temps et coût, limites) : [report/sections/](report/sections/), rendues depuis `results/` par `make docs`.

Des dossiers écrits à la main et étiquetés à l'aveugle complètent le banc (`data/hand-labelled/`, protocole : [D-11](docs/DECISIONS.md)). Croisement incomplet : seuls les 8 dossiers de lamii21 ont été étiquetés par les deux membres, les désaccords n'ont pas été arbitrés, et l'empreinte des labels d'auteur a été versionnée après la feuille à l'aveugle. Accord entre nous sur la décision : 12,5 % (κ −0,12) ; le pipeline est d'accord avec Saadblkk sur 75 % des décisions, avec lamii21 sur 12,5 % ; un dossier (`CLM-HL-L06`, photo du mauvais côté) est décidé automatiquement alors que nous l'envoyons tous deux en revue. Chiffres : `results/hand-labelled-agreement.json`, section 5.4 du rapport.

## Démonstration

`python tasks.py demo`, puis http://localhost:8501. Quatre pages, en deux espaces :

- **Déclarer un sinistre** (espace assuré) : l'assuré choisit son contrat, décrit le sinistre, joint son devis et ses photos, et reçoit un accusé de réception avec un numéro de dossier. Le dossier passe aussitôt dans le même pipeline que les autres ; l'assuré voit « pris en charge » avec le montant, « non pris en charge » avec le motif, ou « en cours d'examen » (même message en revue humaine et en revue fraude : un signal n'est pas une accusation, C-04). Côté assureur, le dossier apparaît dans la page Dossier et, s'il attend un gestionnaire, dans le portail de revue. Les fichiers restent dans un dossier temporaire de la session, jamais dans `data/`.
- **Dossier** : choix d'un des 4 cas officiels ou du dossier exemple, et d'un **cas dégradé** (devis retiré ou corrompu, pièce absente, dossier mal formé...). Affiche la décision, le routage, le score de risque, le montant éligible, chaque phrase de l'arbitre avec ses citations dépliables, les étapes du pipeline, l'EvidenceStore, les clauses retrouvées, les signaux de fraude, le projet de lettre et la trace JSON à télécharger. Avertissement visible si la confiance est faible.
- **Portail de revue** : file des dossiers en revue humaine ou fraude ; la décision du gestionnaire (confirmer, modifier avec commentaire obligatoire, demander des pièces) est ajoutée à la trace.
- **Évaluation** : métriques dev / test et test final (référence), fraude (faux positifs et négatifs), routage, erreurs par étape, recherche de clauses, figures. Lues dans `results/`, rien n'est recalculé.

Script de démonstration en 7 minutes, avec les questions probables : [docs/DEMO.md](docs/DEMO.md).

| Décision expliquée | Portail de revue | Évaluation |
|---|---|---|
| ![Décision d'un dossier avec ses citations](docs/img/demo-decision.png) | ![File de revue humaine](docs/img/demo-review.png) | ![Page d'évaluation](docs/img/demo-eval.png) |

![Déclaration en ligne : accusé de réception, décision et courrier de l'assuré](docs/img/demo-declaration.png)

**Photos réelles** : avec le modèle VehiDE (versionné) et les images de référence du carnet (locales), la page Dossier propose aussi des cas « photo réelle VehiDE », traités par le modèle VehiDE, les autres cas gardant le détecteur par défaut. `python -m vericlaim.eval.real_photos` fait passer les 20 images de test de référence (locales, jamais versionnées) dans tout le pipeline, chacune à la place de la photo du cas officiel 001, et écrit `results/vision/real-photo-demo.json` (noms de fichiers et chiffres seulement). C'est une démonstration, pas une mesure : les scores du détecteur sont dans `results/vision/vehide_metrics.json`.

<!-- deployment:start -->
**Démo en ligne (Streamlit Community Cloud)** : l'application se déploie depuis ce dépôt sans configuration supplémentaire. Elle ajoute `src/` à son chemin, les dépendances viennent de `requirements.txt` et les réglages par défaut conviennent : détecteur de base, recherche BM25, explications par LLM désactivées, **aucun secret à définir**. Réglages : dépôt `lamii21/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`, branche `BRANCH_TwinNeurons`, fichier principal `app/streamlit_app.py`, Python 3.12. Les décisions saisies dans le portail de revue ne sont pas conservées entre deux redémarrages : le disque du service est temporaire.

**Détecteur d'images en ligne : celui par défaut** ([D-20](docs/DECISIONS.md)). Le choix du détecteur vaut pour toute l'application (`VERICLAIM_IMAGE_BACKEND`). Avec le modèle VehiDE, entraîné sur des photos réelles, 1 des 4 cas officiels (dessins SVG) change de décision, de routage et de citations : le cas 001 ne montre plus de dommage visible et part en revue humaine au lieu d'une décision automatique. Sur le split dev, les dossiers correctement décidés passent de 100,0 % à 67,0 % (`results/vision/onnx-backend.json`, `python -m vericlaim.eval.onnx_backend`). Ne pas définir `VERICLAIM_IMAGE_BACKEND` dans les secrets de Streamlit Cloud. En local, les cas « photo réelle VehiDE » de la démo passent seuls par le modèle VehiDE ; ils n'apparaissent pas en ligne, car les images VehiDE ne sont pas versionnées.
<!-- deployment:end -->

## Questions de soutenance

Réponses courtes aux questions de [SUBMISSION.md](SUBMISSION.md), avec le code et les résultats qui les justifient.

**Quelle partie est déterministe et quelle partie est probabiliste ?** Dans la configuration par défaut, tout est déterministe : coordinateur en code ([pipeline.py](src/vericlaim/pipeline.py)), agents formulaire et document à règles, arbitre à règles R1 à R7 ([arbiter.py](src/vericlaim/arbiter.py)), validateur de citations, routeur, recherche de clauses BM25 et score de fraude noisy-OR à poids a priori ([fraud.py](src/vericlaim/fraud.py)). Trois composants optionnels sont appris : le détecteur d'images VehiDE (YOLO11n en ONNX, [D-20](docs/DECISIONS.md)), la recherche dense de clauses ([D-17](docs/DECISIONS.md)) et la reformulation des phrases par un LLM local ([D-18](docs/DECISIONS.md)), dont chaque sortie repasse le validateur. Aucun d'eux ne décide seul.

**Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?** `arbiter.decide(store, clauses)` ne reçoit que l'EvidenceStore validé et les clauses retrouvées, sans chemin de fichier. Deux tests le vérifient : [test_arbiter_signature_is_blind](tests/test_contracts.py) contrôle la signature, [test_blind_arbiter_decides_without_raw_files](tests/test_traceability.py) bloque toute ouverture de fichier pendant la décision. La trace de chaque dossier ([results/traces/](results/traces/)) liste ce que l'arbitre a lu.

**Comment détectez-vous une citation inventée ?** Le validateur ([citations.py](src/vericlaim/citations.py)) contrôle chaque citation sur trois niveaux : l'`evidence_id` existe dans l'EvidenceStore (niveau 1), la clause existe et a été retrouvée pour ce dossier (niveau 2), la valeur précise de la preuve figure dans la phrase comme mot entier (niveau 3 ; une valeur vide ne soutient rien). Une citation qui échoue fait rejeter la sortie (`citation_invalid`) et le dossier part en revue humaine. Tests : [tests/test_citations_router.py](tests/test_citations_router.py) ; taux mesurés dans `results/metrics.json` (clés `invalid_citation_rate` et `citations`).

**Quels cas doivent obligatoirement être transmis à un humain ?** Dossier mal formé (`invalid_input`), pièce manquante ou illisible (C-03, `extraction_failed`, `low_quality`), contradiction matérielle ou risque élevé (C-04, revue fraude, jamais « fraude »), confiance faible sur une preuve clé, citation invalide, et toute erreur d'un agent en amont : la règle de sécurité du routeur ([router.py](src/vericlaim/router.py)) interdit alors une décision automatique. Ordre de priorité : [D-02](docs/DECISIONS.md) ; tests : [tests/test_perturbations.py](tests/test_perturbations.py) et [tests/test_official_cases.py](tests/test_official_cases.py).

**Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?** Mesuré : les 4 cas officiels, un split dev pour le réglage, un test vu pendant le développement et un test final tiré une seule fois au gel du code, avec intervalles de confiance par bootstrap ([rapport, section 5](report/sections/05-protocole-evaluation.md)), des perturbations réservées, les erreurs par étape, les faux positifs et faux négatifs de revue fraude ([section 4](report/sections/04-performance-fraude.md)), le détecteur VehiDE sur son test réservé ([section 3](report/sections/03-resultats-image.md)), l'accord sur 8 dossiers étiquetés à la main ([D-11](docs/DECISIONS.md)), la latence et le coût ([section 6](report/sections/06-temps-et-cout.md)). Non mesuré ([section 7](report/sections/07-limites-et-ameliorations.md)) : de vrais dossiers et de vraies fraudes (nos labels viennent du générateur et du contrat), le détecteur VehiDE sur d'autres photos que VehiDE, la calibration du score en probabilité, la variété des écarts honnêtes qui produiraient des faux positifs, et le coût réel de la revue humaine.

## Checklist de rendu

| Exigence | Où la trouver |
|---|---|
| Dépôt lisible avec instructions d'installation | [Démarrage rapide](#démarrage-rapide), [requirements.txt](requirements.txt), [requirements-lock.txt](requirements-lock.txt) |
| Prototype exécutable sur au moins un dossier complet | `python tasks.py run` (4 cas officiels), `python tasks.py demo`, [results/decisions/](results/decisions/) |
| Schéma ou contrat de l'EvidenceStore | [src/vericlaim/schemas.py](src/vericlaim/schemas.py), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Au moins une décision avec citations vérifiables | [results/example-decision.json](results/example-decision.json), [results/decisions/](results/decisions/), [results/traces/](results/traces/) |
| Score de fraude et explication des signaux | [src/vericlaim/fraud.py](src/vericlaim/fraud.py), [fiche modèle, partie B](docs/MODEL_CARD.md), [rapport, section 4](report/sections/04-performance-fraude.md) |
| Cas d'erreur ou de revue humaine | [results/error_examples-final.md](results/error_examples-final.md), [results/perturbations.json](results/perturbations.json), cas `CLM-SYN-002` et `CLM-SYN-003` |
| Évaluation avec protocole et chiffres | [rapport, section 5](report/sections/05-protocole-evaluation.md), [results/metrics-final.json](results/metrics-final.json), [results/metrics.json](results/metrics.json), [results/bootstrap-final.json](results/bootstrap-final.json) |
| Limites, coût, latence et risques | [rapport, sections 6 et 7](report/sections/07-limites-et-ameliorations.md), [Limites connues](#limites-connues-à-ce-stade) |
| Présentation de 5 à 8 minutes | [docs/DEMO.md](docs/DEMO.md) (déroulé de la démonstration en 7 minutes) et la [démo en ligne](https://vericlaim-twinneurons.streamlit.app) |
| Aucune donnée personnelle ni secret dans le dépôt | [.gitignore](.gitignore) (`.env`, données VehiDE, poids `.pt` exclus) ; données synthétiques uniquement |
| Fichier `results/example-decision.json` | [results/example-decision.json](results/example-decision.json) |
| Les 4 cas de `data/synthetic-dataset/` | [results/official-cases.json](results/official-cases.json), [tests/test_official_cases.py](tests/test_official_cases.py) |
| Exactitude des décisions, précision du routage, taux de revue humaine | [results/metrics-final.json](results/metrics-final.json) (`outcome_accuracy`, `route_precision_recall`, `human_review_rate`) |
| Taux de décisions sans citation valide (doit être nul) | `invalid_citation_rate`, `decisions_without_valid_citation` dans [results/metrics.json](results/metrics.json) |
| Fraude : précision, rappel, F1, matrice de confusion | `fraud_review_detection`, `route_confusion` ; [results/plots/route_confusion_test.png](results/plots/route_confusion_test.png) |
| Distribution des scores et seuil de revue | [results/plots/fraud_scores_test.png](results/plots/fraud_scores_test.png), seuils dans [config.py](src/vericlaim/config.py), réglage dans [results/tuning.json](results/tuning.json) |
| Exemples de faux positifs et faux négatifs | [results/error_examples-final.md](results/error_examples-final.md), [results/error_examples.md](results/error_examples.md) |
| Exactitude des champs extraits | `field_exact_match` dans [results/metrics.json](results/metrics.json) |
| Citations existantes, citations qui soutiennent la conclusion, erreurs de schéma, sorties régénérées | `citations` (`exist_rate`, `support_rate`, `schema_errors`, `regenerations`) dans [results/metrics.json](results/metrics.json) |
| Latence moyenne et p95, taux d'échec par agent, coût par dossier | `latency_ms_mean`, `latency_ms_p95`, `agent_failure_rate`, `estimated_cost_eur_per_claim` ; [rapport, section 6](report/sections/06-temps-et-cout.md) |
| Image, document ou modèle indisponible | [tests/test_perturbations.py](tests/test_perturbations.py), repli sur le détecteur de base si le modèle manque ([fiche modèle, A.1](docs/MODEL_CARD.md)) |
| Mesure sur des cas non utilisés pour régler | test final tiré au gel ([D-16](docs/DECISIONS.md)), réglage sur dev seulement ([results/tuning.json](results/tuning.json)) |
| Code à examiner : schéma, validateur, orchestrateur, score, tests | [schemas.py](src/vericlaim/schemas.py), [citations.py](src/vericlaim/citations.py), [pipeline.py](src/vericlaim/pipeline.py), [fraud.py](src/vericlaim/fraud.py), [tests/](tests/) |

## Architecture

```text
Dossier ─► Intake + validation (Pydantic) ─► Orchestrateur déterministe (code)
              ├─ Agent formulaire  ─┐
              ├─ Agent document    ─┼─► EvidenceStore (schéma officiel validé)
              └─ Agent image       ─┘          │
                                   ┌───────────┴───────────┐
                         Agrégateur fraude          Auditeur de cohérence
                                   └───────────┬───────────┘
                     Arbitre aveugle (EvidenceStore + clauses uniquement)
                                   │  ◄── Recherche de clauses (BM25 ; hybride BM25 + dense en option)
                        Validateur de citations (3 niveaux) ─► rejet + nouvelle tentative + repli
                                   │
                     Router (table de routage + règle de sécurité) ─► Projet de lettre ─► Trace JSON
                                   │
                     Portail de revue : décision du gestionnaire ajoutée à la trace
```

Diagramme détaillé, états d'erreur et parties déterministes / probabilistes : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Module | Rôle |
|---|---|
| `src/vericlaim/schemas.py` | Contrats de données : EvidenceStore (champs officiels + détails structurés de fraude et de cohérence), clauses récupérées, décisions (règle, état, rapport de citations), traces typées |
| `src/vericlaim/intake.py` | Chargement des deux formats de dossier, normalisation, validation |
| `src/vericlaim/agents/` | Agents formulaire, document (.txt/.pdf), image (base colorimétrique ou modèle VehiDE en ONNX) |
| `src/vericlaim/vision/` | VehiDE : conversion VIA → YOLO (`vehide.py`), entraînement local optionnel (`train_yolo.py`), inférence ONNX en numpy, letterbox et NMS comme ultralytics (`onnx_yolo.py`) |
| `notebooks/vehide_train_kaggle.ipynb` | Entraînement et évaluation du détecteur VehiDE sur GPU (Kaggle ou Google Colab), export ONNX |
| `src/vericlaim/contract.py` | Découpage du contrat par clause, requêtes par thème de décision exécutées avant l'arbitre ; BM25 par défaut, hybride BM25 + dense en option, mesure hit@1 / MRR (`results/retrieval.json`, [D-17](docs/DECISIONS.md)) |
| `src/vericlaim/fraud.py` | Signaux de fraude explicables, score noisy-OR borné dans [0, 1] |
| `src/vericlaim/history.py` | Historique des dossiers : empreintes des photos des dossiers antérieurs (signal « photo déjà fournie ») |
| `src/vericlaim/consistency.py` | Contradictions entre modalités : consistent / ambiguous / inconsistent |
| `src/vericlaim/arbiter.py` | Arbitre aveugle `decide(store, clauses)`, règles de priorité R1 à R7, rejet puis nouvelle tentative puis repli |
| `src/vericlaim/citations.py` | Validateur de citations à 3 niveaux (existence, clause, support), indicateurs agrégés |
| `src/vericlaim/router.py` | Table de routage (règle → décision, routage), règle de sécurité, état nommé |
| `src/vericlaim/review.py` | Humain dans la boucle : file de revue, décision du gestionnaire enregistrée dans la trace |
| `src/vericlaim/pipeline.py` | Orchestrateur, parallélisme des agents, état nommé de chaque décision, trace typée par dossier |
| `src/vericlaim/eval/` | Générateur de dossiers avec graine (`generator.py`), banc dev / test et erreurs par étape (`bench.py`), réglage sur dev (`tune.py`), figures (`plots.py`) |
| `app/` | Démonstration Streamlit : déclaration en ligne de l'assuré, vue dossier (avec cas dégradés), portail de revue, tableau de bord d'évaluation |
| `tasks.py` | Lanceur de tâches multiplateforme (`python tasks.py help`) ; le `Makefile` lui transmet ses cibles |

États d'erreur gérés : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`. Le pipeline va toujours jusqu'au bout et produit une trace (`results/traces/`).

Choix techniques : [docs/DECISIONS.md](docs/DECISIONS.md) · Journal : [docs/JOURNAL.md](docs/JOURNAL.md)

## Limites connues (à ce stade)

- Agent image : par défaut, un détecteur de base par couleur, conçu pour les illustrations synthétiques du défi ; sa confiance est une valeur fixe (0,75), pas une probabilité mesurée. Le modèle VehiDE (YOLO11n exporté en ONNX) s'active avec `VERICLAIM_IMAGE_BACKEND=onnx` ; ses résultats sur photos réelles et ses limites sont dans [docs/MODEL_CARD.md](docs/MODEL_CARD.md). Les chiffres du banc synthétique sont obtenus avec le détecteur de base.
- Modèle VehiDE entraîné et testé sur VehiDE seulement : ses scores ne sont pas mesurés sur d'autres parcs automobiles, d'autres conditions de prise de vue ni sur nos dessins SVG, où il dégrade les décisions ([D-20](docs/DECISIONS.md)). Il détecte des types de dommages, pas des pièces ni des montants.
- Labels des cas générés dérivés des règles du contrat et splits rendus avec nos propres gabarits : le banc mesure la logique de décision et la robustesse, pas la perception réelle. Le contrôle par des cas étiquetés à la main n'a été mené que sur 8 dossiers, avec un accord très faible entre nous (D-11).
- Cohérence de zone ([D-15](docs/DECISIONS.md)) : la vue d'une photo (avant, arrière, côté) n'est connue que si le dossier la déclare, dans le champ optionnel `view` d'une pièce jointe image (`{"type": "image", "path": ..., "view": "rear"}`), comme le ferait une application de déclaration qui guide la prise de vue. Elle n'est jamais déduite des pixels ni du nom du fichier. Sans vue déclarée, seule la zone du devis est comparée à la déclaration. Sur de vraies photos sans vue déclarée, il faudrait un modèle de segmentation des pièces du véhicule (le modèle VehiDE détecte des types de dommages, pas des pièces).
- Agent document : règles guidées par les libellés (français et anglais, montants européens et anglo-saxons, dates numériques et en toutes lettres) ; un libellé inconnu fait échouer l'extraction, et le dossier part en revue humaine. Sur le test final, les montants écrits en toutes lettres et les devis en anglais restent presque toujours illisibles : c'est la première cause d'erreur, toujours du côté sûr ([rapport, section 5.5](report/sections/05-protocole-evaluation.md)).
- Pas de LLM dans la boucle de décision (choix délibéré de traçabilité). Un LLM local peut, en option, reformuler les phrases de la décision : chaque reformulation repasse le validateur de citations, sinon la phrase du gabarit est conservée ([D-18](docs/DECISIONS.md)). Mesuré avec Ollama (llama3.2 3B) sur les 4 cas officiels : `results/explainer.json`.

## Équipe

**TwinNeurons** : **lamii21** (perception et risque : intake, agents formulaire, document et image, modèle VehiDE, signaux de fraude, banc d'évaluation) et **Saadblkk** (raisonnement et produit : recherche de clauses, cohérence, arbitre aveugle, validateur de citations, routage, lettres, démonstration, portail de revue, rapport). Répartition détaillée et façon de travailler : [docs/TEAM.md](docs/TEAM.md).

---

# Kit de départ fourni par les organisateurs

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.