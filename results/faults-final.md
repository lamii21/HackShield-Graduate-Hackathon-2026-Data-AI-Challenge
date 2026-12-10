# Pannes simulées sur le test final gelé

Test final : 300 dossiers, graine 20261209, code gelé au commit 7e84fc75ce1a45b4bbefb8463ea269081d5b4db6. Un agent est remplacé par une fonction qui lève une exception ; la gestion d'erreurs du pipeline en fait un état `extraction_failed`. Aucune règle ni aucun seuil n'est modifié.

| Panne | Dossiers corrects | Automatiques | Précision des automatiques | Paiements automatiques à tort |
|---|---|---|---|---|
| aucune panne (référence) | 93,3 % | 132 | 99,2 % | **1** |
| agent formulaire en panne | 32,3 % | 0 | - | **0** |
| agent devis en panne | 33,3 % | 0 | - | **0** |
| agent photos en panne | 33,3 % | 0 | - | **0** |

Contrôle : la ligne sans panne reproduit le test final gelé dossier par dossier (300 décisions et routages identiques).

Lecture : quand un agent est en panne, la précision globale baisse **volontairement** : les dossiers qui auraient été réglés automatiquement partent en revue humaine. La colonne qui compte est la dernière : aucun dossier ne doit être payé automatiquement à tort.
