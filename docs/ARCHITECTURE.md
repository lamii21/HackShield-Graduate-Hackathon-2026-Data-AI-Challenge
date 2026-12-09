# Architecture de VeriClaim

Ce document décrit l'architecture **réellement implémentée** dans `src/vericlaim/`, et non une cible. Pour l'architecture de référence fournie par les organisateurs, voir [`../ARCHITECTURE.md`](../ARCHITECTURE.md). Les choix et leurs justifications sont dans [`DECISIONS.md`](DECISIONS.md).

## Principe

Le **coordinateur est du code** (`pipeline.py`) : aucun modèle ne décide quelles étapes de contrôle s'exécutent. Les agents spécialisés lisent chacun une modalité et écrivent des **preuves structurées** dans un `EvidenceStore` validé par schéma. Un **arbitre aveugle** décide à partir de ces preuves et des clauses retrouvées, sans jamais accéder aux fichiers bruts. Chaque phrase de la décision cite des preuves et des clauses, vérifiées automatiquement : une citation invalide fait rejeter la sortie. Le graphe va **toujours jusqu'au bout** et produit une sortie observable, même en cas d'échec.

## Flux

```mermaid
flowchart TD
    A[Dossier JSON<br/>2 formats acceptés] --> B[Intake et validation<br/>intake.py]
    B -- invalid_input --> R0[Décision d'échec R0<br/>revue humaine]
    B --> C{{Agents spécialisés en parallèle}}
    C --> F[FormAgent<br/>formulaire + police]
    C --> D[DocumentAgent<br/>devis .txt / .pdf]
    C --> I[ImageAgent<br/>photos SVG / raster]
    F --> E[(EvidenceStore<br/>schéma officiel + Pydantic)]
    D --> E
    I --> E
    H[(Historique des dossiers<br/>empreintes des photos)] --> I
    E -- schéma rejeté --> R0
    E --> FR[FraudAggregator<br/>signaux explicables + score]
    FR --> CA[ConsistencyAuditor<br/>conflits entre modalités]
    CA --> CR[ContractReasoner<br/>BM25 ou hybride BM25 + dense]
    K[Contrat<br/>clauses C-01 à C-05] --> CR
    CR --> AR[Arbitre aveugle<br/>règles R1 à R7]
    E --> AR
    AR --> CV{Validateur de citations<br/>3 niveaux}
    CV -- rejet --> AR
    CV -- 2 rejets --> FB[Repli R0-citation-fallback<br/>revue humaine]
    CV -- valide --> RT[Router<br/>table de routage + règle de sécurité]
    FB --> RT
    R0 --> RT
    RT --> L[LetterWriter<br/>projet de lettre]
    L --> T[(Trace JSON<br/>results/traces/)]
    RT -- revue humaine / fraude --> RV[Portail de revue<br/>décision du gestionnaire dans la trace]
```

## Composants

| Étape | Module | Lit | Écrit | Nature |
|---|---|---|---|---|
| Intake | `intake.py` | dossier JSON, police | `ClaimFile` normalisé (dont la vue déclarée, optionnelle, de chaque photo), erreurs `invalid_input` | déterministe |
| FormAgent | `agents/form_agent.py` | `ClaimFile` | preuves `ev-form-*`, `ev-policy-*` | déterministe |
| DocumentAgent | `agents/document_agent.py` | devis `.txt` / `.pdf` (pypdf) | montant, date, zone, référence ; `extraction_failed` | déterministe (règles guidées par les libellés, D-14) |
| ImageAgent | `agents/image_agent.py`, `vision/` | photos (SVG rastérisées sans leur texte) | dommage détecté, gravité, confiance, vue déclarée recopiée telle quelle (jamais déduite) ; `low_quality` | **probabiliste** avec le backend `onnx` (YOLO entraîné sur VehiDE) ; heuristique par défaut |
| Historique | `history.py` | empreintes des photos des dossiers antérieurs | preuve `ev-image-*-history` | déterministe |
| EvidenceStore | `schemas.py` | sorties des agents | magasin validé (ids uniques, motif `^ev-[a-z0-9-]+$`) | frontière de schéma |
| FraudAggregator | `fraud.py` | EvidenceStore seul | signaux (poids, raison, preuves, contribution) : devis antidaté, écart de montant, gravité, dommage non visible, hors période, police récente, déclaration tardive, photo déjà fournie, zone hors de la zone déclarée (D-15) ; score noisy-OR | déterministe, seuils réglés sur dev |
| ConsistencyAuditor | `consistency.py` | EvidenceStore seul | `consistent` / `ambiguous` / `inconsistent` + conflits (signal matériel → incohérent ; gravité, dommage non visible, zone → ambigu ; panne mécanique avec devis de carrosserie) | déterministe |
| ContractReasoner | `contract.py` | contrat Markdown, découpé par clause | clauses retrouvées par thème, avec scores BM25 et dense | BM25 déterministe ; dense **probabiliste** (option, D-17) |
| Arbitre aveugle | `arbiter.py` | EvidenceStore + clauses retrouvées **uniquement** | décision, phrases citées, règle appliquée | déterministe |
| Validateur de citations | `citations.py` | décision, EvidenceStore, ids des clauses | contrôles par citation ; rejets `citation_invalid` | déterministe |
| Router | `router.py` | décision, erreurs amont | routage final, état nommé | déterministe |
| LetterWriter | `letter.py` | décision seule | projet de lettre (gabarit) | déterministe |
| Revue humaine | `review.py`, `app/` | trace d'un dossier en attente | décision du gestionnaire, ajoutée à la trace | humain |

Les agents spécialisés tournent en parallèle (`ThreadPoolExecutor`). Le plantage d'un agent devient une erreur `extraction_failed` de cet agent, jamais une exception qui arrête le pipeline.

## Arbitre aveugle

L'arbitre est aveugle **par construction**, pas seulement par convention :

1. **Signature** : `decide(store: EvidenceStore, clauses: list[RetrievedClause]) -> Decision`. Aucun chemin de fichier, aucun dossier brut, aucun accès au retriever ni au contrat (`test_arbiter_signature_is_blind`).
2. **Test d'accès** : `test_blind_arbiter_decides_without_raw_files` rend illisible tout fichier sous `data/`, puis relance l'arbitre sur les EvidenceStore sauvegardés. Il doit prendre la même décision.
3. **Trace** : les entrées de l'étape `arbiter` ne contiennent que `evidence_store` et des `clause:C-xx` (`test_trace_shows_arbiter_read_no_raw_file`).

### Précédence des règles (la première qui s'applique l'emporte)

| Règle | Condition | Décision | Routage | Clauses citées |
|---|---|---|---|---|
| R1-no-policy | pas de police ou de type de sinistre exploitable | undetermined | human_review | C-03 |
| R2-exclusion | péril exclu (panne mécanique) | not_covered | automatic | C-02 |
| R2-uncovered-peril | garantie nécessaire absente de la police | not_covered | automatic | C-01 |
| R3-outside-period | incident hors des dates de la police | not_covered | automatic | C-01 |
| R4-missing-evidence | devis ou photo exploitable manquant | undetermined | human_review (risque `unknown`) | C-03 |
| R5-fraud-review | contradiction matérielle ou score ≥ 0,6 | undetermined | fraud_review | C-01, C-04 |
| R6-human-review | ambiguïté, score moyen ou confiance faible sur une preuve clé | undetermined | human_review | C-04 |
| R7-covered | sinon | covered (devis − franchise) | automatic | C-01, C-05 |

Le couple (décision, routage) de chaque règle est fixé dans `router.ROUTING_TABLE`, et non dans le texte produit par l'arbitre. Une revue fraude n'est **jamais** une accusation : la décision reste `undetermined` (C-04).

## Validateur de citations (3 niveaux)

Chaque citation de chaque phrase est contrôlée (`citations.py`) :

| Niveau | Contrôle | Exemple de rejet |
|---|---|---|
| 1. Existence | l'`evidence_id` cité existe dans l'EvidenceStore | `ev-invented-id` |
| 2. Contrat | la clause citée existe dans le contrat **et** fait partie des clauses retrouvées pour ce dossier, les seules que l'arbitre a reçues | `C-99` ; `C-02` alors que seules C-01 et C-05 ont été retrouvées |
| 3. Support | la **valeur précise** de la preuve apparaît dans la phrase comme un mot entier : le montant d'un montant, les dates d'une période, la liste des garanties d'une police (`PRECISE_KEYS`), jamais une métadonnée (numéro de police, référence du devis, moteur d'image) ; une preuve sans telle valeur ne peut rien appuyer | « 18500 EUR » ou « devis DEV-001 » citant le devis de 1850 EUR |

Une sortie dont une citation échoue est **rejetée**. L'arbitre est relancé une fois, puis, en cas de second rejet, on bascule sur la règle `R0-citation-fallback` (revue humaine, état `citation_invalid`). Chaque rejet reste dans `Decision.errors`, dans `Decision.citation_report` et dans la trace. Sur les cas officiels et les splits dev et test, le taux de citations invalides des décisions acceptées est de **0 %** (`results/metrics.json`).

Quand une phrase cite une preuve dont la valeur brute n'apparaît pas dans la description d'un conflit (par exemple la zone lue sur le devis), la phrase énonce cette valeur (« Pièces citées : ... ») au lieu d'affaiblir le contrôle.

**Note sur la nouvelle tentative.** L'arbitre par défaut (`decide`) est déterministe : relancé sur les mêmes entrées, il produit la même sortie, donc une sortie rejetée le serait de nouveau. Pour lui, la nouvelle tentative ne corrige rien ; elle ne change que le compteur, et le repli R0 en revue humaine est le vrai filet de sécurité. La nouvelle tentative sert aux générateurs qui ne sont pas déterministes ou qui peuvent échouer ponctuellement : la reformulation par LLM local (D-18), qui régénère chaque phrase rejetée, ou un générateur de remplacement (`arbitrate(..., generator=...)`, testé par `test_arbiter_recovers_after_one_rejected_attempt`). Sur les cas officiels et les 200 dossiers dev, aucune sortie de `decide` n'est rejetée.

Le niveau 3 est lexical, choisi pour être déterministe et explicable. Il garantit qu'une phrase est ancrée dans la preuve qu'elle cite, pas qu'elle soit vraie au sens logique.

## États d'erreur nommés

Chaque échec devient l'un de ces états. Le plus grave présent devient `Decision.state` (ordre : `invalid_input` > `extraction_failed` > `low_quality` > `citation_invalid` > `needs_human_review`).

| État | Produit par | Exemple | Effet |
|---|---|---|---|
| `invalid_input` | intake | date illisible, pièce jointe absente du disque, police introuvable | dossier non normalisable : décision R0 en revue humaine ; sinon, la décision proposée passe en revue humaine |
| `extraction_failed` | DocumentAgent, agent planté, EvidenceStore rejeté | devis corrompu, champ manquant | la preuve manque : R4 (C-03) ou repli |
| `low_quality` | ImageAgent | image illisible, trop petite ou vide | photo non exploitable : R4 ou revue humaine |
| `citation_invalid` | validateur de citations | id inventé, clause inexistante, phrase non appuyée | rejet, nouvelle tentative, puis repli R0 |
| `needs_human_review` | router | routage non automatique sans autre erreur | dossier dans la file du portail de revue |

**Règle de sécurité** (`router.finalize`) : si une étape amont a signalé une erreur, une décision automatique est rétrogradée en revue humaine. La proposition est conservée et l'explication indique quelle pièce pose problème.

## Déterministe ou probabiliste

| Partie | Nature | Pourquoi |
|---|---|---|
| Orchestration, routage, arbitre, validateur, lettres | déterministe | contrôle et traçabilité : même entrée, même décision, explicable règle par règle |
| Extraction des devis, formulaire, historique | déterministe | champs bien définis ; erreurs mesurées par champ sur le banc |
| Score de fraude | déterministe, paramètres réglés sur dev uniquement | interprétable signal par signal ; seuils documentés (`< 0,3` faible, `≥ 0,6` élevé) |
| Détection des dommages (backend `onnx`) | probabiliste | modèle YOLO entraîné sur VehiDE, mAP mesurée sur un split réservé (D-13) |
| Recherche dense de clauses (option) | probabiliste | utile pour les reformulations ; BM25 reste le mode par défaut (D-17) |

Aucun grand modèle de langage ne participe à la décision. L'approche « arbitre LLM » a été écartée : un arbitre à règles rend la décision reproductible et chaque phrase vérifiable.

**Reformulation optionnelle par un LLM local** (`explain.py`, `VERICLAIM_EXPLAIN_LLM=ollama`, D-18). Après l'arbitre, un LLM local peut reformuler chaque phrase pour la lettre et le gestionnaire. Il ne reçoit que la phrase et les valeurs des preuves citées, jamais les fichiers. Sa réponse doit être un JSON `{"text": ...}`. La nouvelle phrase doit garder tous les nombres d'origine, sans en ajouter, et repasser le validateur de citations avec les mêmes citations ; sinon elle est rejetée puis régénérée, et la phrase du gabarit est conservée. La décision, le routage, le montant et les citations ne changent jamais. Les appels, erreurs de schéma, rejets, régénérations et replis sont comptés dans l'étape `explainer` de la trace. Désactivée par défaut : tests et démo n'en dépendent pas.

## Traçabilité

Chaque exécution produit une `ClaimTrace` (`results/traces/<claim_id>.json`) qui contient :

- la configuration utilisée (backends, mode de recherche, seuils, graine, version) ;
- pour chaque étape : statut, durée, entrées lues, sorties produites, relances, erreurs et détails (signaux et leurs contributions, clauses retrouvées avec leurs scores, règle appliquée, routage avant et après la règle de sécurité) ;
- la décision finale, avec son rapport de citations.

Quand un gestionnaire traite un dossier dans le portail, une étape `human_review` est ajoutée à la trace : proposition du système, action (confirmer, modifier, demander des pièces), décision finale, commentaire, horodatage. La trace revue est enregistrée dans `results/reviews/` (non versionné) et la proposition d'origine reste visible.

## Exécution sans réseau

Les tests et la démo tournent hors ligne, sans téléchargement :

- l'agent image utilise par défaut le détecteur heuristique ;
- la recherche de clauses utilise BM25 par défaut ;
- le modèle VehiDE (`VERICLAIM_IMAGE_BACKEND=onnx`) et la recherche dense (`VERICLAIM_RETRIEVAL=hybrid`) s'activent par configuration ; si leur modèle manque, ils reviennent au mode par défaut avec un avertissement.
