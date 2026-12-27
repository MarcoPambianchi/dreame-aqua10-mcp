# Repérer des personnes et des objets sur le processeur

[Accueil](../README.md) · [Caméra et médias](MEDIAS.md) · [Installation](INSTALLATION.md)

L’option `objets` propose des rectangles pour 80 catégories COCO, dont les personnes, les chats, les chiens, les chaises et les bouteilles. Elle fonctionne sans carte graphique, service permanent ni compte d’analyse. Elle ne reconnaît aucune identité et ne réalise aucun apprentissage.

## Installer

Depuis la racine du projet, sous Linux x86-64 avec glibc 2.27 ou ultérieure et [uv](https://docs.astral.sh/uv/getting-started/installation/), après l’installation du serveur, lancez les commandes suivantes.

```bash
./examples/objets-installer.sh
export DREAME_ANALYSE="$PWD/examples/objets"
```

L’[installateur](../examples/objets-installer.sh) crée un environnement Python 3.13 séparé dans `.deps/objets/`. Il télécharge les dépendances et le modèle, vérifie les empreintes SHA-256 et exécute une première détection sur une image noire créée en mémoire. Il laisse `.venv/` intact. Une fois installé, le détecteur traite les images en mémoire, sans les enregistrer ni les envoyer sur le réseau. Le [client MCP et le robot](../SECURITY.md) ont leurs propres accès réseau.

## Essayer sans robot

Dans le même terminal, ce test facultatif télécharge un [exemple public d’OpenCV](https://github.com/opencv/opencv/blob/4.13.0/samples/data/basketball1.png), vérifie le fichier et appelle le même adaptateur que le serveur. Il ne demande aucun identifiant et n’ouvre aucune caméra.

```bash
.venv/bin/python - <<'PY'
import hashlib
import json
from urllib.request import urlopen
import medias

url = "https://raw.githubusercontent.com/opencv/opencv/4.13.0/samples/data/basketball1.png"
with urlopen(url, timeout=30) as reponse:
    image = reponse.read()
if hashlib.sha256(image).hexdigest() != "ba06f6701f7260998b430c39b6557f775497e6ce7b1a74f0b7ea6af371bf54a6":
    raise SystemExit("Empreinte inattendue pour l’image d’exemple.")
print(json.dumps(medias.modele([image]), ensure_ascii=False, indent=2))
PY
```

Lors de l’essai sur CPU, le détecteur a proposé deux personnes sur cette image de 640 × 480 pixels. La première proposition avait un score de 0,831 et un cadre `[30, 83, 162, 477]`. Les scores peuvent varier selon la machine.

## Lire une capture

Lancez votre client avec la variable `DREAME_ANALYSE` définie ci-dessus. Si le client filtre les variables, indiquez le chemin absolu de [l’exécutable](../examples/objets) dans l’environnement du serveur et redémarrez ce dernier. Appelez `get_analyse` avec le seul argument `fichier`. Utilisez le nom d’un JPEG ou MP4 déjà obtenu, ou `direct` si un flux est ouvert.

- Chaque élément de `vues` décrit une image. `index` commence à zéro et `taille` indique la largeur puis la hauteur. Pour les vidéos, le serveur ajoute `instant_s`.
- Chaque proposition donne `classe`, `score` et `cadre`. Les quatre coordonnées en pixels correspondent aux bords gauche, supérieur, droit et inférieur, depuis le coin supérieur gauche de l’image.
- Le score sert à comparer les propositions. Un objet peut être confondu avec un autre ou passer inaperçu, notamment près du sol et à contre-jour. **Une liste vide ne prouve pas que la pièce est vide.**
- Laissez `visages`, `mouvement`, `profondeur` et `corps` à `false`. Le détecteur refuse ces options et le relief. Pour la pose du corps, le serveur conserve la détection principale et signale la pose indisponible.

Pour désactiver l’option, retirez d’abord `--ia` des arguments du lanceur. Si vous souhaitez conserver la voix locale, définissez `DREAME_TTS=local` et `DREAME_ASR=local`. Retirez ensuite `DREAME_ANALYSE` de la configuration du client, ou tapez `unset DREAME_ANALYSE` dans le terminal de lancement, puis relancez le serveur. Si une empreinte est refusée, vérifiez les sources et archivez `.deps/objets/` avant de réinstaller.

## Sources et conditions

- [NanoDet-Plus m 1,5× 416, OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/25f423d0e04c31a17254620e58febd7386da523b/models/object_detection_nanodet) distribue les fichiers de ce modèle sous [licence Apache 2.0](https://github.com/opencv/opencv_zoo/blob/25f423d0e04c31a17254620e58febd7386da523b/models/object_detection_nanodet/LICENSE). Le [modèle ONNX de novembre 2022](https://github.com/opencv/opencv_zoo/blob/25f423d0e04c31a17254620e58febd7386da523b/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx) de 3 800 954 octets est téléchargé séparément. Son empreinte SHA-256 est `4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186`.
- L’[adaptateur](../examples/objets.py) utilise les paramètres de la [démonstration d’OpenCV](https://github.com/opencv/opencv_zoo/blob/25f423d0e04c31a17254620e58febd7386da523b/models/object_detection_nanodet/demo.py). Il retient les scores supérieurs à 0,35 et retire les doublons par classe avec un seuil de recouvrement de 0,6.
- Les distributions binaires de [NumPy 2.4.3](https://pypi.org/project/numpy/2.4.3/) et [OpenCV Python headless 4.13.0.92](https://pypi.org/project/opencv-python-headless/4.13.0.92/) conservent leurs licences et avis respectifs. Ce dépôt n’inclut ni ces paquets, ni le modèle, ni l’image d’essai.
