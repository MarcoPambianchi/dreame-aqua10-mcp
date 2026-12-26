# Référence des outils MCP

Cette page est produite par [le générateur](../scripts/reference.py) à partir des schémas MCP. Les champs sans valeur par défaut sont obligatoires. Les options entre guillemets sont des chaînes JSON.

Une lecture peut joindre Dreamehome et enregistrer un fichier privé. Toute commande utilise `appliquer=false` par défaut. Lisez [le guide pratique](USAGES.md) avant d’envoyer une commande. Les accès caméra, voix, présence et analyse ont des [prérequis séparés](MEDIAS.md).

## État et coordination

### get_etat

**Lecture** · État actuel de l’aspirateur laveur Dreame, tâche, batterie, progression, surface, durée, erreur.

### get_coordination

**Lecture** · Aspirateur Dreame, disponibilité pour les agents, tâche dans Dreamehome, caméra déjà utilisée ou inconnue. Ne renvoie pas la clé de visite.

### get_evenements

**Lecture** · Dreame, suivre la tâche, la charge, les cartes de navigation et l’interphone pendant 1 à 120 s. Pendant ce temps get_laser source=suivi lit les positions décodées sans appel cloud. Aucun son ou image. --timeout 180000. Vérifier ensuite get_arrivee ou get_etat.

```text
secondes  integer
jusqua  "duree" | "fin_tache" | "charge" = "duree"
```

### get_pieces

**Lecture** · Dreame, sols et station. profils=true lit les cycles, humidité, aspiration, mode, trajet, ordre et pression sur la carte active. Si personnalisé, privilégier nettoyer profil_dreame=true.

```text
profils  boolean = false
```

### get_equipements

**Lecture** · Inventaire Dreame des capacités déclarées, entretien et détection. Une capacité ne prouve pas une observation.

### get_mesures

**Lecture** · Télémétrie numérique Dreame, tâche en cours, progression et réglages par étape, codes internes, relocalisation, alertes et paramètres IA. Sans identifiants ni clés.

### rendre_la_main

**Commande** · Libère uniquement la réservation locale après contrôle, sans bouger. Si la clé est perdue, ordre_direct=true uniquement quand l’utilisateur demande de reprendre la main.

```text
visite  string | null = null
ordre_direct  boolean = false
appliquer  boolean = false
```

## Nettoyage et station

### piloter

**Commande** · Aspirateur Dreame, démarrage global natif, pause, arrêt ou retour. Préférer nettoyer pour adapter l’eau. Visite exige visite. Reprendre la main ou imposer le profil natif sur ordre exprès de l’utilisateur via ordre_direct=true.

```text
action  "start" | "pause" | "stop" | "dock"
appliquer  boolean = false
visite  string | null = null
ordre_direct  boolean = false
```

### nettoyer

**Commande** · Dreame, nettoyage par pièce. En mode personnalisé, utiliser profil_dreame=true pour respecter les cycles et réglages Dreamehome. Sinon, mode manuel selon le sol. Simulation sauf appliquer=true.

```text
carte  string
pieces  [string]
appliquer  boolean = false
profil_dreame  boolean = false
```

### laver_piece

**Commande** · Dreame, lavage renforcé en mode manuel. Si le mode personnalisé est actif, utiliser nettoyer profil_dreame=true. Eau haute sur carrelage confirmé, moyenne au plus ailleurs. Simulation sauf appliquer=true.

```text
carte  string
piece  string
passages  1 | 2 | 3 = 2
eau  "selon_sol" | "basse" | "moyenne" | "haute" = "selon_sol"
exiger_repassage  boolean = true
appliquer  boolean = false
aspiration  "conserver" | "turbo" = "conserver"
```

### nettoyer_zone

**Commande** · Dreame, rectangle en mm dans une seule pièce. En lavage, eau haute sur carrelage confirmé, moyenne au plus sur parquet. Simulation sauf appliquer=true.

```text
carte  string
x0  integer
y0  integer
x1  integer
y1  integer
appliquer  boolean = false
```

### get_bilan_lavage

**Lecture** · Dreame, bilan par pièce, réglages d’eau, taches, particules, blocages, alertes de rouleau sale et comparaison des deux passages. comparer_profil=true compare les dernières consignes connues au profil actuel sur l’étage actif. Aucune relance. --timeout 180000.

```text
carte  string
piece  string
comparer_profil  boolean = false
```

### get_station

**Lecture** · Codes d’état bruts Dreame des réservoirs, sac, détergent, LiDAR et rouleau. Aucun niveau de saleté déduit.

### station

**Commande** · Dreame, localiser au son, laver ou sécher le rouleau, sécher le sac, vider la poussière. Sur demande avec appliquer=true. Interrompre un lavage exige ordre_direct=true sur ordre de l’utilisateur.

```text
action  "locate" | "start_washing" | "pause_washing" | "start_drying" | "stop_drying" | "start_dust_bag_drying" | "stop_dust_bag_drying" | "empty"
appliquer  boolean = false
ordre_direct  boolean = false
```

## Programmation et réglages

### get_simulation

**Lecture** · Aperçu sans écriture des réglages de l’aspirateur Dreame. Pour programmer un nettoyage ou modifier un horaire, outil=programmer et parametres={action, …}. Présenter les changements à l’utilisateur. Seul l’outil d’origine peut les appliquer.

```text
outil  "programmer" | "modifier_carte" | "modifier_zone" | "modifier_profil" | "modifier_plage" | "modifier_raccourci" | "reinitialiser_entretien" | "regler"
parametres  object
```

### get_reglages

**Lecture** · Réglages Dreame, options et écritures permises actuellement. Détection IA des liquides et meubles, photos d’obstacles, évitement des taches, grosses particules, franchissement des seuils. Pour une réponse courte, donner un seul nom comme volume, ai_fluid_detection ou stain_avoidance. Consulter avant regler.

```text
nom  string | null = null
```

### regler

**Commande** · Réglage Dreame suivant get_reglages. Simulation sauf demande explicite avec appliquer=true. Reprendre la version de l’aperçu pour détecter les changements. Relecture après envoi.

```text
nom  string
valeur  string
appliquer  boolean = false
version  string | null = null
```

### get_programmes

**Lecture** · Programmation du nettoyage de l’aspirateur Dreame. Liste des horaires natifs, jours, fuseau et pièces. Pour décaler un programme ou le modifier, voir programmer et get_simulation. Raccourcis via get_raccourcis.

### programmer

**Commande** · Modifier la programmation du nettoyage de l’aspirateur robot. Ajouter, décaler, activer, désactiver ou supprimer un horaire Dreamehome. Lire get_programmes puis get_simulation. Ajout hebdomadaire avec carte, heure locale HH:MM, jours français et pieces dans l'ordre. Nouvel horaire désactivé sauf actif=true. Chaque pièce est un nom ou un objet {piece, passages, aspiration, humidite, mode}. Les valeurs absentes viennent de l'horaire existant puis du profil de la pièce active. Passages 1-3, aspiration silencieuse/standard/forte/turbo, humidite 1-32, mode aspiration/lavage/aspiration et lavage. Pour modifier une pièce, utiliser ajustements=[{piece, passages, …}] pour conserver les autres. Fournir pieces remplace toute la liste. Jours rend le programme récurrent. Simuler, puis sur ordre de l’utilisateur répéter les mêmes arguments avec version reçue et appliquer=true. Relecture sans réémission.

```text
action  "ajouter" | "modifier" | "activer" | "desactiver" | "supprimer"
identifiant  integer | null = null
carte  string | null = null
heure  string | null = null
jours  [string] | string | null = null
pieces  [string | object] | null = null
ajustements  [object] | null = null
actif  boolean | null = null
version  string | null = null
appliquer  boolean = false
```

### modifier_profil

**Commande** · Aspirateur Dreame, modifier humidité, aspiration et passages du profil permanent par pièce sur la carte active. Voir get_pieces profils=true. Passages 1-3, humidite 1-32, aspiration 0 à 3, mode 0 aspirer, 1 laver, 2 les deux. Trajet et pression selon capacités et mode. Simuler puis sur ordre de l’utilisateur répéter avec version reçue et appliquer=true.

```text
carte  string
piece  string
passages  integer | null = null
humidite  integer | null = null
aspiration  integer | null = null
mode  integer | null = null
trajet  integer | null = null
pression_rouleau  integer | null = null
version  string | null = null
appliquer  boolean = false
```

### get_raccourcis

**Lecture** · Raccourcis de nettoyage de l’application Dreamehome. Avec details, lire leurs étapes, pièces et zones. Aucun démarrage. Horaires distincts via get_programmes.

```text
details  boolean = false
```

### modifier_raccourci

**Commande** · Dreamehome, renommer ou supprimer un raccourci existant avec son numéro et son nom exacts. Suppression non réversible. Vérifier les horaires concernés. Simuler puis sur demande expresse de l’utilisateur reprendre la version de simulation avec appliquer=true.

```text
action  "renommer" | "supprimer"
identifiant  integer
nom_actuel  string
nouveau_nom  string | null = null
version  string | null = null
appliquer  boolean = false
```

### lancer_raccourci

**Commande** · Démarrer un raccourci de nettoyage existant. Lire d’abord get_raccourcis details=true et vérifier chaque étape. Simulation sauf demande explicite avec appliquer=true.

```text
carte  string
identifiant  integer
nom_actuel  string
appliquer  boolean = false
```

### get_plages

**Lecture** · Aspirateur Dreame, lire « Ne pas déranger » et la charge en heures creuses. Voir modifier_plage. Horaires de ménage via get_programmes.

### modifier_plage

**Commande** · Aspirateur Dreame, modifier la plage « Ne pas déranger » ou la charge en heures creuses. Voir get_plages pour le fuseau, l’état et l’identifiant éventuel. Heure locale HH:MM. Simuler puis sur demande reprendre les mêmes valeurs et la version retournée avec appliquer=true.

```text
fonction  "ne_pas_deranger" | "charge_heures_creuses"
identifiant  integer | null = null
actif  boolean | null = null
debut  string | null = null
fin  string | null = null
version  string | null = null
appliquer  boolean = false
```

### get_entretien

**Lecture** · Entretien de l’aspirateur Dreame. État du filtre, brosses, rouleau lavant, capteurs, roues et réservoir. Durées et pourcentages restants.

### reinitialiser_entretien

**Commande** · Remise à zéro d’un seul compteur de get_entretien. Simuler. Seulement après confirmation par l’utilisateur du remplacement (remplace=true) ou du nettoyage physique (nettoye=true) demandé par le compteur, reprendre version et appliquer=true. Durée précédente non restaurable.

```text
element  string
remplace  boolean = false
nettoye  boolean = false
version  string | null = null
appliquer  boolean = false
```

## Cartographie et relevés

### get_plans

**Lecture** · Plans Dreame par étage en PNG locaux, grille en mm, mobilier cartographié et tapis.

### get_geometrie

**Lecture** · Dreame, matériaux par pièce, murs, portes, tapis, meubles, rideaux, zones basses, seuils, grille, Wi-Fi et repère local indicatif. Distances en mm. Aucun scan laser brut.

```text
carte_id  integer
```

### modifier_carte

**Commande** · Carte de l’aspirateur Dreame, renommer une pièce ou un étage, changer l’ordre, le parquet ou le carrelage. Lire get_pieces. Pour ordre donner toutes les pièces visibles dans pieces. Pour sol donner piece, matiere et direction 0 ou 90 dans le repère du plan avant rotation pour du nouveau parquet. Pour renommer donner nom. Rotation d’affichage avec angle absolu 0-359°. Masquer ou afficher une piece par numéro. Séparer avec piece et ligne_mm [x0,y0,x1,y1] d’un bord à l’autre. Fusionner deux pieces voisines. Selectionner choisit l’étage réel du robot. Édition sur carte active uniquement. Simuler puis sur demande explicite reprendre version et appliquer=true. Une fusion ou séparation peut modifier profils et identifiants.

```text
carte  string
action  "ordre" | "sol" | "renommer_piece" | "renommer_carte" | "rotation" | "masquer" | "afficher" | "separer" | "fusionner" | "selectionner"
piece  string | null = null
pieces  [string] | null = null
nom  string | null = null
matiere  "indefini" | "parquet" | "carrelage" | "moquette_moyenne" | "moquette_rase" | "moquette" | null = null
direction  integer | null = null
angle  integer | null = null
ligne_mm  [integer] | null = null
version  string | null = null
appliquer  boolean = false
```

### get_zones

**Lecture** · Lire sur la carte active les interdictions, murs virtuels, zones sans lavage, rideaux, seuils et rampes numérotés en millimètres.

```text
carte  string
```

### modifier_zone

**Commande** · Modifier une zone de la carte active, numéro selon get_zones sauf ajout. Coordonnées [x0,y0,x1,y1] en mm, deux coins opposés ou une ligne. Angle 0-359° requis pour ajouter une rampe. Convertir bascule interdit/sans_lavage ou les deux types de seuils. Les changements peuvent rendre un endroit accessible. Simuler puis sur demande expresse de l’utilisateur reprendre la version avec appliquer=true.

```text
carte  string
action  "ajouter" | "modifier" | "retirer" | "convertir"
type_zone  "mur" | "interdit" | "sans_lavage" | "rideau" | "seuil_franchissable" | "seuil_infranchissable" | "rampe"
numero  integer | null = null
coordonnees_mm  [integer] | null = null
angle  integer | null = null
version  string | null = null
appliquer  boolean = false
```

### get_laser

**Lecture** · Aspirateur Dreame, LiDAR et laser. Afficher le PNG via get_image. Direct demande une carte et localise les cases modifiées dans le JSON. Suivi lit positions, signaux LDS et objets pendant get_evenements ou trajet_discret. Archive avec carte_id et horodatage facultatif donne les points XY, grilles SLAM et 25 mm, mobilier, tapis et rapprochements LDS avec l’historique local de get_memoire_sol. JSON, PLY, NPY. Aucun mouvement. Aucune garantie de nouveau balayage ni de hauteur 3D. --timeout 90000.

```text
carte_id  integer | null = null
horodatage  integer | null = null
source  "direct" | "archive" | "suivi" = "direct"
```

### actualiser_archive_laser

**Commande** · Aspirateur Dreame. Sauvegarder dans Dreamehome la carte active accumulée, sans mouvement ni restauration. Peut remplacer la sauvegarde manuelle. Simuler puis, seulement sur demande de l’utilisateur, fournir appliquer=true et remplacer_horodatage exact si occupé. Ancienne version conservée localement. Relire get_laser source=archive. Ne déclenche pas de scan.

```text
carte_id  integer
remplacer_horodatage  integer | null = null
appliquer  boolean = false
```

### get_evolution

**Lecture** · Aspirateur Dreame, comparer deux cartes laser locales du même étage, les deux dernières par défaut. Positions XY, surfaces nouvellement classées, traces, zones basses, vide et tapis par pièce. Dates Unix disponibles via get_laser source=archive. Ni nouveau scan, ni mouvement.

```text
carte_id  integer
avant  integer | null = null
apres  integer | null = null
```

## Historique et observations

### get_historique

**Lecture** · Passages Dreame. origines=true distingue les départs programmés de l’application, du bouton et de la voix quand les cartes le disent. Horodatage local, méthode, retour en charge. Transmettre le champ passage à get_parcours ou get_signaux pour le détail. --timeout 180000.

```text
origines  boolean = false
```

### get_parcours

**Lecture** · Trajet, obstacles présumés et carte de saleté d’un passage Dreame, dernier par défaut. Jamais une présence en direct.

```text
passage  integer | null = null
```

### get_signaux

**Lecture** · Dreame, capteurs historiques, contacts, vide, tapis, navigation, IA, réglages en cours de tâche, zones sous les meubles, rouleau et vidages. Dernier passage par défaut.

```text
passage  integer | null = null
```

### get_memoire_sol

**Lecture** · Dreame, retrouver les obstacles et objets récurrents, pièces bloquées, saleté et trajets passés par étage. Historique sans caméra en direct. Première lecture potentiellement longue, puis réutilisation du cache local.

```text
carte  string
```

### get_photo

**Lecture** · Récupère la photo déjà prise d’un obstacle Dreame, sans démarrer la caméra. Peut avoir expiré.

```text
passage  integer
obstacle  integer
```

### get_photo_carte

**Lecture** · Photo d’obstacle de la carte courante, visite comprise. Reprendre trame_ms de get_position. Aucun déclenchement de la caméra.

```text
trame_ms  integer
obstacle  integer
```

## Navigation sans nettoyage

### get_position

**Lecture** · Localiser le Dreame et sa base en mm sur une trame demandée au robot. Vérifier la date de la carte.

### get_points_de_vue

**Lecture** · Où placer le robot aspirateur Dreame pour voir une pièce. Points dégagés selon le mobilier, les passages réels et les interdictions. Aucun mouvement. Avant une visite utiliser aller_dans_piece.

```text
carte  string
```

### get_cadrage

**Lecture** · Aspirateur Dreame, où se placer pour voir le canapé, le lit ou un autre meuble avec du recul. Estimation sur le plan et les anciens trajets, sans ordre. Confirmer par image.

```text
carte  string
meuble  string = "canapé"
```

### get_contact

**Lecture** · Retrouver une personne avec les capteurs de la maison pour la rejoindre avec l’aspirateur. Lit la présence du service local, l’étage, la pièce et l’enceinte ou le projecteur. Aucun mouvement ni ouverture de caméra.

```text
personne  string
```

### aller_voir

**Commande** · Dreame, visite sans ménage, photos possibles selon Dreamehome. Sur demande explicite, appliquer=true pour partir. Retour via piloter dock.

```text
carte  string
x_mm  integer
y_mm  integer
appliquer  boolean = false
```

### aller_dans_piece

**Commande** · Déplacer le robot aspirateur Dreame dans une pièce sans ménage. Choisit un point déjà parcouru. Simulation sauf accord explicite et appliquer=true. Vérifier get_arrivee, retour par piloter dock.

```text
carte  string
piece  string
appliquer  boolean = false
```

### trajet_discret

**Commande** · Aspirateur Dreame sans nettoyage, annonces réduites, volume rétabli. Aller avec carte et pièce, ou carte et x_mm,y_mm, ou personne. Retour avec visite. Restaurer après interruption. appliquer=true sur demande. Prévoir un délai de 240 secondes.

```text
action  "aller" | "retour" | "restaurer"
carte  string | null = null
piece  string | null = null
personne  string | null = null
x_mm  integer | null = null
y_mm  integer | null = null
visite  string | null = null
appliquer  boolean = false
```

### get_arrivee

**Lecture** · Aspirateur Dreame, vérifier arrivée, orientation, écart en mm ou retour à la base. Indiquer le code visite de aller_dans_piece ou aller_voir. Demande une trame récente. Utiliser --timeout 90000.

```text
visite  string
```

### tourner

**Commande** · Dreame, une impulsion sur place pour viser. Signe et amplitude en unités du pilote (-128..128), jamais un angle garanti. Réservé à une visite arrivée. Vérifier ensuite get_arrivee puis la photo.

```text
visite  string
rotation  integer
appliquer  boolean = false
```

## Image, son et analyse

### regarder

**Commande** · Caméra de l’aspirateur Dreame. Photo du robot en direct sans micro. Sur demande, appliquer=true puis get_image avec le JPEG. Fournir visite si réservée. LED 40 à 100, restaurée.

```text
luminosite  integer | null = null
appliquer  boolean = false
visite  string | null = null
```

### filmer

**Commande** · Caméra du robot aspirateur Dreame. Vidéo à la demande sans micro, MP4 ou rafale de JPEG datés (0 à 16). Visite réservée, indiquer visite. Sur accord appliquer=true. Voir get_analyse, get_image.

```text
secondes  integer = 4
images  integer = 3
video  boolean = true
appliquer  boolean = false
visite  string | null = null
luminosite  integer | null = null
```

### flux_video

**Commande** · Caméra de l’aspirateur Dreame, flux vidéo mobile en direct sans microphone, sur demande, 1 à 120 s. Prévoir un appel parallèle et un délai suffisant. Pendant ce temps, get_image ou get_analyse fichier=direct, get_vue ou arreter_flux depuis un autre appel. Aucune archive automatique.

```text
secondes  integer = 15
luminosite  integer | null = null
appliquer  boolean = false
visite  string | null = null
```

### arreter_flux

**Commande** · Ferme le flux vidéo temporaire de flux_video. Fournir la clé de visite le cas échéant. ordre_direct=true uniquement sur demande de l’utilisateur. Ne coupe pas Dreamehome.

```text
appliquer  boolean = false
visite  string | null = null
ordre_direct  boolean = false
```

### get_vue

**Lecture** · Copier une seule trame du flux Dreame ouvert, datée pour les modèles photo et get_image. Aucune nouvelle ouverture de caméra.

### get_image

**Lecture** · Client MCP multimodal, afficher un JPEG ou un plan PNG déjà obtenu du Dreame. Donner la valeur jpeg ou png. Aucune nouvelle capture.

```text
fichier  string
```

### get_analyse

**Lecture** · Image ou vidéo de l’aspirateur Dreame, ou fichier=direct. Personnes, objets, visages du service local, corps (17 points 2D avec scores), profondeur relative et gestes V-JEPA sur MP4. Sans apprentissage.

```text
fichier  string
visages  boolean = false
mouvement  boolean = false
profondeur  boolean = false
corps  boolean = false
```

### get_relief

**Lecture** · Aspirateur Dreame, relief relatif d'une seule vue JPEG ou fichier=direct avec Depth Anything, processeur local. Ni mètres ni scan LiDAR. Grille numérique pour les agents.

```text
fichier  string
```

### parler

**Commande** · Prononcer une phrase sur le Dreame via l’interphone vidéo et la voix de synthèse locale. Sur demande explicite avec appliquer=true.

```text
texte  string
appliquer  boolean = false
visite  string | null = null
```

### ecouter

**Commande** · Micro seul expérimental. Pour un échange utiliser dialoguer, vérifié. Appliquer=true sur demande. Ouvre le mode vidéo et garde trois secondes de son dans un WAV local privé.

```text
appliquer  boolean = false
visite  string | null = null
```

### dialoguer

**Commande** · Interphone de l’aspirateur Dreame. Dire une phrase avec la voix de synthèse locale, écouter la réponse et transcrire localement sans conserver le son. Caméra ouverte, JPEG et MP4 seulement si demandés. Sur accord appliquer=true. Garder visite. --timeout 240000.

```text
texte  string
secondes  integer = 6
images  integer = 0
video  boolean = false
appliquer  boolean = false
visite  string | null = null
```
