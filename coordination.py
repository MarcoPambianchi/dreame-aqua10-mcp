"""Arbitrage local entre les clients MCP du même robot. Appeler sous session.lock.

Dreamehome n'utilise pas ce fichier. Une tâche contradictoire observée invalide le
droit de continuer. Aucun minuteur ne rend la main en plein trajet.
"""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from dreame_cli.mcp_server import ToolError


def etat_disponible(v):
    if v.get("state") == "dust_bag_drying":
        charge = {"charging", "charging_completed"}
        return v.get("charging") in charge and v.get("status") in charge
    return v.get("state") in {"idle", "charging", "charging_completed", "drying", "sleeping"}


def libre(v):
    return (
        v.get("task") == "completed"
        and etat_disponible(v)
        and v.get("error") in {"no_error", "remove_mop"}
        and v.get("charging") in {"charging", "charging_completed", "not_charging"}
        and v.get("status") in {"charging", "charging_completed", "idle", "standby", "sleeping", "drying"}
    )


class Main:
    def __init__(self, base):
        self.fichier = Path(base) / "coordination.json"

    def _lire(self, avec_retour=False):
        try:
            v = json.loads(self.fichier.read_bytes())
            if isinstance(v, dict) and set(v) == {"retour"} and isinstance(v["retour"], str) and v["retour"]:
                return v if avec_retour else {}
            if isinstance(v, dict) and (
                not v or (v.get("type") in {"visite", "menage"} and v.get("cle") and "depuis" in v)
            ):
                return v
        except FileNotFoundError:
            return {}
        except (ValueError, OSError):
            pass
        raise ToolError("Réservation illisible. Vérifier le robot avant de rendre la main.")

    def _poser(self, valeur):
        with tempfile.NamedTemporaryFile(dir=self.fichier.parent, delete=False) as f:
            f.write(json.dumps(valeur).encode())
        os.replace(f.name, self.fichier)

    def observer(self, v, *, camera_exterieure=False):
        info = self._lire()
        cause = None
        tache = v.get("task")
        if info.get("type") == "visite":
            # L'application peut conduire en laissant 4.7 (tâche) à « completed ».
            manuel = "remote_control" in (v.get("state"), v.get("status"), tache)
            if manuel or camera_exterieure or tache not in {"completed", "cruising_point"}:
                cause = "Reprise manuelle ou autre tâche. Visite annulée côté agents."
                self._poser({})
                info = {}
            elif (tache == "cruising_point" or v.get("charging") == "not_charging") and not info.get("sorti"):
                info["sorti"] = True
                self._poser(info)
        elif info.get("type") == "menage" and tache and tache != "completed":
            # Dès que le robot déclare sa tâche, l'état physique protège le travail
            # jusqu'à sa fin. Même traitement pour un départ depuis l'application.
            self._poser({})
            info = {}
        return {
            "reservation": info.get("type"),
            "depuis": info.get("depuis"),
            "disponible": not camera_exterieure and not info and libre(v),
            "interruption": cause,
        }

    def autoriser(self, v, cle=None, *, trajet=False):
        actuel = self.observer(v)
        if actuel["reservation"]:
            info = self._lire()
            if info["type"] != "visite" or not cle or info["cle"] != cle:
                raise ToolError(
                    "Robot réservé par un autre appel. Voir get_coordination. Aucun ordre envoyé."
                )
            if trajet and v.get("task") == "cruising_point" and v.get("error") in {"no_error", "remove_mop"}:
                return
        elif cle:
            raise ToolError("Visite expirée ou reprise en main détectée. Aucun ordre envoyé.")
        if not libre(v):
            raise ToolError("Robot occupé, en erreur ou incertain. Tâche en cours préservée.")

    def reserver(self, v, type_action, cle):
        self.autoriser(v)
        self._poser(
            {
                "cle": cle,
                "type": type_action,
                "depuis": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
        )

    def retour(self, cle, confirme):
        if confirme:
            info = self._lire(avec_retour=True)
            if info.get("type") == "visite" and info.get("cle") == cle and info.get("sorti"):
                self._poser({"retour": cle})
                return True
            return bool(cle and info.get("retour") == cle)
        return False

    def liberer(self, cle=None, utilisateur=False):
        if not utilisateur and (not cle or self._lire().get("cle") != cle):
            raise ToolError("Il faut l'identifiant de cette visite ou une demande explicite de l’utilisateur.")
        self._poser({})


def reprise(k, v):
    """Télécommande, autre tâche ou ouverture d'appel vue pendant un trajet."""
    return (
        (k, v) in (("2.1", 23), ("4.1", 13))
        or (k == "4.7" and v not in (0, 22))
        or (
            k in {"10001.1", "10001.2"}
            and isinstance(v, dict)
            and "start" in (v.get("operType"), v.get("operation"))
        )
    )


def filtrer(m):
    """Données numériques utiles et marqueurs de flux. Aucun contenu de média ou identifiant."""
    if (
        not isinstance(m, dict)
        or m.get("method") != "properties_changed"
        or not isinstance(m.get("params"), list)
    ):
        return
    for e in m["params"]:
        if not isinstance(e, dict):
            continue
        k = f"{e.get('siid')}.{e.get('piid')}"
        v = e.get("value")
        if k in {"6.1", "6.3"}:
            yield k, "trame"
        elif k in {"10001.1", "10001.2"}:
            if isinstance(v, str):
                try:
                    v = json.loads(v)
                except ValueError:
                    continue
            if isinstance(v, dict):
                champs = {
                    i: j
                    for i, j in v.items()
                    if (i in {"status", "result", "need_record_sound"} and type(j) in (int, bool))
                    or (
                        i in {"operType", "operation"}
                        and isinstance(j, str)
                        and j in {"monitor", "intercom", "start", "end"}
                    )
                }
                if champs:
                    yield k, champs
        elif k in {
            "2.1",
            "2.2",
            "3.1",
            "3.2",
            "4.1",
            "4.2",
            "4.3",
            "4.7",
            "4.20",
            "4.58",
            "6.14",
            "27.6",
            "27.8",
            "28.3",
            "28.4",
            "28.58",
            "10001.9",
            "10001.10",
        } and type(v) in (bool, int, float):
            yield k, v
