"""Éditions de la carte Dreamehome. Une simulation porte sur une seule modification."""

import hashlib
import json
from copy import copy
from dataclasses import asdict
from fractions import Fraction
from itertools import pairwise

import numpy as np
from dreame_cli import maps
from dreame_cli.mcp_server import ToolError

import programmes
import terrain


def transmettre(d, envoyer, params, resultat):
    """Après la tentative, relire même si l'accusé est perdu. Ne jamais réémettre."""
    resultat.update(envoye=True, acquitte=False)
    try:
        envoyer(d, *maps.UPDATE_MAP_DATA, params)
        resultat["acquitte"] = True
    except ToolError as erreur:
        # ordre_unique fabrique ses propres messages et ne transmet pas de réponse cloud.
        resultat["erreur_envoi"] = str(erreur)
    except Exception as erreur:  # noqa: BLE001 - conserver la preuve de tentative sans détails privés
        resultat["erreur_envoi"] = type(erreur).__name__


MATIERES = {
    "indefini": 0,
    "parquet": 1,
    "carrelage": 2,
    "moquette_moyenne": 5,
    "moquette_rase": 6,
    "moquette": 7,
}
PARAMETRES = {
    "ordre": {"pieces"},
    "sol": {"piece", "matiere", "direction"},
    "renommer_piece": {"piece", "nom"},
    "renommer_carte": {"nom"},
    "rotation": {"angle"},
    "masquer": {"piece"},
    "afficher": {"piece"},
    "separer": {"piece", "ligne_mm"},
    "fusionner": {"pieces"},
    "selectionner": set(),
}


def _piece(plan, texte, *, masquee=False):
    if not isinstance(texte, str) or not texte.strip():
        raise ToolError("Nom ou numéro de pièce attendu.")
    if not masquee:
        return terrain.piece(plan, texte)
    # Une pièce invisible ne peut pas servir de cible de déplacement.
    try:
        piece = plan.resolve(texte.strip())
    except ValueError:
        raise ToolError(
            "Pièce masquée ambiguë. Utiliser son numéro dans get_pieces."
        ) from None
    if not piece.hidden:
        raise ToolError("Cette pièce est déjà visible.")
    return piece


def _nom(texte, autres):
    if (
        not isinstance(texte, str)
        or not texte.strip()
        or not texte.isprintable()
        or texte.strip().isdecimal()
    ):
        raise ToolError("Nom lisible et distinct d’un numéro attendu.")
    if terrain.normal(texte) in {terrain.normal(v) for v in autres}:
        raise ToolError("Nom ou alias déjà utilisé sur ce plan.")
    return texte.strip()


def _cotes(m, cible, ligne):
    """Ne pas attribuer un côté aux cellules touchées par la droite de coupe."""
    x, y, u, v = ligne[:4]
    g = m.dimensions.grid_size
    i, j = np.where(m.pixel_type == cible)
    a = (m.dimensions.left + (i + 0.5) * g - x) * (v - y) - (
        m.dimensions.top + (j + 0.5) * g - y
    ) * (u - x)
    demi_case = (abs(u - x) + abs(v - y)) * g / 2
    return [(i[t], j[t]) for t in (a < -demi_case, a > demi_case)]


def _ligne(m, cible, ligne):
    """Vérifier une séparation d'un bord à l'autre, dans le repère du robot."""
    if not (
        isinstance(ligne, list)
        and len(ligne) == 4
        and all(type(v) is int for v in ligne)
    ):
        raise ToolError(
            "Tracer la ligne avec quatre millimètres entiers [x0,y0,x1,y1]."
        )
    x, y, u, v = ligne
    if (
        terrain.indices(m, x, y) is None
        or terrain.indices(m, u, v) is None
        or (x, y) == (u, v)
    ):
        raise ToolError(
            "Deux points distincts dans les limites de la carte sont requis."
        )
    g = m.dimensions.grid_size
    # Examiner chaque cellule effectivement traversée, même en frôlant un coin.
    bornes = {Fraction(0), Fraction(1)}
    for a, b, origine in ((x, u, m.dimensions.left), (y, v, m.dimensions.top)):
        lo, hi = sorted((a, b))
        for k in range((lo - origine) // g + 1, (hi - origine) // g + 1):
            bornes.add(Fraction(origine + k * g - a, b - a))
    points = [terrain.piece_en(m, x, y)]
    for debut, fin in pairwise(sorted(bornes)):
        t = (debut + fin) / 2
        points.append(terrain.piece_en(m, x + (u - x) * t, y + (v - y) * t))
    points.append(terrain.piece_en(m, u, v))
    if (
        cible not in points
        or cible in (points[0], points[-1])
        or any(p in m.segments and p != cible for p in points)
    ):
        raise ToolError(
            "La ligne doit traverser uniquement la pièce visée et aboutir aux deux limites."
        )
    # Pas de coupe tangente ni de traversée interrompue par un autre mur.
    if not all(len(i) for i, _ in _cotes(m, cible, ligne)) or any(
        p != cible
        for p in points[points.index(cible) : len(points) - points[::-1].index(cible)]
    ):
        raise ToolError("La ligne ne délimite pas deux parties de pièce continues.")
    return [*ligne, cible]


def _snapshot(d, hd, carte, action, *, actualiser=False, direct=None, inventaire=None):
    if direct is None:
        direct = maps.live_map(d, refresh=True) if actualiser else maps.live_map(d)
    plans, donnees = inventaire if inventaire is not None else maps.fetch_with_data(d)
    try:
        active = maps.find_map(plans, None)
        plan = maps.find_map(plans, carte)
    except (KeyError, ValueError):
        raise ToolError("Carte absente ou ambiguë. Relire get_pieces.") from None
    if action == "selectionner":
        if not (hd.capability.multi_floor_map and hd.status.multi_map):
            raise ToolError("Gestion de plusieurs étages non active.")
    elif not plan.current:
        raise ToolError("Choisir la carte active. Aucun changement d’étage implicite.")
    if (
        active.version != 2
        or plan.version != 2
        or direct.version != 2
        or type(direct.map_id) is not int
        or direct.saved_map_status != 2
        or direct.saved_map_id != active.map_id
        or not direct.segments
        or any(
            v is not False
            for v in (direct.new_map, direct.temporary_map, direct.empty_map)
        )
        or type(direct.timestamp_ms) is not int
        or direct.timestamp_ms <= 0
    ):
        raise ToolError("Le plan actif n’est pas confirmé par la carte du robot.")
    m = donnees[plan.map_id]
    a = donnees[active.map_id]
    if (
        not m.segments
        or m.version != 2
        or set(m.segments) != {r.id for r in plan.rooms}
        or not a.segments
        or set(a.segments) != set(direct.segments)
        or maps.floor_entries(a) != maps.floor_entries(direct)
        or maps._current_order(direct) != active.order
        or any(
            maps._nsr_entry(z) != maps._nsr_entry(direct.segments[k])
            or z.visibility is not direct.segments[k].visibility
            for k, z in a.segments.items()
        )
    ):
        raise ToolError(
            "Les deux cartes diffèrent. Actualiser la carte avant de la modifier."
        )
    cadre = m.dimensions
    if (
        not cadre
        or cadre.grid_size <= 0
        or not isinstance(m.pixel_type, np.ndarray)
        or m.pixel_type.shape != (cadre.width, cadre.height)
    ):
        raise ToolError("Grille de la carte indisponible.")
    etat = {
        "carte": asdict(plan),
        "carte_directe": direct.map_id,
        "plans": sorted((x.map_id, x.name, x.current) for x in plans),
        "segments": {str(k): maps._nsr_entry(z) for k, z in m.segments.items()},
        "grille": [cadre.left, cadre.top, cadre.grid_size, cadre.width, cadre.height],
        "empreinte_grille": hashlib.sha256(m.pixel_type.tobytes()).hexdigest(),
    }
    return plan, m, direct, etat


def _preparer(hd, action, x, plan, m, direct, etat):
    id_carte = plan.map_id
    cle = str(id_carte)
    piece = (
        _piece(plan, x.get("piece"), masquee=action == "afficher")
        if "piece" in PARAMETRES[action]
        else None
    )
    ids = []
    if "pieces" in PARAMETRES[action]:
        if not isinstance(x.get("pieces"), list) or not x["pieces"]:
            raise ToolError("Fournir la liste des pièces.")
        ids = [_piece(plan, v).id for v in x["pieces"]]
        if len(ids) != len(set(ids)):
            raise ToolError("Pièces en double.")
    if action == "selectionner":
        avant = next(i for i, _, active in etat["plans"] if active)
        return avant, id_carte, {"sm": {}, "mapid": id_carte}
    if action == "rotation":
        angle = x.get("angle")
        if type(angle) is not int or not 0 <= angle < 360:
            raise ToolError("Angle d’affichage absolu de 0 à 359 degrés attendu.")
        return plan.rotation, angle, {"smra": {cle: {"ra": angle}}}
    if action == "renommer_carte":
        nom = _nom(x.get("nom"), [n for i, n, _ in etat["plans"] if i != id_carte])
        return plan.name, nom, {"nrism": {cle: {"name": nom}}}
    if action == "renommer_piece":
        autres = [
            alias
            for z in plan.rooms
            if z.id != piece.id
            for alias in (
                z.name,
                *z.aliases,
                *terrain.TRADUCTIONS.get(terrain.normal(z.name), ()),
            )
        ]
        cible = copy(direct.segments[piece.id])
        cible.custom_name, cible.type, cible.index = _nom(x.get("nom"), autres), 0, 0
        for alias in terrain.TRADUCTIONS.get(terrain.normal(cible.custom_name), ()):
            _nom(alias, autres)
        # Dans nsr, le robot utilise la trame active et non l'identifiant sauvegardé.
        return (
            piece.name,
            cible.custom_name,
            {
                "nsr": {str(piece.id): maps._nsr_entry(cible)},
                "mapid": direct.map_id,
            },
        )
    if action in ("masquer", "afficher"):
        if not hd.capability.segment_visibility:
            raise ToolError("Visibilité des pièces non modifiable.")
        avant = sorted(z.id for z in plan.rooms if z.hidden)
        if action == "masquer":
            if piece.id == plan.dock_room or len(avant) >= len(plan.rooms) - 1:
                raise ToolError(
                    "Impossible de masquer la station ou la dernière pièce visible."
                )
            apres = sorted([*avant, piece.id])
        else:
            apres = [i for i in avant if i != piece.id]
        return avant, apres, {"delsr": apres, "mapid": id_carte}
    if action == "ordre":
        if not hd.capability.cleaning_sequence_v2 or set(ids) != {
            z.id for z in plan.rooms if not z.hidden
        }:
            raise ToolError(
                "L’ordre doit contenir chaque pièce visible de cette carte v2 une fois."
            )
        return plan.order, ids, maps.order_payload(ids, True)
    if action == "sol":
        if not (
            hd.capability.floor_material_edit
            and hd.capability.multi_segment_floor_material
        ):
            raise ToolError("Type de sol non modifiable sur ce plan.")
        materiau = MATIERES.get(x.get("matiere"))
        direction = x.get("direction")
        if materiau is None or (
            direction is not None
            and (
                materiau != 1 or type(direction) is not int or direction not in (0, 90)
            )
        ):
            raise ToolError("Matériau ou sens du parquet inconnu.")
        depart = maps.floor_entries(m)
        if materiau in (5, 6, 7) and not (
            hd.capability.carpet_type and hd.capability.carpet_material
        ):
            raise ToolError("Type de moquette non pris en charge.")
        if materiau == 1 and not hd.capability.floor_direction_cleaning:
            raise ToolError("Orientation de parquet non prise en charge.")
        if any(
            mat not in MATIERES.values() or (mat == 1 and sens not in (0, 90))
            for mat, sens in depart.values()
        ):
            raise ToolError(
                "Impossible de préserver tous les types de sol de la carte."
            )
        if materiau == 1 and direction is None:
            direction = depart[piece.id][1]
            if direction is None:
                raise ToolError(
                    "Préciser la direction du nouveau parquet, 0 ou 90 degrés."
                )
        fin = {**depart, piece.id: (materiau, direction)}
        return (
            depart[piece.id],
            fin[piece.id],
            maps.floor_payload(id_carte, fin, depart),
        )
    if action == "fusionner":
        if (
            len(ids) != 2
            or ids[0] not in plan.room(ids[1]).neighbors
            or ids[1] not in plan.room(ids[0]).neighbors
        ):
            raise ToolError("Fournir exactement deux pièces voisines et visibles.")
        return ids, "une pièce", {"msr": ids, "mapid": id_carte}
    if action == "separer":
        if len(direct.segments) >= (29 if hd.capability.map_v2 else 49):
            raise ToolError("Nombre maximal de pièces déjà atteint.")
        return (
            piece.id,
            "deux pièces",
            {"dsrid": _ligne(m, piece.id, x.get("ligne_mm")), "mapid": id_carte},
        )
    raise ToolError("Action de carte non reconnue.")


def _confirmer(d, action, plan, m, paquet):
    plans, cartes = maps.fetch_with_data(d)
    final = maps.find_map(plans, None)
    if final.map_id != plan.map_id:
        return False
    if action == "selectionner":
        return final.name == plan.name
    if action == "renommer_carte":
        return final.name == paquet["nrism"][str(plan.map_id)]["name"]
    if final.name != plan.name:
        return False
    relu = cartes[plan.map_id]
    avant, apres = set(m.segments), set(relu.segments)
    if action in ("fusionner", "separer"):
        # Vérifier aussi la surface des pièces touchées, pas seulement le nombre de pièces.
        if any(
            getattr(m.dimensions, k) != getattr(relu.dimensions, k)
            for k in ("left", "top", "width", "height", "grid_size")
        ):
            return False
        cibles = set(paquet["msr"]) if action == "fusionner" else {paquet["dsrid"][-1]}
        autres = avant - cibles
        nouveaux = apres - autres
        if not autres <= apres or len(nouveaux) != (1 if action == "fusionner" else 2):
            return False
        if not all(np.any(relu.pixel_type == k) for k in nouveaux):
            return False
        if action == "separer":
            a, b = _cotes(m, paquet["dsrid"][-1], paquet["dsrid"])
            gauche, droite = set(relu.pixel_type[a]), set(relu.pixel_type[b])
            if len(gauche) != 1 or len(droite) != 1 or gauche | droite != nouveaux:
                return False
        return all(
            np.array_equal(m.pixel_type == k, relu.pixel_type == k) for k in autres
        ) and np.array_equal(
            np.isin(m.pixel_type, list(cibles)),
            np.isin(relu.pixel_type, list(nouveaux)),
        )
    if avant != apres:
        return False
    if action == "rotation":
        return final.rotation == paquet["smra"][str(plan.map_id)]["ra"]
    if action == "ordre":
        return (
            final.order is not None and maps.order_payload(final.order, True) == paquet
        )
    if action == "sol":
        return (
            maps.floor_payload(
                plan.map_id, maps.floor_entries(relu), maps.floor_entries(m)
            )
            == paquet
        )
    if action in ("masquer", "afficher"):
        return sorted(z.id for z in final.rooms if z.hidden) == paquet["delsr"]
    if action == "renommer_piece":
        demandes = {str(i): maps._nsr_entry(z) for i, z in m.segments.items()} | paquet[
            "nsr"
        ]
        return demandes == {
            str(i): maps._nsr_entry(z) for i, z in relu.segments.items()
        }
    return False


def modifier(
    d,
    hd,
    carte,
    action,
    *,
    version=None,
    appliquer=False,
    avant_envoi=None,
    archiver=None,
    envoyer=None,
    **options,
):
    """Les cartes temporaires et les modifications implicites d'étage sont exclues."""
    x = {k: v for k, v in options.items() if v is not None}
    if action not in PARAMETRES or not x.keys() <= PARAMETRES[action] or not carte:
        raise ToolError(
            "Action, carte ou option incompatible avec la modification demandée."
        )
    if type(appliquer) is not bool or (
        appliquer
        and (
            not version
            or not all(callable(f) for f in (avant_envoi, envoyer, archiver))
        )
    ):
        raise ToolError(
            "Simuler d’abord et reprendre la version avec les mêmes paramètres."
        )
    plan, m, direct, etat = _snapshot(d, hd, carte, action)
    avant, apres, paquet = _preparer(hd, action, x, plan, m, direct, etat)
    revision = programmes.empreinte([etat, action, x, paquet])
    if appliquer and version != revision:
        raise ToolError("Carte ou demande modifiée. Refaire la simulation.")
    resultat = {
        "carte": plan.name,
        "carte_id": plan.map_id,
        "action": action,
        "demande": x,
        "version": revision,
        "avant": avant,
        "apres": apres,
        "modification": avant != apres,
        "simulation": not appliquer,
        "envoye": False,
        "confirme": False,
    }
    if action in ("separer", "fusionner", "afficher", "masquer"):
        resultat["attention"] = (
            "La géométrie ou les pièces accessibles peuvent changer. Vérifier les profils, l’ordre, "
            "les programmes et les raccourcis. La copie locale ne restaure pas le plan du robot."
        )
    if action in ("sol", "renommer_piece", "renommer_carte"):
        resultat["attention"] = (
            "Contrôler les profils d’humidité et les correspondances de maison.toml après édition."
        )
    if action == "selectionner":
        resultat["attention"] = (
            "Choisir l’étage où se trouve le robot. Cette commande ne le déplace pas."
        )
    if not appliquer or avant == apres:
        return resultat
    date = maps._cached_live_object(d).get("updateDate")
    _, _, recent, relu = _snapshot(d, hd, carte, action, actualiser=True)
    nouveau = maps._cached_live_object(d).get("updateDate")
    if (
        etat != relu
        or recent.timestamp_ms < direct.timestamp_ms
        or type(date) is not int
        or type(nouveau) is not int
        or nouveau <= date
    ):
        raise ToolError(
            "La carte a changé ou sa mise à jour n’est pas confirmée. Aucun envoi."
        )
    copie = archiver({"avant": etat, "commande": paquet, "version": revision})
    if not copie:
        raise ToolError("Copie du plan non confirmée. Aucun envoi.")
    resultat["copie_locale"] = str(copie)
    inventaire = avant_envoi(plan)
    if _snapshot(d, hd, carte, action, direct=recent, inventaire=inventaire)[3] != etat:
        raise ToolError("La grille enregistrée ou les pièces ont changé. Aucun envoi.")
    if maps._cached_live_object(d).get("updateDate") != nouveau:
        raise ToolError("Carte republiée pendant la préparation. Aucun envoi.")
    params = [{"piid": 4, "value": json.dumps(paquet, separators=(",", ":"))}]
    transmettre(d, envoyer, params, resultat)
    try:
        resultat["confirme"] = _confirmer(d, action, plan, m, paquet)
    except Exception as ex:  # noqa: BLE001 - pas de données cloud ni de renvoi après une lecture impossible
        resultat["erreur_relecture"] = type(ex).__name__
    if not resultat["confirme"] or not resultat["acquitte"]:
        resultat["suite"] = (
            "Carte ou accusé à vérifier. Ne pas répéter. Relire get_pieces et get_plans après synchronisation."
        )
    return resultat
