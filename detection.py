"""Options de perception dont la représentation 4.22 est connue sur le R9547A.

Le pilote décode tous les bits, y compris ceux que l'appareil ne sait pas
utiliser. On filtre comme les entités de switch.py du pilote. Le masque complet
reste interne et ne sert qu'à repérer les changements et préserver les voisins.
"""

from dreame.types import PROPERTY_AVAILABILITY
from dreame.types import DreameVacuumAIProperty as IA
from dreame.types import DreameVacuumProperty as P
from dreame_cli.cloud import CloudError, PropKey
from dreame_cli.mcp_server import ToolError
from dreame_cli.settings import Setting

PROPRIETE = PropKey(4, 22)
NOTES = {
    "ai_obstacle_detection": "Reconnaissance des obstacles. D’autres réglages de détection en dépendent.",
    "ai_obstacle_picture": "Prise de photos des obstacles. Les images peuvent montrer des personnes.",
    "ai_obstacle_image_upload": "Envoi des images d’obstacles à Dreame. Changer uniquement sur demande explicite concernant cet envoi.",
    "ai_fluid_detection": "Détection des liquides. L’évitement se règle séparément avec stain_avoidance.",
    "ai_furniture_detection": "Détection des meubles.",
    "ai_pet_detection": "Détection des animaux.",
    "pet_picture": "Photos des animaux. La détection des animaux doit être active.",
    "pet_focused_detection": "Détection ciblée des animaux. La détection des animaux doit être active.",
    "fuzzy_obstacle_detection": "Détection des obstacles mal distingués.",
    "large_particles_boost": "Renforcement de l’aspiration en cas de grosses particules.",
}


def _present(c, nom):
    if nom == "pet_focused_detection":
        return c.pet_furniture
    if nom == "ai_fluid_detection":
        return c.fluid_detection and c.stain_recognition is False
    if nom == "large_particles_boost":
        # En présence d’une lumière active, le setter du pilote peut modifier un autre bit.
        return c.large_particles_boost and c.active_light_enhanced_detection is False
    return True


def lister(hd):
    """Aucun accès au transport. Écarter les autres protocoles et les décodages incohérents."""
    if getattr(getattr(hd, "info", None), "model", None) != "dreame.vacuum.r9547a":
        return []
    c = hd.capability
    if not getattr(c, "ai_detection", False):
        return []
    masque = hd.data.get(P.AI_OBSTACLE_DETECTION.value)
    valeurs = hd.ai_data
    if type(masque) is not int or masque < 0 or not isinstance(valeurs, dict):
        return []
    if any(
        valeurs.get(bit.name) is not bool(masque & bit.value)
        for bit in IA
        if bit.name in valeurs
    ):
        return []
    options = []
    for nom in NOTES:
        bit = IA[nom.upper()]
        if bit.name not in valeurs or not _present(c, nom):
            continue
        disponible = PROPERTY_AVAILABILITY.get(bit.name)
        permis = disponible is None or bool(disponible(hd))
        options.append(
            Setting(
                nom,
                "switch",
                "on" if valeurs[bit.name] else "off",
                masque,
                ["off", "on"],
                f"4.22:{bit.name}",
                permis,
                None
                if permis
                else "Détection requise inactive. Voir les options d’obstacles et d’animaux.",
            )
        )
    return options


def valeur(hd, v, texte):
    if texte not in ("on", "off") or not v.writable or v not in lister(hd):
        raise ToolError(
            "Option de détection indisponible ou choix invalide. Utiliser on ou off."
        )
    bit = IA[v.name.upper()].value
    return v.raw | bit if texte == "on" else v.raw & ~bit


def ecrire(d, v, brut):
    def lire():
        rep = d.get_props([PROPRIETE])
        retour = rep.get(str(PROPRIETE)) if isinstance(rep, dict) else None
        return retour if type(retour) is int else None

    if (
        v.name not in NOTES
        or (v.raw ^ brut) != IA[v.name.upper()].value
        or lire() != v.raw
    ):
        raise ToolError("Options de détection modifiées ou indisponibles. Aucun envoi.")
    try:
        reponse = d.set_props({PROPRIETE: brut})
    except (CloudError, OSError, ValueError, TypeError, KeyError):
        # Un accusé perdu ne signifie pas que l'appareil n'a pas reçu l'ordre.
        reponse = None
    code = (
        reponse[0].get("code")
        if isinstance(reponse, list)
        and len(reponse) == 1
        and isinstance(reponse[0], dict)
        else None
    )
    try:
        confirme = lire() == brut
    except (CloudError, OSError, ValueError, TypeError, KeyError):
        confirme = False
    if not confirme or (type(code) is int and code != 0):
        raise ToolError(
            "Réglage de détection non confirmé. Relire get_reglages avant toute décision."
        )
    return "on" if brut & IA[v.name.upper()].value else "off"
