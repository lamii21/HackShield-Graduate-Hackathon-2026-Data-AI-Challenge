# Journal des décisions techniques

Format : Contexte → Options → Décision → Pourquoi → Preuve → Auteur. D-01 à D-08 : lamii21 (socle, avant la répartition des rôles).

## D-01 · Coordinateur déterministe
- **Contexte** : ARCHITECTURE.md exige que le coordinateur soit du code.
- **Options** : agent LLM orchestrateur ; graphe statique en Python.
- **Décision** : graphe statique (`pipeline.py`), agents spécialisés exécutés en parallèle (threads).
- **Pourquoi** : reproductible, testable, chaque panne devient un état nommé.
- **Preuve** : `tests/test_perturbations.py`, traces dans `results/traces/`.

## D-02 · Arbitre déterministe par règles, aveugle aux pièces brutes
- **Contexte** : décision à fort enjeu, traçabilité notée sur 10 points.
- **Options** : LLM avec sortie structurée ; moteur de règles sur l'EvidenceStore.
- **Décision** : moteur de règles ordonnées ; la signature de l'arbitre, `decide(store, clauses)`, n'accepte que l'EvidenceStore et les clauses récupérées pour ce dossier (voir D-09).
- **Pourquoi** : aucune hallucination possible dans la décision ; un LLM pourra rédiger l'explication, sous contrôle du validateur.
- **Preuve** : `test_blind_arbiter_decides_without_raw_files` (fichiers de `data/` rendus illisibles), `test_arbiter_signature_is_blind` (types de la signature), `test_trace_shows_arbiter_read_no_raw_file` (entrées de l'arbitre dans la trace).

Ordre de priorité : police absente → exclusion / garantie absente (C-02) → hors période (C-01) → pièce manquante (C-03, risque « unknown ») → contradictions matérielles ou risque élevé (C-01 + C-04, revue fraude) → ambiguïté, risque moyen ou confiance faible (revue humaine) → couvert (C-01 + C-05).

## D-03 · Validateur de citations à 3 niveaux
- N1 : l'`evidence_id` existe dans l'EvidenceStore. N2 : la clause existe dans le contrat. N3 : la preuve soutient la phrase (une de ses valeurs apparaît dans le texte).
- Sortie invalide → rejet journalisé → nouvelle tentative → repli en revue humaine (`citation_invalid`).
- **Révision (Saadblkk, 9 déc.)** : N2 exige aussi que la clause fasse partie des clauses retrouvées pour le dossier (l'arbitre ne voit qu'elles) ; N3 exige la valeur précise de la preuve (`PRECISE_KEYS` : montant, dates, garanties..., pas les métadonnées) comme mot entier (« 1850 » ne valide plus « 18500 »). Sur les 200 dossiers dev, aucune décision ni aucun routage ne change. La nouvelle tentative ne sert qu'aux générateurs non déterministes (LLM, D-18) : `decide` relancé sur les mêmes entrées redonne la même sortie, le repli R0 est son filet. **Preuve** : `test_level_3_requires_the_precise_value_as_a_whole_token`, `test_level_2_rejects_a_contract_clause_that_was_not_retrieved`, `test_arbiter_rejects_a_clause_it_was_not_given`.
- **Preuve** : `test_invented_citation_is_rejected`, `test_unsupported_citation_is_rejected`.

## D-04 · Recherche de clauses par section + BM25
- Le contrat est découpé par clause (le sens vit au niveau de la clause). Les clauses sont trouvées par requête, pas codées en dur : une requête par thème de décision (`contract.QUERIES`), exécutée avant l'arbitre, plus une requête libre construite à partir du sinistre déclaré.
- Évolution prévue : recherche dense (bge) + réordonnanceur, même interface.
- **Preuve** : `test_clauses_are_found_by_retrieval`.

## D-05 · Score de fraude noisy-OR
- `score = 1 - Π(1 - w_i)` : borné, monotone, contribution de chaque signal lisible. Seuils : < 0.30 faible, 0.30–0.60 moyen, ≥ 0.60 élevé (à régler sur le split dev uniquement).
- Un score n'est jamais présenté comme une preuve (C-04) ; la lettre au client ne mentionne pas la fraude.

## D-06 · Un devis sans rapport avec le sinistre n'alimente pas les signaux de fraude
- **Contexte** : CLM-SYN-004 (panne mécanique) joint un devis de carrosserie daté avant l'incident.
- **Décision** : l'incohérence type/document est signalée par l'auditeur (statut « ambiguous »), mais le devis n'est pas utilisé pour les comparaisons montant/date.
- **Pourquoi** : la pièce n'est pas une preuve du sinistre déclaré ; l'exclusion C-02 décide.

## D-07 · Aucune décision automatique si une étape a échoué
- Si un agent ou l'intake signale une erreur, le routage automatique devient une revue humaine (la décision est gardée comme proposition).

## D-08 · Images SVG : le texte `<title>`, `<desc>` et `<text>` n'est jamais une entrée du modèle
- Les éléments `<title>`, `<desc>` et `<text>` (avec leurs `<tspan>`) sont supprimés du SVG **avant** la rastérisation (`image_agent.strip_svg_text`), puis l'image est analysée comme des pixels (PyMuPDF). Ni les mots ni les pixels de la légende affichée n'atteignent le détecteur. Ce texte sert uniquement de vérité terrain pour évaluer l'agent image.
- **Preuve** : `test_red_caption_is_not_seen_as_damage` (une légende rouge seule est détectée comme dommage sans la suppression, plus après) ; un SVG mal formé donne l'état `low_quality`, sans plantage. Décisions et métriques du banc inchangées.

## D-09 · Migration vers des contrats de données structurés
- **Contexte** : l'arbitre retrouvait les preuves par préfixe d'identifiant (`ev-doc…`, `ev-img-…`), extrayait les identifiants des incohérences par expression régulière et interrogeait lui-même le moteur de recherche de clauses ; les traces étaient des dictionnaires libres.
- **Options** : garder ce couplage par chaînes de caractères ; structurer les échanges dans `schemas.py`.
- **Décision** :
  - chaque preuve porte `attributes["field"]` et les composants la retrouvent avec `EvidenceStore.find/first` ; les identifiants suivent le style officiel (`ev-pdf-repair-estimate-amount`, `ev-image-damage-left-side`) ;
  - les blocs `fraud` et `consistency` gardent leurs champs officiels et ajoutent une liste `details` structurée (signal, poids, contribution, caractère matériel, preuves) ; le schéma JSON officiel l'autorise et le test de conformité passe ;
  - la recherche de clauses a lieu avant l'arbitre, qui reçoit des `RetrievedClause` ;
  - chaque décision indique la règle appliquée (`rule`, R1 à R7), un état nommé (`state`) et un rapport de citations ; une sortie mal formée de l'arbitre compte comme une tentative rejetée, puis repli en revue humaine ;
  - la trace (`ClaimTrace`) est typée : entrées, sorties, durée, tentatives et erreurs de chaque étape, configuration utilisée.
- **Pourquoi** : supprimer les couplages fragiles, rendre la cécité de l'arbitre vérifiable dans le code et dans la trace, et obtenir les métriques par étape à partir de données structurées.
- **Preuve** : décisions, routages, scores, niveaux de risque, montants et citations requises identiques avant et après migration sur les 4 cas officiels et les 5 perturbations ; `tests/test_contracts.py` (39 tests au total).
- **Constat** : les contributions « leave-one-out » montrent que l'étiquette « élevé » de CLM-SYN-003 (score 0,65) dépend du signal `severity_mismatch`, donc de l'agent image : sans lui, le score tombe à 0,59 (« moyen »). La route en revue fraude ne change pas, car elle vient du statut « inconsistent ». À surveiller quand l'agent image YOLO remplacera le détecteur de base. Mise à jour : levée par le signal d'historique (D-12).
- **Auteur** : lamii21.

## D-10 · Banc d'évaluation : générateur avec graine, labels issus du contrat, splits dev / test
- **Contexte** : les 4 cas officiels ont des labels visibles ; régler et mesurer sur eux seuls ne prouve rien.
- **Décision** :
  - `src/vericlaim/eval/generator.py` tire un scénario latent (ce qui s'est réellement passé), produit les pièces qu'un assuré enverrait (formulaire, police, photos SVG ou JPEG, devis TXT ou PDF) et en déduit le label **à partir du scénario et des règles du contrat**, recopiées dans le générateur indépendamment de `config.py`. Le générateur n'importe ni le pipeline, ni l'arbitre, ni le module de fraude (`test_generator_does_not_import_the_pipeline`). Le pipeline ne lit jamais `labels.json` (`test_pipeline_runs_without_labels`).
  - 12 scénarios (couvert, signaux faibles bénins, devis manquant, photo manquante, exclusion mécanique, garantie absente, hors période, devis antidaté, montant gonflé, combinaison, aucun dommage visible, gravité incohérente) et deux familles de perturbations : 4 types vus en dev (devis illisible, photos vides, fichier listé absent, date mal formée) et 4 types **réservés au test** (mise en page de devis différente, devis en anglais, photo JPEG bruitée, véhicule rouge).
  - `dev` (200 cas, graine 42) sert au réglage et à l'analyse d'erreurs ; `test` (300 cas, graine 1042) donne les chiffres finaux et n'est jamais utilisé pour régler.
  - Chaque étape est comparée à la vérité terrain champ par champ (formulaire, devis, photos, signaux, clauses récupérées) ; un dossier mal décidé est attribué à la **première étape fautive**.
  - Règle de label pour un dossier incomplet (pièce listée absente, illisible ou inutilisable) : jamais de décision automatique (D-07), la décision reste une proposition.
  - Le détecteur de revue fraude est mesuré sur les contradictions **observables** (label `fraud_review`) ; une contradiction masquée par une pièce manquante est comptée à part.
- **Réglage** (`make tune`, dev seulement) : coût fixé avant tout résultat (décision automatique fausse 5, revue fraude manquée 3, autre erreur de routage 1), égalité départagée en faveur de la valeur documentée. Résultat : coût nul sur dev pour un ratio de montant entre 1,4 et 1,6, donc 1,5 est conservé ; les seuils de risque ne changent aucun dossier dev (le routage vient du statut de cohérence), et un seuil « élevé » à 0,7 casserait le cas officiel CLM-SYN-003. Aucune valeur de `config.py` n'a changé.
- **Constats sur test** (`results/metrics.json`) :
  - 100 % sur dev, 89,3 % sur test, 55,2 % sur les perturbations réservées : l'écart mesure la généralisation, pas la mémorisation ;
  - 29 des 32 erreurs viennent de l'agent document, qui n'extrait rien des mises en page inconnues (« TOTAL TTC ... 1 850,00 € », date jj/mm/aaaa, libellés anglais). L'échec est sûr : revue humaine, jamais une décision automatique fausse ;
  - 3 décisions automatiques fausses sur 119 : deux montants gonflés d'un facteur 1,41 et 1,42, sous le seuil de 1,5 (le dev ne contenait aucun cas dans cette zone), et un véhicule rouge que le détecteur colorimétrique prend pour un dommage grave, ce qui masque l'absence de dommage visible ;
  - aucune citation invalide, aucune décision sans citation valide.
- **Limite assumée** : les splits synthétiques partagent nos conventions de rendu (marqueurs rouges, gabarits de devis). Ils mesurent la logique de décision et la robustesse aux perturbations, pas la perception réelle : les images réelles sont mesurées sur VehiDE, et des cas étiquetés à la main par l'équipe compléteront le banc. Le split test ayant été examiné pendant la construction du banc, un nouveau test sera tiré avec une autre graine au gel du code.
- **Auteur** : lamii21.

## D-11 · Cas étiquetés à la main : étiquetage croisé à l'aveugle avec pré-enregistrement
- **Contexte** : les labels générés viennent de nos propres règles ; il faut aussi des labels posés par des personnes, sur des situations que les gabarits ne couvrent pas.
- **Décision** : chaque membre écrit environ 8 dossiers et les étiquette ; l'autre les étiquette à l'aveugle à partir des seules pièces. L'empreinte SHA-256 des labels d'auteur est versionnée avant le fichier, ce qui prouve qu'ils n'ont pas été retouchés après lecture des labels à l'aveugle. `handlabel agree` calcule l'accord et le kappa de Cohen ; les désaccords sont arbitrés à deux et notés ; `make eval` mesure le pipeline sur les labels arbitrés. Protocole : `data/hand-labelled/README.md`.
- **Premiers dossiers** (lamii21, `CLM-HL-L01` à `L08`) : bris de glace, police récente, franchise supérieure au devis, déclaration tardive avec écart de montant, vol sans pièce, photo de l'avant pour un choc arrière, panne moteur déclarée en collision, dossier de contrôle complet.
- **Exécution réelle (9 décembre), écarts au protocole** :
  - seuls les 8 dossiers de lamii21 ont été étiquetés par les deux membres ; les dossiers de Saadblkk (`CLM-HL-S..`) n'ont pas été écrits, faute de temps ;
  - la feuille à l'aveugle de Saadblkk a été versionnée (8146d6f) avant l'empreinte des labels de lamii21 (9994419), puis le fichier (3a8697d). L'empreinte ne prouve donc pas l'antériorité des labels d'auteur ; lamii21 déclare ne pas avoir ouvert la feuille de Saadblkk. `agree` vérifie seulement que le fichier publié correspond à l'empreinte ;
  - les désaccords n'ont pas été arbitrés : pas de `labels/final.csv`, donc pas de mesure dans `make eval`. `agree --no-final-draft` compare plutôt le pipeline à chaque annotateur.
- **Résultats** (`results/hand-labelled-agreement.json`, rapport 5.4) : accord entre annotateurs sur la décision 12,5 % (κ −0,12), sur le routage 12,5 % (κ −0,22), recouvrement moyen des citations (Jaccard) 0,31. Pipeline contre Saadblkk : 75 % des décisions (κ 0,47) ; contre lamii21 : 12,5 % (κ −0,08). Le désaccord porte sur la place d'un doute faible : revue humaine pour lamii21, couverture automatique selon la lettre des clauses pour Saadblkk et pour le pipeline. Seul `CLM-HL-L06` est décidé automatiquement alors que les deux annotateurs l'envoient en revue : le côté photographié n'est pas déclaré et le système ne le déduit pas du nom du fichier (D-15).
- **Aucune règle ni aucun seuil n'a été modifié** à la suite de ces chiffres, rapportés tels quels.
- **Auteur** : lamii21.

## D-12 · Signal « photo déjà fournie » : historique des dossiers, correspondance exacte des pixels
- **Contexte** : la clause C-04 demande une revue fraude en cas de contradiction avec « l'historique disponible ». CLM-SYN-003 (25/11) joint la même photo que CLM-SYN-001 (17/11).
- **Décision** :
  - `src/vericlaim/history.py` indexe les photos des dossiers connus (par défaut `data/synthetic-dataset/claims.json`, sans `CLM-DEMO-001`, copie de démonstration de 001), triées par date d'incident. Un dossier n'est comparé qu'aux dossiers **strictement antérieurs**, jamais à lui-même.
  - L'agent image calcule pour chaque photo une empreinte SHA-256 des pixels décodés, après suppression du texte SVG : un fichier renommé ou une légende réécrite donnent la même empreinte. Si la même empreinte existe dans un dossier antérieur, il écrit une preuve `ev-image-<photo>-history` (dossier et date d'origine). L'agrégateur en tire le signal matériel `duplicate_image` (poids a priori 0,35, comme un devis antidaté), qui passe par l'auditeur de cohérence et l'arbitre sans modification de ces modules.
  - Une empreinte perceptuelle (dHash 64 bits) est enregistrée pour l'audit, mais ne déclenche aucun signal.
- **Pourquoi pas de correspondance approximative** : mesuré sur nos images synthétiques, issues de gabarits communs, aucune empreinte perceptuelle testée ne sépare une copie réencodée d'une photo différente du même gabarit. Avec le dHash 64 bits, une copie JPEG bruitée de la photo de 001 est à 2 bits, et la photo générée la plus proche, différente, aussi à 2 bits ; 111 photos générées sont à 3 bits ou moins. Les variantes 256 bits, par canal de couleur ou par vignette donnent le même constat. Une correspondance approximative aurait produit des dizaines de fausses alertes. Sur de vraies photos, elle reste pertinente : à mesurer sur VehiDE.
- **Résultat** : seul CLM-SYN-003 est signalé (citation vers 001 validée, aucune tentative rejetée) ; son score passe de 0,65 à 0,77. Son étiquette « élevé » ne dépend plus du seul signal `severity_mismatch` (0,73 sans lui), ce qui lève la fragilité notée en D-09. Splits dev et test : aucune fausse alerte, métriques inchangées.
- **Preuve** : `tests/test_history.py`.
- **Auteur** : lamii21.

## D-13 · VehiDE : entraînement sur Kaggle, inférence locale en ONNX sans torch
- **Contexte** : connexion d'environ 190 ko/s. Le téléchargement de VehiDE (2,35 Go) a échoué à 55 % après 1 h 48, et torch avec CUDA représenterait encore environ 2,5 Go.
- **Décision** :
  - L'entraînement tourne dans un carnet Kaggle (`notebooks/vehide_train_kaggle.ipynb`) : GPU gratuit, jeu monté sur place, exécution « Save & Run All » qui continue ordinateur éteint. Le jeu converti reste dans `/tmp` ; seuls le modèle, les métriques, les figures et 20 échantillons (environ 20 Mo) sont gardés en sortie.
  - Découpage identique à la conversion locale : `val` officiel = test réservé, 10 % du `train` officiel (graine 42) = validation. Les images du `train` identiques octet pour octet à une image de test sont retirées (contrôle de fuite).
  - Orientation EXIF : pour les photos tournées de 90°, le carnet regarde dans quel repère les boîtes tiennent (pixels stockés ou image affichée) et applique ce choix à tout le jeu ; les images sont réécrites sans balise d'orientation, donc pixels et labels concordent quel que soit l'outil de lecture. Le vote est enregistré dans `vehide_dataset.json`.
  - Modèle YOLO11n (environ 10 Mo en ONNX, rapide sur CPU), 640 px, 2 h au plus ; un essai d'une époque sur 5 % des données passe d'abord par l'entraînement, l'évaluation et l'export.
  - Localement, `src/vericlaim/vision/onnx_yolo.py` exécute le modèle avec onnxruntime (déjà installé avec PyMuPDF) et numpy : letterbox avec le rééchantillonnage bilinéaire d'OpenCV, NMS par classe, mêmes seuils qu'ultralytics. Ni torch ni ultralytics ne sont nécessaires ; ultralytics reste optionnel (`requirements-vision.txt`, sans torch CUDA). Le détecteur de base reste la valeur par défaut, le repli si le modèle manque, et le backend des tests.
  - Le carnet enregistre les prédictions d'ultralytics sur les 20 échantillons ; un test compare l'implémentation numpy à ces références dès que les sorties sont importées.
- **Pourquoi** : aucun gros téléchargement local, entraînement reproductible (carnet versionné, graine, versions enregistrées dans `metrics.json`), et un backend réel exécutable par le jury sans GPU ni torch.
- **Preuve** : `tests/test_onnx_yolo.py` (géométrie, NMS, décodage, session onnxruntime réelle sur un modèle ONNX minimal écrit dans le test), `tests/test_kaggle_notebook.py` (le convertisseur du carnet donne les mêmes boîtes que `vision/vehide.py`), `tests/test_import_kaggle.py`.
- **Auteur** : lamii21.

## D-14 · Agent document : règles guidées par les libellés, conçues sans regarder le test
- **Contexte** : l'agent document était la première source d'erreurs du split test (29 sur 32) : quatre expressions régulières figées (« Montant total TTC: ... EUR », date ISO) ne lisaient aucune autre mise en page. Le test ayant déjà été vu lors de la construction du banc (D-10), le corriger à partir des dossiers test en échec aurait été un réglage sur test.
- **Décision** : réécriture (`rules-v2`) à partir de conventions générales de devis et de factures, sans ouvrir les dossiers test en échec :
  - découpage en segments (lignes, puis colonnes séparées par tabulations, `|` ou espaces larges), un libellé n'étant lu qu'avec la valeur qui le suit ;
  - montant : un total TTC explicite (« Total TTC », « Net à payer », « Amount due », « Total incl. VAT ») l'emporte sur un « Total » générique, lui-même contrôlé par la somme HT + TVA ; sous-totaux, totaux partiels (pièces, main-d'œuvre), totaux HT et lignes de TVA ne sont jamais pris pour le total ; HT + TVA seuls donnent le total avec une confiance de 0,85 ; formats « 1 850,00 », « 1.850,00 », « 1,850.00 » ; une autre devise que l'euro est rejetée, jamais convertie ;
  - date : celle du devis (« Date du devis », « Établi le », « Date of issue »...), jamais celle du sinistre, de validité, d'échéance ou d'immatriculation ; formats ISO, numériques jour d'abord (mois d'abord seulement si le jour ne peut pas être un mois ; une date anglaise ambiguë est signalée, confiance 0,8) et en toutes lettres en français ou en anglais ;
  - chaque preuve garde le libellé lu dans `source_ref` (par exemple `devis.pdf#Net à payer`) ; la manière dont la valeur a été lue va dans `attributes["extraction"]`, un dictionnaire imbriqué que le validateur de citations (niveau 3) ne compte pas comme support : sinon la devise « EUR » aurait suffi à valider une affirmation fausse sur le montant (le test `test_unsupported_citation_is_rejected` l'a détecté).
- **Vérification** : 18 tests unitaires sur des devis écrits pour l'occasion (tableau français HT / TVA / net à payer, date du sinistre avant la date du devis, devis anglais, date américaine, valeur à la ligne suivante, devise étrangère, PDF en colonnes relu par pypdf) ; dev inchangé (100 %), cas officiels inchangés.
- **Résultat sur test** (`results/metrics.json`, même graine) : dossiers correctement décidés 89,3 % → 95,3 % ; perturbations réservées 55,2 % → 82,1 % ; erreurs de l'agent document 29 → 11 ; décisions automatiques 119 → 133, toujours 3 fausses (les mêmes qu'avant, aucune nouvelle). Les 11 erreurs restantes de l'agent document viennent toutes du gabarit anglais réservé au test (3 sur 14 corrects) ; elles n'ont pas été examinées, pour ne pas régler sur test.
- **Limite** : ces chiffres de test restent optimistes, puisque le banc a été construit en connaissant les gabarits du test. La mesure finale se fera au gel du code sur un nouveau split test (nouvelle graine) avec au moins deux nouveaux types de perturbations de devis, écrits de préférence par Saadblkk, qui n'a pas travaillé sur cet agent.
- **Auteur** : lamii21.

## D-15 · Cohérence de zone : vue de photo déclarée, signal mineur par défaut
- **Contexte** : une photo de l'avant pour un choc arrière passait en décision automatique. Ce manque a été mis en évidence par le dossier étiqueté à la main **CLM-HL-L06** ; ce dossier a donc inspiré la règle et **ne peut pas compter comme preuve indépendante** de son efficacité.
- **D'où vient la zone d'une photo** : d'aucune source fiable aujourd'hui. L'agent image ne produit pas de zone, le texte SVG est supprimé avant analyse (D-08), et le modèle VehiDE détecte des types de dommages, pas des pièces. La seule autre trace est le nom du fichier (`photo-front.svg`, `photo-{vue}.svg` dans le générateur) : l'utiliser donnerait un résultat parfait sur nos données et sans valeur sur de vraies photos, il est donc exclu.
- **Décision** :
  - nouveau champ **optionnel** `view` (`front`, `rear`, `side`, synonymes français et anglais acceptés) sur une pièce jointe image, déclaré par l'assuré ou par une application de déclaration qui guide la prise de vue (`src/vericlaim/zones.py`, `intake.py`, `schemas.py`). Une valeur inconnue est ignorée avec un avertissement ; le champ n'est jamais déduit. L'agent image le recopie tel quel dans `declared_view` ;
  - les zones citées dans la description et dans la ligne « Zone » du devis sont lues avec un lexique commun ; un texte donne un *ensemble* de zones (« aile avant gauche » = avant et côté), et un mot qui ne dit pas la zone seul (« pare-chocs ») n'en donne aucune. Correction au passage : l'agent formulaire lisait « pare-chocs arrière » comme « avant » (ce champ n'était utilisé nulle part, aucune décision ne change) ;
  - signal `zone_mismatch` (sinistres de type collision seulement) : dommage détecté uniquement sur des vues déclarées hors de la zone décrite, ou devis portant uniquement sur une autre zone que celle décrite ;
  - **mineur par défaut** (`material=False`) : une photo du mauvais côté est souvent une erreur de bonne foi. Poids a priori 0,30, le même que les autres signaux forts non matériels : seul, il donne un risque « moyen », donc une **revue humaine** (règle R6 de l'arbitre) ; avec une contradiction matérielle, la revue fraude vient de cette contradiction (R5). Aucun réglage sur test.
- **Score et auditeur de cohérence** : un signal mineur n'est repris par l'auditeur que s'il figure dans `MINOR_SIGNALS` (`consistency.py`, module de Saadblkk). Au moment de cette décision, ce n'était pas le cas et le signal n'apparaissait que dans le bloc fraude. **Mise à jour** : Saadblkk a ajouté `zone_mismatch` à `MINOR_SIGNALS` (commit `1d80028`) ; le signal figure maintenant aussi parmi les contradictions entre modalités, comme incohérence mineure (revue humaine), jamais comme contradiction matérielle.
- **Mesure sur dev** (`results/eval/zone-dev.json`, `make eval`) :
  - 200 dossiers dev honnêtes (le générateur déclare la vue de chaque photo) : **0 déclenchement**, dev toujours à 100 % ; test : 0 déclenchement, métriques inchangées ;
  - variantes construites à partir des 152 dossiers dev éligibles (collision, dommage visible sur une photo) : « mauvaise photo » (la photo endommagée déclarée sous une autre vue) : 118 déclenchements sur 152, routage attendu 144 sur 152 ; « déclaration ailleurs » (la description nomme une zone d'une autre vue) : 146 sur 152, routage attendu 152 sur 152 ; jamais de revue fraude sur ce seul signal ;
  - les 34 « mauvaises photos » non signalées : 28 voulues (« aile avant gauche », « portière avant gauche » relèvent aussi de l'avant), 6 où le détecteur de base ne voit pas le dommage. Le lexique n'a pas été ajusté à ces variantes, construites par nous en connaissant la règle : c'est une vérification du mécanisme, pas une estimation de performance.
- **CLM-HL-L06** : son dossier ne déclare pas de vue, et son devis (« pare-chocs arrière et hayon ») concorde avec sa description ; le signal ne s'y déclenche donc pas. Le dossier n'a pas été modifié après coup pour que la règle s'applique.
- **Limite** : sur de vraies photos sans vue déclarée, seule la comparaison devis / description fonctionne ; la partie photo demanderait un modèle de segmentation des pièces du véhicule.
- **Preuve** : `tests/test_zone_consistency.py`.
- **Auteur** : lamii21.

## D-16 · Split test final tiré au gel du code
- **Contexte** : le split test actuel a été examiné pendant la construction du banc (D-10, D-14, analyse d'erreurs) ; ses chiffres sont optimistes. Une mesure honnête demande un split jamais vu, évalué sur du code qui ne bouge plus.
- **Décision** : `make freeze SEED=<nouvelle graine>` (`src/vericlaim/eval/freeze.py`) tire une seule fois un split `final` de 300 dossiers, évalue le code gelé et écrit `results/metrics-final.json`, `results/eval/final-*.json` et `results/error_examples-final.md`. La commande refuse de s'exécuter :
  - avant `config.FREEZE_NOT_BEFORE` (mercredi 9 décembre, 21:00, heure marocaine ; voir « Avancement du gel » ci-dessous) ;
  - tant que les deux perturbations de devis réservées (`src/vericlaim/eval/freeze_slots.py`) ne sont pas écrites ;
  - avec la graine de dev ou de test ;
  - si `src/` contient des modifications non commitées ; le commit évalué est enregistré.
- **Nouvelles perturbations** : deux mises en page de devis écrites par Saadblkk, qui n'a pas travaillé sur l'agent document, sans exécuter le pipeline dessus. Elles sont rendues à partir des vraies valeurs du devis (montant, date, zone), donc les labels ne changent pas. Elles n'apparaissent ni en dev ni dans le test actuel (`tests/test_freeze.py`). Le split final garde aussi les quatre perturbations réservées actuelles, désormais connues de l'équipe : le tableau par perturbation les distingue.
- **Après le tirage** : aucune règle, aucun seuil ni aucun code ne change ; le résultat est rapporté tel quel, à côté des chiffres du test actuel. Les sections du rapport lisent `metrics-final.json` (valeurs marquées « à compléter après le gel du code » d'ici là).
- **Vérification** : l'ajout des emplacements ne modifie pas les splits dev et test (empreintes SHA-256 des manifestes identiques).
- **Avancement du gel** : prévu au départ le jeudi 10 décembre à 14:00, le gel a été avancé au mercredi 9 décembre à 21:00 parce qu'un membre de l'équipe passe un examen le jeudi et ne pourra pas travailler ce jour-là. Seule l'heure change : les règles du gel sont les mêmes (un seul tirage, nouvelle graine, code commité, aucune règle ni aucun seuil modifié après le tirage). Conséquence : moins de temps de développement avant la mesure finale, ce qui ne favorise pas les chiffres.
- **Auteur** : lamii21 (commande) ; Saadblkk (les deux perturbations).

## D-17 · Recherche de clauses hybride (BM25 + dense), BM25 par défaut
- **Contexte** : le raisonneur de contrat n'utilisait que BM25. Les requêtes par thème (`QUERIES`) reprennent le vocabulaire du contrat et trouvent toujours la bonne clause, mais une formulation libre (« la boîte de vitesses a lâché sans choc ») ne partage presque aucun mot avec la clause C-02.
- **Options** : (a) BM25 seul ; (b) dense seul (bge-small via fastembed, ONNX, sans torch) ; (c) fusion `alpha * dense + (1 - alpha) * BM25`, chaque score normalisé par son maximum sur les clauses ; reclasseur cross-encoder écarté (5 clauses : coût sans gain mesurable).
- **Décision** : (c) disponible via `VERICLAIM_RETRIEVAL=hybrid` (ou `auto`), `alpha = 0,5` fixé a priori ; **BM25 reste le mode par défaut**, car il est hors ligne, déterministe et sans téléchargement (tests et démo). Si fastembed manque ou si le modèle ne se charge pas, retour à BM25 avec un avertissement. Le mode utilisé est écrit dans chaque trace (`config.retrieval`) et chaque clause retrouvée garde ses deux scores (`score_bm25`, `score_dense`).
- **Preuve** : `python -m vericlaim.contract` → `results/retrieval.json`, 15 requêtes paraphrasées écrites à la main (3 par clause, sans reprendre les mots de `QUERIES`) : BM25 hit@1 = 0,267 (MRR 0,478) ; dense seul 0,600 (0,756) ; hybride 0,400 (0,627). Sur les 4 cas officiels, BM25 et hybride donnent les mêmes clauses et les mêmes décisions.
- **Pourquoi ne pas choisir le dense seul ou régler `alpha`** : 15 requêtes écrites par la même personne sont trop peu pour régler un paramètre sans surapprendre ; les décisions n'utilisent que les requêtes par thème, sur lesquelles les trois modes sont d'accord. Le gain du dense sert surtout la requête libre (description du sinistre), affichée dans la trace mais non citée par l'arbitre.
- **Pourquoi l'hybride fait moins bien que le dense seul** : ce n'est pas un problème de langue (contrat, requêtes et modèle `bge-small-en` sont tous en anglais). Dans `results/retrieval.json`, la plupart des erreurs de BM25 tombent sur la même clause, C-05 (franchise), dont les mots génériques (repair, amount, customer) reviennent dans presque toutes les questions. Chaque score étant normalisé par son maximum, ce faux positif reçoit le score BM25 complet et, à poids égal, l'emporte souvent sur le bon choix du dense. Pistes non appliquées faute de requêtes indépendantes pour les mesurer : fusion par rangs (RRF), ou `alpha` choisi sur un jeu de requêtes plus grand, écrit par quelqu'un d'autre.
- **Limite** : contrat anglais de 5 clauses ; un modèle multilingue serait nécessaire pour des descriptions en français.
- **Auteur** : Saadblkk.

## D-18 · Reformulation des explications par un LLM local, bornée par le validateur (approche C)
- **Contexte** : les phrases de l'arbitre viennent de gabarits : exactes et citées, mais raides pour un client. L'approche « arbitre LLM » (B) a été rejetée, car elle rendrait la décision non reproductible.
- **Options** : (a) gabarits seuls ; (b) LLM qui rédige l'explication librement ; (c) LLM qui reformule chaque phrase, sous contrôle.
- **Décision** : (c), désactivée par défaut (`VERICLAIM_EXPLAIN_LLM=off`). Le LLM (Ollama, API REST locale, appelée avec la bibliothèque standard, température 0, graine fixe) reçoit une phrase et les valeurs des preuves qu'elle cite, et répond en JSON contraint par un schéma. Une reformulation est **rejetée** si elle perd ou ajoute un nombre, ou si une de ses citations échoue au validateur à 3 niveaux ; elle est alors régénérée (2 tentatives), puis la phrase du gabarit est conservée. La décision, le routage, le montant, la règle et les citations ne passent jamais par le LLM.
- **Preuve** : `tests/test_explain.py` (faux client, hors ligne) : reformulation valide acceptée et décision identique ; nombre inventé rejeté puis régénéré ; phrase non appuyée remplacée par le gabarit ; JSON mal formé compté comme erreur de schéma ; serveur injoignable → gabarits, un seul appel. Mesure réelle : `python -m vericlaim.explain` → `results/explainer.json` (appels, acceptées, erreurs de schéma, rejets, régénérations, replis). **Pas encore mesurée** : Ollama n'est pas installé sur la machine de développement.
- **Limite** : le contrôle porte sur les nombres et l'ancrage lexical des citations, pas sur le sens complet ; une négation ajoutée sans nombre passerait. Un modèle NLI serait le complément naturel.
- **Auteur** : Saadblkk.

## D-19 · Une contradiction matérielle est un risque élevé (plancher du score)
- **Contexte** : la revue fraude vient d'une contradiction matérielle (C-04, règle R5), mais le score noisy-OR de ces dossiers restait souvent dans la bande « moyen » : sur le test, 38 des 41 revues fraude affichaient `fraud_risk: medium` à côté de `route: fraud_review`, une incohérence pour un gestionnaire (relevée par une revue interne du dépôt).
- **Options** : (1) afficher le motif de la revue sans toucher au score ; (2) recalibrer les poids par régression logistique sur dev, avec des labels issus de notre générateur (circulaire) ; (3) plancher : dès qu'un signal matériel se déclenche, le score vaut au moins `FRAUD_HIGH_MIN`.
- **Décision** : (3), méthode `noisy-or-v2` (`fraud.score`). Le classement reste celui du noisy-OR au-dessus du plancher, les signaux mineurs ne changent pas, et les contributions « leave-one-out » sont calculées avec le même score.
- **Vérification** (`make eval`, `make tune`) : aucun routage ni aucune décision ne change sur dev, test et cas officiels ; toutes les revues fraude affichent désormais un risque élevé (30 dossiers dev et 38 test passent de « moyen » à « élevé ») ; AUC du score dev 0,98 → 0,997, test 0,94 → 0,95 ; le réglage sur dev garde les mêmes valeurs.
- **Limite** : les poids restent des a priori, non calibrés en probabilité ; le score classe et explique, il ne mesure pas une probabilité de fraude.
- **Auteur** : lamii21.

## D-20 · Modèle VehiDE importé, détecteur de base conservé par défaut et en ligne
- **Contexte** : le modèle YOLO11n entraîné sur VehiDE (carnet exécuté sur Google Colab, GPU T4) est importé et versionné (`models/vehide-yolo.onnx`, SHA-256 vérifiée par `scripts/import_kaggle_outputs.py`). Le choix du détecteur (`config.IMAGE_BACKEND`) vaut pour tout le processus : le banc, les tests et la démo en ligne utilisent le même. Le modèle a appris sur des photos réelles ; les cas officiels et le banc utilisent des dessins SVG.
- **Options** : (1) passer le détecteur par défaut, ou celui de Streamlit Cloud, au modèle VehiDE ; (2) garder le détecteur de base partout et n'utiliser le modèle VehiDE que pour les photos réelles, par un interrupteur local (`real_photos.image_backend`) ; (3) choisir le détecteur selon le format du fichier (SVG ou photo), ce qui ajouterait une règle après les mesures.
- **Décision** : (2). Le détecteur par défaut reste `heuristic`, aucun secret `VERICLAIM_IMAGE_BACKEND` sur Streamlit Cloud. Les dossiers « photo réelle VehiDE » de la démo (`real_photos.demo_claims`) passent seuls par le modèle VehiDE ; les 4 cas officiels restent sur le détecteur de base et restent justes.
- **Pourquoi** : mesure `python -m vericlaim.eval.onnx_backend` (`results/vision/onnx-backend.json`). Avec le modèle VehiDE, le cas officiel CLM-SYN-001 change de décision, de routage et de citations (dommage du dessin non vu : `undetermined` / `human_review` au lieu de `covered` / `automatic`) ; les cas 002 à 004 ne changent pas. Sur dev, les dossiers correctement décidés passent de 100 % à 67 %, la revue humaine de 55 % à 86,5 %, sans décision automatique fausse supplémentaire. Sur les 20 photos réelles de référence, le modèle voit un dommage sur 18, le détecteur de base sur 6.
- **Limite** : l'option (3) aurait été plus juste pour un vrai déploiement, mais elle aurait introduit une règle choisie après avoir vu les mesures. Le modèle est entraîné et testé sur VehiDE seulement. En local, l'interrupteur modifie un réglage global pendant le traitement d'un dossier : la démo est mono-utilisateur, ce n'est pas un mode multi-utilisateur.
- **Preuve** : `tests/test_app.py::test_real_photo_case_runs_with_onnx_and_official_cases_keep_the_default`, `tests/test_onnx_backend.py`, `tests/test_onnx_yolo.py` (parité avec ultralytics, passe avec le modèle versionné).
- **Auteur** : lamii21.
