# Script de démonstration (7 minutes)

Lancement : `python tasks.py demo` (ou `make demo`), puis ouvrir http://localhost:8501. Tout tourne hors ligne, sans téléchargement. Les résultats affichés ci-dessous sont ceux du pipeline sur les données du dépôt ; ils sont recalculés en direct pendant la démo.

> Les 4 cas officiels sont des données de **développement** (labels visibles). Ils servent à montrer le fonctionnement, pas à mesurer la performance : les chiffres de performance viennent du split test (onglet « Évaluation »).

## 0. Ouverture (30 s)

Une phrase : *VeriClaim lit le formulaire, le devis et les photos d'un sinistre auto, écrit des preuves structurées, et un arbitre aveugle décide en citant chaque preuve et chaque clause ; une citation invalide fait rejeter la décision.*

Montrer la barre latérale : choix du dossier, choix d'un cas dégradé, panneau « À propos du modèle ».

## 1. Cas normal : CLM-SYN-001 (1 min 30)

Page **Dossier**, dossier `CLM-SYN-001`.

- En-tête : **covered**, routage **automatique**, score de risque 0, **montant éligible 1550 EUR** (devis 1850 − franchise 300, clause C-05). Règle `R7-covered`.
- Phrases de l'arbitre : ouvrir « Citations » sous chaque phrase → chaque `ev-...` affiche sa source, sa confiance et ce qu'elle dit ; chaque clause affiche son texte.
- Ligne sous les phrases : 100 % de citations valides, 1 tentative, 0 sortie rejetée.
- Onglet **EvidenceStore** : la preuve `ev-image-damage-left-side` (dommage détecté, gravité « moderate », détecteur `heuristic-colour-v1`). Le texte `<title>` / `<desc>` du SVG a été retiré avant l'analyse (D-08) : le détecteur ne voit que les pixels du dessin. La preuve indique toujours le détecteur réellement utilisé (`yolo-vehide-onnx` quand le modèle VehiDE est activé).
- Onglet **Étapes** : les 3 agents ont tourné en parallèle, durée de chaque étape. Onglet **Clauses** : clauses retrouvées par thème avec leur score. Onglet **Trace** : télécharger la trace JSON.

Message : *la décision est automatique parce qu'aucune étape n'a signalé de problème et que toutes les preuves concordent.*

## 2. Cas suspect : CLM-SYN-003 (2 min)

- En-tête : **undetermined**, routage **revue fraude**, score 0,77 (risque élevé). Règle `R5-fraud-review`.
- Onglet **Signaux de fraude** : devis du 2026-11-18 **antérieur** à l'incident du 2026-11-25 ; montant déclaré 9800 EUR contre 1850 EUR au devis (×5,3) ; gravité déclarée « severe » contre « moderate » observée ; police souscrite peu avant l'incident ; photo déjà fournie dans un dossier antérieur. Chaque signal a un poids, une contribution au score et ses preuves.
- Lecture du score (D-05) : combinaison « noisy-OR » de poids a priori, `1 - Π(1 - poids)`, donc lisible signal par signal. Trois signaux sont **matériels** au sens de la clause C-04 (devis antérieur, montant, photo déjà fournie), deux sont **mineurs** (gravité, police récente) : un signal mineur seul ne peut pas envoyer un dossier en revue fraude. La revue fraude vient d'une contradiction matérielle ou d'un risque élevé (règle R5).
- Onglet **EvidenceStore** : cohérence **inconsistent**, avec la liste des conflits entre modalités.
- Onglet **Projet de lettre** : la lettre au client annonce un examen, **sans parler de fraude**.

Message : *un score élevé déclenche une revue, jamais une accusation (clause C-04). La décision reste « indéterminée » jusqu'à ce qu'un humain tranche.*

## 3. Cas dégradé (1 min)

Barre latérale : dossier `CLM-SYN-001`, cas dégradé **« devis illisible (fichier corrompu) »**.

- L'agent document signale `extraction_failed` (encadré d'avertissement), le montant manque : règle `R4-missing-evidence`, **revue humaine**, risque `unknown` (clause C-03 : une pièce manquante ne prouve pas une fraude).
- Variante à montrer si le temps le permet : **« pièce jointe absente du disque »** → la proposition reste « covered », mais la règle de sécurité la fait passer en revue humaine (`invalid_input`), avec la pièce en cause dans l'explication.

Message : *chaque échec devient un état nommé, le pipeline va toujours jusqu'au bout, et une décision n'est jamais automatique après une erreur.*

## 4. Humain dans la boucle (1 min)

Page **Portail de revue** : `CLM-SYN-003` (revue fraude) puis `CLM-SYN-002` (revue humaine) attendent.

- Ouvrir `CLM-SYN-002` : photo sans dommage visible et devis absent. Choisir « Demander des pièces », saisir un nom de gestionnaire, enregistrer.
- Le dossier passe dans « Dossiers revus » : la décision du gestionnaire est ajoutée à la trace (étape `human_review`), à côté de la proposition du système. Montrer qu'une modification sans commentaire est refusée.

## 5. Évaluation (1 min)

Page **Évaluation** :

- tableau dev / test : dossiers correctement décidés, précision des décisions automatiques, taux de revue humaine, **0 % de citations invalides** ;
- onglet Fraude : précision, rappel, et les **revues fraude manquées**, avec l'étape du pipeline en cause ;
- onglet Routage et erreurs : erreurs par étape, exactitude par perturbation, dont celles **réservées au test** ;
- onglet Recherche de clauses : BM25, dense et hybride sur des requêtes reformulées.

D'où viennent ces chiffres (banc d'évaluation, D-10) : un générateur avec graine tire un scénario latent (sinistre couvert, exclusion, pièce manquante, devis antidaté, montant gonflé...), produit les pièces d'un assuré, et déduit le label des règles du contrat, jamais de la sortie du pipeline. 200 dossiers dev pour régler, 300 dossiers test pour mesurer. Chaque erreur est attribuée à la première étape fautive. Exemples réels, chacun avec sa trace : `results/error_examples.md`. Le test actuel a été examiné pendant le développement : la mesure finale se fait sur un nouveau split tiré une seule fois au gel du code (D-16).

Message : *le test contient des types de perturbations jamais vus pendant le développement ; aucun seuil n'a été réglé sur le test.*

## 6. Option : déclaration en ligne (45 s)

Page **Déclarer un sinistre** (espace assuré). Message : *la même chaîne sert le gestionnaire et l'assuré ; la déclaration devient numérique de bout en bout.*

- Choisir le contrat `POL-SYN-AUTO-001`, type « Collision ou accrochage », date du 17/11/2026, circonstances « Lateral impact while parking. », montant 1850 EUR ; joindre `data/sample-claim/repair-estimate.txt` et `data/sample-claim/damage-left-side.svg` ; cocher la certification ; envoyer.
- Accusé de réception : numéro `CLM-WEB-...`, frise d'avancement, « Sinistre pris en charge », montant éligible 1550 EUR, courrier. Ce sont les faits du cas officiel 001 : même décision.
- Sans pièce jointe, le même formulaire donne « Dossier en cours d'examen ». L'assuré ne lit jamais « fraude », même quand le dossier part en revue fraude (C-04).
- Espace assureur : le dossier apparaît dans **Dossier** (« déclaré en ligne ») et, s'il attend un gestionnaire, dans le **Portail de revue**.

## Questions probables

| Question | Réponse courte | Où le montrer |
|---|---|---|
| L'arbitre voit-il les fichiers ? | Non : sa signature n'accepte que l'EvidenceStore et les clauses ; un test le relance avec les fichiers rendus illisibles. | `docs/ARCHITECTURE.md`, `tests/test_traceability.py` |
| Que se passe-t-il si une citation est fausse ? | Sortie rejetée, nouvelle tentative, puis repli en revue humaine ; le rejet reste dans la trace. | `tests/test_traceability.py` |
| Les labels du banc ne sont-ils pas circulaires ? | Oui en partie (labels issus des règles du contrat) : d'où les perturbations réservées et les cas écrits à la main, étiquetés à l'aveugle. | D-10, D-11 |
| Pourquoi pas un LLM pour décider ? | Reproductibilité et vérifiabilité ; un LLM local peut seulement reformuler, sous contrôle du validateur. | D-18 |
| Le score prouve-t-il une fraude ? | Non. C'est une raison de revue humaine (C-04) : la décision reste « indéterminée », la lettre ne parle pas de fraude, et chaque signal cite ses preuves. | Onglet Signaux de fraude, `docs/MODEL_CARD.md` (B.3) |
| Combien de faux positifs ? | Le nombre est mesuré sur dev et sur test ; il est faible parce que nos dossiers honnêtes ont des écarts bornés, une limite du générateur que nous signalons. | Onglet Fraude, `report/sections/04-performance-fraude.md` |
| Le modèle image marche-t-il sur de vraies photos ? | Il est entraîné et mesuré sur VehiDE (photos réelles, split de test réservé) ; le banc synthétique mesure la logique de décision. Les deux mesures sont séparées. | `docs/MODEL_CARD.md` (A.5, A.7) |
| Comment connaissez-vous la zone d'une photo ? | Seulement si le dossier la déclare (champ `view`) ; elle n'est jamais devinée depuis le nom du fichier. Sinon, seule la comparaison devis / description s'applique. | D-15 |
| Vos chiffres de test sont-ils fiables ? | Le test actuel a été vu pendant le développement, donc optimiste ; le chiffre de référence vient du split tiré au gel du code. | D-16, `report/sections/05-protocole-evaluation.md` |
| Les illustrations SVG ne trichent-elles pas ? | Leur texte (`<title>`, `<desc>`) est retiré avant l'analyse ; il ne sert qu'à évaluer l'agent image. | D-08 |
