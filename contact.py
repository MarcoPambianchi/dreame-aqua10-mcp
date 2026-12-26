"""Adaptateur de présence locale. Aucun déplacement depuis ce module."""

import json
import math
import os
import subprocess
import time

from dreame_cli.mcp_server import ToolError

import configuration
import terrain


def nombre(v):
    return type(v) in (int, float) and math.isfinite(v)


def proposer(etat, mouvements, personne, validite):
    if (not isinstance(etat, dict) or not isinstance(etat.get("presents"), list)
            or not all(isinstance(x, str) and x for x in etat["presents"])
            or not isinstance(etat.get("residents"), dict)
            or not isinstance(etat.get("invites", []), list)
            or type(etat.get("guest_count", 0)) is not int
            or not nombre(validite) or validite < 0):
        raise ToolError("Registre de présence incohérent. Aucun déplacement.")
    destinations = configuration.maison().destinations
    noms = [n for n in etat["residents"] if terrain.normal(n) == terrain.normal(personne)]
    if len(noms) != 1:
        raise ToolError("Résident inconnu ou ambigu. Indiquer la pièce à la place.")
    nom = noms[0]
    r = etat["residents"][nom]
    piece = r.get("piece")
    zone = r.get("zone")
    base = {"resident": nom, "depart_possible": False, "source": r.get("source"), "niveau": r.get("niveau")}
    if etat.get("source_presence") != "registre" or r.get("present") is not True or nom not in etat["presents"]:
        return {**base, "raison": "Présence à la maison non confirmée."}
    if r.get("niveau") != "haute" or piece not in destinations:
        return {**base, "raison": "Aucune pièce accessible établie avec une confiance haute."}
    destination = destinations[piece]
    seul = len(etat["presents"]) == 1 and not etat.get("invites") and not etat.get("guest_count")
    if destination.camera:
        if zone:
            if zone not in destination.zones:
                return {**base, "raison": "Zone de la caméra ambiguë ou hors carte."}
            destination = destinations[destination.zones[zone]]
        scene = etat.get("sejour", {})
        if not isinstance(scene, dict) or not isinstance(scene.get("directs", {}), dict):
            return {**base, "raison": "Attribution caméra invalide."}
        if nom not in scene.get("directs", {}) and not (
            type(scene.get("nb_personnes")) is int and
            r.get("source") == "deduction_seul" and scene.get("nb_personnes") == 1 and seul
        ):
            return {**base, "raison": "La caméra ne confirme pas une présence récente attribuable."}
    else:
        age = (mouvements.get(piece) or {}).get("age_s")
        if not nombre(age) or not 0 <= age <= validite or not seul:
            return {**base, "raison": "Mouvement trop ancien ou attribution incertaine entre plusieurs occupants."}
        base["mouvement_age_s"] = age
    return {
        **base,
        "depart_possible": True,
        "carte": destination.carte,
        "piece": destination.piece,
        "zone": zone,
        "sortie_fixe": destination.enceinte,
        "raison": "Pièce déduite. Vérifier l’étage actif et confirmer le contact de vive voix à l’arrivée.",
    }


def estimer(personne):
    adaptateur = os.environ.get("DREAME_PRESENCE", "")
    if not os.path.isabs(adaptateur):
        raise ToolError("Définir DREAME_PRESENCE et les destinations locales, ou indiquer la pièce.")
    try:
        rep = subprocess.run(
            [adaptateur], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=15
        )
        mesures = json.loads(rep.stdout)
        now = time.time()
        if not nombre(mesures["lecture_s"]) or not nombre(mesures["validite_s"]):
            raise ValueError
        age = now - mesures["lecture_s"]
        validite = mesures["validite_s"]
        if not 0 <= age <= validite:
            raise ValueError
        r = proposer(mesures["etat"], mesures["mouvements"], personne, validite - age)
        return {**r, "lecture_s": int(now)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, subprocess.SubprocessError):
        raise ToolError("Lecture de présence indisponible ou trop ancienne. Aucun déplacement.") from None


def confirmer(personne, carte, piece):
    r = estimer(personne)
    if not r["depart_possible"] or (r["carte"], r["piece"]) != (carte, piece):
        raise ToolError("La présence a changé ou la destination est incertaine. Aucun déplacement.")
    return r
