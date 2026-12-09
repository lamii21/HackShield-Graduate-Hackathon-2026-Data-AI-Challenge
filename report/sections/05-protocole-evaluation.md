<!-- Généré depuis report/templates/05-protocole-evaluation.md.tmpl : ne pas éditer. -->

## 5. Protocole d'évaluation

Les 4 cas officiels ont des labels visibles : régler et mesurer sur eux seuls ne prouverait rien. Le banc (`make eval`, `src/vericlaim/eval/`) mesure le pipeline complet sur des dossiers générés avec une graine, puis sur des dossiers écrits et étiquetés à la main.

### 5.1 Générateur et labels

- Le générateur (`generator.py`, version `gen-v1`) tire d'abord un **scénario latent** (ce qui s'est réellement passé : sinistre couvert, exclusion mécanique, garantie absente, hors période, pièce manquante, devis antidaté, montant gonflé, combinaison, aucun dommage visible, gravité incohérente...).
- Il rend ensuite les pièces qu'enverrait un assuré : formulaire, police, photos (SVG, ou JPEG pour une perturbation réservée), devis TXT ou PDF.
- Le label (décision, routage, citations requises, montant éligible, états attendus, vérité terrain de chaque champ) est déduit **du scénario latent et des règles du contrat**, recopiées dans le générateur indépendamment de `config.py`. Il n'est jamais déduit de la sortie du pipeline.
- Isolation vérifiée par des tests : le générateur n'importe ni le pipeline, ni l'arbitre, ni le module de fraude ; le pipeline s'exécute sans `labels.json`.
- Certains cas sont difficiles par construction : les plages de ratio montant déclaré / devis des dossiers honnêtes et des dossiers gonflés se chevauchent.
- Le texte SVG (`<title>`, `<desc>`, `<text>`) porte la vérité terrain d'une image ; il est supprimé avant toute analyse (D-08).

### 5.2 Splits dev et test

| | dev | test |
|---|---|---|
| Rôle | Réglage, analyse d'erreurs | Chiffres rapportés, jamais utilisé pour régler |
| Dossiers | 200 | 300 |
| Décalage de graine (graine de base 42) | 0 | 1 000 |
| Part de perturbations vues en dev | 25 % | 15 % |
| Part de perturbations réservées au test | 0 % | 25 % |

Le mélange de scénarios est le même dans les deux splits. Perturbations :

- **vues en dev** : devis illisible (`corrupt_estimate`), photos vides (`blank_photos`), fichier listé mais absent (`missing_file_listed`), date mal formée (`malformed_date`) ;
- **réservées au test** : mise en page de devis différente (`estimate_layout_variant`), devis en anglais (`estimate_english`), photo JPEG bruitée (`photo_jpeg_noisy`), véhicule rouge (`red_vehicle`).

Règle de label pour un dossier incomplet (pièce listée absente, illisible ou inutilisable) : jamais de décision automatique (D-07) ; la décision reste une proposition.

| Métrique | dev | test |
|---|---|---|
| Dossiers | 200 | 300 |
| Correctement décidés | 100,0 % | 95,3 % |
| Précision des décisions automatiques | 100,0 % | 97,7 % |
| Taux de revue humaine | 55,0 % | 55,7 % |
| Citations requises présentes | 100,0 % | 96,2 % |
| Citations invalides | 0,0 % | 0,0 % |
| AUC du score de fraude | 1,00 | 0,95 |

Exactitude par scénario et par perturbation sur test :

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

Sur les seules perturbations réservées, la part de dossiers correctement décidés est de 82,1 %, contre 95,3 % sur l'ensemble du test et 100,0 % sur dev. L'écart mesure la généralisation à des entrées non vues.

### 5.3 Erreurs attribuées à la première étape fautive

Chaque étape est comparée à sa vérité terrain, champ par champ : intake (état `invalid_input` attendu ou non), formulaire (date, type, montant déclaré, gravité), document (montant et date du devis), image (dommage détecté, gravité), fraude / cohérence (signaux matériels et mineurs attendus), recherche de clauses (clauses requises récupérées). Un dossier mal décidé est attribué à la **première étape fautive** dans l'ordre du pipeline ; à l'arbitre si toutes ses entrées étaient justes.

| Étape | Erreurs dev | Erreurs test |
|---|---|---|
| intake | 0 | 0 |
| form_agent | 0 | 0 |
| document_agent | 0 | 11 |
| image_agent | 0 | 1 |
| fraud_consistency | 0 | 2 |
| contract_reasoner | 0 | 0 |
| arbiter | 0 | 0 |

Sur le test vu pendant le développement, les erreurs de l'agent document viennent toutes du gabarit de devis en anglais réservé au test : 14 dossiers, 21,4 % correctement décidés. Ces dossiers n'ont pas été examinés, pour ne pas régler l'agent sur le test.

### 5.4 Cas étiquetés à la main : étiquetage croisé à l'aveugle (D-11)

Objectif : des labels posés par des personnes, sur des situations que nos gabarits ne couvrent pas (bris de glace, franchise supérieure au devis, déclaration tardive, vol sans pièce, photo du mauvais côté, panne déclarée en collision...).

1. Chaque membre écrit ses dossiers et ses labels.
2. **Pré-enregistrement** : l'empreinte SHA-256 du fichier de labels d'auteur est versionnée avant le fichier lui-même.
3. L'autre membre étiquette à l'aveugle, à partir des seules pièces, comme un gestionnaire ; sa feuille est versionnée.
4. Les labels d'auteur sont publiés ; l'outil vérifie qu'ils correspondent toujours à l'empreinte pré-enregistrée.
5. `python -m vericlaim.eval.handlabel agree` calcule le taux d'accord et le **kappa de Cohen** (décision, routage, citations requises) dans `results/hand-labelled-agreement.json`.
6. Les désaccords sont arbitrés à deux, avec la raison notée ; `make eval` mesure le pipeline sur les labels arbitrés.

Biais connu : le dossier `CLM-HL-L06` a inspiré la règle de cohérence de zone (D-15) ; il ne compte pas comme preuve indépendante de son efficacité.

**Ce qui a réellement été fait** (`python -m vericlaim.eval.handlabel agree --no-final-draft`, résultat dans `results/hand-labelled-agreement.json`) :

- Seuls les **8 dossiers écrits par lamii21** (`CLM-HL-L01` à `L08`) ont été étiquetés par les deux membres. Les dossiers de Saadblkk (`CLM-HL-S..`) n'ont pas été écrits, faute de temps : le croisement va dans un seul sens.
- Ordre réel des commits : la feuille à l'aveugle de Saadblkk a été versionnée **avant** l'empreinte des labels de lamii21, puis le fichier de labels lui-même. L'empreinte ne prouve donc pas que les labels d'auteur précèdent la feuille à l'aveugle ; lamii21 déclare ne pas l'avoir ouverte. L'outil vérifie seulement que le fichier publié correspond à l'empreinte versionnée.
- Les désaccords **n'ont pas été arbitrés** (pas de `labels/final.csv`) : le pipeline est comparé à chaque annotateur séparément, et `make eval` ne contient aucune mesure sur ces dossiers.

| Comparaison | Dossiers | Décision | κ décision | Routage | κ routage | Citations identiques | Jaccard citations |
|---|---|---|---|---|---|---|---|
| auteur / aveugle | 8 | 12,5 % | -0,12 | 12,5 % | -0,22 | 25,0 % | 0,31 |
| pipeline / author-lamii21 | 8 | 12,5 % | -0,08 | 25,0 % | -0,20 | 25,0 % | 0,38 |
| pipeline / blind-Saadblkk | 8 | 75,0 % | 0,47 | 75,0 % | 0,38 | 62,5 % | 0,69 |

| Dossier | author-lamii21 | blind-Saadblkk | pipeline |
|---|---|---|---|
| `CLM-HL-L01` | not_covered / automatic / C-01 | covered / automatic / C-05 | covered / automatic / C-01 C-05 |
| `CLM-HL-L02` | undetermined / human_review / C-04 | covered / automatic / C-01 C-05 | covered / automatic / C-01 C-05 |
| `CLM-HL-L03` | undetermined / human_review / C-05 | covered / automatic / C-01 C-05 | covered / automatic / C-01 C-05 |
| `CLM-HL-L04` | undetermined / human_review / C-04 | covered / automatic / C-01 C-05 | covered / automatic / C-01 C-05 |
| `CLM-HL-L05` | not_covered / automatic / C-03 | undetermined / human_review / C-03 | undetermined / human_review / C-03 |
| `CLM-HL-L06` | undetermined / human_review / C-04 | undetermined / fraud_review / C-04 | covered / automatic / C-01 C-05 |
| `CLM-HL-L07` | undetermined / human_review / C-04 | not_covered / automatic / C-02 | undetermined / human_review / C-04 |
| `CLM-HL-L08` | undetermined / human_review / C-04 | covered / automatic / C-01 C-05 | covered / automatic / C-01 C-05 |

Lecture :

- L'accord entre les deux annotateurs est très faible (κ décision -0,12, κ routage -0,22 : pas mieux que le hasard). Le désaccord porte surtout sur une question : un doute faible (police récente, déclaration tardive, écart de montant, franchise supérieure au devis) justifie-t-il une revue humaine ? lamii21 envoie ces dossiers en revue ; Saadblkk applique la lettre des clauses : couvert, sauf contradiction matérielle (C-04) ou pièce manquante (C-03).
- Le pipeline applique les mêmes règles de priorité que la lecture de Saadblkk : il est d'accord avec lui sur 75,0 % des décisions, avec lamii21 sur 12,5 %.
- Décision automatique du pipeline rejetée par les deux annotateurs : `CLM-HL-L06` (photo de l'avant pour un choc déclaré à l'arrière). Le côté photographié n'est pas déclaré dans le dossier et le système ne le déduit jamais du nom du fichier ; le devis porte sur la zone déclarée. Aucun signal ne se déclenche (D-15) : c'est un vrai manque.
- Avec 8 dossiers d'un seul auteur et un accord négatif, ces labels ne peuvent pas servir de vérité terrain sans arbitrage. Ils montrent deux lectures du contrat, pas une performance. Aucune règle ni aucun seuil n'a été modifié à la suite de cette mesure.

### 5.5 Limite assumée : le test de développement a été vu, nouveau test au gel du code

Le split test de développement a été examiné pendant la construction du banc, et l'agent document a été réécrit en connaissant l'existence de ses gabarits (sans ouvrir les dossiers en échec, D-14). Ses chiffres, ci-dessus, sont donc optimistes : ils sont présentés comme « vus pendant le développement ».

Les chiffres de référence viennent d'un **nouveau split test**, tiré une seule fois au gel du code. Code évalué : commit `7e84fc7`, daté dans `git log` du 9 décembre 2026 à 22:46, heure marocaine (UTC+1) ; split tiré le 9 décembre 2026 à 22:48, heure marocaine (UTC+1). Règles du tirage :

- nouvelle graine, jamais utilisée pendant le développement ;
- au moins deux nouveaux types de perturbations de devis réservés, écrits par Saadblkk, qui n'a pas travaillé sur l'agent document ;
- aucune modification du code ni des seuils après ce tirage ; les chiffres obtenus sont rapportés tels quels, avec les chiffres actuels pour comparaison.

Commande : `make freeze SEED=<nouvelle graine>` (D-16). Elle refuse de s'exécuter avant l'heure du gel, avec la graine de dev ou de test, tant que les deux perturbations ne sont pas écrites, ou si le code n'est pas commité ; le commit évalué est enregistré.

| Split test final | Valeur |
|---|---|
| Graine | 20 261 209 |
| Commit évalué | `7e84fc75ce1a45b4bbefb8463ea269081d5b4db6` |
| Dossiers | 300 |
| Correctement décidés | 93,3 % |
| Correctement décidés, perturbations réservées | 72,2 % |
| Précision des décisions automatiques | 99,2 % |
| Revue fraude : précision / rappel | 1,00 / 0,90 |
| Citations invalides | 0,0 % |

Lecture du test final. Les 19 erreurs dont l'agent document est la première étape fautive viennent des devis qu'il ne sait pas lire : montant en toutes lettres (`estimate_letter_amount_in_words`, nouvelle au gel : 8,3 % de 12 dossiers correctement décidés) et devis en anglais (`estimate_english` : 11,1 % de 9). L'autre perturbation nouvelle, tableau HT avec date de signature (`estimate_ht_table_signed_date`), est lue : 100,0 % de 17. Ces échecs sont sûrs : le dossier part en revue humaine (`extraction_failed`), jamais en décision automatique. Les dossiers sans perturbation sont tous correctement décidés (100,0 % de 182). Une seule décision automatique est fausse (section 4.4).

Exemples d'erreurs du split final, avec leurs traces : `results/error_examples-final.md`.

### 5.6 Incertitude des mesures : intervalles de confiance par bootstrap

Un taux mesuré sur 300 dossiers bouge d'un tirage à l'autre. Pour chaque métrique principale, `python -m vericlaim.eval.bootstrap --split <test|final>` rééchantillonne les dossiers avec remise (2 000 tirages, graine 42), recalcule la métrique avec le même code que le banc et garde les centiles 2,5 et 97,5 : un intervalle de confiance à 95 %.

| Métrique | Test (vu pendant le développement) | Test final (gel) |
|---|---|---|
| Correctement décidés | 95,3 % [93,0 % ; 97,7 %] | 93,3 % [90,3 % ; 96,0 %] |
| Routage correct | 95,3 % [93,0 % ; 97,7 %] | 93,3 % [90,3 % ; 96,0 %] |
| Précision des décisions automatiques | 97,7 % [95,0 % ; 100,0 %] | 99,2 % [97,5 % ; 100,0 %] |
| Taux de revue humaine | 55,7 % [50,0 % ; 61,0 %] | 56,0 % [50,3 % ; 61,3 %] |
| Citations requises présentes | 96,2 % [93,7 % ; 98,4 %] | 94,5 % [91,6 % ; 97,1 %] |
| Précision de la revue fraude | 100,0 % [100,0 % ; 100,0 %], au moins 92,7 % (règle de trois, n = 41) | 100,0 % [100,0 % ; 100,0 %], au moins 93,5 % (règle de trois, n = 46) |
| Rappel de la revue fraude | 89,1 % [79,3 % ; 97,7 %] | 90,2 % [81,4 % ; 97,8 %] |
| AUC du score de fraude | 0,95 [0,90 ; 0,99] | 0,97 [0,93 ; 1,00] |

Lecture :

- L'intervalle ne mesure que l'aléa du tirage des dossiers dans **notre** générateur. Il ne dit pas comment le système se comporterait sur de vrais dossiers, dont la distribution est différente.
- Quand une précision n'a aucune erreur, le bootstrap donne un intervalle réduit à 100 %, ce qui ne prouve pas l'absence d'erreur. La **règle de trois** donne alors une borne basse à 95 % de 1 − 3/n, où n est le nombre de décisions concernées.
- Les perturbations réservées comptent peu de dossiers chacune : leurs taux, au tableau 5.2, sont beaucoup plus incertains que les taux globaux.
