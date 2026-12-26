"""Repères de navigation Dreame produits sur demande. Aucune reconstitution si une trame manque."""

import json
import statistics
import time

from dreame.types import MapFrameType
from dreame_cli import history, maps
from dreame_cli.mcp_server import ToolError

import terrain


def extraire(msg):
    """Ne jamais enregistrer les messages originaux, les clés ni les noms des objets cloud."""
    if not isinstance(msg, dict) or msg.get("method") != "properties_changed":
        return []
    return [
        p["value"]
        for p in msg.get("params") or []
        if isinstance(p, dict)
        and p.get("siid") == 6
        and p.get("piid") == 1
        and isinstance(p.get("value"), str)
        and p["value"]
    ]


def lire_partielle(valeur, modele, ms):
    decoder = history.DreameVacuumMapDecoder
    p = decoder.decode_map_partial(valeur, 1, maps._map_key(modele))
    if p is None or p.frame_type not in (MapFrameType.P.value, MapFrameType.I.value):
        return None
    brut = p.data_json or {}
    if "cover" in brut or "diff" in brut:
        p.version = 3
    m, _ = decoder.decode_map_data_from_partial(p)
    if not m:
        return None
    pos = None if brut.get("nr") else terrain.position_robot(m.robot_position)
    carte = m.saved_map_id
    if "saveMapId" in brut:
        explicite = brut["saveMapId"]
        if type(explicite) is not int or (carte is not None and explicite != carte):
            raise ValueError("Identifiant de carte incohérent")
        carte = explicite
    return {
        "reception_ms": ms,
        "trame_ms": m.timestamp_ms,
        "serie": p.map_id,
        "numero": p.frame_id,
        "type": MapFrameType(p.frame_type).name,
        "carte_id": carte,
        "robot_xy_cap": None if pos is None else [int(pos.x), int(pos.y), int(pos.a)],
        "position_indeterminee": pos is None,
        "laser_xy": [[int(o.x), int(o.y)] for o in (m.laser_obstacles or {}).values()],
        "ia_xy": [[int(o.x), int(o.y), o.type.name] for o in (m.obstacles or {}).values()],
        "points_trajet": len(m.path or []),
    }


class Suivi:
    def __init__(self, modele, duree, exporter):
        self.modele = modele
        self.exporter = exporter
        self.debut = time.time_ns() // 1_000_000
        self.fin = self.debut + duree * 1000
        self.trames = []
        self.lds = []
        self.avis = []
        self.erreurs = 0
        self.pertes = 0

    def noter_lds(self, ms, lot):
        codes = {"27.6": "LDS_STATUS", "28.3": "AUTO_LDS_COVERAGE", "28.4": "LDS_STATE"}
        maj = {codes[k]: v for k, v in lot if k in codes and type(v) in (bool, int)}
        if maj:
            self.lds.append({"reception_ms": ms, **maj})
        return bool(maj)

    def ajouter(self, ms, lot, valeurs):
        maj = self.noter_lds(ms, lot)
        if not any(k in ("6.1", "6.3") for k, v in lot):
            if maj:
                self.publier(False)
            return
        if any(k == "6.1" for k, v in lot):
            self.avis.append(ms)
        for v in valeurs:
            try:
                t = lire_partielle(v, self.modele, ms)
            except Exception:  # noqa: BLE001 - données externes facultatives, priorité aux reprises
                t = None
            if t is None:
                self.erreurs += 1
                continue
            if self.trames:
                avant = self.trames[-1]
                if t["serie"] == avant["serie"] and t["numero"] == avant["numero"]:
                    continue
                if t["serie"] != avant["serie"] or t["numero"] != avant["numero"] + 1:
                    self.pertes += 1
            self.trames.append(t)
        self.publier(False)

    def publier(self, termine):
        ecarts = [b - a for a, b in zip(self.avis, self.avis[1:])]
        rapport = {
            "debut_ms": self.debut,
            "fin_prevue_ms": self.fin,
            "termine": termine,
            "messages_6_1": len(self.avis),
            "evenements_lds": self.lds,
            "trames_decodees": len(self.trames),
            "ecart_median_ms": statistics.median(ecarts) if ecarts else None,
            "discontinuites": self.pertes,
            "indecodables": self.erreurs,
            "derniere": self.trames[-1] if self.trames else None,
            "lecture": "Messages MQTT 6.1 décodés séparément. 6.3 indique un objet disponible. "
            "Les coordonnées sont celles du robot, en mm avec cap en degrés. "
            "Une discontinuité interdit de supposer le trajet entre deux points. "
            "Les codes LDS sont bruts, sans déduction sur la hauteur de la tourelle. "
            "Aucune preuve de balayage ou de position humaine.",
        }
        try:
            complet = {**rapport, "trames": self.trames}
            self.exporter("suivi-cartes", complet)
            if termine and (self.trames or self.lds):
                rapport["parcours_json"] = self.exporter(f"suivi-cartes-{self.debut}", complet)
        except (OSError, ValueError, TypeError):
            rapport["enregistrement"] = "échec"
        return rapport


def dernier(base):
    try:
        obj = json.loads((base / "suivi-cartes.json").read_bytes())
        if (
            not isinstance(obj, dict)
            or type(obj["termine"]) is not bool
            or type(obj["debut_ms"]) is not int
            or type(obj["fin_prevue_ms"]) is not int
            or not isinstance(obj["trames"], list)
            or not all(isinstance(v, dict) and type(v.get("reception_ms")) is int for v in obj["trames"])
            or obj["derniere"] != (obj["trames"][-1] if obj["trames"] else None)
        ):
            raise ValueError("Structure du relevé inconnue")
    except (ValueError, OSError, KeyError, TypeError):
        raise ToolError("Aucun suivi lisible. Utiliser get_evenements ou trajet_discret.") from None
    for v in obj["trames"]:
        if v.get("robot_xy_cap") == [0, 0, 0]:
            v.update(robot_xy_cap=None, position_indeterminee=True)
    obj["derniere"] = obj["trames"][-1] if obj["trames"] else None
    t = obj.get("derniere")
    maintenant = time.time_ns() // 1_000_000
    return {
        **obj,
        "source": "suivi",
        "balayage_confirme": False,
        "age_mesures_laser_s": None,
        "fenetre_ouverte": not obj["termine"] and obj["debut_ms"] <= maintenant <= obj["fin_prevue_ms"],
        "age_derniere_reception_s": None if not t else (maintenant - t["reception_ms"]) / 1000,
    }
