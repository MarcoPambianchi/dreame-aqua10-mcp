"""Vérifier la différence entre signal brut, code du micrologiciel et objet décodé."""

from types import SimpleNamespace as NS

import signaux


def test_pas_de_secrets_et_pas_de_faux_objet():
    m = NS(version=2, saved_map_id=2, obstacles={}, charger_position=NS(x=0, y=0))
    v = signaux.extraire(
        m,
        {
            "bump": [[1, 3], [1, 3], [190, 0]],
            "navi_ps": [[1, 4]],
            "cliff": [[400, 600], [400, 600]],
            "carpet_press_times": [100, 130, 140, 140],
            "ai_obstacle": [
                ["1", "2", "160", ".5", "secret", "secret", "secret", "4"],
                ["3", "4", "138", ".99", "secret", "secret", "secret", "4"],
            ],
            "ai_model_inuse": {
                "platform": "MR536",
                "models": [{"name": "human", "version": "2.0.3", "id": "secret"}],
            },
            "tl": [{"ts": "charge", "ct": 140, "rs": ["secret"]}],
            "timestamp_ms": 150000,
            "access_token": "secret",
        },
        125,
    )
    assert "secret" not in str(v)
    assert v["bilan"]["bump_bruts"] == 3 and v["bilan"]["bump_positions_distinctes"] == 2
    assert v["bilan"]["bump_pres_de_la_base"] == 2
    assert v["bilan"]["cliff_positions_distinctes"] == 1
    assert v["bilan"]["tapis_dans_intervalle"] == 2
    assert v["ia_brute"][0]["categorie"] is None
    assert v["ia_brute"][1]["categorie"] == "POWER_STRIP"
    assert v["ia_brute"][1]["statut_lecture"] == "masqué"
    assert v["chronologie"] == [{"ts": "charge", "ct": 140}]


def test_donnees_absentes():
    m = NS(version=2, saved_map_id=4, obstacles=None, charger_position=None)
    a = signaux.extraire(m, {}, 1)
    assert a["bilan"]["bump_pres_de_la_base"] is None
    assert a["bilan"]["tapis_dans_intervalle"] is None
    assert a["bilan"]["cliff_bruts"] is None
    assert a["bilan"]["laser_bruts"] is None
    assert signaux.extraire(m, {"laser_obstacle": []}, 1)["bilan"]["laser_bruts"] == 0


def test_progression_rouleau_et_repassage_independants():
    import json

    v = [
        {"tp": 1000, "name": [1, 0, 0], "val": [[6, 0, 2, 1, 16, 1, 3], [0], [0]], "prive": "secret"},
        {"tp": 1100, "name": [0, 1, 0], "val": [[0], [1, 4], [0]]},
        {"tp": 1100, "name": [0, 0, 1], "val": [[0], [0], [7]]},
        {"tp": 1200, "name": [2, 0, 0], "val": [[1], [0], [0]]},
    ]
    a = signaux.progression(json.dumps(v))
    assert a == signaux.progression(v) and "secret" not in str(a)
    assert a == signaux.progression(json.dumps(v).replace('"', r"\""))
    assert a == signaux.progression(json.dumps(json.dumps(v)))
    assert a["completed"] and a["steps"][0]["segment_id"] == 6
    assert a["steps"][0]["wetness_level"] == 16 and a["steps"][0]["cleaning_times"] == 3
    evt = a["steps"][0]["events"][0]
    assert evt["action"] == "dirty_mop_detected" and evt["details"][0]["type"] == "auto_mop_rewashing"
    assert signaux.progression("incomplet") is None
    assert signaux.progression([]) is None


def test_signaux_du_fichier_et_lecture_des_zones():
    m = NS(
        version=2,
        saved_map_id=2,
        obstacles={},
        charger_position=None,
        skipped_segments=[6],
        pending_segments=[],
    )
    v = signaux.extraire(m, {"wt": 0, "ds": 1, "cle": "exclu"}, 5)
    assert v["bilan"]["lavages_rouleau"] == 0 and v["bilan"]["vidages_poussiere"] == 1
    assert v["pieces"]["skipped_segments"] == [6] and v["pieces"]["pending_segments"] == []
    assert v["pieces"]["completed_segments"] is None
    assert signaux.extraire(m, {}, 5)["bilan"]["lavages_rouleau"] is None


def test_polygones_bas_sans_reference_privee():
    assert signaux.zones_basses(None) is None and signaux.zones_basses([]) == []
    zone = {
        "id": 3,
        "hide": 0,
        "type": 0,
        "roi": [25, -325, 25, 575, 1025, 575, 1025, -325],
        "area": 0.9,
        "ref": "secret",
    }
    x = signaux.zones_basses([zone, dict(zone, roi=[4] * 7), dict(zone, roi=["secret"] * 8)])
    assert x == [
        {
            "id": 3,
            "hide": 0,
            "type": 0,
            "polygone_mm": [[25, -325], [25, 575], [1025, 575], [1025, -325]],
            "area": 0.9,
        }
    ]
