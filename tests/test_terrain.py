"""Rejeu sur grilles synthétiques, sans robot, fichiers privés ni réseau."""

from types import SimpleNamespace as NS

import numpy as np
import pytest
from dreame_cli.maps import Room, SavedMap
from dreame_cli.mcp_server import ToolError

import terrain as t


def plan():
    m = NS(
        map_id=2,
        dimensions=NS(left=-600, top=-600, width=24, height=24, grid_size=50),
        pixel_type=np.full((24, 24), 5),
        hidden_segments=[],
        segments={5: NS(x=0, y=0)},
        charger_position=None,
    )
    etage = SavedMap(2, "Niveau A", True, [Room(5, "Kitchen", 4), Room(6, "Atelier", 0)])
    return m, etage


def test_resoudre_sans_confondre_les_etages_et_masques():
    m, e = plan()
    assert t.piece(e, "cuisine").id == t.piece(e, "Kitchen").id == 5
    assert t.piece(e, "atelier").id == 6
    e.rooms.append(Room(4, "ATELIER", 6))
    with pytest.raises(ToolError):
        t.piece(e, "atelier")
    e.rooms[0].hidden = True
    with pytest.raises(ToolError):
        t.piece(e, "5")


def test_choix_ancien_trajet_et_mobilier():
    m, e = plan()
    m.saved_furnitures = {1: NS(x=200, y=0, width=400, height=600)}
    visites = [
        {"carte": 2, "passage": 1, "trajet_mm": [[0, 0], [-300, 0], [-300, 0]]},
        {"carte": 4, "passage": 2, "trajet_mm": [[-250, 0]]},
    ]
    rep = t.reperes(m, e, visites, None)[5]
    assert (rep["x_mm"], rep["y_mm"]) == (-275, 25)
    assert rep["passages_distincts"] == 1
    assert rep["degagement_mm"] >= 175
    assert 6 not in t.reperes(m, e, visites, None)
    m.virtual_walls = [NS(x0=-300, y0=-550, x1=-300, y1=550)]
    assert 5 not in t.reperes(m, e, visites, None)


def test_ne_pas_inventer_de_destination():
    m, e = plan()
    visites = [{"carte": 2, "passage": 3, "trajet_mm": [[0, 0], [-10000, 50]]}]
    assert not t.reperes(m, e, [], None)
    m.hidden_segments = [5]
    assert not t.reperes(m, e, visites, None)
    m.hidden_segments = []
    m.pixel_type[13, :] = 105
    assert not t.reperes(m, e, visites, None)
    m.pixel_type[13, :] = 5
    m.no_go_areas = [NS(x0=-50, x1=50, x2=50, x3=-50, y0=-50, y1=-50, y2=50, y3=50)]
    assert not t.reperes(m, e, visites, None)
    m.no_go_areas = []
    m.cliffs = [NS(x0=-400, y0=0, x1=400, y1=0)]
    assert not t.reperes(m, e, visites, None)


@pytest.mark.parametrize("pas,origine,mur", [(50, -600, 255), (25, -210, 101), (100, -925, 251)])
def test_mur_reprojete_depuis_la_carte_en_direct(pas, origine, mur):
    m, e = plan()
    visites = [{"carte": 2, "passage": 1, "trajet_mm": [[25, 25]]}]
    direct = NS(
        saved_map_id=2,
        dimensions=NS(left=origine, top=origine, grid_size=pas),
        pixel_type=np.full((24, 24), 254),
    )
    assert 5 in t.reperes(m, e, visites, direct)
    i = (25 - origine) // pas
    direct.pixel_type[i, i] = mur
    libre = t._libre(m, direct)
    assert not libre[12, 12] and libre[5, 5]
    assert not t.reperes(m, e, visites, direct)


def test_croiser_obstacles_laser_de_la_bonne_carte():
    m, e = plan()
    visites = [{"carte": 2, "passage": 3, "trajet_mm": [[0, 0]]}]
    direct = NS(saved_map_id=2, laser_obstacles={1: NS(x=25, y=25)})
    assert not t.reperes(m, e, visites, direct)
    direct.saved_map_id = 4
    with pytest.raises(ToolError):
        t.reperes(m, e, visites, direct)


def test_signaux_meme_passage_et_etage():
    item = {"piece_id": 5, "categorie": "WIRE", "x_mm": 0, "y_mm": 0, "id": "1"}
    v = [
        {"carte": 2, "passage": 13, "observations": [item, dict(item, x_mm=50)]},
        {"carte": 2, "passage": 12, "observations": [dict(item, x_mm=80)]},
        {"carte": 4, "passage": 11, "observations": [item]},
        {"carte": 2, "passage": 10, "observations": [dict(item, piece_id=6)]},
    ]
    b = t.recurrences(v, 2)
    assert len(b) == 1 and b[0]["passages"] == [13, 12]
    assert b[0]["categorie"] == "WIRE"


def test_presence_cuisine_fin_et_retour_sont_distincts():
    plan_cuisine, _ = plan()
    trajet = {"carte_id": 2, "piece_id": 5, "x_mm": 25, "y_mm": 25, "depart_ms": 1000}
    direct = NS(
        saved_map_id=2,
        timestamp_ms=1010,
        robot_position=NS(x=11, y=14, a=30),
        charger_position=NS(x=-400, y=-400, a=0),
    )
    pret = dict(state="idle", task="completed", status="standby", charging="not_charging", error="no_error")

    def lire(v=pret):
        return t.evaluer(trajet, plan_cuisine, direct, v, 0)

    assert lire()["piece_atteinte"] and lire()["cible_sous_robot"]
    assert not lire()["retour_confirme"]
    assert not t.evaluer(trajet, plan_cuisine, direct, pret, 1)["piece_atteinte"]
    for cas in [
        dict(task="cruising_point"),
        dict(task="cruising_point_paused"),
        dict(state="returning"),
        dict(charging="charging"),
        dict(error="drop"),
    ]:
        assert not lire({**pret, **cas})["piece_atteinte"]
    direct.robot_position.x = 400
    assert lire()["piece_atteinte"] and not lire()["cible_sous_robot"]
    direct.timestamp_ms = 999
    assert not lire()["piece_atteinte"]
    direct.timestamp_ms = 1090
    direct.saved_map_id = 4
    assert not lire()["piece_atteinte"]
    direct.saved_map_id = 2
    direct.robot_position = direct.charger_position
    assert not lire()["piece_atteinte"]
    assert lire(dict(pret, state="drying", charging="charging"))["retour_confirme"]
    direct.robot_position = None
    assert not lire(dict(pret, state="drying", charging="charging"))["retour_confirme"]


def test_contours_2d_ignore_les_sols_et_les_codes_speciaux():
    m, _ = plan()
    m.pixel_type[:5, 0] = [0, 105, 255, 250, 254]
    nombre, ply = t.contours(m)
    assert nombre == 2
    assert b"element vertex 2" in ply
    assert ply.decode().split("end_header\n")[1].splitlines() == [
        "-0.52500 -0.57500 0 5",
        "-0.47500 -0.57500 0 0",
    ]


def test_cadrage_canape_interstice_et_table_basse():
    # Scène inventée dans une grille carrée, meuble occulté par la table.
    m, e = plan()
    m.dimensions = NS(left=0, top=0, width=120, height=120, grid_size=50)
    m.pixel_type = np.full((120, 120), 5)
    m.pixel_type[30:46, 40:80] = 0
    m.pixel_type[38, 60] = 105
    canape = NS(type=NS(name="TWO_SEAT_SOFA"), segment_id=5, x=1900, y=3000, width=800, height=2000)
    table = NS(type=NS(name="COFFEE_TABLE"), segment_id=5, x=3000, y=3000, width=600, height=800)
    m.saved_furnitures = {1: canape, 2: table}
    vue = t._libre(m, None, cible=canape)
    assert not t.viser(m, vue, 3800, 3000, canape.x, canape.y)
    assert not t._libre(m, None)[t.indices(m, canape.x, canape.y)]
    visite = {"passage": 7, "carte": 2, "trajet_mm": [[3800, 3000], [3025, 4125], [2525, 3025]]}
    r = t.cadrage(m, e, [visite], None, "canapé")
    assert r["options"][0]["y_mm"] == 4125 and r["options"][0]["x_mm"] == 3025
    assert r["options"][0]["lignes_degagees_sur_3"] == 3
    assert len(r["options"]) == 1
    with pytest.raises(ToolError):
        t.cadrage(m, e, [visite], None, "lit")


def test_retour_charge_et_sechage_du_sac():
    m, _ = plan()
    position = NS(x=0, y=300, a=90)
    direct = NS(
        saved_map_id=2, timestamp_ms=1700000100000, robot_position=position, charger_position=position
    )
    objectif = {"carte_id": 2, "piece_id": 5, "depart_ms": 1700000000000, "x_mm": 300, "y_mm": 300}
    etat = {
        "task": "completed",
        "state": "dust_bag_drying",
        "status": "charging",
        "charging": "charging",
        "error": "no_error",
    }
    assert t.evaluer(objectif, m, direct, etat, 0)["retour_confirme"]
    etat["charging"] = "not_charging"
    assert not t.evaluer(objectif, m, direct, etat, 0)["retour_confirme"]


def test_position_nulle_pendant_relocalisation():
    point = NS(x=0, y=0, a=0)
    assert t.position_robot(point) is None
    point.a = 95
    assert t.position_robot(point) is point
    point.y, point.a = 300, 0
    assert t.position_robot(point) is point


def test_plan_de_la_maison_a_un_ancrage_et_refuse_une_autre_carte():
    portes = [[900, 0, 100, 0], [500, 500, 500, 1500], [0, 500, 1000, 500]]
    info = {"carte_id": 2, "portes": portes}
    r = t.repere_maison(info)
    assert r["zones_xy_mm"]["Atelier"][0] == [500, 0]
    assert [m["ecart_mm"] for m in r["controles"]] == [100.0, 50.0]
    portes[1][0] += 50
    assert not t.repere_maison(info)["disponible"]
    assert not t.repere_maison({"carte_id": 8})["disponible"]
    etage = t.repere_maison({"carte_id": 4, "portes": [[0, 100, 0, 900]]})
    assert etage["niveau_mm"] == 3000 and etage["controles"] == []


def test_cadre_plus_large_ne_devient_pas_un_obstacle():
    a = plan()[0]
    a.saved_map_id = 2
    b = plan()[0]
    b.saved_map_id = 2
    b.dimensions.top -= 250
    b.pixel_type = np.pad(a.pixel_type, ((0, 0), (5, 0)), constant_values=255)
    b.pixel_type[8, 16] = 255
    c, pts = t.comparer_grilles(a, b)
    assert c == {
        "communes": 576,
        "modifiees_sur_partie_commune": 1,
        "ajoutees_au_cadre": 120,
        "sorties_du_cadre": 0,
        "meme_cadre": False,
    }
    assert pts == [[-175, -25, 5, 255]]
    retour, inv = t.comparer_grilles(b, a)
    assert retour["sorties_du_cadre"] == 120 and inv == [[-175, -25, 255, 5]]
    b.dimensions.top += 1
    assert t.comparer_grilles(a, b) == (None, None)
    b.dimensions.top += 249
    b.dimensions.left += 1200
    assert t.comparer_grilles(a, b) == (None, None)
    b.dimensions.left -= 1200
    b.map_id = 1
    assert t.comparer_grilles(a, b) == (None, None)
