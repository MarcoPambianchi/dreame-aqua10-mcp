"""Lecture du lavage déclaré. Une trace de passage ne garantit pas le débit d'eau."""

from collections import Counter

import numpy as np
from dreame.types import DreameVacuumCleaningMode as Mode
from dreame.types import DreameVacuumSecondCleaning as Deuxieme
from dreame.types import MapPixelType, ObstacleReason
from dreame_cli.mcp_server import ToolError

import terrain


import configuration

AVEC_EAU = {Mode.MOPPING, Mode.SWEEPING_AND_MOPPING, Mode.MOPPING_AFTER_SWEEPING}


def sol(carte, piece):
    if piece.hidden:
        return "masquée"
    for s in configuration.maison().sols:
        if (carte.map_id, piece.id) != (s.carte_id, s.piece_id):
            continue
        if (terrain.normal(carte.name), terrain.normal(piece.name)) != (
            terrain.normal(s.carte), terrain.normal(s.piece)
        ):
            return "inconnu"
        # Un changement de matériau dans l'application invalide l'autorisation.
        matiere = getattr(piece, "floor_material", None)
        if s.sol == "carrelage" and matiere not in (None, 2):
            return "parquet" if matiere == 1 else "inconnu"
        return s.sol
    return "inconnu"


def niveau_eau(carte, piece, niveau_actuel, demande):
    """Trois paliers pour la commande de mission. Aucune écriture du réglage 1 à 32."""
    if piece.hidden or demande not in ("selon_sol", "haute", "moyenne", "basse"):
        raise ToolError("Pièce masquée ou niveau d’eau inconnu.")
    carrelage = sol(carte, piece) == "carrelage"
    if demande == "haute" and not carrelage:
        raise ToolError(
            "Eau haute réservée aux pièces explicitement configurées comme carrelées. Sur parquet, préférer aspiration=turbo."
        )
    if demande == "basse":
        return 1
    if carrelage:
        return 2 if demande == "moyenne" else 3
    if type(niveau_actuel) is not int or niveau_actuel not in (1, 2, 3):
        raise ToolError("Impossible de vérifier le niveau d’eau actuel pour ce sol.")
    return min(niveau_actuel, 2)


def selection_profils(active, pieces, natifs):
    """Reprendre un profil natif seulement si l’on peut valider le détail de chaque pièce."""
    selection = []
    for r in pieces:
        v = natifs.get(r.id, {})
        if not (
            all(type(v.get(k)) is int for k in ("mode", "niveau_eau", "aspiration", "passages", "humidite"))
            and v.get("niveau_eau") in (1, 2, 3)
            and v.get("mode") in (0, 1, 2, 3)
            and v.get("passages") in (1, 2, 3)
            and v.get("aspiration") in (0, 1, 2, 3)
            and 1 <= v["humidite"] <= 32
        ):
            raise ToolError("Profil de pièce incomplet. Voir get_pieces profils=true.")
        # Le pilote de ce modèle classe les profils fins de 6 à 26 au palier moyen.
        # l’utilisateur peut enregistrer 21 sur parquet. Ne pas modifier son profil.
        if sol(active, r) != "carrelage" and (v["niveau_eau"] > 2 or v["humidite"] > 26):
            raise ToolError("Profil trop humide pour le parquet ou un sol non confirmé. Aucun ordre envoyé.")
        selection.append([r.id, v["passages"], v["aspiration"], v["niveau_eau"], 1])
    return selection


def verifier_profil(v):
    if v.customized_cleaning or v.cleangenius_cleaning:
        raise ToolError(
            "Un profil ou CleanGenius peut remplacer la consigne. Lire get_pieces profils=true. Pour reprendre le profil personnalisé actif, utiliser nettoyer avec profil_dreame=true."
        )


def verifier_eau(hd, repasser=True):
    v = hd.status
    if v.cleaning_mode not in AVEC_EAU:
        raise ToolError("Le mode ne prévoit pas de lavage à l’eau. Vérifier le mode dans Dreamehome.")
    if not v.water_tank_or_mop_installed or any(
        code != 0 for code in (v.low_water_warning, v.clean_water_tank_status, v.dirty_water_tank_status)
    ):
        raise ToolError("Rouleau, eau ou réservoir non confirmé. Voir get_station.")
    verifier_profil(v)
    if repasser and v.auto_recleaning != Deuxieme.IN_ALL_MODES:
        raise ToolError("Le second nettoyage automatique tous modes n’est pas actif. Réglages conservés.")
    if v.suction_level.value < 0:
        raise ToolError("Réglage d’aspiration inconnu.")
    return {
        "mode": v.cleaning_mode.name,
        "aspiration": v.suction_level.name,
        "trajet": v.cleaning_route.name,
        "repassage_dreame": v.auto_recleaning.name,
        "relavage_rouleau": v.auto_rewashing.name,
        "humide": True,
        "reservoirs_sans_alerte": True,
    }


def meta(h):
    return {
        "methode": getattr(getattr(h, "cleanup_method", None), "name", None),
        "second_passage": getattr(h, "second_cleaning", None),
        "groupe": getattr(h, "multiple_cleaning_time", None),
        "code_second_lavage": getattr(h, "second_mopping", None),
        "statut": getattr(getattr(h, "cleaning_status", None), "name", None),
    }


def origine(m):
    """La trame distingue les départs programmés mais elle ne nomme pas l'utilisateur."""
    nom = getattr(getattr(m, "startup_method", None), "name", None)
    return {
        "declenchement": nom,
        "programme": nom == "SCHEDULED_ACTIVATION"
        if nom in ("BY_BUTTON", "THROUGH_APP", "SCHEDULED_ACTIVATION", "THROUGH_VOICE") else None,
        "fin": getattr(getattr(m, "task_end_type", None), "name", None),
        "methode_carte": getattr(getattr(m, "cleanup_method", None), "name", None),
    }


def troncons(m):
    """Index à partir de zéro. Une balise de mode commence un nouveau trait, L poursuit le précédent."""
    resultat = []
    for i, p in enumerate(m.path or []):
        code = getattr(getattr(p, "path_type", None), "value", None)
        if not resultat or code != "L":
            resultat.append({"debut": i, "mode": code if code in ("W", "M", "S") else "?", "points": 0})
        resultat[-1]["points"] += 1
    return resultat


def consignes(etape, profil):
    """Distinguer les réglages de départ, leurs changements et le profil actuel."""
    debut = {
        "humidite": etape.get("wetness_level"), "passages": etape.get("cleaning_times"),
        "aspiration": etape.get("suction_level"), "mode": etape.get("cleaning_mode"),
    }
    fin = debut.copy()
    changements = []
    champs = {
        "suction_power_set": "aspiration",
        "max_suction_power": "aspiration_maximale",
        "mop_humidity_adjusted": "humidite",
        "cleaning_mode_switched": "mode",
    }
    for e in etape.get("events", []):
        champ = champs.get(e.get("action"))
        val = e.get("value")
        if champ and val is not None and e.get("completed") is True:
            fin[champ] = val
            changements.append({"champ": champ, "valeur": val, "date_ms": e.get("timestamp")})
    rep = {"au_debut": debut, "modifications": changements, "dernieres_consignes_connues": fin}
    if profil:
        ecarts = {}
        for champ in ("humidite", "passages", "aspiration", "mode"):
            actuel = profil.get(champ)
            if champ in ("aspiration", "mode") and type(actuel) is int:
                valeurs = ("quiet","standard","strong","turbo") if champ == "aspiration" else (
                    "sweeping","mopping","sweeping_and_mopping","mopping_after_sweeping"
                )
                actuel = valeurs[actuel] if 0 <= actuel < len(valeurs) else None
            if actuel is not None and fin[champ] is not None and fin[champ] != actuel:
                ecarts[champ] = {"journal": fin[champ], "aujourdhui": actuel}
        rep["ecarts_avec_profil_actuel"] = ecarts
    return rep


def annoter(h, m):
    m.second_cleaning = bool(getattr(h, "second_cleaning", False))
    if m.cleaning_map_data:
        m.cleaning_map_data.second_cleaning = m.second_cleaning


def trajets(m):
    """Le mode reste applicable aux L suivants. Le décodeur l'utilise ainsi pour le rendu."""
    points = {}
    mode = "?"
    for p in m.path or []:
        genre = getattr(getattr(p, "path_type", None), "value", None)
        if genre != "L":
            mode = genre if genre in ("W", "M", "S") else "?"
        piece = terrain.piece_en(m, p.x, p.y)
        if piece and 0 < piece < 64:
            points.setdefault(str(piece), Counter())[mode] += 1
    return {piece: dict(c) for piece, c in points.items()}


def grille_sol(m, couche):
    """Conserver les codes avant tout rendu. Sans même repère, renoncer à la comparaison."""
    if couche is None:
        return None
    d = m.dimensions
    if any(
        getattr(d, k) != getattr(couche.dimensions, k)
        for k in ("left", "top", "grid_size", "width", "height")
    ):
        return None
    if any(np.shape(x.pixel_type) != (d.width, d.height) for x in (m, couche)):
        return None
    return {
        "origine_mm": [d.left, d.top],
        "pas_mm": d.grid_size,
        "piece": np.asarray(m.pixel_type).tolist(),
        "code": np.asarray(couche.pixel_type).tolist(),
    }


def comparer(vues, reprise, piece):
    """Reprojeter les seuls anciens 250, sur la même pièce d'un couple explicitement lié."""
    b = reprise.get("grille_sol")
    if not b or reprise.get("second_passage") != 1 or not reprise.get("groupe"):
        return None
    candidats = [
        p
        for p in vues
        if p.get("carte") == reprise["carte"]
        and p.get("groupe") == reprise["groupe"]
        and p["passage"] < reprise["passage"]
        and p.get("second_passage") == 0
    ]
    if len(candidats) != 1 or not (a := candidats[0].get("grille_sol")):
        return None
    pas = a["pas_mm"]
    diff = np.subtract(a["origine_mm"], b["origine_mm"])
    if not pas or pas != b["pas_mm"] or np.any(diff % pas):
        return None
    sale = MapPixelType.DIRTY_AREA.value
    x, y = np.where((np.asarray(a["piece"]) == piece) & (np.asarray(a["code"]) == sale))
    if not len(x):
        return None
    i, j = (x + int(diff[0] // pas), y + int(diff[1] // pas))
    rooms = np.asarray(b["piece"])
    ok = (i >= 0) & (i < rooms.shape[0]) & (j >= 0) & (j < rooms.shape[1])
    ij = (i[ok], j[ok])
    seg = rooms[ij]
    codes = np.asarray(b["code"])[ij][seg == piece]
    mur = int(np.count_nonzero(seg == 255))
    resultat = {
        "passage_initial": candidats[0]["passage"],
        "pas_mm": pas,
        "marquees_initialement": len(x),
        "vers_249": int(np.count_nonzero(codes == 249)),
        "encore_250": int(np.count_nonzero(codes == sale)),
        "devenues_mur": mur,
        "hors_piece_ou_cadre": len(x) - len(codes) - mur,
    }
    resultat["sans_marque"] = len(codes) - resultat["vers_249"] - resultat["encore_250"]
    return resultat


def journal(v, piece):
    signaux = v.get("signaux") or {}
    progression = signaux.get("progression") or {}
    etapes = [s for s in progression.get("steps", []) if s.get("segment_id") == piece]
    evts = [e for s in etapes for e in s.get("events", [])]
    return {
        "etapes_piece": etapes,
        "alertes_rouleau_sale_ms": [
            e["timestamp"]
            for e in evts
            if e.get("action") == "dirty_mop_detected" and e.get("timestamp") is not None
        ],
        "relavages_automatiques_ms": [
            stamp
            for e in evts
            for detail in (e.get("details") or [])
            if detail.get("type") == "auto_mop_rewashing"
            and (stamp := detail.get("timestamp", e.get("timestamp"))) is not None
        ],
        "lavages_rouleau_mission": signaux.get("bilan", {}).get("lavages_rouleau"),
        "vidages_poussiere_mission": signaux.get("bilan", {}).get("vidages_poussiere"),
    }


def bilan(vues, carte, piece, profil=None):
    sorties = []
    for v in sorted(vues, key=lambda h: h["passage"], reverse=True):
        if v["carte"] != carte:
            continue
        points = v["modes_par_piece"].get(str(piece), {})
        cible = any(k in (v.get("pieces_nettoyees") or ()) for k in (piece, str(piece)))
        refus = v.get("pieces_bloquees") or {}
        bloque = piece in refus or str(piece) in refus
        detail = refus.get(piece, refus.get(str(piece))) if isinstance(refus, dict) else None
        raison = ObstacleReason._value2member_map_.get(detail[0]) if detail else None
        suivi = journal(v, piece)
        salete = v.get("salete")
        marques = salete["cellules_par_piece"].get(str(piece), 0) if salete is not None else None
        recolorees = (
            salete["code_249_par_piece"].get(str(piece), 0)
            if salete and "code_249_par_piece" in salete
            else None
        )
        categories = [
            o["categorie"] for o in v["observations"] if o.get("piece_id") == piece and o.get("categorie")
        ]
        taches = [t for t in categories if "STAIN" in t]
        particules = [
            t
            for t in categories
            if t in {"HAIR", "CLEANED_HAIR", "LARGE_PARTICLES", "CLEANED_LARGE_PARTICLES"}
        ]
        if not (
            points
            or cible
            or bloque
            or marques
            or recolorees
            or taches
            or particules
            or suivi["etapes_piece"]
        ):
            continue
        sorties.append(
            {
                "debut": v["debut"],
                "passage": v["passage"],
                "origine": v.get("origine"),
                "methode": v.get("methode"),
                "reglages_par_etape": [consignes(e, profil) for e in suivi["etapes_piece"]],
                "termine": v["termine"],
                "groupe": v["groupe"],
                "second_passage": v["second_passage"],
                "piece_declaree_nettoyee": cible if v.get("pieces_nettoyees") is not None else None,
                "blocage_signale": bloque,
                "motif_blocage": raison.name if raison is not None else None,
                **suivi,
                "points_par_mode": points,
                "points_avec_lavage": points.get("M", 0) + points.get("W", 0),
                "marques_sur_carte": marques,
                "cellules_code_249": recolorees,
                "reprise_comparee": comparer(vues, v, piece),
                "categories_taches": taches,
                "categories_particules": particules,
                "lecture": "Aucune couche de saleté."
                if marques is None
                else "Second passage, le pilote peut recolorer les marques. Les comptes utilisent les codes d’origine."
                if v["second_passage"]
                else "Marques historiques, état final inconnu.",
            }
        )
    return sorties
