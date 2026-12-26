"""Lecture seule des cartes de récupération du R9547A. Aucun ordre de sauvegarde/restauration.

Formats de départ : rrgmc/dreame-control, docs/research/maps.md §12.2.
Le modèle testé écrit fine_large v1.7 en petit-boutiste, six octets par case.
Les codes du LDS et les bordures restent distincts des mesures brutes d'un scanner.
"""

import base64
import bz2
import io
import json
import math
import struct
import tarfile
import time
from collections import Counter
from datetime import datetime

import numpy as np
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError
from PIL import Image

import apercus

# La grille d'occupation annoncée par les quatre fichiers mesure 8192 × 8192.
# Ne jamais décompresser en mémoire une archive dépassant un plan complet à 1 octet/case.
LIMITE = 8192**2
ERREURS_ARCHIVE = (
    ValueError,
    AttributeError,
    KeyError,
    IndexError,
    TypeError,
    OverflowError,
    OSError,
    StopIteration,
    struct.error,
    tarfile.TarError,
    Image.DecompressionBombError,
)


def liste(d, carte_id):
    prop = d.get_props([PropKey(6, 9)]).get("6.9")
    if not prop:
        raise ToolError("Pas de liste de sauvegardes disponible.")
    ref = json.loads(prop) if isinstance(prop, str) else prop
    catalogue = json.loads(d.download_file(ref["object_name"]))
    groupes = [g["info"] for g in catalogue if g["id"] == carte_id]
    if len(groupes) != 1 or not groupes[0]:
        raise ToolError("Aucune sauvegarde lisible pour cette carte. Vérifier get_plans.")
    if any(not e.get("objname") or type(e.get("time")) is not int for e in groupes[0]):
        raise ToolError("Liste de sauvegardes incomplète.")
    return sorted(groupes[0], key=lambda e: e["time"], reverse=True)


def emplacement(d, carte_id):
    versions = liste(d, carte_id)
    if any(type(e.get("first")) is not int or e["first"] not in (0, 1, 2) for e in versions):
        raise ToolError("Type de sauvegarde inconnu. Aucun remplacement.")
    manuelles = [e for e in versions if e["first"] == 2]
    if len(manuelles) > 1:
        raise ToolError("Plusieurs sauvegardes manuelles. Aucun remplacement.")
    return manuelles[0] if manuelles else None


def choisir(d, carte_id, horodatage):
    versions = liste(d, carte_id)
    possibles = [
        e for e in versions if e["time"] == (horodatage if horodatage is not None else versions[0]["time"])
    ]
    if len(possibles) != 1:
        raise ToolError("Sauvegarde inconnue ou ambiguë. Relire get_laser source=archive sans horodatage.")
    dates = [
        {
            "horodatage": e["time"],
            "date": datetime.fromtimestamp(e["time"]).astimezone().isoformat(),
            "type": {0: "éditée", 1: "originale", 2: "sauvegarde"}.get(e.get("first"), "inconnu"),
        }
        for e in versions
    ]
    return d.download_file(possibles[0]["objname"]), dates


def membres(data, carte):
    """Liste fermée. Ni extraction sur disque ni liens ni noms de fichier venus du client."""
    routes = {
        f"{carte}/fine_large.bin": "fine",
        f"{carte}.dat2": "metadata",
        f"ai/{carte}/ai_floors_large.txt": "sols",
    }
    for nom in (
        "map_roi_large.json",
        "rlaser_points.txt",
        "laser_obstacle.json",
        "laser_border.json",
        "laser_steps_info.json",
        "LDS_furniture_.txt",
        "slam_map.png",
        "segmented_map_large.png",
        "segmented_map_with_obstacle_large.png",
    ):
        routes[f"divide/{carte}/{nom}"] = nom
    dec = bz2.BZ2Decompressor()
    brut = dec.decompress(data, max_length=LIMITE + 1)
    if not dec.eof or len(brut) > LIMITE or dec.unused_data:
        raise ValueError("Archive tronquée ou excessive")
    rep = {}
    with tarfile.open(fileobj=io.BytesIO(brut), mode="r:") as tar:
        for f in tar:
            k = routes.get(f.name)
            if k is None:
                continue
            if not f.isreg() or f.sparse is not None or not 0 <= f.size <= len(brut) or k in rep:
                raise ValueError("Membre incohérent")
            rep[k] = tar.extractfile(f).read()
    return rep


def grille_fine(v):
    """Décode la section 1 RLE. Conserver les six octets, sans leur prêter de hauteur."""
    if v[:2] != b"\xaa\xbb" or v[-2:] != b"\xee\xff":
        raise ValueError("Entête de grille inconnu")
    taille, revision, pas, w, h, nb, x, y, xmax, ymax, section, n = struct.unpack_from("<I2s8HBI", v, 2)
    if (taille, revision, pas, w, h, nb, section, n) != (
        len(v) - 8,
        b"\x01\x07",
        25,
        8192,
        8192,
        6,
        1,
        len(v) - 31,
    ) or not (x <= xmax < w and y <= ymax < h):
        raise ValueError("Version ou dimensions inconnues")
    nx, ny = xmax - x + 1, ymax - y + 1
    longueur = nx * ny * nb
    if longueur > LIMITE:
        raise ValueError("Grille trop grande")
    brut = bytearray()
    it = iter(v[29:-2])
    for b in it:
        if b & 128:
            valeur = next(it, None)
            if valeur is None or b == 128:
                raise ValueError("Répétition tronquée")
            brut.extend(bytes([valeur]) * (b & 127))
        else:
            brut.append(b)
        if len(brut) > longueur:
            raise ValueError("Grille trop longue")
    if len(brut) != longueur:
        raise ValueError("Grille tronquée")
    cases = np.frombuffer(brut, dtype=np.uint8).reshape(ny, nx, nb)
    return [(x - w // 2) * pas, (y - h // 2) * pas], cases


def codes_lds(texte):
    """NEWMV001, tuiles de 32 × 32. Garder les codes numériques même sans unité."""
    v = base64.b64decode(texte, altchars=b"-_", validate=True)
    n = struct.unpack_from("<i", v, 16)[0]
    if v[:16] != b"NEWMV001_RI_V001" or not 0 <= n <= 64**2 or len(v) != 37 + n * 1026:
        raise ValueError("Grille LDS inconnue")
    vus, codes = set(), []
    for i in range(37, len(v), 1026):
        p = struct.unpack_from("<H", v, i)[0]
        if p >= 64**2 or p in vus:
            raise ValueError("Tuile LDS invalide")
        vus.add(p)
        tuile = np.frombuffer(v, np.uint8, 1024, i + 2).reshape(32, 32)
        y, x = np.nonzero(tuile)
        codes.extend(np.column_stack((x + 32 * (p // 64), y + 32 * (p % 64), tuile[y, x])).tolist())
    return codes


def lignes(data, colonnes, score=False):
    v = data.decode("ascii").splitlines()
    if int(v[0]) != len(v) - 1:
        raise ValueError("Décompte incohérent")
    rep = []
    for l in v[1:]:
        champs = l.split()
        if len(champs) != colonnes:
            raise ValueError("Colonnes inconnues")
        if score:
            valeur = float(champs[-1])
            if not math.isfinite(valeur):
                raise ValueError("Score non fini")
            rep.append([*map(int, champs[:-1]), valeur])
        else:
            rep.append(list(map(int, champs)))
    return rep


def centre(x, y):
    if not (type(x) is int and type(y) is int and 0 <= x < 3600 and 0 <= y < 3600):
        raise ValueError("Coordonnées hors grille")
    return [(x - 1800) * 50 + 25, (y - 1800) * 50 + 25]


def distribution(valeurs):
    return dict(sorted(Counter(valeurs).items()))


def groupes_lds(codes):
    """Composantes à huit voisins du code 3 sur la grille de 50 mm du R9547A."""
    libres = {(x, y) for x, y, code in codes if code == 3}
    groupes = []
    while libres:
        pile = [libres.pop()]
        groupe = set(pile)
        while pile:
            x, y = pile.pop()
            for i in (-50, 0, 50):
                for j in (-50, 0, 50):
                    p = (x + i, y + j)
                    if p in libres:
                        libres.remove(p)
                        groupe.add(p)
                        pile.append(p)
        groupes.append(groupe)
    return sorted(groupes, key=lambda g: (-len(g), min(g)))


def dans_polygones(points, zones):
    """Union des polygones avec contours inclus. Les zones sous les meubles peuvent se chevaucher."""
    x, y = np.asarray(points, dtype=float).T
    total = np.zeros(len(points), dtype=bool)
    for z in zones:
        contour = z["polygone_mm"]
        interieur = np.zeros_like(total)
        for (a, b), (c, d) in zip(contour, contour[1:] + contour[:1]):
            det = (x - a) * (d - b) - (y - b) * (c - a)
            total |= (det == 0) & (x >= min(a, c)) & (x <= max(a, c)) & (y >= min(b, d)) & (y <= max(b, d))
            if d != b:
                interieur ^= ((b > y) != (d > y)) & (x < a + (y - b) * (c - a) / (d - b))
        total |= interieur
    return total


def codes_trajet(cases, p):
    """Indices XY dans la grille 50 mm, séparés des étiquettes de la caméra."""
    xy = p["trajet_mm"]
    centres = [((x // 50) * 50 + 25, (y // 50) * 50 + 25) for x, y in xy]
    uniques = set(centres)
    comptes = distribution(cases[k] for k in centres if k in cases)
    v = {
        "passage": p["passage"],
        "points": len(centres),
        "points_par_code": comptes,
        "sans_code": len(centres) - sum(comptes.values()),
        "cases_distinctes": len(uniques),
        "cases_par_code": distribution(cases[k] for k in uniques if k in cases),
    }
    zones = p["signaux"].get("zones_basses_fin")
    if zones:
        v["points_dans_zones_basses"] = int(np.count_nonzero(dans_polygones(xy, zones)))
        v["centres_lds_dans_zones_basses"] = (
            distribution(
                code for code, dedans in zip(cases.values(), dans_polygones(list(cases), zones)) if dedans
            )
            if cases
            else {}
        )
    return v


def croiser_lds(codes, fichier, carte_id, date):
    """Chercher l'observation à une maille au plus, jamais par un nouvel appel cloud."""
    if codes is None:
        return {"disponible": False, "raison": "Couche LDS absente."}
    groupes = groupes_lds(codes)
    index = {xy: i for i, groupe in enumerate(groupes) for xy in groupe}
    proches, passages, trajets = [], set(), []
    cases = {(x, y): c for x, y, c in codes}
    try:
        sol = json.loads(fichier.read_bytes())
        if sol["carte"] != carte_id:
            raise ValueError("Autre carte")
        for p in sol["passages"]:
            debut, fin = p["passage"], p["signaux"].get("fin_trame")
            if (
                p["carte"] != carte_id
                or type(debut) is not int
                or type(fin) is not int
                or not 0 < debut <= fin <= date
                or debut in passages
            ):
                continue
            passages.add(debut)
            if p.get("trajet_mm"):
                trajets.append(codes_trajet(cases, p))
            for o in p["observations"]:
                x, y = o["x_mm"], o["y_mm"]
                u, v = (x // 50) * 50 + 25, (y // 50) * 50 + 25
                distance, voisin = min(
                    (
                        (math.hypot(x - a, y - b), (int(a), int(b)))
                        for a in (u - 50, u, u + 50)
                        for b in (v - 50, v, v + 50)
                        if (a, b) in index
                    ),
                    default=(math.inf, None),
                )
                if distance > 50:
                    continue
                i = index[voisin]
                proches.append(
                    {
                        "passage": debut,
                        "obstacle": o["id"],
                        "categorie": o["categorie"],
                        "score_robot": o.get("score_robot"),
                        "reference_photo": bool(o.get("reference_photo")),
                        "observation_mm": [x, y],
                        "cellule_mm": list(voisin),
                        "distance_mm": round(distance, 2),
                        "groupe": i + 1,
                        "cases_groupe": len(groupes[i]),
                    }
                )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return {
            "disponible": False,
            "raison": "Historique local absent ou incompatible. Lire get_memoire_sol pour cette carte.",
        }
    return {
        "disponible": True,
        "code": 3,
        "pas_mm": 50,
        "groupes": len(groupes),
        "passages_comparables": len(passages),
        "derniere_tache_comparee": max(passages, default=None),
        "rapprochements": proches,
        "trajets_par_code": sorted(trajets, key=lambda z: z["passage"], reverse=True),
        "lecture_trajets": "Cellule de 50 mm contenant le point du trajet, 0 à 1 code par point. Zones basses en fin de mission, union avec bords inclus. Signification et datation de chaque case inconnues.",
        "lecture": "Historique local de get_memoire_sol, même carte, fin de trame antérieure ou égale à la sauvegarde. "
        "Centre de case à 50 mm au plus. Groupes à huit voisins classés par taille dans cette seule version. "
        "Le code 3 ne définit aucun objet. Ni hauteur, ni identité, ni présence actuelle.",
    }


def grilles_slam(f, roi, obstacles):
    """Ne garder que les matrices numériques dont la fenêtre est explicitement connue."""
    if not all(k in roi for k in ("x_min", "y_min", "x_max", "y_max")):
        return {}, {}
    x, y, xmax, ymax = (roi[k] for k in ("x_min", "y_min", "x_max", "y_max"))
    if not (0 <= x < xmax <= 3600 and 0 <= y < ymax <= 3600):
        raise ValueError("Fenêtre de carte hors grille")
    x0, y0 = (x - 1800) * 50, (y - 1800) * 50
    grilles = {}
    for cle, nom in (
        ("slam", "slam_map.png"),
        ("pieces", "segmented_map_large.png"),
        ("pieces_obstacles", "segmented_map_with_obstacle_large.png"),
    ):
        if nom not in f:
            continue
        with Image.open(io.BytesIO(f[nom]), formats=["PNG"]) as im:
            if im.mode != "L" or im.size != (xmax - x, ymax - y):
                continue
            grilles[cle] = np.asarray(im).T.tolist()
    if not grilles:
        return {}, {}
    w, h = xmax - x, ymax - y
    exclus = [
        i for i, (a, b, _) in enumerate(obstacles) if not (x0 <= a < x0 + w * 50 and y0 <= b < y0 + h * 50)
    ]
    resume = {
        "origine_mm": [x0, y0],
        "pas_mm": 50,
        "dimensions_xy": [w, h],
        "axes": "[x][y]",
        "couches": list(grilles),
        "obstacles_hors_fenetre": len(exclus),
        "lecture": "Grilles de la sauvegarde, codes du constructeur. Un point dans la fenêtre peut aussi provenir d’un autre étage.",
    }
    return resume, {"grilles_archive": grilles, "indices_obstacles_hors_fenetre": exclus}


def tuiles_historiques(metadata, extensions):
    """Même encodage par tuiles. La signification des valeurs dépend de chaque couche."""
    champs = (
        "history_trace_map",
        "history_cliff_map",
        "history_decomposed_map",
        "yxmap_value",
        "reuse_obs",
        "reuse_laser_map",
        "obstacle_map",
        "carpet_map_bit",
        "carpet_map",
        "reuse_trapped_map",
        "ri_history_step_failure_map",
    )
    valeurs = {o["key"]: o.get("value") for o in extensions if o.get("key") in champs}
    couches, compte = {}, {}
    for k in champs:
        v = metadata.get(k, valeurs.get(k))
        if v is None:
            compte[k] = None
            continue
        try:
            couches[k] = [[*centre(i, j), code] for i, j, code in codes_lds(v)]
            compte[k] = len(couches[k])
        except (ValueError, TypeError, struct.error):
            compte[k] = "illisible"
    return couches, compte


def decoder(data, carte):
    f = membres(data, carte)
    roi = json.loads(f["map_roi_large.json"])
    if (roi["width"], roi["height"]) != (3600, 3600):
        raise ValueError("Repère inconnu")
    obstacles = [[*centre(i, j), code] for i, j, code in lignes(f["laser_obstacle.json"], 3)]
    points = [centre(*p) for p in lignes(f["rlaser_points.txt"], 2)]
    bords = Counter()
    for tapis in json.loads(f["laser_border.json"])["CarpetBorders"]:
        for b in tapis["borders"]:
            bords.update(tuple(centre(p["x"], p["y"])) for p in b["border_points"])
    seuils = []
    for v in json.loads(f["laser_steps_info.json"])["doors"]:
        t = v["lines_"]
        if len(t) % 2:
            raise ValueError("Ligne incomplète")
        seuils.append([centre(i, j) for i, j in zip(t[::2], t[1::2])])
    metadata = json.loads(f["metadata"])
    ext = metadata["extend_msgs"]
    tuiles, comptes = tuiles_historiques(metadata, ext)
    valeur = next((e["value"] for e in ext if e["key"] == "reuse_lds_height_map"), None)
    codes = None if valeur is None else [[*centre(i, j), c] for i, j, c in codes_lds(valeur)]
    meubles = lignes(f["LDS_furniture_.txt"], 7, True)
    materiaux = {
        int(r["id"]): {"ceramic": "céramique", "wood": "bois"}.get(r["material"], "inconnu")
        for r in json.loads(f["sols"])["ai_material"]
    }
    origine, fine = grille_fine(f["fine"])
    fenetre, matrices = grilles_slam(f, roi, obstacles)
    pts = {tuple(p) for p in points}
    bilan = {
        "fenetre_archive": fenetre or None,
        "tuiles_cases_non_nulles": comptes,
        "pas_mm": 50,
        "cases_obstacles": len(obstacles),
        "codes_obstacles": distribution(c for _, _, c in obstacles),
        "rlaser_lignes": len(points),
        "rlaser_positions": len(pts),
        "rlaser_sur_bordure_tapis": len(pts.intersection(bords)),
        "bordures_tapis_lignes": sum(bords.values()),
        "bordures_tapis_positions": len(bords),
        "segments_laser_steps": len(seuils),
        "hypotheses_mobilier_lds": len(meubles),
        "materiaux_estimes_par_piece": materiaux,
        "codes_hauteur_lds_non_nuls": None if codes is None else distribution(c for _, _, c in codes),
        "fine": {
            "pas_mm": 25,
            "origine_indicative_mm": origine,
            "dimensions_xy": [fine.shape[1], fine.shape[0]],
            "octets_par_case": 6,
            "axes": "[y,x,octet]",
        },
    }
    couches = {
        **matrices,
        "obstacles_xy_code": obstacles,
        "tuiles_xy_code": tuiles,
        "rlaser_xy": points,
        "bordures_tapis_xy_effectif": [[x, y, n] for (x, y), n in bords.items()],
        "segments_laser_steps_xy": seuils,
        "lds_xy_code_non_nul": codes,
        "mobilier_lds_lignes": meubles,
        "mobilier_lds_format": "Deux codes, x, y, largeur, profondeur et score. Repère local en cases, association indicative.",
        "origine_locale_indices": (
            [int(roi["x_min"]), int(roi["y_min"])] if "x_min" in roi and "y_min" in roi else None
        ),
    }
    return bilan, couches, fine


def ply(couches):
    rows = [(1, x, y, c) for x, y, c in couches["obstacles_xy_code"]]
    rows.extend((2, x, y, 0) for x, y in couches["rlaser_xy"])
    if not rows:
        return None
    lignes = [
        "ply",
        "format ascii 1.0",
        "comment Archived XY metres only. Z is unknown and set to zero.",
        "comment layer 1 laser_obstacle (code is not Z), layer 2 rlaser_points (repetitions kept)",
        f"element vertex {len(rows)}",
        "property float x",
        "property float y",
        "property float z",
        "property uchar layer",
        "property int code",
        "end_header",
    ]
    lignes.extend(f"{x / 1000:.3f} {y / 1000:.3f} 0 {couche} {code}" for couche, x, y, code in rows)
    return ("\n".join(lignes) + "\n").encode("ascii")


def valider_copie(data, carte_id):
    """Exiger les fichiers du bon étage et un décodage complet avant remplacement."""
    try:
        decoder(data, carte_id)
    except ERREURS_ARCHIVE:
        raise ToolError("Sauvegarde précédente illisible ou incomplète. Aucun remplacement.") from None


def lire(d, carte_id, horodatage, deposer, historique=None):
    try:
        data, versions = choisir(d, carte_id, horodatage)
        date = next(
            v
            for v in versions
            if v["horodatage"] == (versions[0]["horodatage"] if horodatage is None else horodatage)
        )
        bilan, couches, fine = decoder(data, carte_id)
        points = ply(couches)
    except ERREURS_ARCHIVE:
        raise ToolError("Sauvegarde laser illisible ou format inconnu. Aucun ordre envoyé.") from None
    resume = {
        "source": "archive",
        "age_sauvegarde_s": round(time.time() - date["horodatage"], 1),
        "age_mesures_laser_s": None,
        "balayage_confirme": False,
        "carte_id": carte_id,
        "sauvegarde": date,
        "versions": versions,
        **bilan,
        "lecture": "Archive datée. Cases XY en mm. Certaines positions figurent aussi dans une autre carte. "
        "Aucune observation en direct, aucune position de personne. "
        "Codes LDS sans unité connue, aucune hauteur mesurée. Ne pas guider un déplacement avec cette archive.",
        "formats": "PLY en mètres à Z forcé à zéro. Le fichier NPY contient la grille fine de six octets par case.",
    }
    prefixe = f"laser-{carte_id}-{date['horodatage']}"
    matrice = io.BytesIO()
    np.save(matrice, fine, allow_pickle=False)
    # Le rapprochement dépend du cache courant et ne fait pas partie des données brutes sauvegardées.
    supplement = {}
    if historique is not None:
        supplement["croisement_lds"] = croiser_lds(
            couches["lds_xy_code_non_nul"], historique, carte_id, date["horodatage"]
        )
    return {
        **apercus.joindre(resume, deposer, apercus.archive, resume, couches),
        **supplement,
        "grille_npy": deposer(prefixe + ".npy", matrice.getvalue()),
        "points_ply": deposer(prefixe + ".ply", points) if points else None,
        "couches_json": deposer(
            prefixe + ".json", json.dumps({**resume, **couches}, ensure_ascii=False, allow_nan=False).encode()
        ),
    }
