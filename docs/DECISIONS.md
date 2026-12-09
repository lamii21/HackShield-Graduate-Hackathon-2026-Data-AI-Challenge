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

## D-08 · Images SVG : le texte `<title>`/`<desc>` n'est jamais une entrée du modèle
- Les SVG sont rastérisés (PyMuPDF) puis analysés comme des pixels. Le texte descriptif sert uniquement de vérité terrain pour évaluer l'agent image.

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
- **Constat** : les contributions « leave-one-out » montrent que l'étiquette « élevé » de CLM-SYN-003 (score 0,65) dépend du signal `severity_mismatch`, donc de l'agent image : sans lui, le score tombe à 0,59 (« moyen »). La route en revue fraude ne change pas, car elle vient du statut « inconsistent ». À surveiller quand l'agent image YOLO remplacera le détecteur de base.
- **Auteur** : lamii21.
