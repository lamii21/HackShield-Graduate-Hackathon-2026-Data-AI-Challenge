# Exemples d'erreurs : split final

<!-- Généré par python -m vericlaim.eval.error_analysis : ne pas éditer. -->

Dossiers évalués : 300. Source : `results/eval/final-cases.json`. Chaque exemple est rejoué dans le pipeline ; sa trace complète est enregistrée dans `results/traces/<claim_id>.json` et son identifiant (`run_id`) est indiqué.

Ce document décrit des erreurs ; il ne sert jamais à modifier une règle ou un seuil (réglage sur le split dev uniquement, `make tune`).

| Catégorie | Dossiers |
|---|---|
| Décisions correctes | 280 |
| Décisions automatiques fausses | 1 |
| Revue fraude : faux positifs | 0 |
| Revue fraude : faux négatifs | 5 |
| Échecs sûrs (envoyés à une personne) | 19 |

Exemples de décisions correctes montrés : 6.

## Décisions correctes

Décision et routage conformes aux labels ; quelques dossiers par routage attendu.

### CLM-GEN-FINAL-0001

- Trace : `f66e8b4ab49c` ([results/traces/CLM-GEN-FINAL-0001.json](traces/CLM-GEN-FINAL-0001.json))
- Scénario : `covered_clean` ; perturbation : aucune
- Attendu : covered / automatic ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun

### CLM-GEN-FINAL-0002

- Trace : `ace785ea7113` ([results/traces/CLM-GEN-FINAL-0002.json](traces/CLM-GEN-FINAL-0002.json))
- Scénario : `covered_clean` ; perturbation : aucune
- Attendu : covered / automatic ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun

### CLM-GEN-FINAL-0003

- Trace : `951a747eb113` ([results/traces/CLM-GEN-FINAL-0003.json](traces/CLM-GEN-FINAL-0003.json))
- Scénario : `fraud_combined` ; perturbation : red_vehicle (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / fraud_review (règle `R5-fraud-review`)
- Score de fraude : 0.6 (high) ; signaux : `estimate_before_incident`, `amount_mismatch`, `recent_policy`
- Écart `image_agent` : photo-side.svg: got 'severe', expected 'none'

### CLM-GEN-FINAL-0004

- Trace : `691d61d8a2c8` ([results/traces/CLM-GEN-FINAL-0004.json](traces/CLM-GEN-FINAL-0004.json))
- Scénario : `outside_period` ; perturbation : blank_photos
- Attendu : not_covered / human_review ; obtenu : not_covered / human_review (règle `R3-outside-period`)
- Score de fraude : 0.3 (medium) ; signaux : `incident_outside_policy_period`
- États nommés : low_quality
- Étapes non nominales dans la trace : image_agent: error, routing: warning

### CLM-GEN-FINAL-0006

- Trace : `7ccebe3f9b65` ([results/traces/CLM-GEN-FINAL-0006.json](traces/CLM-GEN-FINAL-0006.json))
- Scénario : `ambiguous_no_visible_damage` ; perturbation : estimate_ht_table_signed_date (réservée au test)
- Attendu : undetermined / human_review ; obtenu : undetermined / human_review (règle `R6-human-review`)
- Score de fraude : 0.15 (low) ; signaux : `declared_damage_not_visible`

### CLM-GEN-FINAL-0008

- Trace : `59e1a38f6a37` ([results/traces/CLM-GEN-FINAL-0008.json](traces/CLM-GEN-FINAL-0008.json))
- Scénario : `fraud_combined` ; perturbation : estimate_ht_table_signed_date (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / fraud_review (règle `R5-fraud-review`)
- Score de fraude : 0.6519 (high) ; signaux : `estimate_before_incident`, `amount_mismatch`, `severity_mismatch`, `recent_policy`


## Décisions automatiques fausses

Décidées sans intervention humaine alors que le résultat attendu est différent : l'erreur la plus coûteuse.

### CLM-GEN-FINAL-0160

- Trace : `84897f9b5fa1` ([results/traces/CLM-GEN-FINAL-0160.json](traces/CLM-GEN-FINAL-0160.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_layout_variant (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']


## Revue fraude : faux positifs

Envoyés en revue fraude alors que le routage attendu est un autre : un assuré de bonne foi est retardé et soupçonné.

Aucun dossier dans cette catégorie.

## Revue fraude : faux négatifs

Attendus en revue fraude, envoyés ailleurs.

### CLM-GEN-FINAL-0016

- Trace : `cb810ef7368a` ([results/traces/CLM-GEN-FINAL-0016.json](traces/CLM-GEN-FINAL-0016.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 322.0
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0101

- Trace : `ba8256554b4d` ([results/traces/CLM-GEN-FINAL-0101.json](traces/CLM-GEN-FINAL-0101.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 727.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0151

- Trace : `7ffea2a406c1` ([results/traces/CLM-GEN-FINAL-0151.json](traces/CLM-GEN-FINAL-0151.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 405.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0160

- Trace : `84897f9b5fa1` ([results/traces/CLM-GEN-FINAL-0160.json](traces/CLM-GEN-FINAL-0160.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_layout_variant (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']

### CLM-GEN-FINAL-0250

- Trace : `923bdd737cbb` ([results/traces/CLM-GEN-FINAL-0250.json](traces/CLM-GEN-FINAL-0250.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 11572.0
- Étapes non nominales dans la trace : document_agent: error


## Échecs sûrs (envoyés à une personne)

Mal décidés, mais routés vers une revue humaine au lieu d'une décision automatique.

### CLM-GEN-FINAL-0016

- Trace : `cb810ef7368a` ([results/traces/CLM-GEN-FINAL-0016.json](traces/CLM-GEN-FINAL-0016.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 322.0
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0020

- Trace : `08f574885ccc` ([results/traces/CLM-GEN-FINAL-0020.json](traces/CLM-GEN-FINAL-0020.json))
- Scénario : `covered_clean` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 428.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0031

- Trace : `26b49453736b` ([results/traces/CLM-GEN-FINAL-0031.json](traces/CLM-GEN-FINAL-0031.json))
- Scénario : `covered_clean` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 3652.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0046

- Trace : `030208559d87` ([results/traces/CLM-GEN-FINAL-0046.json](traces/CLM-GEN-FINAL-0046.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 3752.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0048

- Trace : `011a7bb83ddf` ([results/traces/CLM-GEN-FINAL-0048.json](traces/CLM-GEN-FINAL-0048.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 470.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0055

- Trace : `ca7b518d932c` ([results/traces/CLM-GEN-FINAL-0055.json](traces/CLM-GEN-FINAL-0055.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 4084.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0085

- Trace : `0551daff399e` ([results/traces/CLM-GEN-FINAL-0085.json](traces/CLM-GEN-FINAL-0085.json))
- Scénario : `covered_clean` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 9334.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0101

- Trace : `ba8256554b4d` ([results/traces/CLM-GEN-FINAL-0101.json](traces/CLM-GEN-FINAL-0101.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 727.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0119

- Trace : `fc4a86516425` ([results/traces/CLM-GEN-FINAL-0119.json](traces/CLM-GEN-FINAL-0119.json))
- Scénario : `covered_clean` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 724.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0120

- Trace : `ed3a1555bb6c` ([results/traces/CLM-GEN-FINAL-0120.json](traces/CLM-GEN-FINAL-0120.json))
- Scénario : `outside_period` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R3-outside-period`)
- Score de fraude : 0.3 (medium) ; signaux : `incident_outside_policy_period`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 281.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0151

- Trace : `7ffea2a406c1` ([results/traces/CLM-GEN-FINAL-0151.json](traces/CLM-GEN-FINAL-0151.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 405.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0167

- Trace : `b96036322815` ([results/traces/CLM-GEN-FINAL-0167.json](traces/CLM-GEN-FINAL-0167.json))
- Scénario : `covered_weak_signals` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.1 (unknown) ; signaux : `recent_policy`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 7001.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0190

- Trace : `59be3f6c66f9` ([results/traces/CLM-GEN-FINAL-0190.json](traces/CLM-GEN-FINAL-0190.json))
- Scénario : `covered_clean` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 652.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0216

- Trace : `32b39794ad6c` ([results/traces/CLM-GEN-FINAL-0216.json](traces/CLM-GEN-FINAL-0216.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 1376.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0250

- Trace : `923bdd737cbb` ([results/traces/CLM-GEN-FINAL-0250.json](traces/CLM-GEN-FINAL-0250.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 11572.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0261

- Trace : `bc2c0014cdeb` ([results/traces/CLM-GEN-FINAL-0261.json](traces/CLM-GEN-FINAL-0261.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_letter_amount_in_words (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 1413.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0271

- Trace : `35149c02041e` ([results/traces/CLM-GEN-FINAL-0271.json](traces/CLM-GEN-FINAL-0271.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 852.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-FINAL-0273

- Trace : `d8e702a8ab69` ([results/traces/CLM-GEN-FINAL-0273.json](traces/CLM-GEN-FINAL-0273.json))
- Scénario : `outside_period` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R3-outside-period`)
- Score de fraude : 0.3 (medium) ; signaux : `incident_outside_policy_period`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 6439.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-FINAL-0274

- Trace : `a8c26dd5ecba` ([results/traces/CLM-GEN-FINAL-0274.json](traces/CLM-GEN-FINAL-0274.json))
- Scénario : `covered_weak_signals` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.19 (unknown) ; signaux : `recent_policy`, `late_report`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 634.0
- Étapes non nominales dans la trace : document_agent: error
