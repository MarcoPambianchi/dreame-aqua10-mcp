"""Trames I et P synthétiques passées au décodeur du pilote installé."""

import base64
import json
import struct
import zlib
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

import serveur as s
import trames


def trame(n=10, genre="P", position=(125, 355), **extra):
    v = {
        "timestamp_ms": 1700000000000 + n,
        "robot": position,
        "charger": [100, 200],
        "laser_obstacle": [[30, 40, 1, 0.78, "exclu"]],
        "tr": "M50,125L70,165",
        "prive": "exclu",
        **extra,
    }
    b = (
        struct.pack("<hhBhhhhhhhhhhh", 5, n, ord(genre), 100, 300, 86, 10, 40, 180, 50, 3, 2, 5, 20)
        + bytes(6)
        + json.dumps(v).encode()
    )
    return base64.b64encode(zlib.compress(b)).decode()


def test_ecoute_duree_parcours_et_absence_de_donnees_brutes(monkeypatch, tmp_path):
    d = Mock(model=s.MODELE)

    def connecter(recoit, pret):
        pret()
        for valeur in [trame(8, "I"), trame(10), trame(10), "invalide"]:
            recoit(
                {
                    "method": "properties_changed",
                    "params": [
                        {"siid": 6, "piid": 1, "value": valeur},
                        {"siid": 6, "piid": 3, "value": "exclu"},
                    ],
                }
            )
        recoit({"method": "properties_changed", "params": [{"siid": 4, "piid": 7, "value": 0}]})

    d._activate().connect.side_effect = connecter
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **k: nullcontext(d))
    with pytest.raises(s.ToolError):
        s.get_laser(source="suivi")
    rep = s.get_evenements(5, "fin_tache")
    assert rep["transition_vue"] and rep["navigation"]["trames_decodees"] == 2
    r = s.get_laser(source="suivi")
    assert r["discontinuites"] == 1 and r["indecodables"] == 1 and r["messages_6_1"] == 4
    assert [t["type"] for t in r["trames"]] == ["I", "P"]
    assert r["derniere"]["robot_xy_cap"] == [125, 355, 86]
    assert r["derniere"]["laser_xy"] == [[30, 40]]
    assert not r["fenetre_ouverte"] and not r["balayage_confirme"]
    assert "exclu" not in str(rep) + str(r)
    d.action.assert_not_called()
    d.download_file.assert_not_called()


def test_en_cours_avec_lacune_et_panne_d_ecriture(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "BASE", tmp_path)
    suivi = trames.Suivi(s.MODELE, 30, s.exporter)
    suivi.publier(False)
    assert trames.dernier(tmp_path)["fenetre_ouverte"]
    for t in (0, 3000, 6000):
        suivi.ajouter(t, [("6.1", "trame")], [trame(3 + t // 3000)])
    assert trames.dernier(tmp_path)["ecart_median_ms"] == 3000
    suivi.exporter = Mock(side_effect=OSError("exclu"))
    assert suivi.publier(True)["enregistrement"] == "échec"


def test_lds_sans_carte_ni_interpretation(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "BASE", tmp_path)
    suivi = trames.Suivi(s.MODELE, 30, s.exporter)
    msg = {
        "method": "properties_changed",
        "params": [
            {"siid": 28, "piid": 4, "value": 1},
            {"siid": 27, "piid": 6, "value": 0},
            {"siid": 28, "piid": 3, "value": "exclu"},
        ],
    }
    suivi.ajouter(7, list(s.coordination.filtrer(msg)), [])
    r = trames.dernier(tmp_path)
    assert r["evenements_lds"] == [{"reception_ms": 7, "LDS_STATE": 1, "LDS_STATUS": 0}]
    assert r["trames"] == [] and not r["balayage_confirme"]
    assert suivi.publier(True)["parcours_json"]


def test_reprise_conserve_le_signal_lds_sans_la_trajectoire_suivante(tmp_path, monkeypatch):
    def connecter(recoit, pret):
        pret()
        recoit(
            {
                "method": "properties_changed",
                "params": [
                    {"siid": 28, "piid": 4, "value": 0},
                    {"siid": 4, "piid": 7, "value": 1},
                    {"siid": 6, "piid": 1, "value": trame()},
                ],
            }
        )

    d = Mock(model=s.MODELE)
    d._activate().connect.side_effect = connecter
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **k: nullcontext(d))
    r = s.get_evenements(1, "fin_tache")
    assert not r["transition_vue"]
    assert r["navigation"]["evenements_lds"] == [{"reception_ms": r["changements"][0]["ms"], "LDS_STATE": 0}]
    suivi = s.get_laser(source="suivi")
    assert suivi["evenements_lds"] == r["navigation"]["evenements_lds"]
    assert suivi["trames"] == [] and suivi["messages_6_1"] == 0
    assert suivi["png"] and not suivi["balayage_confirme"]
    d.action.assert_not_called()


def test_identifiant_explicite_et_position_absente():
    p = trames.lire_partielle(trame(saveMapId=2, nr=1, oc=1), s.MODELE, 10)
    assert p["carte_id"] == 2 and p["position_indeterminee"] and p["robot_xy_cap"] is None
    with pytest.raises(ValueError):
        trames.lire_partielle(trame(saveMapId="mauvais"), s.MODELE, 10)


def test_conflit_identifiant_refuse(monkeypatch):
    monkeypatch.setattr(
        trames.history.DreameVacuumMapDecoder,
        "decode_map_data_from_partial",
        lambda p: (s.SimpleNamespace(saved_map_id=4, robot_position=None), None),
    )
    with pytest.raises(ValueError, match="incohérent"):
        trames.lire_partielle(trame(saveMapId=2), s.MODELE, 10)


def test_journal_pas_de_trame_en_clair(caplog):
    assert trames.lire_partielle("AQID", s.MODELE, 1) is None
    assert "AQID" not in caplog.text and "Map data decompression failed" not in caplog.text


def test_aucun_robot_fictif_dans_le_rendu(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "BASE", tmp_path)
    carte = s.SimpleNamespace(robot_position=s.SimpleNamespace(x=0, y=0, a=0), saved_furnitures=None)
    rendu = Mock(return_value=b"\x89PNG")
    monkeypatch.setattr(s, "DreameVacuumMapRenderer", lambda **k: s.SimpleNamespace(render_map=rendu))
    s.rendu(carte, "test")
    assert rendu.call_args[0][0].robot_position is None


@pytest.mark.parametrize("v", [[], {}, {"trames": [None]}, {"termine": "1"}])
def test_suivi_endommage_signale(tmp_path, v):
    (tmp_path / "suivi-cartes.json").write_text(json.dumps(v))
    with pytest.raises(s.ToolError, match="Aucun suivi lisible"):
        trames.dernier(tmp_path)


def test_relecture_ancienne_relocalisation(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "BASE", tmp_path)
    suivi = trames.Suivi(s.MODELE, 5, s.exporter)
    suivi.trames = [{"reception_ms": 3, "robot_xy_cap": [0, 0, 0]}]
    suivi.publier(True)
    r = trames.dernier(tmp_path)
    assert r["derniere"]["robot_xy_cap"] is None and r["trames"][0]["position_indeterminee"]
