from types import SimpleNamespace as NS

import numpy as np
import pytest
from dreame.types import DreameVacuumCleaningRoute, DreameVacuumSuctionLevel

import lavage as l


def etat():
    return NS(
        status=NS(
            cleaning_mode=l.Mode.SWEEPING_AND_MOPPING,
            water_tank_or_mop_installed=True,
            low_water_warning=0,
            clean_water_tank_status=0,
            dirty_water_tank_status=0,
            customized_cleaning=False,
            cleangenius_cleaning=False,
            water_volume=NS(value=2),
            wetness_level=16,
            auto_recleaning=l.Deuxieme.IN_ALL_MODES,
            auto_rewashing=l.Deuxieme.IN_ALL_MODES,
            suction_level=DreameVacuumSuctionLevel.STANDARD,
            cleaning_route=DreameVacuumCleaningRoute.STANDARD,
        )
    )


def test_menage_humide_ne_change_pas_le_mode():
    assert l.verifier_eau(etat())["humide"]
    for k, v in (
        ("cleaning_mode", l.Mode.SWEEPING),
        ("low_water_warning", 1),
        ("clean_water_tank_status", None),
        ("dirty_water_tank_status", 1),
        ("customized_cleaning", True),
        ("cleangenius_cleaning", True),
        ("water_tank_or_mop_installed", False),
        ("auto_recleaning", l.Deuxieme.IN_DEEP_MODE),
    ):
        h = etat()
        setattr(h.status, k, v)
        with pytest.raises(l.ToolError):
            l.verifier_eau(h)
        assert getattr(h.status, k) == v


def test_ligne_continue_le_type_sans_traverser_les_etages():
    m = NS(
        dimensions=NS(left=0, top=0, grid_size=50, width=2, height=1),
        pixel_type=np.array([[4], [5]]),
        path=[
            NS(x=x, y=1, path_type=NS(value=t))
            for x, t in [(1, "W"), (12, "L"), (51, "S"), (52, "L"), (57, "M"), (110, "L")]
        ],
    )
    assert l.trajets(m) == {"4": {"W": 2}, "5": {"S": 2, "M": 1}}
    v = dict(
        debut="jour",
        passage=15,
        carte=2,
        groupe=12,
        termine=True,
        second_passage=1,
        observations=[],
        modes_par_piece=l.trajets(m),
        salete=None,
    )
    r = l.bilan([v, dict(v, carte=4)], 2, 5)
    assert len(r) == 1
    assert r[0]["points_avec_lavage"] == 1 and r[0]["marques_sur_carte"] is None
    assert not l.bilan([v], 2, 8)


def test_relecture_reprise_et_couche():
    m = NS(cleaning_map_data=NS())
    h = NS(second_cleaning=1, multiple_cleaning_time=198)
    l.annoter(h, m)
    assert m.second_cleaning and m.cleaning_map_data.second_cleaning
    assert l.meta(h)["groupe"] == 198


def test_demande_par_piece_sans_reglage_global(monkeypatch):
    from contextlib import nullcontext
    from unittest.mock import Mock

    import serveur as s

    d = Mock()
    a = s.maps.SavedMap(2, "Niveau A", True, [s.maps.Room(4, "Bathroom", 2)])
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))
    monkeypatch.setattr(s.maps, "fetch", lambda d: [a])
    monkeypatch.setattr(s, "verifier", lambda *args: {"state": "drying"})
    monkeypatch.setattr(s.settings, "headless", lambda d: etat())

    def preparer(h, m, sel, n, fan, eau):
        assert (m, sel, n, fan, eau) == ("clean_segment", [4], 2, None, 3)
        return (
            s.Action.START_CUSTOM,
            [{"piid": 1, "value": 18}, {"piid": 10, "value": '{"selects":[[4,2,1,3,1]]}'}],
        )

    monkeypatch.setattr(s, "preparer", preparer)
    rep = s.laver_piece("Niveau A", "salle de bain")
    assert not rep["envoye"] and rep["parametres"] == {"selects": [[4, 2, 1, 3, 1]]}
    d.set_props.assert_not_called()
    d.action.assert_not_called()


def test_journal_piece_et_blocage_cache():
    import json

    etape = {
        "segment_id": 6,
        "wetness_level": 16,
        "events": [
            {"timestamp": 1000, "action": "dirty_mop_detected", "details": [{"type": "auto_mop_rewashing"}]}
        ],
    }
    v = dict(
        debut="jour",
        passage=15,
        carte=2,
        groupe=None,
        termine=True,
        second_passage=None,
        observations=[{"piece_id": 6, "categorie": "CLEANED_HAIR"}],
        modes_par_piece={},
        salete=None,
        pieces_bloquees={6: [10, -30, 10]},
        signaux={"progression": {"steps": [etape, {"segment_id": 2}]}},
    )
    a = l.bilan([v], 2, 6)[0]
    assert a == l.bilan([json.loads(json.dumps(v))], 2, 6)[0]
    assert a["blocage_signale"] and a["motif_blocage"] == "PASSAGE_TOO_LOW"
    assert a["etapes_piece"] == [etape]
    assert a["alertes_rouleau_sale_ms"] == [1000] and a["relavages_automatiques_ms"] == [1000]
    assert a["categories_particules"] == ["CLEANED_HAIR"] and a["categories_taches"] == []
    assert a["lavages_rouleau_mission"] is None
    assert l.bilan([v], 2, 2)[0]["alertes_rouleau_sale_ms"] == []
    assert not l.bilan([v], 2, 4)


def test_reprise_compare_uniquement_les_memes_cases_en_mm():
    def passage(n, avant, origine, codes, pieces):
        z = NS(width=len(pieces), height=1, left=origine, top=-100, grid_size=50)
        m = NS(dimensions=z, pixel_type=np.array(pieces).reshape(-1, 1))
        c = NS(dimensions=z, pixel_type=np.array(codes).reshape(-1, 1))
        return dict(
            debut="jour",
            passage=n,
            carte=2,
            groupe=88,
            termine=True,
            second_passage=0 if avant else 1,
            observations=[],
            modes_par_piece={"6": {"W": 9}},
            salete=None,
            grille_sol=l.grille_sol(m, c),
        )

    v = passage(1, True, 0, [250] * 7, [6] * 6 + [4])
    w = passage(2, False, 50, [249, 250, 6, 255, 249, 249], [6, 6, 6, 255, 4, 4])
    r = l.bilan([v, w], 2, 6)[0]["reprise_comparee"]
    assert [
        r[k]
        for k in (
            "passage_initial",
            "marquees_initialement",
            "vers_249",
            "encore_250",
            "sans_marque",
            "devenues_mur",
            "hors_piece_ou_cadre",
        )
    ] == [1, 6, 1, 1, 1, 1, 2]
    for lot in [
        [dict(v, groupe=None), w],
        [dict(v, groupe=20), w],
        [dict(v, carte=4), w],
        [dict(v, passage=3), w],
        [v, dict(v, passage=0), w],
        [dict(v, grille_sol=None), w],
        [v, dict(w, grille_sol={**w["grille_sol"], "origine_mm": [3, -100]})],
    ]:
        assert next(x for x in l.bilan(lot, 2, 6) if x["passage"] == 2)["reprise_comparee"] is None


@pytest.mark.parametrize(
    "carte,nom_carte,no,nom,humide",
    [
        (2, "Niveau A", 6, "Atelier", True),
        (2, "Niveau A", 4, "Bathroom", True),
        (4, "Etage B", 2, "Salle de bain d'en haut", True),
        (2, "Niveau A", 2, "Living Room", False),
        (2, "Niveau A", 3, "Bibliothèque", False),
        (2, "Niveau A", 5, "Kitchen", False),
        (4, "Etage B", 4, "Entrée", False),
        (4, "Etage B", 1, "Study", False),
        (2, "Niveau A", 6, "Bibliothèque", False),
        (9, "Niveau A", 6, "Atelier", False),
        (2, "Ancien", 6, "Atelier", False),
    ],
)
def test_eau_par_etage_piece_et_nom(carte, nom_carte, no, nom, humide):
    a = NS(map_id=carte, name=nom_carte)
    r = NS(id=no, name=nom, hidden=False)
    assert l.niveau_eau(a, r, 3, "selon_sol") == (3 if humide else 2)
    assert l.niveau_eau(a, r, 1, "selon_sol") == (3 if humide else 1)
    if not humide:
        with pytest.raises(l.ToolError):
            l.niveau_eau(a, r, 3, "haute")
    else:
        assert l.niveau_eau(a, r, 3, "moyenne") == 2
    r.hidden = True
    with pytest.raises(l.ToolError):
        l.niveau_eau(a, r, 3, "selon_sol")


def test_mission_mixte_simulee_naugmente_pas_eau_du_parquet(monkeypatch):
    import json
    from contextlib import nullcontext
    from unittest.mock import Mock
    import serveur as s

    d = Mock()
    m = s.maps.SavedMap(
        2,
        "Niveau A",
        True,
        [s.maps.Room(5, "Kitchen", 4), s.maps.Room(4, "Bathroom", 2), s.maps.Room(6, "Atelier", 5)],
    )
    h = etat()
    h.status.water_volume = NS(value=3)
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))
    monkeypatch.setattr(s.maps, "fetch", lambda d: [m])
    monkeypatch.setattr(s.settings, "headless", lambda d: h)
    monkeypatch.setattr(s, "verifier", lambda *a: {"state": "drying"})

    def preparer(h, methode, ids, n, fan, eau):
        assert methode == "clean_segment"
        valeurs = [
            [i, n, fan if fan is not None else 1, w, 1]
            for i, w in zip(ids, eau if isinstance(eau, list) else [eau])
        ]
        return (
            s.Action.START_CUSTOM,
            [{"piid": 1, "value": 18}, {"piid": 10, "value": json.dumps({"selects": valeurs})}],
        )

    monkeypatch.setattr(s, "preparer", preparer)
    v = s.nettoyer("Niveau A", ["salle de bains", "cuisine", "atelier"])
    assert v["parametres"]["selects"] == [[4, 1, 1, 3, 1], [5, 1, 1, 2, 1], [6, 1, 1, 3, 1]]
    assert not v["envoye"]
    v = s.laver_piece("Niveau A", "cuisine", aspiration="turbo")
    assert v["parametres"]["selects"] == [[5, 2, 3, 2, 1]]
    assert h.status.water_volume.value == 3 and h.status.suction_level.value == 1
    with pytest.raises(s.ToolError):
        s.laver_piece("Niveau A", "cuisine", eau="haute", appliquer=True)
    with pytest.raises(s.ToolError):
        s.laver_piece("Niveau A", "cuisine", aspiration="fortissime")
    assert not d.method_calls


def test_salle_de_bains_sur_carte_superieure():
    from dreame_cli.maps import Room, SavedMap

    m = SavedMap(4, "Etage B", True, [Room(2, "Salle de bain d'en haut", 2)])
    assert l.terrain.piece(m, "salle de bains").id == 2
    assert l.terrain.piece(m, "salle de bain du haut").id == 2


def test_deux_relavages_distincts():
    evt = {
        "timestamp": 1,
        "action": "dirty_mop_detected",
        "details": [{"timestamp": t, "type": "auto_mop_rewashing"} for t in [1000, 1300]],
    }
    rep = l.journal({"signaux": {"progression": {"steps": [{"segment_id": 6, "events": [evt]}]}}}, 6)
    assert rep["alertes_rouleau_sale_ms"] == [1]
    assert rep["relavages_automatiques_ms"] == [1000, 1300]


def test_zones_paliers_et_priorite_profils(monkeypatch):
    from contextlib import nullcontext
    from unittest.mock import Mock
    import serveur as s

    d = Mock()
    m = s.maps.SavedMap(2, "Niveau A", True, [s.maps.Room(5, "Kitchen", 4), s.maps.Room(4, "Bathroom", 2)])
    a = NS(
        dimensions=NS(width=20, height=20, left=0, top=0, grid_size=50),
        pixel_type=np.full((20, 20), 5),
        no_go_areas=None,
    )
    h = etat()
    h.status.water_volume = NS(value=3)
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))
    monkeypatch.setattr(s.maps, "fetch", lambda d: [m])
    monkeypatch.setattr(s.maps, "map_data", lambda d, i: a)
    monkeypatch.setattr(s.settings, "headless", lambda d: h)
    monkeypatch.setattr(s, "verifier", lambda *a: {"state": "drying"})

    def preparer(h, mode, rect, n, fan, vol):
        assert mode == "clean_zone" and vol is None and fan is None
        return (
            s.Action.START_CUSTOM,
            [
                {"piid": 1, "value": s.Mode.ZONE_CLEANING.value},
                {"piid": 10, "value": '{"areas":[[0,0,550,550,1,1,3]]}'},
            ],
        )

    monkeypatch.setattr(s, "preparer", preparer)
    ancien = s.demarrer_menage

    def verifier_commande(d, cmd, appliquer, **info):
        assert s.contenu(cmd, s.Mode.ZONE_CLEANING) == info["parametres"]
        return ancien(d, cmd, appliquer, **info)

    monkeypatch.setattr(s, "demarrer_menage", verifier_commande)

    def simuler():
        return s.nettoyer_zone("Niveau A", 0, 0, 550, 550)

    assert simuler()["parametres"]["areas"][0][-1] == 2
    a.pixel_type.fill(4)
    assert simuler()["parametres"]["areas"][0][-1] == 3
    a.pixel_type.fill(5)
    for profil in ("cleangenius_cleaning", "customized_cleaning"):
        setattr(h.status, profil, True)
        with pytest.raises(s.ToolError):
            simuler()
        with pytest.raises(s.ToolError):
            s.nettoyer("Niveau A", ["cuisine"], True)
        setattr(h.status, profil, False)
    assert not d.method_calls


def test_lecture_profils_personnalises_et_etage(monkeypatch):
    import serveur as s
    from contextlib import nullcontext
    from unittest.mock import Mock

    d = Mock()
    a = s.maps.SavedMap(
        4, "Etage B", True, [s.maps.Room(1, "Study", 1), s.maps.Room(2, "Salle de bain d'en haut", 2)]
    )

    def piece(eau, humidite):
        return NS(
            water_volume=eau,
            wetness_level=humidite,
            suction_level=1,
            cleaning_times=2,
            cleaning_route=1,
            cleaning_mode=2,
        )

    m = NS(
        timestamp_ms=101,
        saved_map_id=4,
        cleanset={"1": [1, 16, 2, 1, 2, 1], "2": [1, 32, 2, 2, 2, 1]},
        segments={1: piece(2, 16), 2: piece(3, 32)},
    )
    h = etat()
    h.capability = NS()
    h.status.customized_cleaning = True
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))
    monkeypatch.setattr(s.maps, "fetch", lambda d: [a])

    def lire(d, refresh=False):
        return NS(**{**vars(m), "timestamp_ms": 102}) if refresh else m

    monkeypatch.setattr(s.maps, "live_map", lire)
    monkeypatch.setattr(s.settings, "headless", lambda d: h)
    monkeypatch.setattr(s.history.DreameVacuumMapDecoder, "set_segment_cleanset", lambda *args: None)
    monkeypatch.setattr(
        s.status,
        "read",
        lambda *a: NS(
            values={"charging": "not_charging", "task": "completed", "state": "idle", "error": "no_error"}
        ),
    )

    def preparer(h, m, ids, passes, ventilation, eau):
        assert ids == [1, 2] and passes == [2, 2] and ventilation == [1, 1] and eau == [2, 3]
        return (
            s.Action.START_CUSTOM,
            [{"piid": 1, "value": 18}, {"piid": 10, "value": '{"selects":[[1,2,1,2,1],[2,2,1,3,1]]}'}],
        )

    monkeypatch.setattr(s, "preparer", preparer)
    assert s.get_pieces(profils=True)["cartes"][0]["rooms"][1]["profil_dreame"]["humidite"] == 32
    essai = s.nettoyer("Etage B", ["bureau", "salle de bain"], profil_dreame=True)
    assert not essai["envoye"]
    assert [(t["id"], t["passages"], t["humidite"]) for t in essai["profils_lus"]] == [(1, 2, 16), (2, 2, 32)]
    assert essai["profils_lus"][0]["pression_rouleau"] is None
    assert s.get_pieces(profils=True)["legende_profils"]["mode"][2] == "aspiration et lavage"
    monkeypatch.setattr(s.maps, "live_map", lambda d, refresh=False: m)
    horloge = Mock(side_effect=[{"updateDate": 10}, {"updateDate": 11}])
    monkeypatch.setattr(s.maps, "_cached_live_object", horloge)
    assert s.lire_profils(d, h, a, actualiser=True)[1]["humidite"] == 16
    monkeypatch.setattr(s.maps, "_cached_live_object", lambda d: {"updateDate": 10})
    with pytest.raises(s.ToolError, match="renouvelée"):
        s.nettoyer("Etage B", ["bureau", "salle de bain"], True, profil_dreame=True)
    monkeypatch.setattr(s.maps, "live_map", lire)
    monkeypatch.setattr(
        s.maps, "_cached_live_object", Mock(side_effect=[{"updateDate": i} for i in range(6)])
    )
    m.segments[1] = piece(3, 32)
    with pytest.raises(s.ToolError):
        s.nettoyer("Etage B", ["bureau", "salle de bain"], True, profil_dreame=True)
    m.saved_map_id = 2
    with pytest.raises(s.ToolError):
        s.nettoyer("Etage B", ["bureau", "salle de bain"], True, profil_dreame=True)
    assert not d.method_calls


def test_vrai_decodeur_de_profils_refuse_les_valeurs_par_defaut(monkeypatch):
    import serveur as s
    from dreame.types import MapData, Segment

    m = MapData()
    m.saved_map_id = 2
    m.timestamp_ms = 12
    m.segments = {5: Segment(5), 6: Segment(6)}
    hd = NS(
        capability=NS(
            custom_cleaning_mode=True,
            cleaning_route=True,
            wetness_level=True,
            mop_clean_frequency=False,
            mop_temperature=False,
            mop_pressure=True,
            auto_change_mop=False,
        )
    )
    a = s.maps.SavedMap(2, "Niveau A", True, [s.maps.Room(5, "Kitchen", 4), s.maps.Room(6, "Atelier", 5)])
    monkeypatch.setattr(s.maps, "live_map", lambda d: m)
    for ligne in ([], [1, 0, 1, 0, 2, 1], [True, 16, True, 0, True, 1], [1, 21, 1, 1, 2, 0]):
        m.cleanset = {"5": ligne}
        with pytest.raises(s.ToolError):
            s.lire_profils(None, hd, a)
    m.cleanset = {"5": [2, 21, 1, 1, 2, 1, 0, 2, 0], "6": [2, 32, 1, 2, 2, 1, 0, 2, 0]}
    x = s.lire_profils(None, hd, a)
    assert x[5]["humidite"] == 21 and x[6]["humidite"] == 32
    assert l.selection_profils(a, a.rooms, x) == [[5, 1, 2, 2, 1], [6, 1, 2, 3, 1]]
    assert x[5]["ordre"] == 1 and x[6]["ordre"] == 2 and x[6]["pression_rouleau"] == 2
    m.cleanset["6"] = [3, 32, 2, 2, 2, 1, 0, 0, 0]
    y = s.lire_profils(None, hd, a)
    assert y[6]["pression_rouleau"] == 0
    assert l.selection_profils(a, a.rooms, y) == [[5, 1, 2, 2, 1], [6, 2, 3, 3, 1]]
    m.cleanset["6"] = [3, 32, 2, 2, 2, 1]
    assert s.lire_profils(None, hd, a)[6]["pression_rouleau"] is None
    m.version = 2
    m.cleaning_sequence = {"5": 1}
    m.cleanset["5"][3] = m.cleanset["6"][3] = 0
    lecture = s.lire_profils(None, hd, a)
    assert lecture[5]["ordre"] == 1 and lecture[6]["ordre"] is None
    m.version = 1
    assert s.lire_profils(None, hd, a)[5]["ordre"] is None
    m.cleanset = {"5": m.cleanset["5"]}
    for _ in range(2):
        assert set(s.lire_profils(None, hd, a)) == {5}
        assert set(m.cleanset) == {"5"}
