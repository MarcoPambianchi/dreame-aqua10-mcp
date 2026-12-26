"""Couches numériques du fichier de fin de passage de l'Aqua10.

La lecture est volontairement sélective. Les lignes d'objets contiennent aussi
les références privées des photos. Elles ne doivent pas sortir du pilote.
"""

import json
import math
import re

from dreame.types import CleaningProgressInfo, ObstacleType
from dreame_cli.history import ROBOT_RADIUS_MM


def _nom(n):
    return n if isinstance(n, str) and re.fullmatch(r"[a-zA-Z0-9_.-]+", n) else None


def _numerique(v):
    if isinstance(v, (int, float)) and math.isfinite(v):
        return v
    if isinstance(v, list):
        return [_numerique(a) for a in v]
    return None


def _listes(v):
    return v if isinstance(v, list) else []


def etapes(raw):
    """Même format dans la propriété 4.66 et dans le fichier de fin de tâche."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            # Certains firmwares échappent les guillemets de toute la liste.
            try:
                raw = json.loads(raw.replace(r"\"", '"'))
            except ValueError:
                return []
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return []
    return [
        {"tp": int(e["tp"]), "name": _numerique(e["name"]), "val": _numerique(e["val"])}
        for e in _listes(raw)
        if isinstance(e, dict)
        and str(e.get("tp", "")).isdecimal()
        and isinstance(e.get("name"), list)
        and isinstance(e.get("val"), list)
    ]


def progression(raw):
    lignes = etapes(raw)
    if not lignes:
        return None
    try:
        v = CleaningProgressInfo(lignes).as_dict()
        return v if v.get("steps") else None
    except (IndexError, TypeError, ValueError, AttributeError, KeyError):
        return None


def zones_basses(zones):
    """Polygones Dreame. La surface indiquée est celle du contour, sans preuve de couverture."""
    if not isinstance(zones, list):
        return None
    resultat = []
    for zone in zones:
        if not isinstance(zone, dict):
            continue
        p = _listes(zone.get("roi"))
        if len(p) < 6 or len(p) % 2 or not all(type(x) in (int, float) and math.isfinite(x) for x in p):
            continue
        resultat.append(
            {
                **{
                    k: _numerique(zone.get(k))
                    for k in ("id", "type", "hide", "area")
                    if type(zone.get(k)) in (int, float, bool)
                },
                "polygone_mm": [[x, y] for x, y in zip(p[::2], p[1::2])],
            }
        )
    return resultat


def _points(v):
    points = []
    for p in _listes(v):
        if isinstance(p, list) and len(p) >= 2:
            try:
                x, y = float(p[0]), float(p[1])
                if math.isfinite(x) and math.isfinite(y):
                    points.append([x, y])
            except (ValueError, TypeError):
                continue
    return points


def _ia(m, lignes):
    resultat = []
    for row in lignes:
        if not isinstance(row, list) or len(row) < 4:
            continue
        try:
            x, y, code, score = float(row[0]), float(row[1]), int(row[2]), float(row[3])
            if not all(math.isfinite(i) for i in (x, y, score)):
                continue
        except (TypeError, ValueError):
            continue
        type_ia = ObstacleType._value2member_map_.get(code)
        lu = "brut"
        if code in (160, 166, 207):
            lu = "code non interprété"
        elif code == ObstacleType.BLOCKED_ROOM.value:
            lu = "indication de pièce"
        elif m.version == 2 and str(row[-1]) in {"3", "4"} and len(row) > 4:
            # Tasshack 2.0.5 pour la version de carte 2. Le dernier champ
            # était interprété différemment par le lecteur 2.0.3.
            lu = "masqué" if str(row[-1]) == "4" else "erreur"
        resultat.append(
            {
                "x": x,
                "y": y,
                "code": code,
                "score_brut": score,
                "categorie": type_ia.name if type_ia is not None else None,
                "statut_lecture": lu,
            }
        )
    return resultat


def extraire(m, data, debut):
    """Ne jamais assimiler une rubrique absente à un capteur qui renvoie zéro."""
    infos = data.get("ai_model_inuse") or {}
    ia = {
        "plateforme": _nom(infos.get("platform")),
        "modeles": [
            {"nom": _nom(o.get("name")), "version": _nom(o.get("version"))}
            for o in _listes(infos.get("models"))
            if isinstance(o, dict)
        ],
    }
    mesures = {k: _points(data.get(k)) for k in ("bump", "cliff", "navi_ps") if k in data}
    tapis = [t for t in _listes(data.get("carpet_press_times")) if type(t) is int]
    fin = int(data.get("timestamp_ms") or 0) // 1000
    base = m.charger_position
    positions = mesures.get("bump", [])
    dans_station = None
    if base is not None and "bump" in mesures:
        dans_station = sum(math.hypot(x - base.x, y - base.y) <= ROBOT_RADIUS_MM for x, y in positions)
    brut = _ia(m, _listes(data.get("ai_obstacle")))
    bilan = {
        "lavages_rouleau": data.get("wt") if type(data.get("wt")) is int else None,
        "vidages_poussiere": data.get("ds") if type(data.get("ds")) is int else None,
        "lignes_ia": len(brut) if "ai_obstacle" in data else None,
        "ia_masquees": sum(o["statut_lecture"] == "masqué" for o in brut),
        "ia_decodees": len(m.obstacles or {}),
        "laser_bruts": len(_listes(data["laser_obstacle"])) if "laser_obstacle" in data else None,
        "bump_pres_de_la_base": dans_station,
        "tapis_dans_intervalle": len({t for t in tapis if debut <= t <= fin})
        if "carpet_press_times" in data and fin >= debut
        else None,
    }
    for cle in ("bump", "cliff", "navi_ps"):
        bilan[cle + "_bruts"] = len(mesures[cle]) if cle in mesures else None
        bilan[cle + "_positions_distinctes"] = (
            len({tuple(xy) for xy in mesures[cle]}) if cle in mesures else None
        )
    return {
        "carte": m.saved_map_id,
        "passage": debut,
        "fin_trame": fin or None,
        "bilan": bilan,
        "ia_embarquee": ia,
        "ia_brute": brut,
        **mesures,
        "carpet_press_times": tapis,
        "chronologie": [
            {"ts": _nom(e.get("ts")), "ct": _numerique(e.get("ct"))}
            for e in _listes(data.get("tl"))
            if isinstance(e, dict)
        ],
        "mouvement": {
            k: v
            for k, v in (data.get("motion_action_statistics") or {}).items()
            if _nom(k) and type(v) in (int, float)
        },
        "etapes": etapes(data.get("cleaningProcess")),
        "progression": progression(data.get("cleaningProcess")),
        "zones_basses": zones_basses(data.get("sneak_areas")),
        "zones_basses_fin": zones_basses(data.get("sneak_areas_end")),
        "pieces": {
            k: [i for i in v if type(i) is int] if isinstance(v := getattr(m, k, None), list) else None
            for k in (
                "skipped_segments",
                "pending_segments",
                "completed_segments",
                "extra_clean_segments",
                "extra_cleaned_segments",
                "cleaned_segments",
            )
        },
        "codes": {
            k: _numerique(data[k])
            for k in (
                "psr",
                "carpet_level",
                "trapped_type",
                "backhome_fail_times",
                "clean_finish_remain_electricity",
                "map_used_times",
                "multi_map_cnt",
                "completeFlag",
                "area_clean_detail",
            )
            if k in data
        },
    }
