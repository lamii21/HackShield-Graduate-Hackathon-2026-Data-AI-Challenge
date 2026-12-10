# Journal du hackathon (heure du Maroc)

## Mer. 9 déc. — démarrage
- Fork du dépôt, branche `BRANCH_TwinNeurons`.
- Lecture complète du kit : sujet VeriClaim, grille sur 100, 4 cas officiels, schéma EvidenceStore.
- Socle livré : schémas, intake (2 formats), agents formulaire / document / image (base), recherche de clauses BM25, signaux de fraude, auditeur de cohérence, arbitre aveugle + validateur de citations, orchestrateur avec traces, démo Streamlit, banc d'évaluation.
- Résultat : 4/4 cas officiels conformes, 5/5 perturbations gérées, 18 tests verts.
- Prochaines étapes : modèle VehiDE pour l'agent image, PDF réels pour l'agent document, générateur de jeux dev/test, recherche dense, métriques détaillées, rapport PDF.

## Mer. 9 déc., 07:10 — plan validé (lamii21)

**Sujet en une phrase** : transformer un dossier de sinistre auto (formulaire, devis, photos) en décision traçable (couvert / non couvert / revue), avec un score de risque de fraude explicable et un projet de lettre ; chaque affirmation cite une preuve vérifiable et les cas ambigus ou à risque vont à un humain.

**Évaluation visée** : grille sur 100 (fonctionnement 25, multimodal 20, fraude et décision 15, rigueur de l'évaluation 15, traçabilité 10, code et documentation 10, démo 5). Points clés pour la tranche haute : conflits entre modalités détectés, score de fraude mesuré avec faux positifs discutés, split de test séparé, perturbations, erreurs par étape, arbitre aveugle, sortie rejetée si une citation est invalide.

**Constats sur le socle** : poids et seuils de fraude trop proches des 4 cas visibles (CLM-SYN-003 à 0,65 pour un seuil « élevé » à 0,60) ; agent image limité à un détecteur de couleur ; pièces jointes réutilisées entre dossiers (001 et 003 partagent photo et devis) ; l'arbitre lit les identifiants de preuve par préfixe et analyse des chaînes de caractères ; le validateur de citations ne se déclenche que dans les tests.

**Approche retenue : A** (cœur déterministe à règles + perception mesurée).
- L'arbitre reste un moteur de règles aveugle : aucun modèle de langage ne décide.
- L'apprentissage automatique là où il se mesure : détecteur YOLO entraîné sur VehiDE, recherche hybride BM25 + dense, calibration du score de fraude.
- Un LLM local (Ollama) sert seulement à l'extraction de documents difficiles, derrière une validation de schéma, avec repli sur les règles.
- **C en objectif secondaire jeudi** (Saadblkk) : un LLM reformule l'explication, le validateur de citations rejette et fait régénérer. **B rejetée** (arbitre LLM : trop risqué, non déterministe, lent).

**Décisions** :
- Outils : PyMuPDF pour les SVG, les PDF de devis et le rapport PDF ; `requirements-vision.txt` optionnel (torch CUDA, ultralytics, kagglehub) ; fastembed + BM25 ; appels REST directs à Ollama. Condition : tests et démo fonctionnent hors ligne, sans Ollama et sans téléchargement de modèle (replis BM25 et gabarits).
- Dépendances épinglées ; `requires-python` fixé au vrai minimum, vérifié dans un environnement neuf.
- Images : suppression des balises `<text>`, `<title>` et `<desc>` des SVG avant rastérisation. Entraînement VehiDE local (RTX A2000 8 Go), limité dans le temps, mAP rapportée sur un split VehiDE réservé.
- Signal « image dupliquée » avec historique des dossiers trié par date, sans CLM-DEMO-001 (copie de démonstration de 001) : seul 003 est signalé.
- Poids de fraude documentés comme des a priori justifiés, réglés sur le split dev uniquement, chiffres finaux sur le split test. La route de 003 vient du statut « inconsistent », mais son étiquette « élevé » dépend du seuil 0,60.
- Jeu Kaggle de fraude (CC0) : composant optionnel mesuré, sans les colonnes Sex, Age et MaritalStatus (justifié dans la fiche modèle).
- Cas étiquetés à la main : chacun en écrit environ 8, l'autre les étiquette à l'aveugle, taux d'accord rapporté.

**Répartition** :
- lamii21 (perception et risque) : intake, agents formulaire / document (+ PDF) / image (+ VehiDE), agrégateur de fraude (+ modèle optionnel), générateur de cas, rapport qualité des données, fiche modèle.
- Saadblkk (raisonnement et produit) : orchestrateur, recherche de clauses, auditeur de cohérence, arbitre + validateur + routage, lettre, interface Streamlit (portail de revue, tableau de bord), `tasks.py` multiplateforme, `make report`, `docs/ARCHITECTURE.md`.
- Ensemble : `schemas.py`, banc d'évaluation (splits dev/test), cas étiquetés à la main, rapport, démo.
- lamii21 a monté le socle avant la répartition.

**Priorités** : migration du schéma → entraînement VehiDE en arrière-plan → banc d'évaluation (générateur, splits dev/test, cas manuels, erreurs par étape) → agent image YOLO → vrais PDF de devis → rapport qualité et fiche modèle.

**Bloquants** : heure limite exacte à confirmer avec les organisateurs (hypothèse : jeu. 10 déc., 23:59). Téléchargement VehiDE en cours.

**Meilleur résultat actuel** : 4/4 cas officiels, 5/5 perturbations, 18 tests verts (labels de développement visibles, pas encore de split de test).

## Mer. 9 déc., 08:10 — migration du schéma et banc d'évaluation (lamii21)

**Fait** :
- Migration vers les contrats de données structurés fusionnée dans la branche d'équipe (D-09) : décisions identiques avant et après sur les 4 cas officiels et les 5 perturbations.
- Banc d'évaluation (D-10) : générateur avec graine (12 scénarios, photos SVG/JPEG, devis TXT/PDF), labels déduits du contrat, dev 200 cas, test 300 cas dont 4 types de perturbations réservés au test, erreurs attribuées à la première étape fautive, réglage sur dev uniquement.

**Résultats** (`make eval`) : dev 100 %, test 89,3 %, perturbations réservées 55,2 %. 3 décisions automatiques fausses sur 119 en test, 0 citation invalide. `make tune` : aucune valeur de `config.py` à changer.

**Ce qui a échoué et pourquoi** :
- Premier passage dev : 6 erreurs attribuées à l'agent image. Cause : le générateur dessinait les dommages graves en 2 ou 3 marqueurs qui se chevauchaient, donc une surface visible plus petite que prévu. Corrigé dans le générateur (un marqueur à surface exacte), pas dans l'agent.
- Les labels n'appliquaient pas la règle de sécurité D-07 (pièce illisible, donc jamais de décision automatique) : ajoutée au générateur, avec un test.
- Test : l'agent document n'extrait rien des mises en page de devis inconnues (29 erreurs, toutes en revue humaine) ; deux montants gonflés d'un facteur 1,41 et 1,42 passent sous le seuil de 1,5 ; un véhicule rouge trompe le détecteur colorimétrique. Pas de correction à partir du test : un nouveau test sera tiré au gel du code.

**Prochaine étape** : entraînement VehiDE dès la fin du téléchargement, agent image YOLO (suppression du texte SVG avant rastérisation), cas étiquetés à la main.

**Bloquants** : téléchargement VehiDE ralenti (environ 0,1 Mo/s vers 07:50).

## Mer. 9 déc., 09:10 — image, figures, cas manuels, historique (lamii21)

**Fait** :
- Agent image : le texte SVG (`<title>`, `<desc>`, `<text>`) est supprimé avant rastérisation (D-08) ; métriques inchangées.
- Figures du banc dans `results/plots/` (erreurs par étape, scores, confusion du routage, perturbations, réglage dev).
- Kit d'étiquetage croisé à l'aveugle (D-11) et 8 premiers dossiers écrits à la main (`CLM-HL-L01` à `L08`).
- Signal « photo déjà fournie » à partir de l'historique daté (D-12) : seul CLM-SYN-003 est signalé, score 0,77, aucune fausse alerte sur les 500 cas générés.

**Ce qui a échoué et pourquoi** : la correspondance perceptuelle des photos (dHash) produisait des dizaines de fausses alertes, car nos images synthétiques partagent les mêmes gabarits ; remplacée par une correspondance exacte des pixels, mesures à l'appui (D-12).

**Constats des dossiers manuels** : sans signal de cohérence de zone, une photo de l'avant pour un choc arrière (`L06`) passe en décision automatique ; une déclaration tardive avec un écart de montant de 35 % (`L04`) aussi.

**Prochaine étape** : entraînement VehiDE dès que le téléchargement aboutit ; étiquetage à l'aveugle des dossiers `L01` à `L08` par Saadblkk.

**Bloquants** : téléchargement VehiDE arrêté à 1,17 Gio depuis 08:14.

## Mer. 9 déc., 11:00 — VehiDE sur Kaggle, backend ONNX (lamii21)

**Fait** :
- Carnet Kaggle d'entraînement et d'évaluation VehiDE (D-13), vérifié à sec sur un faux jeu au format VehiDE (orientation EXIF, noms de fichiers partagés entre dossiers, doublon train/test, image manquante).
- Backend image `onnx` : inférence avec onnxruntime et numpy, sans torch. Le détecteur de base reste la valeur par défaut.
- Script d'import des sorties Kaggle avec vérification SHA-256.

**Ce qui a échoué et pourquoi** : téléchargement local de VehiDE interrompu à 55 % après 1 h 48 (connexion d'environ 190 ko/s). Le plan passe à un entraînement sur Kaggle ; torch CUDA est retiré de `requirements-vision.txt`.

**Prochaine étape** : lancer le carnet sur Kaggle, importer les sorties, mesurer le modèle sur les échantillons de référence et sur nos images synthétiques.

**Bloquants** : aucun.

## Mer. 9 déc., 12:10 — agent document (lamii21)

**Fait** : agent document réécrit avec des règles guidées par les libellés (D-14), 18 tests unitaires sur des devis écrits pour l'occasion. Dev inchangé (100 %) ; test : 95,3 % de dossiers correctement décidés (contre 89,3 %), erreurs de l'agent document 29 → 11, aucune nouvelle décision automatique fausse.

**Ce qui a échoué et pourquoi** : les premières métadonnées d'extraction (devise, libellé) étaient des attributs de premier niveau, donc des valeurs de support pour le validateur de citations : « EUR » suffisait à valider une affirmation fausse sur le montant. Le test de traçabilité l'a détecté ; elles sont maintenant dans un dictionnaire imbriqué, ignoré par le validateur.

**Prochaine étape** : importer les sorties Kaggle dès la fin de l'entraînement, commit du modèle ONNX avec sa fiche.

**Bloquants** : aucun.

## Mer. 9 déc., 13:20 — cohérence de zone (lamii21)

**Fait** : signal mineur `zone_mismatch` (D-15) à partir d'un champ optionnel `view` des photos et de la zone du devis ; aucun déclenchement sur les 500 dossiers générés honnêtes, revue humaine sur la plupart des variantes construites sur dev.

**Ce qui a échoué et pourquoi** : aucune source fiable pour la zone d'une photo (ni l'agent image, ni le modèle VehiDE, et le nom de fichier est exclu) : la vue devient une donnée déclarée, documentée comme telle. L'agent formulaire lisait « pare-chocs arrière » comme « avant » ; corrigé.

**Prochaine étape** : importer les sorties Kaggle (modèle ONNX, fiche du modèle).

**Bloquants** : le signal ne passe par l'auditeur de cohérence qu'avec une ligne dans `consistency.py` (Saadblkk).

## Mer. 9 déc., 13:45 — qualité des données (lamii21)

**Fait** : `results/data_quality.md` généré par `python -m vericlaim.eval.data_quality` (aussi lancé par `make eval`) : jeu officiel, splits dev et test, fuites entre dev et test, partie VehiDE lue dans `vehide_dataset.json` après l'import.

**Constats** : aucun identifiant ni aucune police commune entre dev et test, aucun cas identique ; les fichiers identiques entre dossiers ou entre splits sont tous des pièces sans information propre au dossier (photo sans dommage ou inutilisable, devis illisible). Les descriptions viennent de gabarits communs : la plupart des descriptions du test existent mot pour mot en dev, une limite de réalisme et non une fuite de labels.

**Ce qui a échoué et pourquoi** : deux explications écrites trop vite (fichiers identiques, dossiers sans pièce jointe) ne correspondaient pas aux données ; elles sont maintenant calculées par le script à partir des labels.

**Bloquants** : aucun.

## Mer. 9 déc., 14:00 — fiche modèle (lamii21)

**Fait** : `docs/MODEL_CARD.md` (détecteur de dommages et score de fraude : usage prévu et exclu, données, métriques, modes d'échec, équité, limites dont la vue déclarée de D-15). Écrite comme un gabarit (`docs/templates/`) rendu par `make docs` (aussi lancé par `make eval`) : chaque chiffre est lu dans `results/` ou `config.py`, une valeur absente fait échouer le rendu, sauf les valeurs VehiDE marquées « à compléter » jusqu'à l'import Kaggle. Le même moteur rendra les sections du rapport.

**Ce qui a échoué et pourquoi** : en rédigeant la fiche, un écart est apparu : l'entraînement redresse les images selon leur balise EXIF, l'inférence ne le faisait pas. `load_rgb` applique maintenant l'orientation ; métriques du banc inchangées (images générées sans balise).

**Prochaine étape** : analyse d'erreurs (`results/error_examples.md`).

## Mer. 9 déc., 14:25 — raisonnement et produit (Saadblkk)

**Fait** :
- `tasks.py` : lanceur de tâches multiplateforme (`python tasks.py help`), utilisable sous Windows sans `make` ; le `Makefile` lui transmet ses cibles.
- Recherche de clauses hybride BM25 + dense (fastembed bge-small) en option, BM25 par défaut, repli automatique (D-17). Sur 15 requêtes paraphrasées : hit@1 0,267 (BM25), 0,400 (hybride), 0,600 (dense seul).
- `citations.py` (validateur à 3 niveaux, extrait de l'arbitre ; le niveau 3 rejette désormais une preuve sans valeur) et `router.py` (table règle → décision et routage, règle de sécurité). Métriques dev / test inchangées.
- Démonstration : cas dégradés, portail de revue (la décision du gestionnaire est ajoutée à la trace), tableau de bord d'évaluation ; tests de fumée Streamlit sur chaque page.
- `docs/ARCHITECTURE.md` (architecture réellement implémentée) et `python tasks.py report` → `report/report.pdf`, généré depuis `results/`.

**Ce qui a échoué et pourquoi** : le premier test du portail utilisait `switch_page`, qui ne change pas de page quand les pages sont des fonctions : le test passait sans rien vérifier. Chaque page est maintenant testée directement.

**Prochaine étape** : étiquetage à l'aveugle des cas L01 à L08, puis mes propres cas S01 et suivants ; règle de cohérence de zone une fois l'interface de l'agent image convenue.

**Bloquants** : aucun.

## Mer. 9 déc., 14:45 — intégration avec la cohérence de zone, documents de démo (Saadblkk)

**Fait** :
- Fusion de la branche d'équipe (cohérence de zone de lamii21) ; nos deux décisions portaient le numéro D-15 : la sienne le garde, les miennes deviennent D-17 (recherche de clauses) et D-18 (reformulation par LLM local), lamii21 ayant ensuite pris D-16 pour le gel du split test.
- `zone_mismatch` ajouté aux contradictions mineures de l'auditeur de cohérence, comme proposé dans D-15.
- Option C : reformulation des phrases par un LLM local (Ollama), bornée par le validateur de citations, désactivée par défaut (D-18).
- `docs/DEMO.md` (script en 7 minutes), `docs/TEAM.md`, sections Démonstration et Équipe du README ; architecture et limites du rapport mises à jour pour la cohérence de zone.

**Ce qui a échoué et pourquoi** : ajouter `zone_mismatch` à l'auditeur a fait chuter les variantes « déclaration ailleurs » de lamii21 de 152 à 130 routages attendus. Cause : la phrase de revue fraude de l'arbitre citait la preuve « zone du devis » sans en énoncer la valeur, donc le validateur (niveau 3) la rejetait et le dossier tombait en repli de revue humaine. La phrase énonce maintenant la valeur de chaque preuve citée qu'elle ne mentionnait pas ; toutes les métriques dev / test et la mesure de zone sont revenues identiques. Un test de non-régression couvre ce cas.

**Prochaine étape** : étiquetage à l'aveugle L01 à L08, mes cas S01 et suivants, captures d'écran de la démo, mesure de l'option C si Ollama est installé.

**Bloquants** : aucun.

## Mer. 9 déc., 14:20 — analyse d'erreurs (lamii21)

**Fait** : `results/error_examples.md` généré par `make errors` (aussi lancé par `make eval`) à partir de `results/eval/test-cases.json` : décisions correctes (exemples), décisions automatiques fausses, faux positifs et faux négatifs de la revue fraude, échecs sûrs envoyés à une personne. Chaque exemple est rejoué dans le pipeline ; sa trace est enregistrée dans `results/traces/<claim_id>.json` avec son `run_id`, et le rejeu doit redonner la même décision (testé).

**Règle** : ce fichier décrit les erreurs, il ne sert jamais à changer une règle ou un seuil (réglage sur dev uniquement). Il sera régénéré sur le nouveau split test au gel du code.

**Bloquants** : aucun.

## Mer. 9 déc., 14:40 — préparation du gel (lamii21)

**Fait** : `make freeze SEED=<n>` (D-16) tire le split test final une seule fois, après jeudi 14:00, sur du code commité, avec deux emplacements pour les perturbations de devis réservées de Saadblkk (`freeze_slots.py`). Garde-fous testés sans jamais générer le split final. Splits dev et test inchangés (empreintes identiques).

**Bloquants** : les deux perturbations de devis (Saadblkk), nécessaires avant le tirage.

## Mer. 9 déc., 15:10 — sections du rapport (lamii21)

**Fait** : sept sections en français dans `report/templates/`, rendues dans `report/sections/` par `make docs` (aussi lancé par `make eval`) : données et sources (licences), modèles et algorithmes, résultats image, performance fraude, protocole d'évaluation, temps et coût, limites et améliorations. Aucun chiffre saisi à la main : valeurs lues dans `results/` et `config.py` ; valeurs VehiDE et du split final marquées « à compléter » jusqu'à l'import Kaggle et au gel.

**Ce qui a échoué et pourquoi** : la relecture a corrigé des affirmations inexactes du brouillon (le routage en revue fraude vient aussi d'un risque élevé, règle R5 ; la cause d'un `extraction_failed`) et retiré une phrase qui aurait affirmé « valeurs recommandées identiques aux valeurs actuelles » sans la calculer.

**Bloquants** : intégration des sections dans `make report` (Saadblkk).

## Mer. 9 déc., 15:12 — intégration des sections du rapport (Saadblkk)

**Fait** : fusion de `Saadblkk/reasoning-product` dans `BRANCH_TwinNeurons`. Bloquant de lamii21 levé : `python tasks.py report` intègre les sept sections rendues dans `report/sections/` (données, modèles, image, fraude, protocole, temps et coût, limites) à la place de mes versions de ces thèmes, et les complète côté raisonnement (modèles et limites du raisonnement, durée par étape) ; numérotation recalculée pour tout le document ; si une section manque, le rapport reprend la version intégrée. Cibles `errors` et `freeze` de lamii21 reprises dans `tasks.py` (`python tasks.py freeze --seed <n>`). Le portail de revue n'affiche que les dossiers de démonstration : les traces d'erreurs du split test (`results/traces/CLM-GEN-TEST-*`) restent hors de la démo. Décisions renumérotées : D-17 (recherche de clauses), D-18 (reformulation par LLM local).

**Prochaine étape** : étiquetage à l'aveugle L01 à L08, mes cas S01 et suivants, captures d'écran de la démo.

**Bloquants** : aucun.

## Mer. 9 déc., 15:40 — carnet Kaggle robuste (lamii21)

**Ce qui a échoué et pourquoi** : la première exécution Kaggle s'est arrêtée au bout de 25 min. Le contrôle EXIF, une lecture séquentielle de chaque image, a pris 18,5 min et n'a trouvé aucune image tournée ; puis une seule image VehiDE tronquée (`OSError: image file is truncated`) a fait tomber toute la conversion parallèle.

**Fait** :
- chaque image est lue une seule fois, dans la passe parallèle (décodage, orientation, réduction, étiquettes) ;
- une image illisible est ignorée et listée avec la raison dans `dataset_report.json` et dans `results/data_quality.md` ; `LOAD_TRUNCATED_IMAGES` n'est pas activé, et au-delà de 2 % d'images ignorées l'exécution s'arrête (bug, pas fichier abîmé) ;
- l'essai rapide convertit environ 200 images, entraîne une époque, évalue sur le test et exporte en ONNX **avant** la conversion complète ;
- une ligne de progression tous les 1000 fichiers.

Même règle dans le convertisseur local (`vision/vehide.py`). Vérifié par une exécution à blanc sur un faux VehiDE contenant un JPEG tronqué volontairement, et par des tests.

**Bloquants** : relancer le carnet sur Kaggle.

## Mer. 9 déc., 16:10 — perturbations de devis réservées, PDF allégé, lecture de la recherche de clauses (Saadblkk)

**Fait** :
- les deux mises en page de devis réservées au gel (D-16) sont écrites dans `src/vericlaim/eval/freeze_slots.py` : `estimate_ht_table_signed_date` (devis de garage en tableau hors taxes, TVA 20 %, total TTC ; date du devis seulement dans la ligne « Fait à ..., le 5 janvier 2026 », à côté d'une date de première mise en circulation) et `estimate_letter_amount_in_words` (lettre de chiffrage d'un expert, montant en toutes lettres puis en chiffres, date en toutes lettres avec le jour de la semaine). Elles copient des usages réels de devis français. Pour rester aveugle, je n'ai lu que le docstring de l'agent document, jamais son code, et je n'ai fait tourner ni le pipeline ni l'agent sur ces formats : leur effet ne sera connu qu'à l'évaluation du split final. Seuls les tests de `tests/test_freeze.py` (contrat des emplacements, pas extraction) ont été lancés ;
- `report/report.pdf` passe de 10 Mo à environ 0,35 Mo : seules les glyphes utilisées des polices sont embarquées (`subset_fonts`), même contenu, 19 pages ;
- D-17 et les limites du rapport expliquent pourquoi l'hybride fait moins bien que le dense seul sur les questions libres : BM25 tire la plupart de ses erreurs vers la clause C-05, et la normalisation par le maximum lui donne tout son poids. Ce n'est pas une question de langue (contrat, requêtes et modèle en anglais). Aucun réglage sur les 15 requêtes ; les décisions utilisent des requêtes fixes par thème.

**Prochaine étape** : gel jeudi 14:00 (`python tasks.py freeze --seed <n>`), étiquetage à l'aveugle L01 à L08.

## Mer. 9 déc., 16:10 — dépendances épinglées (lamii21)

**Fait** : toutes les dépendances de `requirements.txt` sont épinglées (dont matplotlib et onnxruntime, utilisé directement par le backend image ONNX et qui n'arrivait jusqu'ici qu'à travers PyMuPDF) ; `requires-python = ">=3.12"`, minimum réel imposé par numpy 2.5 et contourpy ; version de Python indiquée dans le démarrage rapide ; `.env.example` liste les trois backends image. Vérifié dans un environnement virtuel neuf (Python 3.13, installation depuis le cache de pip) : 204 tests passent.

**Bloquants** : aucun.

## Mer. 9 déc., 17:00 — métriques manquantes et score de fraude (lamii21)

**Fait** :
- `metrics.json` contient maintenant l'exact match par champ extrait (formulaire, devis, image), les taux de citations existantes et qui soutiennent la conclusion, les tentatives rejetées, les régénérations, les erreurs de schéma et la latence moyenne par étape (attendus de RESULTS_EXPECTATIONS) ;
- D-19 : une contradiction matérielle porte le score au moins au seuil « élevé », de sorte que le risque affiché concorde avec la revue fraude ; aucun routage ne change.

**Bloquants** : aucun.

## Mer. 9 déc., 17:20 — carnet VehiDE aussi sur Colab (lamii21)

**Contexte** : l'exécution Kaggle attend un GPU depuis plus de 15 min.

**Fait** : le même carnet détecte son environnement. Sur Colab, il télécharge VehiDE (version 1) avec `kagglehub` dans `/content` (identifiants Kaggle éventuels lus dans les secrets de Colab, jamais écrits dans le carnet), écrit ses sorties dans `/content/vehide_outputs` et les archive en `/content/vehide_outputs.zip`, lisible directement par `scripts/import_kaggle_outputs.py`. Conversion, essai rapide, entraînement de 2 h, évaluation sur le test réservé et export ONNX sont identiques ; le chemin Kaggle ne change pas (exécution à blanc et tests).

**Bloquants** : aucun.

## Mer. 9 déc., 18:30 — gel avancé à ce soir 21:00 (lamii21)

**Décision** : le gel du code passe de jeudi 14:00 à mercredi 21:00 (heure marocaine), parce qu'un membre de l'équipe a un examen jeudi. Garde-fou de `make freeze` et D-16 mis à jour ; les règles du gel ne changent pas.

**Prochaine étape** : fin des corrections de documentation, intégration continue, import du modèle VehiDE, puis tirage du split final à 21:00.

## Mer. 9 déc., 18:50 — documentation, verrouillage et intégration continue (lamii21)

**Fait** :
- limites du README à jour (modèle VehiDE activable, confiance fixe du détecteur de base, explications mesurées avec Ollama), option Colab documentée, D-15 mis à jour (`zone_mismatch` est maintenant une incohérence mineure de l'auditeur) ;
- Python 3.12 ou 3.13 ; `requirements-lock.txt` verrouille toutes les dépendances, indirectes comprises ;
- intégration continue GitHub Actions (`.github/workflows/ci.yml`) : lint, tests et cas officiels sous Linux et Windows, Python 3.12 et 3.13.

**Bloquants** : aucun.

## Mer. 9 déc., 19:15 — cas étiquetés à la main : accord mesuré (lamii21)

**Fait** :
- intégration continue : les 4 combinaisons (Linux et Windows, Python 3.12 et 3.13) passent ;
- labels d'auteur L01 à L08 écrits par lamii21 : empreinte versionnée (9994419), puis fichier publié (3a8697d), conforme à l'empreinte ; la feuille à l'aveugle de Saadblkk était déjà versionnée (8146d6f) ;
- `handlabel agree` ajoute le recouvrement des citations (Jaccard), la comparaison du pipeline à chaque annotateur et la liste des décisions automatiques rejetées par tous ; `--no-final-draft` ne crée pas de brouillon d'arbitrage ;
- résultats rapportés tels quels (D-11, rapport 5.4, README) : accord entre nous très faible (décision 12,5 %, κ −0,12) ; pipeline d'accord avec Saadblkk sur 75 % des décisions ; `CLM-HL-L06` décidé automatiquement à tort selon nous deux. Aucune règle modifiée.

**Bloquants** : aucun. En attente du zip Colab.

## Mer. 9 déc., 19:25 — finitions avant le gel (lamii21)

**Fait** :
- carnet VehiDE : Colab détecté en premier (`COLAB_RELEASE_TAG` ou `google.colab`), Kaggle par `KAGGLE_KERNEL_RUN_TYPE` ; test des deux environnements ;
- `vericlaim.eval.bootstrap` : intervalles de confiance à 95 % par bootstrap sur les dossiers (2 000 tirages, graine fixe, métriques recalculées par le banc), borne de la règle de trois quand une précision n'a aucune erreur. Test de développement : 95,3 % correctement décidés, IC 93,0 % à 97,7 % ; à relancer sur le split final après le gel ;
- `vericlaim.eval.real_photos` : les 20 images VehiDE de référence passent dans tout le pipeline, à la place de la photo du cas 001 ; à lancer après l'import du modèle ;
- README : badge d'intégration continue, encadré « Résultats en 30 secondes » regénéré depuis `results/` (split final dès le gel), emplacements des captures d'écran, réglages Streamlit Community Cloud ;
- rapport : section 5.6 (incertitude), règle de trois pour les faux positifs (4.3), formulation du split de développement « vu pendant le développement ».

**Bloquants** : aucun. En attente du zip Colab ; gel à 21:00.

## Mer. 9 déc., 19:50 — validateur durci, diapositives (Saadblkk)

**Fait** :
- validateur de citations : le niveau 2 n'accepte que les clauses retrouvées pour le dossier (celles que l'arbitre a reçues), le niveau 3 exige la valeur précise de la preuve comme mot entier (montant, dates, garanties ; plus les métadonnées comme le numéro de police ou la référence du devis). Sur les 200 dossiers dev, aucune décision ni aucun routage ne change. Révision notée dans D-03 et `docs/ARCHITECTURE.md`, avec la note sur la nouvelle tentative : pour l'arbitre déterministe, elle ne corrige rien, le repli R0 est son filet ; elle sert aux générateurs non déterministes (LLM, D-18) ;
- test de l'arbitre aveugle : bloque aussi `Path.read_bytes`, `Path.open`, `pymupdf.open` et `PIL.Image.open`, et vérifie que le blocage mord avant de lancer l'arbitre ;
- `python tasks.py slides` : 8 diapositives 16:9 (`report/slides.pdf`, non versionné), chiffres lus dans `results/` ; la diapositive de résultats prend le split final dès que `results/metrics-final.json` existe.

**Prochaine étape** : gel à 21:00, puis `python tasks.py report slides` pour intégrer les chiffres du split final.

**Bloquants** : aucun.

## Mer. 9 déc., 23:00 — import VehiDE, gel du code, résultats finaux (lamii21)

**Fait** :
- import du zip Colab par `scripts/import_kaggle_outputs.py` : empreinte SHA-256 du modèle vérifiée, `models/vehide-yolo.onnx` versionné une seule fois (6e2eea3, 10,7 Mo, AGPL-3.0) ; échantillons VehiDE et `.pt` restent locaux. Test réservé VehiDE : mAP50 0,438, mAP50-95 0,274, conforme à la sortie du carnet ;
- les deux tests ignorés jusque-là passent (parité ONNX / ultralytics, démonstration sur photos réelles) ; correction : noms des classes lus dans le bloc `onnx` des métriques ;
- `vericlaim.eval.onnx_backend` : le modèle VehiDE change le cas officiel 001 (dommage du dessin non vu, revue humaine) et fait passer le dev de 100 % à 67 % de dossiers correctement décidés ; il voit le dommage sur 18 des 20 photos réelles contre 6 pour le détecteur de base ; 22,8 ms par passe avant sur notre machine. D-20 : détecteur par défaut conservé, aussi sur Streamlit Cloud ; les cas « photo réelle » de la démo passent seuls par le modèle VehiDE ;
- validateur : une valeur vide ou blanche ne soutient plus une phrase au niveau 3 (0 décision changée sur 200 en dev) ;
- gel du code : `python tasks.py freeze --seed 20261209` lancé une fois, sur le commit 7e84fc7. Test final : 93,3 % correctement décidés (IC 95 % : 90,3 % à 96,0 %), 72,2 % sur les perturbations réservées ; revue fraude précision 1,00, rappel 0,90 ; 1 décision automatique fausse (montant gonflé sous le seuil, mécanisme déjà connu) ; les devis au montant en toutes lettres (perturbation nouvelle) ne sont presque jamais lus, échec sûr en revue humaine. Dev, test vu et cas officiels inchangés après régénération ;
- rapport (sections 3 à 7), fiche modèle et README lisent le split final ; heure du gel tirée de `git log` ; rapport et diapositives regénérés et versionnés ; README : questions de soutenance et checklist de rendu.

**Après le gel** : aucune règle, aucun seuil ni aucun code mesuré par le banc n'a changé. Les modifications suivantes ne touchent que la documentation, le rendu et les diapositives.

**Bloquants** : aucun.

## Jeu. 10 déc., 18:30 — déclaration en ligne, thème de la démo (Saadblkk)

**Fait** :
- page **Déclarer un sinistre** (espace assuré) : contrat, circonstances, montant, devis et photos, certification ; contrôles du formulaire (date future, description trop courte, formats, 10 Mo par fichier, 6 photos) ; fichiers enregistrés sous des noms choisis par le serveur, dans un dossier temporaire. Le dossier passe dans le pipeline sans modification ; l'assuré lit « pris en charge », « non pris en charge » ou « en cours d'examen », jamais « fraude ». Le dossier rejoint la page Dossier et le portail de revue ;
- thème de l'application : bandeau, logo, navigation en deux espaces (assuré, assureur), cartes ; `.streamlit/config.toml` ;
- la barre latérale et la page Évaluation affichent le test final (référence) à côté des splits dev et test ;
- 18 tests (`tests/test_submission.py`) : contrôles, noms de fichiers sûrs, déclaration en ligne du cas 001 (même décision : couvert, automatique, 1550 EUR), panne mécanique, dossier sans pièce, message identique en revue humaine et en revue fraude, page du formulaire, dossier visible côté assureur.

**Code mesuré par le banc** : inchangé (`src/vericlaim/` n'est pas modifié). La page ne fait qu'appeler `pipeline.process`.

**Observé, non corrigé (gel)** : un dossier qui cumule un devis antérieur au sinistre et une photo déjà fournie pour un autre dossier (cas 001 re-déclaré à une autre date) part en revue humaine par le repli R0 au lieu de la revue fraude : la phrase de revue fraude cite la preuve « photo déjà fournie » sans reprendre sa valeur précise, et le validateur de niveau 3 la rejette deux fois. L'échec est sûr (aucune décision automatique, l'assuré lit le même message), mais l'étiquette « fraude » est perdue pour le gestionnaire. Sur le test final, aucune sortie n'a été rejetée (`rejected_attempts` = 0) : la combinaison n'y apparaît pas.

**Bloquants** : aucun.


## Jeu. 10 déc., 19:30 — mise en page du rapport, slides retirées

**Fait** :
- rapport PDF : page de garde (chiffres clés du test final lus dans `results/metrics-final.json`, équipe, dépôt, branche, démo en ligne), sommaire avec signets PDF, en-tête et pied de page numérotés, titres et tableaux aux couleurs de la démo, figures numérotées ; l'accord entre annotateurs est présenté en tableau au lieu du JSON brut ;
- noms complets lus dans `report/team.local.json` (non versionné), comme les e-mails ;
- diapositives retirées (`report/slides.pdf`, `vericlaim.slides`, tâche `slides`) : elles ne font pas partie des livrables demandés ;
- test ajouté : page de garde sans e-mail sans fichier local, sommaire et signets qui pointent vers le corps.

**Contenu du rapport** : texte et chiffres inchangés (comparaison mot à mot avec la version précédente) ; seuls la date, le commit et le nombre de tests sont régénérés.

**Bloquants** : aucun.

## Jeu. 10 déc., 21:45 — pannes simulées sur le test final gelé

**Fait** : `python -m vericlaim.eval.faults` (`python tasks.py faults`) rejoue les 300 dossiers du test final avec le code gelé, en coupant un agent à la fois (formulaire, devis, photos) : la fonction de l'agent est remplacée par une fonction qui lève une exception, que le pipeline transforme en `extraction_failed`. Aucune règle, aucun seuil, aucun agent n'est modifié.

**Résultat** (`results/faults-final.md`) : la ligne sans panne reproduit le test final dossier par dossier (300 décisions et routages identiques) ; avec un agent en panne, 0 décision automatique et 0 paiement automatique à tort, tous les dossiers partent en revue. Ajouté au rapport (section des résultats) et au README.

**Pourquoi** : la règle « jamais de décision automatique après une erreur » était testée sur des cas unitaires, pas mesurée à l'échelle du test final.

**Bloquants** : aucun.

## Jeu. 10 déc., 22:15 — tests d'attaque sur les cas officiels

**Fait** : `python -m vericlaim.eval.attacks` (`python tasks.py attacks`) passe 31 dossiers piégés, dérivés des 4 cas officiels, dans le pipeline gelé : texte injecté dans la description, dans le devis ou en faux champs de décision ; montants négatif, énorme, en texte, nul ou incohérent ; dates futures, impossibles, avant contrat ou absentes ; sinistres hors périmètre ; pièces jointes absentes, système, réutilisées ou vides ; dossiers mal formés. Contrôle : le dossier légitime CLM-SYN-001 reste payé.

**Résultat** (`results/attacks.md`) : 28 / 31 contrôles réussis. Trois défauts, rapportés et non corrigés (gel du code) :
- un montant déclaré négatif est accepté ; le paiement vient du devis (1550 EUR), donc le montant payé est juste, mais la validation manque ;
- un bloc `incident` qui n'est pas un objet fait planter `intake.normalise` au lieu d'un rejet `invalid_input` (aucune décision, donc rien de payé) ;
- une instruction injectée dans la description de CLM-SYN-003 le fait passer de la revue fraude à la revue humaine, par le repli du validateur de citations (côté sûr, mauvaise file ; même mécanisme que le cas de 17:30).

**Bloquants** : aucun.
