# Équipe TwinNeurons

Deux membres : **lamii21** et **Saadblkk**. L'historique Git du dépôt fait foi pour le détail des contributions (`git log --format='%an %s'`) ; chaque décision technique de [DECISIONS.md](DECISIONS.md) indique son auteur.

## Répartition

| Domaine | Responsable | Fichiers principaux |
|---|---|---|
| Premier pipeline de bout en bout (toutes les étapes, 4 cas officiels) | lamii21 | premier jet de `src/vericlaim/`, repris ensuite par domaine |
| Contrats de données partagés | les deux, par accord | `schemas.py` (migration : lamii21) |
| Intake, normalisation, validation | lamii21 | `intake.py`, `zones.py` |
| Agents formulaire, document, image | lamii21 | `agents/` |
| Modèle image VehiDE (Kaggle, ONNX) | lamii21 | `vision/`, `notebooks/`, `scripts/` |
| Signaux de fraude, historique, cohérence de zone | lamii21 | `fraud.py`, `history.py` |
| Banc d'évaluation, générateur, splits, figures | lamii21 | `eval/` |
| Recherche de clauses (BM25, hybride) | Saadblkk | `contract.py` |
| Auditeur de cohérence | Saadblkk | `consistency.py` |
| Arbitre aveugle, validateur de citations, routage | Saadblkk | `arbiter.py`, `citations.py`, `router.py` |
| Orchestrateur, lettres, reformulation par LLM local | Saadblkk | `pipeline.py`, `letter.py`, `explain.py` |
| Humain dans la boucle, démonstration | Saadblkk | `review.py`, `app/` |
| Lanceur de tâches, architecture, rapport PDF, script de démo | Saadblkk | `tasks.py`, `Makefile`, `docs/ARCHITECTURE.md`, `report.py`, `docs/DEMO.md` |
| Cas écrits à la main | chacun ses dossiers, étiquetés à l'aveugle par l'autre | `data/hand-labelled/` |

## Façon de travailler

- **Branches** : une branche d'équipe toujours fonctionnelle, `BRANCH_TwinNeurons`, et des branches personnelles courtes (`lamii21/<sujet>`, `Saadblkk/<sujet>`), fusionnées avec `--no-ff` quand les tests passent, pour que l'historique montre qui a fait quoi. Jamais de réécriture de l'historique partagé.
- **Propriété des fichiers** : chacun modifie ses fichiers ; une modification chez l'autre est d'abord proposée. Exemple : lamii21 a proposé dans D-15 d'ajouter `zone_mismatch` aux contradictions mineures de l'auditeur de cohérence ; Saadblkk l'a intégré, et c'est ce test d'intégration qui a révélé un défaut de l'arbitre (une phrase de revue fraude qui ne citait pas la valeur de la preuve), corrigé sans changer aucune métrique.
- **Interfaces d'abord** : l'arbitre ne dépend que de l'EvidenceStore et des clauses retrouvées ; chaque agent ne fait qu'écrire des preuves. Les deux moitiés du système ont donc pu avancer en parallèle.
- **Décisions tracées** : chaque choix important a une entrée dans [DECISIONS.md](DECISIONS.md) (contexte, options, décision, preuve, auteur), y compris les expériences rejetées et les limites.
- **Indépendance de la mesure** : les labels des cas écrits à la main sont posés par des humains, avec pré-enregistrement de l'empreinte des labels de l'auteur avant l'étiquetage à l'aveugle par l'autre membre (D-11). Aucun réglage sur le split test.
- **Suivi** : [JOURNAL.md](JOURNAL.md), une entrée datée par étape, avec ce qui a échoué et pourquoi.
