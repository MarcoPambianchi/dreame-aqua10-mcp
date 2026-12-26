"""Raccourcis Dreamehome du R9547A, sous le verrou de session du serveur.

Le serveur contrôle l'état du robot et réserve le ménage. Ici, départ prépare
seulement la commande. Les deux seules écritures directes sont les éditions
attestées par rename_shortcut et delete_shortcut dans le pilote Tasshack.
"""

import base64
import hashlib
import json
from types import SimpleNamespace

from dreame.device import DreameVacuumDevice
from dreame.types import DreameVacuumAction as Action
from dreame.types import DreameVacuumActionMapping
from dreame.types import DreameVacuumStatus as Mode
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

import lavage

LISTE = PropKey(4, 48)
ROUTE = DreameVacuumActionMapping[Action.SHORTCUTS]
PERSONNALISE = 25


def _liste(texte):
    try:
        resultat = json.loads(texte)
    except (TypeError, ValueError):
        resultat = None
    if not isinstance(resultat, list):
        raise ToolError("Liste Dreame illisible. Relire get_raccourcis.")
    return resultat


def _index(d):
    """La présence de 4.48 indique la capacité. Une erreur ne vaut jamais une liste vide."""
    entree = d.get_props([LISTE]).get(str(LISTE))
    index = {}
    for v in _liste(entree):
        if not isinstance(v, dict) or type(i := v.get("id")) is not int or i in index:
            raise ToolError("Identifiant de raccourci absent ou ambigu.")
        try:
            nom = base64.b64decode("".join(v["name"].split()), validate=True).decode("utf-8")
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ToolError("Nom du raccourci illisible.") from None
        index[i] = {"id": i, "nom": nom, "en_cours": str(v.get("state")) in ("0", "1")}
    return index


def _parametres(cmd, params):
    return [{"piid": 10, "value": json.dumps({"cmd": cmd, "params": params}, separators=(",", ":"))}]


def _valeur(reponse):
    try:
        if type(reponse["code"]) is int and reponse["code"] == 0:
            return reponse["out"][0]["value"]
    except (KeyError, TypeError, IndexError):
        pass
    raise ToolError("Réponse Dreame incomplète pour les raccourcis.")


def _lire_commandes(d, identifiant=None):
    # Pas de call_action du pilote. Il peut aussi réinitialiser la vidange
    # et demander des mises à jour en arrière-plan, même pour une lecture.
    if identifiant is None:
        params = _parametres("GET_COMMANDS", {})
    else:
        params = _parametres("GET_COMMAND_BY_ID", {"id": identifiant})
    return _liste(_valeur(d.action(ROUTE["siid"], ROUTE["aiid"], params)))


def _cartes(d):
    cartes = {}
    for entree in _lire_commandes(d):
        if not isinstance(entree, dict) or type(i := entree.get("id")) is not int or i in cartes:
            raise ToolError("Raccourcis ambigus dans la liste des cartes.")
        valeur = entree.get("mapId")
        if isinstance(valeur, str) and valeur.isdecimal():
            valeur = int(valeur)
        cartes[i] = valeur if type(valeur) is int else None
    return cartes


def _etapes(identifiant, taches, plan):
    if identifiant == PERSONNALISE:
        return [[{"ordre": 1, "type": "profils_personnalises"}]]
    if not taches or any(
        not isinstance(groupe, list)
        or not groupe
        or any(
            not isinstance(t, list)
            or len(t) < 5
            or (t[0] == -2 and len(t) < 10)
            or any(type(x) is not int for x in t)
            for t in groupe
        )
        for groupe in taches
    ):
        raise ToolError("Étapes de nettoyage incomplètes ou inconnues.")

    # Décoder les champs d'humidité et de trajet avec le pilote installé.
    # Cet objet de calcul n'a ni connexion, ni minuterie, ni commande réelle.
    def reponse(cmd, params=None):
        donnees = [] if cmd == "GET_COMMANDS" else taches
        return {"out": [{"value": json.dumps(donnees)}]}

    hd = SimpleNamespace(
        get_property=lambda prop: json.dumps([{"id": identifiant, "name": ""}]),
        status=SimpleNamespace(shortcuts={}),
        capability=SimpleNamespace(
            wetness_level=True, cleaning_route=True, mop_pressure=True, mop_temperature=False
        ),
        call_shortcut_action=reponse,
        _property_changed=lambda: None,
    )
    DreameVacuumDevice.reload_shortcuts(hd, True)
    raccourci = hd.status.shortcuts.get(identifiant)
    if not raccourci or not raccourci.tasks:
        raise ToolError("Le pilote n'a pas pu décoder le raccourci.")
    noms = {p.id: p.name for p in plan.rooms} if plan else {}
    etapes = []
    for groupe, lignes in zip(raccourci.tasks, taches, strict=True):
        etape = []
        for t, ligne in zip(groupe, lignes, strict=True):
            item = {
                "ordre": t.order,
                "mode": t.cleaning_mode,
                "passages": t.cleaning_times,
                "aspiration": t.suction_level,
                "humidite": t.wetness_level,
                "niveau_eau": t.water_volume,
                "trajet": t.cleaning_route,
            }
            if t.coords is not None:
                item.update(type="zone", zone_mm=t.coords)
            elif t.segment_id is not None:
                item.update(type="piece", piece_id=t.segment_id, piece=noms.get(t.segment_id))
            else:
                item.update(type="tout")
            if len(ligne) > (13 if t.coords is not None else 8):
                item["pression_rouleau"] = t.mop_pressure
            etape.append(item)
        etapes.append(sorted(etape, key=lambda item: item["ordre"]))
    return etapes


def _fiche(d, entree, carte_id, plans, details):
    i = entree["id"]
    plan = next((p for p in plans if p.map_id == carte_id), None)
    cible = dict(entree, carte_id=carte_id, carte=plan.name if plan else None)
    if details:
        brut = [] if i == PERSONNALISE else _lire_commandes(d, i)
        cible["etapes"] = _etapes(i, brut, plan)
        cible["parametres"] = brut
    return cible


def lire(d, plans, details=False):
    """Un GET 4.48. Si non vide, GET_COMMANDS puis, sur demande, un GET par raccourci ordinaire."""
    index = _index(d)
    if not index:
        return {"raccourcis": []}
    cartes = _cartes(d)
    if callable(plans):
        plans = plans()
    return {"raccourcis": [_fiche(d, v, cartes.get(i), plans, details) for i, v in index.items()]}


def _cible(d, identifiant, nom_actuel, plans=()):
    if type(identifiant) is not int or not PERSONNALISE <= identifiant <= 128:
        raise ToolError("Identifiant de raccourci non pris en charge.")
    index = _index(d)
    cible = index.get(identifiant)
    if not cible or not nom_actuel or cible["nom"] != nom_actuel:
        raise ToolError("Raccourci absent ou nom modifié. Relire get_raccourcis.")
    if any(v["en_cours"] for v in index.values()):
        raise ToolError("Un raccourci est en cours.")
    carte_id = _cartes(d).get(identifiant)
    if carte_id is None:
        raise ToolError("Carte du raccourci non confirmée.")
    return index, _fiche(d, cible, carte_id, plans, True)


def modifier(
    d,
    action,
    identifiant,
    nom_actuel,
    nouveau_nom=None,
    appliquer=False,
    *,
    version=None,
    avant_envoi=None,
    archiver=None,
):
    """Lier la simulation aux étapes et à l'édition exacte. Archiver avant suppression."""
    if action not in ("renommer", "supprimer") or type(appliquer) is not bool:
        raise ToolError("Choisir renommer ou supprimer.")
    if identifiant == PERSONNALISE:
        raise ToolError("Le raccourci des profils personnalisés est protégé.")
    index, fiche = _cible(d, identifiant, nom_actuel)
    resultat = {
        "action": action,
        "avant": fiche,
        "simulation": not appliquer,
        "envoye": False,
        "confirme": False,
    }
    attendu = {i: v["nom"] for i, v in index.items()}
    if action == "renommer":
        if not isinstance(nouveau_nom, str) or not nouveau_nom.strip() or not nouveau_nom.isprintable():
            raise ToolError("Un nouveau nom lisible est requis.")
        if nouveau_nom == nom_actuel:
            return dict(resultat, inchange=True)
        if any(nom.casefold() == nouveau_nom.casefold() for i, nom in attendu.items() if i != identifiant):
            raise ToolError("Ce nom de raccourci est déjà utilisé.")
        attendu[identifiant] = resultat["nouveau_nom"] = nouveau_nom
        params = {"id": identifiant, "name": base64.b64encode(nouveau_nom.encode()).decode(), "type": 3}
    else:
        if nouveau_nom is not None:
            raise ToolError("Ne pas fournir de nouveau nom pour une suppression.")
        resultat["attention"] = (
            "Suppression définitive. Copie descriptive locale sans restauration automatique. "
            "Vérifier les usages externes dans Dreamehome."
        )
        del attendu[identifiant]
        params = {"id": identifiant, "type": 4}
    resultat["version"] = hashlib.sha256(
        json.dumps([index, fiche, params], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if not appliquer:
        return resultat
    if version != resultat["version"]:
        raise ToolError("Raccourci ou demande modifiés. Refaire la simulation et reprendre sa version.")
    if not callable(avant_envoi):
        raise ToolError("Contrôle de disponibilité absent. Aucun envoi.")
    if action == "supprimer":
        if not callable(archiver) or not (chemin := archiver(fiche)):
            raise ToolError("Copie du raccourci non confirmée. Aucune suppression.")
        resultat["archive"] = str(chemin)
    avant_envoi()
    if _cible(d, identifiant, nom_actuel) != (index, fiche):
        raise ToolError("Raccourci modifié pendant la préparation. Aucun envoi.")
    # Un seul envoi. Même si l'acquittement s'est perdu, relire sans réémettre.
    resultat["envoye"] = True
    try:
        reponse = d.action(ROUTE["siid"], ROUTE["aiid"], _parametres("EDIT_COMMAND", params))
        resultat["acquitte"] = _valeur(reponse) == "0"
    except Exception:  # noqa: BLE001 - toute perte de réponse impose la relecture sans renvoi
        resultat["acquitte"] = False
    try:
        apres = _index(d)
        resultat["relu"] = apres.get(identifiant)
        cartes = _cartes(d)
        noms_exacts = {i: v["nom"] for i, v in apres.items()} == attendu
        if action == "supprimer":
            resultat["confirme"] = noms_exacts and identifiant not in cartes
        else:
            resultat["confirme"] = (
                noms_exacts and cartes.get(identifiant) == fiche["carte_id"]
                and _lire_commandes(d, identifiant) == fiche["parametres"]
            )
    except Exception:  # noqa: BLE001 - ne jamais masquer la tentative d'écriture déjà effectuée
        resultat["confirme"] = False
    if not resultat["confirme"] or not resultat["acquitte"]:
        resultat["avertissement"] = "Résultat incertain. Relire get_raccourcis sans répéter l'ordre."
    return resultat


def depart(d, hd, active, identifiant, nom_actuel, preparer, *, valider_zone=None, profils=None):
    """Valider chaque étape et préparer start_shortcut en mémoire, sans démarrer le ménage."""
    if not hd.capability.shortcuts or hd.status.started or hd.status.cleangenius_cleaning:
        raise ToolError("Raccourci indisponible, tâche en cours ou CleanGenius actif.")
    index, fiche = _cible(d, identifiant, nom_actuel, [active])
    if fiche["carte_id"] != active.map_id:
        raise ToolError("Le raccourci ne correspond pas au plan actif.")
    visibles = {p.id: p for p in active.rooms if not p.hidden}
    cibles = {}
    for groupe in fiche["etapes"]:
        for item in groupe:
            if item["type"] == "zone":
                if not valider_zone:
                    raise ToolError("Impossible de contrôler ce rectangle sur la carte.")
                pieces = [valider_zone(*item["zone_mm"])]
            elif item["type"] == "piece":
                pieces = [visibles.get(item["piece_id"])]
            else:
                pieces = list(visibles.values())
            if not pieces or any(not p or visibles.get(p.id) != p for p in pieces):
                raise ToolError("Pièce absente ou masquée dans le raccourci.")
            cibles.update((p.id, p) for p in pieces)
            if item["type"] != "profils_personnalises":
                lavage.selection_profils(active, pieces, {p.id: item for p in pieces})
    pieces = list(cibles.values())
    profils_lus = None
    if identifiant == PERSONNALISE or hd.status.customized_cleaning:
        if not profils or not hd.status.customized_cleaning:
            raise ToolError("Profils personnalisés non confirmés.")
        natifs = profils()
        lavage.selection_profils(active, pieces, natifs)
        profils_lus = [{"id": p.id, **natifs[p.id]} for p in pieces]
    if _cible(d, identifiant, nom_actuel, [active]) != (index, fiche):
        raise ToolError("Étapes ou raccourci modifiés pendant la préparation.")
    if profils_lus:
        fiche["profils_lus"] = profils_lus
    commande = preparer(hd, "start_shortcut", identifiant)
    if commande != (
        Action.START_CUSTOM,
        [{"piid": 1, "value": Mode.SHORTCUT.value}, {"piid": 10, "value": str(identifiant)}],
    ):
        raise ToolError("Commande de raccourci inattendue. Aucun envoi.")
    return commande, pieces, fiche
