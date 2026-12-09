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
| AUC du score de fraude | 0,98 | 0,94 |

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

Sur le split test actuel, les erreurs de l'agent document viennent toutes du gabarit de devis en anglais réservé au test : 14 dossiers, 21,4 % correctement décidés. Ces dossiers n'ont pas été examinés, pour ne pas régler l'agent sur le test.

### 5.4 Cas étiquetés à la main : étiquetage croisé à l'aveugle (D-11)

Objectif : des labels posés par des personnes, sur des situations que nos gabarits ne couvrent pas (bris de glace, franchise supérieure au devis, déclaration tardive, vol sans pièce, photo du mauvais côté, panne déclarée en collision...).

1. Chaque membre écrit ses dossiers et ses labels.
2. **Pré-enregistrement** : l'empreinte SHA-256 du fichier de labels d'auteur est versionnée avant le fichier lui-même.
3. L'autre membre étiquette à l'aveugle, à partir des seules pièces, comme un gestionnaire ; sa feuille est versionnée.
4. Les labels d'auteur sont publiés ; l'outil vérifie qu'ils correspondent toujours à l'empreinte pré-enregistrée.
5. `python -m vericlaim.eval.handlabel agree` calcule le taux d'accord et le **kappa de Cohen** (décision, routage, citations requises) dans `results/hand-labelled-agreement.json`.
6. Les désaccords sont arbitrés à deux, avec la raison notée ; `make eval` mesure le pipeline sur les labels arbitrés.

Biais connu : le dossier `CLM-HL-L06` a inspiré la règle de cohérence de zone (D-15) ; il ne compte pas comme preuve indépendante de son efficacité.

### 5.5 Limite assumée : le test actuel a été vu, nouveau test au gel du code

Le split test actuel a été examiné pendant la construction du banc, et l'agent document a été réécrit en connaissant l'existence de ses gabarits (sans ouvrir les dossiers en échec, D-14). Les chiffres de test ci-dessus sont donc optimistes.

La mesure finale se fera au gel du code sur un **nouveau split test** :

- nouvelle graine, jamais utilisée pendant le développement ;
- au moins deux nouveaux types de perturbations de devis réservés, écrits par Saadblkk, qui n'a pas travaillé sur l'agent document ;
- aucune modification du code ni des seuils après ce tirage ; les chiffres obtenus sont rapportés tels quels, avec les chiffres actuels pour comparaison.

Commande : `make freeze SEED=<nouvelle graine>` (D-16). Elle refuse de s'exécuter avant l'heure du gel, avec la graine de dev ou de test, tant que les deux perturbations ne sont pas écrites, ou si le code n'est pas commité ; le commit évalué est enregistré.

| Split test final | Valeur |
|---|---|
| Graine | _(à compléter après le gel du code)_ |
| Commit évalué | `_(à compléter après le gel du code)_` |
| Dossiers | _(à compléter après le gel du code)_ |
| Correctement décidés | _(à compléter après le gel du code)_ |
| Correctement décidés, perturbations réservées | _(à compléter après le gel du code)_ |
| Précision des décisions automatiques | _(à compléter après le gel du code)_ |
| Revue fraude : précision / rappel | _(à compléter après le gel du code)_ / _(à compléter après le gel du code)_ |
| Citations invalides | _(à compléter après le gel du code)_ |

Exemples d'erreurs du split final, avec leurs traces : `results/error_examples-final.md`.
