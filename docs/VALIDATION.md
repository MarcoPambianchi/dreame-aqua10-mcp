# Ce qui a été vérifié

[Accueil](../README.md) · [Commandes d’essai](../CONTRIBUTING.md) · [Dépendances](DEPENDANCES.md)

## Périmètre de référence

Le développement initial a utilisé un **Dreame Aqua10 Ultra Roller Complete**, identifiant de modèle `dreame.vacuum.r9547a`, micrologiciel `4.3.9_3955`, région européenne. Les observations suivantes décrivent ce couple matériel et logiciel. Le paquet de distribution a été retesté avec des données synthétiques, sans refaire de mission sur un logement.

## Vérifications de la version 0.2

- Les 61 outils de la version de référence sont disponibles. La distribution exige de nommer la personne recherchée dans `get_contact`. Aucune personne n’est préconfigurée.
- Le code de cette version a relu l’état, la batterie, les cartes, les profils des pièces et la liste des programmes sur le robot de référence. L’essai a utilisé la session existante via un adaptateur de coffre local. Aucune tâche ni modification de réglage n’a été envoyée. Le stockage Secret Service a été testé séparément dans une session D-Bus isolée.
- Les deux clients XP2P recompilés étaient identiques aux exécutables de référence. Une voix Piper a été convertie au format FLV d’interphone puis décodée et transcrite par Vosk sur processeur, en mémoire. Le bruit réel du microphone et de la pièce n’est pas reproduit. La retranscription peut varier.
- NanoDet a été testé sur des images publiques et un clip fragmenté produit avec le convertisseur du projet. Il fournit des propositions de classes et de rectangles. Les fonctions d’identité, de gestes, de squelette et de profondeur nécessitent encore des modèles externes. Les capteurs de présence et la configuration des sols appartiennent à chaque installation.

## Essais sur le matériel de référence

- La connexion Dreamehome, les états de tâche, la carte, les historiques, les profils, la réception de trames pendant les déplacements et des sauvegardes de carte ont été lus. Le connecteur repose sur les interfaces Dreamehome et XP2P. Il ne s’agit pas d’un contrôleur Matter.
- Le catalogue a présenté 72 réglages sur 103 examinés, dont 53 modifiables dans l’état observé. Les aperçus ont été testés. Ces chiffres ne signifient pas que 53 changements ont été exécutés sur l’appareil. Une capacité déclarée par le firmware ne prouve pas que le capteur est actif à cet instant.
- Les essais ont inclus un déplacement sans nettoyage, le retour à la base, des captures JPEG, une courte vidéo, la LED et un dialogue avec émission et retour audio. Le cadrage d’une personne depuis le sol reste incertain. Le retour en charge et les opérations de station sont des états distincts.
- La liste des horaires natifs a pu être consultée et la préparation d’un ajout simulée. Le réglage d’un profil permanent ne prouve pas la création d’un horaire.
- Des cartes de nettoyage et des indications d’obstacles et de reprises sont exploitables. Aucun indice n’étalonne à lui seul la saleté résiduelle d’un sol ni la quantité d’eau effectivement déposée.

## Ce qui demande encore une confirmation sur appareil

- **Écriture d’horaires.** Les ajouts, changements, activations et désactivations réécrivent la propriété 8.2. Une suppression utilise l’action native `DELETE_TASK_AIID` sur le numéro demandé, suivie d’une relecture de la liste. Les tests de la liste complète et de conservation des champs inconnus utilisent des doubles. Le [codec de l’amont](https://github.com/thehesiod/dreame-cli/blob/203ef3c507d5d3aaab4627323eaed6e9f71ebdf6/src/dreame_cli/schedule.py) a été établi sur une autre gamme. Vérifiez notamment le mode 1 de lavage seul, l’affichage du premier horaire dans l’application et son premier départ.
- **Éditions et entretien.** Le projet couvre dix opérations de carte, sept types de zones, les plages horaires, les profils, les raccourcis existants et l’entretien. Les essais logiciels vérifient les contrôles et les réponses. Les modifications de cartes, remises à zéro, suppressions et combinaisons de réglages n’ont pas toutes été exécutées pour de vrai.
- **Direct et audio.** Le partage du direct entre processus a été exercé sur un flux synthétique. La limite de 120 secondes est celle du connecteur et ne garantit pas une session réelle de cette durée. Le micro utilisé séparément reste expérimental. Les annonces d’appel et les routines autonomes de la station peuvent rester actives.
- **Mesure laser.** Les relevés disponibles sont des positions XY, des grilles et des classifications issues de la navigation. Sur 234 trames examinées pendant les essais initiaux, aucun flux brut de rayons avec angle et distance n’a été établi. Le pas de grille de certaines archives est de 50 mm. Ce pas n’est pas une précision de positionnement. Les codes LDS n’ont pas d’échelle de hauteur confirmée, la pile ne fournit ni scanner 3D instantané ni localisation humaine au LiDAR.
- **Compatibilité.** Les résultats ne valident pas les autres variantes Aqua10, les comptes comportant plusieurs robots de ce modèle ou l’ensemble des versions du micrologiciel. Les comptes tiers, moteurs de voix et modèles d’image exigent leur propre configuration.

## Vérifications de la distribution

- Installation à partir des révisions Git distantes avec Python 3.13. Chargement du catalogue à partir des sources du pilote. Contrôle du correctif malgré des réglages Git personnalisés.
- Connexion d’un client Python par stdio puis interrogation via MCPorter. 61 outils distincts, 34 lectures et 27 commandes avec `appliquer=false`. Transfert PNG, simulations sans accès et refus d’entrées ambiguës.
- Tests Python sur doubles du robot, cartes et horaires synthétiques, coffre simulé, erreurs de média, appels concurrents, analyse de luminance et flux FFmpeg local. La prise en charge du coffre utilisateur systemd est testée avec un double, sans prétendre la valider sur toutes les distributions.
- Construction Linux x86-64 des deux exécutables XP2P depuis les révisions distantes. Les deux résultats étaient identiques octet par octet aux clients utilisés lors des essais matériels. Le compilateur a émis des avertissements dans les composants tiers.
- Conversion audio FLV réelle depuis une réponse PCM de test et contrat de transcription vérifié avec un service local factice. Aucun appel au robot ou à un modèle d’IA n’est requis pour ces tests.
- Six tests Node.js de l’atlas. Vérification hors ligne dans Chromium sur ordinateur et écran mobile, avec la démo et un export produit par le décodeur à partir d’une archive de test.

Les scénarios et données de test se trouvent dans [tests](../tests/) et [atlas](../atlas/). Ils ne contiennent aucun plan ni enregistrement du lieu des essais.
