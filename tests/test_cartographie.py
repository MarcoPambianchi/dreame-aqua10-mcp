"""Grille de test et doublures de transport. Aucune commande sur l'appareil."""

import json
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from dreame_cli import maps

import cartographie as c


@pytest.fixture
def rez(monkeypatch):
    plan = maps.SavedMap(
        2,
        "Niveau A",
        True,
        [
            maps.Room(1, "Balcon", 7, hidden=True, floor_material=2),
            maps.Room(
                2, "Living Room", 1, neighbors=[3], floor_material=1, floor_direction=0
            ),
            maps.Room(3, "Cuisine", 0, neighbors=[2], floor_material=2),
        ],
        dock_room=3,
        order=[2, 3],
        version=2,
    )
    haut = maps.SavedMap(
        4,
        "Etage B",
        False,
        [maps.Room(1, "Entrée", 0, floor_material=1, floor_direction=90)],
        version=2,
    )

    def grille(p):
        a = np.zeros((10, 10), dtype="uint8")
        a[1:4, 1:9] = 2
        a[5:9, 1:9] = 3
        return NS(
            version=2,
            map_id=p.map_id,
            saved_map_status=2,
            new_map=False,
            temporary_map=False,
            empty_map=False,
            saved_map_id=p.map_id,
            timestamp_ms=123,
            dimensions=NS(grid_size=50, width=10, height=10, left=-100, top=-100),
            pixel_type=a,
            segments={
                r.id: NS(
                    visibility=not r.hidden,
                    name=r.name,
                    type=r.type,
                    index=0,
                    custom_name=None,
                    unique_id=str(r.id * 11),
                    floor_material=r.floor_material,
                    floor_material_direction=r.floor_direction,
                )
                for r in p.rooms
            },
            cleaning_sequence={"2": 1, "3": 2},
        )

    m = grille(plan)
    plans = ([plan, haut], {2: m, 4: grille(haut)})
    direct = deepcopy(m)
    direct.map_id = 33
    cap = NS(
        segment_visibility=True,
        floor_material_edit=True,
        multi_segment_floor_material=True,
        floor_direction_cleaning=True,
        carpet_type=True,
        carpet_material=True,
        multi_floor_map=True,
        cleaning_sequence_v2=True,
        map_v2=False,
    )
    hd = NS(capability=cap, status=NS(multi_map=True))
    lire = Mock(return_value=direct)
    fetch = Mock(return_value=plans)
    pub = Mock(side_effect=[{"updateDate": v} for v in (10, 11, 11)])
    monkeypatch.setattr(maps, "live_map", lire)
    monkeypatch.setattr(maps, "fetch_with_data", fetch)
    monkeypatch.setattr(maps, "_cached_live_object", pub)
    d = object()
    gardes = {
        "avant_envoi": Mock(return_value=None),
        "envoyer": Mock(),
        "archiver": Mock(return_value="avant-carte.json"),
    }

    def editer(action, carte="Niveau A", **kw):
        return c.modifier(d, hd, carte, action, **(gardes | kw))

    def appliquer(action, **kw):
        v = editer(action, **kw)["version"]
        return editer(action, version=v, appliquer=True, **kw)

    return NS(
        editer=editer,
        appliquer=appliquer,
        plan=plan,
        haut=haut,
        m=m,
        hd=hd,
        plans=plans,
        direct=direct,
        lire=lire,
        fetch=fetch,
        pub=pub,
        **gardes,
    )


CAS = [
    (
        "ordre",
        {"pieces": ["Cuisine", "salon"]},
        {"cleanareaorder": [{"3": 1}, {"2": 2}]},
    ),
    (
        "renommer_piece",
        {"piece": "Salon", "nom": "Salon"},
        {
            "nsr": {"2": {"type": 0, "index": 0, "name": "U2Fsb24=", "roomID": "22"}},
            "mapid": 33,
        },
    ),
    (
        "renommer_carte",
        {"nom": "Niveau A inférieur"},
        {"nrism": {"2": {"name": "Niveau A inférieur"}}},
    ),
    ("rotation", {"angle": 90}, {"smra": {"2": {"ra": 90}}}),
    (
        "sol",
        {"piece": "Cuisine", "matiere": "parquet", "direction": 90},
        {
            "nsm": {
                "1": {"material": 2},
                "2": {"material": 1, "direction": 0},
                "3": {"material": 1, "direction": 90},
            },
            "mapid": 2,
        },
    ),
    ("masquer", {"piece": "2"}, {"delsr": [1, 2], "mapid": 2}),
    ("afficher", {"piece": "1"}, {"delsr": [], "mapid": 2}),
    (
        "separer",
        {"piece": "salon", "ligne_mm": [25, -75, 25, 375]},
        {"dsrid": [25, -75, 25, 375, 2], "mapid": 2},
    ),
    ("fusionner", {"pieces": ["salon", "Cuisine"]}, {"msr": [2, 3], "mapid": 2}),
    ("selectionner", {"carte": "Etage B"}, {"sm": {}, "mapid": 4}),
]


@pytest.mark.parametrize("action,options,paquet", CAS)
def test_simulation_et_un_seul_ordre_sur_grille_non_actualisee(
    rez, action, options, paquet
):
    s = rez.editer(action, **options)
    assert s["simulation"] and not s["envoye"] and s["modification"]
    rez.archiver.assert_not_called()
    rez.envoyer.assert_not_called()
    rep = rez.editer(action, version=s["version"], appliquer=True, **options)
    assert rep["acquitte"] and not rep["confirme"] and "Ne pas répéter" in rep["suite"]
    assert rep["copie_locale"] == "avant-carte.json"
    rez.avant_envoi.assert_called_once()
    rez.archiver.assert_called_once()
    rez.envoyer.assert_called_once()
    _, siid, aiid, params = rez.envoyer.call_args.args
    assert (siid, aiid) == (6, 2) and params[0]["piid"] == 4
    assert (
        json.loads(params[0]["value"])
        == paquet
        == rez.archiver.call_args.args[0]["commande"]
    )
    assert rez.direct.segments[2].custom_name is None and rez.plan.order == [2, 3]


@pytest.mark.parametrize("action,options,paquet", CAS)
def test_confirmation_repose_sur_la_modification_relue(rez, action, options, paquet):
    plans, donnees = deepcopy(rez.plans)
    p = plans[0]
    relu = donnees[2]
    if action == "ordre":
        p.order = [3, 2]
    elif action == "renommer_piece":
        z = relu.segments[2]
        z.custom_name, z.type = "Salon", 0
        p.room(2).name = "Salon"
    elif action == "renommer_carte":
        p.name = "Niveau A inférieur"
    elif action == "rotation":
        p.rotation = 90
    elif action == "sol":
        relu.segments[3].floor_material = 1
        relu.segments[3].floor_material_direction = 90
    elif action in ("masquer", "afficher"):
        p.room(int(options["piece"])).hidden = action == "masquer"
    elif action == "separer":
        relu.segments[4] = deepcopy(relu.segments[2])
        relu.pixel_type[1:3, 1:9] = 4
    elif action == "fusionner":
        relu.segments.pop(2)
        relu.pixel_type[1:4, 1:9] = 3
    else:
        plans[0].current = False
        plans[1].current = True

    def envoyer(*args):
        rez.fetch.return_value = (plans, donnees)
        raise c.ToolError("Réponse incertaine")

    rez.envoyer.side_effect = envoyer
    r = rez.appliquer(action, **options)
    assert r["confirme"] and not r["acquitte"] and "Ne pas répéter" in r["suite"]
    rez.envoyer.assert_called_once()


@pytest.mark.parametrize(
    "action,kw",
    [
        ("renommer_piece", {"piece": "2", "nom": "Cuisine"}),
        ("renommer_piece", {"piece": "3", "nom": "Salon"}),
        ("renommer_carte", {"nom": "Etage B"}),
        ("renommer_carte", {"nom": "  "}),
        ("renommer_carte", {"nom": "3"}),
        ("sol", {"matiere": "carrelage", "piece": "3", "direction": 0}),
        ("sol", {"piece": "3", "matiere": "parquet"}),
        ("sol", {"matiere": "parquet", "piece": "3", "direction": 20}),
        ("sol", {"matiere": "inconnu", "piece": "2"}),
        ("rotation", {"angle": True}),
        ("rotation", {"angle": 360}),
        ("rotation", {"angle": -1}),
        ("masquer", {"piece": "3"}),
        ("afficher", {"piece": "3"}),
        ("afficher", {"piece": "absente"}),
        ("ordre", {"pieces": ["2", "2"]}),
        ("ordre", {"pieces": ["2"]}),
        ("ordre", {"pieces": ["1", "2", "3"]}),
        ("fusionner", {"pieces": ["2", "1"]}),
        ("fusionner", {"pieces": ["2", "2"]}),
        ("separer", {"piece": "2", "ligne_mm": [25, 0, 25, 80]}),
        ("separer", {"piece": "2", "ligne_mm": [25, -75, 25, 475]}),
        ("separer", {"piece": "2", "ligne_mm": [-75, 0, 375, 0]}),
        ("separer", {"piece": "2", "ligne_mm": [0, 0, 0, 0]}),
        ("separer", {"piece": "2", "ligne_mm": [25, False, 25, 375]}),
        ("separer", {"piece": "2", "ligne_mm": [1, 2]}),
        ("rotation", {"angle": 0, "nom": "autre"}),
        ("rotation", {"angle": 1, "carte": "Etage B"}),
        ("rotation", {"angle": 42, "appliquer": True}),
        ("selectionner", {"carte": "Inconnue"}),
    ],
)
def test_refus_sans_effet(rez, action, kw):
    with pytest.raises(c.ToolError):
        rez.editer(action, **kw)
    rez.envoyer.assert_not_called()
    rez.archiver.assert_not_called()


@pytest.mark.parametrize(
    "cause",
    [
        "archive",
        "version",
        "publication",
        "carte",
        "nouveau",
        "sol",
        "nom",
        "voisins",
        "ordre",
        "refus",
        "absent",
    ],
)
def test_conflit_ou_donnees_incompletes(rez, cause):
    v = rez.editer("rotation", angle=35)["version"]
    if cause == "archive":
        rez.archiver.return_value = None
    if cause == "version":
        v += "x"
    if cause == "publication":
        rez.pub.side_effect = [{"updateDate": i} for i in (10, 11, 12)]
    if cause == "carte":
        rez.direct.saved_map_id = 4
    if cause == "nouveau":
        rez.direct.new_map = True
    if cause == "sol":
        rez.direct.segments[2].floor_material = 2
    if cause == "nom":
        rez.direct.segments[2].custom_name = "autre"
    if cause == "voisins":
        rez.plan.room(2).neighbors = []
        with pytest.raises(c.ToolError):
            rez.editer("fusionner", pieces=["2", "3"])
    if cause == "ordre":
        rez.plan.order = [3, 2]
    if cause == "refus":
        rez.avant_envoi.side_effect = c.ToolError("occupé")
    if cause == "absent":
        rez.direct.segments.pop(3)
    with pytest.raises(c.ToolError):
        rez.editer("rotation", angle=35, appliquer=True, version=v)
    rez.envoyer.assert_not_called()


def test_angle_rasant_la_piece_voisine_ne_doit_pas_passer(rez):
    with pytest.raises(c.ToolError):
        rez.editer("separer", piece="2", ligne_mm=[-100, -75, 167, 375])


def test_controle_de_la_grille_sauvegardee_en_derniere_seconde(rez):
    def autre_grille(plan):
        nouveau = deepcopy(rez.plans)
        nouveau[1][plan.map_id].pixel_type[2, 3] = 3
        return nouveau

    rez.avant_envoi.side_effect = autre_grille
    with pytest.raises(c.ToolError, match="grille"):
        rez.appliquer("separer", piece="salon", ligne_mm=[25, -75, 25, 375])
    rez.envoyer.assert_not_called()


@pytest.mark.parametrize("v2,maximum", [(False, 49), (True, 29)])
def test_nombre_limite_de_pieces(rez, v2, maximum):
    rez.hd.capability.map_v2 = v2
    direct = deepcopy(rez.direct)
    direct.segments = dict.fromkeys(range(1, maximum + 1))
    with pytest.raises(c.ToolError, match="maximal"):
        c._preparer(
            rez.hd,
            "separer",
            {"piece": "2", "ligne_mm": [25, -75, 25, 375]},
            rez.plan,
            rez.m,
            direct,
            {},
        )


def test_changement_de_piece_en_autre_alias(rez):
    rez.plan.room(2).name = "Salon"
    with pytest.raises(c.ToolError, match="alias"):
        rez.editer("renommer_piece", piece="3", nom="Living Room")


def test_separation_dans_autre_sens(rez):
    plans, donnees = deepcopy(rez.plans)
    relu = donnees[2]
    relu.segments[4] = deepcopy(relu.segments[2])
    relu.pixel_type[1:4, 1:5] = 4
    rez.envoyer.side_effect = lambda *args: setattr(
        rez.fetch, "return_value", (plans, donnees)
    )
    sortie = rez.appliquer("separer", piece="salon", ligne_mm=[25, -75, 25, 375])
    assert not sortie["confirme"]


@pytest.mark.parametrize(
    "avant,apres,code,brut",
    [
        (2, "moquette_moyenne", 5, 7),
        (2, "moquette_rase", 6, 7),
        (5, "moquette", 7, 6),
        (6, "moquette_moyenne", 5, 7),
    ],
)
def test_sol_en_deux_champs_et_relecture(rez, avant, apres, code, brut):
    from dreame.map import DreameMapVacuumMapEditor

    rez.m.segments[3].floor_material = avant
    rez.direct.segments[3].floor_material = avant
    rez.plan.room(3).floor_material = avant
    plans, donnees = deepcopy(rez.plans)
    donnees[2].segments[3].floor_material = code
    rez.envoyer.side_effect = lambda *args: setattr(
        rez.fetch, "return_value", (plans, donnees)
    )
    r = rez.appliquer("sol", piece="3", matiere=apres)
    assert r["confirme"]
    paq = rez.archiver.call_args.args[0]["commande"]
    assert paq["nsm"]["3"]["material"] == brut
    assert paq["carpetmaterial"]["roomcpt"] == [[3, code]]
    pilote = NS(map_manager=NS(_capability=rez.hd.capability))
    assert DreameMapVacuumMapEditor.floor_material(pilote, donnees[2], {3: code}) == (
        paq["nsm"],
        paq["carpetmaterial"]["roomcpt"],
    )


def test_capacite_moquette(rez):
    rez.hd.capability.carpet_type = False
    with pytest.raises(c.ToolError):
        rez.editer("sol", piece="Cuisine", matiere="moquette")


def test_aucun_envoi_si_deja_en_place(rez):
    assert not rez.appliquer("rotation", angle=0)["envoye"]
    assert not rez.appliquer("sol", piece="2", matiere="parquet")["envoye"]
    assert not rez.appliquer("selectionner")["envoye"]
    rez.envoyer.assert_not_called()


def test_une_autre_piece_decoupee_ne_confirme_pas_la_demande(rez):
    plans, donnees = deepcopy(rez.plans)
    relu = donnees[2]
    relu.segments[4] = deepcopy(relu.segments[3])
    relu.pixel_type[6:8, 1:9] = 4
    rez.envoyer.side_effect = lambda *args: setattr(
        rez.fetch, "return_value", (plans, donnees)
    )
    r = rez.appliquer("separer", piece="salon", ligne_mm=[25, -75, 25, 375])
    assert not r["confirme"]
    rez.envoyer.assert_called_once()
