"""Graphiques MCP sur coordonnées synthétiques, sans réseau."""

from unittest.mock import Mock

import pytest

import apercus
import serveur as s


def test_png_lisible_par_les_agents_sans_chemin_arbitraire(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "BASE", tmp_path)
    slab = {"origine_mm": [-100, 0], "pas_mm": 50}
    resume = {"carte_id": 2, "sauvegarde": {"horodatage": 22}, "fenetre_archive": slab}
    couches = {
        "grilles_archive": {"slam": [[99, 0], [0, 0]]},
        "obstacles_xy_code": [[25, 25, 6]],
        "rlaser_xy": [[75, 25]],
    }
    r = apercus.joindre(resume, s.deposer, apercus.archive, resume, couches)
    assert s.get_image(r["png"]).data.startswith(b"\x89PNG")
    with pytest.raises(s.ToolError):
        s.get_image("nuage-123.png")
    assert list(apercus._points({**slab, "pixel": [[0, 99], [0, 0]]}, [99])) == [(-75, 75)]


def test_aucune_pose_imaginaire_ou_ancienne():
    v = {"robot_xy_cap": [0, 0, 0], "reception_ms": 400, "ia_xy": [], "laser_xy": []}
    assert apercus.suivi({"trames": [v]}) is None
    assert apercus.suivi({"trames": []}) is None
    assert apercus.suivi(
        {"trames": [{**v, "numero": 9, "robot_xy_cap": [200, 0, 0]}, {**v, "numero": 10}]}
    ).size == (1080, 1260)
    assert apercus.joindre({"ok": True}, Mock(side_effect=OSError), apercus.suivi, {"trames": [v]}) == {
        "ok": True,
        "png": None,
    }


def test_carte_commune_et_echec_decriture():
    a = {
        "plan": {"origine_mm": [0, 0], "pas_mm": 50, "pixel": [[255, 0], [0, 255]]},
        "position_sur_carte": None,
        "changements_xy_avant_apres": [[22, 25, 2, 255]],
        "carte_id": 2,
        "trame_ms": 400,
        "trame_plus_recente": False,
        "obstacles_laser": [],
        "obstacles_ia": [],
    }
    assert apercus.direct(a).size == (1080, 1260)
    rep = apercus.joindre({"ok": True}, Mock(side_effect=OSError), apercus.direct, a)
    assert rep["ok"] and rep["png"] is None and rep["avertissement_apercu"]


@pytest.mark.parametrize("changement", [{"serie": 5}, {"carte_id": 4}, {"numero": 5}])
def test_dernier_groupe_continu_uniquement(changement):
    a = {
        "numero": 1,
        "serie": 3,
        "carte_id": 2,
        "robot_xy_cap": [100, 5, 6],
        "ia_xy": [],
        "laser_xy": [],
        "reception_ms": 5,
    }
    b = {**a, "numero": 2, "robot_xy_cap": None, **changement}
    assert apercus.suivi({"trames": [a, b]}) is None


def test_axes_du_graphique_et_codes():
    p = apercus._graphique(
        "test",
        "date",
        "grille",
        [(apercus.VERT, "p", 2, [(0, 0), (1500, 0)]), (apercus.ROSE, "q", 2, [(1500, 1500)])],
        "",
    )
    from PIL import ImageColor

    assert p.getpixel((990, 179)) == ImageColor.getrgb(apercus.ROSE)
    assert p.getpixel((990, 1079)) == ImageColor.getrgb(apercus.VERT)


def test_signaux_horodates_meme_sans_position():
    r = {"trames": [], "evenements_lds": [{"reception_ms": 100, "LDS_STATE": 0}]}
    img = apercus.suivi(r)
    assert img and img.width == 1080
    r["trames"] = [{"robot_xy_cap": [0, 0, 0], "reception_ms": 200, "ia_xy": [], "laser_xy": []}]
    assert apercus.suivi(r)
    r["trames"][0]["robot_xy_cap"] = [12, 34, 90]
    p = apercus.suivi(r)
    assert p.height > 1260
    r["evenements_lds"][0]["LDS_STATE"] = 1
    q = apercus.suivi(r)
    assert q.tobytes() != p.tobytes()
    assert q.crop((0, 0, 1080, 1260)).tobytes() == p.crop((0, 0, 1080, 1260)).tobytes()


def test_codes_lds_en_archive_sans_autre_couche():
    r = {"carte_id": 2, "sauvegarde": {"horodatage": 22}}
    c = {"obstacles_xy_code": [], "rlaser_xy": [], "lds_xy_code_non_nul": [[75, 125, 3]]}
    assert apercus.archive(r, c)
    c["lds_xy_code_non_nul"] = None
    assert apercus.archive(r, c) is None


def test_codes_lds_5_et_7_distingues_sur_les_cartes(monkeypatch):
    r = {"carte_id": 2, "sauvegarde": {"horodatage": 22}}
    c = {
        "obstacles_xy_code": [],
        "rlaser_xy": [],
        "lds_xy_code_non_nul": [[75, 125, 3], [75, 175, 5], [25, 175, 7]],
    }
    monkeypatch.setattr(apercus, "_graphique", lambda *args: args[3])
    groupes = {nom: points for _, nom, _, points in apercus.archive(r, c)}
    assert groupes["LDS 5 et 7"] == c["lds_xy_code_non_nul"][1:]
    assert groupes["Autres LDS"] == c["lds_xy_code_non_nul"][:1]
