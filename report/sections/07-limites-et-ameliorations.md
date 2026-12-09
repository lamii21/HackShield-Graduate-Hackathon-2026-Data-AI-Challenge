<!-- Généré depuis report/templates/07-limites-et-ameliorations.md.tmpl : ne pas éditer. -->

## 7. Limites et améliorations

Les limites ci-dessous viennent des mesures du banc et des décisions documentées (D-10 à D-15). Pour chacune : ce qui se passe, la conséquence, ce qu'il faudrait faire.

### 7.1 Limites mesurées

| Limite | Ce qui se passe | Conséquence | Amélioration concrète |
|---|---|---|---|
| Agent document et gabarit anglais réservé au test | Sur la perturbation `estimate_english`, seuls 21,4 % des 14 dossiers sont correctement décidés : le montant ou la date n'est pas trouvé | Échec sûr : revue humaine, jamais de décision automatique ; mais une contradiction de montant devient invisible (faux négatif de revue fraude) | Extraction par modèle de langage local en second recours, derrière la même validation de schéma et de devise, avec repli sur les règles ; mesurée sur les nouveaux gabarits du test final, jamais sur ceux-ci |
| Montants gonflés juste sous le seuil | Un ratio déclaré / devis inférieur à 1,5 ne déclenche aucun signal | Décisions automatiques fausses (`test.wrong_automatic_decisions`) ; le dev ne contenait aucun cas dans cette zone | Signal mineur gradué sous le seuil matériel (risque moyen → revue humaine), réglé sur un dev qui couvre cette zone ; ou plafond absolu d'écart en euros |
| Véhicule rouge et détecteur colorimétrique | La carrosserie rouge est prise pour un dommage grave (`red_vehicle` : 94,4 % correctement décidés) | L'absence de dommage visible est masquée, ce qui peut mener à une décision automatique fausse (cas observé sur le split test actuel) | Le modèle VehiDE ne remplace pas ce détecteur sur nos dessins (dev : 67,0 % correctement décidés contre 100,0 %, D-20) ; rejeter les détections couvrant une part anormale de l'image et les renvoyer en revue |
| Vue de photo déclarée (D-15) | La zone d'une photo n'est connue que si le dossier déclare sa vue ; elle n'est jamais déduite | Sur de vraies photos sans vue déclarée, seule la comparaison devis / description fonctionne ; variantes dev : 118 déclenchements sur 152 « mauvaises photos », mesure du mécanisme et non de la performance | Application de déclaration qui guide la prise de vue ; ou modèle de segmentation des pièces du véhicule (VehiDE détecte des types de dommages, pas des pièces) |
| Écart synthétique / réel | Les splits partagent nos conventions de rendu (marqueurs rouges, gabarits de devis) | Le banc mesure la logique de décision et la robustesse, pas la perception réelle ; la gravité tirée des boîtes VehiDE n'est pas calibrée | Banc rejoué avec le backend ONNX sur dev (section 3.3) : le modèle VehiDE ne reconnaît pas nos dessins. Il faut un petit lot de photos réelles libres de droits, hors VehiDE (le détecteur n'est entraîné et testé que sur VehiDE), étiquetées à la main avec le même protocole à l'aveugle ; calibration de la gravité sur des devis réels |
| Test déjà vu | Le split test de développement a été examiné pendant la construction du banc | Ses chiffres sont optimistes : 95,3 % correctement décidés contre 93,3 % sur le test final, et 82,1 % contre 72,2 % sur les perturbations réservées | Fait : test final tiré une fois au gel (D-16, section 5.5), chiffres rapportés tels quels, aucune modification après le tirage. Suite : un nouveau split à chaque version, écrit par une personne qui ne touche pas au code mesuré |

### 7.2 Autres limites connues

- **Signal de zone** : `zone_mismatch` est un signal mineur (score de fraude et auditeur de cohérence, D-15). Pour les photos, il exige le côté déclaré dans le dossier (champ optionnel `view`) ; le côté n'est jamais déduit du nom du fichier. Une photo du mauvais côté sans côté déclaré passe donc inaperçue (`CLM-HL-L06`, section 5.4).
- **Photo déjà fournie** : correspondance exacte des pixels seulement. Une photo recadrée ou réencodée échappe au signal ; une correspondance approximative produirait des dizaines de fausses alertes sur nos images issues de gabarits communs (D-12). Sur de vraies photos, elle reste pertinente et serait à mesurer sur VehiDE.
- **Poids des signaux** : a priori justifiés et vérifiés sur dev, pas appris. Sur dev, le balayage des seuils de risque ne change le coût d'aucun réglage (`results/tuning.json`) : sur ce banc, le routage vient surtout des contradictions matérielles et le score départage peu de dossiers. Une calibration (régression logistique sur des labels réels de revue) serait nécessaire avant tout usage du score comme seuil.
- **Taux de revue humaine propre au banc** : sur le test final, 56,0 % des dossiers vont à une personne (revue humaine ou revue fraude). Or 51,3 % du split (154 dossiers sur 300) doivent y aller par construction, à cause du mélange de scénarios du générateur. Ce taux décrit donc notre banc, pas un vrai flux de sinistres. La prudence propre au pipeline se mesure sur les dossiers qui devraient être décidés automatiquement : 15 sur 146 (10,3 %) partent en revue sans nécessité.
- **Faux positifs peu exercés** : faux positifs de revue fraude sur test : 0. Ce nombre tient surtout au générateur, dont les dossiers honnêtes ont des écarts bornés. Des écarts honnêtes plus variés (devis complémentaires, erreurs de saisie) sont à ajouter au générateur.
- **Cas étiquetés à la main : croisement incomplet.** Seuls 8 dossiers (`CLM-HL-L01` à `L08`, écrits par lamii21) ont été étiquetés par les deux membres ; les dossiers de Saadblkk n'ont pas été écrits, faute de temps ; l'empreinte des labels d'auteur a été versionnée après la feuille à l'aveugle ; les désaccords n'ont pas été arbitrés. L'accord est très faible (κ décision -0,12) : il montre deux lectures du contrat face à un doute faible, et ces labels ne mesurent pas le pipeline. Ils ont tout de même trouvé un manque réel : `CLM-HL-L06`, décidé automatiquement alors que les deux annotateurs l'envoient en revue.

### 7.3 Priorités si le projet continuait

1. Lecture des devis au montant écrit en toutes lettres ou en anglais, première cause d'erreur du test final (section 5.5).
2. Choix du détecteur selon le domaine de la photo (dessin ou photo réelle), fixé avant mesure et évalué sur un split réservé ; photos réelles hors VehiDE pour mesurer le détecteur ailleurs que sur son propre jeu.
3. Extraction de devis de second recours par modèle de langage local, sous validation de schéma.
4. Signal d'écart de montant gradué, réglé sur un dev enrichi dans la zone frontière.
5. Calibration du score de fraude et de la gravité sur des données réelles, avec un suivi des faux positifs en revue humaine.
