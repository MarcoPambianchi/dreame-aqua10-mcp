"""Horaires de nettoyage natifs. Lecture stricte, simulation, comparaison et écriture unique."""

import json
import re
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dreame_cli import app_names, schedule
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

import lavage
import terrain

JOURS = ("dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi")
MODES = ("aspiration", "lavage", "aspiration et lavage")
PUISSANCES = ("silencieuse", "standard", "forte", "turbo")
HORAIRES = schedule.SCHEDULE
FUSEAU = PropKey(8, 1)
ANNULATION = PropKey(8, 4)
FORMAT = (
    "Programmateur Dreamehome. Format documenté sur L40. Vérifier le premier horaire enregistré "
    "sur l’Aqua10 dans l’application et son premier départ. Le champ 1 du mode lavage est à confirmer."
)


def lire(d):
    valeurs = d.get_props([FUSEAU, HORAIRES, ANNULATION])
    brut = valeurs.get(str(HORAIRES))
    fuseau = valeurs.get(str(FUSEAU))
    if not isinstance(brut, str):
        raise ToolError(
            "Le robot n’a pas confirmé la lecture des horaires. Ne pas remplacer la liste."
        )
    if not isinstance(fuseau, str):
        fuseau = None
    return brut, fuseau, valeurs.get(str(ANNULATION))


def empreinte(objet):
    return sha256(
        json.dumps(
            objet, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def version_liste(brut, fuseau, plans):
    pieces = sorted(
        (
            p.map_id,
            p.name,
            p.current,
            sorted((r.id, r.name, r.hidden, r.floor_material) for r in p.rooms),
        )
        for p in plans
    )
    return empreinte([brut, fuseau, pieces])


def jours_masque(jours):
    if isinstance(jours, str):
        jours = jours.split(",")
    if not jours or not all(isinstance(j, str) and j.strip() for j in jours):
        raise ToolError("Préciser les jours de la semaine.")
    jours = [terrain.normal(j.strip()) for j in jours]
    if len(jours) == 1:
        groupes = {
            "tous les jours": "1111111",
            "quotidien": "1111111",
            "jours ouvres": "0111110",
            "lundi au vendredi": "0111110",
            "week-end": "1000001",
            "weekend": "1000001",
        }
        if jours[0] in groupes:
            return groupes[jours[0]]
    if any(j not in JOURS for j in jours):
        raise ToolError(
            "Jour inconnu. Employer les noms français entiers ou « tous les jours »."
        )
    return "".join("1" if j in jours else "0" for j in JOURS)


def heure_valide(heure):
    if not isinstance(heure, str) or not re.fullmatch(
        r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9]", heure
    ):
        raise ToolError("Heure locale attendue au format HH:MM, de 00:00 à 23:59.")
    return schedule.parse_time(heure)


def decoder(texte):
    champs = texte.split("-")
    if len(champs) != 9 or not all(
        re.fullmatch(r"[0-9]+", champs[i]) for i in (0, 5, 6, 7)
    ):
        raise ToolError("Format d’horaire inconnu.")
    if (
        champs[1] not in ("0", "1", "2", "3")
        or champs[4] not in ("0", "1")
        or not re.fullmatch(r"[01]{1,7}", champs[3])
        or not re.fullmatch(r"[0-9]+(?:,[0-9]+)*", champs[8])
    ):
        raise ToolError("Champs d’horaire inconnus.")
    heure_valide(champs[2])
    t = schedule.ScheduledTask.parse(texte)
    if (not t.once and "1" not in t.repeats) or any(
        int(o) >= 2**32 for o in t.options or []
    ):
        raise ToolError("Jours ou options de pièce non reconnus.")
    return t


def plan_par_id(plans, identifiant):
    return next((p for p in plans if str(p.map_id) == str(identifiant)), None)


def decrire(t, plans, modele):
    plan = plan_par_id(plans, t.map_id)
    noms = {r.id: r.name for r in plan.rooms if not r.hidden} if plan else {}
    labels = app_names.suction_labels(modele)
    pieces = []
    for r in schedule.rooms(t):
        pieces.append(
            {
                **asdict(r),
                "name": noms.get(r.room_id),
                "suction_name": labels[r.suction] if r.suction < len(labels) else None,
                "mode_lu": MODES[r.mode] if r.mode < len(MODES) else None,
                "humidite_explicite": r.wetness
                if r.wetness_mode == 1 and 1 <= r.wetness <= 32
                else None,
            }
        )
    return {
        **asdict(t),
        "enabled": t.enabled,
        "invalide": t.status == "3",
        "map_name": plan.name if plan else None,
        "rooms": pieces,
        "jours": [jour for jour, bit in zip(JOURS, t.repeats) if bit == "1"],
        "portee": "pièces" if pieces else "sans détail de pièce",
    }


def inventaire(d, plans, etat=None):
    brut, fuseau, annulation = lire(d) if etat is None else etat
    elements, erreurs = [], []
    for numero, ligne in enumerate(brut.split(";") if brut else [], 1):
        try:
            elements.append(decrire(decoder(ligne), plans, d.model))
        except (ToolError, ValueError, TypeError, OverflowError):
            erreurs.append(
                {
                    "ligne": numero,
                    "motif": "Format inconnu. Entrée conservée sans réécriture.",
                }
            )
    doubles = [i for i, n in Counter(t["id"] for t in elements).items() if n > 1]
    try:
        ZoneInfo(fuseau or "")
    except (ValueError, ZoneInfoNotFoundError):
        erreurs.append({"motif": "Fuseau horaire non reconnu."})
    return {
        "programmes": elements,
        "fuseau": fuseau,
        "code_annulation": annulation,
        "version": version_liste(brut, fuseau, plans),
        "erreurs": erreurs,
        "ids_ambigus": doubles,
        "liste_modifiable": not erreurs and not doubles,
        "source": "Dreamehome · 8.2",
        "limite": FORMAT,
    }


def entier(v, a, b, champ):
    if type(v) is not int or not a <= v <= b:
        raise ToolError(f"{champ} doit être un entier de {a} à {b}.")
    return v


def option(valeur, choix, champ):
    if isinstance(valeur, str):
        nom = terrain.normal(valeur)
        if nom in choix:
            return choix.index(nom)
    if type(valeur) is int and 0 <= valeur < len(choix):
        return valeur
    raise ToolError(f"{champ} inconnu. Choix possibles : " + ", ".join(choix))


def valider_piece(plan, param):
    r = next((r for r in plan.rooms if r.id == param.room_id and not r.hidden), None)
    if r is None:
        raise ToolError("Pièce du programme absente ou masquée.")
    entier(param.passes, 1, 3, "Passages")
    entier(param.suction, 0, 3, "Aspiration")
    entier(param.mode, 0, 2, "Mode")
    if param.wetness_mode == 1:
        entier(param.wetness, 1, 32, "Humidité")
    elif param.wetness_mode != 4 or param.wetness != 0:
        raise ToolError("Mode d’humidité non reconnu.")
    if param.mode and param.wetness > 26 and lavage.sol(plan, r) != "carrelage":
        raise ToolError(
            "Eau haute réservée aux pièces explicitement configurées comme carrelées."
        )
    return r


def preparation_pieces(plan, demandes, anciennes, profils):
    if not isinstance(demandes, list) or not demandes:
        raise ToolError(
            "Préciser les pièces du programme dans leur ordre de nettoyage."
        )
    sources = None
    resultat, noms = [], set()
    for info in demandes:
        if isinstance(info, str):
            info = {"piece": info}
        if (
            not isinstance(info, dict)
            or not isinstance(info.get("piece"), str)
            or set(info) - {"piece", "mode", "aspiration", "humidite", "passages"}
        ):
            raise ToolError(
                "Chaque pièce accepte piece, mode, aspiration, humidite et passages."
            )
        r = terrain.piece(plan, info["piece"])
        if r.id in noms:
            raise ToolError("La même pièce est présente plusieurs fois.")
        noms.add(entier(r.id, 1, 255, "Numéro de pièce"))
        ancien = anciennes.get(r.id)
        if ancien is not None:
            param = schedule.RoomSetting.unpack(ancien.pack())
        else:
            if (
                sources is None
                and not {"mode", "passages", "aspiration", "humidite"} <= info.keys()
            ):
                sources = profils(plan) if profils and plan.current else {}
            p = (sources or {}).get(r.id) or {}
            param = schedule.RoomSetting(
                r.id,
                p.get("passages"),
                1,
                p.get("aspiration"),
                p.get("mode"),
                3,
                p.get("humidite"),
            )
        if "passages" in info:
            param.passes = info["passages"]
        if "aspiration" in info:
            param.suction = option(info["aspiration"], PUISSANCES, "Aspiration")
        if "mode" in info:
            param.mode = option(info["mode"], MODES, "Mode")
        if "humidite" in info:
            param.wetness, param.wetness_mode = info["humidite"], 1
        if None in (param.mode, param.passes, param.suction, param.wetness):
            raise ToolError(
                "Profil non disponible. Donner mode, passages, aspiration et humidite par pièce."
            )
        valider_piece(plan, param)
        if schedule.RoomSetting.unpack(param.pack()) != param:
            raise ToolError(
                "Le décodage du réglage de pièce ne correspond pas à la demande."
            )
        resultat.append(param)
    return resultat


def proposer(
    d,
    plans,
    action,
    *,
    identifiant=None,
    carte=None,
    heure=None,
    jours=None,
    pieces=None,
    ajustements=None,
    actif=None,
    profils=None,
    appliquer=False,
    version=None,
    avant_envoi=None,
    archiver=None,
    relire_plans=None,
):
    """Les champs non modifiés et les tâches voisines sont préservés octet pour octet."""
    if type(appliquer) is not bool:
        raise ToolError("Indiquer appliquer avec un booléen.")
    if action not in {"ajouter", "modifier", "activer", "desactiver", "supprimer"}:
        raise ToolError("Action de programmation inconnue.")
    if ajustements is not None and (
        action != "modifier"
        or pieces is not None
        or not isinstance(ajustements, list)
        or not ajustements
        or any(
            not isinstance(x, dict) or not isinstance(x.get("piece"), str) or len(x) < 2
            for x in ajustements
        )
    ):
        raise ToolError(
            "Ajustements attend une modification ciblée de pièces existantes, sans fournir pieces."
        )
    etat = lire(d)
    brut, fuseau, _ = etat
    info = inventaire(d, plans, etat)
    if not info["liste_modifiable"]:
        raise ToolError("Horaires ambigus ou format inconnu. Ne pas écraser la liste.")
    lignes = brut.split(";") if brut else []
    taches = [decoder(ligne) for ligne in lignes]
    anciens = {t.id: i for i, t in enumerate(taches)}
    if actif is not None and type(actif) is not bool:
        raise ToolError("Indiquer actif avec un booléen.")
    if action in ("activer", "desactiver", "supprimer") and any(
        x is not None for x in (heure, jours, pieces, actif)
    ):
        raise ToolError("Utiliser modifier pour changer les paramètres.")
    if action == "ajouter":
        if identifiant is not None:
            raise ToolError(
                "Le numéro d’un nouveau programme est attribué automatiquement."
            )
        if not carte or not heure or not jours or not pieces:
            raise ToolError(
                "Fournir carte, heure, jours et pieces pour ajouter un programme."
            )
        candidats = [
            p for p in plans if terrain.normal(p.name) == terrain.normal(carte)
        ]
        if len(candidats) != 1:
            raise ToolError("La carte doit désigner un seul étage connu.")
        plan = candidats[0]
        identifiant = max(anciens, default=0) + 1
        t = schedule.ScheduledTask(
            identifiant,
            "1" if actif else "0",
            heure_valide(heure),
            jours_masque(jours),
            False,
            str(plan.map_id),
            0,
            0,
            None,
        )
        indice = len(lignes)
        lignes.append("")
        champs = t.format().split("-")
        avant = None
    else:
        if type(identifiant) is not int or identifiant not in anciens:
            raise ToolError("Numéro absent de la liste. Relire get_programmes.")
        indice = anciens[identifiant]
        t = taches[indice]
        champs = lignes[indice].split("-")
        plan = plan_par_id(plans, t.map_id)
        if carte is not None and (
            plan is None or terrain.normal(carte) != terrain.normal(plan.name)
        ):
            raise ToolError("Cette tâche concerne un autre étage.")
        if action == "modifier" and all(
            x is None for x in (heure, jours, pieces, actif, ajustements)
        ):
            raise ToolError("Aucun changement demandé.")
        avant = decrire(t, plans, d.model)

    if action == "supprimer":
        lignes.pop(indice)
        nouveau = None
    else:
        if t.status == "3":
            raise ToolError("Programme signalé invalide par Dreamehome.")
        if heure is not None:
            champs[2] = heure_valide(heure)
        if jours is not None:
            champs[3] = jours_masque(jours)
            champs[4] = "1"
        if action == "activer" or actif is True:
            champs[1] = t.status if t.enabled else "1"
        elif action == "desactiver" or actif is False:
            champs[1] = "0"
        if pieces is not None or ajustements is not None:
            if plan is None:
                raise ToolError("Carte du programme introuvable.")
            presentes = schedule.rooms(t)
            anciennes = {r.room_id: r for r in presentes}
            if len(anciennes) != len(presentes):
                raise ToolError(
                    "Le programme contient des doublons de pièce non interprétables."
                )
            if action != "ajouter" and (
                not presentes or t.suction_level or t.water_volume
            ):
                raise ToolError(
                    "Le réglage de ce type de tâche ne peut pas être remplacé par une liste de pièces."
                )
            if ajustements is not None:
                if any(
                    terrain.piece(plan, x["piece"]).id not in anciennes
                    for x in ajustements
                ):
                    raise ToolError(
                        "Ajustement d’une pièce absente de cet horaire. Relire get_programmes."
                    )
                edits = preparation_pieces(plan, ajustements, anciennes, None)
                rechanges = {
                    r.room_id: str(r.pack()) for r in edits if r != anciennes[r.room_id]
                }
                champs[8] = ",".join(
                    rechanges.get(p.room_id, brut_piece)
                    for p, brut_piece in zip(presentes, t.options, strict=True)
                )
            else:
                reglees = preparation_pieces(plan, pieces, anciennes, profils)
                schedule.set_rooms(t, reglees)
                champs[8] = ",".join(t.options)
        lignes[indice] = "-".join(champs)
        nouveau = decoder(lignes[indice])
        if nouveau.enabled:
            if plan is None:
                raise ToolError(
                    "Impossible d’activer cet horaire sans retrouver l’étage."
                )
            if not nouveau.options or nouveau.suction_level or nouveau.water_volume:
                raise ToolError(
                    "Réglages globaux non interprétables. Activation à faire dans Dreamehome."
                )
            cibles = schedule.rooms(nouveau)
            if len({p.room_id for p in cibles}) != len(cibles):
                raise ToolError(
                    "Plusieurs réglages concurrents pour une même pièce. Aucun envoi."
                )
            for p in cibles:
                valider_piece(plan, p)
    attendu = ";".join(lignes)
    revision = empreinte([info["version"], action, identifiant, attendu])
    apres = decrire(nouveau, plans, d.model) if nouveau else None
    avertissements = []
    if nouveau and nouveau.enabled:
        if not plan.current:
            avertissements.append(
                "Le robot doit se trouver sur le bon étage à l’heure prévue."
            )
        for voisin in taches:
            if (
                voisin.id != identifiant
                and voisin.enabled
                and heure_valide(voisin.time) == heure_valide(nouveau.time)
                and any(a == b == "1" for a, b in zip(voisin.repeats, nouveau.repeats))
            ):
                avertissements.append(
                    f"Chevauchement horaire possible avec le programme {voisin.id}."
                )
    reponse = {
        "action": action,
        "identifiant": identifiant,
        "fuseau": fuseau,
        "avant": avant,
        "apres": apres,
        "autres_preserves": len(anciens) - int(avant is not None),
        "modification": attendu != brut,
        "simulation": not appliquer,
        "envoye": False,
        "confirme": False,
        "version": revision,
        "avertissements": avertissements,
        "limite": FORMAT,
    }
    if not appliquer or attendu == brut:
        return reponse
    if not version or version != revision:
        raise ToolError(
            "Simulation manquante ou périmée. Relire puis simuler à nouveau sans appliquer."
        )
    if not (avant_envoi and archiver and relire_plans):
        raise ToolError("Contrôles d’écriture du programmateur indisponibles.")
    avant_envoi()
    plans_bis = relire_plans()
    archive = archiver(
        {
            "action": action,
            "avant": brut,
            "apres": attendu,
            "fuseau": fuseau,
            "version": revision,
        }
    )
    if not archive:
        raise ToolError("Copie de la liste initiale non confirmée. Aucun envoi.")
    relu, fuseau_bis, _ = lire(d)
    if version_liste(relu, fuseau_bis, plans_bis) != info["version"]:
        raise ToolError("La liste, l’étage ou le fuseau a changé. Aucune écriture.")
    try:
        # La suppression de la dernière tâche nécessite le numéro sous forme de texte.
        if action == "supprimer":
            ack = d.action(
                HORAIRES.siid,
                schedule.DELETE_TASK_AIID,
                [{"piid": schedule.SCHEDULE_ID.piid, "value": str(identifiant)}],
            )
        else:
            ack = d.set_props({HORAIRES: attendu})
            ack = ack[0] if isinstance(ack, list) and len(ack) == 1 else None
        code = ack.get("code") if isinstance(ack, dict) else None
    except Exception:  # noqa: BLE001 - acquittement incertain, ne jamais réémettre
        code = None
    if type(code) is int and code != 0:
        raise ToolError(
            f"Écriture refusée (code {code}). Relire get_programmes avant toute décision."
        )
    try:
        # Le pilote ne répète que la lecture, jamais l'écriture.
        schedule._confirm(d, attendu)
        final, zone, _ = lire(d)
        confirme = (final, zone) == (attendu, fuseau)
    except Exception:  # noqa: BLE001 - ne jamais répéter une écriture après une rupture de lecture
        confirme = False
    if not confirme:
        raise ToolError(
            "Liste non confirmée après un envoi unique. Ne pas renvoyer. Relire get_programmes."
        )
    reponse.update(
        envoye=True,
        confirme=True,
        acquitte=type(code) is int and code == 0,
        archive=archive,
        version_liste=version_liste(attendu, fuseau, plans_bis),
    )
    return reponse
