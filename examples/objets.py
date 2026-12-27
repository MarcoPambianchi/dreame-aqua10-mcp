"""NanoDet-Plus 416 sur CPU. Entrée et sortie documentées dans docs/OBJETS.md."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

MODELE = Path(__file__).resolve().parents[1] / ".deps/objets/nanodet.onnx"
REVISION = "25f423d0e04c31a17254620e58febd7386da523b"
SHA256 = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
# Paramètres de la démonstration OpenCV Zoo, modèle de novembre 2022.
COTE, SEUIL, IOU = 416, 0.35, 0.6
CLASSES = (
    "personne|vélo|voiture|moto|avion|bus|train|camion|bateau|feu de circulation|"
    "borne incendie|panneau stop|parcmètre|banc|oiseau|chat|chien|cheval|mouton|vache|"
    "éléphant|ours|zèbre|girafe|sac à dos|parapluie|sac à main|cravate|valise|frisbee|"
    "skis|snowboard|ballon|cerf-volant|batte de baseball|gant de baseball|skateboard|"
    "planche de surf|raquette de tennis|bouteille|verre à vin|tasse|fourchette|couteau|"
    "cuillère|bol|banane|pomme|sandwich|orange|brocoli|carotte|hot-dog|pizza|beignet|"
    "gâteau|chaise|canapé|plante en pot|lit|table à manger|toilettes|téléviseur|"
    "ordinateur portable|souris|télécommande|clavier|téléphone portable|four à micro-ondes|"
    "four|grille-pain|évier|réfrigérateur|livre|horloge|vase|ciseaux|ours en peluche|"
    "sèche-cheveux|brosse à dents"
).split("|")


def poids(installer=False):
    telecharger = installer and not MODELE.exists()
    if telecharger:
        from urllib.request import urlopen

        url = (f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{REVISION}/"
               "models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx")
        with urlopen(url, timeout=60) as reponse:
            contenu = reponse.read(3_800_954 + 1)  # Taille du pointeur Git LFS, plus un octet.
    else:
        contenu = MODELE.read_bytes()
    if hashlib.sha256(contenu).hexdigest() != SHA256:
        raise ValueError("Empreinte NanoDet invalide. Vérifier la source ou archiver .deps/objets.")
    if telecharger:
        with MODELE.open("xb") as fichier:
            fichier.write(contenu)
    return contenu


def candidats(sorties):
    """Les quatre distances à chaque centre sont codées par huit valeurs chacune."""
    for pas, scores, logits in zip((8, 16, 32), sorties[::2], sorties[1::2], strict=True):
        largeur = COTE // pas
        if scores.shape != (1, largeur**2, 80) or logits.shape != (1, largeur**2, 32):
            raise ValueError("Sorties NanoDet inattendues.")
        if not np.isfinite(scores).all() or not np.isfinite(logits).all():
            raise ValueError("Sorties NanoDet invalides.")
        indices = np.flatnonzero(scores[0].max(axis=1) > SEUIL)
        for i in indices:
            classe = int(scores[0, i].argmax())
            valeurs = logits[0, i].reshape(4, 8)
            p = np.exp(valeurs - valeurs.max(axis=1, keepdims=True))
            g, h, d, b = pas * (p @ np.arange(8)) / p.sum(axis=1)
            ligne, colonne = divmod(int(i), largeur)
            x, y = (colonne + 0.5) * pas - 0.5, (ligne + 0.5) * pas - 0.5
            yield classe, float(scores[0, i, classe]), (x - g, y - h, x + d, y + b)


def detecter(cv, reseau, image):
    h, w = image.shape[:2]
    # Conserver les proportions puis retirer les marges lors du retour aux pixels.
    nw, nh = max(1, w * COTE // max(w, h)), max(1, h * COTE // max(w, h))
    x, y = (COTE - nw) // 2, (COTE - nh) // 2
    rgb = np.zeros((COTE, COTE, 3), dtype=np.float32)
    rgb[y:y + nh, x:x + nw] = cv.resize(image, (nw, nh), interpolation=cv.INTER_AREA)[:, :, ::-1]
    rgb -= (103.53, 116.28, 123.675)
    rgb /= (57.375, 57.12, 58.395)
    reseau.setInput(cv.dnn.blobFromImage(rgb))
    sorties = reseau.forward(reseau.getUnconnectedOutLayersNames())
    cadres, scores, classes = [], [], []
    for classe, score, cadre in candidats(sorties):
        coins = (np.reshape(cadre, (2, 2)) - (x, y)) / (nw, nh)
        (g, haut), (d, bas) = np.rint(coins.clip(0, 1) * (w, h)).astype(int).tolist()
        if g < d and haut < bas:
            cadres.append([g, haut, d - g, bas - haut])
            scores.append(score)
            classes.append(classe)
    propositions = []
    if cadres:
        for i in cv.dnn.NMSBoxesBatched(cadres, scores, classes, SEUIL, IOU):
            g, haut, largeur, hauteur = cadres[i]
            propositions.append({"classe": CLASSES[classes[i]], "score": round(scores[i], 3),
                                 "cadre": [g, haut, g + largeur, haut + hauteur]})
    return propositions


def analyser(flux, cv, reseau):
    vues = []
    while taille := flux.read(4):
        if len(taille) != 4 or len(vues) >= 16:
            raise ValueError("Encadrement invalide.")
        n = int.from_bytes(taille, "big")
        contenu = flux.read(n)
        if len(contenu) != n or not contenu.startswith((b"\xff\xd8", b"\x89PNG\r\n\x1a\n")):
            raise ValueError("Image absente, tronquée ou de format inconnu.")
        image = cv.imdecode(np.frombuffer(contenu, np.uint8), cv.IMREAD_COLOR)
        if image is None:
            raise ValueError("Image illisible.")
        vues.append({"index": len(vues), "taille": list(image.shape[1::-1]),
                     "propositions": detecter(cv, reseau, image)})
    if not vues:
        raise ValueError("Aucune image.")
    return {"detecteur": "NanoDet-Plus 416 (CPU)", "vues": vues,
            "lecture": "Scores indicatifs. Une absence de détection ne démontre pas une absence."}


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--installer"]):
        sys.exit("Option non prise en charge.")
    import cv2

    installer = sys.argv[1:] == ["--installer"]
    try:
        net = cv2.dnn.readNetFromONNX(np.frombuffer(poids(installer), np.uint8))
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        if installer:
            detecter(cv2, net, np.zeros((COTE, COTE, 3), dtype=np.uint8))
        else:
            print(json.dumps(analyser(sys.stdin.buffer, cv2, net), ensure_ascii=False, allow_nan=False))
    except ValueError as erreur:
        sys.exit(str(erreur))
    except (OSError, cv2.error):
        sys.exit("Échec de la lecture ou du traitement local. Vérifier l’installation du détecteur.")
