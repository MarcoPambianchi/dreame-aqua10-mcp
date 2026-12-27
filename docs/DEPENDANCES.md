# Architecture, versions et provenance

[Accueil](../README.md) · [Installer](INSTALLATION.md) · [Contribuer](../CONTRIBUTING.md)

## Chemin d’un appel

Le client lance [dreame-mcp](../dreame-mcp) en transport stdio. [serveur.py](../serveur.py) enregistre les outils, lit la session du coffre et sélectionne le robot. Les ordres passent par le pilote Dreamehome. Les analyses locales et les consultations d’exports utilisent des fichiers privés. Aucun service MCP permanent n’est requis.

- **Accès et coordination** — [acces.py](../acces.py), [stockage.py](../stockage.py), [configuration.py](../configuration.py), [coordination.py](../coordination.py), [annonces.py](../annonces.py) et [contact.py](../contact.py).
- **Nettoyage** — [lavage.py](../lavage.py), [profils.py](../profils.py), [programmes.py](../programmes.py), [raccourcis.py](../raccourcis.py) et [plages.py](../plages.py).
- **Réglages et capteurs** — [reglages.py](../reglages.py), [detection.py](../detection.py), [entretien.py](../entretien.py) et [signaux.py](../signaux.py).
- **Carte et mesures** — [terrain.py](../terrain.py), [cartographie.py](../cartographie.py), [zones.py](../zones.py), [trames.py](../trames.py), [laser.py](../laser.py), [evolution.py](../evolution.py) et [apercus.py](../apercus.py). Les exports s’ouvrent avec [Atlas](../atlas/README.md).
- **Audiovisuel** — [vision.py](../vision.py), [flux.py](../flux.py), [medias.py](../medias.py) et [perception.py](../perception.py). Les interactions avec le robot sont distinctes des traitements de la voix et de l’image.

## Dépendances Python

1. [thehesiod/dreame-cli, 203ef3c](https://github.com/thehesiod/dreame-cli/tree/203ef3c507d5d3aaab4627323eaed6e9f71ebdf6) fournit le client, les primitives de contrôle et les codecs. [MIT, Alexander Mohr](../licenses/dreame-cli-MIT.txt).
2. [Tasshack/dreame-vacuum, v2.0.5](https://github.com/Tasshack/dreame-vacuum/tree/fb5d3754fa1cef4247f6506cae5dd6731cbf0477) fournit le protocole, le décodage des cartes et les descriptions d’entités. [MIT, Tasshack](../licenses/dreame-vacuum-MIT.txt). L’installateur fixe explicitement cette révision à la place de la référence de sous-module initiale.
3. Le fichier [uv.lock de l’amont](https://github.com/thehesiod/dreame-cli/blob/203ef3c507d5d3aaab4627323eaed6e9f71ebdf6/uv.lock) fixe les versions du socle, dont le SDK MCP Python. L’installation utilise [uv sync --frozen](https://docs.astral.sh/uv/concepts/projects/sync/). L’option de tests ajoute pytest.

Le [correctif distribué](../patches/dreame-cli.patch) porte sur deux fichiers du premier projet. Il conserve les données des cartes lorsqu’on lit leur inventaire, ajoute le matériau, le sens du parquet et la rotation, et prépare les paramètres du sol et de l’ordre des pièces. Il évite des tâches en arrière-plan dans le décodeur autonome et refuse de confirmer une option remontée plusieurs fois. Les tests du pilote sont dans [tests/driver](../tests/driver/). L’installation ne touche à aucun autre environnement Python.

## Options caméra et interphone

- [giogandola98/ha-dreame-camera](https://github.com/giogandola98/ha-dreame-camera/tree/f7d276f94327b40ce8760c6225377eef88765a1a) fournit le pont caméra. [MIT, giogandola98](../licenses/ha-dreame-camera-MIT.txt).
- [Web3Dave/dreame-vacuum-unlocked](https://github.com/Web3Dave/dreame-vacuum-unlocked/tree/e03b10bba4cecd4a8a1a7a62e7eb4a77d96afcb0) fournit les sources du client interphone, le convertisseur audio et les bibliothèques statiques nécessaires à la construction locale.
- Le [SDK Tencent XP2P Linux v2.4.50](https://github.com/tencentyun/iot-p2p-build/releases/tag/v2.4.50) contient les objets liés avec GCC 9. Le script vérifie les révisions Git et trois empreintes SHA-256 avant la compilation. Il demande le transport UDP, une qualité standard pour l’interphone et écarte deux interrogations de capacités bloquantes lors de l’ouverture.
- [FFmpeg et ffprobe](https://ffmpeg.org/) assurent le décodage, le multiplexage et l’échantillonnage sur l’hôte. Les bibliothèques graphiques, vocales et modèles locaux sont à fournir séparément. Voir [les contrats d’intégration](MEDIAS.md).

Le dépôt ne redistribue ni les sources de Web3Dave, ni les bibliothèques du SDK, ni les images Docker ou binaires de ces projets. Aucune licence de redistribution générale n’a été identifiée pour les deux premiers éléments dans les versions examinées. Vérifiez leurs conditions et vos droits d’utilisation avant d’installer cette option.

## Options sur processeur

L’option `--ia` lance des programmes locaux séparés. Aucun poids de modèle ou exécutable tiers n’est inclus dans les archives de ce dépôt. Les installateurs téléchargent ces composants depuis leurs sources respectives. Consultez leurs conditions avant installation.

- [Piper 1.4.2](https://pypi.org/project/piper-tts/1.4.2/) et [documentation](https://github.com/OHF-Voice/piper1-gpl) pour la synthèse. La fiche [fr_FR-siwis-medium](https://huggingface.co/rhasspy/piper-voices/blob/6992629d6fdfcf57cbf19cae34e747a532a390f6/fr/fr_FR/siwis/medium/MODEL_CARD) décrit le corpus français SIWIS de l’Université d’Édimbourg et les conditions du corpus.
- [Vosk 0.3.45](https://pypi.org/project/vosk/0.3.45/) avec [vosk-model-small-fr-0.22](https://alphacephei.com/vosk/models) pour la reconnaissance française. Les révisions des paquets et les empreintes sont dans [voix-requis.txt](../examples/voix-requis.txt) et [voix.py](../examples/voix.py).
- [NanoDet et OpenCV](OBJETS.md) pour la détection d’objets et de personnes, avec empreintes des dépendances et du modèle dans [l’installateur](../examples/objets-installer.sh) et [le détecteur](../examples/objets.py).

## Droits

L’[autorisation d’utilisation](../LICENSE) couvre le code original et sa documentation. Les avis de licence des composants tiers identifiés figurent dans [licenses](../licenses/). Les trois avis MIT concernent ces projets et les extraits qui en dérivent. Ils ne constituent pas une licence générale pour le code original de ce dépôt. La visibilité du dépôt et la concession de droits sont des décisions séparées, comme le décrit [GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository). Les marques citées appartiennent à leurs titulaires.
