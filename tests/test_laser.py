"""Rejeu synthétique local du format Aqua10. Aucun accès au cloud ni au robot."""

import base64
import io
import json
import struct
import tarfile
from contextlib import nullcontext
from unittest.mock import Mock

import numpy as np
import pytest

import laser
import serveur as s


def fine(payload=b"\x85\x00\x01\x86\x08", version=7):
    return (
        b"\xaa\xbb"
        + struct.pack(
            "<I2s8HBI",
            len(payload) + 23,
            bytes([1, version]),
            25,
            8192,
            8192,
            6,
            4095,
            4096,
            4096,
            4096,
            1,
            len(payload),
        )
        + payload
        + b"\xee\xff"
    )


def tuiles():
    # Indices grille 1801,1802. X et Y distincts pour détecter une inversion.
    bloc = bytearray(1024)
    bloc[10 * 32 + 9] = 3
    v = b"NEWMV001_RI_V001" + struct.pack("<5iBH", 1, 1801, 1802, 1802, 1801, 1, 56 * 64 + 56) + bloc
    return base64.urlsafe_b64encode(v).decode()


def archive(mauvais=None):
    f = {
        "2/fine_large.bin": fine(),
        "ai/2/ai_floors_large.txt": b'{"ai_material":[{"id":2,"material":"wood"}]}',
        "2.dat2": json.dumps(
            {
                "extend_msgs": [
                    {"key": "reuse_lds_height_map", "value": tuiles()},
                    {"key": "secret", "value": "confidentiel"},
                ]
            }
        ).encode(),
        "divide/2/map_roi_large.json": b'{"width":3600,"height":3600,"x_min":1700,"y_min":1700}',
        "divide/2/laser_border.json": b'{"CarpetBorders":[{"borders":[{"border_points":[{"x":1799,"y":1800}]}]}]}',
        "divide/2/laser_steps_info.json": b'{"doors":[{"lines_":[1800,1800,1802,1802]}]}',
        "divide/2/laser_obstacle.json": b"1\n1800 1800 7\n",
        "divide/2/rlaser_points.txt": b"2\n1799 1800\n1799 1800\n",
        "divide/2/LDS_furniture_.txt": b"1\n2 3 108 91 22 10 0.88\n",
        "../inaccessible": b"confidentiel",
    }
    b = io.BytesIO()
    with tarfile.open(mode="w:bz2", fileobj=b) as tar:
        for n, v in f.items():
            m = tarfile.TarInfo(n)
            m.size = len(v)
            if mauvais == "lien" and n == "2.dat2":
                m.type = tarfile.SYMTYPE
                m.linkname = "../inaccessible"
            tar.addfile(m, io.BytesIO(v))
            if mauvais == "double" and n == "2.dat2":
                tar.addfile(m, io.BytesIO(v))
    return b.getvalue()


def client():
    d = Mock()
    d.get_props.return_value = {"6.9": '{"object_name":"index"}'}
    catalogue = [
        {"id": 4, "info": [{"time": 99, "objname": "autre"}]},
        {
            "id": 2,
            "info": [
                {"time": 5, "first": 1, "objname": "ancienne"},
                {"time": 7, "first": 0, "objname": "courante"},
            ],
        },
    ]
    d.download_file.side_effect = {
        "index": json.dumps(catalogue).encode(),
        "ancienne": archive(),
        "courante": archive(),
    }.__getitem__
    return d


def test_grille_slam_numerique_xy_et_points_hors_fenetre():
    from PIL import Image

    f = io.BytesIO()
    Image.fromarray(np.array([[0, 99, 255], [20, 1, 2]], dtype=np.uint8)).save(f, format="PNG")
    roi = dict(x_min=1799, y_min=1800, x_max=1802, y_max=1802)
    obs = [[-25, 25, 5], [75, 75, 6], [125, 25, 7], [25, -25, 5]]
    cadre, r = laser.grilles_slam({"slam_map.png": f.getvalue()}, roi, obs)
    assert cadre["origine_mm"] == [-50, 0] and cadre["obstacles_hors_fenetre"] == 2
    assert r["indices_obstacles_hors_fenetre"] == [2, 3]
    assert r["grilles_archive"]["slam"] == [[0, 20], [99, 1], [255, 2]]
    roi["x_max"] += 1
    assert laser.grilles_slam({"slam_map.png": f.getvalue()}, roi, obs) == ({}, {})


def test_lecture_deux_versions_confidentialite_et_calage(tmp_path, monkeypatch):
    d = client()
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda: nullcontext(d))
    r = s.get_laser(2, source="archive")
    assert r["sauvegarde"]["horodatage"] == 7 and r["codes_hauteur_lds_non_nuls"] == {3: 1}
    assert (r["rlaser_lignes"], r["rlaser_positions"], r["rlaser_sur_bordure_tapis"]) == (2, 1, 1)
    assert r["fine"]["origine_indicative_mm"] == [-25, 0]
    assert np.load(r["grille_npy"], allow_pickle=False).tolist() == [[[0, 0, 0, 0, 0, 1], [8] * 6]]
    fichier = s.Path(r["couches_json"]).read_text()
    assert "confidentiel" not in fichier and "objname" not in fichier
    assert json.loads(fichier)["lds_xy_code_non_nul"] == [[75, 125, 3]]
    assert json.loads(fichier)["segments_laser_steps_xy"] == [[[25, 25], [125, 125]]]
    contenu = s.Path(r["points_ply"]).read_text()
    assert "element vertex 3" in contenu and "0.025 0.025 0 1 7" in contenu
    assert contenu.count("-0.025 0.025 0 2 0") == 2
    assert s.get_laser(2, 5, "archive")["sauvegarde"]["type"] == "originale"
    d.download_file.assert_called_with("ancienne")
    with pytest.raises(s.ToolError):
        s.get_laser(2, 99, "archive")
    with pytest.raises(s.ToolError):
        s.get_laser(3, source="archive")
    d.action.assert_not_called()
    d.set_props.assert_not_called()


def test_croisement_lds_meme_etage_meme_periode_sans_nouvel_appel(monkeypatch, tmp_path):
    d = client()
    monkeypatch.setattr(s, "robot", lambda: nullcontext(d))
    monkeypatch.setattr(s, "BASE", tmp_path)
    o = {
        "id": "9",
        "x_mm": 75,
        "y_mm": 175,
        "categorie": "FABRIC",
        "score_robot": 87,
        "reference_photo": True,
        "prive": "exclu",
    }
    v = {
        "passage": 2,
        "carte": 2,
        "signaux": {"fin_trame": 6},
        "observations": [o, {**o, "id": "7", "y_mm": 175.01}],
    }
    s.exporter(
        "sol-2",
        {
            "carte": 2,
            "passages": [
                v,
                {**v, "passage": 3, "carte": 4},
                {**v, "passage": 4, "signaux": {"fin_trame": 8}},
                {**v, "signaux": {}},
            ],
        },
    )
    r = s.get_laser(2, source="archive")["croisement_lds"]
    assert r["passages_comparables"] == 1 and r["groupes"] == 1
    assert len(r["rapprochements"]) == 1
    p = r["rapprochements"][0]
    assert p["passage"] == 2 and p["obstacle"] == "9" and p["distance_mm"] == 50
    assert p["cellule_mm"] == [75, 125] and "exclu" not in str(r)
    assert d.download_file.call_count == 2
    assert not s.get_laser(2, 5, "archive")["croisement_lds"]["rapprochements"]
    s.exporter("sol-2", {"carte": 4, "passages": [v]})
    assert not s.get_laser(2, source="archive")["croisement_lds"]["disponible"]
    s.exporter("sol-2", {"carte": 2, "passages": [None]})
    assert s.get_laser(2, source="archive")["points_ply"]
    d.set_props.assert_not_called()
    d.action.assert_not_called()


def test_connexite_lds_diagonale_separe_les_codes_et_ne_comble_pas_les_trous():
    xy = [[25, 25, 3], [75, 75, 3], [125, 125, 1], [175, 175, 3], [25, 75, 3]]
    assert laser.groupes_lds(xy) == [{(25, 25), (25, 75), (75, 75)}, {(175, 175)}]


@pytest.mark.parametrize("v", [b"", fine(b"\x8d\x00"), fine(b"\x87"), fine(b"\x81\x01"), fine(version=6)])
def test_grille_incoherente(v):
    with pytest.raises(ValueError):
        laser.grille_fine(v)


@pytest.mark.parametrize("mode", ["lien", "double"])
def test_limites_archive(mode):
    with pytest.raises(ValueError):
        laser.membres(archive(mode), 2)


def test_format_inconnu_ne_livre_aucune_donnee():
    d = client()
    d.download_file.side_effect = [b'[{"id":2,"info":[{"time":1,"objname":"prive"}]}]', b"confidentiel"]
    deposer = Mock()
    with pytest.raises(s.ToolError, match="format inconnu"):
        laser.lire(d, 2, None, deposer)
    deposer.assert_not_called()
    with pytest.raises(ValueError):
        laser.centre(-1, 5)
    assert laser.ply({"obstacles_xy_code": [], "rlaser_xy": []}) is None


def trame(ts, gauche=0):
    return s.SimpleNamespace(
        map_id=9,
        saved_map_id=2,
        dimensions=s.SimpleNamespace(left=gauche, top=0, grid_size=50),
        timestamp_ms=ts,
        pixel_type=np.array([[2, 2], [2, 255]]),
        robot_position=None,
        laser_obstacles={},
        obstacles={},
    )


def test_date_de_trame_ne_certifie_pas_le_capteur(tmp_path, monkeypatch):
    d = Mock()
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda: nullcontext(d))
    diff = trame(300)
    diff.pixel_type[0, 0] = 255
    direct = Mock(side_effect=[trame(100), trame(200), trame(200), diff, trame(400), trame(400, 50)])
    monkeypatch.setattr(s.maps, "live_map", direct)
    r = s.get_laser()
    assert r["trame_plus_recente"] and r["cases_modifiees"] == 0 and not r["balayage_confirme"]
    assert r["age_mesures_laser_s"] is None and r["centres_de_murs"] == 1
    direct.assert_called_with(d, refresh=True)
    r = s.get_laser(2)
    assert r["cases_modifiees"] == 1
    assert json.loads(s.Path(r["grille_json"]).read_bytes())["changements_xy_avant_apres"] == [
        [25, 25, 2, 255]
    ]
    r = s.get_laser(2)
    assert r["cases_modifiees"] is None and not r["trame_plus_recente"]
    # Origine décalée d'une case, deux cellules restent comparables spatialement,
    # sans capacité à dater l'écart entre ces trames de même horodatage.
    assert r["comparaison"] == {
        "communes": 2,
        "modifiees_sur_partie_commune": 1,
        "ajoutees_au_cadre": 2,
        "sorties_du_cadre": 2,
        "meme_cadre": False,
    }
    assert json.loads(s.Path(r["grille_json"]).read_bytes())["changements_xy_avant_apres"] == [
        [75, 75, 255, 2]
    ]
    d.download_file.assert_not_called()


def test_pas_de_repli_vers_une_archive(monkeypatch):
    d = Mock()
    monkeypatch.setattr(s, "robot", lambda: nullcontext(d))
    direct = Mock(side_effect=[trame(1), trame(1), s.maps.LiveMapStale()])
    monkeypatch.setattr(s.maps, "live_map", direct)
    with pytest.raises(s.ToolError):
        s.get_laser(4)
    assert direct.call_count == 1
    with pytest.raises(s.ToolError, match="nouvelle trame"):
        s.get_laser(2)
    with pytest.raises(s.ToolError):
        s.get_laser(2, 1)
    with pytest.raises(s.ToolError):
        s.get_laser(source="archive")
    d.download_file.assert_not_called()


def preparer_sauvegarde(monkeypatch, tmp_path, version):
    d = client()
    d.download_file.side_effect = None
    d.download_file.return_value = archive()
    d.get_props.return_value = {"6.11": 0, "6.14": 3}
    d.action.return_value = {"code": 0}
    courant = s.SimpleNamespace(
        saved_map_id=2,
        saved_map_status=2,
        temporary_map=False,
        new_map=False,
        empty_map=False,
        segments=[1],
        walls=[1],
    )
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **kwargs: nullcontext(d))
    monkeypatch.setattr(s.maps, "live_map", lambda d: courant)
    monkeypatch.setattr(s.maps, "fetch", lambda d: [s.maps.SavedMap(2, "Niveau A", True, [])])
    monkeypatch.setattr(s.vision, "verifier_libre", lambda d: None)
    monkeypatch.setattr(s.laser, "emplacement", Mock(return_value=version))
    vals = {
        "state": "idle",
        "task": "completed",
        "status": "standby",
        "error": "no_error",
        "charging": "not_charging",
    }
    monkeypatch.setattr(s.status, "read", lambda *x: s.SimpleNamespace(values=vals))
    return d, courant, vals


def test_sauvegarde_simulation_et_protection_remplacement(monkeypatch, tmp_path):
    d, courant, vals = preparer_sauvegarde(monkeypatch, tmp_path, {"time": 5, "objname": "ancienne"})
    r = s.actualiser_archive_laser(2)
    assert r["simulation"] and r["sauvegarde_manuelle_avant"] == 5
    for carte, prec in [(2, None), (2, 6), (4, 5)]:
        with pytest.raises(s.ToolError):
            s.actualiser_archive_laser(carte, prec, True)
    d.action.assert_not_called()
    d.download_file.assert_not_called()
    r = s.actualiser_archive_laser(2, 5, True)
    assert r["copie_locale_verifiee"] and r["envoye"] and not r["fin_confirmee"]
    d.action.assert_called_once_with(6, 3, [{"piid": 4, "value": "2"}])
    assert next(tmp_path.glob("avant-sauvegarde-*")).read_bytes() == d.download_file.return_value


def test_sauvegarde_pas_de_reprise_et_pas_de_restauration(monkeypatch, tmp_path):
    d, m, vals = preparer_sauvegarde(monkeypatch, tmp_path, None)
    m.temporary_map = True
    with pytest.raises(s.ToolError):
        s.actualiser_archive_laser(2, appliquer=True)
    m.temporary_map = False
    vals["task"] = "segment_cleaning"
    with pytest.raises(s.ToolError):
        s.actualiser_archive_laser(2, appliquer=True)
    vals["task"] = "completed"
    d.get_props.return_value["6.14"] = 2
    with pytest.raises(s.ToolError):
        s.actualiser_archive_laser(2, appliquer=True)
    d.get_props.return_value["6.14"] = 0
    s.laser.emplacement.side_effect = [None, {"time": 123}]
    with pytest.raises(s.ToolError):
        s.actualiser_archive_laser(2, appliquer=True)
    d.action.assert_not_called()
    d.set_props.assert_not_called()


def test_type_manuel_explicite():
    d = client()
    assert laser.emplacement(d, 2) is None
    d.download_file.side_effect = [b'[{"id":2,"info":[{"time":1,"first":2,"objname":"test"}]}]']
    assert laser.emplacement(d, 2)["time"] == 1
    d.download_file.side_effect = [b'[{"id":2,"info":[{"time":1,"objname":"test"}]}]']
    with pytest.raises(s.ToolError):
        laser.emplacement(d, 2)


@pytest.mark.parametrize("statut", [0, 1, -1, None])
def test_aucune_sauvegarde_si_statut_incertain(monkeypatch, tmp_path, statut):
    d, m, _ = preparer_sauvegarde(monkeypatch, tmp_path, None)
    if statut is None:
        del m.saved_map_status
    else:
        m.saved_map_status = statut
    with pytest.raises(s.ToolError, match="Plan indisponible"):
        s.actualiser_archive_laser(2, appliquer=True)
    d.action.assert_not_called()


def test_aucun_remplacement_si_archive_vide_tronquee_ou_mauvais_etage(monkeypatch, tmp_path):
    d, _, _ = preparer_sauvegarde(monkeypatch, tmp_path, {"time": 5, "objname": "ancienne"})
    with pytest.raises(s.ToolError):
        laser.valider_copie(archive(), 4)
    vide = io.BytesIO()
    with tarfile.open(mode="w:bz2", fileobj=vide):
        pass
    for contenu in (vide.getvalue(), archive()[:-20]):
        d.download_file.return_value = contenu
        with pytest.raises(s.ToolError, match="Aucun remplacement"):
            s.actualiser_archive_laser(2, 5, True)
    d.action.assert_not_called()


def test_deux_requetes_de_meme_date_conservent_les_deux_comparaisons(monkeypatch, tmp_path):
    d = Mock()
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda: nullcontext(d))
    ancien = trame(100)
    courant = trame(200)
    courant.pixel_type[1, 0] = 255
    monkeypatch.setattr(s.maps, "live_map", Mock(side_effect=[ancien, courant, courant, courant]))
    a = s.get_laser()
    b = s.get_laser()
    assert a["grille_json"] != b["grille_json"]
    assert json.loads(s.Path(a["grille_json"]).read_bytes())["changements_xy_avant_apres"] == [
        [75, 25, 2, 255]
    ]
    assert json.loads(s.Path(b["grille_json"]).read_bytes())["changements_xy_avant_apres"] == []
    assert b["trame_plus_recente"] is False


def test_cartes_historiques_optionnelles_pas_de_coordonnee_inventee():
    data = {"history_trace_map": tuiles(), "identifiant": tuiles(), "history_cliff_map": "illisible"}
    vide = base64.b64encode(b"NEWMV001_RI_V001" + bytes(21)).decode()
    ext = [{"key": "reuse_obs", "value": tuiles()}, {"key": "reuse_trapped_map", "value": vide}]
    couches, compte = laser.tuiles_historiques(data, ext)
    assert couches == {
        "history_trace_map": [[75, 125, 3]],
        "reuse_obs": [[75, 125, 3]],
        "reuse_trapped_map": [],
    }
    assert compte["reuse_trapped_map"] == 0 and compte["history_cliff_map"] == "illisible"
    assert compte["reuse_laser_map"] is None and "identifiant" not in compte and compte["reuse_obs"] == 1


def test_codes_a_hauteur_du_trajet_chevauchement_et_bord(tmp_path):
    f = tmp_path / "local"
    zones = [
        {"polygone_mm": [[-25, -25], [25, -25], [25, 25], [-25, 25]]},
        {"polygone_mm": [[5, 0], [75, 0], [75, 75], [5, 75]]},
    ]
    a = {
        "passage": 1,
        "carte": 2,
        "signaux": {"fin_trame": 3, "zones_basses_fin": zones},
        "observations": [],
        "trajet_mm": [[2, 1], [24, 25], [50, 25], [-5, 0], [400, 0]],
    }
    f.write_text(json.dumps({"carte": 2, "passages": [a, a, dict(a, passage=4, signaux=dict(fin_trame=15))]}))
    r = laser.croiser_lds([[25, 25, 5], [75, 25, 7], [-25, 25, 1], [25, -25, 3], [525, 25, 5]], f, 2, 10)
    assert len(r["trajets_par_code"]) == 1
    v = r["trajets_par_code"][0]
    assert v["points"] == 5 and v["points_par_code"] == {1: 1, 5: 2, 7: 1}
    assert v["sans_code"] == 1 and v["cases_distinctes"] == 4
    assert v["cases_par_code"] == {1: 1, 5: 1, 7: 1}
    assert v["points_dans_zones_basses"] == 4
    assert v["centres_lds_dans_zones_basses"] == {1: 1, 3: 1, 5: 1, 7: 1}
