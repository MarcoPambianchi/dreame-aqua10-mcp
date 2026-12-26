"""Réglages de l’Aqua10 r9547a qui nécessitent une validation propre au modèle."""

import json
from dataclasses import replace

from dreame.device import DreameVacuumDevice
from dreame.types import PROPERTY_AVAILABILITY
from dreame.types import DreameVacuumAutoSwitchProperty as Automatique
from dreame.types import DreameVacuumProperty as P
from dreame.types import DreameVacuumSelfCleanFrequency as Frequence
from dreame_cli import settings
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

import detection

# Correspondances du pilote installé, vérifiées sur le r9547a. Une source qui
# change, une propriété absente ou une nouvelle représentation restent en lecture.
SOURCES = {
    "auto_recleaning": ("select", "4.50:SmartAutoMop"),
    "auto_rewashing": ("select", "4.50:SmartAutoWash"),
    "mop_pad_swing": ("select", "4.50:MopScalable"),
    "wider_corner_coverage": ("select", "4.50:MeticulousTwist"),
    "mop_pressure": ("select", "28.86"),
    "self_clean_frequency": ("select", "4.50:BackWashType"),
    "battery_charge_level": ("select", "28.47"),
    "volume": ("number", "7.1"),
    "drying_time": ("select", "4.40"),
    "washing_mode": ("select", "4.46"),
    "carpet_cleaning": ("select", "4.36"),
    "suction_level": ("select", "4.4"),
    "cleaning_mode": ("select", "4.23"),
    "self_clean_area": ("number", "via set_self_clean_value"),
    "self_clean_time": ("number", "via set_self_clean_value"),
    "wetness_level": ("number", "28.1"),
    "obstacle_crossing": ("select", "28.38"),
    "stain_avoidance": ("switch", "4.50:StainIdentify"),
}
FRANCHISSEMENT = {"hurdle": 0, "synchronized": 1, "intelligent": 2}
EVITEMENT = {"off": 1, "on": 2}
SECONDES_PASSES = {"auto_recleaning", "auto_rewashing"}
SIGNES = {
    **{
        nom: {"off": 0, "in_deep_mode": 1, "in_all_modes": 2} for nom in SECONDES_PASSES
    },
    "mop_pad_swing": {"off": 0, "auto": 1, "daily": 2, "weekly": 7},
    "wider_corner_coverage": {"off": 0, "low_frequency": 7, "high_frequency": 1},
}
INTERVALLES = {
    "self_clean_area": Frequence.BY_AREA,
    "self_clean_time": Frequence.BY_TIME,
}
CHARGES = {"80%": 80, "90%": 90, "100%": 100}
# _update_cleaning_mode inverse 0 et 2 sur cette base à rouleau relevable.
MODES = {
    "sweeping": 2,
    "mopping": 1,
    "sweeping_and_mopping": 0,
    "mopping_after_sweeping": 3,
}


def _groupe(hd):
    """La propriété 4.23 contient le mode, l’intervalle et le niveau d’eau."""
    brut = hd.data.get(P.CLEANING_MODE.value)
    if not (
        hd.capability.self_wash_base
        and hd.capability.mop_pad_lifting
        and type(brut) is int
    ):
        return None
    champs = DreameVacuumDevice.split_group_value(brut, True)
    if (
        not 0 <= champs[2] <= 3
        or champs[1] != hd.status.self_clean_value
        or DreameVacuumDevice.combine_group_value(champs) != brut
    ):
        return None
    return champs


def _frequences(hd, v):
    """Ne changer BackWashType que si set_self_clean_frequency laisserait 4.23 intact."""
    s, c = hd.status, hd.capability
    champs = _groupe(hd)
    if not (
        champs
        and v.writable
        and c.auto_switch_settings
        and c.self_clean_frequency
        and hd.auto_switch_data["SELF_CLEAN_FREQUENCY"] == v.raw
        and s.self_clean_frequency == v.raw
        and v.raw != Frequence.UNKNOWN
        and v.value in (v.options or [])
        and s.self_clean_frequency_list.get(v.value) == v.raw
        and v.value == Frequence(v.raw).name.lower()
    ):
        return None
    intervalle = champs[1]
    if (v.raw == Frequence.BY_ROOM and intervalle) or (
        v.raw in INTERVALLES.values() and not intervalle
    ):
        return None
    possibles = {v.value}
    if c.intelligent_self_clean_frequency:
        possibles.add("intelligent")
    if not intervalle and not (s.current_map and not s.has_saved_map):
        possibles.add("by_room")
    for nom, unite in INTERVALLES.items():
        # Valeur restaurée par le pilote lors d'un changement d'unité.
        cible = getattr(s, "previous_" + nom, None) or getattr(
            s, nom + "_default", None
        )
        if (
            type(cible) is int
            and cible == intervalle
            and cible > 0
            and getattr(s, nom + "_min") <= cible <= getattr(s, nom + "_max")
            and (unite != Frequence.BY_TIME or cible % 5 == 0)
        ):
            possibles.add(unite.name.lower())
    choix = [
        k
        for k in v.options
        if k in possibles and s.self_clean_frequency_list.get(k) == Frequence[k.upper()]
    ]
    if not any(k != v.value for k in choix):
        raise ToolError(
            "Changer la fréquence exige aussi de changer l’intervalle de lavage. "
            "Régler les deux ensemble dans Dreamehome."
        )
    return replace(v, options=choix)


def _autoriser(hd, v):
    """Reprendre aussi les conditions available_fn, distinctes de exists_fn."""
    nom, s, c = v.name, hd.status, hd.capability
    if (v.kind, v.source) != SOURCES[nom] or type(v.raw) is not int:
        return None
    if v.read_only_reason:
        if nom == "stain_avoidance":
            # switch.py de Tasshack code l’évitement par 1 et 2.
            if v.read_only_reason not in (
                "Tasshack reads raw 1 as False — inverted/encoded, so on/off can't be written as 1/0",
                "structured value 2, not a plain on/off",
            ):
                return None
        elif nom in INTERVALLES:
            if (
                v.read_only_reason
                != "ambiguous: ['self_clean_area', 'self_clean_time'] share via set_self_clean_value"
            ):
                return None
        elif nom in SIGNES and v.raw < 0:
            if (
                v.read_only_reason
                != f"raw value {v.raw!r} is encoded (not one of the option values)"
            ):
                return None
        elif not v.read_only_reason.startswith(
            (
                "Tasshack's setter has extra logic",
                "Tasshack's setter has model-specific logic",
            )
        ):
            return None
    if nom == "battery_charge_level":
        if v.writable and v.raw in CHARGES.values():
            return replace(v, options=list(CHARGES), value=f"{v.raw}%")
        return None
    if nom == "volume":
        # set_volume joue également un son d’essai. Comme annonces.poser, on
        # conserve uniquement le changement de volume, confirmé en relecture.
        return replace(v, range=(0, 100), unit="%") if 0 <= v.raw <= 100 else None
    if nom == "obstacle_crossing":
        # set_obstacle_crossing peut aussi allumer les pieds d’un autre modèle.
        if (
            c.obstacle_crossing
            and c.intelligent_obstacle_crossing
            and c.clearance_leg_obstacle_crossing is False
            and v.raw == hd.data[P.OBSTACLE_CROSSING.value] == s.obstacle_crossing
            and v.raw == FRANCHISSEMENT.get(v.value)
            and s.obstacle_crossing_list == FRANCHISSEMENT
            and set(v.options or []) == FRANCHISSEMENT.keys()
        ):
            return v
        return None
    if nom == "stain_avoidance":
        if (
            c.fluid_detection
            and c.stain_recognition is False
            and c.auto_switch_settings
            and PROPERTY_AVAILABILITY["STAIN_AVOIDANCE"](hd)
            and v.raw
            == hd.auto_switch_data["STAIN_AVOIDANCE"]
            == EVITEMENT.get(v.value)
            and s.stain_avoidance is (v.raw == 2)
        ):
            return replace(v, options=list(EVITEMENT))
        return None

    cle = (
        nom
        if nom in INTERVALLES or nom in {"washing_mode", "wetness_level"}
        else nom.upper()
    )
    if not PROPERTY_AVAILABILITY[cle](hd):
        if nom in {
            "mop_pressure",
            "wetness_level",
            "suction_level",
            "cleaning_mode",
        } and (s.customized_cleaning and not (s.zone_cleaning or s.spot_cleaning)):
            raise ToolError(
                "Le mode personnalisé utilise les réglages de chaque pièce."
            )
        if nom in {"mop_pad_swing", "wider_corner_coverage"}:
            raise ToolError(
                "Attendre la fin de la tâche, de la cartographie ou du lavage du rouleau."
            )
        if nom == "self_clean_frequency":
            raise ToolError(
                "Le lavage automatique doit être actif, hors tâche, cartographie et CleanGenius."
            )
        raise ToolError("Le pilote Dreame interdit ce réglage dans le mode actuel.")
    if nom == "self_clean_frequency":
        return _frequences(hd, v)
    if nom in SIGNES:
        choix = getattr(
            s, "second_cleaning_list" if nom in SECONDES_PASSES else nom + "_list"
        )
        if not (
            (v.writable or (v.raw < 0 and v.read_only_reason))
            and c.auto_switch_settings
            and getattr(c, nom)
            and (nom != "wider_corner_coverage" or c.wider_corner_coverage_frequency)
            and hd.auto_switch_data[nom.upper()] == v.raw
            and choix == SIGNES[nom]
            and abs(v.raw) in choix.values()
        ):
            return None
        valeur = next(k for k, code in choix.items() if code == max(0, v.raw))
        return replace(v, value=valeur, options=list(choix))
    if nom == "mop_pressure" and not (
        c.mop_pressure
        and v.writable
        and v.raw == hd.data[P.MOP_PRESSURE.value]
        and s.mop_pressure_list == {"light": 0, "normal": 2}
    ):
        return None
    if nom == "wetness_level":
        # Le réglage global vaut pour les parquets aussi. Le palier haut de
        # ce modèle (27 à 32) reste réservé aux pièces carrelées vérifiées.
        if (
            c.wetness
            and c.wetness_level
            and not c.onboard_wetness_level
            and not c.mop_clean_frequency
            and 1 <= v.raw <= 32
            and v.raw == hd.data.get(P.WETNESS_LEVEL.value) == s.wetness_level
        ):
            return replace(v, range=(1, 26))
        return None
    if nom in INTERVALLES:
        champs = _groupe(hd)
        if (
            champs
            and s.self_clean_frequency == INTERVALLES[nom]
            and v.value == v.raw == champs[1]
            and v.range
            and 0 < v.range[0] <= v.raw <= v.range[1] <= 255
        ):
            return v
        return None

    # Ne pas reproduire une seconde écriture implicite (arrêt du séchage
    # silencieux, du lavage intelligent, de la détection de tapis ou du Max).
    if nom == "drying_time" and s.silent_drying:
        return None
    if nom == "washing_mode" and (s.smart_mop_washing or s.ultra_clean_mode):
        return None
    if nom == "suction_level" and s.max_suction_power:
        return None
    if nom == "carpet_cleaning" and not s.carpet_recognition:
        return None
    if nom == "cleaning_mode":
        champs = _groupe(hd)
        if (
            not champs
            or v.raw != hd.data[P.CLEANING_MODE.value]
            or s.draining
            or MODES.get(s.cleaning_mode.name.lower()) != champs[0]
        ):
            return None
        v = replace(v, value=s.cleaning_mode.name.lower())
        admis = {"sweeping"}
        if s.water_tank_or_mop_installed:
            admis.update(("mopping", "sweeping_and_mopping"))
            if c.mopping_after_sweeping and not s.started:
                admis.add("mopping_after_sweeping")
    else:
        admis = {
            "drying_time": {"4h", "5h", "6h"},
            "washing_mode": {"light", "standard", "deep"},
            "suction_level": {"quiet", "standard", "strong", "turbo"},
            "carpet_cleaning": {"avoidance", "adaptation", "cross"},
            "mop_pressure": {"light", "normal"},
        }[nom]
    choix = getattr(s, nom + "_list")
    options = [k for k in v.options or [] if k in admis and k in choix]
    if v.value in options and (nom == "cleaning_mode" or choix[v.value] == v.raw):
        return replace(v, options=options)
    return None


def _valider(hd, v):
    """Ne jamais transmettre au client le diagnostic brut de dreame-cli."""
    motif = "Source, valeur ou dépendance du réglage non confirmée par le pilote."
    try:
        if v.available is not True:
            raise ToolError("Réglage non disponible sur cette configuration du robot.")
        enrichi = _autoriser(hd, v)
        if enrichi:
            return replace(enrichi, writable=True, read_only_reason=None)
    except ToolError as exc:
        motif = str(exc)
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return replace(v, writable=False, read_only_reason=motif)


CONDITIONS = {
    "mopping_with_detergent": "Vérifier la disponibilité du détergent et attendre la fin du lavage du rouleau.",
    "cleangenius_mode": "Le choix du mode CleanGenius dépend de son activation et de la tâche en cours.",
    "cleaning_route": "Pour le trajet personnalisé, consulter le profil de la pièce avec get_pieces profils=true.",
    "floor_direction_cleaning": "Vérifier la carte active, le sens du parquet et la fin des tâches.",
    "max_suction_power": "Vérifier le mode d’aspiration. En mode personnalisé, modifier le profil de la pièce.",
    "silent_drying": "Attendre la fin du séchage avant de modifier le séchage silencieux.",
    "voice_assistant_language": "La langue dépend de l’activation de l’assistant vocal du robot.",
}
INDISPONIBLE = "Option indisponible dans l’état actuel du robot."
PLAGE_DND = "Option liée à Ne pas déranger. Consulter get_plages."


def motif(v):
    """Les diagnostics natifs du pilote peuvent contenir des données brutes."""
    raison = getattr(v, "read_only_reason", None)
    if v.name in SOURCES or v.name in detection.NOTES:
        return raison
    if raison in (INDISPONIBLE, PLAGE_DND) or raison in CONDITIONS.values():
        return raison
    return {
        "dnd": "Utiliser get_plages et modifier_plage.",
        "off_peak_charging": "Utiliser get_plages et modifier_plage.",
        "camera_light_brightness": "Éclairage via luminosite pendant la prise de vue.",
    }.get(v.name)


def _generique(hd, v, pieces):
    """Le CLI vérifie l’existence. Tasshack entity.py vérifie aussi la disponibilité."""
    if not v.writable or v.available is not True:
        return v
    # types.py v2.0.5 utilise directement la propriété pour le détergent.
    cle = {
        "auto_empty_mode": "AUTO_DUST_COLLECTING",
        "mopping_with_detergent": P.MOPPING_WITH_DETERGENT,
    }.get(v.name, v.name.upper())
    condition = PROPERTY_AVAILABILITY.get(cle)
    if not condition:
        return v
    try:
        if condition(hd):
            return v
        # En lecture ponctuelle, le pilote n’a pas de gestionnaire de carte.
        # Reprendre le même test de sens des lames dans les pièces du plan actif.
        if (
            v.name == "floor_direction_cleaning"
            and hd.capability.floor_direction_cleaning
            and not hd.status.started
            and not hd.status.has_temporary_map
            and not hd.status.fast_mapping
            and any(
                not p.hidden and p.floor_material == 1 and p.floor_direction in (0, 90)
                for p in pieces or ()
            )
        ):
            return v
    except (AttributeError, KeyError, TypeError, ValueError):
        return replace(v, writable=False, read_only_reason=INDISPONIBLE)
    raison = (
        PLAGE_DND if v.name.startswith("dnd_") else CONDITIONS.get(v.name, INDISPONIBLE)
    )
    return replace(v, writable=False, read_only_reason=raison)


def completer(hd, opts, pieces=None):
    """Retourne des copies des seules entrées enrichies. Aucun accès au robot."""
    if getattr(getattr(hd, "info", None), "model", None) != "dreame.vacuum.r9547a":
        return opts
    # number.py utilise une clé calculée, ignorée par la découverte AST du CLI.
    # status.wetness_level peut valoir 16 par défaut. Exiger la vraie mesure.
    brut = hd.data.get(P.WETNESS_LEVEL.value)
    if (
        type(brut) is int
        and hd.capability.wetness_level
        and not hd.capability.onboard_wetness_level
        and not any(v.name == "wetness_level" for v in opts)
    ):
        opts = [
            *opts,
            settings.Setting(
                "wetness_level", "number", brut, brut, None, "28.1", False
            ),
        ]
    noms = {v.name for v in opts}
    return [
        _valider(hd, v) if v.name in SOURCES else _generique(hd, v, pieces)
        for v in opts
    ] + [v for v in detection.lister(hd) if v.name not in noms]


def valeur(hd, v, texte, pieces=None):
    """Valide l’entrée de regler, sans accepter de code interne comme option."""
    if v.name in detection.NOTES:
        return detection.valeur(hd, v, texte)
    if v.name not in SOURCES:
        v = _generique(hd, v, pieces)
    if (
        v.available is not True
        or not v.writable
        or not (v.options or v.kind == "switch" or v.range)
    ):
        raise ToolError("Réglage non modifiable actuellement.")
    if v.name in SOURCES:
        # Une entrée du catalogue générique peut être marquée modifiable à tort.
        # Réévaluer les conditions, même en appel direct à ecrire().
        v = _valider(hd, v)
        if not v.writable:
            raise ToolError(v.read_only_reason)
        if (
            getattr(getattr(hd, "info", None), "model", None) != "dreame.vacuum.r9547a"
            or (v.kind, v.source) != SOURCES[v.name]
            or (v.kind == "select" and texte not in (v.options or []))
        ):
            raise ToolError("Choix non disponible. Consulter get_reglages.")
        if v.name in SIGNES:
            # Tasshack conserve la dernière intensité désactivée avec son signe.
            return -abs(v.raw) if texte == "off" else SIGNES[v.name][texte]
        if v.name == "stain_avoidance":
            if texte not in EVITEMENT:
                raise ToolError("Évitement des taches, choisir on ou off.")
            return EVITEMENT[texte]
        if v.name == "obstacle_crossing":
            return FRANCHISSEMENT[texte]
        if v.name == "battery_charge_level":
            return CHARGES[texte]
        if v.name == "cleaning_mode":
            champs = _groupe(hd)
            if not champs:
                raise ToolError("Mode de nettoyage composite inconnu.")
            champs[0] = MODES[texte]
            return DreameVacuumDevice.combine_group_value(champs)
    try:
        brut = settings.raw_value(hd, v, texte)
    except ValueError:
        raise ToolError("Valeur non reconnue. Consulter get_reglages.") from None
    if v.range and not v.range[0] <= brut <= v.range[1]:
        raise ToolError("Valeur hors plage.")
    if v.name == "self_clean_time" and brut % 5:
        raise ToolError("Intervalle attendu par pas de cinq minutes.")
    return brut


def _automatique_lu(reponse, cle):
    """Refuser un réglage absent, dupliqué ou d'un type différent."""
    try:
        donnees = json.loads(reponse.get("4.50"))
        valeurs = [item.get("v") for item in donnees if item.get("k") == cle]
    except (ValueError, TypeError, AttributeError):
        return None
    return valeurs[0] if len(valeurs) == 1 and type(valeurs[0]) is int else None


def _verifier_groupe(d, hd, v, apres=None):
    # L’application peut avoir changé un autre champ depuis le début de
    # la commande. La valeur 20 peut aussi passer des m² aux minutes.
    cles = [PropKey(4, 23)]
    avec_unite = v.name in INTERVALLES or v.name == "self_clean_frequency"
    if avec_unite:
        cles.append(PropKey(4, 50))
    reponse = d.get_props(cles)
    actuel = reponse.get("4.23")
    cible = hd.data.get(P.CLEANING_MODE.value)
    unite_voulue = INTERVALLES.get(v.name, v.raw)
    if apres is not None:
        if v.name in INTERVALLES:
            cible = apres
        else:
            unite_voulue = apres
    groupe_intact = type(actuel) is int and actuel == cible
    unite = (
        _automatique_lu(reponse, Automatique.SELF_CLEAN_FREQUENCY.value)
        if avec_unite
        else None
    )
    if apres is not None:
        if not groupe_intact or unite != unite_voulue:
            raise ToolError(
                "Fréquence ou intervalle non confirmé. Relire get_reglages."
            )
        return
    if not groupe_intact:
        raise ToolError("Mode ou intervalle modifié dans Dreamehome. Aucun envoi.")
    if avec_unite and unite != unite_voulue:
        raise ToolError("Unité de lavage modifiée ou inconnue. Aucun envoi.")


def _entier_relu(relu):
    # Le pilote compare par égalité. En Python, False == 0 et True == 1.
    if type(relu) is not int:
        raise settings.SettingWriteUnconfirmed()
    return relu


def ecrire(d, hd, v, texte, pieces=None):
    """Une écriture nommée au plus, suivie de la confirmation du pilote."""
    brut = valeur(hd, v, texte, pieces)
    if brut == v.raw:
        return v.value
    if v.name in detection.NOTES:
        return detection.ecrire(d, v, brut)
    try:
        if v.name in SIGNES and texte == "off":
            reponse = d.get_props([PropKey(4, 50)])
            if _automatique_lu(reponse, Automatique[v.name.upper()].value) != v.raw:
                raise ToolError("Intensité modifiée ou inconnue. Aucun envoi.")
        if v.name == "self_clean_frequency":
            _verifier_groupe(d, hd, v)
            relu = _entier_relu(settings.write(d, v, brut))
            _verifier_groupe(d, hd, v, apres=brut)
            return relu
        if v.name in INTERVALLES or v.name == "cleaning_mode":
            _verifier_groupe(d, hd, v)
            if v.name in INTERVALLES:
                champs = _groupe(hd)
                if not champs or champs[1] != v.raw:
                    raise ToolError("Intervalle de lavage inconnu.")
                champs[1] = brut
                brut = DreameVacuumDevice.combine_group_value(champs)
            _entier_relu(settings.write(d, replace(v, name="cleaning_mode"), brut))
            if v.name in INTERVALLES:
                _verifier_groupe(d, hd, v, apres=brut)
            return texte if v.name == "cleaning_mode" else int(texte)
        if v.name == "wetness_level":
            if type(brut) is not int or not 1 <= brut <= 26:
                raise ToolError("Humidité globale hors plage.")
            resultat = d.set_props({PropKey(28, 1): brut})
            if not (
                isinstance(resultat, list)
                and len(resultat) == 1
                and isinstance(resultat[0], dict)
                and type(resultat[0].get("code")) is int
                and resultat[0]["code"] == 0
            ):
                raise ToolError("Réglage d’humidité non confirmé.")
            definition = settings.SettingDef(
                "wetness_level", "number", prop=P.WETNESS_LEVEL
            )
            return _entier_relu(settings._confirm(d, definition, brut))
        relu = settings.write(d, v, brut)
        return _entier_relu(relu) if v.name in SOURCES else relu
    except (
        settings.SettingWriteUnconfirmed,
        json.JSONDecodeError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        raise ToolError(
            "Réglage non confirmé. Relire get_reglages avant toute nouvelle commande."
        ) from None
