"""Dreamehome. Éditer un seul élément du plan actif, sans démarrer le robot."""

import hashlib
import json
import math
from copy import deepcopy
from types import SimpleNamespace

from dreame.device import DreameVacuumDevice
from dreame.types import PIID, DreameVacuumProperty
from dreame_cli import maps
from dreame_cli.history import ROBOT_RADIUS_MM
from dreame_cli.mcp_server import ToolError

import cartographie

# Le pilote remplace une famille entière. Une couche absente est distincte d’une liste vide.
RESTRICTIONS = {"mur": "virtual_walls", "interdit": "no_go_areas", "sans_lavage": "no_mopping_areas"}
SEUILS = {
    "seuil_franchissable": "passable_thresholds",
    "seuil_infranchissable": "impassable_thresholds",
    "rampe": "ramps",
}
RIDEAUX = {"rideau": "curtains"}
COUCHES = RESTRICTIONS | SEUILS | RIDEAUX
RECTANGLES = ("interdit", "sans_lavage", "rampe")
CONVERSIONS = {
    "interdit": "sans_lavage", "sans_lavage": "interdit",
    "seuil_franchissable": "seuil_infranchissable", "seuil_infranchissable": "seuil_franchissable",
}


def _ligne(type_zone, z):
    """Deux coins opposés dans la commande, quatre coins dans le décodeur Tasshack."""
    if type_zone in RECTANGLES:
        x0, y0, x1, y1 = z.x0, z.y0, z.x2, z.y2
        if (
            (z.x1, z.y1, z.x3, z.y3) != (x1, y0, x0, y1) or x1 <= x0 or y1 <= y0
            or z.hidden or (type_zone == "rampe" and z.angle is None)
        ):
            raise ToolError("Rectangle non représentable sans perte sur cette carte.")
        ligne = [x0, y0, x1, y1] + ([] if z.angle is None else [z.angle])
    else:
        ligne = [z.x0, z.y0, z.x1, z.y1]
    if any(type(v) is not int for v in ligne) or ligne[:2] == ligne[2:4]:
        raise ToolError("Coordonnées de carte incomplètes ou invalides.")
    return ligne


def _couches(m):
    zones = {}
    for type_zone, attribut in COUCHES.items():
        elements = getattr(m, attribut, None)
        if elements is not None and not isinstance(elements, list):
            raise ToolError("Couche de carte non reconnue.")
        zones[type_zone] = None if elements is None else [_ligne(type_zone, z) for z in elements]
    return zones


def _lecture_seule(m):
    # Sur l’Aqua10, set_carpet_area enchaîne les écritures des matières et des
    # franges. set_low_lying_area signale explicitement une édition non prise en charge.
    couches = {}
    for cle, attribut in (
        ("tapis_dessines", "carpets"), ("tapis_detectes", "detected_carpets"),
        ("tapis_ignores", "deleted_carpets"), ("zones_basses", "low_lying_areas"),
    ):
        elements = getattr(m, attribut, None)
        couches[cle] = None if elements is None else [
            {
                "id": z.id, "cadre_mm": [z.x0, z.y0, z.x2, z.y2], "polygone_mm": z.polygon,
                "masque": z.hidden,
                **({"type": z.type} if cle == "zones_basses" else {
                    "ellipse": z.ellipse, "matiere": z.carpet_type, "franges": z.tassel,
                }),
            }
            for z in elements
        ]
    couches["ruptures_de_niveau_mm"] = None if m.cliffs is None else [_ligne("rupture", z) for z in m.cliffs]
    return deepcopy(couches)


def _etat(d, plan, direct):
    if (
        plan.current is not True or plan.version != 2 or direct.version != 2
        or direct.saved_map_id != plan.map_id or direct.saved_map_status != 2
        or type(direct.map_id) is not int or type(direct.timestamp_ms) is not int or direct.timestamp_ms <= 0
        or any(v is not False for v in (direct.temporary_map, direct.empty_map, direct.new_map))
        or not direct.segments or set(direct.segments) != {p.id for p in plan.rooms}
    ):
        raise ToolError("Le plan actif enregistré n’est pas confirmé. Vérifier l’étage dans Dreamehome.")
    m = maps.map_data(d, plan.map_id)
    if m.map_id != plan.map_id or m.version != 2 or not m.segments or set(m.segments) != set(direct.segments):
        raise ToolError("Le plan enregistré et la carte courante ne correspondent pas.")
    cadre = m.dimensions
    if (
        not cadre
        or any(type(n) is not int for n in (cadre.left, cadre.top, cadre.width, cadre.height, cadre.grid_size))
        or min(cadre.width, cadre.height, cadre.grid_size) <= 0
    ):
        raise ToolError("Repère de la carte indisponible.")
    base = m.charger_position
    return {
        "carte": plan.name, "carte_id": plan.map_id, "carte_directe": direct.map_id,
        "pieces": sorted((r.id, r.name, r.hidden) for r in plan.rooms),
        "cadre_mm": [cadre.left, cadre.top, cadre.left + cadre.width * cadre.grid_size,
                     cadre.top + cadre.height * cadre.grid_size],
        "base_mm": [base.x, base.y] if base else None,
        "zones": _couches(m), "lecture_seule": _lecture_seule(m),
    }


def _fiche(numero, ligne):
    return {
        "numero": numero, "coordonnees_mm": ligne[:4],
        **({"angle": ligne[4]} if len(ligne) == 5 else {}),
    }


def lire(d, plan):
    """Lecture du plan enregistré et contrôle de sa correspondance avec le plan actif."""
    direct = maps.live_map(d)
    etat = _etat(d, plan, direct)
    actuelles = _couches(direct)
    etat["ecarts_avec_direct"] = [k for k, v in etat["zones"].items() if v != actuelles[k]]
    etat["zones"] = {
        k: None if lignes is None else [_fiche(i, ligne) for i, ligne in enumerate(lignes, 1)]
        for k, lignes in etat["zones"].items()
    }
    etat["trame_ms"] = direct.timestamp_ms
    etat["repere"] = "Millimètres Dreame, extrémités de la ligne ou coins opposés avant rotation en degrés."
    return etat


def _geometrie(etat, direct, type_zone, ligne):
    """Valider le contour après rotation et éviter de condamner le robot ou sa station."""
    x0, y0, x1, y1 = ligne[:4]
    gauche, bas, droite, haut = etat["cadre_mm"]
    rectangle = type_zone in RECTANGLES
    if (x0, y0) == (x1, y1) or (rectangle and (x0 >= x1 or y0 >= y1)):
        raise ToolError("Choisir deux points distincts ou un rectangle avec x0 < x1 et y0 < y1.")
    if not (gauche <= min(x0, x1) <= max(x0, x1) <= droite and bas <= min(y0, y1) <= max(y0, y1) <= haut):
        raise ToolError("Coordonnées hors du cadre de la carte.")
    dx, dy = x1 - x0, y1 - y0
    if rectangle:
        angle = ligne[4] % 360 if len(ligne) == 5 else 0
        if angle % 90:
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        else:
            c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[angle // 90]
        largeur, hauteur, echelle = dx, dy, 1
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (abs(c) * dx + abs(s) * dy) / 2, (abs(s) * dx + abs(c) * dy) / 2
        if cx - rx < gauche or cy - ry < bas or cx + rx > droite or cy + ry > haut:
            raise ToolError("Rectangle tourné hors du cadre de la carte.")
    else:
        c, s = dx, dy
        largeur, hauteur, echelle = dx * dx + dy * dy, 0, math.hypot(dx, dy)

    def local(x, y):
        # Doubler les coordonnées et garder le vecteur entier d’un seuil.
        # Une division flottante perdrait les contacts exacts en bout de ligne.
        x, y = 2 * x - x0 - x1, 2 * y - y0 - y1
        return c * x + s * y, c * y - s * x

    if type_zone in ("seuil_franchissable", "rampe"):
        # Axes séparateurs du rectangle (hauteur nulle pour un seuil) et du segment.
        ruptures = etat["lecture_seule"]["ruptures_de_niveau_mm"] or []
        for trait in ruptures + [_ligne("rupture", z) for z in direct.cliffs or []]:
            a, b = local(*trait[:2])
            u, v = local(*trait[2:])
            if (
                min(a, u) <= largeur and max(a, u) >= -largeur
                and min(b, v) <= hauteur and max(b, v) >= -hauteur
                and abs(a * v - b * u) <= largeur * abs(v - b) + hauteur * abs(u - a)
            ):
                raise ToolError("Le passage croise une rupture de niveau signalée sur la carte.")
        return
    if type_zone == "rideau":
        return
    positions = [etat["base_mm"]]
    for point in (direct.charger_position, direct.robot_position):
        if point:
            positions.append([point.x, point.y])
    for x, y in filter(None, positions):
        u, v = local(x, y)
        distance = math.hypot(max(0, abs(u) - largeur), max(0, abs(v) - hauteur)) / (2 * echelle)
        if distance <= ROBOT_RADIUS_MM:
            raise ToolError("Le tracé empiète sur la station ou la position du robot.")


def _paquet(direct, zones, famille):
    # Pas de protocole, ni de gestionnaire en tâche de fond. Intercepter la
    # préparation native et vérifier son contenu avant l’unique ordre du serveur.
    local = SimpleNamespace(
        _map_manager=None, status=SimpleNamespace(current_map=direct),
        update_map_data_async=lambda donnees: donnees,
    )
    if famille is RESTRICTIONS:
        methode, cle, champs = DreameVacuumDevice.set_restricted_zone, "vw", ("line", "rect", "mop")
    elif famille is SEUILS:
        methode, cle, champs = DreameVacuumDevice.set_threshold, "vws", ("vwsl", "npthrsd", "ramp")
    else:
        methode, cle, champs = DreameVacuumDevice.set_curtain, "curtain", ("line",)
    lignes = [zones[k] for k in famille]
    paquet = methode(local, *deepcopy(lignes))
    if paquet != {cle: dict(zip(champs, lignes, strict=True))}:
        raise ToolError("L’ordre préparé ne préserve pas les autres zones.")
    return paquet


def _relire(d, plan, precedent):
    date = maps._cached_live_object(d).get("updateDate")
    try:
        direct = maps.live_map(d, refresh=True)
    except maps.LiveMapStale:
        raise ToolError("Carte non renouvelée.") from None
    publication = maps._cached_live_object(d).get("updateDate")
    if (
        type(date) is not int or type(publication) is not int or publication <= date
        or type(direct.timestamp_ms) is not int or direct.timestamp_ms < precedent.timestamp_ms
    ):
        raise ToolError("Carte non renouvelée ou trame antérieure à la précédente.")
    return direct, _etat(d, plan, direct), publication


def _concordance(etat, direct, famille):
    actuelles = _couches(direct)
    if any(etat["zones"][k] is None or etat["zones"][k] != actuelles[k] for k in famille):
        raise ToolError("Couche manquante ou différente sur le plan courant. Relire les zones.")
    if famille is SEUILS and direct.virtual_thresholds is not None:
        raise ToolError("Format des seuils ambigu.")


def _identique(type_zone, a, b):
    if type_zone in RECTANGLES:
        return a[:4] == b[:4] and (a[4:] or [0]) == (b[4:] or [0])
    return a == b or a == b[2:] + b[:2]


def modifier(
    d, plan, action, type_zone, *, numero=None, coordonnees_mm=None, angle=None,
    version=None, appliquer=False, avant_envoi=None, archiver=None, envoyer=None,
):
    """Sous le verrou du serveur. La version lie l’état initial à un seul changement précis."""
    if type(action) is not str or action not in ("ajouter", "modifier", "retirer", "convertir") or (
        type(type_zone) is not str or type_zone not in COUCHES
    ):
        raise ToolError("Action ou type de zone non pris en charge.")
    if action == "convertir" and type_zone not in CONVERSIONS:
        raise ToolError("Conversion entre les deux interdictions ou les deux types de seuils uniquement.")
    if type(appliquer) is not bool or (appliquer and (
        not version or not all(callable(f) for f in (avant_envoi, archiver, envoyer))
    )):
        raise ToolError("Simuler d’abord et reprendre la version avec les mêmes paramètres.")
    if (action == "ajouter" and numero is not None) or (
        action != "ajouter" and (type(numero) is not int or numero < 1)
    ):
        raise ToolError("Numéro à partir de 1 pour modifier, convertir ou retirer, aucun numéro pour ajouter.")
    if action in ("retirer", "convertir"):
        if coordonnees_mm is not None or angle is not None:
            raise ToolError("Pour retirer ou convertir un élément, indiquer uniquement son type et son numéro.")
    elif (
        not isinstance(coordonnees_mm, list) or len(coordonnees_mm) != 4
        or any(type(v) is not int for v in coordonnees_mm)
        or (angle is not None and (type_zone not in RECTANGLES or type(angle) is not int or not 0 <= angle < 360))
        or (type_zone == "rampe" and action == "ajouter" and angle is None)
    ):
        raise ToolError(
            "Quatre coordonnées entières en mm. Angle de 0 à 359° réservé aux rectangles, requis pour ajouter une rampe."
        )

    famille = next(g for g in (RESTRICTIONS, SEUILS, RIDEAUX) if type_zone in g)
    direct = maps.live_map(d)
    etat = _etat(d, plan, direct)
    _concordance(etat, direct, famille)
    demande = [action, type_zone, numero, coordonnees_mm, angle]
    empreinte = hashlib.sha256(json.dumps([etat, demande], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if appliquer and empreinte != version:
        raise ToolError("Plan, zones ou demande modifiés. Refaire la simulation.")
    attendu = deepcopy(etat)
    lignes = attendu["zones"][type_zone]
    if numero is not None and numero > len(lignes):
        raise ToolError("Numéro absent de cette couche.")
    indice = len(lignes) if numero is None else numero - 1
    avant = lignes[indice] if numero is not None else None
    apres, destination, nouvel_indice = None, type_zone, indice
    if action == "retirer":
        lignes.pop(indice)
    elif action == "convertir":
        destination = CONVERSIONS[type_zone]
        apres = lignes.pop(indice)
        lignes = attendu["zones"][destination]
        nouvel_indice = len(lignes)
    else:
        apres = coordonnees_mm.copy()
        if angle is not None:
            apres.append(angle)
        elif avant is not None:
            apres.extend(avant[4:])
    if apres is not None and (action == "convertir" or apres != avant):
        _geometrie(etat, direct, destination, apres)
        if any(i != nouvel_indice and _identique(destination, ligne, apres) for i, ligne in enumerate(lignes)):
            raise ToolError("Ce tracé existe déjà dans cette couche.")
        lignes[nouvel_indice:nouvel_indice + 1] = [apres]

    paquet = _paquet(direct, attendu["zones"], famille)
    resultat = {
        "carte": plan.name, "carte_id": plan.map_id, "action": action, "type_zone": type_zone,
        "numero": indice + 1, "avant": _fiche(indice + 1, avant) if avant else None,
        "apres": _fiche(nouvel_indice + 1, apres) if apres else None,
        "type_apres": destination if apres else None,
        "version": empreinte, "simulation": not appliquer, "trame_ms": direct.timestamp_ms,
        "envoye": False, "confirme": False, "changement": attendu != etat,
    }
    if not appliquer or not resultat["changement"]:
        return resultat
    recent, relu, publication = _relire(d, plan, direct)
    _concordance(relu, recent, famille)
    if relu != etat:
        raise ToolError("La carte a changé pendant les contrôles. Refaire la simulation.")
    if apres is not None:
        _geometrie(relu, recent, destination, apres)
    copie = archiver({**deepcopy(etat), "version": empreinte, "trame_ms": recent.timestamp_ms})
    if not copie:
        raise ToolError("Aucune copie locale vérifiée. Aucun envoi.")
    resultat["copie_locale"] = str(copie)
    params = [{"piid": PIID(DreameVacuumProperty.MAP_EXTEND_DATA), "value": json.dumps(paquet, separators=(",", ":"))}]
    avant_envoi()
    if _etat(d, plan, recent) != etat:
        raise ToolError("Plan enregistré modifié pendant les contrôles. Refaire la simulation.")
    if maps._cached_live_object(d).get("updateDate") != publication:
        raise ToolError("Carte republiée pendant les contrôles. Refaire la simulation.")
    cartographie.transmettre(d, envoyer, params, resultat)
    try:
        final, constate, _ = _relire(d, plan, recent)
        _concordance(constate, final, famille)
        resultat.update(trame_relue_ms=final.timestamp_ms, confirme=constate == attendu)
    except Exception as exc:  # noqa: BLE001 - après acquittement, éviter toute répétition et masquer la réponse cloud
        resultat["erreur_relecture"] = type(exc).__name__
    if not resultat["confirme"] or not resultat["acquitte"]:
        resultat["suite"] = "Zones ou accusé à vérifier. Ne pas répéter. Relire get_zones."
    return resultat
