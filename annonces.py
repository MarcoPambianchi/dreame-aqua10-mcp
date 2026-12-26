"""Volume temporaire d'une seule visite. Les signaux de confidentialité restent gérés par Dreame."""

import fcntl
import json
import os
import tempfile
from contextlib import contextmanager

from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

VOLUME = PropKey(7, 1)


def lire(d):
    v = d.get_props([VOLUME]).get("7.1")
    if type(v) != int or not 0 <= v <= 100:
        raise ToolError("Volume initial inconnu.")
    return v


def poser(d, n):
    rep = d.set_props({VOLUME: n})
    if not (
        isinstance(rep, list)
        and len(rep) == 1
        and isinstance(rep[0], dict)
        and type(rep[0].get("code")) is int
        and rep[0]["code"] == 0
        and lire(d) == n
    ):
        raise ToolError("Volume non confirmé, relire le réglage avant toute suite.")


def garder(base, donnees):
    with tempfile.NamedTemporaryFile(dir=base, delete=False) as f:
        f.write(json.dumps(donnees).encode())
    os.replace(f.name, base / "volume-visite.json")


def en_attente(base):
    try:
        v = json.loads((base / "volume-visite.json").read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ToolError("Sauvegarde du volume illisible.") from None
    if v == {}:
        return None
    if not isinstance(v, dict) or type(v.get("avant")) != int or not 1 <= v["avant"] <= 100:
        raise ToolError("Valeur de secours invalide.")
    return v["avant"]


@contextmanager
def exclusif(base):
    with (base / "volume-visite.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ToolError("Un trajet discret est déjà en cours.") from None
        yield


def retablir(d, base):
    avant = en_attente(base)
    if avant is None:
        return "aucune modification"
    actuel = lire(d)
    if actuel == 0:
        poser(d, avant)
    garder(base, {})
    return "rétabli et relu" if actuel == 0 else "réglage extérieur conservé"


@contextmanager
def discret(base, robot, rapport):
    """L’appelant vérifie la disponibilité sous session.lock AVANT d'appeler baisser."""
    with exclusif(base):
        if en_attente(base) is not None:
            raise ToolError(
                "Un ancien trajet a été interrompu. Vérifier le volume avec trajet_discret action=restaurer."
            )

        def baisser(d):
            initial = lire(d)
            rapport["volume_avant"] = initial
            if initial:
                garder(base, {"avant": initial})
                poser(d, 0)

        termine = False
        try:
            yield baisser
            termine = True
        finally:
            if rapport.get("volume_avant"):
                # Le verrou de session est libéré pendant le déplacement. Toujours
                # relire la valeur pour ne pas écraser une intervention de l’utilisateur.
                try:
                    with robot() as d:
                        rapport["volume_fin"] = retablir(d, base)
                except Exception:
                    rapport["volume_fin"] = (
                        "Rétablissement non confirmé. Utiliser trajet_discret action=restaurer."
                    )
                    if not termine:
                        raise ToolError(
                            "Trajet interrompu. Vérifier le robot avant toute suite. " + rapport["volume_fin"]
                        ) from None
            elif rapport.get("volume_avant") == 0:
                rapport["volume_fin"] = "déjà à zéro"
