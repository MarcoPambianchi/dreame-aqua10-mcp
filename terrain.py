"""Relire les cartes en coordonnées Dreame, sans commander le robot."""

import math
import unicodedata

import numpy as np
from dreame_cli.history import ROBOT_RADIUS_MM
from dreame_cli.mcp_server import ToolError

TRADUCTIONS = {
    "kitchen": ("cuisine",),
    "study": ("bureau",),
    "living room": ("salon", "sejour"),
    "bathroom": ("salle de bain", "salle de bains"),
    "salle de bain d'en haut": (
        "salle de bain",
        "salle de bains",
        "salle de bain du haut",
        "salle de bains du haut",
        "salle de bains d'en haut",
    ),
    "balcony": ("balcon",),
}


def repere_maison(info):
    """Superposition indicative du plan privé. Jamais utilisée pour naviguer."""
    from configuration import maison

    def segment(a):
        return sorted((tuple(a[:2]), tuple(a[2:])))

    plan = next((p for p in maison().plans if p.carte_id == info["carte_id"]), None)
    if not plan:
        return {"disponible": False, "raison": "Carte sans ancrage connu."}
    origine, niveau, zones = plan.origine_mm, plan.niveau_mm, plan.zones
    portes = [(p.nom, p.segment_mm, *p.plan_mm) for p in plan.portes]
    actuelles = [segment(p) for p in info["portes"]]
    if any(segment(p) not in actuelles for _, p, _, _ in portes):
        return {"disponible": False, "raison": "Ouverture modifiée, réétalonner le plan."}

    def xy(u, v):
        return [origine[0] - u, origine[1] + v]

    controles = []
    for nom, (x1, y1, x2, y2), u, v in portes[1:]:
        milieu = [(x1 + x2) // 2, (y1 + y2) // 2]
        controles.append(
            {
                "porte": nom,
                "plan_mm": xy(u, v),
                "carte_mm": milieu,
                "ecart_mm": round(math.dist(xy(u, v), milieu), 1),
            }
        )
    return {
        "disponible": True,
        "source": "Plan local fourni par l’utilisateur",
        "ancrage": portes[0][0],
        "origine_mm": origine,
        "niveau_mm": niveau,
        "coordonnees": "u = origine_x - x, v = y - origine_y. Niveau du sol relatif au rez.",
        "zones_xy_mm": {nom: [xy(*p) for p in contour] for nom, contour in zones.items()},
        "controles": controles,
        "limite": "Superposition indicative sur un seul seuil. Les écarts de portes ne mesurent pas la précision du robot. Aucun guidage.",
    }


def normal(texte):
    return "".join(
        c for c in unicodedata.normalize("NFD", texte.strip().casefold()) if not unicodedata.combining(c)
    )


def piece(etage, nom):
    cible = normal(nom)
    choix = [
        r
        for r in etage.rooms
        if cible
        and cible
        in (str(r.id), normal(r.name), *(normal(a) for a in r.aliases), *TRADUCTIONS.get(normal(r.name), ()))
    ]
    if len(choix) != 1 or choix[0].hidden:
        raise ToolError("Pièce absente, masquée ou ambiguë. Voir get_pieces et indiquer son numéro.")
    return choix[0]


def indices(m, x, y):
    d = m.dimensions
    i, j = int((x - d.left) // d.grid_size), int((y - d.top) // d.grid_size)
    if 0 <= i < d.width and 0 <= j < d.height:
        return i, j
    return None


def piece_en(m, x, y):
    ij = indices(m, x, y)
    return int(m.pixel_type[ij]) if ij is not None else None


def position_robot(p):
    # Sept trames à 0,0,0 pendant une relocalisation observée. L'origine seule ne suffit pas.
    return None if p is None or (p.x, p.y, getattr(p, "a", None)) == (0, 0, 0) else p


def comparer_grilles(avant, apres):
    """Mesurer les écarts sur les mêmes cases XY, en excluant les nouvelles marges."""
    a, b = avant.dimensions, apres.dimensions
    pas = b.grid_size
    if (
        avant.map_id is None
        or avant.map_id != apres.map_id
        or avant.saved_map_id != apres.saved_map_id
        or pas <= 0
        or pas != a.grid_size
        or (b.left - a.left) % pas
        or (b.top - a.top) % pas
    ):
        return None, None
    gauche, droite = avant.pixel_type, apres.pixel_type
    dx, dy = int((b.left - a.left) // pas), int((b.top - a.top) // pas)
    i0, j0 = max(0, -dx), max(0, -dy)
    i1, j1 = min(droite.shape[0], gauche.shape[0] - dx), min(droite.shape[1], gauche.shape[1] - dy)
    if i1 <= i0 or j1 <= j0:
        return None, None
    ref = gauche[i0 + dx : i1 + dx, j0 + dy : j1 + dy]
    vue = droite[i0:i1, j0:j1]
    changements = [
        [
            b.left + (i0 + int(i) + 0.5) * pas,
            b.top + (j0 + int(j) + 0.5) * pas,
            int(ref[i, j]),
            int(vue[i, j]),
        ]
        for i, j in zip(*np.nonzero(ref != vue))
    ]
    return {
        "communes": int(vue.size),
        "modifiees_sur_partie_commune": len(changements),
        "ajoutees_au_cadre": int(droite.size - vue.size),
        "sorties_du_cadre": int(gauche.size - vue.size),
        "meme_cadre": gauche.shape == droite.shape and dx == dy == 0,
    }, changements


def evaluer(trajet, plan, direct, etat, localisation):
    """Distingue la pièce, l'emprise physique au sol et la charge à la base."""
    p, base = position_robot(direct.robot_position), direct.charger_position
    frais = bool(direct.timestamp_ms and direct.timestamp_ms > trajet["depart_ms"])
    coherent = (
        direct.saved_map_id == plan.map_id == trajet["carte_id"]
        and type(localisation) is int and localisation in (0, 11)
    )
    piece_id = piece_en(plan, p.x, p.y) if p is not None and coherent else None
    ecart = math.hypot(p.x - trajet["x_mm"], p.y - trajet["y_mm"]) if piece_id is not None else None
    station = (
        math.hypot(p.x - base.x, p.y - base.y) if base is not None and p is not None and coherent else None
    )
    pret = (
        frais
        and coherent
        and etat.get("task") == "completed"
        and etat.get("error") in {"no_error", "remove_mop"}
    )
    au_quai = station is not None and station <= ROBOT_RADIUS_MM
    arrive = (
        pret
        and not au_quai
        and piece_id == trajet["piece_id"]
        and etat.get("charging") == "not_charging"
        and etat.get("state") in {"idle", "sleeping"}
        and etat.get("status") in {"idle", "standby", "sleeping"}
    )
    return {
        "trame_ms": direct.timestamp_ms,
        "apres_depart": frais,
        "carte_coherente": coherent,
        "piece_id": piece_id,
        "ecart_cible_mm": round(ecart, 1) if ecart is not None else None,
        "ecart_base_mm": round(station, 1) if station is not None else None,
        "piece_atteinte": arrive,
        "cible_sous_robot": bool(arrive and ecart is not None and ecart <= ROBOT_RADIUS_MM),
        "retour_confirme": bool(
            pret
            and au_quai
            and etat.get("charging") in {"charging", "charging_completed"}
            and etat.get("state")
            in {"drying", "dust_bag_drying", "charging", "idle", "charging_completed", "washing"}
        ),
    }


def _murs_actuels(d, direct):
    """Une case du plan devient occupée si elle recouvre un mur de la trame courante."""
    grille = direct.pixel_type
    origine = direct.dimensions
    murs = ((grille > 100) & (grille < 164)) | (grille == 255) | (grille == 251)
    # Somme sur chaque rectangle de la trame qui chevauche la case sauvegardée.
    cumul = np.pad(murs, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    def bornes(decalage, taille, limite):
        bords = (decalage + np.arange(taille + 1) * d.grid_size) / origine.grid_size
        bords = bords.clip(0, limite)
        return np.floor(bords[:-1]).astype(int), np.ceil(bords[1:]).astype(int)

    i, ii = bornes(d.left - origine.left, d.width, grille.shape[0])
    j, jj = bornes(d.top - origine.top, d.height, grille.shape[1])
    return cumul[np.ix_(ii, jj)] + cumul[np.ix_(i, j)] > cumul[np.ix_(i, jj)] + cumul[np.ix_(ii, j)]


def _libre(m, direct, *, cible=None):
    """La carte sauvegardée et la carte courante n'ont pas forcément la même origine."""
    d = m.dimensions
    pas = d.grid_size
    x, y = np.ogrid[: d.width, : d.height]
    x = d.left + (x + 0.5) * pas
    y = d.top + (y + 0.5) * pas
    ok = (m.pixel_type > 0) & (m.pixel_type < 64)
    if direct is not None:
        if direct.saved_map_id != m.map_id:
            raise ToolError("Étage différent sur le plan courant.")
        if getattr(direct, "pixel_type", None) is not None:
            ok &= ~_murs_actuels(d, direct)
    marge = pas / 2
    # Viser le meuble jusqu'à sa surface. Sur certains plans, le centre du
    # canapé est une zone non cartographiée, entourée de cellules « mur ».
    # Le masque de circulation, lui, exclut toujours le meuble entier.
    if cible is not None:
        ok |= (abs(x - cible.x) <= cible.width / 2 + marge) & (abs(y - cible.y) <= cible.height / 2 + marge)
    for carte in (m, direct):
        if carte is None:
            continue
        for z in getattr(carte, "no_go_areas", None) or []:
            xs = (z.x0, z.x1, z.x2, z.x3)
            ys = (z.y0, z.y1, z.y2, z.y3)
            ok &= (
                (x + marge < min(xs)) | (x - marge > max(xs)) | (y + marge < min(ys)) | (y - marge > max(ys))
            )
        for cle in ("cliffs", "virtual_walls", "impassable_thresholds"):
            for mur in getattr(carte, cle, None) or []:
                dx, dy = mur.x1 - mur.x0, mur.y1 - mur.y0
                t = np.clip(((x - mur.x0) * dx + (y - mur.y0) * dy) / (dx * dx + dy * dy or 1), 0, 1)
                ok &= np.hypot(x - mur.x0 - t * dx, y - mur.y0 - t * dy) > math.sqrt(2) * marge
        for cle in ("saved_furnitures", "furnitures"):
            for o in (getattr(carte, cle, None) or {}).values():
                if cible is not None and (o.x, o.y, o.width, o.height) == (
                    cible.x,
                    cible.y,
                    cible.width,
                    cible.height,
                ):
                    continue
                ok &= (abs(x - o.x) > o.width / 2 + marge) | (abs(y - o.y) > o.height / 2 + marge)
        for cle in ("obstacles", "laser_obstacles"):
            for o in (getattr(carte, cle, None) or {}).values():
                # La taille des obstacles est exprimée en pixels photo et non en mm.
                ok &= (abs(x - o.x) > marge) | (abs(y - o.y) > marge)
        base = getattr(carte, "charger_position", None)
        if base is not None:
            ok &= np.hypot(x - base.x, y - base.y) > ROBOT_RADIUS_MM + marge
        for masque in getattr(carte, "hidden_segments", None) or []:
            ok &= m.pixel_type != masque
    return ok


def _degagement(libre, pas):
    """Demi-largeur du plus grand carré libre dans la pièce, bord de grille inclus."""
    profondeur = np.zeros(libre.shape, dtype=np.int32)
    w, h = libre.shape
    while libre.any():
        profondeur[libre] += 1
        cadre = np.pad(libre, 1, constant_values=False)
        libre = np.logical_and.reduce([cadre[i : i + w, j : j + h] for i in range(3) for j in range(3)])
    return (profondeur * pas - pas // 2).clip(0)


def reperes(m, etage, visites, direct):
    """Priorité au dégagement, puis au nombre de passages distincts, puis à la proximité du centre."""
    if etage.map_id != m.map_id:
        raise ToolError("Mauvaise carte pour la pièce.")
    libre = _libre(m, direct)
    d = m.dimensions
    vus = {}
    for v in visites:
        if v["carte"] != m.map_id:
            continue
        for x, y in v["trajet_mm"]:
            ij = indices(m, x, y)
            if ij and libre[ij]:
                vus.setdefault(ij, set()).add(v["passage"])
    resultats = {}
    for r in etage.rooms:
        if r.hidden or r.id not in m.segments:
            continue
        centre = m.segments[r.id]
        distances = _degagement(libre & (m.pixel_type == r.id), d.grid_size)
        meilleurs = []
        for (i, j), passages in vus.items():
            deg = int(distances[i, j])
            if deg < ROBOT_RADIUS_MM:
                continue
            x = int(d.left + (i + 0.5) * d.grid_size)
            y = int(d.top + (j + 0.5) * d.grid_size)
            meilleurs.append(
                (deg, len(passages), -math.hypot(x - centre.x, y - centre.y), x, y, max(passages))
            )
        if meilleurs:
            deg, n, _, x, y, dernier = max(meilleurs)
            resultats[r.id] = {
                "piece": r.name,
                "piece_id": r.id,
                "x_mm": x,
                "y_mm": y,
                "degagement_mm": deg,
                "passages_distincts": n,
                "dernier_passage": dernier,
            }
    return resultats


def recurrences(visites, carte_id):
    """Signalements de même type à moins d'un rayon du robot du point de référence le plus récent."""
    zones = []
    for v in sorted(visites, key=lambda v: v["passage"], reverse=True):
        if v["carte"] != carte_id:
            continue
        for o in v["observations"]:
            if not o.get("piece_id"):
                continue
            voisins = [
                (math.hypot(z["x_mm"] - o["x_mm"], z["y_mm"] - o["y_mm"]), k)
                for k, z in enumerate(zones)
                if o["categorie"] == z["categorie"] and o["piece_id"] == z["piece_id"]
            ]
            if voisins and min(voisins)[0] <= ROBOT_RADIUS_MM:
                z = zones[min(voisins)[1]]
            else:
                z = {**o, "passages": []}
                zones.append(z)
            if v["passage"] not in z["passages"]:
                z["passages"].append(v["passage"])
    return sorted((z for z in zones if len(z["passages"]) > 1), key=lambda z: -len(z["passages"]))


def contours(m):
    """Centres des cellules classées mur par le décodeur. Aucun rayon LiDAR inventé."""
    dims = m.dimensions
    pas = dims.grid_size
    grille = m.pixel_type
    masque = ((grille > 100) & (grille < 164)) | (grille == 255)
    pts = []
    for i, j in zip(*np.where(masque)):
        x = dims.left + (int(i) + 0.5) * pas
        y = dims.top + (int(j) + 0.5) * pas
        cellule = int(grille[i, j])
        pts.append(f"{x / 1000:.5f} {y / 1000:.5f} 0 {cellule - 100 if cellule != 255 else 0}")
    entete = [
        "ply",
        "format ascii 1.0",
        "comment Derived floor plan in metres. No raw LiDAR returns.",
        f"comment Dreame map {m.map_id} grid {pas} mm. Z is fixed to zero. Height unknown.",
        f"element vertex {len(pts)}",
        "property float x",
        "property float y",
        "property float z",
        "property uchar room",
        "end_header",
    ]
    return len(pts), ("\n".join(entete + pts) + "\n").encode("ascii")


MOBILIER = {
    "canape": "TWO_SEAT_SOFA",
    "lit": "DOUBLE_BED",
    "table basse": "COFFEE_TABLE",
    "table": "DINING_TABLE",
    "meuble tv": "TV_CABINET",
    "wc": "TOILET",
}


def viser(m, masque, x, y, tx, ty):
    """Tester le couloir entre deux points de la grille, par demi-pas."""
    n = max(1, math.ceil(math.hypot(x - tx, y - ty) * 2 / m.dimensions.grid_size))
    for k in range(n + 1):
        ij = indices(m, x + (tx - x) * k / n, y + (ty - y) * k / n)
        if ij is None or not masque[ij]:
            return False
    return True


def cadrage(m, etage, visites, direct, nom):
    """Points par côté avec un trajet réel, dégagés sur le plan vers le meuble."""
    types = (getattr(m, "saved_furnitures", None) or {}).values()
    cle = MOBILIER.get(normal(nom), nom.strip().upper())
    candidats = [o for o in types if o.type.name == cle]
    if len(candidats) != 1 or etage.map_id != m.map_id:
        raise ToolError("Meuble absent ou ambigu. Voir get_geometrie sur le bon étage.")
    obj = candidats[0]
    r = piece(etage, str(obj.segment_id))
    libre = _libre(m, direct)
    vue = _libre(m, direct, cible=obj)
    d = m.dimensions
    admises = {
        p.id: p.name for p in etage.rooms if not p.hidden and (p.id == r.id or p.id in (r.neighbors or []))
    }
    deg = _degagement(libre & np.isin(m.pixel_type, list(admises)), d.grid_size)
    points = {}
    for v in visites:
        if v["carte"] != m.map_id:
            continue
        for x, y in v["trajet_mm"]:
            ij = indices(m, x, y)
            if ij and deg[ij] >= ROBOT_RADIUS_MM:
                points.setdefault(ij, set()).add(v["passage"])
    # Trois lignes indépendantes, vers le centre et vers les deux moitiés.
    a, b = (obj.width / 4, 0) if obj.width >= obj.height else (0, obj.height / 4)
    tv = [o for o in types if o.type.name == "TV_CABINET" and o.segment_id == r.id]
    repere = tv[0] if len(tv) == 1 and cle == "TWO_SEAT_SOFA" else None
    cotes = {}
    for (i, j), passages in points.items():
        x = int(d.left + (i + 0.5) * d.grid_size)
        y = int(d.top + (j + 0.5) * d.grid_size)
        depart = int(m.pixel_type[i, j])
        dx, dy = x - obj.x, y - obj.y
        if not viser(m, vue, x, y, obj.x, obj.y):
            continue
        n = 1 + sum(viser(m, vue, x, y, obj.x + a * k, obj.y + b * k) for k in (-1, 1))
        cote = ("x+" if dx > 0 else "x-") if abs(dx) > abs(dy) else ("y+" if dy > 0 else "y-")
        vers_tv = bool(repere and dx * (repere.x - obj.x) + dy * (repere.y - obj.y) > 0)
        recul = math.hypot(max(0, abs(dx) - obj.width / 2), max(0, abs(dy) - obj.height / 2))
        note = (vers_tv, n, recul, int(deg[i, j]), len(passages))
        if (depart, cote) not in cotes or note > cotes[depart, cote][0]:
            cotes[depart, cote] = (
                note,
                {
                    "x_mm": x,
                    "y_mm": y,
                    "piece_id": depart,
                    "piece": admises[depart],
                    "degagement_mm": int(deg[i, j]),
                    "recul_bord_mm": round(recul),
                    "azimut_centre_deg": round(math.degrees(math.atan2(-dy, -dx)) % 360, 1),
                    "lignes_degagees_sur_3": n,
                    "demi_plan_tv": vers_tv if repere else None,
                    "passages_distincts": len(passages),
                },
            )
    tri = [p for _, p in sorted(cotes.values(), key=lambda z: z[0], reverse=True)]
    return {
        "meuble": cle,
        "piece": r.name,
        "centre_mm": [obj.x, obj.y],
        "options": [p for p in tri if p["piece_id"] == r.id],
        "depuis_piece_voisine": [p for p in tri if p["piece_id"] != r.id],
        "limite": "Hypothèses en plan. Côté TV privilégié pour le canapé, puis visibilité et recul. Aucune hauteur connue. Le cap est un objectif, vérifier l’image à l’arrivée.",
    }
