"""Comparaison locale des sauvegardes Aqua10. Coordonnées des centres en mm."""

import json
import math
from collections import Counter
from pathlib import Path

from dreame_cli.mcp_server import ToolError

import laser

PAS = 50  # Repère de laser.centre et laser.grilles_slam, distinct de la grille fine.
ERREURS = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError)


def _lire(fichier):
    if fichier.is_symlink() or not fichier.is_file():
        raise ValueError
    return json.loads(fichier.read_bytes())


def _positions(lignes, *, non_nuls=False):
    """Une absence de couche n'est pas une grille vide."""
    if not isinstance(lignes, list):
        return None
    resultat = {}
    try:
        for x, y, code in lignes:
            if not all(type(v) is int for v in (x, y, code)) or x % PAS != PAS // 2 or y % PAS != PAS // 2:
                return None
            if non_nuls and not 1 <= code <= 255:
                return None
            if (x, y) in resultat and resultat[x, y] != code:
                return None
            resultat[x, y] = code
    except (ValueError, TypeError):
        return None
    return resultat


def _archive(fichier, carte, date):
    obj = _lire(fichier)
    cadre = obj["fenetre_archive"]
    origine = x0, y0 = cadre["origine_mm"]
    largeur, hauteur = cadre["dimensions_xy"]
    grille = obj["grilles_archive"]["pieces"]
    obstacles = _positions(obj["obstacles_xy_code"])
    indices = obj.get("origine_locale_indices")
    if (
        obj["source"] != "archive"
        or obj["carte_id"] != carte
        or obj["sauvegarde"]["horodatage"] != date
        or cadre["axes"] != "[x][y]"
        or not all(
            type(v) is int
            for v in (
                x0,
                y0,
                largeur,
                hauteur,
                obj["carte_id"],
                obj["sauvegarde"]["horodatage"],
                obj["pas_mm"],
                cadre["pas_mm"],
            )
        )
        or obj["pas_mm"] != PAS
        or cadre["pas_mm"] != PAS
        or x0 % PAS
        or y0 % PAS
        or (indices is not None and indices != [x0 // PAS + 1800, y0 // PAS + 1800])
        or largeur <= 0
        or hauteur <= 0
        or not isinstance(grille, list)
        or len(grille) != largeur
        or any(not isinstance(colonne, list) or len(colonne) != hauteur for colonne in grille)
        or any(type(i) is not int or not 0 <= i < 64 for colonne in grille for i in colonne)
        or obstacles is None
        or ("cases_obstacles" in obj and obj["cases_obstacles"] != len(obj["obstacles_xy_code"]))
    ):
        raise ValueError
    pieces = {
        (x0 + x * PAS + PAS // 2, y0 + y * PAS + PAS // 2): piece
        for x, colonne in enumerate(grille)
        for y, piece in enumerate(colonne)
    }
    tuiles = obj.get("tuiles_xy_code")
    comptes = obj.get("tuiles_cases_non_nulles")

    def couche(nom):
        cases = _positions(tuiles.get(nom), non_nuls=True) if isinstance(tuiles, dict) else None
        if cases is not None and isinstance(comptes, dict) and comptes.get(nom) != len(cases):
            return None
        return cases

    return {
        "date": date,
        "origine": origine,
        "pieces": pieces,
        "obstacles": obstacles,
        "lds": _positions(obj.get("lds_xy_code_non_nul"), non_nuls=True),
        "trace": couche("history_trace_map"),
        "cliff": couche("history_cliff_map"),
        "tapis": couche("carpet_map_bit"),
    }


def _selection(base, carte, avant, apres):
    if (
        type(carte) is not int
        or carte < 1
        or any(v is not None and (type(v) is not int or v < 1) for v in (avant, apres))
    ):
        raise ToolError("Carte et horodatages entiers positifs attendus.")
    if avant is not None and apres is not None and avant >= apres:
        raise ToolError("La première sauvegarde doit précéder la seconde.")
    prefixe = f"laser-{carte}-"
    dates = []
    for f in base.glob(prefixe + "*.json"):
        suffixe = f.stem[len(prefixe) :]
        if suffixe.isascii() and suffixe.isdecimal() and not suffixe.startswith("0"):
            dates.append(int(suffixe))
    dates.sort(reverse=True)
    cache, ignores = {}, set()

    def lire(date):
        if date not in cache:
            try:
                cache[date] = _archive(base / f"{prefixe}{date}.json", carte, date)
            except ERREURS:
                if date in (avant, apres):
                    raise ToolError(
                        f"Sauvegarde locale {date} absente ou incompatible pour cette carte."
                    ) from None
                ignores.add(date)
                cache[date] = None
        return cache[date]

    for fin in [apres] if apres is not None else dates:
        if avant is not None and fin <= avant:
            break
        b = lire(fin)
        if b is None:
            continue
        disjoints = set()
        for debut in [avant] if avant is not None else dates:
            if debut >= fin:
                continue
            a = lire(debut)
            if a is not None:
                if not a["pieces"].keys().isdisjoint(b["pieces"]):
                    return a, b, sorted(ignores | disjoints, reverse=True)
                disjoints.add(debut)
        ignores.add(fin)
    raise ToolError(
        "Deux archives locales compatibles du même plan sont nécessaires. Voir get_laser source=archive."
    )


def _historique(base, carte, debut, fin):
    """Derniers contours de fin de mission disponibles dans l'intervalle, sans mêler les époques."""
    try:
        sol = _lire(base / f"sol-{carte}.json")
        if sol["carte"] != carte or not isinstance(sol["passages"], list):
            return None
    except ERREURS:
        return None
    retenu = None
    for passage in sol["passages"]:
        try:
            sig = passage["signaux"]
            t, u = passage["passage"], sig["fin_trame"]
            zones = sig.get("zones_basses_fin")
            if (
                passage["carte"] != carte
                or sig.get("carte", carte) != carte
                or sig.get("passage", t) != t
                or passage.get("termine") is False
                or type(t) is not int
                or type(u) is not int
                or not debut <= t <= u <= fin
                or not isinstance(zones, list)
            ):
                continue
            for zone in zones:
                points = zone["polygone_mm"]
                if len(points) < 3 or not all(
                    type(v) in (float, int) and math.isfinite(v) for x, y in points for v in (x, y)
                ):
                    raise ValueError
            if retenu is None or u > retenu["fin_trame"]:
                retenu = {"passage": t, "fin_trame": u, "zones": zones}
        except ERREURS:
            continue
    return retenu


def _ecarts(a, b):
    if a is None or b is None:
        return None
    communes = a.keys() & b.keys()
    codes = Counter(f"{a[p]}→{b[p]}" for p in communes if a[p] != b[p])
    return {
        "avant": len(a),
        "apres": len(b),
        "communes": len(communes),
        "ajouts": len(b) - len(communes),
        "retraits": len(a) - len(communes),
        "codes_modifies": sum(codes.values()),
        "transitions": dict(sorted(codes.items())),
    }


def _groupes(cases):
    # Même voisinage et ordre stable que le code 3 de laser.py. Le 3 sert ici de filtre uniquement.
    return laser.groupes_lds((x, y, 3) for x, y in cases)


def _localiser(groupe):
    x, y = zip(*groupe)
    return {"cases": len(groupe), "bornes_centres_mm": [[min(x), min(y)], [max(x), max(y)]]}


def _signaux(a, b, pieces):
    if b is None:
        return None
    groupes = _groupes(b)
    return {
        "cases": len(b),
        "groupes": len(groupes),
        "hors_fenetre": len(b.keys() - pieces.keys()),
        "par_piece": laser.distribution(pieces[p] for p in b if p in pieces),
        "principaux": [
            {
                **_localiser(g),
                "par_piece": laser.distribution(pieces[p] for p in g if p in pieces),
                "codes": laser.distribution(b[p] for p in g),
            }
            for g in groupes[:3]
        ],
        "evolution": _ecarts(a, b),
    }


def _codes_apres(cases, apres):
    lds, trace = apres["lds"], apres["trace"]
    return {
        "avec_trace": None if trace is None else sum(p in trace for p in cases),
        "avec_lds_5_7": None if lds is None else sum(lds.get(p) in (5, 7) for p in cases),
    }


def _appuis(cases, apres, basses):
    return {
        **_codes_apres(cases, apres),
        "dans_zones_basses": None if basses is None else len(cases & basses),
    }


def _pieces(avant, apres, basses):
    a, b = avant["pieces"], apres["pieces"]
    communes = a.keys() & b.keys()
    gains = {p for p in communes if not a[p] and b[p]}
    pertes = {p for p in communes if a[p] and not b[p]}
    changements = {p for p in communes if a[p] and b[p] and a[p] != b[p]}
    differentes = gains | pertes | changements
    pieces = ({a[p] for p in differentes} | {b[p] for p in differentes}) - {0}
    par_piece = {}
    for n in sorted(pieces):
        nouvelles = {p for p in gains if b[p] == n}
        groupes = _groupes(nouvelles)
        par_piece[str(n)] = {
            "gains": len(nouvelles),
            "pertes": sum(a[p] == n for p in pertes),
            "reaffectees_depuis": laser.distribution(a[p] for p in changements if b[p] == n),
            "reaffectees_vers": laser.distribution(b[p] for p in changements if a[p] == n),
            **_appuis(nouvelles, apres, basses),
            "groupes": len(groupes),
            "plus_grand_groupe": (
                {**_localiser(groupes[0]), **_appuis(groupes[0], apres, basses)} if groupes else None
            ),
        }
    return {
        "origine_avant_mm": avant["origine"],
        "origine_apres_mm": apres["origine"],
        "cases_communes": len(communes),
        "attribuees_hors_comparaison": {
            "avant": sum(bool(a[p]) for p in a.keys() - communes),
            "apres": sum(bool(b[p]) for p in b.keys() - communes),
        },
        "gains": len(gains),
        "pertes": len(pertes),
        "changements": len(changements),
        **_appuis(gains, apres, basses),
        "par_piece": par_piece,
    }


def analyser(base: Path, carte_id: int, avant: int | None = None, apres: int | None = None) -> dict:
    """Choisit la paire locale compatible la plus récente, respectant les dates imposées."""
    a, b, ignores = _selection(base, carte_id, avant, apres)
    historique = _historique(base, carte_id, a["date"], b["date"])
    basses = zones = None
    if historique is not None:
        contours = historique.pop("zones")
        points = b["pieces"].keys()
        masque = laser.dans_polygones(list(points), contours)
        basses = {p for p, dedans in zip(points, masque) if dedans}
        zones = {
            **historique,
            "polygones": len(contours),
            "centres_dans_fenetre": len(basses),
            **_codes_apres(basses, b),
        }
    ajouts = b["obstacles"].keys() - a["obstacles"].keys()
    return {
        "source": "archives_locales",
        "carte_id": carte_id,
        "avant": a["date"],
        "apres": b["date"],
        "archives_ignorees": ignores,
        "pas_mm": PAS,
        "couches_indisponibles": {
            nom: [k for k in ("lds", "trace", "cliff", "tapis") if obj[k] is None]
            for nom, obj in (("avant", a), ("apres", b))
        },
        "obstacles": {
            **_ecarts(a["obstacles"], b["obstacles"]),
            "ajouts_par_piece": laser.distribution(b["pieces"][p] for p in ajouts if p in b["pieces"]),
            "ajouts_hors_fenetre": len(ajouts - b["pieces"].keys()),
            "hors_fenetre_avant": len(a["obstacles"].keys() - a["pieces"].keys()),
            "hors_fenetre_apres": len(b["obstacles"].keys() - b["pieces"].keys()),
        },
        "lds": _ecarts(a["lds"], b["lds"]),
        "pieces": _pieces(a, b, basses),
        "zones_basses": zones,
        "cliff": _signaux(a["cliff"], b["cliff"], b["pieces"]),
        "tapis": _signaux(a["tapis"], b["tapis"], b["pieces"]),
        "lecture": "Seuls les centres XY communs aux deux fenêtres entrent dans les gains de pièce "
        "(0 vers pièce), pertes et réaffectations. Appuis sur les gains dans la dernière archive, "
        "trace historique et codes LDS non datés. Zones basses en fin de mission dans cet intervalle, "
        "union avec bords inclus. Huit voisins, trois plus grands groupes cliff et carpet_map_bit. "
        "Null indique une couche ou comparaison indisponible. Certains points peuvent venir d’un autre étage. "
        "Aucune preuve de nettoyage, hauteur, chute ou danger actuel.",
    }
