# Cas étiquetés à la main

Ces dossiers sont écrits à la main par l'équipe, en dehors du générateur. Ils servent à vérifier le système sur des situations que nos gabarits ne couvrent pas, avec des labels posés par des personnes et non déduits des règles. Toutes les données sont fictives.

## Contenu

- `claims.json`, `policies.json` : dossiers au même format que `data/synthetic-dataset/` ; pièces jointes dans `files/<claim_id>/`.
- `authors.json` : auteur de chaque dossier (`CLM-HL-L..` : lamii21, `CLM-HL-S..` : Saadblkk).
- `labels/author-<login>.csv` : labels de l'auteur. Son empreinte `labels/author-<login>.sha256` est versionnée **avant** le fichier lui-même.
- `labels/blind-<login>.csv` : labels posés à l'aveugle par l'autre membre.
- `labels/final.csv` : labels arbitrés, utilisés par `make eval`.
- `sheets/blind-<login>.csv` : feuille vide à remplir par le correcteur à l'aveugle.

Le pipeline ne lit jamais `labels/`.

## Protocole

1. **Écrire ses dossiers.** Ajouter le dossier dans `claims.json` et la police dans `policies.json`, les pièces dans `files/<claim_id>/` et l'auteur dans `authors.json`. Écrire ses labels dans `labels/author-<login>.csv`.
2. **Pré-enregistrer ses labels.** `python -m vericlaim.eval.handlabel hash --author <login>` écrit l'empreinte SHA-256 du fichier. On versionne l'empreinte, pas encore le fichier de labels.
3. **Étiqueter à l'aveugle les dossiers de l'autre**, sans ouvrir `labels/`, à partir des seules pièces du dossier, comme un gestionnaire. `python -m vericlaim.eval.handlabel sheet --labeller <login>` crée la feuille vide. Une fois remplie, elle est enregistrée sous `labels/blind-<login>.csv` et versionnée.
4. **Publier les labels d'auteur**, une fois les labels à l'aveugle versionnés. `agree` vérifie que le fichier correspond toujours à l'empreinte pré-enregistrée.
5. **Mesurer l'accord.** `python -m vericlaim.eval.handlabel agree` donne le taux d'accord et le kappa de Cohen (décision, routage, citations requises) dans `results/hand-labelled-agreement.json`, liste les désaccords et crée un brouillon de `labels/final.csv` : les cas d'accord y sont recopiés, les désaccords restent vides.
6. **Arbitrer.** Les deux auteurs remplissent ensemble les lignes vides de `final.csv`, en notant la raison dans `notes`. `make eval` mesure alors le pipeline sur ces labels.

## Format des labels

| Colonne | Valeurs |
|---|---|
| `claim_id` | identifiant du dossier |
| `decision` | `covered`, `not_covered`, `undetermined` |
| `route` | `automatic`, `human_review`, `fraud_review` |
| `required_citations` | clauses indispensables séparées par des espaces (`C-01 C-05`), vide si aucune |
| `eligible_amount_eur` | montant éligible si couvert, sinon vide |
| `notes` | justification courte |

Une revue fraude n'est jamais une accusation de fraude (clause C-04).

## État au 9 décembre

Seuls les dossiers `CLM-HL-L01` à `L08` (lamii21) ont été étiquetés par les deux membres ; les dossiers `CLM-HL-S..` n'ont pas été écrits. L'empreinte de `author-lamii21.csv` a été versionnée après `blind-Saadblkk.csv`. Les désaccords n'ont pas été arbitrés : pas de `final.csv`. Accord et comparaison au pipeline : `python -m vericlaim.eval.handlabel agree --no-final-draft` et [D-11](../../docs/DECISIONS.md).
