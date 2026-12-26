"""Cartes Dreame fictives, préparation Tasshack réelle. Aucune session ni connexion."""

import json
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.types import (
    Area,
    Carpet,
    Line,
    MapData,
    MapImageDimensions,
    Point,
    Polygon,
    Segment,
)
from dreame_cli import maps

import zones


def rectangle(x, y, a, b, angle=None):
    return Area(x, y, a, y, a, b, x, b, angle)


@pytest.fixture
def rez(monkeypatch):
    plan = maps.SavedMap(2, "Niveau A", True, [maps.Room(2, "Salon", 0)], version=2)
    direct = MapData()
    direct.map_id, direct.saved_map_id, direct.saved_map_status, direct.version = 33, 2, 2, 2
    direct.new_map = direct.temporary_map = direct.empty_map = False
    direct.timestamp_ms = 500
    direct.dimensions = MapImageDimensions(-1150, -3000, 192, 158, 50)
    direct.charger_position = Point(4, 457, 269)
    direct.robot_position = Point(5, 459, 269)
    direct.segments = {2: Segment(2)}
    direct.no_go_areas = [rectangle(200, 2200, 700, 3000, 45)]
    direct.no_mopping_areas = [rectangle(-1850, 2000, -800, 3700)]
    direct.virtual_walls = [Line(650, 0, 990, 0), Line(2700, 1150, 2700, 2450)]
    direct.curtains = [Line(2035, 7959, 4137, 7976)]
    direct.passable_thresholds = [Line(-1200, 1800, 200, 1800)]
    direct.impassable_thresholds = [Line(1200, 6100, 2000, 6100)]
    direct.ramps = [rectangle(1000, 5100, 1200, 5600, 90)]
    direct.cliffs = [Line(-700, 0, -700, -800)]
    direct.carpets = [Carpet(1, -500, 2000, 700, 2000, 700, 3100, -500, 3100, 1, 7, tassel=[0, 0, 0, 0, 0])]
    direct.detected_carpets, direct.deleted_carpets = [], []
    direct.low_lying_areas = [Polygon(2, 10, 0, 20, 0, 20, 10, 10, 10, [10, 0, 20, 0, 20, 10, 10, 10], 0, 2)]
    sauvegarde = deepcopy(direct)
    sauvegarde.map_id = 2
    sauvegarde.dimensions = MapImageDimensions(-1400, -3200, 197, 162, 50)
    appels = []
    d = object()
    lecture = Mock(return_value=direct)
    cartes = Mock(return_value=sauvegarde)
    dates = Mock(side_effect=[{"updateDate": n} for n in (1, 2, 2, 3, 4)])
    monkeypatch.setattr(maps, "live_map", lecture)
    monkeypatch.setattr(maps, "map_data", cartes)
    monkeypatch.setattr(maps, "_cached_live_object", dates)
    gardes = {
        "avant_envoi": Mock(side_effect=lambda: appels.append("coordination")),
        "archiver": Mock(side_effect=lambda contenu: appels.append("copie") or "avant.json"),
        "envoyer": Mock(side_effect=lambda *args: appels.append("ordre")),
    }

    def modifier(**kw):
        return zones.modifier(d, plan, **(gardes | kw))

    def appliquer(**kw):
        version = modifier(**kw)["version"]
        return modifier(appliquer=True, version=version, **kw)

    return NS(
        d=d, plan=plan, direct=direct, sauvegarde=sauvegarde, appels=appels,
        lecture=lecture, cartes=cartes, dates=dates, modifier=modifier, appliquer=appliquer, **gardes,
    )


AJOUT = {"action": "ajouter", "type_zone": "mur", "coordonnees_mm": [810, 1200, 810, 1660]}


def test_lire_et_simuler_sans_toucher_au_plan(rez):
    avant = zones.lire(rez.d, rez.plan)
    assert avant["ecarts_avec_direct"] == []
    assert avant["zones"]["mur"][1] == {"numero": 2, "coordonnees_mm": [2700, 1150, 2700, 2450]}
    assert avant["zones"]["interdit"] == [{"numero": 1, "coordonnees_mm": [200, 2200, 700, 3000], "angle": 45}]
    assert avant["lecture_seule"]["tapis_dessines"][0]["ellipse"]
    assert avant["lecture_seule"]["zones_basses"][0]["masque"] == 2
    assert avant["cadre_mm"] == [-3200, -1400, 4900, 8450]
    r = rez.modifier(**AJOUT)
    assert r["simulation"] and not r["envoye"] and r["numero"] == 3 and r["avant"] is None
    assert r["apres"]["coordonnees_mm"] == AJOUT["coordonnees_mm"]
    assert zones.lire(rez.d, rez.plan) == avant
    assert not rez.appels
    rez.dates.assert_not_called()
    assert all(not c.kwargs for c in rez.lecture.call_args_list)


@pytest.mark.parametrize("type_zone,attribut,cle,champ", [
    ("mur", "virtual_walls", "vw", "line"),
    ("interdit", "no_go_areas", "vw", "rect"),
    ("sans_lavage", "no_mopping_areas", "vw", "mop"),
    ("rideau", "curtains", "curtain", "line"),
    ("seuil_franchissable", "passable_thresholds", "vws", "vwsl"),
    ("seuil_infranchissable", "impassable_thresholds", "vws", "npthrsd"),
    ("rampe", "ramps", "vws", "ramp"),
])
@pytest.mark.parametrize("action", ["ajouter", "modifier", "retirer"])
def test_transaction_une_seule_cible(rez, type_zone, attribut, cle, champ, action):
    attendus = {
        "vw": {
            "line": [[650, 0, 990, 0], [2700, 1150, 2700, 2450]],
            "rect": [[200, 2200, 700, 3000, 45]], "mop": [[-1850, 2000, -800, 3700]],
        },
        "vws": {
            "vwsl": [[-1200, 1800, 200, 1800]], "npthrsd": [[1200, 6100, 2000, 6100]],
            "ramp": [[1000, 5100, 1200, 5600, 90]],
        },
        "curtain": {"line": [[2035, 7959, 4137, 7976]]},
    }
    cible = attendus[cle][champ]
    avant = deepcopy(cible)
    kw = {"type_zone": type_zone, "action": action}
    indice = len(cible) if action == "ajouter" else 0
    if action != "ajouter":
        kw["numero"] = 1
    if action == "retirer":
        cible.pop(indice)
        nouveau = None
    else:
        xy = [1600, 2050, 2100, 2500]
        kw["coordonnees_mm"] = xy.copy()
        if action == "ajouter" and type_zone == "rampe":
            kw["angle"] = 270
            xy.append(270)
        if action == "modifier":
            xy.extend(cible[indice][4:])
        cible[indice:indice + 1] = [xy]
        nouveau = rectangle(*xy) if champ in ("rect", "mop", "ramp") else Line(*xy)

    def envoyer(*args):
        rez.appels.append("ordre")
        for m in (rez.sauvegarde, rez.direct):
            getattr(m, attribut)[indice:indice + 1] = [nouveau] if nouveau else []

    rez.envoyer.side_effect = envoyer
    r = rez.appliquer(**kw)
    assert r["envoye"] and r["acquitte"] and r["confirme"] and r["copie_locale"] == "avant.json"
    assert rez.appels == ["copie", "coordination", "ordre"]
    assert rez.archiver.call_args.args[0]["zones"][type_zone] == avant
    rez.envoyer.assert_called_once()
    d, siid, aiid, params = rez.envoyer.call_args.args
    assert d is rez.d and (siid, aiid) == (6, 2)
    assert len(params) == 1 and params[0]["piid"] == 4
    assert json.loads(params[0]["value"]) == {cle: attendus[cle]}
    assert [c.kwargs for c in rez.lecture.call_args_list] == [{}, {}, {"refresh": True}, {"refresh": True}]


@pytest.mark.parametrize("parametres", [
    {"type_zone": "tapis"}, {"type_zone": "zone_basse"}, {"type_zone": "rupture"},
    {"action": "effacer"}, {"action": "retirer"}, {"action": "retirer", "numero": 1},
    {"action": "modifier", "numero": True}, {"action": "modifier", "numero": 3},
    {"numero": 2}, {"angle": 90}, {"type_zone": "rampe"}, {"type_zone": "rampe", "angle": 360},
    {"coordonnees_mm": None}, {"coordonnees_mm": [600, 800, 1000]},
    {"coordonnees_mm": [True, 800, 1200, 1300]}, {"coordonnees_mm": [800.0, 900, 900, 990]},
    {"coordonnees_mm": [800, 2000, 800, 2000]}, {"coordonnees_mm": [600, 3200, 4901, 4800]},
    {"coordonnees_mm": [990, 0, 650, 0]}, {"coordonnees_mm": [-800, 450, 800, 450]},
    {"type_zone": "sans_lavage", "coordonnees_mm": [2200, 2200, 1400, 2600]},
    {"type_zone": "interdit", "coordonnees_mm": [-1000, 100, 1000, 1000]},
    {"type_zone": "interdit", "coordonnees_mm": [200, 300, 1600, 600], "angle": 0},
    {"type_zone": "rampe", "coordonnees_mm": [4200, 6900, 4800, 8200], "angle": 90},
])
def test_valeurs_invalides_et_geometrie(rez, parametres):
    if parametres.get("coordonnees_mm") == [200, 300, 1600, 600]:
        rez.direct.robot_position = Point(1650, 450)
    with pytest.raises(zones.ToolError):
        rez.modifier(**(AJOUT | parametres))
    assert not rez.appels


def test_aucune_reecriture_si_identique(rez):
    r = rez.appliquer(action="modifier", type_zone="interdit", numero=1, coordonnees_mm=[200, 2200, 700, 3000])
    assert not r["envoye"] and not r["changement"] and r["apres"]["angle"] == 45
    assert not rez.appels


@pytest.mark.parametrize("changement", [
    {"version": None}, {"appliquer": 1}, {"envoyer": None}, {"avant_envoi": None}, {"archiver": None},
    {"type_zone": "rideau"}, {"coordonnees_mm": [300, 2700, 2000, 3100]},
])
def test_version_et_gardes_obligatoires(rez, changement):
    v = rez.modifier(**AJOUT)["version"]
    with pytest.raises(zones.ToolError):
        rez.modifier(**(AJOUT | {"version": v, "appliquer": True} | changement))
    assert not rez.appels


@pytest.mark.parametrize("changer", [
    lambda r: setattr(r.plan, "current", False),
    lambda r: setattr(r.direct, "saved_map_id", 4),
    lambda r: setattr(r.direct, "new_map", True),
    lambda r: setattr(r.direct, "temporary_map", True),
    lambda r: setattr(r.direct, "empty_map", True),
    lambda r: setattr(r.direct, "saved_map_status", 1),
    lambda r: setattr(r.sauvegarde, "version", 1),
    lambda r: setattr(r.sauvegarde, "map_id", 4),
    lambda r: setattr(r.sauvegarde, "no_mopping_areas", None),
    lambda r: setattr(r.direct, "no_go_areas", []),
    lambda r: setattr(r.sauvegarde.no_go_areas[0], "x1", 900),
    lambda r: setattr(r.sauvegarde, "curtains", []),
    lambda r: setattr(r.sauvegarde.carpets[0], "carpet_type", 5),
])
def test_refus_si_carte_ou_autre_couche_modifiee(rez, changer):
    v = rez.modifier(**AJOUT)["version"]
    changer(rez)
    with pytest.raises(zones.ToolError):
        rez.modifier(**AJOUT, version=v, appliquer=True)
    assert not rez.appels


@pytest.mark.parametrize("moment", ["avant", "apres"])
@pytest.mark.parametrize("defaut", ["publication", "date", "expiration", "ecart", "autre_couche", "carte"])
def test_conflit_ou_relecture_impossible(rez, moment, defaut):
    avant = moment == "avant"
    v = rez.modifier(**AJOUT)["version"]
    relu = deepcopy(rez.direct)
    sauvegarde = deepcopy(rez.sauvegarde)
    if not avant:
        relu.virtual_walls.append(Line(*AJOUT["coordonnees_mm"]))
        sauvegarde.virtual_walls.append(Line(*AJOUT["coordonnees_mm"]))
    if defaut == "publication":
        rez.dates.side_effect = [{"updateDate": n} for n in ([1, 1] if avant else [1, 2, 2, 3, 3])]
    if defaut == "date":
        relu.timestamp_ms -= 1
    if defaut == "expiration":
        relu = maps.LiveMapStale("détails privés")
    if defaut == "ecart":
        relu.no_go_areas = []
    if defaut == "autre_couche":
        sauvegarde.curtains = []
    if defaut == "carte":
        relu.saved_map_id = 4
    rez.lecture.side_effect = [rez.direct] * (1 if avant else 2) + [relu]
    rez.cartes.side_effect = [rez.sauvegarde] * (1 if avant else 3) + [sauvegarde]
    if avant:
        with pytest.raises(zones.ToolError):
            rez.modifier(**AJOUT, version=v, appliquer=True)
        assert not rez.appels
    else:
        r = rez.modifier(**AJOUT, version=v, appliquer=True)
        assert r["envoye"] and not r["confirme"] and "Ne pas répéter" in r["suite"]
        assert "détails privés" not in str(r)
        rez.envoyer.assert_called_once()


@pytest.mark.parametrize("defaut", ["copie", "coordination", "publication", "ordre"])
def test_controles_de_derniere_seconde(rez, defaut):
    if defaut == "copie":
        rez.archiver.side_effect = lambda _etat: None
    elif defaut == "coordination":
        rez.avant_envoi.side_effect = zones.ToolError("Visite en cours")
    elif defaut == "publication":
        rez.dates.side_effect = [{"updateDate": n} for n in (1, 2, 3)]
    else:
        rez.envoyer.side_effect = zones.ToolError("Réponse incertaine")
        resultat = rez.appliquer(**AJOUT)
        assert resultat["envoye"] and not resultat["acquitte"] and not resultat["confirme"]
        assert resultat["copie_locale"] == "avant.json" and "get_zones" in resultat["suite"]
        assert rez.envoyer.call_count == 1 and rez.lecture.call_count == 4
        return
    with pytest.raises(zones.ToolError):
        rez.appliquer(**AJOUT)
    assert not rez.envoyer.called


@pytest.mark.parametrize("type_zone,cible,famille,ancien,nouveau", [
    ("interdit", "sans_lavage", "vw", "rect", "mop"),
    ("sans_lavage", "interdit", "vw", "mop", "rect"),
    ("seuil_franchissable", "seuil_infranchissable", "vws", "vwsl", "npthrsd"),
    ("seuil_infranchissable", "seuil_franchissable", "vws", "npthrsd", "vwsl"),
])
def test_conversion_sans_fenetre_entre_retrait_et_ajout(rez, type_zone, cible, famille, ancien, nouveau):
    def convertir(*args):
        for m in (rez.direct, rez.sauvegarde):
            objet = getattr(m, zones.COUCHES[type_zone]).pop()
            getattr(m, zones.COUCHES[cible]).append(objet)

    rez.envoyer.side_effect = convertir
    r = rez.appliquer(action="convertir", type_zone=type_zone, numero=1)
    assert r["confirme"] and r["changement"] and r["type_apres"] == cible
    assert r["apres"] == dict(r["avant"], numero=2)
    rez.envoyer.assert_called_once()
    paquet = json.loads(rez.envoyer.call_args.args[3][0]["value"])
    assert set(paquet) == {famille}
    archive = rez.archiver.call_args.args[0]["zones"]
    assert paquet[famille][ancien] == []
    assert paquet[famille][nouveau] == archive[cible] + archive[type_zone]


def test_conversion_incompatible_et_doublon(rez):
    with pytest.raises(zones.ToolError):
        rez.modifier(action="convertir", type_zone="mur", numero=1)
    for m in (rez.sauvegarde, rez.direct):
        m.no_mopping_areas.append(m.no_go_areas[0])
    with pytest.raises(zones.ToolError, match="déjà"):
        rez.modifier(action="convertir", type_zone="interdit", numero=1)
    assert not rez.appels


def test_carte_enregistree_modifiee_apres_archivage(rez):
    rez.avant_envoi.side_effect = lambda: rez.sauvegarde.no_go_areas.pop()
    with pytest.raises(zones.ToolError, match="Plan enregistré modifié"):
        rez.appliquer(**AJOUT)
    rez.envoyer.assert_not_called()


@pytest.mark.parametrize("parametres", [
    {"type_zone": "rampe", "coordonnees_mm": [-1250, -600, -500, -400], "angle": 0},
    {"type_zone": "rampe", "coordonnees_mm": [-950, -850, -750, 100], "angle": 90},
    {"type_zone": "seuil_franchissable", "coordonnees_mm": [-1000, -800, -600, 0]},
])
def test_refus_franchissement_rupture(rez, parametres):
    with pytest.raises(zones.ToolError, match="rupture"):
        rez.modifier(action="ajouter", **parametres)
    assert not rez.appels


def test_ligne_passe_au_dela_de_la_rupture(rez):
    r = rez.modifier(
        action="ajouter", type_zone="seuil_franchissable", coordonnees_mm=[-1000, -800, -600, 400],
    )
    assert r["simulation"] and not rez.appels


def test_contact_exact_en_bout_de_seuil_oblique(rez):
    rez.direct.cliffs = [Line(350, 0, -200, 100)]
    with pytest.raises(zones.ToolError, match="rupture"):
        rez.modifier(
            action="ajouter", type_zone="seuil_franchissable", coordonnees_mm=[-300, 500, 350, 0],
        )
    assert not rez.appels
