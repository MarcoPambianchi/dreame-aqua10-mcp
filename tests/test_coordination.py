"""Le verrou de fichier sérialise les appels. La réservation protège les intervalles."""

from unittest.mock import patch

import pytest
from dreame_cli.mcp_server import ToolError

import serveur as s
from coordination import Main, filtrer

LIBRE = dict(task="completed", state="idle", status="standby", charging="not_charging", error="no_error")
QUAI = dict(LIBRE, state="drying", status="charging", charging="charging")
MENAGE = dict(LIBRE, task="segment_cleaning", state="cleaning")
EN_ROUTE = dict(LIBRE, task="cruising_point", state="monitoring")
CLE = "a" * 32


def test_deux_agents_et_retour(tmp_path):
    a, b = Main(tmp_path), Main(tmp_path)
    a.reserver(QUAI, "visite", CLE)
    with pytest.raises(ToolError):
        b.reserver(QUAI, "menage", "b" * 32)
    assert CLE not in str(b.observer(EN_ROUTE))
    for token in (None, "autre"):
        with pytest.raises(ToolError):
            b.autoriser(LIBRE, token)
    a.autoriser(LIBRE, CLE)
    a.retour(CLE, False)
    assert b.observer(LIBRE)["reservation"] == "visite"
    a.retour(CLE, True)
    assert not b.observer(QUAI)["reservation"]
    with pytest.raises(ToolError):
        b.autoriser(LIBRE, CLE)


def test_reprise_par_alice_revoque_une_visite_meme_apres_sa_fin(tmp_path):
    main = Main(tmp_path)
    main.reserver(QUAI, "visite", CLE)
    with pytest.raises(ToolError):
        main.autoriser(MENAGE, CLE)
    with pytest.raises(ToolError):
        main.autoriser(LIBRE, CLE)
    with pytest.raises(ToolError):
        main.reserver(MENAGE, "visite", CLE)
    assert not main.observer(MENAGE)["disponible"]


def test_charge_initiale_ne_libere_pas_prematurement_et_pas_de_vol(tmp_path):
    main = Main(tmp_path)
    main.reserver(QUAI, "visite", CLE)
    main.retour(CLE, True)
    assert main.observer(QUAI)["reservation"] == "visite"
    main.observer(EN_ROUTE)
    main.retour("b" * 32, True)
    assert main.observer(LIBRE)["reservation"] == "visite"
    with pytest.raises(ToolError):
        main.liberer("b" * 32)
    main.liberer(CLE)
    assert main.observer(QUAI)["disponible"]


def test_nettoyage_en_attente_et_tache_de_l_application(tmp_path):
    main = Main(tmp_path)
    main.reserver(QUAI, "menage", CLE)
    with pytest.raises(ToolError):
        main.reserver(QUAI, "visite", "b" * 32)
    assert not main.observer(MENAGE)["disponible"]
    assert main.observer(QUAI)["disponible"]
    for v in (MENAGE, dict(LIBRE, state="paused"), dict(LIBRE, error="drop"), {}):
        with pytest.raises(ToolError):
            main.autoriser(v)


def test_identifiant_inutilisable_sans_ordre_et_etat_corrompu(tmp_path):
    main = Main(tmp_path)
    main.reserver(QUAI, "visite", CLE)
    with pytest.raises(ToolError):
        main.liberer()
    main.liberer(utilisateur=True)
    assert main.observer(LIBRE)["disponible"]
    main.fichier.write_text("cassé")
    with pytest.raises(ToolError):
        main.autoriser(QUAI)


def test_flux_ne_divulgue_ni_noms_ni_session_ni_jets(tmp_path):
    ev = {
        "method": "properties_changed",
        "params": [
            {"siid": 4, "piid": 7, "value": 22},
            {"siid": 6, "piid": 1, "value": "plan privé"},
            {
                "siid": 10001,
                "piid": 1,
                "value": '{"operation":"start","session":"secret","token":"secret","status":1}',
            },
            {"siid": 10001, "piid": 2, "value": '{"operation":"secret","status":"secret"}'},
            {"siid": 4, "piid": 1, "value": "secret"},
            {"siid": 4, "piid": 15, "value": "secret"},
            None,
        ],
    }
    r = list(filtrer(ev))
    assert ("4.7", 22) in r and ("6.1", "trame") in r
    assert ("10001.1", {"status": 1, "operation": "start"}) in r
    assert "secret" not in str(r) and "privé" not in str(r)
    assert not list(filtrer({})) and not list(filtrer(None))


def test_deux_processus_aucune_commande_en_file(tmp_path):
    with patch.object(s, "BASE", tmp_path), patch.object(s, "ouvrir") as ouvrir:
        with (tmp_path / "session.lock").open("a") as f:
            s.fcntl.flock(f, s.fcntl.LOCK_EX)
            with pytest.raises(ToolError, match="occup"):
                with s.robot(ecriture=True):
                    pytest.fail("accès simultané")
        ouvrir.assert_not_called()


def test_fauteuil_et_agent_preservent_un_menage(tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace as NS
    from unittest.mock import Mock

    d = Mock()
    d.cloud_props.return_value = [{"key": "10001.1", "value": {"operation": "end"}}]
    with (
        patch.object(s, "BASE", tmp_path),
        patch.object(s, "robot", return_value=nullcontext(d)),
        patch.object(s.status, "read", return_value=NS(values=MENAGE)),
    ):
        main = Main(tmp_path)
        main.reserver(QUAI, "visite", CLE)
        for action in ("dock", "stop", "pause", "start"):
            with pytest.raises(ToolError):
                s.piloter(action, True, CLE)
            with pytest.raises(ToolError):
                s.piloter(action, True)
        with pytest.raises(ToolError):
            s.regarder(appliquer=True, visite=CLE)
        with pytest.raises(ToolError):
            s.ecouter(appliquer=True, visite=CLE)
        d.action.assert_not_called()
        d.set_props.assert_not_called()
        d.action.return_value = {"code": 0}
        assert s.piloter("pause", True, ordre_direct=True)["envoye"]
        d.action.assert_called_once_with(2, 2)


def test_impulsion_sans_marche_avant_avec_retour_du_pilote():
    from unittest.mock import Mock

    hd = Mock()
    avant = hd._protocol.set_property

    def piloter(r, v, prompt):
        hd._protocol.set_property(
            4, 15, s.json.dumps(dict(spdv=v, spdw=r, audio=str(prompt).lower(), random=3)), 1
        )

    hd.remote_control_move_step.side_effect = piloter
    assert s.json.loads(s.pas_de_rotation(hd, 64))["spdv"] == 0
    assert s.json.loads(s.pas_de_rotation(hd, 64))["audio"] == "false"
    assert hd._protocol.set_property is avant
    for rotation in (129, True, -129):
        with pytest.raises(ToolError):
            s.pas_de_rotation(hd, rotation)
    hd.remote_control_move_step.side_effect = lambda r, v, prompt: piloter(r, 100, prompt)
    with pytest.raises(ToolError):
        s.pas_de_rotation(hd, 64)
    avant.assert_not_called()


@pytest.mark.parametrize("champ", ["state", "status", "task", "camera"])
def test_reprise_reelle_avant_fin_station(tmp_path, champ):
    main = Main(tmp_path)
    main.reserver(QUAI, "visite", CLE)
    main.observer(EN_ROUTE)
    valeurs = LIBRE if champ == "camera" else {**LIBRE, champ: "remote_control"}
    r = main.observer(valeurs, camera_exterieure=champ == "camera")
    assert not r["reservation"] and r["interruption"] and not r["disponible"]
    with pytest.raises(ToolError):
        main.autoriser(LIBRE, CLE, trajet=True)


def test_confirmation_du_retour_uniquement_apres_une_sortie_associee(tmp_path):
    main = Main(tmp_path)
    main.reserver(QUAI, "visite", CLE)
    assert not main.retour(CLE, True)
    main.observer(EN_ROUTE)
    assert not main.retour("b" * 32, True)
    assert main.retour(CLE, True)
    assert main.retour(CLE, True)
    assert main.observer(QUAI)["disponible"]
    main.reserver(QUAI, "visite", "b" * 32)
    main.observer(EN_ROUTE)
    assert not main.retour(CLE, True)
    assert main.retour("b" * 32, True)


def test_priorite_au_lavage_en_cours(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace as NS
    from unittest.mock import Mock

    d = Mock()
    d.action.return_value = {"code": 0}
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **_: nullcontext(d))
    monkeypatch.setattr(s.vision, "verifier_libre", lambda d: None)
    monkeypatch.setattr(s.settings, "headless", lambda d: None)
    monkeypatch.setattr(s, "preparer", lambda *a: (s.Action.START_WASHING, []))
    monkeypatch.setattr(s.status, "read", lambda *a: NS(values=dict(QUAI, state="washing")))
    with pytest.raises(s.ToolError):
        s.station("pause_washing", True)
    d.action.assert_not_called()
    assert s.station("pause_washing", True, ordre_direct=True)["envoye"]


def test_sac_en_sechage_avec_charge_confirmee(tmp_path):
    v = {**QUAI, "state": "dust_bag_drying"}
    main = Main(tmp_path)
    assert main.observer(v)["disponible"]
    assert not main.observer({**v, "charging": "not_charging"})["disponible"]
    assert not main.observer({**v, "task": "segment_cleaning"})["disponible"]
    assert not main.observer({**v, "status": "remote_control"})["disponible"]
