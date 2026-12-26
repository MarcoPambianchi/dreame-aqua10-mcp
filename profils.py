"""Profils Dreamehome du plan actif. Aucun démarrage ni changement de carte."""

import hashlib
import json
from copy import copy, deepcopy
from types import SimpleNamespace

from dreame.device import DreameVacuumDevice
from dreame.map import DreameMapVacuumMapEditor, DreameVacuumMapDecoder
from dreame.types import PIID, DreameVacuumProperty
from dreame_cli import maps
from dreame_cli.mcp_server import ToolError

import cartographie
import lavage

# Indices dans la lecture cleanset de cet Aqua10. L'écriture customeClean
# a un format différent, produit et contrôlé plus bas avec l'éditeur Tasshack.
CHAMPS = {
    "aspiration": (0, range(4), "set_segment_suction_level"),
    "humidite": (1, range(1, 33), "set_segment_wetness_level"),
    "passages": (2, range(1, 4), "set_segment_cleaning_times"),
    "mode": (4, range(3), "set_segment_cleaning_mode"),
    "trajet": (5, range(1, 4), "set_segment_cleaning_route"),
    "pression_rouleau": (7, (0, 2), "set_segment_mop_pressure"),
}


def _etat(active, m):
    """Copie limitée aux profils. Ne jamais inclure une image, une clé ou une URL du cloud."""
    if (
        not active.current or active.version != 2 or m.version != 2
        or m.saved_map_id != active.map_id or m.saved_map_status != 2
        or type(m.map_id) is not int or type(m.timestamp_ms) is not int or m.timestamp_ms <= 0
        or any(x is not False for x in (m.temporary_map, m.empty_map, m.new_map))
        or not m.segments or not isinstance(m.cleanset, dict)
    ):
        raise ToolError("Le plan actif enregistré n’est pas confirmé. Relire get_pieces profils=true.")
    pieces = sorted((r.id, r.name, r.hidden) for r in active.rooms)
    visibles = {str(i) for i, _, cachee in pieces if not cachee}
    if (
        len(m.segments) != len(pieces) or set(m.cleanset) != visibles
        or any(
            i not in m.segments or m.segments[i].visibility is not (not cachee)
            or (m.segments[i].custom_name or maps._app_name(m.segments[i].name)) != nom
            for i, nom, cachee in pieces
        )
    ):
        raise ToolError("Pièces, noms ou profils incomplets. Aucune création de profil par défaut.")
    for ligne in m.cleanset.values():
        # 6 = température non gérée sur ce modèle. 8 = réservé, absent du
        # paquet d'écriture. Refuser toute variante que ce pilote perdrait.
        if (
            not isinstance(ligne, list) or len(ligne) != 9 or not all(type(x) is int for x in ligne)
            or ligne[3] < 0 or ligne[6] != 0 or ligne[8] != 0
            or any(ligne[i] not in valeurs for i, valeurs, _ in CHAMPS.values())
        ):
            raise ToolError("Format de profil inconnu ou impossible à conserver intégralement.")
    # Le format v2 peut contenir une séquence partielle. Ne jamais laisser le
    # décodeur en compléter une qui n'est pas interprétable.
    sequence = m.cleaning_sequence
    if sequence is not None and (
        not isinstance(sequence, dict) or not set(sequence) <= visibles
        or any(v is not None and (type(v) is not int or v < 0) for v in sequence.values())
    ):
        raise ToolError("Séquence de nettoyage invalide sur ce plan.")
    return {
        "carte_id": active.map_id, "carte": active.name, "carte_directe": m.map_id,
        "format": m.version, "pieces": pieces, "sequence": deepcopy(m.cleaning_sequence),
        "matieres": sorted((r.id, r.floor_material) for r in active.rooms),
        "cleanset": deepcopy(m.cleanset),
    }


def _decoder(m, cap, lignes):
    # Avec tous les segments, le décodeur inventerait une ligne pour le balcon masqué.
    travail = copy(m)
    travail.segments = {i: copy(z) for i, z in m.segments.items() if str(i) in lignes}
    travail.cleanset = deepcopy(lignes)
    DreameVacuumMapDecoder.set_segment_cleanset(travail, travail.cleanset, cap)
    return travail


def _profil(z):
    return {
        "aspiration": z.suction_level, "humidite": z.wetness_level,
        "passages": z.cleaning_times, "mode": z.cleaning_mode,
        "trajet": z.cleaning_route, "pression_rouleau": z.mop_pressure,
        "niveau_eau": z.water_volume,
    }


def _preparer(hd, active, cible, m, etat, changements):
    cap, statut = hd.capability, hd.status
    if (
        not statut.customized_cleaning or statut.cleangenius_cleaning
        or not cap.customized_cleaning or not cap.custom_cleaning_mode or not cap.cleaning_route
        or not cap.wetness_level or cap.mop_clean_frequency or not cap.mop_pressure
        or cap.mop_temperature or cap.auto_change_mop or not cap.self_wash_base
    ):
        raise ToolError("Le profil personnalisé de cet Aqua10 n’est pas disponible dans ce mode.")
    travail = _decoder(m, cap, etat["cleanset"])
    avant = _profil(travail.segments[cible.id])
    mode = changements.get("mode", avant["mode"])
    if mode not in statut.segment_cleaning_mode_list.values():
        raise ToolError("Mode non disponible pour une pièce.")
    if mode == 0 and ("humidite" in changements or "pression_rouleau" in changements):
        raise ToolError("L’aspiration seule ne permet pas de régler l’eau ou la pression du rouleau.")
    if mode == 1 and "aspiration" in changements:
        raise ToolError("Le lavage seul ne permet pas de régler l’aspiration.")
    if "trajet" in changements and (
        changements["trajet"] not in statut.segment_cleaning_route_list.values()
        or (mode != 1 and not cap.cleaning_route_v2)
    ):
        raise ToolError("Trajet indisponible dans ce mode. Sur cet Aqua10, choisir le lavage seul.")

    # Dans dreame-cli headless il n'y a aucun gestionnaire de carte en tâche
    # de fond. Utiliser uniquement l'éditeur synchrone sur la copie locale.
    editeur = DreameMapVacuumMapEditor(
        SimpleNamespace(_map_data=travail, _saved_map_data=None, _capability=cap)
    )
    attendu = deepcopy(etat)
    for cle, valeur in changements.items():
        index, _, methode = CHAMPS[cle]
        attendu["cleanset"][str(cible.id)][index] = valeur
        getattr(editeur, methode)(cible.id, valeur, refresh_map=False)
    if travail.cleanset != attendu["cleanset"]:
        raise ToolError("L’éditeur modifierait des réglages supplémentaires.")
    # set_cleanset produit le paquet natif. Cet objet local n'a ni protocole
    # ni ordonnanceur. La séquence est indépendante, jamais incluse dans l'ordre.
    local = SimpleNamespace(
        status=SimpleNamespace(has_temporary_map=travail.temporary_map),
        update_map_data_async=lambda donnees: donnees,
    )
    paquet = DreameVacuumDevice.set_cleanset(local, editeur.cleanset(travail))
    lignes = attendu["cleanset"]
    exact = [[i, *lignes[str(i)][:3], *lignes[str(i)][4:8]] for i in m.segments if str(i) in lignes]
    if paquet != {"customeClean": exact}:
        raise ToolError("L’écriture proposée par le pilote ne conserve pas les profils.")
    relecture = _decoder(m, cap, lignes)
    profils = {i: _profil(z) for i, z in relecture.segments.items()}
    for i, profil in profils.items():
        if any(profil[cle] != lignes[str(i)][pos] for cle, (pos, _, _) in CHAMPS.items()):
            raise ToolError("Le profil décodé ne correspond pas aux valeurs demandées.")
    lavage.selection_profils(active, [r for r in active.rooms if not r.hidden], profils)
    return avant, profils[cible.id], attendu, paquet


def _actualiser(d, active, precedent):
    date = maps._cached_live_object(d).get("updateDate")
    try:
        actuel = maps.live_map(d, refresh=True)
    except maps.LiveMapStale:
        raise ToolError("Publication des profils non renouvelée.") from None
    nouvelle = maps._cached_live_object(d).get("updateDate")
    if type(date) is not int or type(nouvelle) is not int or nouvelle <= date:
        raise ToolError("Publication des profils non renouvelée.")
    etat = _etat(active, actuel)
    if actuel.timestamp_ms < precedent.timestamp_ms:
        raise ToolError("Trame de profils antérieure à la lecture précédente.")
    return actuel, etat, nouvelle


def modifier(
    d, hd, active, cible, *, passages=None, humidite=None, aspiration=None, mode=None,
    trajet=None, pression_rouleau=None, version=None, appliquer=False,
    avant_envoi=None, envoyer=None, archiver=None,
):
    """Sous session.lock du serveur. Une simulation engage le plan entier, la cible et les réglages."""
    demandes = {
        "passages": passages, "humidite": humidite, "aspiration": aspiration,
        "mode": mode, "trajet": trajet, "pression_rouleau": pression_rouleau,
    }
    changements = {k: v for k, v in demandes.items() if v is not None}
    if not changements or any(type(v) is not int or v not in CHAMPS[k][1] for k, v in changements.items()):
        raise ToolError("Préciser au moins un réglage valide du profil par pièce.")
    if cible.hidden or cible not in active.rooms:
        raise ToolError("Pièce masquée ou absente du plan actif.")
    if type(appliquer) is not bool or (appliquer and (
        not version or not all(callable(f) for f in (avant_envoi, envoyer, archiver))
    )):
        raise ToolError("Simuler d’abord et reprendre la version avec les mêmes réglages.")
    m = maps.live_map(d)
    etat = _etat(active, m)
    empreinte = hashlib.sha256(
        json.dumps([etat, cible.id, changements], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if appliquer and version != empreinte:
        raise ToolError("Carte, profils ou demande modifiés. Refaire la simulation.")
    avant, apres, attendu, paquet = _preparer(hd, active, cible, m, etat, changements)
    resultat = {
        "carte": active.name, "carte_id": active.map_id, "piece": cible.name, "piece_id": cible.id,
        "sol": lavage.sol(active, cible), "version": empreinte, "simulation": not appliquer,
        "envoye": False, "confirme": False, "avant": avant, "apres": apres,
        "modifications": {k: v for k, v in changements.items() if v != avant[k]},
        "trame_ms": m.timestamp_ms,
    }
    if not appliquer or not resultat["modifications"]:
        return resultat
    recent, relu, publication = _actualiser(d, active, m)
    if relu != etat:
        raise ToolError("Carte ou profils modifiés pendant la préparation. Refaire la simulation.")
    copie = archiver({**deepcopy(etat), "trame_ms": recent.timestamp_ms, "version": empreinte})
    if not copie:
        raise ToolError("Aucune copie locale vérifiée. Aucun envoi.")
    resultat["copie_locale"] = str(copie)
    params = [{
        "piid": PIID(DreameVacuumProperty.MAP_EXTEND_DATA),
        "value": json.dumps(paquet, separators=(",", ":")),
    }]
    avant_envoi()
    # L'application de l’utilisateur ne partage pas session.lock. Si la publication
    # a encore bougé pendant les contrôles, ne pas écraser les autres pièces.
    if maps._cached_live_object(d).get("updateDate") != publication:
        raise ToolError("Carte republiée pendant les contrôles. Refaire la simulation.")
    cartographie.transmettre(d, envoyer, params, resultat)
    try:
        final, constate, _ = _actualiser(d, active, recent)
    except Exception as exc:  # noqa: BLE001 - après envoi, signaler tout résultat incertain sans exposer le contenu cloud
        resultat["erreur_relecture"] = type(exc).__name__
        resultat["suite"] = "Relecture impossible. Ne pas répéter. Relire get_pieces profils=true."
        return resultat
    resultat.update(trame_relue_ms=final.timestamp_ms, confirme=constate == attendu)
    if not resultat["confirme"] or not resultat["acquitte"]:
        resultat["suite"] = "Profils ou accusé à vérifier. Ne pas répéter. Relire get_pieces profils=true."
    return resultat
