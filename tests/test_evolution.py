"""Rejeu de deux fenêtres décalées, sans robot ni accès aux données de la maison."""

import json

import pytest
from dreame_cli.mcp_server import ToolError

import evolution


def archive(base, date, grille, origine=(-100, -50), carte=2, **champs):
    obj = {
        "source": "archive",
        "carte_id": carte,
        "sauvegarde": {"horodatage": date},
        "pas_mm": 50,
        "fenetre_archive": {
            "origine_mm": list(origine),
            "dimensions_xy": [len(grille), len(grille[0])],
            "pas_mm": 50,
            "axes": "[x][y]",
        },
        "grilles_archive": {"pieces": grille},
        "obstacles_xy_code": [],
        **champs,
    }
    fichier = base / f"laser-{carte}-{date}.json"
    fichier.write_text(json.dumps(obj))
    return fichier


def test_calage_xy_codes_cadres_et_appuis(tmp_path):
    archive(tmp_path, 9, [[1, 0], [2, 0], [0, 3]], obstacles_xy_code=[[-25, 25, 7], [25, 25, 6]])
    archive(
        tmp_path,
        11,
        [[0, 6, 6], [6, 4, 0]],
        origine=(-50, -50),
        obstacles_xy_code=[[-25, 25, 5], [25, -25, 6]],
        lds_xy_code_non_nul=[[-25, 25, 5], [25, -25, 7], [25, 25, 3]],
        tuiles_xy_code={
            "history_trace_map": [[25, -25, 8]],
            "history_cliff_map": [[-25, 25, 20], [25, -25, 25], [125, 25, 25]],
            "carpet_map_bit": [],
        },
        confidentiel="ignoré",
    )
    r = evolution.analyser(tmp_path, 2)
    assert (r["avant"], r["apres"]) == (9, 11)
    assert all(r["obstacles"][k] == 1 for k in ("communes", "ajouts", "retraits", "codes_modifies"))
    assert r["obstacles"]["ajouts_par_piece"] == {6: 1}
    assert r["lds"] is None
    p = r["pieces"]
    assert (p["gains"], p["pertes"], p["changements"]) == (2, 1, 1)
    assert p["cases_communes"] == 4
    assert p["attribuees_hors_comparaison"] == {"avant": 1, "apres": 1}
    eco = p["par_piece"]["6"]
    assert (eco["gains"], eco["avec_lds_5_7"], eco["avec_trace"]) == (2, 2, 1)
    assert eco["plus_grand_groupe"]["cases"] == 2
    assert eco["plus_grand_groupe"]["bornes_centres_mm"] == [[-25, -25], [25, 25]]
    assert eco["dans_zones_basses"] is None
    assert r["cliff"]["groupes"] == 2 and r["cliff"]["principaux"][0]["cases"] == 2
    assert r["cliff"]["evolution"] is None and r["cliff"]["hors_fenetre"] == 1
    assert r["tapis"]["cases"] == 0 and r["tapis"]["principaux"] == []
    assert "ignoré" not in json.dumps(r, ensure_ascii=False, allow_nan=False)


def test_zones_basses_bords_union_et_dates(tmp_path):
    archive(tmp_path, 2, [[0], [0], [0]])
    archive(tmp_path, 8, [[6], [6], [6]])
    zone = {"polygone_mm": [[-75, -25], [-25, -25], [-25, 75], [-75, 75]]}
    v = {
        "carte": 2,
        "passage": 3,
        "termine": True,
        "signaux": {"fin_trame": 7, "zones_basses_fin": [zone, zone]},
        "observations": [{"piece_id": 6, "piece": "Atelier", "secret": "ne pas copier"}],
    }
    intrus = {"fin_trame": 8, "zones_basses_fin": []}
    passages = [
        {**v, "signaux": {**intrus, "fin_trame": 9}},
        {**v, "carte": 4, "signaux": intrus},
        {**v, "passage": 1, "signaux": intrus},
        {**v, "signaux": {**intrus, "carte": 4}},
        {**v, "signaux": {**intrus, "zones_basses_fin": [{"polygone_mm": [[0, 0]]}]}},
        v,
    ]
    (tmp_path / "sol-2.json").write_text(json.dumps({"carte": 2, "passages": passages}))
    r = evolution.analyser(tmp_path, 2)
    assert r["zones_basses"]["fin_trame"] == 7
    eco = r["pieces"]["par_piece"]["6"]
    assert eco["dans_zones_basses"] == 2
    assert eco["avec_lds_5_7"] is None and eco["avec_trace"] is None
    assert r["cliff"] is None and r["tapis"] is None
    assert "ne pas copier" not in json.dumps(r)


def test_selection_meme_plan_ordre_numerique_et_choix_strict(tmp_path):
    for date in (9, 10, 22):
        archive(tmp_path, date, [[1]])
    archive(tmp_path, 23, [[0]], carte=4)
    archive(tmp_path, 24, [[0]], pas_mm=25)
    archive(tmp_path, 25, [[0]], source="direct")
    archive(tmp_path, 26, [[0]], origine=(25, -50))
    archive(tmp_path, 27, [[0]], carte_id=4)
    archive(tmp_path, 28, [[0]], sauvegarde={"horodatage": 1})
    archive(tmp_path, 29, [[0], [0, 0]])
    (tmp_path / "laser-2-30.json").write_text("illisible")
    (tmp_path / "laser-2-31.json").symlink_to(tmp_path / "inexistant")
    r = evolution.analyser(tmp_path, 2)
    assert (r["avant"], r["apres"]) == (10, 22)
    assert set(r["archives_ignorees"]) == set(range(24, 32))
    assert evolution.analyser(tmp_path, 2, apres=10)["avant"] == 9
    assert evolution.analyser(tmp_path, 2, avant=9)["apres"] == 22
    assert evolution.analyser(tmp_path, 2, 9, 10)["apres"] == 10
    for a, b in [(9, 9), (10, 9), (22, 23), (10, 24), (9, 31), (22, None), (None, 9), (True, 22)]:
        with pytest.raises(ToolError):
            evolution.analyser(tmp_path, 2, a, b)
    with pytest.raises(ToolError):
        evolution.analyser(tmp_path, 4)


def test_tuiles_incompatibles_pas_de_faux_zero_et_redistribution(tmp_path):
    archive(tmp_path, 1, [[3, 3]], tuiles_xy_code={"carpet_map_bit": [[-75, -25, 1]]})
    archive(
        tmp_path,
        2,
        [[3, 4]],
        tuiles_xy_code={"history_cliff_map": [[-50, 25, 25]], "carpet_map_bit": []},
    )
    r = evolution.analyser(tmp_path, 2)
    assert (r["pieces"]["gains"], r["pieces"]["changements"]) == (0, 1)
    assert r["cliff"] is None and r["tapis"]["evolution"]["retraits"] == 1
    assert r["pieces"]["par_piece"]["4"]["plus_grand_groupe"] is None


def test_fenetres_disjointes(tmp_path):
    archive(tmp_path, 1, [[0]])
    archive(tmp_path, 2, [[6]], origine=(0, 0))
    with pytest.raises(ToolError):
        evolution.analyser(tmp_path, 2, 1, 2)
    archive(tmp_path, 3, [[6]])
    r = evolution.analyser(tmp_path, 2)
    assert (r["avant"], r["apres"], r["archives_ignorees"]) == (1, 3, [2])


def test_couches_tronquees_et_indice_d_origine_contradictoire(tmp_path):
    archive(tmp_path, 1, [[0]])
    archive(
        tmp_path,
        2,
        [[1]],
        origine_locale_indices=[1798, 1799],
        tuiles_xy_code={"history_trace_map": [[-75, -25, 1]], "history_cliff_map": [[-75, -25, 0]]},
        tuiles_cases_non_nulles={"history_trace_map": 2, "history_cliff_map": 1},
        lds_xy_code_non_nul=[[-75, -25, 5], [-75, -25, 7]],
    )
    archive(tmp_path, 3, [[0]], origine_locale_indices=[1800, 1800])
    archive(tmp_path, 4, [[0]], cases_obstacles=1)
    r = evolution.analyser(tmp_path, 2)
    assert r["archives_ignorees"] == [4, 3]
    assert r["pieces"]["avec_trace"] is None and r["pieces"]["avec_lds_5_7"] is None
    assert r["cliff"] is None
