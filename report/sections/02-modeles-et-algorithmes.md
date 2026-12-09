<!-- Généré depuis report/templates/02-modeles-et-algorithmes.md.tmpl : ne pas éditer. -->

## 2. Modèles et algorithmes (perception et risque)

Le pipeline est un graphe statique en Python : après l'intake (chargement, normalisation, validation Pydantic), les agents formulaire, document et image s'exécutent en parallèle et écrivent des preuves typées dans l'EvidenceStore. L'agrégateur de fraude lit uniquement cet EvidenceStore. Pour le contexte : un arbitre à règles, aveugle aux pièces brutes, décide ensuite à partir de l'EvidenceStore et des clauses récupérées, sous contrôle d'un validateur de citations (partie de Saadblkk, non détaillée ici).

Chaque preuve porte un identifiant au format `^ev-[a-z0-9-]+$`, une référence à sa source (`source_ref`), une confiance et un attribut `field` qui permet aux autres composants de la retrouver sans analyser les identifiants.

### 2.1 Agent formulaire (`rules-v1`)

- Lit la déclaration et la police : date et type d'incident, description, montant déclaré, date de déclaration, garanties, franchise, période de validité.
- Calcule des champs dérivés : incident dans la période, jours depuis la souscription, délai de déclaration.
- Structure la description libre avec des lexiques français et anglais : gravité déclarée et zones citées. Les zones passent par un lexique commun avec le devis (`zones.py`) ; un texte donne un ensemble de zones (« aile avant gauche » = avant et côté), et un mot qui ne situe pas seul la zone (« pare-chocs ») n'en donne aucune.

### 2.2 Agent document (`rules-v2`, D-14)

Extraction à règles guidées par les libellés, écrite à partir de conventions générales de devis et de factures, sans ouvrir les dossiers test en échec.

| Étape | Règle |
|---|---|
| Segmentation | Lignes, puis colonnes (tabulations, `|`, espaces larges) ; un libellé n'est lu qu'avec la valeur qui le suit |
| Montant | Un total TTC explicite (« Total TTC », « Net à payer », « Amount due », « Total incl. VAT ») l'emporte sur un « Total » générique, contrôlé par HT + TVA ; sous-totaux, totaux partiels, HT et TVA ne sont jamais pris pour le total ; HT + TVA seuls donnent le total avec une confiance réduite |
| Formats | « 1 850,00 », « 1.850,00 », « 1,850.00 » ; une autre devise que l'euro est rejetée, jamais convertie |
| Date | Date propre au devis (« Date du devis », « Établi le », « Date of issue »), jamais celle du sinistre, de validité ou d'échéance ; ISO, numérique jour d'abord, en toutes lettres FR / EN ; une date anglaise ambiguë est signalée avec une confiance réduite |
| Traçabilité | Le libellé lu va dans `source_ref` (par exemple `devis.pdf#Net à payer`) ; la façon dont la valeur a été lue va dans `attributes["extraction"]`, ignoré par le validateur de citations |

Une valeur invalide (date impossible, montant nul) est abandonnée, pas devinée. Un fichier illisible, ou un montant ou une date introuvable, donne l'état `extraction_failed` : le dossier part en revue humaine (D-07), jamais en décision automatique.

### 2.3 Agent image

Le backend est choisi par `VERICLAIM_IMAGE_BACKEND` (valeur par défaut : `heuristic`).

| Backend | Principe | Usage |
|---|---|---|
| `heuristic-colour-v1` | Masque des pixels rouges saturés ; la part de l'image couverte donne la présence et la gravité du dommage (seuils fixes dans le code) | Valeur par défaut, tests, repli si le modèle manque ; référence que le modèle VehiDE doit battre |
| `yolo-vehide-onnx` | YOLO11n fine-tuné sur VehiDE, exporté en ONNX, exécuté avec onnxruntime + numpy (letterbox, NMS par classe, seuils d'ultralytics : confiance 0,25, IoU 0,7, au plus 300 détections), entrée 640 px | Activé par `VERICLAIM_IMAGE_BACKEND=onnx` ; ni torch ni ultralytics nécessaires |

Contrôles communs aux deux backends :

- **Qualité** : une image illisible, dont le petit côté est inférieur à 200 px ou quasi uniforme donne l'état `low_quality`, sans plantage.
- **Texte SVG (D-08)** : `<title>`, `<desc>` et `<text>` (avec leurs `<tspan>`) sont supprimés du SVG avant la rastérisation par PyMuPDF. Ni les mots ni les pixels de la légende affichée n'atteignent le détecteur ; ce texte sert uniquement de vérité terrain. Le test `test_red_caption_is_not_seen_as_damage` montre qu'une légende rouge seule était détectée comme dommage sans cette suppression.
- **Photo déjà fournie (D-12)** : empreinte SHA-256 des pixels décodés, calculée après suppression du texte SVG (un fichier renommé ou une légende réécrite donnent la même empreinte). Si elle existe dans un dossier strictement antérieur de l'historique, l'agent écrit une preuve `ev-image-<photo>-history`. Une empreinte perceptuelle (dHash) est enregistrée pour l'audit mais ne déclenche rien : sur nos images issues de gabarits communs, aucune empreinte perceptuelle testée ne sépare une copie réencodée d'une photo différente du même gabarit.
- **Vue déclarée (D-15)** : le champ optionnel `view` d'une pièce jointe est recopié tel quel dans `declared_view` ; il n'est jamais déduit des pixels ni du nom du fichier.

La conversion boîtes → gravité (part de l'image couverte) est la même pour les deux backends ; elle a été conçue sur nos illustrations synthétiques (voir chapitre 3 pour ses limites sur photos réelles).

### 2.4 Signaux de fraude et score noisy-OR (D-05)

L'agrégateur (`fraud.py`, méthode `noisy-or-v2` (plancher matériel, D-19)) détecte des signaux explicables. Chacun porte un poids a priori, une raison en clair, les preuves qui l'ont déclenché, un indicateur `material` (contradiction matérielle au sens de la clause C-04) et sa contribution au score.

| Signal | Poids a priori | Nature |
|---|---|---|
| `duplicate_image` | 0,35 | matériel |
| `estimate_before_incident` | 0,35 | matériel |
| `amount_mismatch` | 0,30 | matériel |
| `incident_outside_policy_period` | 0,30 | mineur |
| `zone_mismatch` | 0,30 | mineur |
| `declared_damage_not_visible` | 0,15 | mineur |
| `severity_mismatch` | 0,15 | mineur |
| `late_report` | 0,10 | mineur |
| `recent_policy` | 0,10 | mineur |

Paramètres des signaux, tous dans `config.py` :

| Paramètre | Valeur |
|---|---|
| Ratio montant déclaré / devis déclenchant `amount_mismatch` | ≥ 1,5 |
| Police « récente » (`recent_policy`) | moins de 180 jours |
| Déclaration tardive (`late_report`) | plus de 30 jours |

Combinaison : `score = 1 - Π(1 - w_i)`. Le score reste dans [0, 1], croît avec chaque signal, et la contribution d'un signal est calculée en « leave-one-out » (baisse du score sans lui). Niveaux de risque : faible sous 0,30, moyen jusqu'à 0,60, élevé au-delà. Seuils et ratio sont réglés sur le split dev uniquement (chapitre 4).

Un devis sans rapport avec le sinistre (devis de carrosserie pour une panne mécanique) n'alimente pas les comparaisons montant / date (D-06) : l'incohérence est signalée par l'auditeur de cohérence et l'exclusion C-02 décide.

Le routage en revue fraude (règle R5 de l'arbitre) vient d'une contradiction matérielle, reprise par l'auditeur de cohérence, ou d'un risque élevé. Dans les deux cas, il justifie une revue par une personne, jamais une conclusion de fraude.

### 2.5 Cohérence de zone (D-15)

Signal `zone_mismatch`, pour les sinistres de type collision dont la description nomme une zone :

- dommage détecté uniquement sur des photos dont la vue déclarée est hors de la zone décrite ;
- ou devis portant uniquement sur une autre zone que celle décrite (quand le devis est pertinent).

Il est **mineur par défaut** (`material=False`) : une photo du mauvais côté est souvent une erreur de bonne foi. Seul, il donne un risque « moyen », donc une revue humaine ; il ne déclenche jamais à lui seul une revue fraude. Comme la zone d'une photo n'a aucune source fiable dans les pixels (le modèle VehiDE détecte des types de dommages, pas des pièces), la vue est une donnée déclarée, documentée comme telle. Ce manque a été révélé par le dossier étiqueté à la main `CLM-HL-L06`, qui ne peut donc pas servir de preuve indépendante de l'efficacité de la règle.

Vérification du mécanisme sur dev (`results/eval/zone-dev.json`) :

| Jeu | Dossiers | Déclenchements | Routage attendu | Revue fraude due à ce seul signal |
|---|---|---|---|---|
| Dossiers dev honnêtes | 200 | 0 | — | — |
| Variante « mauvaise photo » | 152 | 118 | 144 | 0 |
| Variante « déclaration ailleurs » | 152 | 146 | 152 | 0 |

Les variantes sont construites par nous en connaissant la règle : c'est une vérification du mécanisme, pas une estimation de performance. Parmi les « mauvaises photos » non signalées, une partie est voulue (une zone comme « aile avant gauche » relève aussi de l'avant), le reste vient de dommages que le détecteur de base ne voit pas ; le lexique n'a pas été ajusté à ces variantes.
