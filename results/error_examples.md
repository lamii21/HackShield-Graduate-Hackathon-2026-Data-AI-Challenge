# Exemples d'erreurs : split test

<!-- Généré par python -m vericlaim.eval.error_analysis : ne pas éditer. -->

Dossiers évalués : 300. Source : `results/eval/test-cases.json`. Chaque exemple est rejoué dans le pipeline ; sa trace complète est enregistrée dans `results/traces/<claim_id>.json` et son identifiant (`run_id`) est indiqué.

Ce document décrit des erreurs ; il ne sert jamais à modifier une règle ou un seuil (réglage sur le split dev uniquement, `make tune`).

| Catégorie | Dossiers |
|---|---|
| Décisions correctes | 286 |
| Décisions automatiques fausses | 3 |
| Revue fraude : faux positifs | 0 |
| Revue fraude : faux négatifs | 5 |
| Échecs sûrs (envoyés à une personne) | 11 |

Exemples de décisions correctes montrés : 6.

## Décisions correctes

Décision et routage conformes aux labels ; quelques dossiers par routage attendu.

### CLM-GEN-TEST-0001

- Trace : `fb15b2044881` ([results/traces/CLM-GEN-TEST-0001.json](traces/CLM-GEN-TEST-0001.json))
- Scénario : `covered_clean` ; perturbation : malformed_date
- Attendu : undetermined / human_review ; obtenu : undetermined / human_review (règle `R0-invalid-input`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : invalid_input
- Étapes non nominales dans la trace : intake: error

### CLM-GEN-TEST-0002

- Trace : `b8e38666dbf6` ([results/traces/CLM-GEN-TEST-0002.json](traces/CLM-GEN-TEST-0002.json))
- Scénario : `excluded_mechanical` ; perturbation : aucune
- Attendu : not_covered / automatic ; obtenu : not_covered / automatic (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun

### CLM-GEN-TEST-0003

- Trace : `4671df656af4` ([results/traces/CLM-GEN-TEST-0003.json](traces/CLM-GEN-TEST-0003.json))
- Scénario : `covered_clean` ; perturbation : aucune
- Attendu : covered / automatic ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun

### CLM-GEN-TEST-0005

- Trace : `c1dfd55d3d76` ([results/traces/CLM-GEN-TEST-0005.json](traces/CLM-GEN-TEST-0005.json))
- Scénario : `ambiguous_no_visible_damage` ; perturbation : estimate_layout_variant (réservée au test)
- Attendu : undetermined / human_review ; obtenu : undetermined / human_review (règle `R6-human-review`)
- Score de fraude : 0.2775 (low) ; signaux : `severity_mismatch`, `declared_damage_not_visible`

### CLM-GEN-TEST-0007

- Trace : `44401e7f0840` ([results/traces/CLM-GEN-TEST-0007.json](traces/CLM-GEN-TEST-0007.json))
- Scénario : `fraud_amount_inflated` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : undetermined / fraud_review (règle `R5-fraud-review`)
- Score de fraude : 0.6 (high) ; signaux : `amount_mismatch`

### CLM-GEN-TEST-0019

- Trace : `7123567c5a12` ([results/traces/CLM-GEN-TEST-0019.json](traces/CLM-GEN-TEST-0019.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : undetermined / fraud_review (règle `R5-fraud-review`)
- Score de fraude : 0.6 (high) ; signaux : `estimate_before_incident`


## Décisions automatiques fausses

Décidées sans intervention humaine alors que le résultat attendu est différent : l'erreur la plus coûteuse.

### CLM-GEN-TEST-0158

- Trace : `9917ac262e93` ([results/traces/CLM-GEN-TEST-0158.json](traces/CLM-GEN-TEST-0158.json))
- Scénario : `fraud_amount_inflated` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']

### CLM-GEN-TEST-0178

- Trace : `6bb04fab5398` ([results/traces/CLM-GEN-TEST-0178.json](traces/CLM-GEN-TEST-0178.json))
- Scénario : `fraud_amount_inflated` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']

### CLM-GEN-TEST-0261

- Trace : `62a7323ee029` ([results/traces/CLM-GEN-TEST-0261.json](traces/CLM-GEN-TEST-0261.json))
- Scénario : `ambiguous_no_visible_damage` ; perturbation : red_vehicle (réservée au test)
- Attendu : undetermined / human_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `image_agent`
- Écart `image_agent` : photo-rear.svg: got 'severe', expected 'none' ; photo-side.svg: got 'severe', expected 'none'
- Écart `fraud_consistency` : minor signals: got [], expected ['declared_damage_not_visible']


## Revue fraude : faux positifs

Envoyés en revue fraude alors que le routage attendu est un autre : un assuré de bonne foi est retardé et soupçonné.

Aucun dossier dans cette catégorie.

## Revue fraude : faux négatifs

Attendus en revue fraude, envoyés ailleurs.

### CLM-GEN-TEST-0063

- Trace : `2e4c4eca5059` ([results/traces/CLM-GEN-TEST-0063.json](traces/CLM-GEN-TEST-0063.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5604.0
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0124

- Trace : `89b5e18c3114` ([results/traces/CLM-GEN-TEST-0124.json](traces/CLM-GEN-TEST-0124.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5234.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0158

- Trace : `9917ac262e93` ([results/traces/CLM-GEN-TEST-0158.json](traces/CLM-GEN-TEST-0158.json))
- Scénario : `fraud_amount_inflated` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']

### CLM-GEN-TEST-0178

- Trace : `6bb04fab5398` ([results/traces/CLM-GEN-TEST-0178.json](traces/CLM-GEN-TEST-0178.json))
- Scénario : `fraud_amount_inflated` ; perturbation : aucune
- Attendu : undetermined / fraud_review ; obtenu : covered / automatic (règle `R7-covered`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- Première étape fautive : `fraud_consistency`
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']

### CLM-GEN-TEST-0179

- Trace : `53f7e240d3a4` ([results/traces/CLM-GEN-TEST-0179.json](traces/CLM-GEN-TEST-0179.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5739.0
- Étapes non nominales dans la trace : document_agent: error


## Échecs sûrs (envoyés à une personne)

Mal décidés, mais routés vers une revue humaine au lieu d'une décision automatique.

### CLM-GEN-TEST-0004

- Trace : `6d26219d8a8b` ([results/traces/CLM-GEN-TEST-0004.json](traces/CLM-GEN-TEST-0004.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 1441.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-TEST-0063

- Trace : `2e4c4eca5059` ([results/traces/CLM-GEN-TEST-0063.json](traces/CLM-GEN-TEST-0063.json))
- Scénario : `fraud_amount_inflated` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5604.0
- Écart `fraud_consistency` : material signals: got [], expected ['amount_mismatch']
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0124

- Trace : `89b5e18c3114` ([results/traces/CLM-GEN-TEST-0124.json](traces/CLM-GEN-TEST-0124.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5234.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0132

- Trace : `9535b2b179c9` ([results/traces/CLM-GEN-TEST-0132.json](traces/CLM-GEN-TEST-0132.json))
- Scénario : `covered_weak_signals` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.1 (unknown) ; signaux : `recent_policy`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 3245.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0153

- Trace : `1bd57f384961` ([results/traces/CLM-GEN-TEST-0153.json](traces/CLM-GEN-TEST-0153.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 731.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0179

- Trace : `53f7e240d3a4` ([results/traces/CLM-GEN-TEST-0179.json](traces/CLM-GEN-TEST-0179.json))
- Scénario : `fraud_estimate_before_incident` ; perturbation : estimate_english (réservée au test)
- Attendu : undetermined / fraud_review ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.6 (unknown) ; signaux : `estimate_before_incident`
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 5739.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0201

- Trace : `8eb46acb46c4` ([results/traces/CLM-GEN-TEST-0201.json](traces/CLM-GEN-TEST-0201.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 11242.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0231

- Trace : `a0aa846c7fca` ([results/traces/CLM-GEN-TEST-0231.json](traces/CLM-GEN-TEST-0231.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 3396.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-TEST-0267

- Trace : `d73616aab48b` ([results/traces/CLM-GEN-TEST-0267.json](traces/CLM-GEN-TEST-0267.json))
- Scénario : `excluded_mechanical` ; perturbation : estimate_english (réservée au test)
- Attendu : not_covered / automatic ; obtenu : not_covered / human_review (règle `R2-exclusion`)
- Score de fraude : 0.0 (low) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 2117.0
- Étapes non nominales dans la trace : document_agent: error, routing: warning

### CLM-GEN-TEST-0285

- Trace : `047f67bbb655` ([results/traces/CLM-GEN-TEST-0285.json](traces/CLM-GEN-TEST-0285.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 8463.0
- Étapes non nominales dans la trace : document_agent: error

### CLM-GEN-TEST-0299

- Trace : `d92725136fe2` ([results/traces/CLM-GEN-TEST-0299.json](traces/CLM-GEN-TEST-0299.json))
- Scénario : `covered_clean` ; perturbation : estimate_english (réservée au test)
- Attendu : covered / automatic ; obtenu : undetermined / human_review (règle `R4-missing-evidence`)
- Score de fraude : 0.0 (unknown) ; signaux : aucun
- États nommés : extraction_failed
- Première étape fautive : `document_agent`
- Écart `document_agent` : estimate_amount: got None, expected 6794.0
- Étapes non nominales dans la trace : document_agent: error
