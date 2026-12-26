"""Adaptateur ponctuel du Gardien pour le Dreame. Pas d'inscription dans l'inventaire du séjour."""

import contextlib
import io
import json
import os
import sys
from pathlib import Path

import numpy as np

GARDIEN = Path(os.environ.get("DREAME_GARDIEN", "."))


def choisir(n, total):
    if not 1 <= n <= total:
        raise ValueError("Nombre d’images insuffisant.")
    return [total // 2] if n == 1 else [round(k * (total - 1) / (n - 1)) for k in range(n)]


def groupes(lignes, nms, noms, seuil, aire):
    observations = []
    classes = sorted({int(r[5]) for r in lignes})
    for ident in classes:
        boites = [r for r in lignes if int(r[5]) == ident and r[4] >= seuil]
        for x, y, d, b, score, *_ in nms(boites):
            if (d - x) * (b - y) < aire:
                continue
            observations.append(
                {
                    "classe": noms.get(ident, f"COCO {ident}"),
                    "score": round(float(score), 3),
                    "cadre": [round(t) for t in (x, y, d, b)],
                }
            )
    return observations


def lire_images(contenu):
    """JPEG/PNG ou liste de JPEG encadrés par leur longueur, produits par le serveur."""
    import cv2

    if contenu.startswith((b"\xff\xd8", b"\x89PNG")):
        images = [contenu]
    else:
        images = []
        while len(contenu) >= 4 and len(images) < 16:
            n = int.from_bytes(contenu[:4], "big")
            if n < 1 or n > len(contenu) - 4:
                raise ValueError("Image tronquée")
            images.append(contenu[4 : n + 4])
            contenu = contenu[n + 4 :]
        if contenu or not images:
            raise ValueError("Format de la séquence refusé")
    vues = [cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR) for b in images]
    if any(v is None or v.shape != vues[0].shape for v in vues):
        raise ValueError("Trame invalide")
    return vues


def echantillon_profondeur(matrice, pas=4):
    """Sous-échantillonnage régulier du résultat numérique, aucune distance en mètres."""
    d = np.asarray(matrice)
    if d.ndim != 2 or not d.size or not np.isfinite(d).all() or float(d.max()) <= float(d.min()):
        raise ValueError("Profondeur indisponible")
    grille = np.rint(np.clip(d[::pas, ::pas], 0, 1) * 255).astype(np.uint8)
    return {
        "modele": "Depth Anything V2 small",
        "source": "une image",
        "metrique": False,
        "laser": False,
        "pas_pixels": pas,
        "taille_image": [d.shape[1], d.shape[0]],
        "dimensions": [grille.shape[1], grille.shape[0]],
        "lecture": "proximite[y][x], 255 le plus proche dans cette vue. Aucune comparaison absolue entre vues.",
        "proximite": grille.tolist(),
    }


def analyser(vues, visages=False, mouvement=False, profondeur=False):
    import modeles_client as client
    import objects
    import reid

    etat = client.ping()
    if not etat or "rfdetr_l" not in etat["sessions"]:
        raise RuntimeError("RF-DETR indisponible")
    h, w = vues[0].shape[:2]
    modele = client.SessionDistante("rfdetr_l")
    rapport = {"taille": [w, h], "detecteur": "RF-DETR-L", "vues": []}
    noms = {0: "personne", **objects.COCO_FR, **objects.ANIMALS_FR}
    if visages:
        if "cvlface" not in etat["appels"] or "face.detection" not in etat["sessions"]:
            raise RuntimeError("Service de visages indisponible")
        import face
    try:
        for i in choisir(min(3, len(vues)), len(vues)):
            vue = vues[i]
            nom, blob = reid.entree_detr(modele, vue)
            lignes = reid.lignes_detr(modele, modele.run(None, {nom: blob}), w, h, objects.OBJ_CONF)
            obs = groupes(lignes, reid._nms, noms, objects.OBJ_CONF, objects.MIN_AREA_FRAC * w * h)
            ligne = {"index": i, "propositions": obs}
            if profondeur:
                import depth

                valeurs = depth.proximity_for_boxes(vue, [o["cadre"] for o in obs])
                if valeurs is not None:
                    for o, p in zip(obs, valeurs):
                        o["profondeur_relative"] = p
                rapport["profondeur"] = (
                    "Depth Anything V2 small. Proximité relative à cette seule image, aucune unité physique."
                )
            if visages:
                # « Salon » sélectionne le référentiel local et son seuil.
                # Aucun apprentissage, aucune zone statique de caméra fixe.
                detections = face.identify(vue, camera=os.environ.get("DREAME_REFERENTIEL", "Salon"), apprendre=False, statiques=False)
                ligne["visages"] = [
                    {"nom": f["name"], "score": f["score"], "cadre": [int(t) for t in f["bbox"]]}
                    for f in detections
                ]
            rapport["vues"].append(ligne)
    finally:
        modele.fermer()
    if mouvement:
        action = "vjepa2-vitl-ssv2"
        if not 8 <= len(vues) <= 16:
            rapport["geste"] = {"disponible": False, "raison": "8 à 16 trames nécessaires."}
        elif not (client.ping() or {}).get("video_modeles", {}).get(action, {}).get("charge"):
            rapport["geste"] = {
                "disponible": False,
                "raison": "La tête d’action de V-JEPA n’est pas en mémoire.",
            }
        else:
            try:
                _, meta = client.video_action(np.stack(vues)[:, :, :, ::-1], modele=action)
                rapport["geste"] = {
                    "disponible": True,
                    "modele": action,
                    "limite": "Hypothèses de gestes main-objet même si le sujet est immobile, à recouper.",
                    **{k: meta[k] for k in ("verbe", "top", "groupes") if k in meta},
                }
            except (RuntimeError, ValueError, client.ModelesIndisponibles):
                rapport["geste"] = {"disponible": False, "raison": "Service vidéo occupé ou fenêtre refusée."}
    rapport["lecture"] = (
        "Vues mobiles. Scores indicatifs. Une absence de détection ne démontre pas une absence."
    )
    return rapport


def squelettes(vues):
    """Points articulaires dans l'image. Aucun calibrage ni apprentissage du séjour."""
    from types import SimpleNamespace

    sys.path.insert(0, str(GARDIEN.parent / "mot-eveil"))
    import gestuelle

    nom = gestuelle.NOMS_MODELES[0]
    moteur = SimpleNamespace(pose=gestuelle._session(nom, carte=False))
    points = [
        "nez",
        "oeil_g",
        "oeil_d",
        "oreille_g",
        "oreille_d",
        "epaule_g",
        "epaule_d",
        "coude_g",
        "coude_d",
        "poignet_g",
        "poignet_d",
        "hanche_g",
        "hanche_d",
        "genou_g",
        "genou_d",
        "cheville_g",
        "cheville_d",
    ]
    resultats = []
    for i, vue in enumerate(vues):
        gestuelle.Gestuelle.personnes(moteur, vue)
        sujets = [
            {"cadre": s["boite"], "score": s["score"], "points": dict(zip(points, s["kp"], strict=True))}
            for s in moteur.squelettes
        ]
        resultats.append({"index": i, "propositions": sujets})
    return {
        "modele": nom,
        "lecture": "COCO 2D [x, y, score] en pixels de l’image. Un point masqué peut être extrapolé. Ni identité ni distance.",
        "vues": resultats,
    }


def principal():
    if not GARDIEN.is_absolute():
        sys.exit("Définir DREAME_GARDIEN.")
    sys.path.insert(0, str(GARDIEN))
    os.environ.update(
        MODELES_SOCK=str(GARDIEN / "state/run/modeles.sock"),
        CUDA_VISIBLE_DEVICES="",
        FACE_FORCE_CPU="1",
        FACE_ENCODEUR="cvlface",
        FACE_YOLO_FALLBACK="0",
        NO_ALBUMENTATIONS_UPDATE="1",
    )
    with contextlib.redirect_stdout(io.StringIO()):
        vues = lire_images(sys.stdin.buffer.read())
        if "--corps" in sys.argv:
            resultat = squelettes(vues)
        elif "--relief" in sys.argv:
            import depth

            resultat = echantillon_profondeur(depth.depth_map(vues[0]))
        else:
            resultat = analyser(
                vues, "--visages" in sys.argv, "--mouvement" in sys.argv, "--profondeur" in sys.argv
            )
    print(json.dumps(resultat, ensure_ascii=False))


if __name__ == "__main__":
    principal()
