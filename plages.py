"""Plages natives du R9547A. Aucune création de plage ni de programme."""

import json
import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError


DND = "ne_pas_deranger"
CHARGE = "charge_heures_creuses"
PROPRIETES = {DND: PropKey(5, 4), CHARGE: PropKey(3, 3)}
FUSEAU = PropKey(8, 1)
# Le pilote Tasshack privilégie DND_TASK (5.4) quand il existe. Les trois
# propriétés historiques 5.1 à 5.3 ne sont pas la source de ces plages.
CHAMPS = {DND: ("en", "st", "et"), CHARGE: ("enable", "startTime", "endTime")}


def _heure(texte):
    if not isinstance(texte, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", texte):
        raise ToolError("Heure locale attendue au format HH:MM, entre 00:00 et 23:59.")
    return texte


def _fiche(fonction, ligne):
    """Valider les champs interprétés et ne publier que ceux-ci."""
    if not isinstance(ligne, dict):
        raise ToolError("Plage horaire Dreame illisible.")
    actif, debut, fin = (ligne.get(k) for k in CHAMPS[fonction])
    if type(actif) is not bool and not (fonction == DND and type(actif) is int and actif in (0, 1)):
        raise ToolError("Activation de la plage non reconnue.")
    if _heure(debut) == _heure(fin):
        raise ToolError("Le début et la fin doivent être différents.")
    fiche = {"actif": bool(actif), "debut": debut, "fin": fin}
    if fonction == DND:
        i, wk, ss = (ligne.get(k) for k in ("id", "wk", "ss"))
        if (type(i) is not int or i < 0 or type(wk) is not int or not 1 <= wk <= 127
                or type(ss) is not int or ss < -1):
            raise ToolError("Identifiant ou options de la plage Ne pas déranger non reconnus.")
        fiche.update(identifiant=i, masque_jours=wk, tous_les_jours=wk == 127)
    return fiche


def _objet(paires):
    objet = dict(paires)
    if len(objet) != len(paires):
        raise ToolError("Champ en double dans une plage Dreame.")
    return objet


def _decimal(texte):
    """Refuser de réécrire un champ supplémentaire dont la précision serait perdue."""
    nombre = float(texte)
    if Decimal(str(nombre)) != Decimal(texte):
        raise ToolError("Précision impossible à conserver dans un champ Dreame.")
    return nombre


def _json(valeur, *, trier=False):
    return json.dumps(valeur, separators=(",", ":"), sort_keys=trier, allow_nan=False)


def _decoder(fonction, brut):
    try:
        valeur = json.loads(brut, object_pairs_hook=_objet, parse_float=_decimal) if isinstance(brut, str) else None
        _json(valeur)  # Refuser aussi les valeurs JSON non finies dans les champs conservés.
    except (ValueError, RecursionError, InvalidOperation):
        raise ToolError("Format de plage Dreame illisible.") from None
    if fonction == DND:
        if not isinstance(valeur, list):
            raise ToolError("Liste Ne pas déranger non confirmée.")
        fiches = [_fiche(DND, ligne) for ligne in valeur]
        if len({v["identifiant"] for v in fiches}) != len(fiches):
            raise ToolError("Identifiant de plage en double.")
    else:
        fiches = _fiche(CHARGE, valeur)
    return valeur, fiches


def _relever(d, *fonctions):
    if d.model != "dreame.vacuum.r9547a":
        raise ToolError("Format de plage inconnu pour ce modèle.")
    props = d.get_props([FUSEAU, *(PROPRIETES[f] for f in fonctions)])
    fuseau = props.get(str(FUSEAU))
    try:
        ZoneInfo(fuseau if isinstance(fuseau, str) else "")
    except (ValueError, ZoneInfoNotFoundError):
        raise ToolError("Fuseau du robot non confirmé.") from None
    return fuseau, {f: props.get(str(PROPRIETES[f])) for f in fonctions}


def lire(d):
    """Une lecture groupée. Un réglage indisponible ne masque pas l’autre."""
    fuseau, bruts = _relever(d, DND, CHARGE)
    resultat = {"fuseau": fuseau}
    for fonction, brut in bruts.items():
        try:
            _, resultat[fonction] = _decoder(fonction, brut)
        except ToolError as exc:
            resultat[fonction] = None
            resultat.setdefault("erreurs", {})[fonction] = str(exc)
    return resultat


def _etat(d, fonction):
    fuseau, bruts = _relever(d, fonction)
    objet, _ = _decoder(fonction, bruts[fonction])
    return fuseau, objet, bruts[fonction]


def _correspond(d, fonction, fuseau, attendu):
    # Vérifier aussi les types (false et 0 sont égaux en Python) sans exiger l’ordre des clés.
    zone, relu, _ = _etat(d, fonction)
    return zone == fuseau and _json(relu, trier=True) == _json(attendu, trier=True)


def _cible(fonction, objet, identifiant):
    if fonction == CHARGE:
        if identifiant is not None:
            raise ToolError("La charge en heures creuses ne prend pas d’identifiant.")
        return objet
    if identifiant is None and len(objet) == 1:
        return objet[0]
    if type(identifiant) is int:
        for ligne in objet:
            if ligne["id"] == identifiant:
                return ligne
    raise ToolError("Préciser l’identifiant d’une plage Ne pas déranger existante.")


def modifier(
    d, fonction, *, identifiant=None, actif=None, debut=None, fin=None,
    version=None, appliquer=False, avant_envoi=None, archiver=None,
):
    """Une propriété complète, une seule fois. Contrôler aussi les champs non ciblés."""
    if fonction not in (DND, CHARGE):
        raise ToolError("Choisir ne_pas_deranger ou charge_heures_creuses.")
    if type(appliquer) is not bool or (actif is not None and type(actif) is not bool):
        raise ToolError("Les paramètres actif et appliquer attendent un booléen.")
    if actif is None and debut is None and fin is None:
        raise ToolError("Préciser actif, debut ou fin.")
    fuseau, initial, brut = _etat(d, fonction)
    attendu = deepcopy(initial)
    ligne = _cible(fonction, attendu, identifiant)
    avant = _fiche(fonction, ligne)
    activation, depart, arret = CHAMPS[fonction]
    if actif is not None:
        ligne[activation] = type(ligne[activation])(actif)
    if debut is not None:
        ligne[depart] = debut
    if fin is not None:
        ligne[arret] = fin
    apres = _fiche(fonction, ligne)
    revision = sha256(_json([fonction, fuseau, initial, attendu], trier=True).encode()).hexdigest()
    resultat = {
        "fonction": fonction, "fuseau": fuseau, "avant": avant, "apres": apres,
        "version": revision, "modification": avant != apres, "simulation": not appliquer,
        "envoye": False, "confirme": False,
    }
    if not appliquer or avant == apres:
        return resultat
    if version != revision:
        raise ToolError("Simulation absente ou périmée. Refaire la simulation et reprendre sa version.")
    if not callable(avant_envoi) or not callable(archiver):
        raise ToolError("Contrôle ou copie préalable indisponible. Aucun envoi.")
    avant_envoi()
    texte = _json(attendu)
    chemin = archiver({
        "fonction": fonction, "fuseau": fuseau, "version": revision,
        "avant": brut, "apres": texte,
    })
    if not chemin:
        raise ToolError("Copie de la plage non confirmée. Aucun envoi.")
    if not _correspond(d, fonction, fuseau, initial):
        raise ToolError("Plage ou fuseau modifié pendant la préparation. Aucun envoi.")
    resultat.update(archive=str(chemin), envoye=True)
    try:
        reponse = d.set_props({PROPRIETES[fonction]: texte})
        ack = reponse[0] if isinstance(reponse, list) and len(reponse) == 1 else None
        code = ack.get("code") if isinstance(ack, dict) else None
        resultat["acquitte"] = type(code) is int and code == 0
    except Exception:
        resultat["acquitte"] = False
    try:
        resultat["confirme"] = _correspond(d, fonction, fuseau, attendu)
    except Exception:
        resultat["confirme"] = False
    if not resultat["acquitte"] or not resultat["confirme"]:
        resultat["avertissement"] = "Relire les plages sans répéter l’ordre."
    return resultat
