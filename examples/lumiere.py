"""Exemple d'adaptateur local sans modèle. Mesure la luminance de chaque JPEG."""

import io
import json
import sys

from PIL import Image, ImageStat


def analyser(flux):
    vues = []
    while taille := flux.read(4):
        if len(taille) != 4 or len(vues) >= 16:
            raise ValueError("Encadrement invalide")
        n = int.from_bytes(taille, "big")
        contenu = flux.read(n)
        if len(contenu) != n or not n:
            raise ValueError("Vue incomplète")
        with Image.open(io.BytesIO(contenu), formats=["JPEG", "PNG"]) as image:
            luminance = ImageStat.Stat(image.convert("L"))
            vues.append({
                "index": len(vues),
                "taille": list(image.size),
                "luminance_moyenne": round(luminance.mean[0], 1),
                "ecart_type": round(luminance.stddev[0], 1),
            })
    if not vues:
        raise ValueError("Aucune image")
    return {"vues": vues, "lecture": "Luminance 0–255. Aucune détection de personne ou d’objet."}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit("Ce premier exemple mesure seulement la lumière.")
    print(json.dumps(analyser(sys.stdin.buffer), ensure_ascii=False))
