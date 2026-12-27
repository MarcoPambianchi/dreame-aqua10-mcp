# Caméra, interphone et traitements locaux

[Accueil](../README.md) · [Navigation](USAGES.md#5-se-déplacer-sans-lancer-de-ménage) · [Sécurité](../SECURITY.md)

Ces options sont indépendantes du serveur de nettoyage. Vérifiez que vous pouvez ouvrir la caméra dans l’application Dreamehome, puis refermez l’appel. Obtenez l’accord des personnes concernées. Le robot peut annoncer l’ouverture et la fermeture d’un appel même si le volume de navigation est réduit.

## Construire les clients caméra et interphone

L’option XP2P cible Linux x86-64 avec Docker, Git, FFmpeg et ffprobe. Elle utilise le compte Dreamehome et le code caméra du propriétaire. [Les versions et les conditions des tiers](DEPENDANCES.md) sont à examiner avant le téléchargement. Le dépôt ne contient ni SDK Tencent ni exécutable précompilé.

Depuis la racine du dépôt après `./installer.sh` et la connexion au compte, exécutez les commandes suivantes.

```bash
./preparer-xp2p.sh
./dreame-mcp camera
./dreame-mcp verifier
```

La première commande télécharge les deux sources épinglées dans le répertoire privé, prépare une image de compilation Ubuntu 20.04 avec GCC 9 et CMake puis lance [construire-xp2p.sh](../construire-xp2p.sh). Le montage transmis au conteneur de compilation est limité au dossier de sources de travail. Le téléchargement initial nécessite le réseau. La compilation finale fonctionne avec `--network=none`.

Conservez les deux exécutables `xp2p_bridge_udp` et `p2p_intercom_udp` ainsi que le clone contenant `dreame_lib/flv_audio.py`. Ce dernier convertit la voix en paquets audio. Le diagnostic vérifie la présence des exécutables sans ouvrir d’appel. La saisie du code ne prouve pas sa validité sur l’appareil. Après un refus de code, vérifiez manuellement l’accès dans l’application avant tout nouvel essai.

## Choisir le bon mode

Les commandes ci-dessous sont **simulées**, même si le client caméra est installé.

```bash
mcporter call dreame.regarder --args '{"luminosite":100}'
mcporter call dreame.filmer --args '{"secondes":5,"images":4,"video":true}'
mcporter call dreame.flux_video --args '{"secondes":30,"luminosite":70}' --timeout 240000
mcporter call dreame.dialoguer --args '{"texte":"Bonjour, tu m’entends ?","secondes":6,"images":0,"video":false}' --timeout 240000
```

- **Photo.** `regarder` produit un JPEG sans demander le microphone. Utilisez le nom retourné avec `get_image` pour envoyer l’image à un modèle multimodal. Une photo d’obstacle déjà disponible se récupère avec `get_photo` ou `get_photo_carte`.
- **Séquence.** `filmer` produit un MP4 muet et/ou des JPEG datés. Durée de 1 à 15 secondes, de 0 à 16 images. Pour une rafale seule, choisissez `video=false` et au moins une image. Le nombre réel dépend des trames reçues.
- **Direct.** `flux_video` maintient un appel de 1 à 120 secondes sans micro. Lancez un second processus client pendant cet appel. `get_image` avec `fichier="direct"` lit la dernière vue, `get_vue` en garde une copie et `arreter_flux` demande l’arrêt. La trame active est remplacée à chaque nouvelle image. Un flux figé n’est pas présenté comme actuel.
- **Éclairage.** Pendant la photo, la vidéo ou le direct, `luminosite` accepte un entier de 40 à 100. Le serveur vérifie le réglage avant de le modifier et tente de le restituer. La lumière améliore parfois le contraste. Elle ne corrige pas l’angle très bas de la caméra.
- **Voix.** `parler` transmet une phrase. `dialoguer` émet la phrase et traite la réponse dans le même appel. L’écoute nécessite le canal vidéo. Sans moteur de transcription disponible, contrôlez `erreur_ecoute` avant de conclure. Un envoi réussi n’implique pas que la personne a entendu. Ne répétez pas une phrase si l’envoi est incertain.
- **Micro seul.** `ecouter` reste expérimental. Il ouvre le mode vidéo, essaie de décoder trois secondes et écrit un WAV privé. `dialoguer` traite la réponse sans enregistrer de WAV de réponse. Un adaptateur de transcription externe est responsable de sa propre conservation.

Lors d’une visite, transmettez sa clé `visite`. Pour une opération réelle, attendez la demande explicite du propriétaire avant `appliquer=true`. Si l’application occupe déjà la caméra, laissez-la terminer.

## Tester un analyseur sans télécharger de modèle

```bash
export DREAME_ANALYSE="$PWD/examples/analyse-lumiere"
```

Redémarrez le processus du serveur avec cette variable. Sur une capture JPEG existante, `get_analyse` avec `fichier` égal au nom de la capture retourne la luminance moyenne et sa dispersion entre pixels. Cet [exemple](../examples/lumiere.py) montre comment comparer deux éclairages. Il refuse les options qui nécessitent un vrai modèle.

Pour détecter des personnes et des objets sur le processeur sans fournir de service, utilisez le [guide NanoDet](OBJETS.md).

### Fournir son propre analyseur

`DREAME_ANALYSE` est le chemin absolu d’un exécutable local de confiance. Le serveur lui envoie sur l’entrée standard de 1 à 16 images compressées. Chaque image est précédée d’un entier non signé de 4 octets en ordre réseau donnant sa longueur en octets. L’exécutable doit renvoyer exclusivement un objet JSON sur la sortie standard. Il signale un échec par un code de sortie non nul. N’écrivez pas d’image ou d’informations sensibles dans le journal.

- Appel normal, options éventuelles `--visages`, `--mouvement` ou `--profondeur`. La réponse contient `vues`, une liste dont chaque objet donne un `index` à partir de zéro parmi les images reçues. Un objet peut comporter des propositions de classe, des scores et des rectangles en pixels. Le serveur utilise l’index pour dater une observation vidéo.
- `--corps` est une seconde invocation sur les mêmes images. Renvoyez `vues` et vos points articulaires. En cas d’échec, la détection principale peut rester disponible.
- `--relief` traite une seule image. Renvoyez `proximite`, matrice numérique en lignes, et précisez le modèle, la taille et le sens de lecture. Une profondeur relative n’est pas une distance en mètres.

Les gestes exigent une séquence vidéo. Une personne hors champ, occultée ou mal éclairée peut ne pas être détectée. N’utilisez jamais la seule absence de résultat pour conclure que le lieu est vide.

### Réutiliser une installation Klex existante

Sans `DREAME_ANALYSE`, `DREAME_GARDIEN` peut désigner le répertoire absolu du service de perception compatible avec [perception.py](../perception.py). Celui-ci utilise `venv-reid/bin/python`, le socket `state/run/modeles.sock` et les modules locaux `modeles_client`, `objects`, `reid`, `depth` et `face`. Le répertoire voisin `mot-eveil` fournit `gestuelle` et `livekit-wakeword/.venv-carte/bin/python` pour la pose. `DREAME_REFERENTIEL` choisit le référentiel de visages existant, par défaut `Salon`. L’adaptateur désactive l’apprentissage de visages.

Le code sait solliciter RF-DETR-L, CVLFace, une tête vidéo V-JEPA 2, la pose à 17 points et Depth Anything V2 selon leur disponibilité. Les services, leurs poids et les galeries privées ne sont pas intégrés à la distribution. Pour une autre infrastructure, préférez le contrat d’exécutable ci-dessus.

## Voix française sur processeur

Pour une installation sans service vocal existant, utilisez `./installer.sh --ia` et ajoutez `--ia` comme premier argument du lanceur. Cela active la synthèse française, la transcription et le [détecteur d’objets](OBJETS.md). La voix est une voix de démonstration française indépendante. Vous pouvez aussi installer uniquement l’audio après le serveur standard, puis sélectionner les moteurs séparément.

```bash
./examples/voix-installer.sh
export DREAME_TTS=local DREAME_ASR=local
./dreame-mcp verifier
```

L’installation vérifie les [sources et empreintes](DEPENDANCES.md) puis synthétise une phrase et la retranscrit en mémoire. Pour rejouer cet essai sans connexion au robot, lancez `.deps/voix/bin/python -I examples/voix.py tester`. Il n’ouvre ni microphone ni haut-parleur. Le résultat peut comporter des erreurs même sur cette voix. Confirmez toute instruction séparément.

La première installation de l’audio télécharge environ 105 Mo de modèles en plus des paquets Python. Conservez le dossier `.deps/voix`. L’exécution utilise le processeur et FFmpeg. Elle ne crée aucun serveur réseau. Pour une phrase émise sur le robot, les clients XP2P et le code caméra restent nécessaires. `dialoguer` vérifie la disponibilité de la transcription avant la prise de parole. Si une panne survient après l’émission, consultez `transmis` et `erreur_ecoute` avant de décider de la suite. `parler` peut fonctionner sans moteur de transcription.

## Voix et transcription

Sans l’argument `--ia`, vous pouvez remplacer un ou deux moteurs locaux par vos propres services. Les deux URL sont facultatives et doivent viser un service HTTP de confiance sur `127.0.0.1` ou `localhost`. Aucun proxy d’environnement ni redirection n’est utilisé par ces requêtes. Les ports de l’exemple sont fictifs.

```bash
export DREAME_TTS=http://127.0.0.1:5101/lire
export DREAME_ASR=http://127.0.0.1:5102
```

- Le serveur envoie à `DREAME_TTS` un POST JSON `{"texte":"Bonjour"}`. Réponse attendue HTTP 200, `Content-Type: audio/pcm`, mono 24 kHz signé 16 bits petit-boutiste, sans en-tête WAV. Deux secondes de silence amorcent le canal avant la phrase.
- Pour `DREAME_ASR`, le GET `/sante` doit répondre `{"charge":true}`. Le POST `/v1/audio/transcriptions` reçoit un formulaire multipart avec `file` (WAV mono 16 kHz) et `language=fr`, puis renvoie `{"text":"…"}`. L’adaptateur peut être une passerelle vers un service existant.

## Déduire une pièce avant de se déplacer

`DREAME_PRESENCE` désigne un exécutable local de confiance, sans argument, qui renvoie un objet JSON actualisé sur la sortie standard. Il ne doit pas provoquer de mouvement. Le [fichier de configuration](../examples/maison.example.toml) associe ses noms de pièces aux cartes Dreame. Pour une structure compatible Klex, utilisez [l’adaptateur](../examples/presence_klex.py) avec `DREAME_EMPLACEMENTS` pointant vers le module local.

Exemple fictif, avec une date volontairement ancienne pour éviter toute décision de déplacement.

```json
{
  "lecture_s": 1700000000,
  "validite_s": 60,
  "etat": {
    "source_presence": "registre",
    "presents": ["Alice"],
    "invites": [],
    "guest_count": 0,
    "residents": {"Alice": {"piece":"Laverie","present":true,"source":"capteur","niveau":"haute"}}
  },
  "mouvements": {"Laverie":{"age_s":4}}
}
```

Exprimez `lecture_s` en secondes Unix et les âges en secondes. Pour une zone équipée d’une caméra, le champ `etat.sejour.directs` est un dictionnaire des noms reconnus. Indiquez les zones autorisées dans la destination. Si l’identité reste incertaine, indiquez directement la pièce. `get_contact` n’effectue aucun déplacement. Le trajet vérifie la présence avant départ. Contrôlez-la de nouveau à l’arrivée avant d’ouvrir la caméra ou de parler.
