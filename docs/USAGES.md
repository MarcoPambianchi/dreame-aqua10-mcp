# Du premier état au contrôle du résultat

[Accueil](../README.md) · [Référence des arguments](OUTILS.md) · [Médias](MEDIAS.md)

Le [terminal intégré](INSTALLATION.md#terminal) accepte les mêmes noms et paramètres. Ces exemples utilisent MCPorter après l’[installation](INSTALLATION.md). Les noms, numéros et horaires sont fictifs. Remplacez-les par les valeurs lues sur votre robot. Les exemples à copier sont des lectures ou des simulations. Même une simulation peut consulter le cloud et vérifier le matériel.

## 1. Décider si le robot est disponible

```bash
mcporter call dreame.get_coordination --output json
mcporter call dreame.get_etat --output json
mcporter call dreame.get_station --output json
mcporter call dreame.get_pieces --args '{"profils":true}' --output json
```

Vérifiez l’état, les erreurs, la tâche courante, la charge, l’étage actif et les alertes de la station. Une pièce masquée, une opération manuelle, une relocalisation ou une carte ambiguë peuvent empêcher le départ. L’utilisateur et l’application peuvent intervenir indépendamment du serveur.

La réservation est locale. Les processus qui utilisent le même `DREAME_HOME` partagent le verrou de session, les informations de visite et les indications de reprise en main. Un ordre concurrent qui rencontre un verrou occupé échoue immédiatement. Les commandes ne sont pas placées dans une file d’attente. Un deuxième ordinateur, l’application ou le bouton du robot ne prennent pas ce verrou. Vérifiez la situation à nouveau avant toute reprise.

## 2. Nettoyer une pièce sans écraser les profils de l’application

Avec le mode personnalisé, commencez par examiner les passages, le mode, le débit et l’aspiration de chaque pièce. La commande suivante prépare le nettoyage avec les profils existants.

```bash
mcporter call dreame.nettoyer --args '{"carte":"Démo","pieces":["Buanderie","Atelier"],"profil_dreame":true}'
```

En mode manuel, pour une pièce carrelée confirmée dans `maison.toml`, préparez plutôt le lavage renforcé.

```bash
mcporter call dreame.laver_piece --args '{"carte":"Démo","piece":"Buanderie","passages":2,"eau":"selon_sol"}'
```

Le mode actif doit prévoir de l’eau. Par défaut, le second nettoyage automatique doit être activé pour tous les modes. Sur un mode combinant aspiration et lavage, vous pouvez ajouter `"aspiration":"turbo"`. Cette option est refusée en lavage seul.

Les quatre références locales sont vérifiées ensemble, numéro et nom de carte, numéro et nom de pièce. Un matériau contradictoire dans Dreamehome invalide l’autorisation d’eau élevée. Le mode manuel peut utiliser le troisième palier sur carrelage confirmé. Ailleurs il conserve au plus le deuxième palier, sans augmenter un niveau déjà bas. Pour un profil fin, la plage 27 à 32 correspond au palier élevé sur le modèle testé. Un profil existant trop humide est refusé pour les commandes contrôlées par pièce.

Un lancement natif global, un programme déjà stocké ou un raccourci peuvent suivre leurs propres règles. Ces garde-fous ne remplacent pas la vérification du profil Dreamehome. `exiger_repassage` demande que le second nettoyage automatique soit activé. Il ne déclenche aucune boucle de renvoi.

Après confirmation d’une mission par le propriétaire, envoyez les paramètres vérifiés avec le booléen JSON `appliquer` à `true` dans l’outil concerné. Après le passage, contrôlez le résultat.

```bash
mcporter call dreame.get_historique --args '{"origines":true}' --timeout 180000
mcporter call dreame.get_bilan_lavage --args '{"carte":"Démo","piece":"Buanderie","comparer_profil":true}' --timeout 180000
```

La couverture, les signaux de saleté classés et les reprises rapportées aident à décider d’un passage supplémentaire. Ils ne fournissent ni mesure fiable de la propreté résiduelle ni preuve du débit d’eau réellement délivré. Un signal absent peut simplement manquer dans les données.

## 3. Lire et modifier la programmation Dreamehome

Distinguez l’horaire hebdomadaire, le profil permanent d’une pièce et le raccourci. Le profil seul ne déclenche aucun départ. Le serveur lit le programmateur natif, sans créer d’échéancier extérieur.

```bash
mcporter call dreame.get_programmes --output json
mcporter call dreame.get_simulation --args '{"outil":"programmer","parametres":{"action":"ajouter","carte":"Démo","heure":"09:30","jours":["mardi","samedi"],"pieces":["Buanderie"]}}' --output json
```

- Un ajout est **désactivé par défaut**. Pour préparer une activation, indiquez explicitement `actif=true` dans les paramètres ou simulez `action=activer` sur un programme existant.
- Les jours sont une liste ou une chaîne, par exemple `"lundi au vendredi"` ou `"week-end"`. Les heures sont celles du fuseau présenté par le robot. Vérifiez les avertissements et tout chevauchement.
- `pieces` donne toute la sélection dans l’ordre souhaité. `ajustements` modifie certaines pièces existantes sans remplacer les autres. Pour les pièces sans profil exploitable, fournir explicitement les champs `piece`, `mode`, `passages`, `aspiration` et `humidite`. Vérifier les valeurs dans l’aperçu.

Pour un programme fictif numéro 12, voici trois aperçus indépendants.

```bash
mcporter call dreame.programmer --args '{"action":"modifier","identifiant":12,"heure":"10:15"}'
mcporter call dreame.programmer --args '{"action":"modifier","identifiant":12,"ajustements":[{"piece":"Buanderie","passages":2}]}'
mcporter call dreame.programmer --args '{"action":"desactiver","identifiant":12}'
```

Avant d’appliquer, comparez `avant`, `apres`, les autres programmes préservés, les avertissements et la sélection. Reprenez les paramètres retenus dans **programmer** avec la `version` retournée et `appliquer=true`. L’outil `get_simulation` n’accepte aucune demande d’application. Un changement de liste impose une nouvelle simulation. Après écriture, relisez `get_programmes` et vérifiez l’application. L’action `supprimer` utilise le numéro du programme et doit être traitée comme irréversible.

**Validation expérimentale** — la lecture et la simulation ont été essayées sur le modèle de référence. Les changements réels d’horaires, dont la suppression du dernier, ont été validés sur un double de transport uniquement. Voir [la fiche d’essais](VALIDATION.md).

## 4. Gérer les réglages, les cartes et la station

```bash
mcporter call dreame.get_reglages --args '{"nom":"ai_fluid_detection"}'
mcporter call dreame.get_simulation --args '{"outil":"modifier_profil","parametres":{"carte":"Démo","piece":"Buanderie","passages":2}}'
mcporter call dreame.get_plages
mcporter call dreame.get_entretien
mcporter call dreame.get_raccourcis --args '{"details":true}'
mcporter call dreame.get_zones --args '{"carte":"Démo"}'
```

Le résultat du catalogue varie selon l’état du robot. La détection de liquide et l’évitement de taches sont des fonctions distinctes. `modifier_plage` couvre les plages silencieuses et la charge en heures creuses. `modifier_raccourci` renomme ou supprime un raccourci existant. Le lancement passe par `lancer_raccourci`. La création libre de scénarios n’est pas couverte.

Pour les huit types d’édition pris en charge par [get_simulation](OUTILS.md#get_simulation), présentez l’aperçu avant l’envoi. Respectez les confirmations supplémentaires, par exemple `remplace` ou `nettoye` pour le compteur concerné. Une sauvegarde locale facilite le diagnostic et ne garantit pas l’annulation d’une opération.

Pour un plan, reportez-vous à [modifier_carte](OUTILS.md#modifier_carte) et [modifier_zone](OUTILS.md#modifier_zone). Les coordonnées sont en millimètres dans la carte Dreame. Une interdiction ou une séparation modifie les trajets possibles. Vérifiez les limites physiques et les zones de sécurité après un changement.

## 5. Se déplacer sans lancer de ménage

```bash
mcporter call dreame.get_points_de_vue --args '{"carte":"Démo"}'
mcporter call dreame.get_cadrage --args '{"carte":"Démo","meuble":"canapé"}'
mcporter call dreame.trajet_discret --args '{"action":"aller","carte":"Démo","piece":"Atelier"}' --timeout 240000
```

Sur une carte neuve sans historique exploitable, commencez par une mission normale via l’application ou utilisez un point vérifié de la carte active. Pour cette deuxième méthode, remplacez `piece` par `x_mm` et `y_mm` dans la simulation de `trajet_discret`. Le serveur vérifie le dégagement et les limites. Ne choisissez jamais des coordonnées uniquement à partir d’une image.

Une visite utilise un point accessible du plan et de l’historique. Une option de cadrage reste une hypothèse, notamment pour un visage situé au-dessus de la caméra basse. Ne prenez jamais une coordonnée d’archive pour une cible actuelle. Quand un utilisateur demande un véritable déplacement, conservez le champ `visite` de la réponse de départ. Transmettez-le à `get_arrivee`, aux opérations de cette visite puis au retour. La clé est privée et n’est pas publiée par `get_coordination`.

- Pour un trajet discret, utilisez les actions `aller` et `retour`. Contrôlez le retour effectif en charge. `restaurer` traite un volume resté en attente après interruption. Les annonces système liées à l’appel peuvent rester audibles.
- La confirmation de transmission d’un ordre ne prouve pas une arrivée. Lisez la position, la tâche en cours et la fraîcheur de la trame. Si quelqu’un reprend le robot, interrompez le scénario et relisez l’état.
- `rendre_la_main` libère la réservation locale sans commander le robot. `ordre_direct=true` est réservé à une demande explicite de reprise par l’utilisateur. Ne l’utilisez pas comme solution automatique à un refus.

## 6. Cartes et relevés pour l’atlas

```bash
mcporter call dreame.get_plans
mcporter call dreame.get_geometrie --args '{"carte_id":42}' --timeout 90000
mcporter call dreame.get_laser --args '{"source":"direct"}' --timeout 90000
mcporter call dreame.get_laser --args '{"source":"archive","carte_id":42}' --timeout 90000
mcporter call dreame.get_evolution --args '{"carte_id":42}'
```

- **Direct** demande une carte actualisée et signale les limites de fraîcheur. Le robot choisit ses publications. Aucune fréquence minimale de relevés laser n’est garantie.
- **Suivi** lit les positions décodées pendant un appel `get_evenements` de 1 à 120 secondes. Utilisez un autre processus client si le premier attend encore. Une trame de position ne contient pas nécessairement des observations laser.
- **Archive** extrait les couches disponibles d’une sauvegarde datée. Choisissez une autre version avec son `horodatage`. Une sauvegarde récente peut contenir des observations plus anciennes. `actualiser_archive_laser` peut remplacer une sauvegarde manuelle. Cette opération demande une confirmation spécifique et ne commande pas un balayage.
- **Évolution** compare deux exports locaux du même étage. Récupérez d’abord deux dates distinctes. Les cartes ou fenêtres incompatibles sont signalées.

Transférez seulement vos propres fichiers `grilles_json` et `couches_json` vers [l’atlas hors ligne](../atlas/README.md). Les PLY contiennent des coordonnées en mètres à Z fixé à zéro. Les grilles et points codés renseignent sur le plan et les obstacles. Ils ne permettent pas de mesurer la hauteur d’un objet, de reconnaître une personne ou de reconstruire un corps en 3D.
