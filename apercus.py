"""Graphiques des données numériques Dreame pour les clients MCP qui lisent des images."""

import hashlib
import io
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FOND = "#0B1A28"
BLANC = "#E4F0F5"
VERT = "#65E5C5"
BLEU = "#68B9FF"
ROSE = "#FE8581"
OR = "#FFC46B"
GRIS = "#869FAF"


def _police(taille):
    nom = Path("/usr/share/fonts/truetype/lato/Lato-Bold.ttf")
    return ImageFont.truetype(str(nom), taille) if nom.is_file() else ImageFont.load_default(size=taille)


def _date(ms):
    return datetime.fromtimestamp(ms / 1000).astimezone().strftime("%d.%m.%Y   %H h %M min %S s")


def _points(grille, valeurs):
    u, v = grille["origine_mm"]
    pas = grille["pas_mm"]
    i, j = np.where(np.isin(np.asarray(grille["pixel"]), valeurs))
    return zip(u + (i + 0.5) * pas, v + (j + 0.5) * pas)


def _graphique(titre, date, legende, couches, note):
    """Chaque couche contient (couleur, légende, rayon, points XY en mm)."""
    points = [(x, y) for _, _, _, groupe in couches for x, y, *_ in groupe]
    if not points:
        return None
    xmin, ymin = np.min(points, axis=0)
    xmax, ymax = np.max(points, axis=0)
    pas = min(960 / max(1000, xmax - xmin), 900 / max(1000, ymax - ymin))
    im = Image.new("RGB", (1080, 1260), FOND)
    d = ImageDraw.Draw(im)
    d.text((50, 36), titre, BLANC, _police(36))
    d.text((50, 91), date + "    /    " + legende, VERT, _police(23))
    d.line((50, 142, 1030, 142), "#29445A", 2)
    for couleur, _, rayon, groupe in couches:
        for x, y, *_ in groupe:
            u = round(540 + (x - (xmin + xmax) / 2) * pas)
            v = round(629 - (y - (ymin + ymax) / 2) * pas)
            d.ellipse((u - rayon, v - rayon, u + rayon, v + rayon), fill=couleur)
    longueur = 1000 if pas <= 0.2 else 100
    d.line((54, 1120, round(54 + longueur * pas), 1120), BLANC, 3)
    d.text((round(68 + longueur * pas), 1103), "1 m" if longueur == 1000 else "10 cm", BLANC, _police(21))
    d.text((1028, 1103), "X vers la droite    /    Y vers le haut", GRIS, _police(20), anchor="ra")
    # Plusieurs cartes du R9547A comportent cinq ou six couches à la fois.
    # Garder une marge de 50 px à droite, y compris sur les cartes denses.
    libelles = [f"{nom} ({len(groupe)})" for _, nom, _, groupe in couches if groupe]
    police = _police(22)
    while sum(48 + d.textlength(t, police) for t in libelles) > 1000 and police.size > 15:
        police = _police(police.size - 1)
    x = 54
    for couleur, nom, _, groupe in couches:
        if groupe:
            label = f"{nom} ({len(groupe)})"
            d.ellipse((x, 1162, x + 14, 1176), fill=couleur)
            d.text((x + 23, 1169), label, BLANC, police, anchor="lm")
            x += 48 + d.textlength(label, police)
    d.text((54, 1205), note, GRIS, _police(21))
    return im


def archive(resume, couches):
    cadre = resume.get("fenetre_archive")
    slam = couches.get("grilles_archive", {}).get("slam")
    murs = list(_points({**cadre, "pixel": slam}, [99])) if cadre and slam else []
    lds = couches.get("lds_xy_code_non_nul") or []
    return _graphique(
        "Obstacles mémorisés  /  Carte " + str(resume["carte_id"]),
        _date(resume["sauvegarde"]["horodatage"] * 1000),
        "Date de sauvegarde",
        [
            ("#356081", "LDS 1", 2, [p for p in lds if p[2] == 1]),
            (BLEU, "Autres LDS", 3, [p for p in lds if p[2] not in (1, 5, 7)]),
            (VERT, "LDS 5 et 7", 3, [p for p in lds if p[2] in (5, 7)]),
            (GRIS, "SLAM 99", 2, murs),
            (OR, "Obstacles XY", 3, couches["obstacles_xy_code"]),
            (ROSE, "rlaser", 4, couches["rlaser_xy"]),
        ],
        "Âge des points inconnu. Mélange de niveaux possible. Aucune hauteur mesurée.",
    )


def direct(donnees):
    murs = list(_points(donnees["plan"], [255, *range(101, 164)]))
    p = donnees["position_sur_carte"]
    changements = donnees["changements_xy_avant_apres"]
    note = "Comparaison impossible." if changements is None else f"{len(changements)} cases modifiées."
    if donnees.get("comparaison") and not donnees["comparaison"]["meme_cadre"]:
        note = f"{len(changements)} cases modifiées dans la partie commune."
    return _graphique(
        "Trame de navigation  /  Carte " + str(donnees["carte_id"]),
        _date(donnees["trame_ms"]),
        "Trame plus récente" if donnees["trame_plus_recente"] else "Fraîcheur non confirmée",
        [
            (GRIS, "Murs", 2, murs),
            (ROSE, "Changements", 4, changements or []),
            (OR, "IA", 6, [[v["x_mm"], v["y_mm"]] for v in donnees["obstacles_ia"]]),
            (BLEU, "Laser XY", 5, [[v["x_mm"], v["y_mm"]] for v in donnees["obstacles_laser"]]),
            (VERT, "Robot", 9, [] if p is None else [(p["x_mm"], p["y_mm"])]),
        ],
        note + " Aucun changement ne suffit à identifier une personne.",
    )


def _positions(vues):
    if not vues:
        return None
    fin = vues[-1]
    debut = len(vues) - 1
    while debut > 0:
        avant, apres = vues[debut - 1], vues[debut]
        if (
            avant.get("serie") != fin.get("serie")
            or avant.get("carte_id") != fin.get("carte_id")
            or avant.get("numero") is None
            or avant["numero"] + 1 != apres.get("numero")
        ):
            break
        debut -= 1
    vues = vues[debut:]
    poses = [t["robot_xy_cap"] for t in vues if t["robot_xy_cap"] and any(t["robot_xy_cap"])]
    return _graphique(
        "Suivi  /  Positions du robot",
        _date(fin["reception_ms"]),
        "Dernière trame reçue",
        [
            (BLEU, "Positions", 5, poses),
            (OR, "IA finale", 6, fin["ia_xy"]),
            (ROSE, "Laser XY final", 6, fin["laser_xy"]),
            (
                VERT,
                "Dernière",
                9,
                [poses[-1]] if poses and fin["robot_xy_cap"] and any(fin["robot_xy_cap"]) else [],
            ),
        ],
        f"Dernière suite de {len(vues)} trames. {len(vues) - len(poses)} positions inconnues et {debut} trames antérieures écartées.",
    )


def suivi(rapport):
    """Afficher les codes à part, sans leur associer une position sur la carte."""
    carte = _positions(rapport["trames"])
    evenements = rapport.get("evenements_lds") or []
    if not evenements:
        return carte
    # Un seul état par propriété dans la légende. Le relevé JSON conserve tous les messages.
    lignes = []
    for cle in ("LDS_STATE", "LDS_STATUS", "AUTO_LDS_COVERAGE"):
        e = next((v for v in reversed(evenements) if cle in v), None)
        if e is not None:
            lignes.append(f"{_date(e['reception_ms'])}      {cle} = {e[cle]}")
    if not lignes:
        return carte
    y = carte.height if carte else 0
    im = Image.new("RGB", (1080, y + 145 + 38 * len(lignes)), FOND)
    if carte is not None:
        im.paste(carte, (0, 0))
    d = ImageDraw.Draw(im)
    d.line((50, y, 1030, y), "#29445A", 2)
    d.text((54, y + 20), "Signaux LDS  /  Dernière réception par code", VERT, _police(29))
    for i, texte in enumerate(lignes):
        d.text((54, y + 71 + i * 38), texte, BLANC, _police(24))
    d.text(
        (54, im.height - 57),
        "Codes bruts. Ces valeurs ne localisent personne et ne donnent aucune hauteur.",
        GRIS,
        _police(21),
    )
    return im


def joindre(rep, deposer, graphique, *args):
    """Un rendu facultatif ne doit jamais empêcher la lecture des mesures."""
    try:
        im = graphique(*args)
        if im is None:
            return {**rep, "png": None}
        b = io.BytesIO()
        im.save(b, format="PNG")
        donnees = b.getvalue()
        nom = "nuage-" + hashlib.sha256(donnees).hexdigest()[:16] + ".png"
        return {**rep, "png": deposer(nom, donnees)}
    except (ValueError, TypeError, IndexError, KeyError, OverflowError, OSError):
        return {**rep, "png": None, "avertissement_apercu": "Graphique indisponible."}
