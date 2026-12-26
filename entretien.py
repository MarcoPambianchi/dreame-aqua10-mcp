"""Compteurs d’entretien du R9547A et remise à zéro d’un seul compteur."""

import hashlib
import json
from pathlib import Path
from typing import NamedTuple

from dreame.types import ACTION_AVAILABILITY, DreameVacuumActionMapping, DreameVacuumPropertyMapping
from dreame.types import DreameVacuumAction as A
from dreame.types import DreameVacuumProperty as P
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

MODELE = "dreame.vacuum.r9547a"


class Compteur(NamedTuple):
    libelle: str
    pourcentage: P
    action: A
    service: int
    indice_pct: int
    nettoyage: bool = False

    @property
    def heures(self):
        return P[self.pourcentage.name.removesuffix("_LEFT") + "_TIME_LEFT"]


# Paires observées sur le robot, unités de sensor.py, interventions de
# coordinator.py et actions de vacuum.py. Le séchage du sac est une minuterie.
COMPTEURS = {
    "brosse_principale": Compteur("Brosse principale", P.MAIN_BRUSH_LEFT, A.RESET_MAIN_BRUSH, 9, 2),
    "brosse_laterale": Compteur("Brosse latérale", P.SIDE_BRUSH_LEFT, A.RESET_SIDE_BRUSH, 10, 2),
    "filtre": Compteur("Filtre à poussière", P.FILTER_LEFT, A.RESET_FILTER, 11, 1),
    "rouleau_lavant": Compteur("Rouleau lavant", P.MOP_PAD_LEFT, A.RESET_MOP_PAD, 18, 1),
    "capteurs": Compteur("Capteurs", P.SENSOR_DIRTY_LEFT, A.RESET_SENSOR, 16, 1, True),
    "reservoir_eau_sale": Compteur(
        "Réservoir d’eau sale du robot", P.ONBOARD_DIRTY_WATER_TANK_LEFT,
        A.RESET_ONBOARD_DIRTY_WATER_TANK, 26, 2, True,
    ),
    "roues": Compteur("Roues", P.WHEEL_DIRTY_LEFT, A.RESET_WHEEL, 30, 2, True),
    "filtre_sortie_eau": Compteur(
        "Filtre de sortie d’eau", P.WATER_OUTLET_FILTER_DIRTY_LEFT, A.RESET_WATER_OUTLET_FILTER, 35, 2, True,
    ),
    "rouleau_auxiliaire": Compteur(
        "Rouleau auxiliaire de peluchage", P.FLUFFING_ROLLER_DIRTY_LEFT, A.RESET_FLUFFING_ROLLER, 32, 1, True,
    ),
}


def _mesure(c, pct, heures):
    if type(pct) is not int or not 0 <= pct <= 100:
        pct = None
    if type(heures) is not int or heures < 0:
        heures = None
    valeurs = {"restant_pct": pct, "heures_restantes": heures}
    if not c.nettoyage and pct is not None:
        valeurs["usure_pct"] = 100 - pct
    return valeurs


def _disponible(hd, c):
    # Les propriétés 1 et 2 sont inversées selon le service. Une mise à jour
    # du pilote doit aussi conserver la correspondance de l’action nommée.
    if (
        DreameVacuumPropertyMapping.get(c.pourcentage) != {"siid": c.service, "piid": c.indice_pct}
        or DreameVacuumPropertyMapping.get(c.heures) != {"siid": c.service, "piid": 3 - c.indice_pct}
        or DreameVacuumActionMapping.get(c.action) != {"siid": c.service, "aiid": 1}
    ):
        return False
    try:
        return ACTION_AVAILABILITY[c.action.name](hd) is True
    except (KeyError, TypeError, AttributeError):
        return False


def lire(d, hd):
    """Inventaire à partir de la lecture headless du serveur, sans nouvel appel."""
    if d.model != MODELE or hd.info.model != MODELE:
        raise ToolError("Modèle Aqua10 R9547A non confirmé.")
    elements = {}
    for nom, c in COMPTEURS.items():
        if c.pourcentage.value not in hd.data and c.heures.value not in hd.data:
            continue
        mesure = _mesure(c, hd.data.get(c.pourcentage.value), hd.data.get(c.heures.value))
        fiche = {
            "libelle": c.libelle,
            "intervention": "nettoyage" if c.nettoyage else "remplacement",
            **mesure,
        }
        if None in mesure.values():
            fiche["motif"] = "Compteur incomplet ou illisible."
        elif mesure["restant_pct"] == 100:
            fiche["motif"] = "Compteur déjà à 100 %."
        elif not _disponible(hd, c):
            fiche["motif"] = "Le pilote ne confirme pas la remise à zéro sur cet appareil."
        fiche["reinitialisable"] = "motif" not in fiche
        elements[nom] = fiche
    return {
        "modele": MODELE,
        "elements": elements,
        "attention": "Estimations Dreame en heures d’utilisation. Un rappel de nettoyage ne mesure pas la saleté.",
    }


def _relire(d, c):
    cles = [PropKey(**DreameVacuumPropertyMapping[p]) for p in (c.pourcentage, c.heures)]
    valeurs = d.get_props(cles)
    return _mesure(c, *(valeurs.get(str(cle)) for cle in cles))


def reinitialiser(
    d, hd, element, remplace=False, version=None, appliquer=False,
    avant_envoi=None, archiver=None, envoyer=None, *, nettoye=False,
):
    """Simuler, puis confirmer le geste physique et la version avant tout envoi."""
    if type(element) is not str or element not in COMPTEURS:
        raise ToolError("Choisir un seul élément de get_entretien.")
    if any(type(v) is not bool for v in (remplace, nettoye, appliquer)):
        raise ToolError("Confirmations booléennes attendues.")
    avant = lire(d, hd)["elements"].get(element)
    if not avant or not avant["reinitialisable"]:
        raise ToolError("Compteur absent ou remise à zéro indisponible. Relire get_entretien.")
    c = COMPTEURS[element]
    condition = "nettoye" if c.nettoyage else "remplace"
    if (c.nettoyage and remplace) or (not c.nettoyage and nettoye):
        raise ToolError(f"Seule la confirmation {condition}=true correspond à cet entretien.")
    # L’identifiant de l’appareil participe à la version sans sortir dans la réponse ni l’archive.
    revision = hashlib.sha256(json.dumps(
        [d.did, MODELE, hd.info.firmware_version, element, avant, c.action.name, c.service],
        sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    resultat = {
        "element": element, "avant": avant, "version": revision,
        "confirmation_requise": condition, "simulation": not appliquer, "envoye": False, "confirme": False,
        "attention": "Remise à zéro irréversible du compteur après intervention physique. La copie est descriptive.",
    }
    if not appliquer:
        return resultat
    if not (nettoye if c.nettoyage else remplace):
        raise ToolError(f"Intervention réelle à confirmer avec {condition}=true. Aucun envoi.")
    if version != revision:
        raise ToolError("Version absente ou compteur modifié. Refaire la simulation.")
    if not all(callable(f) for f in (avant_envoi, archiver, envoyer)):
        raise ToolError("Contrôle, archive ou envoi unique indisponible.")
    if avant_envoi() is False:
        raise ToolError("Appareil indisponible. Aucun envoi.")
    archive = archiver({"element": element, "avant": avant, "version": revision, condition: True})
    if not isinstance(archive, (str, Path)) or not str(archive).strip():
        raise ToolError("Copie de l’état initial non confirmée. Aucun envoi.")
    resultat["archive"] = str(archive)
    try:
        actuel = _relire(d, c)
    except Exception:
        raise ToolError("Relecture du compteur impossible. Aucun envoi.") from None
    if not _disponible(hd, c) or any(avant[k] != v for k, v in actuel.items()):
        raise ToolError("Compteur modifié pendant la préparation. Aucun envoi.")
    route = DreameVacuumActionMapping[c.action]
    resultat["envoye"] = True
    try:
        resultat["acquitte"] = envoyer(d, route["siid"], route["aiid"]) is None
    except ToolError as erreur:
        # ordre_unique distingue le refus explicite de la perte de réponse.
        resultat["acquitte"] = False
        resultat["erreur_envoi"] = str(erreur)
    except Exception:
        resultat["acquitte"] = False
    # Le pilote simule en mémoire une durée standard, différente de l’Aqua10
    # pour le rouleau. Seule la réponse directe du robot fait foi.
    try:
        relu = resultat["relu"] = _relire(d, c)
        resultat["confirme"] = (
            relu["restant_pct"] == 100 and relu["heures_restantes"] is not None
            and relu["heures_restantes"] > avant["heures_restantes"]
        )
    except Exception:
        resultat["relu"] = None
    if not resultat["confirme"] or not resultat["acquitte"]:
        resultat["avertissement"] = "Résultat incertain. Relire get_entretien sans répéter l’ordre."
    return resultat
